import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_URL || '';

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request Interceptor: Attach JWT Token
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('socialsync_access_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

let refreshPromise = null;

// Response Interceptor: Handle Token Refresh cleanly across concurrent 401s
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    if (error.response?.status === 401 && originalRequest && !originalRequest._retry) {
      originalRequest._retry = true;
      const refreshToken = localStorage.getItem('socialsync_refresh_token');
      if (refreshToken) {
        try {
          if (!refreshPromise) {
            refreshPromise = axios
              .post(`${API_BASE_URL}/api/auth/token/refresh/`, { refresh: refreshToken })
              .then((res) => {
                if (res.data?.access) {
                  localStorage.setItem('socialsync_access_token', res.data.access);
                  return res.data.access;
                }
                throw new Error('No access token returned');
              })
              .finally(() => {
                refreshPromise = null;
              });
          }
          const newAccess = await refreshPromise;
          if (newAccess) {
            originalRequest.headers.Authorization = `Bearer ${newAccess}`;
            return api(originalRequest);
          }
        } catch {
          localStorage.removeItem('socialsync_access_token');
          localStorage.removeItem('socialsync_refresh_token');
          localStorage.removeItem('socialsync_user');
          localStorage.setItem('socialsync_logged_out', 'true');
          window.dispatchEvent(new Event('socialsync:auth-expired'));
          if (window.location.pathname !== '/login' && window.location.pathname !== '/signup') {
            window.location.href = '/login';
          }
        }
      } else {
        localStorage.removeItem('socialsync_access_token');
        localStorage.removeItem('socialsync_user');
        window.dispatchEvent(new Event('socialsync:auth-expired'));
      }
    }
    return Promise.reject(error);
  }
);

export default api;

