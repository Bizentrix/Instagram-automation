import PageHeader from '../../components/common/PageHeader';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import api from '../../services/api';
import contentService, { formatMediaError, normalizeMediaAsset } from '../../services/contentService';
import { useToast } from '../../context/ToastContext';
import AccountAvatars from '../../components/common/AccountAvatars';

function formatBytes(bytes = 0) {
  if (!bytes || bytes <= 0) return '0 KB';
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

// Posts = photos · Reels = vertical videos up to 3 min (Instagram's Reel shape) · Videos = all other videos
function mediaKind(item) {
  const type = item?.file_type || 'image';
  if (type !== 'video') return 'post';
  const w = Number(item?.width) || 0;
  const h = Number(item?.height) || 0;
  let dur = Number(item?.duration_seconds) || 0;
  if (!dur && typeof item?.duration === 'string' && item.duration.includes(':')) {
    const [m, sec] = item.duration.split(':').map(Number);
    dur = (m || 0) * 60 + (sec || 0);
  }
  const vertical = w && h ? h > w : false;
  return vertical && (!dur || dur <= 180) ? 'reel' : 'video';
}

const KIND_META = {
  post: { label: 'Posts', badge: 'Post', icon: 'image', empty: 'No photo posts yet. Upload a photo (JPG, PNG, WEBP).' },
  reel: { label: 'Reels', badge: 'Reel', icon: 'movie', empty: 'No Reels yet. Upload a vertical video (9:16) up to 3 minutes.' },
  video: { label: 'Videos', badge: 'Video', icon: 'videocam', empty: 'No videos yet. Upload a landscape/square video, or one longer than 3 minutes.' },
};

export default function ContentLibrary() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { showToast } = useToast();

  const tabParam = searchParams.get('tab');
  const [sectionTab, setSectionTab] = useState(
    ['media', 'drafts'].includes(tabParam) ? tabParam : 'media'
  ); // 'media' | 'drafts'
  const [ideas, setIdeas] = useState([]);
  const [mediaList, setMediaList] = useState([]);
  const [filterType, setFilterType] = useState(tabParam === 'drafts' ? 'all' : 'post');
  const [search, setSearch] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [uploadProgress, setUploadProgress] = useState(null);
  const [uploadModalOpen, setUploadModalOpen] = useState(false);
  const [isDraggingModal, setIsDraggingModal] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const fileModalInputRef = useRef(null);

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
      showToast('Failed to load content library', 'error');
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
    setFilterType(tab === 'media' ? 'post' : 'all');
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
      const matchesType = filterType === 'all' || mediaKind(item) === filterType;
      const matchesSearch = !q || (item.filename || '').toLowerCase().includes(q);
      return matchesType && matchesSearch;
    });
  }, [mediaList, filterType, search]);

  const totalBytes = useMemo(
    () => mediaList.reduce((acc, item) => acc + (Number(item.file_size) || 0), 0),
    [mediaList]
  );

  const handleUploadFiles = async (files) => {
    if (!files || files.length === 0) return;
    setIsUploading(true);
    let successCount = 0;
    let skipped = 0;
    let lastKind = 'post';
    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      // Same file (name + size) is already in the library: don't store it twice.
      const exists = mediaList.some((m) => (m.filename || '') === file.name && Number(m.file_size) === file.size);
      if (exists) {
        skipped++;
        continue;
      }
      setUploadProgress(Math.round(((i + 0.1) / files.length) * 100));
      try {
        const data = await contentService.uploadMedia(file, file.name, 'vault', (evt) => {
          if (evt.total) {
            const filePct = evt.loaded / evt.total;
            setUploadProgress(Math.round(((i + filePct) / files.length) * 100));
          }
        });
        setMediaList((prev) => [data, ...prev]);
        lastKind = mediaKind(data);
        successCount++;
      } catch (err) {
        showToast(formatMediaError(err), 'error');
      }
    }
    setSectionTab('media');
    if (successCount > 0) setFilterType(lastKind);
    if (successCount > 0) {
      showToast(`Uploaded ${successCount} file${successCount === 1 ? '' : 's'} — saved under ${KIND_META[lastKind].label}`, 'success');
    }
    if (skipped > 0) {
      showToast(`${skipped} file${skipped === 1 ? ' is' : 's are'} already in your library, so ${skipped === 1 ? 'it was' : 'they were'} not uploaded again.`, 'info');
    }
    setUploadProgress(null);
    setIsUploading(false);
    setUploadModalOpen(false);
  };

  const handleDropUpload = async (dataTransfer) => {
    if (!dataTransfer || isUploading) return;

    // 1. Local files
    const fileList = Array.from(dataTransfer.files || []);
    if (fileList.length > 0) {
      await handleUploadFiles(fileList);
      return;
    }

    if (dataTransfer.items) {
      const itemsFiles = [];
      for (let i = 0; i < dataTransfer.items.length; i++) {
        const item = dataTransfer.items[i];
        if (item.kind === 'file') {
          const f = item.getAsFile();
          if (f) itemsFiles.push(f);
        }
      }
      if (itemsFiles.length > 0) {
        await handleUploadFiles(itemsFiles);
      }
    }
  };

  const handleDeleteIdea = async (ideaId) => {
    try {
      await api.delete(`/api/content/posts/?id=${ideaId}`);
      setIdeas((prev) => prev.filter((item) => item.id !== ideaId));
      showToast('Draft deleted', 'info');
    } catch {
      showToast('Could not delete the draft', 'error');
    }
  };

  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const confirmTimer = React.useRef(null);

  const handleDeleteMedia = async (mediaId) => {
    // First click arms the button ("Delete?"), second click within 4 s deletes.
    if (confirmDeleteId !== mediaId) {
      setConfirmDeleteId(mediaId);
      clearTimeout(confirmTimer.current);
      confirmTimer.current = setTimeout(() => setConfirmDeleteId(null), 4000);
      return;
    }
    clearTimeout(confirmTimer.current);
    setConfirmDeleteId(null);
    try {
      await contentService.deleteMedia(mediaId);
      setMediaList((prev) => prev.filter((m) => m.id !== mediaId));
      showToast('Media deleted from vault', 'info');
    } catch (err) {
      showToast(formatMediaError(err), 'error');
    }
  };

  const draftMediaList = (idea) => {
    const items = Array.isArray(idea.media_items) ? [...idea.media_items] : [];
    items.sort((x, y) => (x.order || 0) - (y.order || 0));
    return items.map((i) => i.media_file).filter(Boolean);
  };
  const draftMedia = (idea) => draftMediaList(idea)[0] || null;

  const draftAccounts = (idea) => (Array.isArray(idea.targets) ? idea.targets : []).map((t) => ({
    id: t.account,
    platform: t.account_platform,
    username: t.account_username,
    display_name: t.account_display_name,
    avatar: t.account_avatar || '',
  }));

  // Reopen the whole draft in Create Post: caption, photo/video, accounts, first comment, location.
  const handleOpenIdeaInComposer = (idea) => {
    const caption = (idea.caption_text || '').trim();
    navigate('/create-post', {
      state: {
        draftId: idea.id,
        ideaCaption: caption,
        ideaLocation: idea.location || '',
        mediaAsset: draftMedia(idea) || undefined,
        mediaAssets: draftMediaList(idea),
        draftSong: idea.audio?.id ? idea.audio : undefined,
        draftUserTags: Array.isArray(idea.user_tags) ? idea.user_tags : [],
        draftCollaborators: Array.isArray(idea.collaborators) ? idea.collaborators : [],
        draftLocationId: idea.location_id || '',
        draftAccountIds: draftAccounts(idea).map((a) => a.id),
        draftFirstComment: idea.first_comment || '',
      },
    });
  };

  const kindCounts = useMemo(() => {
    const c = { post: 0, reel: 0, video: 0 };
    mediaList.forEach((m) => { c[mediaKind(m)] += 1; });
    return c;
  }, [mediaList]);

  const filterOptions =
    sectionTab === 'drafts'
      ? [
        { id: 'all', label: `All Drafts (${ideas.length})` },
        { id: 'feed', label: 'Feed Posts' },
        { id: 'reel', label: 'Reels' },
        { id: 'story', label: 'Stories' },
      ]
      : [
        { id: 'post', icon: 'image', label: `Posts (${kindCounts.post})` },
        { id: 'reel', icon: 'movie', label: `Reels (${kindCounts.reel})` },
        { id: 'video', icon: 'videocam', label: `Videos (${kindCounts.video})` },
        { id: 'all', icon: 'apps', label: `All (${mediaList.length})` },
      ];

  return (
    <div className="flex flex-col w-full space-y-space-xl">
      <PageHeader
        title={<>Content Library</>}
        subtitle={<>Your uploaded images, videos and drafts, ready to reuse in any post.</>}
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={() => setUploadModalOpen(true)}
              className="inline-flex items-center gap-2 px-space-lg py-2.5 rounded-lg bg-primary-container text-on-primary-container font-label-md text-label-md font-semibold hover:bg-primary transition-all duration-150 shadow-sm cursor-pointer"
            >
              <span className="material-symbols-outlined text-[18px]">cloud_upload</span>
              <span>Upload Media</span>
            </button>
          </div>
        }
      />

      {/* Section Switcher + Real Usage Bar */}
      <div className="bg-surface-container-lowest p-space-md rounded-xl border border-outline-variant/30 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div className="flex items-center gap-1 p-1 bg-surface-container-low rounded-xl">
          <button
            type="button"
            onClick={() => handleSectionChange('media')}
            className={`px-3.5 py-2 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer ${sectionTab === 'media'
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
            className={`px-3.5 py-2 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer ${sectionTab === 'drafts'
                ? 'bg-surface-container-lowest text-primary shadow-xs'
                : 'text-on-surface-variant hover:text-on-surface'
              }`}
          >
            <span className="material-symbols-outlined text-[16px]">edit_note</span>
            <span>Drafts ({ideas.length})</span>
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

      {(
        <>
          {/* Filter and View Controls Bar */}
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
            <div className="flex items-center gap-1 p-1 bg-surface-container-low rounded-xl overflow-x-auto">
              {filterOptions.map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setFilterType(tab.id)}
                  className={`px-3 py-1.5 rounded-lg font-label-md text-label-md transition-all cursor-pointer ${filterType === tab.id
                      ? 'bg-surface-container-lowest text-primary font-bold shadow-xs'
                      : 'text-on-surface-variant hover:text-on-surface'
                    }`}
                >
                  <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                    {tab.icon && <span className="material-symbols-outlined text-[16px]">{tab.icon}</span>}
                    {tab.label}
                  </span>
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
                  placeholder={sectionTab === 'drafts' ? 'Search drafts...' : 'Search by file name...'}
                  className="w-full pl-9 pr-3 py-1.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary"
                />
              </div>

            </div>
          </div>

          {/* Body Content */}
          {isLoading ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
              {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
                <div
                  key={n}
                  className="bg-surface-container-lowest rounded-xl border border-outline-variant/30 overflow-hidden shadow-sm flex flex-col justify-between animate-pulse min-h-[280px]"
                >
                  <div className="aspect-square bg-surface-container-low" />
                  <div className="p-3.5 space-y-2">
                    <div className="h-4 bg-surface-container-low rounded-md w-3/4" />
                    <div className="h-3 bg-surface-container-low rounded-md w-1/2" />
                  </div>
                </div>
              ))}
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
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary-container text-on-primary-container text-xs font-bold hover:bg-primary cursor-pointer"
                >
                  <span className="material-symbols-outlined text-[16px]">add</span>
                  <span>Create Post</span>
                </button>
              </div>
              ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-space-lg">
                {filteredIdeas.map((idea) => {
                  const media = draftMedia(idea);
                  const norm = media ? normalizeMediaAsset(media) : null;
                  const accs = draftAccounts(idea);
                  const thumb = norm ? (norm.thumbnailUrl || (norm.fileType === 'video' ? '' : norm.fileUrl)) : '';
                  return (
                    <div key={idea.id} className="bg-surface-container-lowest rounded-xl border border-outline-variant/30 shadow-sm overflow-hidden flex flex-col">
                      <button type="button" onClick={() => handleOpenIdeaInComposer(idea)} className="relative aspect-[4/3] bg-surface-container cursor-pointer" title="Edit draft">
                        {thumb ? (
                          <img src={thumb} alt="" className="w-full h-full object-cover" />
                        ) : norm?.fileType === 'video' ? (
                          <video src={norm.fileUrl || undefined} className="w-full h-full object-cover" muted />
                        ) : (
                          <span className="w-full h-full flex flex-col items-center justify-center gap-1 text-on-surface-variant/60">
                            <span className="material-symbols-outlined text-[34px]">notes</span>
                            <span className="text-[11px]">Text only</span>
                          </span>
                        )}
                        <span className="absolute top-2 left-2 px-2 py-0.5 rounded-md bg-black/60 text-white text-[11px] font-semibold uppercase">
                          {idea.post_type === 'reel' ? 'Reel' : idea.post_type === 'story' ? 'Story' : 'Post'} draft
                        </span>
                        {draftMediaList(idea).length > 1 && (
                          <span className="absolute top-2 right-2 px-2 py-0.5 rounded-md bg-black/60 text-white text-[11px] font-semibold flex items-center gap-1">
                            <span className="material-symbols-outlined text-[14px]">collections</span>{draftMediaList(idea).length}
                          </span>
                        )}
                        {idea.audio?.title && (
                          <span className="absolute bottom-2 left-2 right-2 px-2 py-1 rounded-md bg-black/60 text-white text-[11px] font-medium flex items-center gap-1 truncate">
                            <span className="material-symbols-outlined text-[14px]">music_note</span>
                            <span className="truncate">{idea.audio.title}{idea.audio.artist ? ` · ${idea.audio.artist}` : ''}</span>
                          </span>
                        )}
                      </button>

                      <div className="p-3.5 flex-1 flex flex-col gap-2.5">
                        <p className="text-[13px] text-on-surface whitespace-pre-line line-clamp-3 min-h-[54px]">
                          {idea.caption_text?.trim() || <i className="text-on-surface-variant">No caption yet</i>}
                        </p>
                        <div className="flex items-center gap-2 flex-wrap text-[11.5px] text-on-surface-variant">
                          {accs.length > 0 ? (
                            <span className="flex items-center gap-1.5">
                              <AccountAvatars accounts={accs} size={22} max={4} />
                              {accs.length === 1 ? (accs[0].platform === 'instagram' ? `@${String(accs[0].username || '').replace(/^@/, '')}` : accs[0].display_name || accs[0].username) : `${accs.length} accounts`}
                            </span>
                          ) : (
                            <span>No account chosen</span>
                          )}
                          {idea.first_comment && (
                            <span className="flex items-center gap-0.5" title="Has a first comment">
                              <span className="material-symbols-outlined text-[14px]">mode_comment</span>First comment
                            </span>
                          )}
                          {idea.location && (
                            <span className="flex items-center gap-0.5 truncate max-w-[140px]" title={idea.location}>
                              <span className="material-symbols-outlined text-[14px]">location_on</span>{idea.location}
                            </span>
                          )}
                        </div>
                        <div className="mt-auto pt-2.5 border-t border-outline-variant/20 flex items-center justify-between gap-2">
                          <span className="text-[11px] text-on-surface-variant">
                            Saved {new Date(idea.updated_at || idea.created_at).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}
                          </span>
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => handleOpenIdeaInComposer(idea)}
                              className="h-8 px-3 rounded-lg bg-primary text-on-primary text-xs font-semibold inline-flex items-center gap-1 cursor-pointer hover:opacity-95"
                            >
                              <span className="material-symbols-outlined text-[15px]">edit</span>
                              Edit draft
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteIdea(idea.id)}
                              title="Delete draft"
                              aria-label="Delete draft"
                              className="w-8 h-8 rounded-lg text-on-surface-variant hover:text-error hover:bg-error-container/30 inline-flex items-center justify-center cursor-pointer"
                            >
                              <span className="material-symbols-outlined text-[17px]">delete</span>
                            </button>
                          </div>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
              )
              ) : filteredMedia.length === 0 ? (
              <div className="p-10 rounded-2xl bg-surface-container-lowest border border-dashed border-outline-variant/50 text-center space-y-3">
                <div className="w-12 h-12 mx-auto rounded-2xl bg-primary/12 text-primary flex items-center justify-center">
                  <span className="material-symbols-outlined text-[24px]">{KIND_META[filterType]?.icon || 'perm_media'}</span>
                </div>
                <div>
                  <h3 className="text-base font-bold text-on-surface">
                    {mediaList.length === 0 ? 'Media vault is empty' : `No ${KIND_META[filterType]?.label.toLowerCase() || 'files'} here${search ? ' for this search' : ''}`}
                  </h3>
                  <p className="text-xs text-on-surface-variant mt-1">
                    {KIND_META[filterType]?.empty || 'Upload an image or video to store it and reuse it across scheduled posts.'}
                  </p>
                </div>
              </div>
              ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-space-lg">
                {filteredMedia.map((item) => {
                  const norm = normalizeMediaAsset(item);
                  return (
                    <div
                      key={item.id}
                      className="group bg-surface-container-lowest rounded-xl border border-outline-variant/30 overflow-hidden shadow-sm hover:shadow-md transition-all flex flex-col justify-between"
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
                            <video src={norm.fileUrl || undefined} className="w-full h-full object-cover" controls={false} muted />
                          )
                        ) : (
                          <img
                            alt={norm.filename}
                            className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                            src={norm.thumbnailUrl || norm.fileUrl || undefined}
                          />
                        )}
                        <span className="absolute top-2 left-2 px-2 py-0.5 rounded-md bg-black/60 backdrop-blur-xs text-white text-[11px] font-semibold uppercase">
                          {KIND_META[mediaKind(item)].badge}{norm.duration ? ` • ${norm.duration}` : ''}
                        </span>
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
                            className={`p-1 rounded-md transition-colors cursor-pointer inline-flex items-center gap-0.5 ${confirmDeleteId === item.id ? 'bg-error text-on-error px-2 text-[11px] font-semibold' : 'text-on-surface-variant hover:text-error'}`}
                            title={confirmDeleteId === item.id ? 'Click again to delete' : 'Delete'}
                          >
                            <span className="material-symbols-outlined text-[16px]">delete</span>
                            {confirmDeleteId === item.id && 'Delete?'}
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
      )}
            </>
          )}
          {/* Upload & Drag-and-Drop Modal */}
          {uploadModalOpen && (
            <div
              className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-xs animate-in fade-in duration-200"
              onClick={() => {
                if (!isUploading) setUploadModalOpen(false);
              }}
            >
              <div
                className="bg-surface-container-lowest rounded-2xl border border-outline-variant/30 shadow-2xl max-w-lg w-full overflow-hidden flex flex-col"
                onClick={(e) => e.stopPropagation()}
              >
                {/* Header */}
                <div className="px-6 py-4 border-b border-outline-variant/20 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="material-symbols-outlined text-primary text-[24px]">cloud_upload</span>
                    <h3 className="font-heading-md text-heading-md font-bold text-on-surface">Upload to Media Vault</h3>
                  </div>
                  <button
                    type="button"
                    disabled={isUploading}
                    onClick={() => setUploadModalOpen(false)}
                    className="p-1 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container transition-colors disabled:opacity-50 cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[20px]">close</span>
                  </button>
                </div>

                {/* Content / Drop Zone */}
                <div className="p-6">
                  <div
                    onDragOver={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      setIsDraggingModal(true);
                    }}
                    onDragEnter={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      setIsDraggingModal(true);
                    }}
                    onDragLeave={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      setIsDraggingModal(false);
                    }}
                    onDrop={async (e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      setIsDraggingModal(false);
                      await handleDropUpload(e.dataTransfer);
                    }}
                    onClick={() => {
                      if (!isUploading && fileModalInputRef.current) {
                        fileModalInputRef.current.click();
                      }
                    }}
                    className={`border-2 border-dashed rounded-xl p-8 text-center flex flex-col items-center justify-center transition-all cursor-pointer ${isDraggingModal
                        ? 'border-primary bg-primary/10 scale-[1.01]'
                        : 'border-outline-variant/50 hover:border-primary/60 hover:bg-surface-container-low/40 bg-surface-container-lowest'
                      }`}
                  >
                    <input
                      ref={fileModalInputRef}
                      type="file"
                      multiple
                      accept="image/*,video/*"
                      onChange={(e) => {
                        const files = Array.from(e.target.files || []);
                        e.target.value = '';
                        if (files.length > 0) {
                          handleUploadFiles(files);
                        }
                      }}
                      className="hidden"
                    />

                    <div
                      className={`w-16 h-16 rounded-full flex items-center justify-center mb-3 transition-colors ${isDraggingModal ? 'bg-primary text-on-primary' : 'bg-primary-container/20 text-primary'
                        }`}
                    >
                      <span className="material-symbols-outlined text-[32px]">
                        {isDraggingModal ? 'file_download' : 'add_photo_alternate'}
                      </span>
                    </div>

                    <p className="font-label-lg text-label-lg font-bold text-on-surface mb-1">
                      {isDraggingModal ? 'Drop images or videos now' : 'Drag & drop media here'}
                    </p>
                    <p className="font-body-sm text-body-sm text-on-surface-variant mb-4 max-w-xs">
                      Upload one or more photos or videos from your computer
                    </p>

                    <button
                      type="button"
                      disabled={isUploading}
                      onClick={(e) => {
                        e.stopPropagation();
                        fileModalInputRef.current?.click();
                      }}
                      className="px-4 py-2 rounded-lg bg-primary-container text-on-primary-container font-label-md text-label-md font-semibold hover:bg-primary transition-all shadow-xs cursor-pointer inline-flex items-center gap-2"
                    >
                      <span className="material-symbols-outlined text-[18px]">folder_open</span>
                      <span>Browse Files</span>
                    </button>
                  </div>

                  {/* Progress Indicator */}
                  {isUploading && (
                    <div className="mt-4 p-4 rounded-xl bg-surface-container-low border border-outline-variant/20">
                      <div className="flex items-center justify-between text-xs font-semibold text-on-surface mb-1.5">
                        <span className="flex items-center gap-1.5 text-primary">
                          <span className="material-symbols-outlined text-[16px] animate-spin">progress_activity</span>
                          Uploading media...
                        </span>
                        <span>{uploadProgress || 0}%</span>
                      </div>
                      <div className="w-full h-2 rounded-full bg-surface-container overflow-hidden">
                        <div
                          className="h-full bg-primary transition-all duration-200"
                          style={{ width: `${uploadProgress || 10}%` }}
                        />
                      </div>
                    </div>
                  )}

                  {/* Tips / Format info */}
                  <div className="mt-4 flex items-center justify-between text-caption text-on-surface-variant text-[11px] px-1">
                    <span>Supports JPG, PNG, WEBP, MP4, MOV</span>
                    <span>Max 100MB per video</span>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      );
}
