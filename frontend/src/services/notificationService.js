import api from './api';

export const notificationService = {
  getNotifications: async (category = 'all', unreadOnly = false) => {
    const params = {};
    if (category && category !== 'all' && category !== 'All Alerts') {
      params.category = category;
    }
    if (unreadOnly) {
      params.unread = 'true';
    }
    const response = await api.get('/api/notifications/', { params });
    return response.data;
  },

  markAsRead: async (id) => {
    const response = await api.post(`/api/notifications/${id}/read/`);
    return response.data;
  },

  toggleRead: async (id, isRead) => {
    const response = await api.patch(`/api/notifications/${id}/`, { is_read: isRead });
    return response.data;
  },

  markAllAsRead: async () => {
    const response = await api.post('/api/notifications/mark-all-read/');
    return response.data;
  },

  deleteNotification: async (id) => {
    const response = await api.delete(`/api/notifications/${id}/`);
    return response.data;
  },

  clearAllNotifications: async () => {
    const response = await api.delete('/api/notifications/clear-all/');
    return response.data;
  },

  createNotification: async (data) => {
    const response = await api.post('/api/notifications/', data);
    return response.data;
  },
};

export default notificationService;
