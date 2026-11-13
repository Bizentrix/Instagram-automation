import api from './api';

const API_BASE_URL = (import.meta.env.VITE_API_URL || '').replace(/\/+$/, '');

export function resolveMediaUrl(url) {
  if (!url) return '';
  if (/^(https?:|blob:|data:)/i.test(url)) return url;
  if (url.startsWith('/')) {
    return `${API_BASE_URL}${url}`;
  }
  return url;
}

export const contentService = {
  getMediaFiles: async (fileType = 'all', q = '') => {
    const params = {};
    if (fileType && fileType !== 'all') params.file_type = fileType;
    if (q && q.trim()) params.q = q.trim();
    const response = await api.get('/api/media/', { params });
    return response.data;
  },

  uploadMedia: async (file, title, category = 'uncategorized', onUploadProgress = null) => {
    const formData = new FormData();
    formData.append('file', file);
    if (title) formData.append('title', title);
    if (category) formData.append('category', category);

    const response = await api.post('/api/media/', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: onUploadProgress || undefined,
    });
    return response.data;
  },

  deleteMedia: async (id) => {
    const response = await api.delete(`/api/media/${id}/`);
    return response.data;
  },

  getPosts: async (status = 'all') => {
    const response = await api.get('/api/content/posts/', {
      params: { status: status !== 'all' ? status : undefined },
    });
    return response.data;
  },

  createPost: async (postData) => {
    const response = await api.post('/api/content/posts/', postData);
    return response.data;
  },
};

export function formatMediaError(err) {
  return (
    err?.response?.data?.error ||
    err?.response?.data?.detail ||
    err?.message ||
    'Failed to upload media file.'
  );
}

export function normalizeMediaAsset(asset) {
  if (!asset) return null;
  const fileType = asset.file_type || 'image';
  const fileUrl = resolveMediaUrl(asset.file_url || asset.file || '');
  const thumbnailUrl = resolveMediaUrl(asset.thumbnail_url || asset.thumbnail || (fileType === 'image' ? fileUrl : ''));
  const rawFrames = Array.isArray(asset.frame_urls)
    ? asset.frame_urls
    : Array.isArray(asset.frames)
      ? asset.frames
      : [];
  const frameUrls = rawFrames.map(resolveMediaUrl).filter(Boolean);
  return {
    id: asset.id || null,
    filename: asset.filename || 'Uploaded media',
    fileType,
    fileUrl,
    thumbnailUrl,
    frameUrls,
    dimensions: asset.dimensions || '',
    duration: asset.duration || '',
    fileSize: asset.file_size || 0,
  };
}

export default contentService;
