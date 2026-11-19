import EmojiPicker from '../../components/composer/EmojiPicker';
import LocationPicker from '../../components/composer/LocationPicker';
import PageHeader from '../../components/common/PageHeader';
import React, { useState, useEffect, useMemo, useRef } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import aiService, { formatAiError } from '../../services/aiService';
import contentService, { formatMediaError, normalizeMediaAsset } from '../../services/contentService';
import schedulingService from '../../services/schedulingService';
import api from '../../services/api';
import analyticsService from '../../services/analyticsService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { useAuth } from '../../context/AuthContext';
import { ChannelBrandIcon, getChannelConfig } from '../../config/channelsConfig';
import logo from '../../assets/logo.png';
import PostPreview from '../../components/composer/PostPreview';
import CropModal from '../../components/composer/CropModal';
import AudioTrimmer from '../../components/composer/AudioTrimmer';

const AI_TONES = ['Engaging'];

export default function CreatePost() {
  const { isAdmin } = useAuth();
  const {
    selectedAccount,
    accounts,
    fetchAccounts,
    fetchHomeSummary,
    openConnectChannelModal,
  } = useSocialAccounts();
  const { showToast } = useToast();
  const [caption, setCaption] = useState('');
  const [customizePerNetwork, setCustomizePerNetwork] = useState(false);
  const [perChannelCaptions, setPerChannelCaptions] = useState({});
  const [activeNetworkAccountId, setActiveNetworkAccountId] = useState(null);
  const [selectedPlatforms, setSelectedPlatforms] = useState([]);
  const [activePreviewAccountId, setActivePreviewAccountId] = useState(null);
  const [mobileTab, setMobileTab] = useState('edit'); // 'edit' or 'preview'
  const [phoneModalOpen, setPhoneModalOpen] = useState(false);
  const [mediaId, setMediaId] = useState(null);
  const [mediaType, setMediaType] = useState('image');
  const [igFormat, setIgFormat] = useState('auto'); // 'auto' | 'feed' | 'reel'
  // Choose the Instagram-supported frame closest to the uploaded media's real shape
  const pickRatioFromSize = (w, h) => {
    if (!w || !h) return;
    const r = w / h;
    const options = [
      { id: '1:1', v: 1 },
      { id: '4:5', v: 0.8 },
      { id: '9:16', v: 0.5625 },
    ];
    const best = options.reduce((a, b) => (Math.abs(b.v - r) < Math.abs(a.v - r) ? b : a));
    setAspectRatio(best.id);
  };
  const [mediaName, setMediaName] = useState('');
  const [mediaUrl, setMediaUrl] = useState('');
  const [mediaThumbnail, setMediaThumbnail] = useState('');
  const [mediaFrames, setMediaFrames] = useState([]);
  const [isUploadingMedia, setIsUploadingMedia] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(null);
  const [mediaUploadError, setMediaUploadError] = useState('');
  // Several photos/videos in one post (Instagram carousel / Facebook multi-photo). First item = mediaId above.
  const [primaryRaw, setPrimaryRaw] = useState(null);
  const [extraMedia, setExtraMedia] = useState([]);
  const [pickerMode, setPickerMode] = useState('replace'); // library picker: 'replace' | 'add'
  const addMoreInputRef = useRef(null);
  // Instagram song (Audio API). Posts with a song publish to Instagram as a Reel.
  const [song, setSong] = useState(null);
  const [songModalOpen, setSongModalOpen] = useState(false);
  const [songSource, setSongSource] = useState('instagram');   // 'instagram' | 'own'
  const [ownAudios, setOwnAudios] = useState([]);
  const [ownUploading, setOwnUploading] = useState(false);
  const [songQuery, setSongQuery] = useState('');
  const [songResults, setSongResults] = useState([]);
  const [songLoading, setSongLoading] = useState(false);
  const [songError, setSongError] = useState('');
  const [songNote, setSongNote] = useState('');
  const [playingSongId, setPlayingSongId] = useState(null);
  const songAudioRef = useRef(null);
  const [songTime, setSongTime] = useState(0);   // seconds played of the song being heard
  const [songLen, setSongLen] = useState(0);
  // Instagram extras: tagged people on photos, collaborators, real location tag
  const [userTags, setUserTags] = useState([]); // [{username, x, y, media_index}]
  const [collaborators, setCollaborators] = useState([]);
  const [collabInput, setCollabInput] = useState('');
  const [showCollabs, setShowCollabs] = useState(false);
  const [locationId, setLocationId] = useState('');
  const [tagModalOpen, setTagModalOpen] = useState(false);
  const [tagIndex, setTagIndex] = useState(0);
  const [pendingTag, setPendingTag] = useState(null); // {x, y}
  const [pendingName, setPendingName] = useState('');
  const [isDragging, setIsDragging] = useState(false);
  const [aiTone] = useState(AI_TONES[0]);
  const [isGeneratingCaption, setIsGeneratingCaption] = useState(false);
  const [aiCaptionError, setAiCaptionError] = useState('');
  const [aiCaptionMeta, setAiCaptionMeta] = useState(null);
  const [captionVariations, setCaptionVariations] = useState([]);
  const [photoNote, setPhotoNote] = useState('');
  const [topHashtags, setTopHashtags] = useState([]);
  const [libraryPickerOpen, setLibraryPickerOpen] = useState(false);
  const [libraryAssets, setLibraryAssets] = useState([]);
  const [loadingLibrary, setLoadingLibrary] = useState(false);
  const [aspectRatio, setAspectRatio] = useState('4:5');
  const [locationTag, setLocationTag] = useState('');
  const [firstComment, setFirstComment] = useState('');
  // Draft being edited (opened from Content Library → Drafts): saving/publishing updates it instead of making a copy.
  const [draftId, setDraftId] = useState(null);
  const [dpPopupId, setDpPopupId] = useState(null);
  const dpPopupTimer = useRef(null);
  useEffect(() => () => clearTimeout(dpPopupTimer.current), []);
  const [showCustomSchedule, setShowCustomSchedule] = useState(false);
  const schedulePickerRef = useRef(null);
  useEffect(() => {
    // The picker opens near the bottom of the form: bring it into view so the click visibly does something
    if (showCustomSchedule) {
      requestAnimationFrame(() => schedulePickerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' }));
    }
  }, [showCustomSchedule]);
  const [customDate, setCustomDate] = useState(
    new Date(Date.now() + 86400000).toISOString().split('T')[0]
  );
  const [customTime, setCustomTime] = useState('18:00');
  const [statusMessage, setStatusMessage] = useState('');
  const [statusTone, setStatusTone] = useState('success'); // success | error | info
  const [bestTime, setBestTime] = useState(null);
  const [scheduleConfirmation, setScheduleConfirmation] = useState(null);
  const userTz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  const [publishedResult, setPublishedResult] = useState(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const captionRef = useRef(caption);
  const captionBoxRef = useRef(null);
  const fileInputRef = useRef(null);
  const location = useLocation();

  useEffect(() => {
    captionRef.current = caption;
  }, [caption]);

  const applySelectedMediaAsset = (rawAsset) => {
    const normalized = normalizeMediaAsset(rawAsset);
    if (!normalized) return null;
    setPrimaryRaw(rawAsset);
    setMediaId(normalized.id);
    setMediaType(normalized.fileType);
    setMediaName(normalized.filename);
    setMediaUrl(normalized.fileUrl);
    setMediaThumbnail(normalized.thumbnailUrl);
    setMediaFrames(normalized.frameUrls);
    setMediaUploadError('');
    if (normalized.fileType === 'video') {
      setAspectRatio('9:16');
    }
    return normalized;
  };

  // Pre-fill composer when launched from "+ New -> Idea", Calendar dashed slot, Content Library, or AI Studio
  useEffect(() => {
    const stateCaption = location.state?.ideaCaption;
    const stateLocation = location.state?.ideaLocation;
    const prefillDate = location.state?.prefillDate;
    const prefillTime = location.state?.prefillTime;
    const stateMediaAsset =
      location.state?.mediaAsset ||
      (Array.isArray(location.state?.mediaAssets) ? location.state.mediaAssets[0] : null);

    if (prefillDate) {
      setCustomDate(prefillDate);
      if (prefillTime) setCustomTime(prefillTime);
      setShowCustomSchedule(true);
    }

    if (stateMediaAsset) {
      applySelectedMediaAsset(stateMediaAsset);
    }

    if (Array.isArray(location.state?.mediaAssets) && location.state.mediaAssets.length > 1) {
      setExtraMedia(location.state.mediaAssets.slice(1, 10));
    }
    if (location.state?.draftSong?.id) setSong(location.state.draftSong);
    if (Array.isArray(location.state?.draftUserTags)) setUserTags(location.state.draftUserTags);
    if (Array.isArray(location.state?.draftCollaborators)) setCollaborators(location.state.draftCollaborators);
    if (location.state?.draftLocationId) setLocationId(location.state.draftLocationId);

    if (location.state?.draftId) {
      setDraftId(location.state.draftId);
      setFirstComment(location.state.draftFirstComment || '');
      setStatusTone('info');
      setStatusMessage('Editing your saved draft. Publish or schedule it, or save your changes as a draft again.');
    }

    if (stateCaption) {
      setCaption(stateCaption);
      if (stateLocation) setLocationTag(stateLocation);
      try {
        sessionStorage.removeItem('socialsync_idea_draft');
      } catch {
        // ignore storage errors
      }
      return;
    }
    try {
      const rawDraft = sessionStorage.getItem('socialsync_idea_draft');
      if (rawDraft) {
        const parsed = JSON.parse(rawDraft);
        if (parsed?.caption) setCaption(parsed.caption);
        if (parsed?.location) setLocationTag(parsed.location);
        sessionStorage.removeItem('socialsync_idea_draft');
      }
    } catch {
      // ignore storage parse errors
    }
  }, [location.state]);

  // Deduplicate accounts by platform + account_id/username
  const uniqueAccounts = useMemo(
    () =>
      Array.from(
        new Map(
          accounts.map((a) => [
            `${a.platform}:${(a.account_id || a.name || a.username || '').toLowerCase()}`,
            a,
          ])
        ).values()
      ),
    [accounts]
  );

  // Build publishing targets for all connected channels across all 9 Buffer networks
  const publishingTargets = useMemo(
    () =>
      uniqueAccounts.flatMap((acc) => {
        const cfg = getChannelConfig(acc.platform);
        const label = acc.name || acc.username;
        if (acc.platform === 'instagram') {
          // One card per Instagram account; Post vs Reel is chosen below (auto from the media type)
          return [
            {
              id: `ig_${acc.id}`,
              name: label,
              badge: 'Instagram',
              handle: label,
              platform: 'instagram',
              account: acc,
            },
          ];
        }
        return [
          {
            id: `${acc.platform}_${acc.id}_post`,
            name: label,
            badge: cfg.name,
            handle: label,
            platform: acc.platform,
            account: acc,
          },
        ];
      }),
    [uniqueAccounts]
  );

  // Pre-select a target once when accounts load (later, the user is free to untick everything)
  const autoSelectDoneRef = useRef(false);
  useEffect(() => {
    // Opening Create Post from a specific account ("Post" button) selects that account again
    if (location.state?.prefillAccountId || location.state?.draftAccountIds) autoSelectDoneRef.current = false;
  }, [location.state?.prefillAccountId, location.state?.draftAccountIds]);
  useEffect(() => {
    if (autoSelectDoneRef.current) return;
    const draftAccountIds = (location.state?.draftAccountIds || []).map(String);
    if (draftAccountIds.length && publishingTargets.length > 0) {
      const matches = publishingTargets.filter((t) => draftAccountIds.includes(String(t.account.id)));
      if (matches.length) {
        autoSelectDoneRef.current = true;
        setSelectedPlatforms(matches.map((t) => t.id));
        setActivePreviewAccountId(matches[0].account.id);
        setActiveNetworkAccountId(matches[0].account.id);
        return;
      }
    }
    const prefillAccountId = location.state?.prefillAccountId;
    if (prefillAccountId && publishingTargets.length > 0) {
      const prefillMatch = publishingTargets.find(
        (t) => String(t.account.id) === String(prefillAccountId)
      );
      if (prefillMatch) {
        autoSelectDoneRef.current = true;
        setSelectedPlatforms([prefillMatch.id]);
        setActivePreviewAccountId(prefillMatch.account.id);
        setActiveNetworkAccountId(prefillMatch.account.id);
        return;
      }
    }
    if (selectedPlatforms.length === 0 && uniqueAccounts.length > 0 && publishingTargets.length > 0) {
      const targetAcc = selectedAccount || uniqueAccounts[0];
      const match = publishingTargets.find((t) => t.account.id === targetAcc.id) || publishingTargets[0];
      if (match) {
        autoSelectDoneRef.current = true;
        setSelectedPlatforms([match.id]);
        setActivePreviewAccountId(targetAcc.id);
        setActiveNetworkAccountId(targetAcc.id);
      }
    }
  }, [
    location.state?.prefillAccountId,
    location.state?.draftAccountIds,
    uniqueAccounts,
    selectedAccount,
    publishingTargets,
    selectedPlatforms.length,
  ]);

  const selectedTargets = useMemo(
    () => publishingTargets.filter((t) => selectedPlatforms.includes(t.id)),
    [publishingTargets, selectedPlatforms]
  );
  const hasInstagramSelected = selectedTargets.some((t) => t.platform === 'instagram');
  const effectiveIgFormat = igFormat === 'auto' ? (mediaType === 'video' ? 'reel' : 'feed') : igFormat;

  // Most-used hashtags for the selected accounts
  const selectedAccountKey = Array.from(new Set(selectedTargets.map((t) => t.account.id))).sort().join(',');
  useEffect(() => {
    let cancelled = false;
    aiService
      .getTopHashtags(selectedAccountKey ? selectedAccountKey.split(',') : [])
      .then((d) => { if (!cancelled) setTopHashtags(Array.isArray(d?.hashtags) ? d.hashtags : []); })
      .catch(() => { if (!cancelled) setTopHashtags([]); });
    return () => { cancelled = true; };
  }, [selectedAccountKey]);

  const toggleHashtag = (tag) => {
    const has = new RegExp(`(^|\\s)${tag.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?=\\s|$)`, 'i');
    const apply = (prev) => {
      const text = prev || '';
      if (has.test(text)) return text.replace(has, ' ').replace(/[ \t]{2,}/g, ' ').trimEnd();
      const sep = /#\w+\s*$/.test(text.trim()) ? ' ' : text.trim() ? '\n\n' : '';
      return `${text.trimEnd()}${sep}${tag}`;
    };
    if (customizePerNetwork && activeNetworkAccountId) {
      setPerChannelCaptions((p) => ({ ...p, [String(activeNetworkAccountId)]: apply(getCaptionForAccount(activeNetworkAccountId)) }));
    } else {
      setCaption((p) => apply(p));
    }
  };

  // Fetch peak audience time for the first selected channel so users can schedule at the best time
  const primaryTargetAccountId = selectedTargets[0]?.account?.id || null;
  useEffect(() => {
    let cancelled = false;
    if (!primaryTargetAccountId) { setBestTime(null); return undefined; }
    analyticsService
      .getBestTimeToPost(primaryTargetAccountId, userTz)
      .then((data) => {
        if (cancelled) return;
        const slot = data?.top_slots?.[0];
        setBestTime(data?.has_data && slot ? { ...slot, peakLabel: data.peak_label, username: data.username } : null);
      })
      .catch(() => { if (!cancelled) setBestTime(null); });
    return () => { cancelled = true; };
  }, [primaryTargetAccountId, userTz]);

  // Next calendar date/time (local) matching the peak weekday + hour
  const applyBestTime = () => {
    if (!bestTime) return;
    const now = new Date();
    const jsTarget = (bestTime.weekday + 1) % 7; // backend 0=Mon -> JS 0=Sun
    const d = new Date(now);
    d.setHours(bestTime.hour, 0, 0, 0);
    let add = (jsTarget - now.getDay() + 7) % 7;
    if (add === 0 && d <= now) add = 7;
    d.setDate(d.getDate() + add);
    const pad = (n) => String(n).padStart(2, '0');
    setCustomDate(`${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`);
    setCustomTime(`${pad(bestTime.hour)}:00`);
    setShowCustomSchedule(true);
  };

  const selectedChannelAccounts = useMemo(
    () =>
      Array.from(
        new Map(selectedTargets.map((t) => [t.account.id, t.account])).values()
      ),
    [selectedTargets]
  );

  useEffect(() => {
    if (selectedChannelAccounts.length > 0) {
      if (!activeNetworkAccountId || !selectedChannelAccounts.some((a) => a.id === activeNetworkAccountId)) {
        setActiveNetworkAccountId(selectedChannelAccounts[0].id);
      }
      if (!activePreviewAccountId || !selectedChannelAccounts.some((a) => a.id === activePreviewAccountId)) {
        setActivePreviewAccountId(selectedChannelAccounts[0].id);
      }
    }
  }, [selectedChannelAccounts, activeNetworkAccountId, activePreviewAccountId]);

  const togglePlatform = (id) => {
    setSelectedPlatforms((prev) =>
      prev.includes(id) ? prev.filter((p) => p !== id) : [...prev, id]
    );
  };

  const handleSelectAllTargets = () => {
    if (selectedPlatforms.length === publishingTargets.length) {
      setSelectedPlatforms([]);
    } else {
      setSelectedPlatforms(publishingTargets.map((t) => t.id));
    }
  };

  const runAiCaption = async ({
    assetId = mediaId,
    assetUrl = mediaUrl,
    tone = aiTone,
    isAutoFill = false,
  } = {}) => {
    const activePlatformName = activePreviewAccountId
      ? getChannelConfig(uniqueAccounts.find((a) => a.id === activePreviewAccountId)?.platform)?.name
      : selectedChannelAccounts[0]
        ? getChannelConfig(selectedChannelAccounts[0].platform)?.name
        : 'Instagram Reel';

    if (!assetId && !assetUrl && !photoNote.trim() && !locationTag.trim()) {
      setAiCaptionError('Upload a photo or video, or describe your post in a few words.');
      showToast('Upload media or enter a caption topic first.', 'info');
      return;
    }

    setIsGeneratingCaption(true);
    setAiCaptionError('');
    try {
      const data = await aiService.generateCaption({
        media_id: assetId,
        media_url: !assetId ? assetUrl : null,
        topic: photoNote.trim() || locationTag.trim(),
        tone,
        platform: activePlatformName || 'Instagram Reel',
      });
      const tags = Array.isArray(data?.hashtags) ? data.hashtags : [];
      setCaptionVariations(
        (Array.isArray(data?.variations) ? data.variations : []).map((v) => ({
          text: (v.hashtags || []).length ? `${v.caption}\n\n${v.hashtags.join(' ')}` : v.caption,
          score: v.viral_score ?? v.score ?? null,
        }))
      );
      const fullCopy = tags.length > 0 ? `${data.caption}\n\n${tags.join(' ')}` : (data?.caption || '');
      if (fullCopy) {
        if (!isAutoFill || !captionRef.current.trim()) {
          if (customizePerNetwork && activeNetworkAccountId && !isAutoFill) {
            setPerChannelCaptions((prev) => ({
              ...prev,
              [String(activeNetworkAccountId)]: fullCopy,
            }));
          } else {
            setCaption(fullCopy);
          }
        }
      }
      setAiCaptionMeta({
        viralScore: data?.viral_score ?? data?.engagement_score ?? null,
        tone,
        framesAnalyzed: data?.media_frames_analyzed || 0,
        brandVoiceApplied: Boolean(data?.brand_voice_applied),
        engine: data?.ai_engine || 'builtin',
        imageUnderstood: Boolean(data?.image_understood),
      });
      showToast(
        isAutoFill ? 'AI caption & hashtags auto-filled from media!' : 'AI caption generated!',
        'success'
      );
    } catch (err) {
      const msg = formatAiError(err);
      setAiCaptionError(msg);
      showToast(msg, 'error');
    } finally {
      setIsGeneratingCaption(false);
    }
  };

  const handleMediaFile = async (file) => {
    if (!file) return;
    setIsUploadingMedia(true);
    setUploadProgress(20);
    setMediaUploadError('');
    setAiCaptionError('');

    // Instant local preview in 0ms so user sees image immediately
    const isVideo = file.type.startsWith('video');
    const localUrl = URL.createObjectURL(file);
    setMediaUrl((prev) => prev || localUrl);
    setMediaType(isVideo ? 'video' : 'image');
    setMediaName(file.name);
    if (isVideo) setAspectRatio('9:16');

    try {
      const data = await contentService.uploadMedia(file, file.name, 'composer', (evt) => {
        if (evt.total) {
          setUploadProgress(Math.round((evt.loaded * 100) / evt.total));
        }
      });
      const normalized = applySelectedMediaAsset(data);

      // Instantly clear uploading state so it doesn't linger at 100%
      setIsUploadingMedia(false);
      setUploadProgress(null);
      showToast(`Uploaded ${file.name}`, 'success');

      if (normalized?.id) {
        // Run AI caption generator asynchronously in the background
        runAiCaption({
          assetId: normalized.id,
          assetUrl: normalized.fileUrl,
          tone: aiTone,
          isAutoFill: true,
        }).catch((err) => {
          console.warn('Auto AI caption generation notice:', err);
        });
      }
    } catch (err) {
      const errMsg = formatMediaError(err);
      setMediaUploadError(errMsg);
      showToast(errMsg, 'error');
    } finally {
      setIsUploadingMedia(false);
      setUploadProgress(null);
    }
  };

  // ---- several photos/videos in one post
  const MAX_ITEMS = 10;
  const allMedia = useMemo(() => {
    const list = [];
    if (mediaUrl) list.push({ key: `p-${mediaId || 'local'}`, id: mediaId, url: mediaUrl, type: mediaType, poster: mediaThumbnail, raw: primaryRaw });
    extraMedia.forEach((raw) => {
      const n = normalizeMediaAsset(raw);
      if (n) list.push({ key: `e-${n.id}`, id: n.id, url: n.fileUrl, type: n.fileType, poster: n.thumbnailUrl, raw });
    });
    return list;
  }, [mediaUrl, mediaId, mediaType, mediaThumbnail, primaryRaw, extraMedia]);
  const allMediaIds = allMedia.map((m) => m.id).filter(Boolean);

  const addExtraFiles = async (files) => {
    const room = MAX_ITEMS - allMedia.length;
    const list = Array.from(files || []).slice(0, Math.max(0, room));
    if (Array.from(files || []).length > list.length) showToast(`A post can have up to ${MAX_ITEMS} photos or videos.`, 'info');
    for (const file of list) {
      setIsUploadingMedia(true);
      try {
        const data = await contentService.uploadMedia(file, file.name, 'composer');
        if (!mediaId && !extraMedia.length && list[0] === file && !mediaUrl) {
          applySelectedMediaAsset(data);
        } else {
          setExtraMedia((prev) => [...prev, data].slice(0, MAX_ITEMS - 1));
        }
      } catch (err) {
        showToast(formatMediaError(err), 'error');
      } finally {
        setIsUploadingMedia(false);
      }
    }
  };

  const clearPrimary = () => {
    setPrimaryRaw(null);
    setMediaId(null);
    setMediaUrl('');
    setMediaThumbnail('');
    setMediaFrames([]);
    setMediaName('');
    setMediaType('image');
  };

  const setOrder = (list) => {
    const raws = list.map((m) => m.raw).filter(Boolean);
    if (!raws.length) { clearPrimary(); setExtraMedia([]); return; }
    applySelectedMediaAsset(raws[0]);
    setExtraMedia(raws.slice(1));
  };

  // ---- crop a photo so the subject sits where you want in 1:1 / 4:5 / 9:16
  const [cropIndex, setCropIndex] = useState(null);
  const [cropRatio, setCropRatio] = useState('1:1');
  const [cropTab, setCropTab] = useState('crop');
  const [cropping, setCropping] = useState(false);
  // cropped photo id -> the original photo, so a crop can be removed (or redone from the full photo)
  const [cropOriginals, setCropOriginals] = useState({});
  const editInfo = (item) => (item?.id ? cropOriginals[String(item.id)] : null);   // {orig, edits, ratio}
  const originalOf = (item) => editInfo(item)?.orig || null;
  const assetFromItem = (item) => item.raw || { id: item.id, file_url: item.url, thumbnail_url: item.poster || item.url, file_type: 'image', filename: 'photo.jpg' };
  const replaceMediaAt = (index, raw) => {
    if (index === 0) applySelectedMediaAsset(raw);
    else setExtraMedia((prev) => prev.map((r0, i) => (i === index - 1 ? raw : r0)));
  };
  const removeCrop = (index) => {
    const item = allMedia[index];
    const orig = originalOf(item);
    if (!orig) return;
    replaceMediaAt(index, orig);
    setCropIndex(null);
    showToast('Edits removed. The original photo is back.', 'success');
  };
  const openCrop = (index, ratio, tab = 'crop') => {
    setCropTab(tab);
    const item = allMedia[index];
    if (!item) return;
    if (item.type !== 'image') { showToast('Only photos can be edited. Videos keep their own shape.', 'info'); return; }
    if (!item.id) { showToast('Please wait until the photo has finished uploading.', 'info'); return; }
    setCropRatio(ratio || editInfo(item)?.ratio || (editInfo(item) ? 'original' : aspectRatio) || '1:1');
    setCropIndex(index);
  };
  const applyCrop = async (box) => {
    const item = allMedia[cropIndex];
    if (!item?.id) return;
    const orig = originalOf(item) || assetFromItem(item);   // always crop from the full original photo
    setCropping(true);
    try {
      const { data } = await api.post(`/api/media/${orig.id}/crop/`, { x: box.x, y: box.y, w: box.w, h: box.h, edits: box.edits });
      setCropOriginals((prev) => ({ ...prev, [String(data.id)]: { orig, edits: box.edits, ratio: box.ratio || 'original' } }));
      replaceMediaAt(cropIndex, data);
      if (['1:1', '4:5', '9:16'].includes(box.ratio)) setAspectRatio(box.ratio);
      setCropIndex(null);
      showToast('Photo updated. The original is still in your Content Library.', 'success');
    } catch (err) {
      showToast(err?.response?.data?.error || 'Could not crop the photo. Please try again.', 'error');
    } finally {
      setCropping(false);
    }
  };

  const removeMediaAt = (index) => {
    setUserTags((prev) => prev.filter((t) => t.media_index !== index)
      .map((t) => (t.media_index > index ? { ...t, media_index: t.media_index - 1 } : t)));
    if (index === 0) {
      if (extraMedia.length) {
        applySelectedMediaAsset(extraMedia[0]);
        setExtraMedia((prev) => prev.slice(1));
      } else {
        clearPrimary();
      }
      return;
    }
    setExtraMedia((prev) => prev.filter((_, k) => k !== index - 1));
  };

  const moveMedia = (index, dir) => {
    const to = index + dir;
    if (to < 0 || to >= allMedia.length || allMedia.some((m) => !m.raw)) return;
    const list = [...allMedia];
    [list[index], list[to]] = [list[to], list[index]];
    setUserTags((prev) => prev.map((t) => {
      if (t.media_index === index) return { ...t, media_index: to };
      if (t.media_index === to) return { ...t, media_index: index };
      return t;
    }));
    setOrder(list);
  };

  // ---- song (Instagram Audio API)
  const songAccount = useMemo(
    () => selectedChannelAccounts.find((a) => a.platform === 'instagram')
      || uniqueAccounts.find((a) => a.platform === 'instagram') || null,
    [selectedChannelAccounts, uniqueAccounts]
  );

  const songReqRef = useRef(0);
  const [lastSongResult, setLastSongResult] = useState('');   // did Instagram add the last song we sent?
  const searchSongs = async (q, opts = {}) => {
    if (!songAccount) return;
    const reqId = ++songReqRef.current;
    setSongLoading(true);
    setSongError('');
    setSongNote('');
    try {
      const params = opts.original ? { type: 'original_sound', q: q || undefined } : (q ? { q } : { browse: 1 });
      const res = await api.get(`/api/accounts/${songAccount.id}/audio/`, { params });
      if (reqId === songReqRef.current) {
        setSongResults(res.data?.songs || []);
        if (res.data && 'last_song_result' in res.data) setLastSongResult(res.data.last_song_result || '');
        const also = (res.data?.searched_as || []).slice(1);
        setSongNote(res.data?.note || (also.length ? `Also searched: ${also.join(', ')}` : ''));
      }
    } catch (err) {
      if (reqId === songReqRef.current) {
        setSongResults([]);
        setSongError(err?.response?.data?.detail || 'Could not load songs from Instagram.');
      }
    } finally {
      if (reqId === songReqRef.current) setSongLoading(false);
    }
  };

  const [songChip, setSongChip] = useState('foryou');

  // Esc closes the Tag people / Song pop-ups
  useEffect(() => {
    if (!tagModalOpen && !songModalOpen) return undefined;
    const onKey = (e) => {
      if (e.key !== 'Escape') return;
      if (tagModalOpen) { setTagModalOpen(false); setPendingTag(null); }
      else { stopSongPreview(); setSongModalOpen(false); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [tagModalOpen, songModalOpen]);
  const SONG_CHIPS = [
    { id: 'foryou', label: 'For you' },
    { id: 'trending', label: 'Trending', q: '' },
    { id: 'tamil', label: 'Tamil', q: 'tamil' },
    { id: 'hindi', label: 'Hindi', q: 'hindi' },
    { id: 'english', label: 'English', q: 'english' },
    { id: 'telugu', label: 'Telugu', q: 'telugu' },
    { id: 'malayalam', label: 'Malayalam', q: 'malayalam' },
    { id: 'kannada', label: 'Kannada', q: 'kannada' },
    { id: 'love', label: 'Love', q: 'love' },
    { id: 'party', label: 'Party', q: 'party' },
    { id: 'devotional', label: 'Devotional', q: 'devotional' },
    { id: 'instrumental', label: 'Instrumental', q: 'instrumental' },
    { id: 'original', label: 'Original audio', original: true },
  ];
  const pickSongChip = (chip) => {
    setSongChip(chip.id);
    setSongQuery('');
    if (chip.id === 'foryou') searchSongs('');
    else if (chip.original) searchSongs('', { original: true });
    else if (chip.id === 'trending') {
      // plain trending list (no browse merge)
      const reqId = ++songReqRef.current;
      setSongLoading(true); setSongError('');
      api.get(`/api/accounts/${songAccount.id}/audio/`)
        .then((res) => { if (reqId === songReqRef.current) setSongResults(res.data?.songs || []); })
        .catch((err) => { if (reqId === songReqRef.current) { setSongResults([]); setSongError(err?.response?.data?.detail || 'Could not load songs from Instagram.'); } })
        .finally(() => { if (reqId === songReqRef.current) setSongLoading(false); });
    } else searchSongs(chip.q);
  };

  // live search while typing; Enter / Search button searches right away
  const songTimerRef = useRef(null);
  const songTypedRef = useRef('');
  const submitSongSearch = () => {
    clearTimeout(songTimerRef.current);
    const q = songQuery.trim();
    songTypedRef.current = q;
    setSongChip(q ? '' : 'foryou');
    searchSongs(q);
  };
  useEffect(() => {
    if (!songModalOpen) return undefined;
    const q = songQuery.trim();
    if (!q) return undefined;
    if (songTypedRef.current === q) return undefined; // already searched with Enter
    const t = setTimeout(() => { songTypedRef.current = q; setSongChip(''); searchSongs(q, { original: songChip === 'original' }); }, 450);
    songTimerRef.current = t;
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [songQuery, songModalOpen]);

  const [songPartBusy, setSongPartBusy] = useState(false);
  // Instagram song -> keep a copy so the exact part (from - to) can be chosen; it is mixed into the Reel
  const chooseSongPart = async () => {
    if (!song?.preview_url) return;
    setSongPartBusy(true);
    try {
      const res = await api.post('/api/media/audio/instagram/', {
        url: song.preview_url, title: song.title, artist: song.artist, cover: song.cover, audio_id: song.id,
      });
      stopSongPreview();
      setSong({ ...res.data, start_ms: 0, clip_ms: Math.min(30000, res.data.duration_ms || 30000) });
      setPhotoSongMode('reel');
      if (allMedia.length > 1) setIgFormat('reel');
    } catch (err) {
      showToast(err?.response?.data?.error || 'Could not get this song to choose a part.', 'error');
    } finally {
      setSongPartBusy(false);
    }
  };

  const uploadOwnAudio = async (file) => {
    if (!file) return;
    setOwnUploading(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const { data } = await api.post('/api/media/audio/', fd, { headers: { 'Content-Type': 'multipart/form-data' } });
      setOwnAudios((prev) => [data, ...prev]);
      stopSongPreview();
      setSong({ ...data, start_ms: 0, clip_ms: Math.min(30000, data.duration_ms || 30000) });
      setSongModalOpen(false);
      showToast('Audio added. Drag the coloured box to choose which part plays.', 'success');
    } catch (err) {
      showToast(err?.response?.data?.error || 'Could not upload this audio file.', 'error');
    } finally {
      setOwnUploading(false);
    }
  };

  const openSongPicker = () => {
    setSongModalOpen(true);
    if (!songResults.length) { setSongChip('foryou'); searchSongs(''); }
  };

  const stopSongPreview = () => {
    songAudioRef.current?.pause();
    setPlayingSongId(null);
  };

  const togglePreview = (s) => {
    if (!s.preview_url) return;
    if (playingSongId === s.id) { stopSongPreview(); return; }
    const el = songAudioRef.current;
    if (el) {
      if (el.getAttribute('data-song') !== String(s.id)) {
        el.src = s.preview_url;
        el.setAttribute('data-song', String(s.id));
        setSongTime(0);
        setSongLen((s.duration_ms || 0) / 1000);
      }
      el.play().catch(() => showToast('Could not play this song preview.', 'error'));
      setPlayingSongId(s.id);
    }
  };
  const seekSong = (s, sec) => {
    const el = songAudioRef.current;
    if (!el || !s.preview_url) return;
    if (el.getAttribute('data-song') !== String(s.id)) togglePreview(s);
    try { el.currentTime = Math.max(0, sec); setSongTime(el.currentTime); } catch { /* not loaded yet */ }
  };
  const SongBar = ({ s }) => {
    const active = songAudioRef.current?.getAttribute('data-song') === String(s.id);
    const len = active && songLen ? songLen : (s.duration_ms || 0) / 1000;
    const t = active ? songTime : 0;
    return (
      <div className="flex items-center gap-2 mt-1">
        <span className="text-[10.5px] tabular-nums text-on-surface-variant w-8 text-right">{fmtDuration(t * 1000)}</span>
        <input type="range" min="0" max={Math.max(1, Math.floor(len))} step="1" value={Math.min(Math.floor(t), Math.floor(len) || 1)}
          onChange={(e) => seekSong(s, Number(e.target.value))} aria-label={`Seek in ${s.title}`}
          className="flex-1 h-1 accent-[#0B7A4B] cursor-pointer" />
        <span className="text-[10.5px] tabular-nums text-on-surface-variant w-8">{fmtDuration(len * 1000)}</span>
      </div>
    );
  };

  const fmtDuration = (ms) => {
    const sec = Math.round((ms || 0) / 1000);
    return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`;
  };

  // Several photos + song: swipe post (Meta can't attach the song) unless "Reel" is chosen
  const severalMedia = allMedia.length > 1;
  // One photo + song: Reel that shows the photo still (same shape) with the song, or the photo only
  const singlePhoto = allMedia.length === 1 && allMedia[0]?.type !== 'video';
  const [photoSongMode, setPhotoSongMode] = useState('photo');   // a photo posts as a photo, like the Instagram app
  const songNotAdded = lastSongResult === 'ORIGINAL_SOUND' && song && song.kind !== 'own';
  // Instagram ignored the song last time: post the photo itself unless the user picks the Reel
  useEffect(() => { if (songNotAdded) setPhotoSongMode('photo'); }, [songNotAdded]);
  const songAsReel = !!song && (severalMedia ? igFormat === 'reel' : (!singlePhoto || photoSongMode === 'reel'));

  // ---- tag people / collaborators
  const cleanName = (v) => String(v || '').trim().replace(/^@+/, '').toLowerCase();
  const validName = (v) => /^[a-z0-9._]{1,30}$/.test(v);

  const typedCollab = cleanName(collabInput);
  const collabSuggestions = useMemo(() => {
    const own = new Set(selectedChannelAccounts.map((a) => cleanName(a.username || a.name)));
    return uniqueAccounts
      .filter((a) => a.platform === 'instagram')
      .map((a) => ({ username: cleanName(a.username || a.name), name: a.name || '', avatar: a.avatar || a.profile_picture_url || '', mine: true }))
      .filter((a) => a.username && !own.has(a.username) && !collaborators.includes(a.username)
        && (!typedCollab || a.username.includes(typedCollab) || a.name.toLowerCase().includes(typedCollab)));
  }, [uniqueAccounts, selectedChannelAccounts, collaborators, typedCollab]);

  const [collabLookup, setCollabLookup] = useState(null); // {username, found, name, avatar, followers, note} | 'loading'
  useEffect(() => {
    if (!showCollabs || !songAccount || !validName(typedCollab) || typedCollab.length < 3) { setCollabLookup(null); return undefined; }
    let cancelled = false;
    setCollabLookup('loading');
    const t = setTimeout(async () => {
      try {
        const res = await api.get(`/api/accounts/${songAccount.id}/users/lookup/`, { params: { username: typedCollab } });
        if (!cancelled) setCollabLookup(res.data || null);
      } catch {
        if (!cancelled) setCollabLookup({ username: typedCollab, found: false, note: '' });
      }
    }, 450);
    return () => { cancelled = true; clearTimeout(t); };
  }, [typedCollab, showCollabs, songAccount]);

  const addTag = () => {
    const name = cleanName(pendingName);
    if (!validName(name)) { showToast('Enter a valid Instagram username', 'info'); return; }
    setUserTags((prev) => [
      ...prev.filter((t) => !(t.media_index === tagIndex && t.username === name)),
      { username: name, x: pendingTag?.x ?? 0.5, y: pendingTag?.y ?? 0.5, media_index: tagIndex },
    ]);
    setPendingTag(null);
    setPendingName('');
  };

  const addCollaborator = (picked) => {
    const name = cleanName(typeof picked === 'string' ? picked : collabInput);
    if (!name) return;
    if (!validName(name)) { showToast('Enter a valid Instagram username', 'info'); return; }
    if (collaborators.includes(name)) { setCollabInput(''); return; }
    if (collaborators.length >= 3) { showToast('Instagram allows up to 3 collaborators', 'info'); return; }
    setCollaborators((prev) => [...prev, name]);
    setCollabInput('');
  };

  const handleImageUpload = (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (file) {
      handleMediaFile(file);
    }
  };

  const handleOpenLibraryPicker = async () => {
    const nextState = !libraryPickerOpen;
    setLibraryPickerOpen(nextState);
    if (!nextState) return;
    setLoadingLibrary(true);
    try {
      const assets = await contentService.getMediaFiles();
      setLibraryAssets(Array.isArray(assets) ? assets.slice(0, 12) : []);
    } catch (err) {
      showToast(formatMediaError(err), 'error');
      setLibraryAssets([]);
    } finally {
      setLoadingLibrary(false);
    }
  };

  const getCaptionForAccount = (accountId) => {
    if (customizePerNetwork && accountId && perChannelCaptions[String(accountId)] !== undefined) {
      return perChannelCaptions[String(accountId)];
    }
    return caption;
  };

  // Validate per-network constraints (e.g. Threads 500, Bluesky 300, IG media)
  const networkValidations = useMemo(() => {
    return selectedChannelAccounts.map((acc) => {
      const cfg = getChannelConfig(acc.platform);
      const text = getCaptionForAccount(acc.id) || '';
      const maxChars = cfg.constraints?.maxChars || 2200;
      const overLimit = text.length > maxChars;
      const missingMedia = cfg.constraints?.requiresMedia && !mediaUrl;
      return {
        account: acc,
        config: cfg,
        length: text.length,
        maxChars,
        overLimit,
        missingMedia,
        valid: !overLimit && !missingMedia,
      };
    });
  }, [selectedChannelAccounts, customizePerNetwork, perChannelCaptions, caption, mediaUrl]);

  const readyChecks = [
    { id: 'acc', ok: selectedPlatforms.length > 0, label: selectedPlatforms.length ? `${selectedPlatforms.length} account${selectedPlatforms.length === 1 ? '' : 's'} picked` : 'Pick an account' },
    {
      id: 'media',
      ok: !!mediaUrl && !isUploadingMedia,
      optional: !hasInstagramSelected,
      label: isUploadingMedia ? 'Uploading…' : mediaUrl ? `${allMedia.length} photo/video added` : hasInstagramSelected ? 'Add a photo or video (needed for Instagram)' : 'Photo or video (optional)',
    },
    { id: 'cap', ok: !!caption.trim() || Object.values(perChannelCaptions).some((c) => String(c || '').trim()), optional: true, label: caption.trim() ? 'Caption written' : 'Caption (optional)' },
    ...networkValidations.filter((v) => v.overLimit).map((v) => ({ id: `len-${v.account.id}`, ok: false, label: `Caption too long for ${v.config.name}` })),
  ].map((c) => ({ ...c, ok: c.ok || false }));

  const [songAsk, setSongAsk] = useState(null);   // dispatch type waiting for "song or photo?" answer
  const handleDispatch = async (dispatchType, opts = {}) => {
    const asReel = opts.asReel ?? songAsReel;
    if (selectedPlatforms.length === 0) {
      showToast('Pick at least one account in step 1 (Where to post).', 'error');
      return;
    }
    if (isUploadingMedia) {
      showToast('Please wait — your file is still uploading.', 'info');
      return;
    }
    if (hasInstagramSelected && !mediaUrl) {
      showToast('Instagram needs a photo or video. Add one in step 2.', 'error');
      return;
    }
    if (!mediaUrl && !caption.trim() && !Object.values(perChannelCaptions).some((c) => String(c || '').trim())) {
      showToast('Add a photo, a video or a caption before posting.', 'error');
      return;
    }
    if (song && !asReel && hasInstagramSelected && opts.asReel === undefined) {
      setSongAsk(dispatchType);   // a song is chosen but this is a photo post: ask before dropping the song
      return;
    }
    if (dispatchType === 'custom') {
      const when = new Date(`${customDate}T${customTime || '18:00'}:00`);
      if (Number.isNaN(when.getTime())) {
        showToast('Please pick a valid date and time.', 'error');
        return;
      }
      if (when.getTime() < Date.now() + 60 * 1000) {
        showToast('That time has already passed. Pick a time in the future, or use Share Now.', 'error');
        return;
      }
    }

    const invalidNetwork = networkValidations.find((v) => v.overLimit);
    if (invalidNetwork) {
      showToast(
        `${invalidNetwork.config.name} (${invalidNetwork.account.username}) exceeds ${invalidNetwork.maxChars} character limit (${invalidNetwork.length}).`,
        'error'
      );
      return;
    }

    const targetAccountIds = Array.from(new Set(selectedTargets.map((t) => t.account.id)));
    const targetNames = Array.from(new Set(selectedTargets.map((t) => t.handle)));
    const formatType = effectiveIgFormat;
    const resolvedPerChannel = {};
    if (customizePerNetwork) {
      targetAccountIds.forEach((aid) => {
        resolvedPerChannel[String(aid)] = getCaptionForAccount(aid);
      });
    }

    setIsSubmitting(true);
    setPublishedResult(null);

    const postMode = dispatchType === 'now' ? 'now' : 'schedule';
    if (dispatchType === 'now') {
      setStatusTone('info');
      setStatusMessage('Posting now… this can take up to a minute for videos.');
    }

    try {
      const scheduledIso =
        dispatchType === 'custom'
          ? new Date(`${customDate}T${customTime || '18:00'}:00`).toISOString()
          : undefined;

      const res = await schedulingService.createPost({
        mode: postMode,
        title: (caption || getCaptionForAccount(targetAccountIds[0])).slice(0, 60) || 'SocialSync Post',
        caption,
        location: locationTag,
        first_comment: firstComment.trim(),
        media_id: mediaId,
        media_ids: allMediaIds.length > 1 ? allMediaIds : undefined,
        media_url: mediaUrl,
        format_type: asReel ? 'reel' : formatType,
        audio: asReel ? song : undefined,
        user_tags: userTags,
        collaborators,
        location_id: locationId || '',
        account_ids: targetAccountIds,
        dispatch_type: dispatchType,
        scheduled_time: scheduledIso,
        per_channel_captions: resolvedPerChannel,
        timezone: userTz,
        post_id: draftId || undefined,
      });
      setDraftId(null); // the draft is now a scheduled/published post

      if (dispatchType === 'now') {
        const firstResult = res?.results?.[0];
        setPublishedResult({
          targets: targetNames.join(', '),
          permalink: firstResult?.permalink,
          postCount: res?.results?.length || targetAccountIds.length,
          summary: res?.message,
        });
        setStatusTone('success');
        setStatusMessage(res?.message || `Published to ${targetNames.join(', ')}!`);
        showToast(res?.message || `Published to ${targetNames.join(', ')}!`, 'success');
      } else {
        const confirmMsg =
          res?.confirmation?.confirmation_message ||
          `Scheduled across ${targetNames.join(', ')}.`;
        setStatusTone('success');
        setStatusMessage(confirmMsg);
        showToast(confirmMsg, 'success');
        setShowCustomSchedule(false);
        if (res?.confirmation) {
          setScheduleConfirmation({ ...res.confirmation, targets: targetNames.join(', '), scheduleId: res.schedule_id, postId: res.post_id });
        }
      }

      await fetchAccounts();
      await fetchHomeSummary();
    } catch (err) {
      const errMsg = err?.response?.data?.error || 'Could not dispatch post.';
      setStatusTone('error');
      setStatusMessage(errMsg);
      showToast(errMsg, 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSaveDraft = async () => {
    const clean = caption.trim();
    if (!clean && !mediaId && !mediaUrl) {
      showToast('Write a caption or attach media before saving a draft.', 'info');
      return;
    }
    setIsSubmitting(true);
    try {
      const res = await schedulingService.createPost({
        mode: 'draft',
        post_id: draftId || undefined,
        title: (clean.split('\n')[0] || mediaName || 'Draft Post').slice(0, 60),
        caption: clean,
        location: locationTag,
        first_comment: firstComment.trim(),
        media_id: mediaId,
        media_ids: allMediaIds.length > 1 ? allMediaIds : undefined,
        media_url: mediaUrl,
        audio: song || {},
        user_tags: userTags,
        collaborators,
        location_id: locationId || '',
        account_ids: selectedChannelAccounts.map((a) => a.id),
      });
      if (res?.id) setDraftId(res.id);
      setStatusTone('success');
      setStatusMessage('Draft saved. Find it anytime in Content Library or Calendar.');
      showToast('Draft saved to Content Library!', 'success');
      await fetchHomeSummary();
    } catch (err) {
      const errMsg = err?.response?.data?.error || 'Failed to save draft.';
      setStatusTone('error');
      setStatusMessage(errMsg);
      showToast(errMsg, 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="flex flex-col w-full space-y-space-lg">
      {/* Mobile Tab Switcher */}
      <div className="lg:hidden sticky top-0 z-30 -mx-4 sm:-mx-6 px-4 sm:px-6 py-2 bg-surface-container-lowest/95 backdrop-blur border-b border-outline-variant/20 flex items-center justify-between">
        <div className="grid grid-cols-2 p-1 bg-surface-container rounded-xl w-full">
          <button
            onClick={() => setMobileTab('edit')}
            className={`py-1.5 px-3 rounded-lg font-label-md text-label-md font-semibold flex items-center justify-center gap-1.5 transition-all ${mobileTab === 'edit' ? 'bg-surface-container-lowest text-on-surface shadow-xs' : 'text-on-surface-variant'
              }`}
          >
            <span className="material-symbols-outlined text-[16px] text-primary">edit_note</span>
            <span>Edit</span>
          </button>
          <button
            onClick={() => setMobileTab('preview')}
            className={`py-1.5 px-3 rounded-lg font-label-md text-label-md font-semibold flex items-center justify-center gap-1.5 transition-all ${mobileTab === 'preview' ? 'bg-surface-container-lowest text-on-surface shadow-xs' : 'text-on-surface-variant'
              }`}
          >
            <span className="material-symbols-outlined text-[16px] text-primary">smartphone</span>
            <span>Preview</span>
          </button>
        </div>
      </div>

      {/* Page Header (Full Width above workspace) - no extra gap from the hidden mobile tabs */}
      <div className="lg:!mt-0">
      <PageHeader
        title={<>Create Post</>}
        subtitle={<>Share to Instagram and Facebook.</>}
        actions={
          <NavLink
            to="/ai-caption-generator"
            className="inline-flex items-center gap-1.5 h-10 px-4 rounded-xl border border-outline-variant/50 bg-surface-container-lowest hover:bg-surface-container text-on-surface text-sm font-semibold transition-colors"
          >
            <span className="material-symbols-outlined text-[18px] text-primary">auto_awesome</span>
            <span>Open AI Caption Studio</span>
          </NavLink>
        }
      />
      </div>

      {/* Main 12-Column Split Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-space-lg items-start">
        {/* LEFT COLUMN: Composer Form (7 cols) */}
        <div className={`lg:col-span-7 flex flex-col space-y-space-lg ${mobileTab === 'preview' ? 'hidden lg:flex' : 'flex'}`}>

          {/* Publishing Targets Card */}
          <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-3">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <span className="flex items-center gap-2">
                <span className="w-6 h-6 rounded-full bg-primary text-on-primary text-[12px] font-bold flex items-center justify-center shrink-0">1</span>
                <span className="leading-tight">
                  <span className="block text-sm font-bold text-on-surface">Post to</span>
                </span>
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleSelectAllTargets}
                  className="font-caption text-caption text-primary hover:underline font-semibold cursor-pointer"
                >
                  {selectedPlatforms.length === publishingTargets.length ? 'Deselect All' : 'Select All'}
                </button>
                <span className="font-caption text-caption text-tertiary font-semibold flex items-center gap-1">
                  <span className="material-symbols-outlined text-[14px]">check_circle</span>
                  {selectedPlatforms.length} selected
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 max-h-72 overflow-y-auto p-0.5">
              {publishingTargets.length === 0 ? (
                <div className="col-span-full p-4 rounded-xl border border-dashed border-outline-variant/40 text-center space-y-2">
                  <p className="text-xs text-on-surface-variant">
                    {isAdmin
                      ? 'No channels connected yet. Connect any of your channels to queue or publish posts.'
                      : 'No accounts assigned to you yet. Ask your admin to assign an Instagram or Facebook account.'}
                  </p>
                  {isAdmin && <button
                    type="button"
                    onClick={() => openConnectChannelModal(null)}
                    className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-primary text-on-primary text-xs font-semibold cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[15px]">add_circle</span>
                    <span>Connect a New Channel</span>
                  </button>}
                </div>
              ) : (
                publishingTargets.map((target) => {
                  const isChecked = selectedPlatforms.includes(target.id);
                  const isReminder = target.account.publishing_mode === 'notification';
                  return (
                    <label
                      key={target.id}
                      title={target.handle}
                      className={`flex items-center gap-2.5 p-2.5 rounded-lg border cursor-pointer transition-all ${isChecked
                        ? 'border-primary-container bg-primary-fixed/20 shadow-xs'
                        : 'border-outline-variant/30 hover:bg-surface-container-low'
                        }`}
                    >
                      <input
                        type="checkbox"
                        checked={isChecked}
                        onChange={() => togglePlatform(target.id)}
                        className="w-4 h-4 rounded text-primary focus:ring-primary flex-shrink-0 cursor-pointer"
                      />
                      {(() => {
                        const pic = target.account.avatar || target.account.profile_picture_url || '';
                        const initial = String(target.handle || '?').replace(/^@+/, '')[0]?.toUpperCase() || '?';
                        return (
                          <span className="relative flex-shrink-0">
                            {pic ? (
                              <img src={pic} alt="" className="w-9 h-9 rounded-full object-cover border border-outline-variant/30"
                                onError={(e) => { e.currentTarget.style.display = 'none'; e.currentTarget.nextSibling.style.display = 'flex'; }} />
                            ) : null}
                            <span style={{ display: pic ? 'none' : 'flex' }}
                              className="w-9 h-9 rounded-full bg-primary/10 text-primary items-center justify-center text-[13px] font-bold">
                              {initial}
                            </span>
                            <span className="absolute -bottom-0.5 -right-0.5 rounded-full ring-2 ring-white bg-white">
                              <ChannelBrandIcon platform={target.platform} size={14} rounded="rounded-full" />
                            </span>
                          </span>
                        );
                      })()}
                      <div className="min-w-0 flex-1">
                        <p className="font-label-md text-label-md text-on-surface font-bold leading-snug break-all">
                          {target.handle}
                        </p>
                        <div className="flex items-center gap-1.5 mt-0.5">
                          <span
                            className={`px-1.5 py-px rounded text-[10px] font-bold ${isReminder ? 'bg-amber-500/15 text-amber-800' : 'bg-emerald-500/15 text-emerald-700'
                              }`}
                          >
                            {target.platform === 'instagram'
                              ? effectiveIgFormat === 'reel' ? 'Reel' : 'Post'
                              : 'Page'}
                          </span>
                          <span className="font-caption text-[11px] text-on-surface-variant">
                            {target.platform === 'instagram' ? 'Instagram' : 'Facebook'}{isReminder ? ' · Reminder' : ''}
                          </span>
                        </div>
                      </div>
                    </label>
                  );
                })
              )}
            </div>

            {hasInstagramSelected && mediaType === 'video' && (
              <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-outline-variant/25">
                <div className="text-xs font-semibold text-on-surface">Post video as</div>
                <div className="inline-flex p-0.5 rounded-lg bg-surface-container border border-outline-variant/30">
                  {[
                    { id: 'auto', label: 'Auto' },
                    { id: 'feed', label: 'Post' },
                    { id: 'reel', label: 'Reel' },
                  ].map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setIgFormat(opt.id)}
                      className={`px-3 py-1 rounded-md text-xs font-semibold cursor-pointer ${igFormat === opt.id ? 'bg-surface-container-lowest text-primary shadow-xs' : 'text-on-surface-variant hover:text-on-surface'
                        }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Media Canvas Card */}
          <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-4">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <div className="flex items-center gap-2">
                <span className="flex items-center gap-2">
                  <span className="w-6 h-6 rounded-full bg-primary text-on-primary text-[12px] font-bold flex items-center justify-center shrink-0">2</span>
                  <span className="leading-tight">
                    <span className="block text-sm font-bold text-on-surface">Photo or video</span>
                  </span>
                </span>
                {isUploadingMedia && (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-primary/10 text-primary text-[11px] font-semibold">
                    <span className="material-symbols-outlined text-[13px] animate-spin">progress_activity</span>
                    <span>Uploading {uploadProgress ?? 0}%</span>
                  </span>
                )}
              </div>
            </div>

            {mediaUploadError && (
              <div className="p-2.5 rounded-xl bg-error-container/30 border border-error/30 text-xs text-error flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="material-symbols-outlined text-[16px] flex-shrink-0">error</span>
                  <span className="truncate">{mediaUploadError}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setMediaUploadError('')}
                  className="text-xs font-bold hover:underline cursor-pointer flex-shrink-0"
                >
                  Dismiss
                </button>
              </div>
            )}

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setIsDragging(false);
                const dropped = Array.from(e.dataTransfer.files || []);
                if (!dropped.length) return;
                if (!mediaUrl) {
                  handleMediaFile(dropped[0]);
                  if (dropped.length > 1) addExtraFiles(dropped.slice(1));
                } else {
                  addExtraFiles(dropped);
                }
              }}
              className={`relative group rounded-xl overflow-hidden border transition-colors bg-surface-container min-h-56 max-h-[480px] flex items-center justify-center ${isDragging ? 'border-primary ring-2 ring-primary/25 bg-primary/5' : 'border-outline-variant/30'
                }`}
            >
              <input
                ref={fileInputRef}
                type="file"
                onChange={handleImageUpload}
                accept="image/*,video/*"
                className="hidden"
              />

              {mediaUrl ? (
                <>
                  {mediaType === 'video' ? (
                    <video
                      src={mediaUrl}
                      poster={mediaThumbnail || undefined}
                      controls
                      onLoadedMetadata={(e) => pickRatioFromSize(e.currentTarget.videoWidth, e.currentTarget.videoHeight)}
                      className="w-full max-h-[460px] object-contain bg-neutral-900/90"
                    />
                  ) : (
                    <img
                      alt={mediaName || 'Creative preview'}
                      className="w-full max-h-[460px] object-contain bg-surface-container"
                      src={mediaUrl}
                      onLoad={(e) => pickRatioFromSize(e.currentTarget.naturalWidth, e.currentTarget.naturalHeight)}
                    />
                  )}
                  <div className="absolute top-2.5 right-2.5 flex items-center gap-2 opacity-95 sm:opacity-0 sm:group-hover:opacity-100 transition-opacity">
                    {mediaType === 'image' && (
                      <button
                        type="button"
                        onClick={() => openCrop(0)}
                        className="px-3 py-1.5 rounded-lg bg-primary text-on-primary font-label-md text-label-md font-semibold cursor-pointer shadow-sm inline-flex items-center gap-1"
                      >
                        <span className="material-symbols-outlined text-[16px]">tune</span>Edit photo
                      </button>
                    )}
                    {mediaType === 'image' && originalOf(allMedia[0]) && (
                      <button
                        type="button"
                        onClick={() => removeCrop(0)}
                        title="Go back to the full original photo"
                        className="px-3 py-1.5 rounded-lg bg-white/95 text-on-surface font-label-md text-label-md font-semibold cursor-pointer hover:bg-white shadow-sm inline-flex items-center gap-1"
                      >
                        <span className="material-symbols-outlined text-[16px]">undo</span>Remove edits
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      className="px-3 py-1.5 rounded-lg bg-white/95 text-on-surface font-label-md text-label-md font-semibold cursor-pointer hover:bg-white shadow-sm transition-colors"
                    >
                      Replace
                    </button>
                    <button
                      type="button"
                      onClick={() => { setPickerMode('replace'); handleOpenLibraryPicker(); }}
                      className="px-3 py-1.5 rounded-lg bg-white/95 text-on-surface font-label-md text-label-md font-semibold cursor-pointer hover:bg-white shadow-sm transition-colors"
                    >
                      From Library
                    </button>
                    <button
                      type="button"
                      onClick={() => removeMediaAt(0)}
                      title="Remove media"
                      className="p-1.5 rounded-lg bg-white/95 text-error hover:bg-white shadow-sm cursor-pointer"
                    >
                      <span className="material-symbols-outlined text-[18px]">delete</span>
                    </button>
                  </div>
                </>
              ) : (
                <div className="w-full p-6 flex flex-col items-center justify-center text-center space-y-3">
                  <div className="w-12 h-12 rounded-2xl bg-primary/10 text-primary flex items-center justify-center">
                    <span className="material-symbols-outlined text-[24px]">
                      {isUploadingMedia ? 'hourglass_top' : 'cloud_upload'}
                    </span>
                  </div>
                  <div className="space-y-1">
                    <p className="font-label-md text-sm font-bold text-on-surface">
                      {isDragging ? 'Drop here to upload' : 'Drag photos or a video here'}
                    </p>
                    <p className="text-xs text-on-surface-variant">
                      JPG, PNG or WEBP up to 15 MB · MP4, MOV or WEBM up to 100 MB. We’ll suggest a caption automatically.
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
                    <button
                      type="button"
                      disabled={isUploadingMedia}
                      onClick={() => fileInputRef.current?.click()}
                      className="px-3.5 py-2 rounded-lg bg-primary-container text-on-primary-container font-label-md text-xs font-semibold hover:bg-primary transition-colors cursor-pointer disabled:opacity-50"
                    >
                      Upload from computer
                    </button>
                    <button
                      type="button"
                      onClick={() => { setPickerMode('replace'); handleOpenLibraryPicker(); }}
                      className="px-3.5 py-2 rounded-lg bg-surface-container-lowest border border-outline-variant/40 text-on-surface font-label-md text-xs font-semibold hover:bg-surface-container transition-colors cursor-pointer"
                    >
                      Choose from Library
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Several photos/videos in one post */}
            <input
              ref={addMoreInputRef}
              type="file"
              multiple
              accept="image/*,video/*"
              className="hidden"
              onChange={(e) => { const f = Array.from(e.target.files || []); e.target.value = ''; addExtraFiles(f); }}
            />
            {mediaUrl && (
              <div className="space-y-1.5">
                <div className="flex items-center gap-2 overflow-x-auto pb-1">
                  {allMedia.map((m, k) => (
                    <div key={m.key} className={`relative flex-shrink-0 w-16 h-16 rounded-lg overflow-hidden border-2 ${k === 0 ? 'border-primary' : 'border-outline-variant/40'} bg-surface-container group/thumb`}>
                      {m.type === 'video'
                        ? (m.poster ? <img src={m.poster} alt="" className="w-full h-full object-cover" /> : <video src={m.url} muted className="w-full h-full object-cover" />)
                        : <img src={m.url} alt="" className="w-full h-full object-cover" />}
                      <span className="absolute top-0.5 left-0.5 min-w-4 h-4 px-1 rounded bg-black/60 text-white text-[9.5px] font-bold flex items-center justify-center">{k + 1}</span>
                      {m.type === 'image' && allMedia.length <= 1 ? null : m.type === 'image' && (
                        <button type="button" onClick={() => openCrop(k)} aria-label={`Crop item ${k + 1}`} title="Crop"
                          className="absolute bottom-0.5 left-1/2 -translate-x-1/2 h-4 px-1 rounded bg-black/65 text-white text-[9px] font-bold inline-flex items-center gap-0.5 cursor-pointer opacity-0 group-hover/thumb:opacity-100">
                          <span className="material-symbols-outlined text-[11px]">tune</span>Edit
                        </button>
                      )}
                      <button type="button" onClick={() => removeMediaAt(k)} aria-label={`Remove item ${k + 1}`} title="Remove"
                        className="absolute top-0.5 right-0.5 w-4 h-4 rounded-full bg-black/65 text-white flex items-center justify-center cursor-pointer">
                        <span className="material-symbols-outlined text-[12px]">close</span>
                      </button>
                      {allMedia.length > 1 && (
                        <span className="absolute bottom-0 inset-x-0 flex justify-between opacity-0 group-hover/thumb:opacity-100 transition-opacity">
                          <button type="button" disabled={k === 0} onClick={() => moveMedia(k, -1)} aria-label="Move left"
                            className="w-5 h-5 bg-black/60 text-white flex items-center justify-center disabled:opacity-0 cursor-pointer">
                            <span className="material-symbols-outlined text-[14px]">chevron_left</span>
                          </button>
                          <button type="button" disabled={k === allMedia.length - 1} onClick={() => moveMedia(k, 1)} aria-label="Move right"
                            className="w-5 h-5 bg-black/60 text-white flex items-center justify-center disabled:opacity-0 cursor-pointer">
                            <span className="material-symbols-outlined text-[14px]">chevron_right</span>
                          </button>
                        </span>
                      )}
                    </div>
                  ))}
                  {allMedia.length < MAX_ITEMS && (
                    <div className="flex-shrink-0 flex flex-col gap-1">
                      <button type="button" disabled={isUploadingMedia} onClick={() => addMoreInputRef.current?.click()}
                        className="h-[30px] px-2.5 rounded-lg border border-dashed border-primary/50 text-primary text-[11px] font-semibold hover:bg-primary/5 inline-flex items-center gap-1 cursor-pointer disabled:opacity-50">
                        <span className="material-symbols-outlined text-[15px]">add_photo_alternate</span>
                        {isUploadingMedia ? 'Uploading…' : 'Add photo'}
                      </button>
                      <button type="button" onClick={() => { setPickerMode('add'); if (!libraryPickerOpen) handleOpenLibraryPicker(); }}
                        className="h-[30px] px-2.5 rounded-lg border border-dashed border-outline-variant/60 text-on-surface-variant text-[11px] font-semibold hover:bg-surface-container inline-flex items-center gap-1 cursor-pointer">
                        <span className="material-symbols-outlined text-[15px]">photo_library</span>
                        From library
                      </button>
                    </div>
                  )}
                </div>
                <p className="text-[11px] text-on-surface-variant empty:hidden">
                  {songAsReel
                    ? `${allMedia.length} ${allMedia.length === 1 ? 'photo' : 'items'} + song → Instagram gets a Reel${singlePhoto ? ' that shows your photo still, in the same shape' : ''}${allMedia.length > 1 && !allMedia.some((m) => m.type === 'video') ? ' slideshow' : ''}. Facebook gets the ${allMedia.length > 1 ? 'photos' : 'photo'} without the song.`
                    : allMedia.length > 1
                      ? `${allMedia.length} items → Instagram carousel (swipe) and a Facebook multi-photo post. Use the arrows to change the order; item 1 is the cover.`
                      : ''}
                </p>
              </div>
            )}

            {/* Creative dock: every tool for the photo in one bar (like Instagram's editor) */}
            {mediaUrl && (
              <div className="space-y-2">
                <div className="flex gap-1 p-1.5 rounded-2xl bg-surface-container-low/70 border border-outline-variant/30 overflow-x-auto no-scrollbar">
                  {[
                    { id: 'audio', label: 'Music', icon: 'music_note', tile: '236 72 153', badge: song ? '♪' : null },
                    { id: 'text', label: 'Text', icon: 'title', tile: '59 130 246' },
                    { id: 'overlay', label: 'Sticker', icon: 'add_reaction', tile: '245 158 11' },
                    { id: 'filters', label: 'Filter', icon: 'auto_awesome', tile: '168 85 247' },
                    { id: 'adjust', label: 'Adjust', icon: 'tune', tile: '20 184 166' },
                    { id: 'crop', label: 'Crop', icon: 'crop', tile: '14 165 233' },
                    { id: 'tag', label: 'Tag', icon: 'person_add', tile: '16 185 129', badge: userTags.length || null },
                    { id: 'collab', label: 'Collab', icon: 'group_add', tile: '234 88 12', badge: collaborators.length || null, active: showCollabs },
                  ].map((tool) => {
                    const photoOnly = ['text', 'overlay', 'filters', 'adjust', 'crop'].includes(tool.id);
                    const disabled = (photoOnly && mediaType !== 'image') || (tool.id === 'audio' && !songAccount);
                    const run = () => {
                      if (tool.id === 'audio') openSongPicker();
                      else if (tool.id === 'tag') { setTagIndex(0); setPendingTag(null); setTagModalOpen(true); }
                      else if (tool.id === 'collab') setShowCollabs((v) => !v);
                      else openCrop(0, null, tool.id);
                    };
                    return (
                      <button key={tool.id} type="button" disabled={disabled} onClick={run}
                        title={disabled ? (photoOnly ? 'For photos only' : 'Pick an Instagram account to add music') : tool.label}
                        className={`group relative flex-1 min-w-[58px] flex flex-col items-center gap-1 py-2 rounded-xl transition-colors cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed ${tool.active ? 'bg-surface-container-lowest shadow-sm' : 'hover:bg-surface-container-lowest'}`}>
                        <span className={`icon-tile ${tool.active ? 'is-active' : ''}`} style={{ '--tile': tool.tile, width: 36, height: 36, borderRadius: 12 }}>
                          <span className="material-symbols-outlined">{tool.icon}</span>
                        </span>
                        <span className="text-[11px] font-semibold text-on-surface">{tool.label}</span>
                        {tool.badge && (
                          <span className="absolute top-1 right-2 min-w-[16px] h-4 px-1 rounded-full bg-primary text-on-primary text-[9.5px] font-bold flex items-center justify-center">{tool.badge}</span>
                        )}
                      </button>
                    );
                  })}
                </div>
                {userTags.length > 0 && (
                  <p className="text-[11.5px] text-on-surface-variant truncate px-1">
                    <span className="material-symbols-outlined text-[14px] align-[-3px] mr-1">sell</span>
                    {Array.from(new Set(userTags.map((t) => `@${t.username}`))).join(', ')}
                  </p>
                )}
                {showCollabs && (
                  <div className="p-3 rounded-xl border border-outline-variant/40 bg-surface-container-low/40 space-y-2">
                    <p className="text-[12px] text-on-surface-variant">
                      Invite up to 3 Instagram accounts. When they accept, the post appears on their profile too.
                    </p>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {collaborators.map((c) => (
                        <span key={c} className="inline-flex items-center gap-1 pl-2.5 pr-1 py-1 rounded-full bg-primary/10 text-primary text-[12px] font-semibold">
                          @{c}
                          <button type="button" onClick={() => setCollaborators((prev) => prev.filter((x) => x !== c))} aria-label={`Remove ${c}`}
                            className="w-4 h-4 rounded-full hover:bg-primary/20 flex items-center justify-center cursor-pointer">
                            <span className="material-symbols-outlined text-[13px]">close</span>
                          </button>
                        </span>
                      ))}
                    </div>
                    {collaborators.length < 3 && (
                      <div className="space-y-1.5">
                        <form onSubmit={(e) => { e.preventDefault(); addCollaborator(); }} className="flex items-center gap-1.5">
                          <div className="relative flex-1 max-w-xs">
                            <span className="absolute left-2.5 top-1/2 -translate-y-1/2 material-symbols-outlined text-[16px] text-on-surface-variant">search</span>
                            <input value={collabInput} onChange={(e) => setCollabInput(e.target.value)} placeholder="Search @username" autoComplete="off"
                              className="h-9 w-full pl-8 pr-2.5 rounded-lg border border-outline-variant/50 text-[13px] bg-white focus:outline-none focus:border-primary" />
                          </div>
                          <button type="submit" disabled={!validName(typedCollab)} className="h-9 px-3 rounded-lg bg-primary text-on-primary text-[12px] font-semibold cursor-pointer disabled:opacity-50">Add</button>
                        </form>
                        <div className="rounded-lg border border-outline-variant/40 bg-white divide-y divide-outline-variant/20 max-h-56 overflow-y-auto">
                          {typedCollab && validName(typedCollab) && !collaborators.includes(typedCollab)
                            && !collabSuggestions.some((x) => x.username === typedCollab) && (
                            <button type="button" onClick={() => addCollaborator(collabLookup?.found ? collabLookup.username : typedCollab)}
                              className="w-full flex items-center gap-2.5 px-3 py-2 text-left hover:bg-surface-container cursor-pointer">
                              {collabLookup && collabLookup !== 'loading' && collabLookup.found && collabLookup.avatar
                                ? <img src={collabLookup.avatar} alt="" className="w-8 h-8 rounded-full object-cover" />
                                : <span className="w-8 h-8 rounded-full bg-gradient-to-br from-fuchsia-500 to-amber-400 text-white flex items-center justify-center text-[13px] font-bold">{typedCollab[0]?.toUpperCase()}</span>}
                              <span className="min-w-0 flex-1">
                                <span className="block text-[13px] font-semibold text-on-surface truncate">
                                  @{collabLookup?.found ? collabLookup.username : typedCollab}
                                  {collabLookup?.found && <span className="material-symbols-outlined text-[14px] text-sky-500 align-[-2px] ml-1">verified</span>}
                                </span>
                                <span className="block text-[11px] text-on-surface-variant truncate">
                                  {collabLookup === 'loading' ? 'Checking Instagram…'
                                    : collabLookup?.found ? `${collabLookup.name || 'Instagram account'}${collabLookup.followers != null ? ` · ${Number(collabLookup.followers).toLocaleString()} followers` : ''}`
                                      : collabLookup?.note || 'Invite this username'}
                                </span>
                              </span>
                              <span className="text-[12px] font-semibold text-primary">Invite</span>
                            </button>
                          )}
                          {collabSuggestions.length > 0 && (
                            <p className="px-3 pt-2 pb-1 text-[10.5px] font-semibold uppercase tracking-wide text-on-surface-variant">Your accounts</p>
                          )}
                          {collabSuggestions.map((sug) => (
                            <button key={sug.username} type="button" onClick={() => addCollaborator(sug.username)}
                              className="w-full flex items-center gap-2.5 px-3 py-2 text-left hover:bg-surface-container cursor-pointer">
                              {sug.avatar
                                ? <img src={sug.avatar} alt="" className="w-8 h-8 rounded-full object-cover" />
                                : <span className="w-8 h-8 rounded-full bg-primary/15 text-primary flex items-center justify-center text-[13px] font-bold">{sug.username[0]?.toUpperCase()}</span>}
                              <span className="min-w-0 flex-1">
                                <span className="block text-[13px] font-semibold text-on-surface truncate">@{sug.username}</span>
                                <span className="block text-[11px] text-on-surface-variant truncate">{sug.name && sug.name !== sug.username ? sug.name : 'Connected in SocialSync'}</span>
                              </span>
                              <span className="text-[12px] font-semibold text-primary">Invite</span>
                            </button>
                          ))}
                          {!typedCollab && collabSuggestions.length === 0 && (
                            <p className="px-3 py-2.5 text-[12px] text-on-surface-variant">Type an Instagram username to search.</p>
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Music card */}
            {song ? (
              <div className="relative overflow-hidden rounded-2xl border border-outline-variant/35 bg-surface-container-lowest">
                <div className="absolute inset-0 opacity-[.10] pointer-events-none" aria-hidden
                  style={{ background: song.cover ? `center/cover url(${song.cover})` : 'linear-gradient(120deg,#ec4899,#a855f7,#12E88A)', filter: 'blur(24px)' }} />
                <div className="relative flex items-center gap-3 p-3">
                  {/* vinyl: spins while playing */}
                  <button type="button" onClick={() => togglePreview(song)} disabled={!song.preview_url}
                    title={song.preview_url ? (playingSongId === song.id ? 'Pause' : 'Listen') : 'No preview for this song'}
                    className="relative w-14 h-14 shrink-0 rounded-full cursor-pointer disabled:cursor-default">
                    <span className={`vinyl absolute inset-0 rounded-full ${playingSongId === song.id ? 'is-spinning' : ''}`}>
                      <span className="absolute inset-[30%] rounded-full overflow-hidden bg-gradient-to-br from-fuchsia-500 to-amber-400">
                        {song.cover && <img src={song.cover} alt="" className="w-full h-full object-cover" />}
                      </span>
                    </span>
                    {song.preview_url && (
                      <span className="absolute -right-1 -bottom-1 w-6 h-6 rounded-full bg-primary text-on-primary flex items-center justify-center shadow">
                        <span className="material-symbols-outlined text-[16px]" style={{ fontVariationSettings: "'FILL' 1" }}>{playingSongId === song.id ? 'pause' : 'play_arrow'}</span>
                      </span>
                    )}
                  </button>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      {playingSongId === song.id && <span className="eq" aria-hidden><i /><i /><i /><i /></span>}
                      <p className="text-[14px] font-bold text-on-surface truncate">{song.title}</p>
                    </div>
                    <p className="text-[12px] text-on-surface-variant truncate">
                      {song.artist}{song.duration_ms ? ` · ${fmtDuration(song.duration_ms)}` : ''}
                      {song.kind === 'own' ? ` · ${fmtDuration(song.start_ms || 0)}–${fmtDuration((song.start_ms || 0) + (song.clip_ms || 15000))}` : ''}
                    </p>
                    {!songAsReel && <p className="text-[11px] font-semibold text-rose-600 mt-0.5">Not on a photo post — pick “Reel with song” below</p>}
                    {song.preview_url && song.kind !== 'own' && <SongBar s={song} />}
                  </div>
                  <div className="flex flex-col gap-1.5 shrink-0">
                    <button type="button" onClick={openSongPicker}
                      className="h-8 px-3 rounded-lg bg-surface-container hover:bg-surface-container-high text-[12px] font-semibold text-on-surface inline-flex items-center gap-1 cursor-pointer">
                      <span className="material-symbols-outlined text-[16px]">swap_horiz</span>Change
                    </button>
                    <button type="button" onClick={() => { stopSongPreview(); setSong(null); }}
                      className="h-8 px-3 rounded-lg text-[12px] font-semibold text-on-surface-variant hover:text-error hover:bg-error-container/30 inline-flex items-center gap-1 cursor-pointer">
                      <span className="material-symbols-outlined text-[16px]">delete</span>Remove
                    </button>
                  </div>
                </div>
              </div>
            ) : (
              <div className="music-empty relative overflow-hidden rounded-2xl p-4 flex flex-col sm:flex-row sm:items-center gap-3">
                <div className="flex items-center gap-3 flex-1 min-w-0">
                  <span className="relative w-12 h-12 shrink-0 rounded-2xl bg-white/10 backdrop-blur flex items-center justify-center ring-1 ring-white/15">
                    <span className="eq eq-lg is-idle" aria-hidden><i /><i /><i /><i /><i /></span>
                  </span>
                  <div className="min-w-0">
                    <p className="text-[15px] font-bold text-white">Add music</p>
                    <p className="text-[12px] text-white/70 leading-snug">{songAccount ? 'Posts as a Reel with your song' : 'Pick an Instagram account first'}</p>
                  </div>
                </div>
                <div className="flex gap-2 shrink-0">
                  <button type="button" disabled={!songAccount} onClick={() => { setSongSource('instagram'); openSongPicker(); }}
                    className="h-9 px-3.5 rounded-xl bg-[#ffffff] text-[#0A0A0A] text-[12.5px] font-bold inline-flex items-center gap-1.5 hover:opacity-90 cursor-pointer disabled:opacity-50">
                    <span className="material-symbols-outlined text-[17px]">library_music</span>Instagram music
                  </button>
                  <button type="button" disabled={!songAccount} onClick={() => { setSongSource('own'); openSongPicker(); }}
                    className="h-9 px-3.5 rounded-xl bg-white/12 ring-1 ring-white/25 text-white text-[12.5px] font-semibold inline-flex items-center gap-1.5 hover:bg-white/20 cursor-pointer disabled:opacity-50">
                    <span className="material-symbols-outlined text-[17px]">upload</span>My audio
                  </button>
                </div>
              </div>
            )}
            {song && song.kind === 'own' && song.preview_url && (
              <div className="p-3 rounded-xl border border-primary/25 bg-primary/5 space-y-2">
                <p className="text-[12px] text-on-surface-variant leading-snug">
                  Choose from where to where: drag the song under the box, tap the circle for 15, 30, 60 or 90 seconds, and press play to hear it. Only this part plays in your Reel{song.source === 'instagram' ? ' (Instagram shows it as “Original audio” and may mute songs it finds copyrighted)' : ''}.
                </p>
                <AudioTrimmer
                  key={song.id}
                  src={song.preview_url}
                  durationMs={song.duration_ms}
                  startMs={song.start_ms || 0}
                  clipMs={song.clip_ms || 15000}
                  onChange={(v) => setSong((prev) => (prev ? { ...prev, ...v } : prev))}
                />
              </div>
            )}
            {song && song.kind !== 'own' && songAsReel && (
              <div className="p-3 rounded-xl border border-outline-variant/40 bg-surface-container-lowest space-y-2">
                {!allMedia.some((m) => m.type === 'video') && (
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[12px] font-semibold text-on-surface inline-flex items-center gap-1">
                      <span className="material-symbols-outlined text-[16px] text-primary">timer</span>Song length
                    </span>
                    {[15, 30, 60, 90].filter((sec) => !song.duration_ms || sec * 1000 <= song.duration_ms + 999 || sec === 15).map((sec) => {
                      const on = (song.clip_ms || 15000) === sec * 1000;
                      return (
                        <button key={sec} type="button" onClick={() => setSong((prev) => (prev ? { ...prev, clip_ms: sec * 1000 } : prev))}
                          className={`h-7 px-3 rounded-full text-[12px] font-semibold border cursor-pointer ${on ? 'bg-primary text-on-primary border-primary' : 'border-outline-variant/50 text-on-surface hover:bg-surface-container'}`}>
                          {sec}s
                        </button>
                      );
                    })}
                  </div>
                )}
                <p className="text-[11.5px] text-on-surface-variant leading-snug">
                  {allMedia.some((m) => m.type === 'video')
                    ? 'The song plays for the length of your video. '
                    : `Your Reel will be ${Math.round((song.clip_ms || 15000) / 1000)} seconds long, so the song plays for ${Math.round((song.clip_ms || 15000) / 1000)} seconds. `}
                  Instagram picks where its songs start (apps can’t tell it).
                </p>
              </div>
            )}
            {song && song.kind !== 'own' && (
              <div className="flex flex-wrap items-center gap-2 p-3 rounded-xl border border-primary/25 bg-primary/5">
                <span className="material-symbols-outlined text-[20px] text-primary">content_cut</span>
                <p className="flex-1 min-w-[180px] text-[12px] text-on-surface leading-snug">
                  <b>Choose from where to where</b> — hear the whole song and pick the part (15, 30, 60 or 90 s). It is added into your Reel.
                </p>
                <button type="button" onClick={chooseSongPart} disabled={!song.preview_url || songPartBusy}
                  title={song.preview_url ? '' : 'Instagram gave no audio for this song — pick another song or use My audio'}
                  className="h-8 px-3 rounded-lg bg-primary text-on-primary text-xs font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-50">
                  <span className={`material-symbols-outlined text-[16px] ${songPartBusy ? 'animate-spin' : ''}`}>{songPartBusy ? 'progress_activity' : 'tune'}</span>
                  {songPartBusy ? 'Getting song…' : 'Choose part'}
                </button>
              </div>
            )}
            {song && singlePhoto && (
              <div className="p-3 rounded-xl border border-amber-300/60 bg-amber-50 space-y-2">
                <p className="text-[12px] text-amber-900 leading-snug">
                  Only the Instagram app can put a song on a photo post. Apps like this one can add a song only to a Reel. Choose what to post:
                </p>
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { id: 'photo', icon: 'image', title: 'Photo post', sub: 'Posts as a photo, like the Instagram app · Meta doesn’t let apps add the song to it' },
                    { id: 'reel', icon: 'music_note', title: 'Reel with song', sub: song?.kind === 'own' ? 'Your photo stays still, same shape, with the part you chose' : 'Your photo stays still, same shape, with the song' },
                  ].map((opt) => {
                    const active = photoSongMode === opt.id;
                    return (
                      <button key={opt.id} type="button" onClick={() => setPhotoSongMode(opt.id)}
                        className={`text-left p-2.5 rounded-lg border cursor-pointer flex items-start gap-2 ${active ? 'border-primary bg-white ring-1 ring-primary' : 'border-outline-variant/50 bg-white/60 hover:bg-white'}`}>
                        <span className={`material-symbols-outlined text-[20px] ${active ? 'text-primary' : 'text-on-surface-variant'}`}>{opt.icon}</span>
                        <span className="min-w-0">
                          <span className="block text-[12.5px] font-semibold text-on-surface">{opt.title}</span>
                          <span className="block text-[11px] text-on-surface-variant">{opt.sub}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
                {songNotAdded && (
                  <p className="text-[11.5px] text-rose-700 leading-snug flex gap-1.5">
                    <span className="material-symbols-outlined text-[16px] flex-shrink-0">warning</span>
                    <span>Last time Instagram did <b>not</b> add the song to this account’s Reel (it showed “Original audio”), so “Reel with song” may post a silent video — use “Choose part” above so the song is added into the video. To have sound for sure, use <button type="button" onClick={() => { setSongSource('own'); setSongModalOpen(true); }} className="font-semibold underline cursor-pointer">My audio</button>.</span>
                  </p>
                )}
                {!songAsReel && (
                  <p className="text-[11px] text-amber-900/80">Tip: after it’s posted, open it in the Instagram app → ••• → Edit → add music, if Instagram offers it for that post.</p>
                )}
              </div>
            )}
            {song && severalMedia && (
              <div className="p-3 rounded-xl border border-amber-300/60 bg-amber-50 space-y-2">
                <p className="text-[12px] text-amber-900 leading-snug">
                  You have {allMedia.length} photos and a song. Meta doesn’t let apps add a song to a swipe post (only the Instagram app can), so choose how Instagram should get it:
                </p>
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { id: 'feed', icon: 'view_carousel', title: 'Swipe post', sub: `${allMedia.length} photos to swipe · no song` },
                    { id: 'reel', icon: 'movie', title: 'Reel with song', sub: 'Photos play one after another' },
                  ].map((opt) => {
                    const active = (opt.id === 'reel') === (igFormat === 'reel');
                    return (
                      <button key={opt.id} type="button" onClick={() => setIgFormat(opt.id)}
                        className={`text-left p-2.5 rounded-lg border cursor-pointer flex items-start gap-2 ${active ? 'border-primary bg-white ring-1 ring-primary' : 'border-outline-variant/50 bg-white/60 hover:bg-white'}`}>
                        <span className={`material-symbols-outlined text-[20px] ${active ? 'text-primary' : 'text-on-surface-variant'}`}>{opt.icon}</span>
                        <span className="min-w-0">
                          <span className="block text-[12.5px] font-semibold text-on-surface">{opt.title}</span>
                          <span className="block text-[11px] text-on-surface-variant">{opt.sub}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
                {!songAsReel && (
                  <p className="text-[11px] text-amber-900/80">Tip: after it’s posted, you can add the song yourself in the Instagram app if it offers “Add music” when editing the post.</p>
                )}
              </div>
            )}

            {mediaType === 'video' && mediaFrames.length > 0 && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-[11px] text-on-surface-variant">
                  <span className="font-semibold text-on-surface">Video frames used for the AI caption</span>
                  <span>{mediaFrames.length} frames ready for AI</span>
                </div>
                <div className="grid grid-cols-4 sm:grid-cols-5 gap-2">
                  {mediaFrames.map((frameUrl, idx) => (
                    <img
                      key={`${frameUrl}-${idx}`}
                      src={frameUrl}
                      alt={`Extracted frame ${idx + 1}`}
                      className="aspect-video w-full rounded-lg object-cover border border-outline-variant/30 bg-surface-container"
                    />
                  ))}
                </div>
              </div>
            )}

            {libraryPickerOpen && (
              <div className="p-3 rounded-xl bg-surface-container-low/70 border border-outline-variant/40 space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-on-surface">{pickerMode === 'add' && mediaUrl ? 'Add a photo or video to this post' : 'Pick from your Content Library'}</span>
                  <div className="flex items-center gap-3">
                    <NavLink to="/content-library" className="text-[11px] font-semibold text-primary hover:underline">
                      Open Full Library
                    </NavLink>
                    <button
                      type="button"
                      onClick={() => setLibraryPickerOpen(false)}
                      className="text-xs text-on-surface-variant hover:text-on-surface cursor-pointer"
                    >
                      Close
                    </button>
                  </div>
                </div>
                {loadingLibrary ? (
                  <p className="text-xs text-on-surface-variant">Loading media assets...</p>
                ) : libraryAssets.length === 0 ? (
                  <p className="text-xs text-on-surface-variant">Your library is empty. Upload a file from your computer instead.</p>
                ) : (
                  <div className="grid grid-cols-4 sm:grid-cols-6 gap-2">
                    {libraryAssets.map((item) => {
                      const norm = normalizeMediaAsset(item);
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            if (pickerMode === 'add' && mediaUrl) {
                              if (allMedia.some((m) => m.id === item.id)) { showToast('That file is already in this post.', 'info'); return; }
                              if (allMedia.length >= MAX_ITEMS) { showToast(`A post can have up to ${MAX_ITEMS} photos or videos.`, 'info'); return; }
                              setExtraMedia((prev) => [...prev, item]);
                              setLibraryPickerOpen(false);
                              return;
                            }
                            const selected = applySelectedMediaAsset(item);
                            setLibraryPickerOpen(false);
                            if (selected?.id && !captionRef.current.trim()) {
                              runAiCaption({ assetId: selected.id, assetUrl: selected.fileUrl, tone: aiTone, isAutoFill: true });
                            }
                          }}
                          className="relative aspect-square rounded-lg overflow-hidden border border-outline-variant/40 hover:border-primary cursor-pointer bg-surface-container"
                          title={norm.filename}
                        >
                          <img
                            src={norm.thumbnailUrl || norm.fileUrl}
                            alt={norm.filename}
                            className="w-full h-full object-cover"
                          />
                          {norm.fileType === 'video' && (
                            <span className="absolute bottom-1 right-1 px-1 py-0.5 rounded bg-black/65 text-white text-[9px] font-bold">
                              VIDEO
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Caption Editor Card + Buffer "Customize for each network" */}
          <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-3">
            <div className="flex items-center justify-between flex-wrap gap-2">
<span className="flex items-center gap-2">
                <span className="w-6 h-6 rounded-full bg-primary text-on-primary text-[12px] font-bold flex items-center justify-center shrink-0">3</span>
                <span className="leading-tight">
                  <span className="block text-sm font-bold text-on-surface">Caption</span>
                </span>
              </span>
              <div className="flex items-center gap-3 flex-wrap">
                {selectedChannelAccounts.length > 0 && (
                  <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-primary cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={customizePerNetwork}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        setCustomizePerNetwork(checked);
                        if (checked) {
                          const initMap = {};
                          selectedChannelAccounts.forEach((acc) => {
                            if (perChannelCaptions[String(acc.id)] === undefined) {
                              initMap[String(acc.id)] = caption;
                            }
                          });
                          setPerChannelCaptions((prev) => ({ ...initMap, ...prev }));
                        }
                      }}
                      className="rounded text-primary"
                    />
                    <span>Edit per account</span>
                  </label>
                )}
              </div>
            </div>

            {/* AI caption helper */}
            <div className="space-y-2">

              <div className="flex flex-col sm:flex-row gap-2">
                <input
                  type="text"
                  value={photoNote}
                  onChange={(e) => setPhotoNote(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      runAiCaption({ assetId: mediaId, assetUrl: mediaUrl, tone: aiTone, isAutoFill: false });
                    }
                  }}
                  placeholder="✨ Describe your post and let AI write it (optional)"
                  className="flex-1 min-w-0 h-9 px-3 rounded-lg bg-surface-container-lowest border border-outline-variant/40 text-sm text-on-surface placeholder:text-outline focus:outline-none focus:border-primary"
                />
                <button
                  type="button"
                  disabled={isGeneratingCaption}
                  onClick={() => runAiCaption({ assetId: mediaId, assetUrl: mediaUrl, tone: aiTone, isAutoFill: false })}
                  className="inline-flex items-center justify-center gap-1.5 h-9 px-4 rounded-lg bg-primary text-on-primary text-sm font-semibold hover:opacity-95 cursor-pointer disabled:opacity-50 whitespace-nowrap"
                >
                  <span className={`material-symbols-outlined text-[16px] ${isGeneratingCaption ? 'animate-spin' : ''}`}>
                    {isGeneratingCaption ? 'progress_activity' : 'auto_awesome'}
                  </span>
                  {isGeneratingCaption ? 'Writing…' : captionVariations.length ? 'Try again' : 'Write with AI'}
                </button>
              </div>

              {captionVariations.length > 1 && (
                <div className="space-y-1.5">
                  <p className="text-[11px] font-semibold text-on-surface-variant uppercase tracking-wide">Pick a caption</p>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                    {captionVariations.map((v, i) => {
                      const active = (caption || '').trim() === v.text.trim();
                      return (
                        <button
                          key={i}
                          type="button"
                          onClick={() => {
                            if (customizePerNetwork && activeNetworkAccountId) {
                              setPerChannelCaptions((p) => ({ ...p, [String(activeNetworkAccountId)]: v.text }));
                            } else {
                              setCaption(v.text);
                            }
                          }}
                          className={`text-left p-2.5 rounded-lg border text-xs leading-relaxed cursor-pointer transition-colors ${active
                            ? 'border-primary bg-surface-container-lowest ring-2 ring-primary/20'
                            : 'border-outline-variant/35 bg-surface-container-lowest hover:border-primary/50'
                            }`}
                        >
                          <span className="block mb-1">
                            <span className="font-semibold text-on-surface">Option {i + 1}</span>
                          </span>
                          <span className="line-clamp-3 text-on-surface-variant">{v.text.split('\n')[0]}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {aiCaptionMeta && aiCaptionMeta.engine !== 'gemini' && mediaUrl && (
                <p className="text-[11px] text-on-surface-variant flex items-start gap-1.5">
                  <span className="material-symbols-outlined text-[14px] text-amber-600 mt-px">info</span>
                  <span>
                    Tip: describe your post above for a better caption.
                  </span>
                </p>
              )}
            </div>

            {aiCaptionError && (
              <div className="p-2.5 rounded-xl bg-error-container/30 border border-error/30 text-xs text-error flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="material-symbols-outlined text-[16px] flex-shrink-0">warning</span>
                  <span className="truncate">{aiCaptionError}</span>
                </div>
                <button
                  type="button"
                  onClick={() => runAiCaption({ assetId: mediaId, assetUrl: mediaUrl, tone: aiTone, isAutoFill: false })}
                  className="text-xs font-bold hover:underline cursor-pointer flex-shrink-0"
                >
                  Retry
                </button>
              </div>
            )}

            {customizePerNetwork && selectedChannelAccounts.length > 0 && (
              <div className="flex items-center gap-1.5 flex-wrap pb-1">
                {selectedChannelAccounts.map((acc) => {
                  const cfg = getChannelConfig(acc.platform);
                  const active = activeNetworkAccountId === acc.id;
                  const len = (getCaptionForAccount(acc.id) || '').length;
                  const maxC = cfg.constraints?.maxChars || 2200;
                  return (
                    <button
                      key={acc.id}
                      type="button"
                      onClick={() => {
                        setActiveNetworkAccountId(acc.id);
                        setActivePreviewAccountId(acc.id);
                      }}
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${active
                        ? 'border-primary bg-primary/10 text-primary'
                        : 'border-outline-variant/40 text-on-surface-variant hover:bg-surface-container'
                        }`}
                    >
                      <ChannelBrandIcon platform={acc.platform} size={14} rounded="rounded" />
                      <span className="truncate max-w-[110px]">{acc.username}</span>
                      <span className={len > maxC ? 'text-error font-bold' : 'opacity-70'}>
                        {len}/{maxC}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}

            <textarea
              ref={captionBoxRef}
              rows={6}
              value={
                customizePerNetwork && activeNetworkAccountId
                  ? getCaptionForAccount(activeNetworkAccountId)
                  : caption
              }
              onChange={(e) => {
                const val = e.target.value;
                if (customizePerNetwork && activeNetworkAccountId) {
                  setPerChannelCaptions((prev) => ({
                    ...prev,
                    [String(activeNetworkAccountId)]: val,
                  }));
                } else {
                  setCaption(val);
                }
              }}
              className="w-full p-3.5 rounded-xl border border-outline-variant/30 bg-surface-container-low/40 text-on-surface placeholder:text-outline font-body-md text-body-md focus:outline-none focus:border-primary focus:bg-surface-container-lowest"
              placeholder="Write your post caption here or customize per channel..."
            />

            <div className="flex items-center gap-2 -mt-1">
              <EmojiPicker
                onPick={(em) => {
                  const el = captionBoxRef.current;
                  const perNet = customizePerNetwork && activeNetworkAccountId;
                  const current = (perNet ? getCaptionForAccount(activeNetworkAccountId) : caption) || '';
                  const start = el ? el.selectionStart ?? current.length : current.length;
                  const end = el ? el.selectionEnd ?? current.length : current.length;
                  const next = current.slice(0, start) + em + current.slice(end);
                  if (perNet) {
                    setPerChannelCaptions((p) => ({ ...p, [String(activeNetworkAccountId)]: next }));
                  } else {
                    setCaption(next);
                  }
                  requestAnimationFrame(() => {
                    if (el) {
                      el.focus();
                      const pos = start + em.length;
                      el.setSelectionRange(pos, pos);
                    }
                  });
                }}
              />
            </div>

            {topHashtags.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-[11px] font-semibold text-on-surface-variant uppercase tracking-wide flex items-center gap-1">
                  <span className="material-symbols-outlined text-[14px]">tag</span>
                  Hashtags
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {topHashtags.map(({ tag, count }) => {
                    const text = (customizePerNetwork && activeNetworkAccountId ? getCaptionForAccount(activeNetworkAccountId) : caption) || '';
                    const used = text.toLowerCase().split(/\s+/).includes(tag.toLowerCase());
                    return (
                      <button
                        key={tag}
                        type="button"
                        onClick={() => toggleHashtag(tag)}
                        className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold border cursor-pointer transition-colors ${used
                          ? 'bg-primary text-on-primary border-primary'
                          : 'bg-surface-container-lowest text-on-surface border-outline-variant/40 hover:border-primary/50'
                          }`}
                        title={`Used ${count} time${count === 1 ? '' : 's'}`}
                      >
                        {used && <span className="material-symbols-outlined text-[13px]">check</span>}
                        {tag}
                        <span className={used ? 'opacity-80' : 'text-outline'}>{count}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Per-Network Validation Pills */}
            {networkValidations.some((v) => v.length > v.maxChars * 0.9) && (
              <div className="flex flex-wrap gap-1.5">
                {networkValidations.filter((v) => v.length > v.maxChars * 0.9).map((v) => (
                  <span
                    key={v.account.id}
                    className={`px-2 py-0.5 rounded-md text-[11px] font-medium flex items-center gap-1 ${v.valid
                      ? 'bg-surface-container text-on-surface-variant'
                      : 'bg-red-500/10 text-red-700 font-semibold'
                      }`}
                  >
                    <ChannelBrandIcon platform={v.account.platform} size={12} rounded="rounded-xs" />
                    <span>{v.config.name}: {v.length}/{v.maxChars} chars</span>
                    {v.overLimit && <span>(Too long)</span>}
                  </span>
                ))}
              </div>
            )}

            <details className="group rounded-xl border border-outline-variant/30 open:bg-surface-container-low/40">
              <summary className="list-none cursor-pointer select-none px-3 py-2.5 flex items-center justify-between text-sm font-semibold text-on-surface">
                <span className="inline-flex items-center gap-2">
                  <span className="material-symbols-outlined text-[18px] text-primary">tune</span>
                  More options
                  <span className="text-[11.5px] font-normal text-on-surface-variant">Location · First comment</span>
                </span>
                <span className="material-symbols-outlined text-[20px] text-outline transition-transform group-open:rotate-180">expand_more</span>
              </summary>
              <div className="px-3 pb-3 space-y-3">
            {/* Location */}
            <LocationPicker
              value={locationTag}
              onChange={(v) => { setLocationTag(v); if (!v) setLocationId(''); }}
              igAccountId={songAccount?.id}
              locationId={locationId}
              onLocationId={setLocationId}
            />

            {/* Auto first comment (posted right after the post goes live) */}
            <div>
              <label htmlFor="first-comment" className="flex items-center gap-1.5 font-label-md text-label-md text-on-surface font-semibold mb-1.5">
                <span className="material-symbols-outlined text-[18px] text-primary">add_comment</span>
                First comment
              </label>
              <textarea
                id="first-comment"
                value={firstComment}
                onChange={(e) => setFirstComment(e.target.value.slice(0, 2200))}
                rows={2}
                placeholder="Posted right after your post goes live"
                className="w-full px-3.5 py-2.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-on-surface placeholder:text-outline text-body-sm focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20 resize-y"
              />
            </div>
              </div>
            </details>
          </div>

          {/* Post-publish status & link banner */}
          {publishedResult && (
            <div className="p-4 rounded-xl bg-tertiary-fixed/30 border border-tertiary/40 flex flex-wrap items-center justify-between gap-3 shadow-xs animate-in fade-in duration-200">
              <div className="flex items-center gap-3">
                <span className="material-symbols-outlined text-tertiary text-[24px]">verified</span>
                <div>
                  <p className="font-label-md text-label-md font-bold text-on-surface">
                    Posted to {publishedResult.targets}
                  </p>
                  <p className="font-caption text-caption text-on-surface-variant">
                    {publishedResult.summary && !/channel\(s\) processed/i.test(publishedResult.summary)
                      ? publishedResult.summary
                      : `Your post is live on ${publishedResult.postCount} account${publishedResult.postCount === 1 ? '' : 's'}.`}
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 justify-end">
              <button
                type="button"
                onClick={() => window.location.assign('/create-post')}
                className="px-3 py-1.5 rounded-lg bg-primary text-on-primary font-label-sm text-label-sm font-bold flex items-center gap-1 cursor-pointer"
              >
                <span className="material-symbols-outlined text-[16px]">add</span>
                <span>New post</span>
              </button>
              {publishedResult.permalink && (
                <a
                  href={publishedResult.permalink}
                  target="_blank"
                  rel="noreferrer"
                  className="px-3 py-1.5 rounded-lg bg-surface-container-lowest text-primary border border-primary/30 hover:bg-primary/10 font-label-sm text-label-sm font-bold flex items-center gap-1 transition-colors cursor-pointer"
                >
                  <span>View Post</span>
                  <span className="material-symbols-outlined text-[16px]">open_in_new</span>
                </a>
              )}
              </div>
            </div>
          )}

          {statusMessage && !publishedResult && (
            <div
              role={statusTone === 'error' ? 'alert' : 'status'}
              className={`p-3 rounded-xl font-label-md text-label-md flex items-start gap-2 shadow-xs break-words ${
                statusTone === 'error'
                  ? 'bg-error-container text-on-error-container'
                  : statusTone === 'info'
                    ? 'bg-surface-container text-on-surface'
                    : 'bg-tertiary-fixed text-on-tertiary-fixed'
              }`}
            >
              <span className={`material-symbols-outlined text-[18px] shrink-0 ${statusTone === 'info' ? 'animate-spin' : ''}`}>
                {statusTone === 'error' ? 'error' : statusTone === 'info' ? 'progress_activity' : 'check_circle'}
              </span>
              <span className="min-w-0 flex-1">{statusMessage}</span>
              <button type="button" onClick={() => setStatusMessage('')} className="shrink-0 opacity-70 hover:opacity-100 cursor-pointer" aria-label="Dismiss">
                <span className="material-symbols-outlined text-[18px]">close</span>
              </button>
            </div>
          )}

          {/* Inline Custom Schedule Picker (when Schedule Post clicked) */}
          {showCustomSchedule && (
            <div ref={schedulePickerRef} className="p-4 rounded-xl bg-surface-container-lowest border border-primary/35 shadow-sm space-y-3 scroll-mb-28">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-on-surface">Pick a date and time ({userTz})</span>
                <button
                  type="button"
                  onClick={() => setShowCustomSchedule(false)}
                  className="text-xs text-on-surface-variant hover:text-on-surface cursor-pointer"
                >
                  Cancel
                </button>
              </div>
              {bestTime && (
                <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg bg-emerald-500/10 border border-emerald-500/25">
                  <span className="text-xs text-on-surface">
                    <span className="material-symbols-outlined text-[16px] text-emerald-600 mr-1">schedule</span>
                    Peak audience time for <b>{bestTime.username}</b>: <b>{bestTime.weekday_name} at {bestTime.time_label}</b>
                  </span>
                  <button
                    type="button"
                    onClick={applyBestTime}
                    className="px-2.5 py-1 rounded-md bg-emerald-600 text-white text-[11px] font-semibold hover:opacity-90 cursor-pointer"
                  >
                    Use best time
                  </button>
                </div>
              )}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <input
                  type="date"
                  value={customDate}
                  onChange={(e) => setCustomDate(e.target.value)}
                  className="px-3 py-2 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-sm"
                />
                <input
                  type="time"
                  value={customTime}
                  onChange={(e) => setCustomTime(e.target.value)}
                  className="px-3 py-2 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-sm"
                />
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={() => handleDispatch('custom')}
                  className="px-4 py-2 rounded-lg bg-primary text-on-primary text-xs font-semibold hover:opacity-95 cursor-pointer disabled:opacity-50"
                >
                  Schedule for this time
                </button>
              </div>
            </div>
          )}

          {/* Step 4: ready check + actions */}
          <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/40 shadow-sm space-y-3">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <span className="flex items-center gap-2">
                <span className="w-6 h-6 rounded-full bg-primary text-on-primary text-[12px] font-bold flex items-center justify-center shrink-0">4</span>
                <span className="leading-tight">
                  <span className="block text-sm font-bold text-on-surface">Publish</span>
                </span>
              </span>
            </div>
          <div className="pt-3 border-t border-outline-variant/25 space-y-2.5">
            {/* ways to schedule: equal-size buttons in one grid */}
            <div className={`grid grid-cols-2 gap-2 ${bestTime ? '2xl:grid-cols-4' : '2xl:grid-cols-3'}`}>
              <button
                type="button"
                disabled={isSubmitting}
                onClick={() => handleDispatch('queue')}
                title="Schedule into the next free time slot"
                className="h-11 px-2 rounded-lg border border-outline-variant/50 bg-surface-container-lowest hover:border-primary/40 hover:bg-primary/5 text-on-surface text-[13px] font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
              >
                <span className="material-symbols-outlined text-[18px] text-primary">layers</span>
                <span className="truncate">Add to Queue</span>
              </button>
              <button
                type="button"
                disabled={isSubmitting}
                onClick={() => handleDispatch('next')}
                title="Post before everything else in the queue"
                className="h-11 px-2 rounded-lg border border-outline-variant/50 bg-surface-container-lowest hover:border-primary/40 hover:bg-primary/5 text-on-surface text-[13px] font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
              >
                <span className="material-symbols-outlined text-[18px] text-primary">fast_forward</span>
                <span className="truncate">Share Next</span>
              </button>
              <button
                type="button"
                disabled={isSubmitting}
                onClick={() => setShowCustomSchedule((v) => !v)}
                aria-pressed={showCustomSchedule}
                className={`h-11 px-2 rounded-lg border text-[13px] font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50 ${showCustomSchedule ? 'border-primary bg-primary/8 text-primary' : 'border-outline-variant/50 bg-surface-container-lowest hover:border-primary/40 hover:bg-primary/5 text-on-surface'}`}
              >
                <span className="material-symbols-outlined text-[18px] text-primary">schedule_send</span>
                <span className="truncate">Schedule</span>
              </button>
              {bestTime && (
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={applyBestTime}
                  title={`Peak audience: ${bestTime.weekday_name} ${bestTime.time_label}`}
                  className="h-11 px-2 rounded-lg border border-emerald-500/40 bg-emerald-500/8 hover:bg-emerald-500/15 text-emerald-800 text-[13px] font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
                >
                  <span className="material-symbols-outlined text-[18px]">trending_up</span>
                  <span className="leading-tight text-left min-w-0">
                    <span className="block truncate">Best Time</span>
                    <span className="block text-[10.5px] font-medium opacity-80 truncate">{bestTime.weekday_short} {bestTime.time_label}</span>
                  </span>
                </button>
              )}
            </div>

            {/* save on the left, post now on the right */}
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={handleSaveDraft}
                className="h-11 px-4 rounded-lg border border-outline-variant/50 hover:bg-surface-container text-on-surface text-[13px] font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
              >
                <span className="material-symbols-outlined text-[18px]">draft</span>
                Save Draft
              </button>
              <button
                type="button"
                onClick={() => handleDispatch('now')}
                disabled={isSubmitting}
                className="h-11 px-6 rounded-lg bg-primary text-on-primary text-[14px] font-bold hover:opacity-95 transition-all shadow-md inline-flex items-center gap-2 cursor-pointer disabled:opacity-50"
              >
                {isSubmitting && <span className="material-symbols-outlined text-[18px] animate-spin">progress_activity</span>}
                <span>Share Now</span>
                <span className="material-symbols-outlined text-[18px]">send</span>
              </button>
            </div>
          </div>
          </div>

          {scheduleConfirmation && (
            <div
              role="status"
              className={`p-4 rounded-xl border shadow-sm flex items-start gap-3 ${scheduleConfirmation.is_peak_window && scheduleConfirmation.best_time_has_data ? 'bg-emerald-500/10 border-emerald-500/30' : 'bg-amber-500/10 border-amber-500/30'}`}
            >
              <span className={`material-symbols-outlined text-[22px] ${scheduleConfirmation.is_peak_window ? 'text-emerald-600' : 'text-amber-600'}`}>
                {scheduleConfirmation.is_peak_window ? 'verified' : 'tips_and_updates'}
              </span>
              <div className="flex-1 text-sm text-on-surface space-y-1">
                <p className="font-bold">Post scheduled ✓</p>
                <p>
                  Goes live <b>{scheduleConfirmation.formatted_time}</b> on {scheduleConfirmation.targets}.
                </p>
                <p>
                  {!scheduleConfirmation.best_time_has_data ? (
                    <>Peak audience time will appear once this account has a few posts with engagement.</>
                  ) : (<>
                    Peak audience time: <b>{scheduleConfirmation.peak_audience_time}</b>.{' '}
                    {scheduleConfirmation.is_peak_window
                      ? 'Great timing — this is inside your peak window, so it should reach the most people.'
                      : 'Your time is outside the peak window. Reschedule from the calendar to reach more people.'}
                  </>)}
                </p>
              </div>
              {scheduleConfirmation.scheduleId && (
                <button
                  type="button"
                  onClick={async () => {
                    if (!window.confirm('Delete this scheduled post? It will not be published.')) return;
                    try {
                      await schedulingService.deleteScheduledPost(scheduleConfirmation.scheduleId, scheduleConfirmation.postId);
                      setScheduleConfirmation(null);
                      setStatusMessage('');
                      showToast('Scheduled post deleted', 'success');
                      await fetchHomeSummary();
                    } catch {
                      showToast('Could not delete the post. Please try again.', 'error');
                    }
                  }}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-error/30 text-error hover:bg-error-container/30 text-xs font-semibold cursor-pointer"
                >
                  <span className="material-symbols-outlined text-[15px]">delete</span>
                  Delete
                </button>
              )}
              <button type="button" onClick={() => setScheduleConfirmation(null)} className="text-on-surface-variant hover:text-on-surface cursor-pointer" aria-label="Dismiss">
                <span className="material-symbols-outlined text-[18px]">close</span>
              </button>
            </div>
          )}
        </div>

        {/* RIGHT COLUMN: Pixel-Accurate Device Preview Simulator (5 cols) */}
        <div className={`lg:col-span-5 flex flex-col items-center space-y-2 lg:sticky lg:top-3 self-start max-h-[calc(100vh-1rem)] overflow-y-auto [scrollbar-width:none] ${mobileTab === 'edit' ? 'hidden lg:flex' : 'flex'}`}>
          <div className="w-full flex items-center justify-between px-2 max-w-[300px]">
            <span className="text-[11.5px] font-semibold text-on-surface-variant flex items-center gap-1">
              <span className="material-symbols-outlined text-[15px] text-primary">smartphone</span>
              Preview
            </span>
            <button
              type="button"
              onClick={() => setPhoneModalOpen(true)}
              className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-surface-container hover:bg-surface-container-high text-[11px] font-medium text-on-surface-variant hover:text-on-surface transition-colors cursor-pointer"
              title="Open full phone preview"
            >
              <span className="material-symbols-outlined text-[13px]">fullscreen</span>
              Full view
            </button>
          </div>
          {/* Compact preview switcher: small profile pictures; click one to preview it and see its username */}
          {(() => {
            const switcherAccounts = selectedChannelAccounts.length > 0 ? selectedChannelAccounts : uniqueAccounts;
            if (switcherAccounts.length < 2) return null;
            const shownId = (
              uniqueAccounts.find((a) => a.id === activePreviewAccountId) ||
              selectedChannelAccounts[0] ||
              selectedAccount ||
              uniqueAccounts[0] ||
              {}
            ).id;
            return (
              <div className="flex flex-wrap items-center justify-center gap-1.5 px-2 py-1.5 rounded-full bg-surface-container-low max-w-[320px]">
                {switcherAccounts.map((acc) => {
                  const isActive = shownId === acc.id;
                  const name = acc.platform === 'instagram'
                    ? `@${String(acc.username || acc.name || '').replace(/^@+/, '')}`
                    : acc.display_name || acc.name || acc.username;
                  const pic = acc.avatar || acc.profile_picture_url || '';
                  const initial = String(name || '?').replace(/^@/, '').charAt(0).toUpperCase();
                  return (
                    <div key={acc.id} className="relative">
                      <button
                        type="button"
                        title={name}
                        aria-label={`Preview as ${name}`}
                        onClick={() => {
                          setActivePreviewAccountId(acc.id);
                          setDpPopupId(acc.id);
                          clearTimeout(dpPopupTimer.current);
                          dpPopupTimer.current = setTimeout(() => setDpPopupId(null), 2200);
                        }}
                        className={`relative block rounded-full cursor-pointer transition-all ${isActive ? 'ring-2 ring-primary ring-offset-2 ring-offset-surface-container-low' : 'opacity-70 hover:opacity-100'}`}
                      >
                        {pic ? (
                          <img
                            src={pic}
                            alt=""
                            referrerPolicy="no-referrer"
                            className="w-6 h-6 rounded-full object-cover bg-surface-container"
                            onError={(e) => {
                              e.currentTarget.style.display = 'none';
                              e.currentTarget.nextSibling.style.display = 'flex';
                            }}
                          />
                        ) : null}
                        <span
                          className="w-6 h-6 rounded-full bg-primary-fixed/40 text-primary text-[10px] font-bold items-center justify-center"
                          style={{ display: pic ? 'none' : 'flex' }}
                        >
                          {initial}
                        </span>
                        <span className="absolute -bottom-0.5 -right-0.5 rounded-full bg-white leading-none">
                          <ChannelBrandIcon platform={acc.platform} size={9} rounded="rounded-full" />
                        </span>
                      </button>
                      {dpPopupId === acc.id && (
                        <span
                          role="status"
                          className="absolute left-1/2 -translate-x-1/2 top-full mt-2 z-30 whitespace-nowrap px-2.5 py-1 rounded-lg bg-inverse-surface text-inverse-on-surface text-[11px] font-semibold shadow-lg"
                        >
                          {name}
                          <span className="absolute left-1/2 -translate-x-1/2 -top-1 w-2 h-2 rotate-45 bg-inverse-surface" />
                        </span>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })()}

          {(() => {
            const previewAcc =
              uniqueAccounts.find((a) => a.id === activePreviewAccountId) ||
              selectedChannelAccounts[0] ||
              selectedAccount ||
              uniqueAccounts[0] ||
              null;
            return (
              <PostPreview
                account={previewAcc}
                caption={previewAcc ? getCaptionForAccount(previewAcc.id) : caption}
                firstComment={firstComment}
                location={locationTag}
                mediaUrl={mediaUrl}
                mediaType={mediaType}
                mediaThumbnail={mediaThumbnail}
                aspectRatio={aspectRatio}
                formatType={songAsReel ? 'reel' : effectiveIgFormat}
                fallbackAvatar={logo}
                items={allMedia}
                song={songAsReel ? song : null}
                collaborators={collaborators}
              />
            );
          })()}
        </div>
      </div>
      <audio ref={songAudioRef} onEnded={() => setPlayingSongId(null)} className="hidden"
        onTimeUpdate={(e) => setSongTime(e.currentTarget.currentTime || 0)}
        onLoadedMetadata={(e) => setSongLen(Number.isFinite(e.currentTarget.duration) ? e.currentTarget.duration : 0)} />
      {songAsk && (
        <div className="fixed inset-0 z-[60] bg-black/50 flex items-center justify-center p-4" role="dialog" aria-modal="true" onClick={() => setSongAsk(null)}>
          <div className="w-full max-w-md rounded-2xl bg-surface-container-lowest p-5 shadow-xl space-y-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start gap-3">
              <span className="w-10 h-10 rounded-full bg-amber-500/15 text-amber-600 flex items-center justify-center flex-shrink-0">
                <span className="material-symbols-outlined">music_off</span>
              </span>
              <div>
                <h3 className="text-[16px] font-bold text-on-surface">The song won’t be on a photo post</h3>
                <p className="text-[13px] text-on-surface-variant mt-1 leading-snug">
                  You chose “{song?.title}”, but Meta lets apps add a song only to a <b>Reel</b>. A photo post goes up without music (only the Instagram app can add music to a photo).
                </p>
              </div>
            </div>
            <div className="grid gap-2">
              <button type="button" onClick={() => { const t = songAsk; setSongAsk(null); setPhotoSongMode('reel'); if (allMedia.length > 1) setIgFormat('reel'); handleDispatch(t, { asReel: true }); }}
                className="h-11 rounded-xl bg-primary text-on-primary text-sm font-semibold inline-flex items-center justify-center gap-2 cursor-pointer">
                <span className="material-symbols-outlined text-[18px]">music_note</span>Post as Reel with the song
              </button>
              <button type="button" onClick={() => { const t = songAsk; setSongAsk(null); handleDispatch(t, { asReel: false }); }}
                className="h-11 rounded-xl border border-outline-variant/60 text-on-surface text-sm font-semibold inline-flex items-center justify-center gap-2 hover:bg-surface-container cursor-pointer">
                <span className="material-symbols-outlined text-[18px]">image</span>Post the photo without the song
              </button>
              <button type="button" onClick={() => setSongAsk(null)} className="h-9 text-[13px] text-on-surface-variant hover:text-on-surface cursor-pointer">Cancel</button>
            </div>
          </div>
        </div>
      )}
      {songModalOpen && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/50" onClick={() => { stopSongPreview(); setSongModalOpen(false); }} />
          <div role="dialog" aria-modal="true" className="relative w-full max-w-lg max-h-[85vh] rounded-2xl bg-surface-container-lowest shadow-2xl flex flex-col overflow-hidden">
            <div className="px-5 pt-4 pb-3 border-b border-outline-variant/30 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-base font-bold text-on-surface flex items-center gap-2">
                  <span className="material-symbols-outlined text-primary text-[20px]">music_note</span>Add a song
                </h3>
                <button type="button" onClick={() => { stopSongPreview(); setSongModalOpen(false); }} aria-label="Close"
                  className="w-8 h-8 rounded-lg hover:bg-surface-container flex items-center justify-center cursor-pointer">
                  <span className="material-symbols-outlined text-[20px]">close</span>
                </button>
              </div>
              <div className="grid grid-cols-2 p-1 rounded-xl bg-surface-container">
                {[{ id: 'instagram', label: 'Instagram music', icon: 'library_music' }, { id: 'own', label: 'My audio', icon: 'upload_file' }].map((t) => (
                  <button key={t.id} type="button" onClick={() => setSongSource(t.id)}
                    className={`h-9 rounded-lg text-[13px] font-semibold inline-flex items-center justify-center gap-1.5 cursor-pointer ${songSource === t.id ? 'bg-surface-container-lowest text-on-surface shadow-xs' : 'text-on-surface-variant'}`}>
                    <span className="material-symbols-outlined text-[17px]">{t.icon}</span>{t.label}
                  </button>
                ))}
              </div>
              {songSource === 'instagram' && (<>
              <form onSubmit={(e) => { e.preventDefault(); e.stopPropagation(); submitSongSearch(); }} className="flex gap-2">
                <div className="relative flex-1">
                  <span className="material-symbols-outlined absolute left-2.5 top-1/2 -translate-y-1/2 text-[18px] text-outline">search</span>
                  <input value={songQuery} onChange={(e) => { songTypedRef.current = ''; setSongQuery(e.target.value); }}
                    onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); e.stopPropagation(); submitSongSearch(); } }}
                    enterKeyHint="search" type="search" placeholder="Search songs or artists"
                    className="w-full h-10 pl-9 pr-3 rounded-lg border border-outline-variant/50 text-sm focus:outline-none focus:border-primary" autoFocus />
                </div>
                <button type="submit" className="h-10 px-4 rounded-lg bg-primary text-on-primary text-sm font-semibold cursor-pointer inline-flex items-center gap-1.5 disabled:opacity-70">
                  {songLoading ? <span className="material-symbols-outlined text-[17px] animate-spin">progress_activity</span> : null}
                  {songLoading ? 'Searching' : 'Search'}
                </button>
              </form>
              <div className="flex gap-1.5 overflow-x-auto pb-1 -mx-1 px-1" style={{ scrollbarWidth: 'thin' }}>
                {SONG_CHIPS.map((chip) => (
                  <button key={chip.id} type="button" onClick={() => pickSongChip(chip)}
                    className={`flex-shrink-0 h-7 px-3 rounded-full text-[12px] font-semibold cursor-pointer border ${songChip === chip.id ? 'bg-primary text-on-primary border-primary' : 'border-outline-variant/50 text-on-surface hover:bg-surface-container'}`}>
                    {chip.label}
                  </button>
                ))}
              </div>
              <p className="text-[11px] text-on-surface-variant">
                {songLoading ? 'Searching Instagram’s music library…' : `${songResults.length} song${songResults.length === 1 ? '' : 's'}`} for {songAccount ? `@${String(songAccount.username || '').replace(/^@/, '')}` : 'your account'}.
                {' '}Type the song, movie or singer — we also try other spellings.
              </p>
              {songNote && !songLoading && (
                <p className="text-[11.5px] px-2.5 py-1.5 rounded-lg bg-primary/8 text-primary font-medium">{songNote}</p>
              )}
              </>)}
            </div>
            {songSource === 'own' ? (
              <div className="flex-1 overflow-y-auto p-4 space-y-3">
                <label className={`w-full h-24 rounded-xl border-2 border-dashed border-primary/50 text-primary flex flex-col items-center justify-center gap-1 cursor-pointer hover:bg-primary/5 ${ownUploading ? 'opacity-60 pointer-events-none' : ''}`}>
                  <span className={`material-symbols-outlined text-[28px] ${ownUploading ? 'animate-spin' : ''}`}>{ownUploading ? 'progress_activity' : 'upload'}</span>
                  <span className="text-[13px] font-semibold">{ownUploading ? 'Uploading…' : 'Upload an audio file (MP3, M4A, WAV)'}</span>
                  <input type="file" accept="audio/*,.mp3,.m4a,.wav,.aac,.ogg" className="hidden" onChange={(e) => { uploadOwnAudio(e.target.files?.[0]); e.target.value = ''; }} />
                </label>
                <p className="text-[12px] text-on-surface-variant">Use music or a voice-over you own. After adding it you can choose the exact part (15, 30, 60 or 90 seconds) — it is mixed into your Reel when it’s posted.</p>
                {ownAudios.map((a) => (
                  <div key={a.id} className="flex items-center gap-3 p-2 rounded-xl border border-outline-variant/40">
                    <span className="w-10 h-10 rounded-lg bg-primary/10 text-primary flex items-center justify-center"><span className="material-symbols-outlined">graphic_eq</span></span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-[13px] font-semibold truncate">{a.title}</span>
                      <span className="block text-[11.5px] text-on-surface-variant">{fmtDuration(a.duration_ms)}</span>
                    </span>
                    <button type="button" onClick={() => { stopSongPreview(); setSong({ ...a, start_ms: 0, clip_ms: Math.min(30000, a.duration_ms || 30000) }); setSongModalOpen(false); }}
                      className="h-8 px-3 rounded-lg border border-outline-variant/50 text-xs font-semibold cursor-pointer">Use</button>
                  </div>
                ))}
              </div>
            ) : (
            <div className="flex-1 overflow-y-auto p-2">
              {songLoading ? (
                <p className="p-6 text-center text-sm text-on-surface-variant">Loading songs…</p>
              ) : songError ? (
                <p className="m-3 p-3 rounded-lg bg-error-container/40 text-error text-sm">{songError}</p>
              ) : songResults.length === 0 ? (
                <div className="p-5 text-center text-sm text-on-surface-variant space-y-2">
                  <p className="font-semibold text-on-surface">No songs found{songQuery.trim() ? ` for “${songQuery.trim()}”` : ''}.</p>
                  <p>Try the movie name or the singer (for example “Minsara Kanavu” or “Hariharan”), or open <b>Original audio</b>.</p>
                  <p className="text-[12px]">Instagram only lets apps use songs licensed for <b>business</b> accounts, and many film songs aren’t in that list. If a song shows in the Instagram app but not here, Instagram isn’t sharing it with apps for this account.</p>
                </div>
              ) : songResults.map((s2) => (
                <div key={s2.id} className={`flex items-center gap-3 p-2 rounded-xl hover:bg-surface-container-low ${song?.id === s2.id ? 'bg-primary/8' : ''}`}>
                  <button type="button" onClick={() => togglePreview(s2)} disabled={!s2.preview_url}
                    title={s2.preview_url ? (playingSongId === s2.id ? 'Stop preview' : 'Play preview') : 'No preview available'}
                    className="relative w-11 h-11 rounded-lg overflow-hidden bg-gradient-to-br from-fuchsia-500 to-amber-400 flex-shrink-0 flex items-center justify-center cursor-pointer disabled:cursor-default">
                    {s2.cover && <img src={s2.cover} alt="" className="absolute inset-0 w-full h-full object-cover" />}
                    <span className={`relative flex items-center justify-center text-white ${s2.preview_url && s2.cover ? 'absolute inset-0 bg-black/30' : ''}`}>
                      <span className="material-symbols-outlined text-[22px]">{s2.preview_url ? (playingSongId === s2.id ? 'pause' : 'play_arrow') : 'music_note'}</span>
                    </span>
                  </button>
                  <div className="min-w-0 flex-1">
                    <p className="text-[13.5px] font-semibold text-on-surface truncate">{s2.title}</p>
                    <p className="text-[12px] text-on-surface-variant truncate">
                      {s2.kind === 'original' && <span className="mr-1 px-1.5 py-px rounded bg-amber-500/15 text-amber-800 text-[10px] font-bold">Original audio</span>}
                      {s2.artist}{s2.duration_ms ? ` · ${fmtDuration(s2.duration_ms)}` : ''}
                    </p>
                    {playingSongId === s2.id && <SongBar s={s2} />}
                  </div>
                  <button type="button" onClick={() => { stopSongPreview(); setSong(s2); setSongModalOpen(false); }}
                    className={`h-8 px-3 rounded-lg text-xs font-semibold cursor-pointer ${song?.id === s2.id ? 'bg-primary text-on-primary' : 'border border-outline-variant/50 hover:bg-surface-container'}`}>
                    {song?.id === s2.id ? 'Selected' : 'Use'}
                  </button>
                </div>
              ))}
            </div>
            )}
          </div>
        </div>
      )}
      {cropIndex !== null && allMedia[cropIndex] && (
        <CropModal
          key={allMedia[cropIndex].key}
          src={originalOf(allMedia[cropIndex]) ? (normalizeMediaAsset(originalOf(allMedia[cropIndex]))?.fileUrl || allMedia[cropIndex].url) : allMedia[cropIndex].url}
          onRemove={originalOf(allMedia[cropIndex]) ? () => removeCrop(cropIndex) : null}
          initialEdits={editInfo(allMedia[cropIndex])?.edits || null}
          initialTab={cropTab}
          ratio={cropRatio}
          busy={cropping}
          onApply={applyCrop}
          onClose={() => setCropIndex(null)}
        />
      )}

      {tagModalOpen && allMedia.length > 0 && (() => {
        const cur = allMedia[Math.min(tagIndex, allMedia.length - 1)];
        const curTags = userTags.filter((t) => t.media_index === tagIndex);
        const isVid = cur.type === 'video';
        return (
          <div className="fixed inset-0 z-[100] flex items-center justify-center p-4">
            <div className="absolute inset-0 bg-black/55" onClick={() => setTagModalOpen(false)} />
            <div role="dialog" aria-modal="true" className="relative w-full max-w-xl max-h-[92vh] overflow-y-auto rounded-2xl bg-surface-container-lowest shadow-2xl">
              <div className="flex items-center justify-between px-5 py-3.5 border-b border-outline-variant/30">
                <h3 className="text-base font-bold text-on-surface flex items-center gap-2">
                  <span className="material-symbols-outlined text-primary text-[20px]">person_add</span>Tag people
                </h3>
                <button type="button" onClick={() => setTagModalOpen(false)} className="h-9 px-4 rounded-lg bg-primary text-on-primary text-sm font-semibold cursor-pointer">Done</button>
              </div>
              <div className="p-5 space-y-3">
                <p className="text-[12.5px] text-on-surface-variant">
                  {isVid ? 'Videos and Reels tag people by name. Type a username below.' : 'Click on the photo where the person is, then type their Instagram username.'}
                  {songAsReel ? ' With a song the post becomes a Reel, so tags show as names.' : ''}
                </p>
                <div className="relative bg-black rounded-xl overflow-hidden select-none">
                  {isVid ? (
                    <video src={cur.url} poster={cur.poster || undefined} muted className="w-full max-h-[55vh] object-contain" />
                  ) : (
                    <img src={cur.url} alt="" draggable={false}
                      onClick={(e) => {
                        const r = e.currentTarget.getBoundingClientRect();
                        setPendingTag({ x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height });
                        setPendingName('');
                      }}
                      className="w-full max-h-[55vh] object-contain cursor-crosshair" />
                  )}
                  {!isVid && curTags.map((t) => (
                    <span key={t.username} style={{ left: `${t.x * 100}%`, top: `${t.y * 100}%` }}
                      className="absolute -translate-x-1/2 translate-y-1 px-2 py-1 rounded-md bg-black/80 text-white text-[12px] font-semibold flex items-center gap-1 whitespace-nowrap">
                      {t.username}
                      <button type="button" onClick={() => setUserTags((prev) => prev.filter((x) => !(x.media_index === tagIndex && x.username === t.username)))}
                        aria-label={`Remove tag ${t.username}`} className="w-4 h-4 rounded-full hover:bg-white/20 flex items-center justify-center cursor-pointer">
                        <span className="material-symbols-outlined text-[13px]">close</span>
                      </button>
                    </span>
                  ))}
                  {!isVid && pendingTag && (
                    <form onSubmit={(e) => { e.preventDefault(); addTag(); }}
                      style={{ left: `${Math.min(Math.max(pendingTag.x, 0.15), 0.85) * 100}%`, top: `${Math.min(pendingTag.y, 0.85) * 100}%` }}
                      className="absolute -translate-x-1/2 translate-y-1 flex items-center gap-1 p-1 rounded-lg bg-white shadow-xl">
                      <input autoFocus value={pendingName} onChange={(e) => setPendingName(e.target.value)} placeholder="@username"
                        className="h-8 w-36 px-2 rounded-md border border-outline-variant/50 text-[13px] focus:outline-none focus:border-primary" />
                      <button type="submit" className="h-8 px-2.5 rounded-md bg-primary text-on-primary text-[12px] font-semibold cursor-pointer">Tag</button>
                    </form>
                  )}
                </div>
                {isVid && (
                  <form onSubmit={(e) => { e.preventDefault(); setPendingTag({ x: 0.5, y: 0.5 }); addTag(); }} className="flex gap-2">
                    <input value={pendingName} onChange={(e) => setPendingName(e.target.value)} placeholder="@username"
                      className="flex-1 h-9 px-3 rounded-lg border border-outline-variant/50 text-sm focus:outline-none focus:border-primary" />
                    <button type="submit" className="h-9 px-4 rounded-lg bg-primary text-on-primary text-sm font-semibold cursor-pointer">Tag</button>
                  </form>
                )}
                {isVid && curTags.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {curTags.map((t) => (
                      <span key={t.username} className="inline-flex items-center gap-1 pl-2.5 pr-1 py-1 rounded-full bg-primary/10 text-primary text-[12px] font-semibold">
                        @{t.username}
                        <button type="button" onClick={() => setUserTags((prev) => prev.filter((x) => !(x.media_index === tagIndex && x.username === t.username)))}
                          className="w-4 h-4 rounded-full hover:bg-primary/20 flex items-center justify-center cursor-pointer"><span className="material-symbols-outlined text-[13px]">close</span></button>
                      </span>
                    ))}
                  </div>
                )}
                {allMedia.length > 1 && (
                  <div className="flex items-center gap-2 overflow-x-auto pt-1">
                    {allMedia.map((m, k) => {
                      const n = userTags.filter((t) => t.media_index === k).length;
                      return (
                        <button key={m.key} type="button" onClick={() => { setTagIndex(k); setPendingTag(null); }}
                          className={`relative flex-shrink-0 w-14 h-14 rounded-lg overflow-hidden border-2 cursor-pointer ${k === tagIndex ? 'border-primary' : 'border-transparent opacity-70 hover:opacity-100'}`}>
                          <img src={m.type === 'video' ? (m.poster || '') : m.url} alt="" className="w-full h-full object-cover bg-surface-container" />
                          {n > 0 && <span className="absolute bottom-0.5 right-0.5 min-w-4 h-4 px-1 rounded-full bg-primary text-on-primary text-[10px] font-bold flex items-center justify-center">{n}</span>}
                        </button>
                      );
                    })}
                  </div>
                )}
                <p className="text-[11px] text-on-surface-variant">Tags are sent to Instagram only. Facebook posts go out without tags.</p>
              </div>
            </div>
          </div>
        );
      })()}
      {/* Full-view Phone Modal */}
      {phoneModalOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          onClick={() => setPhoneModalOpen(false)}
        >
          <div
            className="relative bg-surface-container-lowest p-5 rounded-3xl shadow-2xl flex flex-col items-center max-h-[96vh] overflow-y-auto"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="w-full flex items-center justify-between mb-2 max-w-[320px]">
              <span className="text-sm font-bold text-on-surface flex items-center gap-1.5">
                <span className="material-symbols-outlined text-primary text-[18px]">smartphone</span>
                Phone Preview
              </span>
              <button
                type="button"
                onClick={() => setPhoneModalOpen(false)}
                className="w-8 h-8 rounded-full hover:bg-surface-container flex items-center justify-center text-on-surface-variant hover:text-on-surface cursor-pointer"
                aria-label="Close"
              >
                <span className="material-symbols-outlined text-[20px]">close</span>
              </button>
            </div>
            {(() => {
              const previewAcc =
                uniqueAccounts.find((a) => a.id === activePreviewAccountId) ||
                selectedChannelAccounts[0] ||
                selectedAccount ||
                uniqueAccounts[0] ||
                null;
              return (
                <PostPreview
                  account={previewAcc}
                  caption={previewAcc ? getCaptionForAccount(previewAcc.id) : caption}
                  firstComment={firstComment}
                  location={locationTag}
                  mediaUrl={mediaUrl}
                  mediaType={mediaType}
                  mediaThumbnail={mediaThumbnail}
                  aspectRatio={aspectRatio}
                  formatType={songAsReel ? 'reel' : effectiveIgFormat}
                  fallbackAvatar={logo}
                  items={allMedia}
                  song={songAsReel ? song : null}
                  collaborators={collaborators}
                />
              );
            })()}
          </div>
        </div>
      )}
    </div>
  );
}

