import api from './api';

const aiImageService = {
  getBrand: async () => (await api.get('/api/ai-images/brand/')).data,
  saveBrand: async (fields, logoFile, removeLogo = false) => {
    const fd = new FormData();
    Object.entries(fields || {}).forEach(([k, v]) => {
      if (v === undefined || v === null) return;
      fd.append(k, Array.isArray(v) ? v.join(k === 'feeds' ? '\n' : ' ') : v);
    });
    if (logoFile) fd.append('logo', logoFile);
    if (removeLogo) fd.append('remove_logo', 'true');
    return (await api.put('/api/ai-images/brand/', fd, { headers: { 'Content-Type': 'multipart/form-data' } })).data;
  },
  saveAutopilot: async (settings) => (await api.put('/api/ai-images/autopilot/', settings)).data,
  runAutopilotNow: async () => (await api.post('/api/ai-images/autopilot/', {}, { timeout: 240000 })).data,
  getNews: async (q = '') => (await api.get('/api/ai-images/news/', { params: q ? { q } : {}, timeout: 60000 })).data,
  generate: async (payload) => (await api.post('/api/ai-images/generate/', payload, { timeout: 60000 })).data,
  listSets: async () => (await api.get('/api/ai-images/sets/')).data,
  getSet: async (id) => (await api.get(`/api/ai-images/sets/${id}/`)).data,
  updateSet: async (id, body) => (await api.patch(`/api/ai-images/sets/${id}/`, body, { timeout: 120000 })).data,
  deleteSet: async (id) => api.delete(`/api/ai-images/sets/${id}/`),
  markPosted: async (id, postId) => (await api.post(`/api/ai-images/sets/${id}/posted/`, { post_id: postId })).data,
  makeVideo: async (id, secondsEach = 4) =>
    (await api.post(`/api/ai-images/sets/${id}/make-video/`, { seconds_each: secondsEach }, { timeout: 180000 })).data,
};

export default aiImageService;
