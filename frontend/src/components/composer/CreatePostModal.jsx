import React, { useEffect, useMemo, useRef, useState } from 'react';
import api from '../../services/api';
import aiService, { formatAiError } from '../../services/aiService';
import contentService, { formatMediaError, normalizeMediaAsset } from '../../services/contentService';
import schedulingService from '../../services/schedulingService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { CHANNELS_CONFIG, ChannelBrandIcon, getChannelConfig } from '../../config/channelsConfig';

const COMPOSER_TEMPLATES = [
  {
    id: 'bts',
    title: 'Behind the Scenes',
    tag: '#BehindTheScenes',
    caption:
      "A quick look behind the scenes of what we're building this week.\n\nHere's one small change that made a big impact:\n- What we tested\n- What surprised us\n\nWould you try this?",
  },
  {
    id: 'tips',
    title: '3 Actionable Tips',
    tag: '#CreatorTips',
    caption:
      '3 practical lessons to ship better content in half the time:\n\n1. Hook in the first sentence\n2. Focus on one concrete takeaway\n3. End with a conversation prompt',
  },
  {
    id: 'poll',
    title: 'Audience Poll',
    tag: '#Community',
    caption:
      'Quick question for your feed:\n\nWhich format gives you the best engagement right now?\nA) Reels / short video\nB) Carousel breakdowns\nC) Conversation threads',
  },
  {
    id: 'spotlight',
    title: 'Product Spotlight',
    tag: '#Launch',
    caption:
      'Stop scrambling for daily posts.\n\nDraft once, preview per channel, and slot straight into your weekly queue.\n\nStart with 1 scheduled post today.',
  },
];

const QUICK_EMOJIS = ['🚀', '✨', '🔥', '💡', '📌', '🎯', '❤️', '👏', '🙌', '📸', '📅', '👇'];

const HASHTAG_BUNDLES = [
  '#SocialMedia #ContentCreator #Growth',
  '#BehindTheScenes #Workflow #Creators',
  '#ProductLaunch #DigitalMarketing #Tips',
];

const AI_TONES = ['Viral Hook', 'Educational', 'Conversational', 'Product Launch'];

export default function CreatePostModal({ modalState, onClose }) {
  if (!modalState?.isOpen) return null;

  return (
    <CreatePostModalContent
      key={modalState.nonce || 'open'}
      modalState={modalState}
      onClose={onClose}
    />
  );
}

