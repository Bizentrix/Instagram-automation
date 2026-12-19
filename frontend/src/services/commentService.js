import api from './api';

export const commentService = {
  getComments: async (params = {}) => {
    const cleanParams = {};
    if (params.sentiment && params.sentiment !== 'all') cleanParams.sentiment = params.sentiment;
    if (params.status && params.status !== 'all') cleanParams.status = params.status;
    if (params.account && params.account !== 'all') cleanParams.account = params.account;
    if (params.platform && params.platform !== 'all') cleanParams.platform = params.platform;
    if (params.search) cleanParams.search = params.search;

    const response = await api.get('/api/comments/', { params: cleanParams });
    return response.data;
  },

  syncComments: async (account = 'all', generateDrafts = false) => {
    const response = await api.post('/api/comments/sync/', {
      account: account && account !== 'all' ? account : 'all',
      generate_drafts: Boolean(generateDrafts),
    });
    return response.data;
  },

  replyToComment: async (commentId, replyText, isAiGenerated = false) => {
    const response = await api.post(`/api/comments/${commentId}/reply/`, {
      reply_text: replyText,
      is_ai_generated: isAiGenerated,
    });
    return response.data;
  },

  hideComment: async (commentId) => {
    const response = await api.post(`/api/comments/${commentId}/hide/`, {});
    return response.data;
  },

  deleteComment: async (commentId) => {
    const response = await api.delete(`/api/comments/${commentId}/`);
    return response.data;
  },

  getPostPreviews: async (commentIds) => {
    const response = await api.get('/api/comments/post-previews/', { params: { comment_ids: commentIds.join(',') } });
    const posts = response.data?.posts || {};
    // Posts Meta reports deleted: ask the server (explicit POST) to re-check and clean up
    // their comments and Auto DM flows. Fire-and-forget; the inbox already hides them.
    if (Object.values(posts).some((p) => p?.missing)) {
      api.post('/api/comments/post-previews/', { comment_ids: commentIds }).catch(() => {});
    }
    return posts;
  },

  suggestReply: async (commentId) => {
    const response = await api.post(`/api/comments/${commentId}/suggest-reply/`, {});
    return response.data;
  },

  getAiSuggestions: async (statusFilter = 'pending') => {
    const response = await api.get('/api/comments/ai-suggestions/', {
      params: { status: statusFilter },
    });
    return response.data;
  },

  generateAiSuggestions: async () => {
    const response = await api.post('/api/comments/ai-suggestions/generate/', {});
    return response.data;
  },

  editAiSuggestion: async (id, editedText) => {
    const response = await api.patch(`/api/comments/ai-suggestions/${id}/`, {
      edited_text: editedText,
    });
    return response.data;
  },

  approveAiSuggestion: async (id, replyText = '') => {
    const response = await api.post(`/api/comments/ai-suggestions/${id}/approve/`, {
      reply_text: replyText || undefined,
    });
    return response.data;
  },

  rejectAiSuggestion: async (id) => {
    const response = await api.post(`/api/comments/ai-suggestions/${id}/reject/`, {});
    return response.data;
  },

  approveAllAiSuggestions: async () => {
    const response = await api.post('/api/comments/ai-suggestions/approve-all/', {});
    return response.data;
  },
};

export function formatCommentError(err, fallback = 'Action failed. Please check your Meta connection and retry.') {
  const data = err?.response?.data;
  return data?.error || data?.detail || err?.message || fallback;
}

export default commentService;
