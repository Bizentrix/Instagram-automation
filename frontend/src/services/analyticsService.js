import api from './api';

export const analyticsService = {
  getDashboardAnalytics: async (params = {}) => {
    const response = await api.get('/api/analytics/dashboard/', { params });
    return response.data;
  },

  getInsightsSummary: async (params = {}) => {
    const response = await api.get('/api/analytics/summary/', { params });
    return response.data;
  },

  getAudienceGrowth: async (params = {}) => {
    const response = await api.get('/api/analytics/growth/', { params });
    return response.data;
  },

  getTopPosts: async (params = {}) => {
    const response = await api.get('/api/analytics/top-posts/', { params });
    return response.data;
  },

  getBestTimeToPost: async (accountId = null, tz = null) => {
    const params = {};
    if (accountId) params.account = accountId;
    if (tz) params.tz = tz;
    const response = await api.get('/api/analytics/best-time/', { params });
    return response.data;
  },

  syncBestTimeActivity: async (accountId = null, tz = null) => {
    const response = await api.post('/api/analytics/best-time/', {
      account: accountId || undefined,
      tz: tz || undefined,
    });
    return response.data;
  },

  getPostAnalytics: async (params = {}) => {
    const response = await api.get('/api/analytics/posts/', { params });
    return response.data;
  },

  getAccountAnalytics: async (params = {}) => {
    const response = await api.get('/api/analytics/accounts/', { params });
    return response.data;
  },

  syncInsights: async (accountId = null) => {
    const response = await api.post('/api/analytics/sync/', {
      account: accountId && accountId !== 'all' ? accountId : undefined,
    });
    return response.data;
  },

  exportInsights: async (params = {}, exportFormat = 'csv') => {
    const response = await api.get('/api/analytics/export/', {
      params: { ...params, export_format: exportFormat },
      responseType: 'blob',
    });
    return response;
  },
};

export default analyticsService;
