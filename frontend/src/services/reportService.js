import api from './api';

export const reportService = {
  getReports: async () => {
    const response = await api.get('/api/reports/');
    return response.data;
  },

  generateReport: async (reportData) => {
    const response = await api.post('/api/reports/', reportData);
    return response.data;
  },

  downloadReport: (format = 'pdf', title = 'SocialSync Performance Report') => {
    const baseUrl = import.meta.env.VITE_API_URL || '';
    const url = `${baseUrl}/api/reports/export/?format=${format}&title=${encodeURIComponent(title)}`;
    window.open(url, '_blank');
  },
};

export default reportService;

