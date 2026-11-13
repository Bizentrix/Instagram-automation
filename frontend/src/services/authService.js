import api from './api';

export const authService = {
  login: async (username, password) => {
    const response = await api.post('/api/auth/login/', { username, password });
    if (response.data?.tokens) {
      localStorage.setItem('socialsync_access_token', response.data.tokens.access);
      localStorage.setItem('socialsync_refresh_token', response.data.tokens.refresh);
      localStorage.setItem('socialsync_user', JSON.stringify(response.data.user));
    }
    return response.data;
  },

  register: async (userData) => {
    const response = await api.post('/api/auth/register/', userData);
    if (response.data?.tokens) {
      localStorage.setItem('socialsync_access_token', response.data.tokens.access);
      localStorage.setItem('socialsync_refresh_token', response.data.tokens.refresh);
      localStorage.setItem('socialsync_user', JSON.stringify(response.data.user));
    }
    return response.data;
  },

  getProfile: async () => {
    const response = await api.get('/api/auth/profile/');
    return response.data;
  },

  updateProfile: async (profileData) => {
    const response = await api.patch('/api/auth/profile/', profileData);
    return response.data;
  },

  logout: () => {
    localStorage.removeItem('socialsync_access_token');
    localStorage.removeItem('socialsync_refresh_token');
    localStorage.removeItem('socialsync_user');
  },
};

export default authService;

