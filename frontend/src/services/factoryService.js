import api from './api';

const factoryService = {
  // Safety & Approvals
  getSafetySettings: () => api.get('/api/auth/safety/').then((r) => r.data),
  updateSafetySettings: (data) => api.patch('/api/auth/safety/', data).then((r) => r.data),
  getApprovalQueue: (statusFilter = 'pending_approval') =>
    api.get(`/api/posts/approvals/?status=${encodeURIComponent(statusFilter)}`).then((r) => r.data),
  submitPostForApproval: (postId) => api.post(`/api/posts/${postId}/submit-approval/`).then((r) => r.data),
  approvePost: (postId, dispatchNow = false) =>
    api.post(`/api/posts/${postId}/approve/`, { dispatch_now: dispatchNow }).then((r) => r.data),
  rejectPost: (postId, reason) =>
    api.post(`/api/posts/${postId}/reject/`, { reason }).then((r) => r.data),

  // Google Photos Picker RAW Import
  getGooglePhotosStatus: () => api.get('/api/content/google-photos/status/').then((r) => r.data),
  connectGooglePhotos: () => api.post('/api/content/google-photos/connect/').then((r) => r.data),
  disconnectGooglePhotos: () => api.post('/api/content/google-photos/disconnect/').then((r) => r.data),
  createGooglePhotosSession: () => api.post('/api/content/google-photos/sessions/').then((r) => r.data),
  getGooglePhotosSession: (sessionId) => api.get(`/api/content/google-photos/sessions/${sessionId}/`).then((r) => r.data),
  importGooglePhotosSession: (sessionId, payload = {}) =>
    api.post(`/api/content/google-photos/sessions/${sessionId}/import/`, payload).then((r) => r.data),

  // Room 1: Trend Radar
  getTrends: (statusFilter = 'new') => api.get(`/api/factory/trends/?status=${encodeURIComponent(statusFilter)}`).then((r) => r.data),
  refreshTrends: (query = '', limit = 12) => api.post('/api/factory/trends/', { query, limit }).then((r) => r.data),
  promoteTrend: (id, targetFormat = 'reel') =>
    api.post(`/api/factory/trends/${id}/promote/`, { target_format: targetFormat }).then((r) => r.data),
  dismissTrend: (id) => api.post(`/api/factory/trends/${id}/dismiss/`).then((r) => r.data),

  // Pipeline Kanban + Script + Edit Bay + QC + Submit OK
  getPipelineItems: (statusFilter = 'all') =>
    api.get(`/api/factory/items/?status=${encodeURIComponent(statusFilter)}`).then((r) => r.data),
  createPipelineItem: (data) => api.post('/api/factory/items/', data).then((r) => r.data),
  updatePipelineItem: (id, data) => api.patch(`/api/factory/items/${id}/`, data).then((r) => r.data),
  deletePipelineItem: (id) => api.delete(`/api/factory/items/${id}/`),
  generateScript: (id, summary = '') => api.post(`/api/factory/items/${id}/generate-script/`, { summary }).then((r) => r.data),
  runEditBay: (id, data = {}) => api.post(`/api/factory/items/${id}/edit/`, data).then((r) => r.data),
  runQcAudit: (id) => api.post(`/api/factory/items/${id}/qc/`).then((r) => r.data),
  submitItemForApproval: (id, data) => api.post(`/api/factory/items/${id}/submit-approval/`, data).then((r) => r.data),

  // Room 1b Brand Voice Sample Scripts + Room 7 Weekly Loop & Lessons
  getVoiceSamples: () => api.get('/api/factory/voice-samples/').then((r) => r.data),
  saveVoiceSamples: (data) => api.put('/api/factory/voice-samples/', data).then((r) => r.data),
  getWeeklyLoop: () => api.get('/api/factory/weekly-loop/').then((r) => r.data),
  runWeeklyLoop: () => api.post('/api/factory/weekly-loop/').then((r) => r.data),
  toggleLesson: (id, isActive) => api.patch(`/api/factory/lessons/${id}/`, { is_active: isActive }).then((r) => r.data),
  addLesson: (data) => api.post('/api/factory/lessons/', data).then((r) => r.data),
  deleteLesson: (id) => api.delete(`/api/factory/lessons/${id}/`),

  // Pro 60s AI Video Studio, Multi-Account Pool & Episodic Series
  getVideoProviders: (refresh = false) =>
    api.get(`/api/factory/providers/${refresh ? '?refresh=1' : ''}`).then((r) => r.data),
  saveVideoProviders: (data) => api.put('/api/factory/providers/', data).then((r) => r.data),
  getProviderAccounts: (refresh = false) =>
    api.get(`/api/factory/providers/accounts/${refresh ? '?refresh=1' : ''}`).then((r) => r.data),
  addProviderAccount: (data) => api.post('/api/factory/providers/accounts/', data).then((r) => r.data),
  updateProviderAccount: (id, data) => api.patch(`/api/factory/providers/accounts/${id}/`, data).then((r) => r.data),
  deleteProviderAccount: (id) => api.delete(`/api/factory/providers/accounts/${id}/`).then((r) => r.data),
  refreshProviderAccount: (id = 0) => api.post(`/api/factory/providers/accounts/${id}/refresh/`).then((r) => r.data),
  getVideoSeries: () => api.get('/api/factory/series/').then((r) => r.data),
  createVideoSeries: (data) => api.post('/api/factory/series/', data).then((r) => r.data),
  getProVideos: () => api.get('/api/factory/videos/').then((r) => r.data),
  generateProVideo: (data) => api.post('/api/factory/videos/', data).then((r) => r.data),
  getProVideo: (id) => api.get(`/api/factory/videos/${id}/`).then((r) => r.data),

  // Claude Autonomous Page Growth Strategist & Direct Original Video Auto-Edit
  planPageStrategy: (data = {}) => api.post('/api/factory/strategist/', { action: 'plan', ...data }).then((r) => r.data),
  draftStrategyToFactory: (concept, accountIds = []) =>
    api.post('/api/factory/strategist/', { action: 'draft_to_factory', concept, account_ids: accountIds }).then((r) => r.data),
  autoEditMedia: (mediaId, editOptions = {}) =>
    api.post(`/api/factory/edit-media/${mediaId}/`, { edit_options: editOptions }).then((r) => r.data),

  // Creator AI Digital Twin (Camera Face Capture + Voice Cloning + Lip-Sync)
  getCreatorAvatars: () => api.get('/api/factory/avatars/').then((r) => r.data),
  createCreatorAvatar: (data) => api.post('/api/factory/avatars/', data).then((r) => r.data),
  deleteCreatorAvatar: (id) => api.delete(`/api/factory/avatars/${id}/`),
};

export default factoryService;
