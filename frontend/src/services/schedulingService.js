import api from './api';

export function formatScheduleTimeX(isoOrLocal, tzName = 'UTC') {
  if (!isoOrLocal) return '';
  try {
    const dt = new Date(isoOrLocal);
    if (Number.isNaN(dt.getTime())) return String(isoOrLocal);
    return new Intl.DateTimeFormat('en-US', {
      timeZone: tzName || 'UTC',
      month: 'short',
      day: '2-digit',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    }).format(dt);
  } catch {
    return String(isoOrLocal);
  }
}

export const schedulingService = {
  getPosts: async (status = 'all') => {
    const response = await api.get('/api/posts/', {
      params: { status: status !== 'all' ? status : undefined },
    });
    return response.data;
  },

  createPost: async (postData) => {
    const response = await api.post('/api/posts/', postData);
    return response.data;
  },

  getScheduledPosts: async (status = 'all', accountId = null) => {
    const params = {};
    if (status && status !== 'all') params.status = status;
    if (accountId) params.account_id = accountId;
    const response = await api.get('/api/scheduling/', { params });
    return response.data;
  },

  schedulePost: async (postData) => {
    const response = await api.post('/api/posts/', {
      mode: postData?.mode || (postData?.dispatch_type === 'now' ? 'now' : 'schedule'),
      ...postData,
    });
    return response.data;
  },

  getCalendarFeed: async (startOrParams, end) => {
    const params =
      startOrParams && typeof startOrParams === 'object'
        ? startOrParams
        : { start: startOrParams, end };
    const response = await api.get('/api/posts/calendar/', { params });
    return response.data;
  },

  updateScheduledPost: async (scheduleOrPostId, payload) => {
    const targetPostId = payload?.post_id || scheduleOrPostId;
    const body = payload?.post_id
      ? { schedule_id: scheduleOrPostId, ...payload }
      : payload;
    const response = await api.patch(`/api/posts/${targetPostId}/`, body);
    return response.data;
  },

  // Publish a scheduled/failed post again right now
  retryScheduledPost: async (scheduleId) => {
    const response = await api.patch(`/api/scheduling/${scheduleId}/`, { action: 'share_now' });
    return response.data;
  },

  deleteScheduledPost: async (scheduleId, postId = null) => {
    if (postId) {
      const response = await api.delete(`/api/posts/${postId}/`);
      return response.data;
    }
    const response = await api.delete(`/api/scheduling/${scheduleId}/`);
    return response.data;
  },
};

export default schedulingService;
