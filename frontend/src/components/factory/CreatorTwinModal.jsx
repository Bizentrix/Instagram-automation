import { useEffect, useRef, useState } from 'react';
import contentService from '../../services/contentService';
import factoryService from '../../services/factoryService';
import { useToast } from '../../context/ToastContext';

export default function CreatorTwinModal({
  isOpen,
  onClose,
  studioMedia = [],
  onCreated,
}) {
  const { showToast } = useToast();
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const recorderRef = useRef(null);
  const chunksRef = useRef([]);
  const timerRef = useRef(null);

  const [mode, setMode] = useState('camera'); // camera | library
  const [name, setName] = useState('Harsha');
  const [roleTitle, setRoleTitle] = useState('Founder & AI Builder');
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [recordedBlob, setRecordedBlob] = useState(null);
  const [recordedUrl, setRecordedUrl] = useState('');
  const [cameraError, setCameraError] = useState('');
  const [pickedVideoId, setPickedVideoId] = useState('');
  const [pickedImageId, setPickedImageId] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const stopCamera = () => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (recorderRef.current && recorderRef.current.state !== 'inactive') {
      try {
        recorderRef.current.stop();
      } catch {}
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setRecording(false);
  };

  useEffect(() => {
    if (!isOpen || mode !== 'camera' || recordedUrl) return undefined;
    let active = true;
    setCameraError('');
    (async () => {
      try {
        if (!navigator?.mediaDevices?.getUserMedia) {
          if (active) setCameraError('Camera access requires HTTPS or a supported browser. Use "From Library" tab below.');
          return;
        }
        const stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: 'user', width: { ideal: 1080 }, height: { ideal: 1920 } },
          audio: true,
        });
        if (!active) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
        }
      } catch (err) {
        if (active) {
          setCameraError(err?.message || 'Camera permission denied. Allow Camera + Mic or pick a clip from Library.');
        }
      }
    })();
    return () => {
      active = false;
      stopCamera();
    };
  }, [isOpen, mode, recordedUrl]);

  useEffect(() => () => {
    stopCamera();
    if (recordedUrl) URL.revokeObjectURL(recordedUrl);
  }, [recordedUrl]);

  if (!isOpen) return null;

  const startRecording = () => {
    if (!streamRef.current) return;
    chunksRef.current = [];
    const mimeCandidates = ['video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm', 'video/mp4'];
    const mimeType = mimeCandidates.find((m) => window.MediaRecorder?.isTypeSupported?.(m)) || '';
    const rec = new window.MediaRecorder(streamRef.current, mimeType ? { mimeType } : undefined);
    rec.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) chunksRef.current.push(ev.data);
    };
    rec.onstop = () => {
      const blob = new Blob(chunksRef.current, { type: mimeType || 'video/webm' });
      if (blob.size > 0) {
        const u = URL.createObjectURL(blob);
        setRecordedBlob(blob);
        setRecordedUrl(u);
      }
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
        streamRef.current = null;
      }
      setRecording(false);
      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
    };
    recorderRef.current = rec;
    setSeconds(0);
    setRecording(true);
    rec.start(500);
    timerRef.current = setInterval(() => {
      setSeconds((s) => {
        if (s + 1 >= 25) {
          try {
            rec.stop();
          } catch {}
          return 25;
        }
        return s + 1;
      });
    }, 1000);
  };

  const stopRecordingNow = () => {
    if (recorderRef.current && recorderRef.current.state !== 'inactive') {
      recorderRef.current.stop();
    }
  };

  const handleRetake = () => {
    if (recordedUrl) URL.revokeObjectURL(recordedUrl);
    setRecordedBlob(null);
    setRecordedUrl('');
    setSeconds(0);
  };

  const handleSaveTwin = async () => {
    if (!name.trim()) {
      showToast('Enter a name for this Digital Twin (e.g. Harsha).', 'error');
      return;
    }
    setSubmitting(true);
    try {
      let sourceVideoId = pickedVideoId ? Number(pickedVideoId) : null;
      const faceImageId = pickedImageId ? Number(pickedImageId) : null;

      if (mode === 'camera') {
        if (!recordedBlob) {
          showToast('Record a short video looking into the camera first.', 'error');
          setSubmitting(false);
          return;
        }
        const ext = recordedBlob.type.includes('mp4') ? 'mp4' : 'webm';
        const fname = `${name.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_')}_cam_twin.${ext}`;
        const file = new File([recordedBlob], fname, { type: recordedBlob.type || 'video/webm' });
        const uploaded = await contentService.uploadMedia(file, fname, 'creator_twin');
        sourceVideoId = uploaded.id;
      } else if (!sourceVideoId && !faceImageId) {
        showToast('Select a recorded video or face photo from your Studio library.', 'error');
        setSubmitting(false);
        return;
      }

      const res = await factoryService.createCreatorAvatar({
        name: name.trim(),
        role_title: roleTitle.trim(),
        source_video_id: sourceVideoId,
        face_image_id: faceImageId,
        try_elevenlabs_clone: true,
      });
      showToast(
        `${res.avatar?.name || name} AI Twin created! (${res.avatar?.status_note || 'Ready'})`,
        'success',
      );
      if (onCreated) await onCreated(res.avatar);
      handleRetake();
      onClose();
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not create Digital Twin.', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  const videoChoices = studioMedia.filter((m) => m.file_type === 'video');
  const imageChoices = studioMedia.filter((m) => m.file_type === 'image');

  return (
    <div className="fixed inset-0 z-50 bg-black/65 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-surface-container-lowest border border-outline-variant/40 rounded-2xl max-w-xl w-full p-5 space-y-4 shadow-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h3 className="text-base font-bold text-on-surface flex items-center gap-2">
              <span className="material-symbols-outlined text-primary text-[20px]">face_retouching_natural</span>
              Create Realistic AI Twin (Face + Voice)
            </h3>
            <p className="text-xs text-on-surface-variant">
              Record a 10–25s selfie video or pick a talking clip — SocialSync captures your face + voice so AI generates Reels as you speaking any script.
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              stopCamera();
              onClose();
            }}
            className="p-1 rounded-lg hover:bg-surface-container text-on-surface-variant cursor-pointer"
          >
            <span className="material-symbols-outlined text-[20px]">close</span>
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <div>
            <label className="text-[11px] font-semibold text-on-surface-variant">Person Name *</label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Harsha"
              className="w-full mt-1 px-3 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
            />
          </div>
          <div>
            <label className="text-[11px] font-semibold text-on-surface-variant">Role / Niche</label>
            <input
              type="text"
              value={roleTitle}
              onChange={(e) => setRoleTitle(e.target.value)}
              placeholder="e.g. Founder & AI Builder"
              className="w-full mt-1 px-3 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
            />
          </div>
        </div>

        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setMode('camera')}
            className={`flex-1 py-1.5 rounded-xl text-xs font-bold cursor-pointer ${mode === 'camera' ? 'bg-primary text-on-primary' : 'bg-surface-container text-on-surface-variant'}`}
          >
            1. Record Live Camera
          </button>
          <button
            type="button"
            onClick={() => {
              stopCamera();
              setMode('library');
            }}
            className={`flex-1 py-1.5 rounded-xl text-xs font-bold cursor-pointer ${mode === 'library' ? 'bg-primary text-on-primary' : 'bg-surface-container text-on-surface-variant'}`}
          >
            2. Build From Uploaded / Google Photos
          </button>
        </div>

        {mode === 'camera' ? (
          <div className="space-y-2.5">
            <div className="p-2.5 rounded-xl bg-primary/5 border border-primary/20 text-[11px] text-on-surface">
              <strong>Read aloud naturally while looking into camera (10–25s):</strong>{' '}
              &ldquo;Hi, I&apos;m {name || 'Harsha'}, sharing practical AI automation and founder lessons. Follow along as we build real products every week.&rdquo;
            </div>

            {cameraError ? (
              <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-800 space-y-2">
                <p className="font-semibold">{cameraError}</p>
                <button
                  type="button"
                  onClick={() => setMode('library')}
                  className="px-3 py-1 rounded-lg bg-amber-600 text-white text-[11px] font-bold cursor-pointer"
                >
                  Switch to Studio Library Clip
                </button>
              </div>
            ) : recordedUrl ? (
              <div className="space-y-2">
                <div className="relative rounded-xl overflow-hidden bg-black aspect-[9/16] max-h-64 mx-auto">
                  <video src={recordedUrl} controls className="w-full h-full object-contain" />
                </div>
                <div className="flex justify-center">
                  <button
                    type="button"
                    onClick={handleRetake}
                    className="px-3 py-1 rounded-lg bg-surface-container text-xs font-semibold cursor-pointer"
                  >
                    Retake Camera Clip
                  </button>
                </div>
              </div>
            ) : (
              <div className="space-y-2">
                <div className="relative rounded-xl overflow-hidden bg-black aspect-[9/16] max-h-64 mx-auto flex items-center justify-center">
                  <video ref={videoRef} autoPlay playsInline muted className="w-full h-full object-cover scale-x-[-1]" />
                  <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
                    <div className="w-36 h-48 rounded-full border-2 border-dashed border-emerald-400/75" />
                  </div>
                  <span className="absolute top-2 right-2 px-2 py-0.5 rounded-full bg-black/75 text-white text-[10.5px] font-bold">
                    {recording ? `● REC 0:${String(seconds).padStart(2, '0')} / 0:25` : 'Ready · Look at oval'}
                  </span>
                </div>
                <div className="flex justify-center gap-2">
                  {!recording ? (
                    <button
                      type="button"
                      onClick={startRecording}
                      className="px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-bold cursor-pointer flex items-center gap-1.5"
                    >
                      <span className="material-symbols-outlined text-[16px]">fiber_manual_record</span>
                      Start Recording Face &amp; Voice
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={stopRecordingNow}
                      className="px-4 py-2 rounded-xl bg-on-surface text-surface text-xs font-bold cursor-pointer flex items-center gap-1.5"
                    >
                      <span className="material-symbols-outlined text-[16px]">stop_circle</span>
                      Stop Recording ({seconds}s)
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-2.5 text-xs">
            <div>
              <label className="text-[11px] font-semibold text-on-surface-variant">Select Talking Video Clip (Extracts Face + Voice)</label>
              <select
                value={pickedVideoId}
                onChange={(e) => setPickedVideoId(e.target.value)}
                className="w-full mt-1 px-3 py-2 rounded-xl bg-surface-container border border-outline-variant/30"
              >
                <option value="">-- Optional Video Clip --</option>
                {videoChoices.map((v) => (
                  <option key={v.id} value={String(v.id)}>{v.filename} ({v.duration || 'video'})</option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-[11px] font-semibold text-on-surface-variant">Or Select Crisp Face Portrait Photo</label>
              <select
                value={pickedImageId}
                onChange={(e) => setPickedImageId(e.target.value)}
                className="w-full mt-1 px-3 py-2 rounded-xl bg-surface-container border border-outline-variant/30"
              >
                <option value="">-- Optional Face Image --</option>
                {imageChoices.map((im) => (
                  <option key={im.id} value={String(im.id)}>{im.filename}</option>
                ))}
              </select>
            </div>
          </div>
        )}

        <button
          type="button"
          disabled={submitting}
          onClick={handleSaveTwin}
          className="w-full py-2.5 px-4 rounded-xl bg-primary text-on-primary text-xs font-bold cursor-pointer disabled:opacity-50"
        >
          {submitting ? 'Capturing Face, Extracting Voice & Building Twin...' : `Save "${name || 'Harsha'}" Realistic AI Twin`}
        </button>
      </div>
    </div>
  );
}
