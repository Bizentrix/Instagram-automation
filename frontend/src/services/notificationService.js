import api from './api';

export const notificationService = {
  getNotifications: async (category = 'All Alerts', unreadOnly = false) => {
    const response = await api.get('/api/notifications/', {
      params: {
        category: category !== 'All Alerts' ? category : undefined,
        unread: unreadOnly ? 'true' : undefined,
      },
    });
    return response.data;
  },

  markAsRead: async (id) => {
    const response = await api.post(`/api/notifications/${id}/read/`);
    return response.data;
  },

  markAllAsRead: async () => {
    const response = await api.post('/api/notifications/mark-all-read/');
    return response.data;
  },
};

export default notificationService;

