import React, { createContext, useContext, useState, useEffect } from 'react';
import api from '../services/api';

const AuthContext = createContext(null);

const browserTimezone = () => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || '';
  } catch {
    return '';
  }
};

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => localStorage.getItem('socialsync_access_token'));
  const [user, setUser] = useState(() => {
    const loggedOut = localStorage.getItem('socialsync_logged_out');
    const accessToken = localStorage.getItem('socialsync_access_token');
    if (loggedOut === 'true' || !accessToken) {
      localStorage.removeItem('socialsync_user');
      return null;
    }

    const saved = localStorage.getItem('socialsync_user');
    if (saved) {
      try {
        return JSON.parse(saved);
      } catch {
        return null;
      }
    }
    return null;
  });

  const [loading, setLoading] = useState(() => Boolean(token && !user));

  useEffect(() => {
    const handleAuthExpired = () => {
      setToken(null);
      setUser(null);
      setLoading(false);
    };
    window.addEventListener('socialsync:auth-expired', handleAuthExpired);
    return () => window.removeEventListener('socialsync:auth-expired', handleAuthExpired);
  }, []);

  useEffect(() => {
    let active = true;
    if (token) {
      localStorage.setItem('socialsync_access_token', token);
      api
        .get('/api/auth/profile/')
        .then((res) => {
          if (active && res.data) {
            setUser(res.data);
            localStorage.setItem('socialsync_user', JSON.stringify(res.data));
          }
        })
        .catch(() => {
          // Wait for api interceptor to handle 401 refresh if invalid
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    } else {
      localStorage.removeItem('socialsync_access_token');
      setLoading(false);
    }
    return () => {
      active = false;
    };
  }, [token]);

  const login = async (email, password) => {
    setLoading(true);
    try {
      localStorage.removeItem('socialsync_logged_out');
      const response = await api.post('/api/auth/login/', { email, password, timezone: browserTimezone() });
      const access = response.data?.access || response.data?.tokens?.access;
      const refresh = response.data?.refresh || response.data?.tokens?.refresh;
      const userData = response.data?.user;
      if (!access || !userData) {
        throw new Error('Authentication server did not return valid credentials.');
      }

      localStorage.setItem('socialsync_access_token', access);
      if (refresh) localStorage.setItem('socialsync_refresh_token', refresh);
      localStorage.setItem('socialsync_user', JSON.stringify(userData));
      setToken(access);
      setUser(userData);
      return { success: true, user: userData };
    } catch (err) {
      const msg =
        err.response?.data?.detail ||
        err.response?.data?.error ||
        err.message ||
        'Invalid email or password.';
      return { success: false, error: msg };
    } finally {
      setLoading(false);
    }
  };

  const signup = async (data) => {
    setLoading(true);
    try {
      localStorage.removeItem('socialsync_logged_out');
      const response = await api.post('/api/auth/register/', { ...data, timezone: browserTimezone() });
      const access = response.data?.access || response.data?.tokens?.access;
      const refresh = response.data?.refresh || response.data?.tokens?.refresh;
      const userData = response.data?.user;
      if (!access || !userData) {
        throw new Error('Registration did not return valid credentials.');
      }

      localStorage.setItem('socialsync_access_token', access);
      if (refresh) localStorage.setItem('socialsync_refresh_token', refresh);
      localStorage.setItem('socialsync_user', JSON.stringify(userData));
      setToken(access);
      setUser(userData);
      return { success: true, user: userData };
    } catch (err) {
      const dataErr = err.response?.data;
      let msg = err.message || 'Could not create workspace.';
      if (dataErr && typeof dataErr === 'object') {
        msg =
          dataErr.detail ||
          dataErr.error ||
          Object.entries(dataErr)
            .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`)
            .join(' | ');
      }
      return { success: false, error: msg };
    } finally {
      setLoading(false);
    }
  };

  const logout = () => {
    try {
      const refreshToken = localStorage.getItem('socialsync_refresh_token');
      setUser(null);
      setToken(null);
      localStorage.setItem('socialsync_logged_out', 'true');
      localStorage.removeItem('socialsync_access_token');
      localStorage.removeItem('socialsync_refresh_token');
      localStorage.removeItem('socialsync_user');

      try {
        sessionStorage.clear();
        sessionStorage.setItem(
          'socialsync_toast',
          JSON.stringify({ message: 'Logged out successfully', type: 'success' })
        );
      } catch {
        // ignore storage errors
      }

      if (api?.defaults?.headers?.common) {
        delete api.defaults.headers.common.Authorization;
      }
      if (refreshToken) {
        api.post('/api/auth/logout/', { refresh: refreshToken }).catch(() => {});
      }
      return { success: true };
    } catch (err) {
      return { success: false, error: err.message };
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        loading,
        login,
        signup,
        logout,
        isAuthenticated: Boolean(user && token),
        // Admins connect accounts and manage users; members only use assigned accounts.
        isAdmin: Boolean(user?.is_workspace_admin),
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
