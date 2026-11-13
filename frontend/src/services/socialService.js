import api from './api';

export const socialService = {
  getAccounts: async () => {
    const response = await api.get('/api/accounts/');
    return response.data;
  },

  getMetaConnectUrl: async (platform = 'all') => {
    const response = await api.get('/api/accounts/connect/meta/', {
      params: { platform },
    });
    return response.data;
  },

  handleMetaCallback: async (code, state, platform = 'all') => {
    const response = await api.get('/api/accounts/callback/meta/', {
      params: { code, state, platform },
      headers: { Accept: 'application/json' },
    });
    return response.data;
  },

  disconnectAccount: async (id) => {
    const response = await api.post(`/api/accounts/${id}/disconnect/`);
    return response.data;
  },

  reconnectAccount: async (id) => {
    const response = await api.post(`/api/accounts/${id}/reconnect/`);
    return response.data;
  },

  syncAccount: async (id) => {
    const response = await api.post(`/api/accounts/${id}/sync/`);
    return response.data;
  },
};

export default socialService;
