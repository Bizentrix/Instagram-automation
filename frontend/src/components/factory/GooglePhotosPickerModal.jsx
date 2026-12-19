import React, { useEffect, useRef, useState } from 'react';
import factoryService from '../../services/factoryService';
import { useToast } from '../../context/ToastContext';

/**
 * Google Photos Picker RAW Media Importer:
 * - Connects user's Google Photos via Picker API OAuth (`photospicker.mediaitems.readonly`)
 * - Opens Google Photos Picker ("Select photos and videos")
 * - Polls session until selection is complete, then imports RAW videos/photos into S3 + MediaAsset
 */
export default function GooglePhotosPickerModal({ isOpen, onClose, pipelineItemId = null, onImported }) {
  const { showToast } = useToast();
  const [status, setStatus] = useState(null);
  const [loadingStatus, setLoadingStatus] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [session, setSession] = useState(null);
  const [pickedItems, setPickedItems] = useState([]);
  const [importing, setImporting] = useState(false);
  const pollRef = useRef(null);
  const popupWatchRef = useRef(null);
  const importingRef = useRef(false);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const loadStatus = async () => {
    setLoadingStatus(true);
    try {
      const s = await factoryService.getGooglePhotosStatus();
      setStatus(s);
    } catch {
      showToast('Could not check Google Photos connection.', 'error');
    } finally {
      setLoadingStatus(false);
    }
  };

  useEffect(() => {
    if (!isOpen) {
      if (pollRef.current) clearInterval(pollRef.current);
      if (popupWatchRef.current) clearInterval(popupWatchRef.current);
      setSession(null);
      setPickedItems([]);
      return;
    }
    loadStatus();

    let apiOrigin = '';
    try {
      apiOrigin = import.meta.env.VITE_API_URL ? new URL(import.meta.env.VITE_API_URL).origin : '';
    } catch {
      apiOrigin = '';
    }
    const onMsg = (ev) => {
      // The OAuth callback page is served by the API, which may be a different origin than the SPA.
      if (ev.origin !== window.location.origin && ev.origin !== apiOrigin) return;
      if (ev?.data?.type === 'socialsync:google-photos-oauth') {
        setConnecting(false);
        if (ev.data.ok) {
          showToast('Google Photos connected.', 'success');
          loadStatus();
        } else {
          showToast(ev.data.error || 'Google Photos connection failed.', 'error');
        }
      }
    };
    window.addEventListener('message', onMsg);
    return () => {
      window.removeEventListener('message', onMsg);
      if (pollRef.current) clearInterval(pollRef.current);
      if (popupWatchRef.current) clearInterval(popupWatchRef.current);
    };
  }, [isOpen]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleConnect = async () => {
    setConnecting(true);
    try {
      const res = await factoryService.connectGooglePhotos();
      if (res.auth_url) {
        const w = window.open(res.auth_url, 'gphotos_oauth', 'width=560,height=680,noopener=no');
        if (!w) {
          window.location.href = res.auth_url;
          return;
        }
        // Fallback if the callback's postMessage can't reach us (e.g. dev proxy origins differ):
        // when the popup closes, re-check connection status from the API.
        if (popupWatchRef.current) clearInterval(popupWatchRef.current);
        popupWatchRef.current = setInterval(() => {
          if (!w.closed) return;
          clearInterval(popupWatchRef.current);
          popupWatchRef.current = null;
          if (!mountedRef.current) return;
          setConnecting(false);
          loadStatus();
        }, 1000);
      }
    } catch (e) {
      setConnecting(false);
      showToast(e?.response?.data?.error || 'Could not start Google Photos sign-in.', 'error');
    }
  };

  const handleDisconnect = async () => {
    try {
      await factoryService.disconnectGooglePhotos();
      if (!mountedRef.current) return;
      setStatus((prev) => ({ ...(prev || {}), connected: false, google_email: '' }));
      showToast('Disconnected Google Photos.', 'info');
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not disconnect Google Photos.', 'error');
    }
  };

  const doImport = async (sessionId) => {
    if (!mountedRef.current || importingRef.current) return;
    importingRef.current = true;
    setImporting(true);
    try {
      const res = await factoryService.importGooglePhotosSession(sessionId, {
        pipeline_item_id: pipelineItemId || undefined,
      });
      if (!mountedRef.current) return;
      showToast(`Imported ${res.imported_count} RAW item(s) to S3 & Content Library.`, 'success');
      if (onImported) onImported(res.assets || []);
      onClose();
    } catch (e) {
      if (mountedRef.current) {
        showToast(e?.response?.data?.error || 'Failed to import selected Google Photos media.', 'error');
      }
    } finally {
      importingRef.current = false;
      if (mountedRef.current) setImporting(false);
    }
  };

  const startPickerSession = async () => {
    try {
      const s = await factoryService.createGooglePhotosSession();
      if (!mountedRef.current) return;
      setSession(s);
      setPickedItems([]);
      if (s.picker_uri) {
        window.open(s.picker_uri, 'gphotos_picker', 'width=980,height=740');
      }
      if (pollRef.current) clearInterval(pollRef.current);
      let inFlight = false;
      let errorCount = 0;
      pollRef.current = setInterval(async () => {
        if (!mountedRef.current) {
          if (pollRef.current) clearInterval(pollRef.current);
          return;
        }
        // Ticks can take longer than the interval; never overlap (prevents double imports).
        if (inFlight || importingRef.current) return;
        inFlight = true;
        try {
          const cur = await factoryService.getGooglePhotosSession(s.session_id);
          errorCount = 0;
          if (!mountedRef.current) return;
          setSession(cur);
          if (cur.media_items_set) {
            clearInterval(pollRef.current);
            pollRef.current = null;
            setPickedItems(cur.items || []);
            if ((cur.items || []).length > 0) {
              await doImport(s.session_id);
            }
          }
        } catch (e) {
          errorCount += 1;
          const code = e?.response?.status;
          if ((code && code >= 400 && code < 500) || errorCount >= 8) {
            clearInterval(pollRef.current);
            pollRef.current = null;
            if (mountedRef.current) {
              showToast(e?.response?.data?.error || 'Google Photos picker session expired. Please open the picker again.', 'error');
            }
          }
        } finally {
          inFlight = false;
        }
      }, 2500);
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not open Google Photos Picker.', 'error');
    }
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="w-full max-w-lg rounded-2xl bg-surface-container-lowest border border-outline-variant/40 shadow-2xl p-5 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="material-symbols-outlined text-primary text-[26px]">photo_camera_back</span>
            <div>
              <h3 className="text-[16px] font-bold text-on-surface">Google Photos RAW Picker</h3>
              <p className="text-[12px] text-on-surface-variant">Select RAW videos or photos directly from your Google Photos library</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-8 h-8 rounded-lg flex items-center justify-center hover:bg-surface-container text-on-surface-variant cursor-pointer"
          >
            <span className="material-symbols-outlined text-[20px]">close</span>
          </button>
        </div>

        {loadingStatus && !status ? (
          <p className="text-sm text-on-surface-variant py-6 text-center">Checking Google Photos connection...</p>
        ) : !status?.configured ? (
          <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 text-[12.5px] space-y-2 text-on-surface">
            <p className="font-bold text-amber-800 dark:text-amber-300">Google Photos OAuth Credentials Needed on Server</p>
            <p>Enable <strong>Google Photos Picker API</strong> in Google Cloud Console, create an OAuth Web Client, and set these env vars in BDMS / <code>backend/.env</code>:</p>
            <pre className="p-2.5 rounded-lg bg-surface-container text-[11px] overflow-x-auto select-all">
GOOGLE_PHOTOS_CLIENT_ID=...
GOOGLE_PHOTOS_CLIENT_SECRET=...
GOOGLE_PHOTOS_REDIRECT_URI={status?.redirect_uri || `${window.location.origin}/api/content/google-photos/callback/`}
            </pre>
          </div>
        ) : !status?.connected ? (
          <div className="p-4 rounded-xl bg-surface-container/60 border border-outline-variant/30 space-y-3">
            <p className="text-[13px] text-on-surface">
              Connect your Google account once with read-only Picker access. SocialSync will never scan your whole library — only the exact RAW videos & photos you select.
            </p>
            <button
              type="button"
              disabled={connecting}
              onClick={handleConnect}
              className="w-full py-2.5 px-4 rounded-xl bg-primary text-on-primary font-semibold text-sm hover:opacity-95 flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60"
            >
              <span className="material-symbols-outlined text-[18px]">link</span>
              {connecting ? 'Waiting for Google sign-in...' : 'Connect Google Photos'}
            </button>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-between gap-2">
              <div className="text-[12.5px]">
                <p className="font-semibold text-emerald-800 dark:text-emerald-300">Connected to Google Photos</p>
                <p className="text-on-surface-variant">{status.google_email || 'Authorized via Picker API'}</p>
              </div>
              <button
                type="button"
                onClick={handleDisconnect}
                className="text-[12px] font-medium text-error hover:underline cursor-pointer"
              >
                Disconnect
              </button>
            </div>

            {!session ? (
              <button
                type="button"
                onClick={startPickerSession}
                className="w-full py-3 px-4 rounded-xl bg-primary text-on-primary font-semibold text-sm hover:opacity-95 flex items-center justify-center gap-2 cursor-pointer"
              >
                <span className="material-symbols-outlined text-[20px]">video_library</span>
                Select Photos &amp; Videos (RAW)
              </button>
            ) : importing ? (
              <div className="p-4 rounded-xl bg-surface-container text-center space-y-2">
                <div className="w-7 h-7 border-3 border-primary border-t-transparent rounded-full animate-spin mx-auto" />
                <p className="text-[13px] font-semibold text-on-surface">
                  Downloading {pickedItems.length} RAW item(s) to S3...
                </p>
                <p className="text-[11.5px] text-on-surface-variant">Extracting video frames &amp; metadata via FFmpeg</p>
              </div>
            ) : (
              <div className="p-4 rounded-xl bg-surface-container space-y-3 text-center">
                <p className="text-[13px] font-semibold text-on-surface">
                  Google Photos Picker is open — choose your RAW videos or photos and click <strong>Done</strong>.
                </p>
                <div className="flex items-center justify-center gap-2">
                  {session.picker_uri && (
                    <a
                      href={session.picker_uri}
                      target="_blank"
                      rel="noreferrer"
                      className="px-3 py-1.5 rounded-lg border border-outline-variant text-xs font-medium hover:bg-surface-container-highest"
                    >
                      Re-open Picker Window
                    </a>
                  )}
                  <button
                    type="button"
                    onClick={() => doImport(session.session_id)}
                    className="px-3 py-1.5 rounded-lg bg-primary text-on-primary text-xs font-semibold cursor-pointer"
                  >
                    Import Selected Now
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
