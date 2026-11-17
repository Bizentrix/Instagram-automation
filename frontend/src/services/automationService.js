import api from './api';

export const automationService = {
  getRules: async (category = 'All Triggers') => {
    const response = await api.get('/api/automation/rules/', {
      params: { category: category !== 'All Triggers' ? category : undefined },
    });
    return response.data;
  },

  createRule: async (ruleData) => {
    const response = await api.post('/api/automation/rules/', ruleData);
    return response.data;
  },

  updateRule: async (id, ruleData) => {
    const response = await api.patch(`/api/automation/rules/${id}/`, ruleData);
    return response.data;
  },

  toggleRule: async (id) => {
    const response = await api.post(`/api/automation/rules/${id}/toggle/`);
    return response.data;
  },

  deleteRule: async (id) => {
    const response = await api.delete(`/api/automation/rules/${id}/`);
    return response.data;
  },

  // ---- Comment-to-DM flows
  getDmFlows: async (params = {}) => (await api.get('/api/automation/dm-flows/', { params })).data,
  getDmFlow: async (id) => (await api.get(`/api/automation/dm-flows/${id}/`)).data,
  createDmFlow: async (data) => (await api.post('/api/automation/dm-flows/', data)).data,
  updateDmFlow: async (id, data) => (await api.patch(`/api/automation/dm-flows/${id}/`, data)).data,
  deleteDmFlow: async (id) => (await api.delete(`/api/automation/dm-flows/${id}/`)).data,
  testDmFlow: async (id, data) => (await api.post(`/api/automation/dm-flows/${id}/test/`, data)).data,
  getDmFlowPosts: async (accountId) => (await api.get('/api/automation/dm-flows/posts/', { params: { account: accountId } })).data,
  getDmFlowActivity: async (id) => (await api.get(`/api/automation/dm-flows/${id}/activity/`)).data,
  checkDmFlowNow: async (id) => (await api.post(`/api/automation/dm-flows/${id}/activity/`)).data,
  getDmFlowSetup: async (params = {}) => (await api.get('/api/automation/dm-flows/setup/', { params })).data,
  uploadDmFile: async (file, onUploadProgress) => {
    const fd = new FormData();
    fd.append('file', file);
    return (await api.post('/api/automation/dm-flows/files/', fd, {
      headers: { 'Content-Type': 'multipart/form-data' }, onUploadProgress,
    })).data;
  },

  getLogs: async (params = {}) => {
    const response = await api.get('/api/automation/logs/', { params });
    return response.data;
  },
};

export function formatAutomationError(err, fallback = 'Automation request failed. Please try again.') {
  const data = err?.response?.data;
  if (typeof data === 'object' && data !== null) {
    if (data.error || data.detail) return data.error || data.detail;
    const firstKey = Object.keys(data)[0];
    if (firstKey) {
      const val = data[firstKey];
      return `${firstKey}: ${Array.isArray(val) ? val[0] : val}`;
    }
  }
  return err?.message || fallback;
}

export default automationService;
