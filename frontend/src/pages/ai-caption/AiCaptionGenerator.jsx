import React, { useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import aiService, { formatAiError } from '../../services/aiService';
import contentService, { formatMediaError, normalizeMediaAsset } from '../../services/contentService';
import { useToast } from '../../context/ToastContext';

const TONE_OPTIONS = [
  'Viral Hook',
  'Educational & Actionable',
  'Professional & Authoritative',
  'Minimalist & Punchy',
  'Conversational & Casual',
];

export default function AiCaptionGenerator() {
  const [topic, setTopic] = useState('');
  const [selectedTone, setSelectedTone] = useState(TONE_OPTIONS[0]);
  const [targetPlatform, setTargetPlatform] = useState('Instagram Reel');
  const [variations, setVariations] = useState([]);
  const [generationMeta, setGenerationMeta] = useState(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const [aiError, setAiError] = useState('');
  const [copiedId, setCopiedId] = useState(null);

  const [rawAttachedMedia, setRawAttachedMedia] = useState(null);
  const [attachedMedia, setAttachedMedia] = useState(null);
  const [isUploadingMedia, setIsUploadingMedia] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const [isDragging, setIsDragging] = useState(false);
  const [vaultOpen, setVaultOpen] = useState(false);
  const [vaultAssets, setVaultAssets] = useState([]);
  const [loadingVault, setLoadingVault] = useState(false);

  const fileInputRef = useRef(null);
  const { showToast } = useToast();
  const navigate = useNavigate();

  const handleAttachFile = async (file) => {
    if (!file) return;
    setIsUploadingMedia(true);
    setUploadError('');
    try {
      const uploaded = await contentService.uploadMedia(file, file.name, 'ai_studio');
      setRawAttachedMedia(uploaded);
      setAttachedMedia(normalizeMediaAsset(uploaded));
      showToast(`Attached ${file.name} for Gemini visual analysis`, 'success');
    } catch (err) {
      const msg = formatMediaError(err);
      setUploadError(msg);
      showToast(msg, 'error');
    } finally {
      setIsUploadingMedia(false);
    }
  };

  const handleToggleVault = async () => {
    const next = !vaultOpen;
    setVaultOpen(next);
    if (!next) return;
    setLoadingVault(true);
    try {
      const assets = await contentService.getMediaFiles();
      setVaultAssets(Array.isArray(assets) ? assets.slice(0, 8) : []);
    } catch (err) {
      showToast(formatMediaError(err), 'error');
      setVaultAssets([]);
    } finally {
      setLoadingVault(false);
    }
  };

  const handleGenerate = async () => {
    if (!topic.trim() && !attachedMedia?.id && !attachedMedia?.fileUrl) {
      const msg = 'Enter a topic/prompt or attach an image/video first.';
      setAiError(msg);
      showToast(msg, 'info');
      return;
    }

    setIsGenerating(true);
    setAiError('');
    try {
      const res = await aiService.generateCaption({
        topic: topic.trim(),
        prompt: topic.trim(),
        tone: selectedTone,
        platform: targetPlatform,
        media_id: attachedMedia?.id,
        media_url: attachedMedia?.id ? null : attachedMedia?.fileUrl,
      });

      const list = Array.isArray(res?.variations) && res.variations.length > 0
        ? res.variations
        : res?.caption
          ? [
              {
                tone: selectedTone,
                viral_score: res.viral_score ?? res.engagement_score ?? 88,
                caption: res.caption,
                hashtags: res.hashtags || [],
              },
            ]
          : [];

      const normalizedVars = list.map((item, idx) => ({
        id: `${Date.now()}-${idx}`,
        tone: item.tone || selectedTone,
        score: item.viral_score ?? item.score ?? res.viral_score ?? 88,
        caption: item.caption || '',
        hashtags: Array.isArray(item.hashtags) ? item.hashtags : res.hashtags || [],
      }));

      setVariations(normalizedVars);
      setGenerationMeta({
        framesAnalyzed: res?.media_frames_analyzed || 0,
        brandVoiceApplied: Boolean(res?.brand_voice_applied),
      });
      showToast('Captions generated via Gemini!', 'success');
    } catch (err) {
      const msg = formatAiError(err);
      setAiError(msg);
      showToast(msg, 'error');
    } finally {
      setIsGenerating(false);
    }
  };

  const handleCopy = (id, text) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    showToast('Caption copied to clipboard', 'info');
    setTimeout(() => setCopiedId(null), 2500);
  };

  return (
    <div className="flex flex-col w-full space-y-space-xl">
      {/* Header */}
      <div>
        <h1 className="font-headline-xl text-headline-xl text-on-surface tracking-tight font-bold">
          AI Caption Studio
        </h1>
        <p className="font-body-md text-body-md text-on-surface-variant">
          Generate high-converting hook captions and curated hashtag clusters from images, videos, and your brand voice.
        </p>
      </div>

      {/* Main Studio Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-space-lg items-start">
        {/* Controls Card (5 cols) */}
        <div className="lg:col-span-5 bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-5">
          {/* Media Drop / Select */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <label className="block font-label-md text-label-md text-on-surface font-bold">
                Media Context (Optional Image or Video)
              </label>
              <button
                type="button"
                onClick={handleToggleVault}
                className="text-xs font-semibold text-primary hover:underline cursor-pointer"
              >
                {vaultOpen ? 'Hide Vault' : 'Pick from Vault'}
              </button>
            </div>

            {uploadError && (
              <div className="p-2 rounded-lg bg-error-container/30 border border-error/30 text-xs text-error">
                {uploadError}
              </div>
            )}

            <input
              ref={fileInputRef}
              type="file"
              accept="image/*,video/*"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = '';
                if (file) handleAttachFile(file);
              }}
            />

            {attachedMedia ? (
              <div className="flex items-center justify-between gap-3 p-2.5 rounded-xl bg-surface-container-low border border-outline-variant/35">
                <div className="flex items-center gap-3 min-w-0">
                  <img
                    src={attachedMedia.thumbnailUrl || attachedMedia.fileUrl}
                    alt={attachedMedia.filename}
                    className="w-14 h-14 rounded-lg object-cover bg-surface-container flex-shrink-0"
                  />
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-on-surface truncate">{attachedMedia.filename}</p>
                    <p className="text-[11px] text-on-surface-variant">
                      {attachedMedia.fileType.toUpperCase()}
                      {attachedMedia.frameUrls.length > 0 ? ` • ${attachedMedia.frameUrls.length} frames extracted` : ''}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setAttachedMedia(null);
                    setRawAttachedMedia(null);
                  }}
                  className="p-1 rounded-lg text-on-surface-variant hover:text-error cursor-pointer"
                  title="Remove media"
                >
                  <span className="material-symbols-outlined text-[18px]">close</span>
                </button>
              </div>
            ) : (
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setIsDragging(true);
                }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setIsDragging(false);
                  const file = e.dataTransfer.files?.[0];
                  if (file) handleAttachFile(file);
                }}
                onClick={() => fileInputRef.current?.click()}
                className={`p-4 rounded-xl border border-dashed text-center cursor-pointer transition-colors ${
                  isDragging ? 'border-primary bg-primary/5' : 'border-outline-variant/55 hover:border-primary bg-surface-container-low/40'
                }`}
              >
                <span className="material-symbols-outlined text-[22px] text-primary">
                  {isUploadingMedia ? 'hourglass_top' : 'add_photo_alternate'}
                </span>
                <p className="text-xs font-semibold text-on-surface mt-1">
                  {isUploadingMedia ? 'Uploading & processing media...' : 'Drop image or video here, or click to upload'}
                </p>
                <p className="text-[11px] text-on-surface-variant mt-0.5">
                  Videos extract 3-5 frames via ffmpeg for Gemini analysis
                </p>
              </div>
            )}

            {vaultOpen && (
              <div className="p-2.5 rounded-xl bg-surface-container-low border border-outline-variant/35 space-y-2">
                {loadingVault ? (
                  <p className="text-xs text-on-surface-variant">Loading uploaded assets...</p>
                ) : vaultAssets.length === 0 ? (
                  <p className="text-xs text-on-surface-variant">No uploaded media files found.</p>
                ) : (
                  <div className="grid grid-cols-4 gap-2">
                    {vaultAssets.map((item) => {
                      const norm = normalizeMediaAsset(item);
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            setRawAttachedMedia(item);
                            setAttachedMedia(norm);
                            setVaultOpen(false);
                          }}
                          className="aspect-square rounded-lg overflow-hidden border border-outline-variant/40 hover:border-primary cursor-pointer bg-surface-container"
                          title={norm.filename}
                        >
                          <img
                            src={norm.thumbnailUrl || norm.fileUrl}
                            alt={norm.filename}
                            className="w-full h-full object-cover"
                          />
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </div>

          <div>
            <label className="block font-label-md text-label-md text-on-surface font-bold mb-1.5">
              Topic, Concept or Key Message
            </label>
            <textarea
              rows={4}
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="Describe what your post is about, key benefits, target audience..."
              className="w-full p-3 rounded-xl border border-outline-variant/30 bg-surface-container-low/50 text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary"
            />
          </div>

          {/* Tone Selector */}
          <div>
            <label className="block font-label-md text-label-md text-on-surface font-bold mb-2">
              Tone of Voice
            </label>
            <div className="flex flex-wrap gap-2">
              {TONE_OPTIONS.map((tone) => (
                <button
                  key={tone}
                  type="button"
                  onClick={() => setSelectedTone(tone)}
                  className={`px-3 py-1.5 rounded-lg font-label-sm text-label-sm font-semibold transition-all cursor-pointer ${
                    selectedTone === tone
                      ? 'bg-primary-container text-on-primary shadow-xs'
                      : 'bg-surface-container text-on-surface-variant hover:text-on-surface'
                  }`}
                >
                  {tone}
                </button>
              ))}
            </div>
          </div>

          {/* Platform Selector */}
          <div>
            <label className="block font-label-md text-label-md text-on-surface font-bold mb-1.5">
              Target Channel
            </label>
            <select
              value={targetPlatform}
              onChange={(e) => setTargetPlatform(e.target.value)}
              className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary"
            >
              <option value="Instagram Reel">Instagram Reel (Short Hook + Viral CTA)</option>
              <option value="Instagram Carousel">Instagram Carousel (Swipe Motivation + Save CTA)</option>
              <option value="Facebook Feed">Facebook Page Post (Discussion Starter)</option>
            </select>
          </div>

          {aiError && (
            <div className="p-3 rounded-xl bg-error-container/30 border border-error/35 text-xs text-error flex items-start justify-between gap-2">
              <span>{aiError}</span>
              <button
                type="button"
                onClick={handleGenerate}
                className="font-bold underline cursor-pointer flex-shrink-0"
              >
                Retry
              </button>
            </div>
          )}

          <button
            type="button"
            onClick={handleGenerate}
            disabled={isGenerating}
            className="w-full py-3 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-all duration-150 shadow-md hover:shadow-lg flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
          >
            {isGenerating ? (
              <>
                <span className="material-symbols-outlined text-[18px] animate-spin">progress_activity</span>
                <span>Generating with Gemini AI...</span>
              </>
            ) : (
              <>
                <span className="material-symbols-outlined text-[18px]">auto_awesome</span>
                <span>Generate Hook Captions</span>
              </>
            )}
          </button>
        </div>

        {/* Output Variations (7 cols) */}
        <div className="lg:col-span-7 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold">
              Generated Variations ({variations.length})
            </h2>
            {generationMeta && (
              <span className="font-caption text-caption text-on-surface-variant flex items-center gap-2">
                <span className="flex items-center gap-1">
                  <span className="material-symbols-outlined text-[16px] text-tertiary">bolt</span>
                  <span>Gemini AI</span>
                </span>
                {generationMeta.framesAnalyzed > 0 && (
                  <span>• {generationMeta.framesAnalyzed} visual input{generationMeta.framesAnalyzed > 1 ? 's' : ''}</span>
                )}
                {generationMeta.brandVoiceApplied && <span>• Brand Voice applied</span>}
              </span>
            )}
          </div>

          {variations.length === 0 ? (
            <div className="p-10 rounded-xl bg-surface-container-lowest border border-dashed border-outline-variant/50 text-center space-y-2">
              <div className="w-12 h-12 mx-auto rounded-2xl bg-primary/10 text-primary flex items-center justify-center">
                <span className="material-symbols-outlined text-[24px]">auto_awesome</span>
              </div>
              <h3 className="text-base font-bold text-on-surface">Ready for Gemini Caption Generation</h3>
              <p className="text-xs text-on-surface-variant max-w-md mx-auto">
                Attach an image or video, enter a concept or leave only media, choose a tone, and click Generate Hook Captions.
              </p>
            </div>
          ) : (
            <div className="space-y-4">
              {variations.map((v) => (
                <div
                  key={v.id}
                  className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm hover:shadow-md transition-shadow space-y-3"
                >
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <div className="flex items-center gap-2">
                      <span className="px-2.5 py-0.5 rounded-full bg-primary-fixed text-on-primary-fixed-variant font-label-sm text-label-sm font-semibold">
                        {v.tone}
                      </span>
                      <span className="font-caption text-caption text-tertiary font-bold flex items-center gap-1">
                        <span className="material-symbols-outlined text-[14px]">trending_up</span>
                        Viral Score: {v.score}/100
                      </span>
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => handleCopy(v.id, `${v.caption}\n\n${(v.hashtags || []).join(' ')}`)}
                        className="px-2.5 py-1 rounded-lg border border-outline-variant/30 hover:bg-surface-container font-label-sm text-label-sm text-on-surface transition-colors flex items-center gap-1 cursor-pointer"
                      >
                        <span className="material-symbols-outlined text-[14px]">
                          {copiedId === v.id ? 'check' : 'content_copy'}
                        </span>
                        <span>{copiedId === v.id ? 'Copied!' : 'Copy'}</span>
                      </button>

                      <button
                        type="button"
                        onClick={() =>
                          navigate('/create-post', {
                            state: {
                              ideaCaption: v.hashtags?.length
                                ? `${v.caption}\n\n${v.hashtags.join(' ')}`
                                : v.caption,
                              mediaAsset: rawAttachedMedia,
                            },
                          })
                        }
                        className="px-3 py-1 rounded-lg bg-primary-container text-on-primary font-label-sm text-label-sm font-semibold hover:bg-primary transition-colors flex items-center gap-1 cursor-pointer"
                      >
                        <span className="material-symbols-outlined text-[14px]">post_add</span>
                        <span>Use in Post</span>
                      </button>
                    </div>
                  </div>

                  <p className="font-body-md text-body-md text-on-surface whitespace-pre-line leading-relaxed">
                    {v.caption}
                  </p>

                  {v.hashtags?.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-2 border-t border-outline-variant/20">
                      {v.hashtags.map((h, i) => (
                        <span key={i} className="px-2 py-0.5 rounded-md bg-surface-container-low text-primary font-caption text-[11px] font-medium">
                          {h}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
