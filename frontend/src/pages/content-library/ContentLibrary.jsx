import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import api from '../../services/api';
import contentService, { formatMediaError, normalizeMediaAsset } from '../../services/contentService';
import { useToast } from '../../context/ToastContext';
import AiCaptionGenerator from '../ai-caption/AiCaptionGenerator';

function formatBytes(bytes = 0) {
  if (!bytes || bytes <= 0) return '0 KB';
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function buildIdeaComposerText(idea) {
  const title = (idea.title || '').trim();
  const body = (idea.caption_text || '').trim();
  if (body && title && !body.toLowerCase().startsWith(title.toLowerCase())) {
    return `${title}\n\n${body}`;
  }
  return body || title;
}

export default function ContentLibrary() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { showToast } = useToast();

  const tabParam = searchParams.get('tab');
  const [sectionTab, setSectionTab] = useState(
    ['media', 'drafts', 'ai'].includes(tabParam) ? tabParam : 'media'
  ); // 'media' | 'drafts' | 'ai'
  const [ideas, setIdeas] = useState([]);
  const [mediaList, setMediaList] = useState([]);
  const [filterType, setFilterType] = useState('all');
  const [viewMode, setViewMode] = useState('grid');
  const [search, setSearch] = useState('');
  const [selectedIds, setSelectedIds] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [uploadProgress, setUploadProgress] = useState(null);

  const loadLibrary = useCallback(async () => {
    setIsLoading(true);
    try {
      const [postsRes, mediaAssets] = await Promise.all([
        api.get('/api/content/posts/'),
        contentService.getMediaFiles(),
      ]);
      const allPosts = Array.isArray(postsRes.data) ? postsRes.data : [];
      setIdeas(allPosts.filter((p) => p.status === 'draft'));
      setMediaList(Array.isArray(mediaAssets) ? mediaAssets : []);
    } catch {
      showToast('Failed to load content library from PostgreSQL', 'error');
    } finally {
      setIsLoading(false);
    }
  }, [showToast]);

  useEffect(() => {
    loadLibrary();
  }, [loadLibrary]);

  const handleSectionChange = (tab) => {
    setSectionTab(tab);
    setSearchParams({ tab }, { replace: true });
    setFilterType('all');
    setSelectedIds([]);
  };

  const filteredIdeas = useMemo(() => {
    const q = search.trim().toLowerCase();
    return ideas.filter((item) => {
      const matchesType = filterType === 'all' || item.post_type === filterType;
      const matchesSearch =
        !q ||
        (item.title || '').toLowerCase().includes(q) ||
        (item.caption_text || '').toLowerCase().includes(q) ||
        (item.location || '').toLowerCase().includes(q);
      return matchesType && matchesSearch;
    });
  }, [ideas, filterType, search]);

  const filteredMedia = useMemo(() => {
    const q = search.trim().toLowerCase();
    return mediaList.filter((item) => {
      const matchesType = filterType === 'all' || item.file_type === filterType;
      const tags = Array.isArray(item.tags) ? item.tags : [];
      const matchesSearch =
        !q ||
        (item.filename || '').toLowerCase().includes(q) ||
        tags.some((t) => String(t).toLowerCase().includes(q));
      return matchesType && matchesSearch;
    });
  }, [mediaList, filterType, search]);

  const totalBytes = useMemo(
    () => mediaList.reduce((acc, item) => acc + (Number(item.file_size) || 0), 0),
    [mediaList]
  );

  const handleUploadMedia = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;

    setUploadProgress(10);
    try {
      const data = await contentService.uploadMedia(file, file.name, 'vault', (evt) => {
        if (evt.total) {
          setUploadProgress(Math.round((evt.loaded * 100) / evt.total));
        }
      });
      setMediaList((prev) => [data, ...prev]);
      setSectionTab('media');
      setFilterType('all');
      showToast(`Uploaded ${file.name} to Media Vault`, 'success');
    } catch (err) {
      showToast(formatMediaError(err), 'error');
    } finally {
      setUploadProgress(null);
    }
  };

  const handleDeleteIdea = async (ideaId) => {
    try {
      await api.delete(`/api/content/posts/?id=${ideaId}`);
      setIdeas((prev) => prev.filter((item) => item.id !== ideaId));
      showToast('Idea removed from PostgreSQL', 'info');
    } catch {
      showToast('Failed to delete idea', 'error');
    }
  };

  const handleDeleteMedia = async (mediaId) => {
    try {
      await contentService.deleteMedia(mediaId);
      setMediaList((prev) => prev.filter((m) => m.id !== mediaId));
      setSelectedIds((prev) => prev.filter((i) => i !== mediaId));
      showToast('Media deleted from vault', 'info');
    } catch (err) {
      showToast(formatMediaError(err), 'error');
    }
  };

  const handleOpenIdeaInComposer = (idea) => {
    const caption = buildIdeaComposerText(idea);
    const location = idea.location || '';
    try {
      sessionStorage.setItem(
        'socialsync_idea_draft',
        JSON.stringify({ caption, location })
      );
    } catch {
      // ignore storage errors
    }
    navigate('/create-post', { state: { ideaCaption: caption, ideaLocation: location } });
  };

  const toggleSelect = (id) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((i) => i !== id) : [...prev, id]
    );
  };

  const filterOptions =
    sectionTab === 'drafts'
      ? [
          { id: 'all', label: `All Drafts (${ideas.length})` },
          { id: 'feed', label: 'Feed Posts' },
          { id: 'reel', label: 'Reels' },
          { id: 'story', label: 'Stories' },
        ]
      : [
          { id: 'all', label: `All Media (${mediaList.length})` },
          { id: 'image', label: 'Images' },
          { id: 'video', label: 'Videos/Reels' },
          { id: 'carousel', label: 'Carousels' },
        ];

  return (
    <div className="flex flex-col w-full space-y-space-xl">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-space-base">
        <div>
          <div className="flex items-center gap-space-xs text-outline font-label-sm text-label-sm tracking-wider uppercase font-semibold">
            <span className="w-1.5 h-1.5 rounded-full bg-primary-container" />
            <span>Media &amp; Library</span>
            <span>•</span>
            <span>PostgreSQL Storage</span>
          </div>
          <h1 className="font-headline-xl text-headline-xl text-on-surface tracking-tight font-bold">
            Content Library
          </h1>
          <p className="font-body-md text-body-md text-on-surface-variant">
            Manage draft posts and upload media assets for your connected channels.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <label className="inline-flex items-center gap-2 px-space-lg py-2.5 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-all duration-150 shadow-sm cursor-pointer">
            <span className="material-symbols-outlined text-[18px]">cloud_upload</span>
            <span>Upload Media</span>
            <input type="file" onChange={handleUploadMedia} accept="image/*,video/*" className="hidden" />
          </label>
        </div>
      </div>

      {/* Section Switcher + Real Usage Bar */}
      <div className="bg-surface-container-lowest p-space-md rounded-xl border border-outline-variant/30 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div className="flex items-center gap-1 p-1 bg-surface-container-low rounded-xl">
          <button
            type="button"
            onClick={() => handleSectionChange('media')}
            className={`px-3.5 py-2 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer ${
              sectionTab === 'media'
                ? 'bg-surface-container-lowest text-primary shadow-xs'
                : 'text-on-surface-variant hover:text-on-surface'
            }`}
          >
            <span className="material-symbols-outlined text-[16px]">perm_media</span>
            <span>Media Vault ({mediaList.length})</span>
          </button>
          <button
            type="button"
            onClick={() => handleSectionChange('drafts')}
            className={`px-3.5 py-2 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer ${
              sectionTab === 'drafts'
                ? 'bg-surface-container-lowest text-primary shadow-xs'
                : 'text-on-surface-variant hover:text-on-surface'
            }`}
          >
            <span className="material-symbols-outlined text-[16px]">edit_note</span>
            <span>Drafts ({ideas.length})</span>
          </button>
          <button
            type="button"
            onClick={() => handleSectionChange('ai')}
            className={`px-3.5 py-2 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer ${
              sectionTab === 'ai'
                ? 'bg-surface-container-lowest text-primary shadow-xs'
                : 'text-on-surface-variant hover:text-on-surface'
            }`}
          >
            <span className="material-symbols-outlined text-[16px]">auto_awesome</span>
            <span>AI Caption Studio</span>
          </button>
        </div>

        <div className="flex items-center gap-3 text-xs text-on-surface-variant">
          {uploadProgress !== null && (
            <span className="flex items-center gap-1.5 text-primary font-semibold animate-pulse">
              <span className="material-symbols-outlined text-[16px] animate-spin">progress_activity</span>
              <span>Uploading {uploadProgress}%</span>
            </span>
          )}
          <span className="font-semibold text-on-surface">
            {mediaList.length} uploaded file{mediaList.length === 1 ? '' : 's'}
          </span>
          <span>•</span>
          <span>{formatBytes(totalBytes)} used</span>
        </div>
      </div>

      {sectionTab === 'ai' ? (
        <AiCaptionGenerator />
      ) : (
        <>
          {/* Filter and View Controls Bar */}
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        <div className="flex items-center gap-1 p-1 bg-surface-container-low rounded-xl overflow-x-auto">
          {filterOptions.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setFilterType(tab.id)}
              className={`px-3 py-1.5 rounded-lg font-label-md text-label-md transition-all cursor-pointer ${
                filterType === tab.id
                  ? 'bg-surface-container-lowest text-primary font-bold shadow-xs'
                  : 'text-on-surface-variant hover:text-on-surface'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <div className="relative flex-1 sm:w-64">
            <span className="material-symbols-outlined absolute left-3 top-2.5 text-outline text-[18px]">
              search
            </span>
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={sectionTab === 'drafts' ? 'Search drafts or tags...' : 'Filter by filename or tag...'}
              className="w-full pl-9 pr-3 py-1.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary"
            />
          </div>

          {sectionTab === 'media' && (
            <div className="flex items-center p-1 bg-surface-container-low rounded-lg">
              <button
                type="button"
                onClick={() => setViewMode('grid')}
                className={`p-1 rounded cursor-pointer ${
                  viewMode === 'grid'
                    ? 'bg-surface-container-lowest text-primary shadow-xs'
                    : 'text-outline hover:text-on-surface'
                }`}
                title="Grid View"
              >
                <span className="material-symbols-outlined text-[18px]">grid_view</span>
              </button>
              <button
                type="button"
                onClick={() => setViewMode('list')}
                className={`p-1 rounded cursor-pointer ${
                  viewMode === 'list'
                    ? 'bg-surface-container-lowest text-primary shadow-xs'
                    : 'text-outline hover:text-on-surface'
                }`}
                title="List View"
              >
                <span className="material-symbols-outlined text-[18px]">view_list</span>
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Selected Batch Toolbar */}
      {sectionTab === 'media' && selectedIds.length > 0 && (
        <div className="p-3 rounded-xl bg-primary-fixed text-on-primary-fixed-variant flex items-center justify-between shadow-xs">
          <div className="flex items-center gap-2 font-label-md text-label-md font-semibold">
            <span className="material-symbols-outlined text-[18px]">check_box</span>
            <span>{selectedIds.length} asset(s) selected</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() =>
                navigate('/create-post', {
                  state: {
                    mediaAssets: mediaList.filter((m) => selectedIds.includes(m.id)),
                  },
                })
              }
              className="px-3 py-1 rounded-lg bg-primary-container text-on-primary font-label-sm text-label-sm font-semibold hover:bg-primary transition-colors cursor-pointer"
            >
              Compose with Selected
            </button>
            <button
              type="button"
              onClick={() => setSelectedIds([])}
              className="px-3 py-1 rounded-lg bg-surface-container text-on-surface font-label-sm text-label-sm hover:bg-surface-container-high transition-colors cursor-pointer"
            >
              Deselect
            </button>
          </div>
        </div>
      )}

      {/* Body Content */}
      {isLoading ? (
        <div className="p-10 rounded-xl bg-surface-container-lowest border border-outline-variant/30 text-center text-sm text-on-surface-variant">
          Loading Content Library...
        </div>
      ) : sectionTab === 'drafts' ? (
        filteredIdeas.length === 0 ? (
          <div className="p-10 rounded-2xl bg-surface-container-lowest border border-dashed border-outline-variant/50 text-center space-y-3">
            <div className="w-12 h-12 mx-auto rounded-2xl bg-primary/12 text-primary flex items-center justify-center">
              <span className="material-symbols-outlined text-[24px]">edit_note</span>
            </div>
            <div>
              <h3 className="text-base font-bold text-on-surface">No saved drafts yet</h3>
              <p className="text-xs text-on-surface-variant mt-1">
                Create a post draft in the composer or move a queued post to No Date from your calendar.
              </p>
            </div>
            <button
              type="button"
              onClick={() => navigate('/create-post')}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary-container text-on-primary text-xs font-bold hover:bg-primary cursor-pointer"
            >
              <span className="material-symbols-outlined text-[16px]">add</span>
              <span>Create Post</span>
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-space-lg">
            {filteredIdeas.map((idea) => (
              <div
                key={idea.id}
                className="bg-surface-container-lowest rounded-xl border border-outline-variant/30 p-space-lg shadow-sm flex flex-col justify-between gap-4"
              >
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <span className="px-2 py-0.5 rounded-md bg-primary/12 text-primary text-[11px] font-bold uppercase">
                      {idea.post_type || 'feed'} draft
                    </span>
                    {idea.location && (
                      <span className="px-2 py-0.5 rounded-md bg-surface-container text-on-surface-variant text-[11px] font-medium truncate max-w-[140px]">
                        {idea.location}
                      </span>
                    )}
                  </div>
                  <h3 className="font-label-md text-base text-on-surface font-bold">
                    {idea.title}
                  </h3>
                  <p className="font-body-sm text-xs text-on-surface-variant whitespace-pre-line line-clamp-4">
                    {idea.caption_text}
                  </p>
                </div>

                <div className="pt-3 border-t border-outline-variant/20 flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => handleOpenIdeaInComposer(idea)}
                    className="inline-flex items-center gap-1 text-primary hover:underline font-label-sm text-xs font-bold cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[15px]">edit_note</span>
                    <span>Convert to Post</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeleteIdea(idea.id)}
                    title="Delete Idea"
                    className="p-1.5 rounded-lg text-on-surface-variant hover:text-error hover:bg-error-container/30 cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[16px]">delete</span>
                  </button>
                </div>
              </div>
            ))}
          </div>
        )
      ) : filteredMedia.length === 0 ? (
        <div className="p-10 rounded-2xl bg-surface-container-lowest border border-dashed border-outline-variant/50 text-center space-y-3">
          <div className="w-12 h-12 mx-auto rounded-2xl bg-primary/12 text-primary flex items-center justify-center">
            <span className="material-symbols-outlined text-[24px]">perm_media</span>
          </div>
          <div>
            <h3 className="text-base font-bold text-on-surface">Media vault is empty</h3>
            <p className="text-xs text-on-surface-variant mt-1">
              Upload an image or video to store it in PostgreSQL and reuse it across scheduled posts.
            </p>
          </div>
        </div>
      ) : viewMode === 'grid' ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-space-lg">
          {filteredMedia.map((item) => {
            const isSelected = selectedIds.includes(item.id);
            const tags = Array.isArray(item.tags) ? item.tags : [];
            const norm = normalizeMediaAsset(item);
            return (
              <div
                key={item.id}
                className={`group bg-surface-container-lowest rounded-xl border overflow-hidden shadow-sm hover:shadow-md transition-all flex flex-col justify-between ${
                  isSelected ? 'border-primary ring-2 ring-primary/20' : 'border-outline-variant/30'
                }`}
              >
                <div className="relative aspect-square overflow-hidden bg-surface-container">
                  {norm.fileType === 'video' ? (
                    norm.thumbnailUrl ? (
                      <img
                        alt={norm.filename}
                        className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                        src={norm.thumbnailUrl}
                      />
                    ) : (
                      <video src={norm.fileUrl} className="w-full h-full object-cover" controls={false} muted />
                    )
                  ) : (
                    <img
                      alt={norm.filename}
                      className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                      src={norm.thumbnailUrl || norm.fileUrl}
                    />
                  )}
                  <span className="absolute top-2 left-2 px-2 py-0.5 rounded-md bg-black/60 backdrop-blur-xs text-white text-[11px] font-semibold uppercase">
                    {norm.fileType}{norm.duration ? ` • ${norm.duration}` : ''}
                  </span>
                  <button
                    type="button"
                    onClick={() => toggleSelect(item.id)}
                    className="absolute top-2 right-2 w-7 h-7 rounded-md bg-black/40 backdrop-blur-xs text-white flex items-center justify-center hover:bg-black/60 transition-colors cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[16px]">
                      {isSelected ? 'check_box' : 'check_box_outline_blank'}
                    </span>
                  </button>
                </div>

                <div className="p-space-md space-y-2 flex-1 flex flex-col justify-between">
                  <div>
                    <h3
                      className="font-label-md text-label-md text-on-surface font-bold truncate"
                      title={norm.filename}
                    >
                      {norm.filename}
                    </h3>
                    <div className="flex items-center gap-2 text-caption text-on-surface-variant mt-0.5 flex-wrap">
                      <span>{formatBytes(norm.fileSize)}</span>
                      {norm.dimensions && (
                        <>
                          <span>•</span>
                          <span>{norm.dimensions}</span>
                        </>
                      )}
                      {norm.frameUrls.length > 0 && (
                        <>
                          <span>•</span>
                          <span>{norm.frameUrls.length} frames</span>
                        </>
                      )}
                    </div>
                  </div>

                  {tags.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {tags.map((t, idx) => (
                        <span
                          key={idx}
                          className="px-1.5 py-0.5 rounded bg-surface-container-low text-primary font-caption text-[10px]"
                        >
                          {t}
                        </span>
                      ))}
                    </div>
                  )}

                  <div className="pt-2 border-t border-outline-variant/20 flex items-center justify-between">
                    <button
                      type="button"
                      onClick={() => navigate('/create-post', { state: { mediaAsset: item } })}
                      className="inline-flex items-center gap-1 text-primary hover:underline font-label-sm text-label-sm font-semibold cursor-pointer"
                    >
                      <span className="material-symbols-outlined text-[14px]">edit_note</span>
                      <span>Use in Post</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteMedia(item.id)}
                      className="p-1 text-on-surface-variant hover:text-error transition-colors cursor-pointer"
                      title="Delete Asset"
                    >
                      <span className="material-symbols-outlined text-[16px]">delete</span>
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="bg-surface-container-lowest rounded-xl border border-outline-variant/30 divide-y divide-outline-variant/20 shadow-sm">
          {filteredMedia.map((item) => {
            const norm = normalizeMediaAsset(item);
            return (
              <div key={item.id} className="p-3 flex items-center justify-between gap-4">
                <div className="flex items-center gap-3 min-w-0">
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(item.id)}
                    onChange={() => toggleSelect(item.id)}
                    className="w-4 h-4 rounded text-primary"
                  />
                  <img
                    alt={norm.filename}
                    className="w-12 h-12 rounded-lg object-cover flex-shrink-0 bg-surface-container"
                    src={norm.thumbnailUrl || norm.fileUrl}
                  />
                  <div className="min-w-0">
                    <p className="font-label-md text-label-md text-on-surface font-bold truncate">
                      {norm.filename}
                    </p>
                    <p className="font-caption text-caption text-on-surface-variant">
                      {norm.fileType} • {formatBytes(norm.fileSize)}
                      {norm.dimensions ? ` • ${norm.dimensions}` : ''}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-3 flex-shrink-0">
                  <button
                    type="button"
                    onClick={() => navigate('/create-post', { state: { mediaAsset: item } })}
                    className="px-3 py-1.5 rounded-lg bg-surface-container text-on-surface font-label-sm text-label-sm font-semibold hover:bg-surface-container-high transition-colors cursor-pointer"
                  >
                    Create Post
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeleteMedia(item.id)}
                    className="p-1 text-on-surface-variant hover:text-error cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[18px]">delete</span>
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
        </>
      )}
    </div>
  );
}