function CreatePostModalContent({ modalState, onClose }) {
  const { showToast } = useToast();
  const {
    accounts,
    selectedAccount,
    fetchAccounts,
    fetchHomeSummary,
    openConnectChannelModal,
  } = useSocialAccounts();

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

  const [caption, setCaption] = useState(modalState.initialCaption || '');
  const [selectedAccountIds, setSelectedAccountIds] = useState(() => {
    if (modalState.initialAccountId) return [Number(modalState.initialAccountId)];
    if (selectedAccount?.id) return [selectedAccount.id];
    if (uniqueAccounts.length > 0) return [uniqueAccounts[0].id];
    return [];
  });
  const [previewPlatform, setPreviewPlatform] = useState(
    modalState.initialPlatform || selectedAccount?.platform || CHANNELS_CONFIG[0].id
  );
  const [formatType, setFormatType] = useState('feed'); // 'feed' | 'reel'

  // Tags & Toolbar Panels
  const [tag, setTag] = useState(modalState.initialTag || '');
  const [customTagInput, setCustomTagInput] = useState('');
  const [savedTags, setSavedTags] = useState([]);
  const [tagsMenuOpen, setTagsMenuOpen] = useState(false);

  const [showTemplates, setShowTemplates] = useState(false);
  const [showAiBar, setShowAiBar] = useState(false);
  const [aiTopic, setAiTopic] = useState('');
  const [aiTone, setAiTone] = useState(AI_TONES[0]);
  const [aiVariations, setAiVariations] = useState([]);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiError, setAiError] = useState('');

  const [showPreview, setShowPreview] = useState(true);
  const [isExpanded, setIsExpanded] = useState(false);

  // Media attachment state
  const [mediaId, setMediaId] = useState(null);
  const [mediaType, setMediaType] = useState('image');
  const [mediaUrl, setMediaUrl] = useState('');
  const [mediaThumbnail, setMediaThumbnail] = useState('');
  const [mediaFrames, setMediaFrames] = useState([]);
  const [mediaName, setMediaName] = useState('');
  const [uploadingMedia, setUploadingMedia] = useState(false);
  const [mediaError, setMediaError] = useState('');
  const [isDraggingMedia, setIsDraggingMedia] = useState(false);
  const [vaultMedia, setVaultMedia] = useState([]);
  const [showVaultPicker, setShowVaultPicker] = useState(false);
  const [showUrlInput, setShowUrlInput] = useState(false);
  const [mediaUrlDraft, setMediaUrlDraft] = useState('');

  // Bottom mini-toolbar popovers & schedule options
  const [miniMenu, setMiniMenu] = useState(null); // 'plus' | 'emoji' | 'hashtag' | null
  const [dispatchType, setDispatchType] = useState(modalState.initialDate ? 'custom' : 'queue');
  const [customDate, setCustomDate] = useState(
    () => modalState.initialDate || new Date(Date.now() + 86400000).toISOString().split('T')[0]
  );
  const [customTime, setCustomTime] = useState(modalState.initialTime || '13:00');
  const [dispatchMenuOpen, setDispatchMenuOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const fileInputRef = useRef(null);
  const textareaRef = useRef(null);
  const captionRef = useRef(caption);

  useEffect(() => {
    captionRef.current = caption;
  }, [caption]);

  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  const loadTags = async () => {
    try {
      const { data } = await api.get('/api/scheduling/calendar/?include_slots=1');
      if (Array.isArray(data?.tags)) setSavedTags(data.tags);
    } catch {
      // optional hint
    }
  };

  const activeChannels = uniqueAccounts.filter((a) => selectedAccountIds.includes(a.id));
  const primaryActiveAccount = activeChannels[0] || null;
  const effectivePreviewPlatform = primaryActiveAccount?.platform || previewPlatform;
  const activeChannelConfig = getChannelConfig(effectivePreviewPlatform);
  const maxChars = activeChannelConfig.constraints?.maxChars || 2200;
  const overLimit = caption.length > maxChars;
  const hasInstagramSelected = activeChannels.some((a) => a.platform === 'instagram');

  const toggleAccount = (acc) => {
    setSelectedAccountIds((prev) =>
      prev.includes(acc.id) ? prev.filter((id) => id !== acc.id) : [...prev, acc.id]
    );
    setPreviewPlatform(acc.platform);
  };

  const applyAttachedAsset = (rawAsset) => {
    const norm = normalizeMediaAsset(rawAsset);
    if (!norm) return null;
    setMediaId(norm.id);
    setMediaType(norm.fileType);
    setMediaUrl(norm.fileUrl);
    setMediaThumbnail(norm.thumbnailUrl);
    setMediaFrames(norm.frameUrls);
    setMediaName(norm.filename);
    setMediaError('');
    if (norm.fileType === 'video') {
      setFormatType('reel');
    }
    return norm;
  };

  const triggerAutoCaptionForAsset = async (asset) => {
    if (!asset?.id) return;
    setAiLoading(true);
    setAiError('');
    try {
      const data = await aiService.generateCaption({
        media_id: asset.id,
        tone: aiTone,
        platform: activeChannelConfig.name,
        topic: aiTopic.trim() || tag.trim(),
      });
      const tags = Array.isArray(data?.hashtags) ? data.hashtags : [];
      const fullCopy = tags.length > 0 ? `${data.caption}\n\n${tags.join(' ')}` : (data?.caption || '');
      if (fullCopy && !captionRef.current.trim()) {
        setCaption(fullCopy);
      }
      if (Array.isArray(data?.variations)) {
        setAiVariations(data.variations);
      }
      showToast('AI caption & hashtags auto-filled from media!', 'success');
    } catch (err) {
      const msg = formatAiError(err);
      setAiError(msg);
      showToast(msg, 'error');
    } finally {
      setAiLoading(false);
    }
  };

  const handleFileUpload = async (file) => {
    if (!file) return;
    setUploadingMedia(true);
    setMediaError('');
    setAiError('');
    try {
      const data = await contentService.uploadMedia(file, file.name, 'composer');
      const norm = applyAttachedAsset(data);
      showToast(`Attached ${file.name}`, 'success');
      if (norm?.id && !captionRef.current.trim()) {
        await triggerAutoCaptionForAsset(norm);
      }
    } catch (err) {
      const msg = formatMediaError(err);
      setMediaError(msg);
      showToast(msg, 'error');
    } finally {
      setUploadingMedia(false);
    }
  };

  const handleOpenVaultPicker = async () => {
    setMiniMenu(null);
    setShowVaultPicker((prev) => !prev);
    try {
      const data = await contentService.getMediaFiles();
      setVaultMedia(Array.isArray(data) ? data.slice(0, 8) : []);
    } catch {
      setVaultMedia([]);
    }
  };

  const insertText = (snippet) => {
    setCaption((prev) => {
      if (!prev) return snippet;
      const needsSpace = !prev.endsWith(' ') && !prev.endsWith('\n');
      return `${prev}${needsSpace ? ' ' : ''}${snippet}`;
    });
    setMiniMenu(null);
    textareaRef.current?.focus();
  };

  const handleGenerateAi = async (e) => {
    e.preventDefault();
    if (!aiTopic.trim() && !caption.trim() && !mediaId && !mediaUrl) {
      showToast('Enter a topic or attach media for AI Assistant.', 'info');
      return;
    }
    setAiLoading(true);
    setAiError('');
    try {
      const data = await aiService.generateCaption({
        topic: aiTopic.trim() || caption.trim(),
        tone: aiTone,
        platform: activeChannelConfig.name,
        media_id: mediaId,
        media_url: mediaId ? null : mediaUrl,
      });
      setAiVariations(Array.isArray(data?.variations) ? data.variations : []);
      showToast('Generated AI caption ideas!', 'success');
    } catch (err) {
      const msg = formatAiError(err);
      setAiError(msg);
      showToast(msg, 'error');
    } finally {
      setAiLoading(false);
    }
  };

  const handleSaveDraft = async () => {
    const clean = caption.trim();
    if (!clean) {
      showToast('Write some content before saving a draft.', 'info');
      return;
    }
    setIsSubmitting(true);
    try {
      await schedulingService.createPost({
        mode: 'draft',
        title: clean.split('\n')[0].slice(0, 60) || 'Draft Post',
        caption: clean,
        post_type: formatType,
        location: tag.trim(),
        media_id: mediaId,
        media_url: mediaUrl,
        account_ids: selectedAccountIds,
      });
      showToast('Saved as draft in Content Library & Calendar!', 'success');
      window.dispatchEvent(new Event('socialsync:schedule-updated'));
      await fetchHomeSummary();
      onClose();
    } catch (err) {
      showToast(err?.response?.data?.error || 'Could not save draft.', 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSubmitPost = async () => {
    if (uniqueAccounts.length === 0) {
      onClose();
      openConnectChannelModal(previewPlatform);
      return;
    }
    if (selectedAccountIds.length === 0) {
      showToast('Select at least one channel above to post.', 'info');
      return;
    }
    if (!caption.trim() && !mediaUrl) {
      showToast('Write a caption or attach media before posting.', 'info');
      return;
    }
    if (overLimit) {
      showToast(`Caption exceeds ${activeChannelConfig.name} ${maxChars} character limit.`, 'error');
      return;
    }

    setIsSubmitting(true);
    try {
      const scheduledIso =
        dispatchType === 'custom'
          ? `${customDate}T${customTime || '13:00'}:00`
          : undefined;

      const res = await schedulingService.createPost({
        mode: dispatchType === 'now' ? 'now' : 'schedule',
        title: caption.trim().split('\n')[0].slice(0, 60) || mediaName || 'SocialSync Post',
        caption: caption.trim(),
        location: tag.trim(),
        media_id: mediaId,
        media_url: mediaUrl,
        format_type: formatType,
        account_ids: selectedAccountIds,
        dispatch_type: dispatchType,
        scheduled_time: scheduledIso,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
      });

      const msg =
        res?.confirmation?.confirmation_message ||
        res?.message ||
        (dispatchType === 'now'
          ? 'Post published!'
          : dispatchType === 'next'
            ? 'Post prioritized (Share Next)!'
            : dispatchType === 'custom'
              ? `Post scheduled for ${customDate} ${customTime}!`
              : 'Post added to your queue!');
      showToast(msg, 'success');
      window.dispatchEvent(new Event('socialsync:schedule-updated'));
      await Promise.all([fetchAccounts(), fetchHomeSummary()]);
      onClose();
    } catch (err) {
      showToast(err.response?.data?.error || 'Could not publish or schedule post.', 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  const dispatchLabelMap = {
    queue: 'Add to Queue',
    next: 'Share Next',
    custom: 'Schedule Post',
    now: 'Share Now',
  };

  const hasPreviewContent = Boolean(caption.trim() || mediaUrl);

  return (
    <div
      className="fixed inset-0 z-[90] bg-black/55 backdrop-blur-xs flex items-center justify-center p-3 sm:p-5"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-label="Create Post Composer"
        className={`w-full rounded-2xl bg-surface-container-lowest border border-outline-variant/45 shadow-2xl flex flex-col overflow-hidden transition-all duration-150 ${
          isExpanded ? 'max-w-6xl h-[88vh]' : 'max-w-4xl max-h-[88vh]'
        }`}
      >
        {/* 1. Buffer-Style Composer Top Header */}
        <div className="px-5 py-3.5 border-b border-outline-variant/25 flex flex-wrap items-center justify-between gap-3 bg-surface-container-low/40 flex-shrink-0">
          <div className="flex items-center gap-3 relative">
            <h2 className="text-base font-bold text-on-surface tracking-tight">Create Post</h2>

            {/* Tags Dropdown Pill */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setTagsMenuOpen((p) => !p);
                  if (!tagsMenuOpen) loadTags();
                }}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-semibold transition-colors cursor-pointer ${
                  tag
                    ? 'bg-primary/10 border-primary/35 text-primary'
                    : 'bg-surface border-outline-variant/45 text-on-surface-variant hover:text-on-surface'
                }`}
              >
                <span className="material-symbols-outlined text-[15px]">sell</span>
                <span>{tag || 'Tags'}</span>
                <span className="material-symbols-outlined text-[15px]">expand_more</span>
              </button>

              {tagsMenuOpen && (
                <div className="absolute left-0 top-full mt-1.5 w-60 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-2 z-50 space-y-2">
                  <div className="flex items-center gap-1.5">
                    <input
                      type="text"
                      value={customTagInput}
                      onChange={(e) => setCustomTagInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' && customTagInput.trim()) {
                          e.preventDefault();
                          setTag(customTagInput.trim());
                          setCustomTagInput('');
                          setTagsMenuOpen(false);
                        }
                      }}
                      placeholder="Add tag (e.g. #Launch)..."
                      className="flex-1 px-2.5 py-1 rounded-lg bg-surface border border-outline-variant/45 text-xs text-on-surface focus:outline-none focus:border-primary"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        if (!customTagInput.trim()) return;
                        setTag(customTagInput.trim());
                        setCustomTagInput('');
                        setTagsMenuOpen(false);
                      }}
                      className="px-2 py-1 rounded-lg bg-primary text-on-primary text-xs font-bold cursor-pointer"
                    >
                      Set
                    </button>
                  </div>
                  {tag && (
                    <button
                      type="button"
                      onClick={() => {
                        setTag('');
                        setTagsMenuOpen(false);
                      }}
                      className="w-full text-left px-2 py-1 rounded-lg text-xs text-error hover:bg-error-container/30 font-semibold cursor-pointer"
                    >
                      Clear tag ({tag})
                    </button>
                  )}
                  {savedTags.length > 0 && (
                    <div className="pt-1 border-t border-outline-variant/25 space-y-0.5 max-h-36 overflow-y-auto">
                      {savedTags.map((t) => (
                        <button
                          key={t}
                          type="button"
                          onClick={() => {
                            setTag(t);
                            setTagsMenuOpen(false);
                          }}
                          className="w-full text-left px-2 py-1 rounded-lg text-xs text-on-surface hover:bg-surface-container truncate cursor-pointer"
                        >
                          {t}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-1.5 flex-wrap">
            <button
              type="button"
              onClick={() => {
                setShowTemplates((p) => !p);
                setShowAiBar(false);
              }}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                showTemplates
                  ? 'bg-primary/12 text-primary'
                  : 'text-on-surface-variant hover:text-on-surface hover:bg-surface-container'
              }`}
            >
              <span className="material-symbols-outlined text-[16px]">description</span>
              <span>Templates</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setShowAiBar((p) => !p);
                setShowTemplates(false);
              }}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                showAiBar
                  ? 'bg-primary/12 text-primary'
                  : 'text-on-surface-variant hover:text-on-surface hover:bg-surface-container'
              }`}
            >
              <span className="material-symbols-outlined text-[16px]">auto_awesome</span>
              <span>AI Assistant</span>
            </button>

            <button
              type="button"
              onClick={() => setShowPreview((p) => !p)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                showPreview
                  ? 'bg-primary-container/15 border-primary/35 text-primary'
                  : 'border-transparent text-on-surface-variant hover:bg-surface-container'
              }`}
            >
              <span className="material-symbols-outlined text-[16px]">visibility</span>
              <span>Preview</span>
            </button>

            <button
              type="button"
              onClick={() => setIsExpanded((p) => !p)}
              title={isExpanded ? 'Compact size' : 'Expand composer'}
              className="p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container cursor-pointer hidden sm:inline-flex"
            >
              <span className="material-symbols-outlined text-[18px]">
                {isExpanded ? 'close_fullscreen' : 'open_in_full'}
              </span>
            </button>

            <button
              type="button"
              onClick={onClose}
              aria-label="Close Create Post Modal"
              className="p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container cursor-pointer"
            >
              <span className="material-symbols-outlined text-[20px]">close</span>
            </button>
          </div>
        </div>

        {/* Optional Collapsible Templates / AI Assistant Drawers */}
        {showTemplates && (
          <div className="px-5 py-3 border-b border-outline-variant/25 bg-surface-container-low/50 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 flex-shrink-0">
            {COMPOSER_TEMPLATES.map((tpl) => (
              <button
                key={tpl.id}
                type="button"
                onClick={() => {
                  setCaption(tpl.caption);
                  if (!tag) setTag(tpl.tag);
                  setShowTemplates(false);
                }}
                className="p-2.5 rounded-xl bg-surface-container-lowest border border-outline-variant/35 hover:border-primary text-left space-y-1 cursor-pointer"
              >
                <span className="text-[10px] font-bold text-primary">{tpl.tag}</span>
                <p className="text-xs font-bold text-on-surface">{tpl.title}</p>
                <p className="text-[11px] text-on-surface-variant line-clamp-2">{tpl.caption}</p>
              </button>
            ))}
          </div>
        )}

        {showAiBar && (
          <div className="px-5 py-3 border-b border-outline-variant/25 bg-primary/5 space-y-2.5 flex-shrink-0">
            <form onSubmit={handleGenerateAi} className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={aiTopic}
                onChange={(e) => setAiTopic(e.target.value)}
                placeholder="Describe what you want to write about..."
                className="flex-1 min-w-[200px] px-3 py-1.5 rounded-xl bg-surface border border-outline-variant/50 text-xs text-on-surface focus:outline-none focus:border-primary"
              />
              <select
                value={aiTone}
                onChange={(e) => setAiTone(e.target.value)}
                className="px-2.5 py-1.5 rounded-xl bg-surface border border-outline-variant/50 text-xs text-on-surface"
              >
                {AI_TONES.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                disabled={aiLoading}
                className="px-3.5 py-1.5 rounded-xl bg-primary-container hover:bg-primary text-on-primary text-xs font-bold cursor-pointer disabled:opacity-50"
              >
                {aiLoading ? 'Generating...' : 'Generate Ideas'}
              </button>
            </form>
            {aiError && (
              <div className="p-2 rounded-xl bg-error-container/30 border border-error/30 text-xs text-error">
                {aiError}
              </div>
            )}
            {aiVariations.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                {aiVariations.map((v, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => {
                      const tags = Array.isArray(v.hashtags) && v.hashtags.length > 0 ? `\n\n${v.hashtags.join(' ')}` : '';
                      setCaption(`${v.caption || ''}${tags}`);
                      setShowAiBar(false);
                    }}
                    className="p-2.5 rounded-xl bg-surface-container-lowest border border-outline-variant/40 hover:border-primary text-left cursor-pointer"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-[10px] font-bold text-primary uppercase">
                        {v.tone || v.angle || `Option ${idx + 1}`}
                      </p>
                      {v.viral_score !== undefined && (
                        <span className="text-[10px] font-bold text-tertiary">
                          Score {v.viral_score}
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-on-surface line-clamp-3 mt-0.5">{v.caption}</p>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* 2. Main Split Body: Left Channel Bar + Editor | Right Post Previews */}
        <div className="flex-1 min-h-0 overflow-y-auto grid grid-cols-1 lg:grid-cols-12">
          {/* LEFT COMPOSER COLUMN */}
          <div
            className={`${
              showPreview ? 'lg:col-span-7 border-b lg:border-b-0 lg:border-r border-outline-variant/25' : 'lg:col-span-12'
            } p-5 flex flex-col space-y-3.5`}
          >
            {/* Channel Icon Strip (Connected accounts or previewable networks) */}
            <div className="flex items-center justify-between gap-2 flex-wrap">
              {uniqueAccounts.length > 0 ? (
                <div className="flex items-center gap-2 flex-wrap">
                  {uniqueAccounts.map((acc) => {
                    const isSelected = selectedAccountIds.includes(acc.id);
                    return (
                      <button
                        key={acc.id}
                        type="button"
                        onClick={() => toggleAccount(acc)}
                        title={acc.username || acc.name}
                        className={`inline-flex items-center gap-2 px-2.5 py-1.5 rounded-xl border text-xs font-semibold transition-all cursor-pointer ${
                          isSelected
                            ? 'bg-primary/10 border-primary text-on-surface shadow-2xs'
                            : 'bg-surface-container-low/60 border-outline-variant/40 text-on-surface-variant opacity-75 hover:opacity-100'
                        }`}
                      >
                        <ChannelBrandIcon platform={acc.platform} size={20} rounded="rounded-md" />
                        <span className="max-w-[110px] truncate">
                          {(acc.username || acc.name).replace(/^@/, '')}
                        </span>
                      </button>
                    );
                  })}
                  <button
                    type="button"
                    onClick={() => {
                      onClose();
                      openConnectChannelModal(null);
                    }}
                    title="Connect a New Channel"
                    className="w-8 h-8 rounded-xl border border-dashed border-outline-variant/65 hover:border-primary hover:text-primary text-on-surface-variant flex items-center justify-center cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[16px]">add</span>
                  </button>
                </div>
              ) : (
                <div className="flex items-center gap-2 flex-wrap">
                  {CHANNELS_CONFIG.map((ch) => {
                    const active = previewPlatform === ch.id;
                    return (
                      <button
                        key={ch.id}
                        type="button"
                        onClick={() => setPreviewPlatform(ch.id)}
                        title={`Preview ${ch.name} post`}
                        className={`p-1 rounded-xl border transition-all cursor-pointer ${
                          active
                            ? 'border-primary ring-2 ring-primary/20'
                            : 'border-outline-variant/35 opacity-75 hover:opacity-100'
                        }`}
                      >
                        <ChannelBrandIcon platform={ch.id} size={26} rounded="rounded-lg" />
                      </button>
                    );
                  })}
                </div>
              )}

              {hasInstagramSelected && (
                <div className="inline-flex items-center p-0.5 rounded-lg bg-surface-container-low border border-outline-variant/35 text-[11px] font-semibold">
                  {['feed', 'reel'].map((f) => (
                    <button
                      key={f}
                      type="button"
                      onClick={() => setFormatType(f)}
                      className={`px-2.5 py-1 rounded-md capitalize cursor-pointer ${
                        formatType === f
                          ? 'bg-surface-container-lowest text-primary shadow-2xs font-bold'
                          : 'text-on-surface-variant'
                      }`}
                    >
                      {f}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Buffer Editor Card */}
            <div className="flex-1 flex flex-col justify-between rounded-xl border border-outline-variant/45 bg-surface-container-low/35 p-4 space-y-3 min-h-[260px]">
              <div className="relative flex-1 flex flex-col">
                <textarea
                  ref={textareaRef}
                  value={caption}
                  onChange={(e) => setCaption(e.target.value)}
                  placeholder="Start writing your post..."
                  rows={6}
                  className="w-full flex-1 bg-transparent text-sm text-on-surface placeholder:text-on-surface-variant/65 focus:outline-none resize-none leading-relaxed"
                />
                {!caption && (
                  <button
                    type="button"
                    onClick={() => setShowTemplates(true)}
                    className="self-start inline-flex items-center gap-1 text-[11px] font-semibold text-primary hover:underline cursor-pointer mt-1"
                  >
                    <span className="material-symbols-outlined text-[14px]">description</span>
                    <span>Get inspired with Templates</span>
                  </button>
                )}
              </div>

              {/* Media Dropzone OR Attached Media Preview */}
              <div className="space-y-2">
                {mediaError && (
                  <div className="p-2 rounded-lg bg-error-container/30 border border-error/30 text-xs text-error">
                    {mediaError}
                  </div>
                )}
                {aiLoading && mediaUrl && (
                  <p className="text-[11px] text-primary font-semibold flex items-center gap-1.5">
                    <span className="material-symbols-outlined text-[13px] animate-spin">progress_activity</span>
                    <span>Gemini is analyzing uploaded media to draft caption &amp; hashtags...</span>
                  </p>
                )}
                {mediaUrl ? (
                  <div className="relative inline-flex items-center gap-3 p-2 rounded-xl bg-surface-container-lowest border border-outline-variant/40">
                    {mediaType === 'video' || mediaUrl.match(/\.(mp4|mov|webm)(\?|$)/i) ? (
                      mediaThumbnail ? (
                        <img src={mediaThumbnail} alt={mediaName || 'Video attachment'} className="w-16 h-16 rounded-lg object-cover bg-surface" />
                      ) : (
                        <video src={mediaUrl} className="w-16 h-16 rounded-lg object-cover bg-surface" muted />
                      )
                    ) : (
                      <img src={mediaUrl} alt={mediaName || 'Attachment'} className="w-16 h-16 rounded-lg object-cover" />
                    )}
                    <div className="min-w-0 pr-6">
                      <p className="text-xs font-bold text-on-surface truncate max-w-[180px]">
                        {mediaName || 'Attached media'}
                      </p>
                      <p className="text-[11px] text-emerald-700 font-medium">
                        {mediaType === 'video' && mediaFrames.length > 0
                          ? `Ready (${mediaFrames.length} frames extracted)`
                          : 'Ready to publish'}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setMediaId(null);
                        setMediaType('image');
                        setMediaUrl('');
                        setMediaThumbnail('');
                        setMediaFrames([]);
                        setMediaName('');
                      }}
                      title="Remove attachment"
                      className="absolute top-1.5 right-1.5 p-0.5 rounded-md bg-surface-container text-on-surface-variant hover:text-error cursor-pointer"
                    >
                      <span className="material-symbols-outlined text-[15px]">close</span>
                    </button>
                  </div>
                ) : (
                  <div
                    onDragOver={(e) => {
                      e.preventDefault();
                      setIsDraggingMedia(true);
                    }}
                    onDragLeave={() => setIsDraggingMedia(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setIsDraggingMedia(false);
                      const file = e.dataTransfer.files?.[0];
                      if (file) handleFileUpload(file);
                    }}
                    onClick={() => fileInputRef.current?.click()}
                    className={`w-44 h-24 rounded-xl border border-dashed flex flex-col items-center justify-center text-center px-2 cursor-pointer transition-colors ${
                      isDraggingMedia
                        ? 'border-primary bg-primary/5'
                        : 'border-outline-variant/65 hover:border-primary bg-surface-container-lowest/60'
                    }`}
                  >
                    <span className="material-symbols-outlined text-[22px] text-on-surface-variant">
                      add_photo_alternate
                    </span>
                    <span className="text-[11px] text-on-surface-variant mt-1 leading-tight">
                      {uploadingMedia ? (
                        'Uploading...'
                      ) : (
                        <>
                          Drag &amp; drop or{' '}
                          <span className="text-primary font-semibold underline">select a file</span>
                        </>
                      )}
                    </span>
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept="image/*,video/*"
                      onChange={(e) => {
                        const file = e.target.files?.[0];
                        e.target.value = '';
                        if (file) handleFileUpload(file);
                      }}
                      className="hidden"
                    />
                  </div>
                )}

                {showUrlInput && (
                  <div className="flex items-center gap-2">
                    <input
                      type="url"
                      value={mediaUrlDraft}
                      onChange={(e) => setMediaUrlDraft(e.target.value)}
                      placeholder="https://example.com/image.jpg"
                      className="flex-1 px-2.5 py-1.5 rounded-lg bg-surface border border-outline-variant/45 text-xs text-on-surface focus:outline-none focus:border-primary"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        if (mediaUrlDraft.trim()) {
                          setMediaId(null);
                          setMediaType('image');
                          setMediaUrl(mediaUrlDraft.trim());
                          setMediaName('External Image');
                          setMediaUrlDraft('');
                          setShowUrlInput(false);
                        }
                      }}
                      className="px-2.5 py-1.5 rounded-lg bg-primary text-on-primary text-xs font-bold cursor-pointer"
                    >
                      Attach
                    </button>
                  </div>
                )}

                {showVaultPicker && (
                  <div className="p-2.5 rounded-xl bg-surface-container-lowest border border-outline-variant/40 space-y-2">
                    <div className="flex items-center justify-between text-[11px] font-bold text-on-surface-variant">
                      <span>Select from Media Vault</span>
                      <button
                        type="button"
                        onClick={() => setShowVaultPicker(false)}
                        className="text-on-surface hover:text-primary cursor-pointer"
                      >
                        Close
                      </button>
                    </div>
                    {vaultMedia.length === 0 ? (
                      <p className="text-[11px] text-on-surface-variant">No uploaded media files yet.</p>
                    ) : (
                      <div className="grid grid-cols-4 gap-2">
                        {vaultMedia.map((m) => {
                          const norm = normalizeMediaAsset(m);
                          return (
                            <button
                              key={m.id}
                              type="button"
                              onClick={() => {
                                const selected = applyAttachedAsset(m);
                                setShowVaultPicker(false);
                                if (selected?.id && !captionRef.current.trim()) {
                                  triggerAutoCaptionForAsset(selected);
                                }
                              }}
                              className="aspect-square rounded-lg overflow-hidden border border-outline-variant/35 hover:border-primary cursor-pointer"
                            >
                              <img src={norm.thumbnailUrl || norm.fileUrl} alt={norm.filename} className="w-full h-full object-cover" />
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Bottom Mini Toolbar (+ v | Emoji | #Hashtag | Char Count) */}
              <div className="pt-2 border-t border-outline-variant/25 flex items-center justify-between relative">
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setMiniMenu((p) => (p === 'plus' ? null : 'plus'))}
                    className="px-2 py-1 rounded-lg hover:bg-surface-container text-on-surface-variant hover:text-on-surface text-xs font-semibold flex items-center cursor-pointer"
                    title="More media options"
                  >
                    <span className="material-symbols-outlined text-[17px]">add</span>
                    <span className="material-symbols-outlined text-[14px]">expand_more</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => setMiniMenu((p) => (p === 'emoji' ? null : 'emoji'))}
                    className="p-1.5 rounded-lg hover:bg-surface-container text-on-surface-variant hover:text-on-surface cursor-pointer"
                    title="Insert emoji"
                  >
                    <span className="material-symbols-outlined text-[17px]">sentiment_satisfied</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => setMiniMenu((p) => (p === 'hashtag' ? null : 'hashtag'))}
                    className="px-2 py-1 rounded-lg hover:bg-surface-container text-on-surface-variant hover:text-on-surface text-xs font-bold cursor-pointer"
                    title="Insert hashtag bundle"
                  >
                    #
                  </button>
                </div>

                <span
                  className={`text-[11px] font-semibold ${
                    overLimit ? 'text-error' : 'text-on-surface-variant'
                  }`}
                >
                  {caption.length} / {maxChars}
                </span>

                {miniMenu === 'plus' && (
                  <div className="absolute left-0 bottom-full mb-1.5 w-48 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-1 z-40">
                    <button
                      type="button"
                      onClick={handleOpenVaultPicker}
                      className="w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-semibold text-on-surface hover:bg-surface-container cursor-pointer"
                    >
                      Pick from Media Vault
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setShowUrlInput((p) => !p);
                        setMiniMenu(null);
                      }}
                      className="w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-semibold text-on-surface hover:bg-surface-container cursor-pointer"
                    >
                      Paste Media URL
                    </button>
                  </div>
                )}

                {miniMenu === 'emoji' && (
                  <div className="absolute left-8 bottom-full mb-1.5 p-2 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl grid grid-cols-6 gap-1 z-40">
                    {QUICK_EMOJIS.map((em) => (
                      <button
                        key={em}
                        type="button"
                        onClick={() => insertText(em)}
                        className="w-7 h-7 rounded-lg hover:bg-surface-container text-sm flex items-center justify-center cursor-pointer"
                      >
                        {em}
                      </button>
                    ))}
                  </div>
                )}

                {miniMenu === 'hashtag' && (
                  <div className="absolute left-16 bottom-full mb-1.5 w-64 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-1.5 z-40 space-y-1">
                    {HASHTAG_BUNDLES.map((bundle) => (
                      <button
                        key={bundle}
                        type="button"
                        onClick={() => insertText(bundle)}
                        className="w-full text-left px-2.5 py-1.5 rounded-lg text-[11px] font-semibold text-primary hover:bg-primary/10 cursor-pointer"
                      >
                        {bundle}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* RIGHT LIVE POST PREVIEWS PANE (Matches Buffer right pane) */}
          {showPreview && (
            <div className="lg:col-span-5 p-5 bg-surface-container-low/25 flex flex-col">
              <div className="flex items-center gap-1.5 mb-3">
                <h3 className="text-sm font-bold text-on-surface">Post Previews</h3>
                <span
                  className="material-symbols-outlined text-[15px] text-outline"
                  title="Live preview updates as you write or attach media"
                >
                  info
                </span>
              </div>

              {!hasPreviewContent ? (
                <div className="flex-1 flex flex-col items-center justify-center text-center py-10 px-4">
                  <div className="relative w-24 h-24 rounded-2xl border border-outline-variant/40 bg-surface-container-lowest/70 p-3 flex flex-col justify-between shadow-2xs">
                    <span className="material-symbols-outlined text-[16px] text-primary/60 absolute -top-2.5 -right-2.5">
                      auto_awesome
                    </span>
                    <span className="material-symbols-outlined text-[15px] text-primary/50 absolute -bottom-2 -left-2.5">
                      auto_awesome
                    </span>
                    <div className="flex items-center gap-1.5">
                      <span className="w-3.5 h-3.5 rounded-full bg-outline-variant/40" />
                      <span className="h-2 flex-1 rounded bg-outline-variant/35" />
                    </div>
                    <div className="h-10 rounded-lg bg-outline-variant/25" />
                    <div className="space-y-1">
                      <span className="block h-1.5 w-3/4 rounded bg-outline-variant/35" />
                      <span className="block h-1.5 w-1/2 rounded bg-outline-variant/30" />
                    </div>
                  </div>
                  <p className="text-xs font-medium text-on-surface-variant mt-4">
                    See your post&apos;s preview here
                  </p>
                </div>
              ) : (
                <div className="rounded-2xl bg-surface-container-lowest border border-outline-variant/35 shadow-sm overflow-hidden">
                  <div className="px-3.5 py-2.5 border-b border-outline-variant/20 flex items-center justify-between">
                    <div className="flex items-center gap-2 min-w-0">
                      <ChannelBrandIcon platform={effectivePreviewPlatform} size={26} rounded="rounded-full" />
                      <div className="min-w-0">
                        <p className="text-xs font-bold text-on-surface truncate">
                          {primaryActiveAccount?.username || activeChannelConfig.name}
                        </p>
                        <p className="text-[10px] text-on-surface-variant">
                          {activeChannelConfig.name} · {formatType === 'reel' ? 'Reel' : 'Post'} Preview
                        </p>
                      </div>
                    </div>
                    {tag && (
                      <span className="px-2 py-0.5 rounded bg-primary/10 text-primary text-[10px] font-bold">
                        {tag}
                      </span>
                    )}
                  </div>

                  {mediaUrl && (
                    <div className="bg-surface-container max-h-60 overflow-hidden flex items-center justify-center">
                      {mediaType === 'video' || mediaUrl.match(/\.(mp4|mov|webm)(\?|$)/i) ? (
                        <video src={mediaUrl} poster={mediaThumbnail || undefined} className="w-full max-h-60 object-cover" controls />
                      ) : (
                        <img src={mediaUrl} alt="Preview" className="w-full max-h-60 object-cover" />
                      )}
                    </div>
                  )}

                  {caption.trim() && (
                    <div className="p-3.5 text-xs text-on-surface whitespace-pre-wrap leading-relaxed break-words">
                      {caption}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* 3. Modal Footer Bar */}
        <div className="px-5 py-3.5 border-t border-outline-variant/25 bg-surface-container-low/40 flex flex-wrap items-center justify-between gap-3 flex-shrink-0">
          <button
            type="button"
            disabled={isSubmitting}
            onClick={handleSaveDraft}
            className="px-3.5 py-2 rounded-xl border border-outline-variant/45 bg-surface-container-lowest hover:bg-surface-container text-xs font-bold text-on-surface transition-colors cursor-pointer disabled:opacity-50"
          >
            Save Draft
          </button>

          {uniqueAccounts.length === 0 ? (
            <button
              type="button"
              onClick={handleSubmitPost}
              className="px-5 py-2.5 rounded-xl bg-primary-container hover:bg-primary text-on-primary text-xs font-bold shadow-sm transition-colors cursor-pointer"
            >
              Connect a Channel to Post
            </button>
          ) : (
            <div className="flex flex-wrap items-center gap-2 relative">
              {dispatchType === 'custom' && (
                <div className="flex items-center gap-1.5">
                  <input
                    type="date"
                    value={customDate}
                    onChange={(e) => setCustomDate(e.target.value)}
                    className="px-2.5 py-1.5 rounded-lg bg-surface border border-outline-variant/45 text-xs text-on-surface"
                  />
                  <input
                    type="time"
                    value={customTime}
                    onChange={(e) => setCustomTime(e.target.value)}
                    className="px-2 py-1.5 rounded-lg bg-surface border border-outline-variant/45 text-xs text-on-surface"
                  />
                </div>
              )}

              <div className="inline-flex rounded-xl shadow-sm relative">
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={handleSubmitPost}
                  className="px-4 py-2.5 rounded-l-xl bg-primary-container hover:bg-primary text-on-primary text-xs font-bold transition-colors cursor-pointer disabled:opacity-50"
                >
                  {isSubmitting ? 'Saving...' : dispatchLabelMap[dispatchType]}
                </button>
                <button
                  type="button"
                  onClick={() => setDispatchMenuOpen((p) => !p)}
                  aria-label="Choose schedule timing mode"
                  className="px-2 py-2.5 rounded-r-xl bg-primary-container hover:bg-primary text-on-primary border-l border-white/20 flex items-center cursor-pointer"
                >
                  <span className="material-symbols-outlined text-[16px]">expand_more</span>
                </button>

                {dispatchMenuOpen && (
                  <div className="absolute right-0 bottom-full mb-1.5 w-48 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-1 z-50 space-y-0.5">
                    {[
                      { id: 'queue', label: 'Add to Queue' },
                      { id: 'next', label: 'Share Next' },
                      { id: 'custom', label: 'Schedule Custom Time' },
                      { id: 'now', label: 'Share Now' },
                    ].map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => {
                          setDispatchType(opt.id);
                          setDispatchMenuOpen(false);
                        }}
                        className={`w-full text-left px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                          dispatchType === opt.id
                            ? 'bg-primary/12 text-primary'
                            : 'text-on-surface hover:bg-surface-container'
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

