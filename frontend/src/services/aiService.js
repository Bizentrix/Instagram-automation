import api from './api';

export const aiService = {
  generateCaption: async ({
    prompt = '',
    topic = '',
    tone = 'Viral Hook',
    platform = 'Instagram Reel',
    media_id = null,
    media_url = null,
  }) => {
    const response = await api.post('/api/ai/caption/', {
      topic: (topic || prompt || '').trim(),
      prompt: (prompt || topic || '').trim(),
      tone,
      platform,
      media_id: media_id || undefined,
      media_url: media_url || undefined,
    });
    return response.data;
  },

  getTopHashtags: async (accountIds = []) => {
    const response = await api.get('/api/ai/hashtags/', {
      params: { account_ids: (accountIds || []).join(',') },
    });
    return response.data;
  },

  generateSuggestedReply: async ({ comment_text, comment_id = null, sentiment = 'neutral', brand_tone = 'helpful' }) => {
    const response = await api.post('/api/ai/reply/', {
      comment_id: comment_id || undefined,
      comment_text,
      sentiment,
      brand_tone,
    });
    return response.data;
  },

  getAiInsights: async (params = {}) => {
    const response = await api.get('/api/ai/insights/', { params });
    return response.data;
  },

  generateAiInsights: async ({
    account = 'all',
    range = '30d',
    start = undefined,
    end = undefined,
    refresh = false,
  } = {}) => {
    const response = await api.post('/api/ai/insights/', {
      account: account && account !== 'all' ? account : 'all',
      range,
      start: range === 'custom' ? start : undefined,
      end: range === 'custom' ? end : undefined,
      refresh: Boolean(refresh),
    });
    return response.data;
  },
};

export function formatAiError(err, fallbackMessage = 'Failed to generate AI caption. Please try again.') {
  const status = err?.response?.status;
  const code = err?.response?.data?.code;
  const retryAfter = err?.response?.data?.retry_after;
  const serverMsg = err?.response?.data?.error || err?.response?.data?.detail;
  if (status === 429 || code === 'rate_limited') {
    return `${serverMsg || 'Gemini API rate limit reached.'} Please retry in ${retryAfter || 30}s.`;
  }
  if (status === 503 || code === 'ai_unconfigured') {
    return serverMsg || 'Gemini AI is not configured on the server. Add GEMINI_API_KEY in backend/.env.';
  }
  return serverMsg || err?.message || fallbackMessage;
}

export default aiService;
