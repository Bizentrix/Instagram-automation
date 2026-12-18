import api from './api';

export const reportService = {
  getReports: async (params = {}) => {
    const response = await api.get('/api/reports/', { params });
    return response.data || [];
  },

  getReport: async (id) => {
    const response = await api.get(`/api/reports/${id}/`);
    return response.data;
  },

  generateReport: async (reportData) => {
    const response = await api.post('/api/reports/', reportData);
    return response.data;
  },

  deleteReport: async (id) => {
    const response = await api.delete(`/api/reports/${id}/`);
    return response.data;
  },

  downloadReportFile: async (report) => {
    const response = await api.get(`/api/reports/${report.id}/download/`, {
      responseType: 'blob',
    });
    const blob = new Blob([response.data], {
      type:
        report.format === 'xlsx'
          ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
          : 'application/pdf',
    });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    const ext = report.format === 'xlsx' ? 'xlsx' : 'pdf';
    const safeTitle = (report.title || 'report').toLowerCase().replace(/[^a-z0-9]+/g, '_');
    link.setAttribute('download', `${safeTitle}.${ext}`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setTimeout(() => window.URL.revokeObjectURL(url), 15000);
  },

  downloadInstantExport: async (format = 'pdf', title = 'SocialSync Performance Report', params = {}) => {
    const query = new URLSearchParams({
      format,
      title,
      ...params,
    }).toString();
    const response = await api.get(`/api/reports/export/?${query}`, {
      responseType: 'blob',
    });
    const blob = new Blob([response.data], {
      type:
        format === 'xlsx'
          ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
          : 'application/pdf',
    });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    const ext = format === 'xlsx' ? 'xlsx' : 'pdf';
    const safeTitle = (title || 'report').toLowerCase().replace(/[^a-z0-9]+/g, '_');
    link.setAttribute('download', `${safeTitle}.${ext}`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setTimeout(() => window.URL.revokeObjectURL(url), 15000);
  },
};

export default reportService;
