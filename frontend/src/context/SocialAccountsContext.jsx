import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import api from '../services/api';
import { useAuth } from './AuthContext';
import { useToast } from './ToastContext';

const SocialAccountsContext = createContext(null);

export function SocialAccountsProvider({ children }) {
  const { token, isAuthenticated, isAdmin } = useAuth();
  const [accounts, setAccounts] = useState([]);
  const [accountsError, setAccountsError] = useState('');
  const [homeSummary, setHomeSummary] = useState(null);
  const [connectChannelModal, setConnectChannelModal] = useState({
    isOpen: false,
    initialPlatform: null,
  });
  const [createPostModal, setCreatePostModal] = useState({
    isOpen: false,
    nonce: 0,
    initialCaption: '',
    initialTag: '',
    initialPlatform: null,
    initialAccountId: null,
    initialDate: '',
    initialTime: '',
  });
  const [pendingOAuthConfirmation, setPendingOAuthConfirmation] = useState({
    isOpen: false,
    sessionId: '',
    platform: 'instagram',
    accounts: [],
  });
  const [loading, setLoading] = useState(false);

  const clearPendingOAuthConfirmation = () => {
    setPendingOAuthConfirmation({
      isOpen: false,
      sessionId: '',
      platform: 'instagram',
      accounts: [],
    });
  };
  const [metaConfigured, setMetaConfigured] = useState(false);
  const [instagramDirectConfigured, setInstagramDirectConfigured] = useState(false);
  const [selectedAccount, setSelectedAccountState] = useState(null);
  const { showToast } = useToast();

  const openConnectChannelModal = (initialPlatform = null) => {
    if (!isAdmin) {
      showToast('Accounts are connected by your admin. Ask them to assign one to you.', 'info');
      return;
    }
    setConnectChannelModal({ isOpen: true, initialPlatform });
  };

  const closeConnectChannelModal = () => {
    setConnectChannelModal({ isOpen: false, initialPlatform: null });
  };

  const openCreatePostModal = (options = {}) => {
    setCreatePostModal((prev) => ({
      isOpen: true,
      nonce: (prev.nonce || 0) + 1,
      initialCaption: options.initialCaption || '',
      initialTag: options.initialTag || '',
      initialPlatform: options.initialPlatform || null,
      initialAccountId: options.initialAccountId || null,
      initialDate: options.initialDate || '',
      initialTime: options.initialTime || '',
    }));
  };

  const closeCreatePostModal = () => {
    setCreatePostModal((prev) => ({ ...prev, isOpen: false }));
  };

  const fetchHomeSummary = useCallback(async () => {
    try {
      const res = await api.get('/api/social/home-summary/');
      setHomeSummary(res.data);
      return res.data;
    } catch {
      return null;
    }
  }, []);

  const setSelectedAccount = (acc) => {
    setSelectedAccountState(acc);
    if (acc?.id) {
      localStorage.setItem('socialsync_selected_account_id', String(acc.id));
    } else {
      localStorage.removeItem('socialsync_selected_account_id');
    }
  };

  const fetchAccounts = useCallback(async () => {
    if (!localStorage.getItem('socialsync_access_token')) {
      setAccounts([]);
      setSelectedAccountState(null);
      setAccountsError('');
      return [];
    }
    setLoading(true);
    setAccountsError('');
    try {
      const res = await api.get('/api/accounts/');
      const list = Array.isArray(res.data) ? res.data : (res.data?.results || []);
      setAccounts(list);
      setSelectedAccountState((curr) => {
        if (list.length === 0) return null;
        const savedId = localStorage.getItem('socialsync_selected_account_id');
        if (savedId) {
          const matchSaved = list.find((a) => String(a.id) === savedId);
          if (matchSaved) return matchSaved;
        }
        if (curr) {
          const match = list.find((a) => a.id === curr.id || a.name === curr.name);
          if (match) return match;
        }
        return list[0];
      });
      return list;
    } catch (err) {
      const errMsg = err.response?.data?.detail || err.response?.data?.error || 'Could not load connected channels.';
      setAccountsError(errMsg);
      return [];
    } finally {
      setLoading(false);
    }
  }, []);

  const checkMetaConfig = useCallback(async () => {
    if (!localStorage.getItem('socialsync_access_token')) {
      setMetaConfigured(false);
      setInstagramDirectConfigured(false);
      return;
    }
    try {
      const res = await api.get('/api/accounts/connect/meta/?platform=all');
      setMetaConfigured(Boolean(res.data?.is_configured));
      setInstagramDirectConfigured(Boolean(res.data?.instagram_direct_configured));
    } catch {
      setMetaConfigured(false);
      setInstagramDirectConfigured(false);
    }
  }, []);

  useEffect(() => {
    if (token && isAuthenticated) {
      fetchAccounts();
      if (isAdmin) checkMetaConfig(); // members never connect accounts
      fetchHomeSummary();
    } else {
      setAccounts([]);
      setHomeSummary(null);
      setSelectedAccountState(null);
      setAccountsError('');
    }
  }, [token, isAuthenticated, isAdmin, fetchAccounts, checkMetaConfig, fetchHomeSummary]);

  // Initiate Meta OAuth (no simulated fallback)
  const connectAccount = async (platform = 'all') => {
    setLoading(true);
    try {
      const res = await api.get(`/api/accounts/connect/meta/?platform=${platform}`);
      const isConfigured = res.data?.is_configured;
      const oauthUrl = res.data?.oauth_url || res.data?.url;

      if (isConfigured && oauthUrl) {
        sessionStorage.setItem('socialsync_oauth_platform', platform);
        showToast(
          platform === 'facebook'
            ? 'Redirecting to Meta Facebook Page authorization...'
            : 'Redirecting to Meta authorization...',
          'info'
        );
        window.location.href = oauthUrl;
        return { success: true, redirected: true };
      }

      const msg = res.data?.message || 'Meta App credentials (META_APP_ID / META_APP_SECRET) are not configured in backend/.env.';
      showToast(msg, 'error');
      return { success: false, error: msg };
    } catch (err) {
      const msg = err.response?.data?.error || err.response?.data?.detail || 'Failed to generate Meta OAuth URL.';
      showToast(msg, 'error');
      return { success: false, error: msg };
    } finally {
      setLoading(false);
    }
  };

  // Complete OAuth Callback via GET /api/accounts/callback/meta/
  const handleCallback = async (code, state, { previewOnly = false } = {}) => {
    setLoading(true);
    try {
      const platform = sessionStorage.getItem('socialsync_oauth_platform') || 'all';
      const chosenTier = sessionStorage.getItem('socialsync_oauth_tier') || 'business';
      sessionStorage.removeItem('socialsync_oauth_platform');
      sessionStorage.removeItem('socialsync_oauth_tier');

      const res = await api.get('/api/accounts/callback/meta/', {
        params: {
          code,
          state,
          platform,
          preview_only: previewOnly ? '1' : '0',
        },
        headers: { Accept: 'application/json' },
      });

      if (res.data?.no_accounts_found) {
        showToast(res.data.error, 'warning');
        return {
          success: false,
          no_accounts_found: true,
          error: res.data.error,
          help_text: res.data.help_text,
        };
      }

      if (res.data?.pending_confirmation && res.data?.discovered_accounts?.length > 0) {
        const enriched = res.data.discovered_accounts.map((acc) => ({
          ...acc,
          account_tier: acc.account_tier || chosenTier,
        }));
        setPendingOAuthConfirmation({
          isOpen: true,
          sessionId: res.data.session_id || '',
          platform: res.data.platform || platform,
          accounts: enriched,
        });
        return {
          success: true,
          pendingConfirmation: true,
          sessionId: res.data.session_id,
          platform: res.data.platform || platform,
          discoveredAccounts: enriched,
        };
      }

      if (res.data?.all_accounts) {
        setAccounts(res.data.all_accounts);
        if (res.data.connected_accounts?.length) {
          setSelectedAccount(res.data.connected_accounts[0]);
        }
      } else {
        await fetchAccounts();
      }
      await fetchHomeSummary();

      showToast(res.data?.message || 'Meta account(s) connected successfully!', 'success');
      return { success: true, data: res.data };
    } catch (err) {
      const msg = err.response?.data?.error || err.response?.data?.detail || 'Failed to complete Meta authentication.';
      showToast(msg, 'error');
      return { success: false, error: msg };
    } finally {
      setLoading(false);
    }
  };

  // Verify Instagram account requirements (Business/Creator & Linked Page) and connect via live Meta API
  const verifyAndConnectInstagram = async ({
    username = '',
    is_business_or_creator = true,
    is_linked_to_page = true,
    page_name = '',
  }) => {
    setLoading(true);
    try {
      const res = await api.post('/api/social/verify-instagram/', {
        username,
        is_business_or_creator,
        is_linked_to_page,
        page_name,
      });

      if (res.data?.all_accounts) {
        setAccounts(res.data.all_accounts);
      } else {
        await fetchAccounts();
      }

      if (res.data?.account) {
        setSelectedAccount(res.data.account);
      }

      showToast(
        res.data?.message || `Successfully connected @${username.replace('@', '')} !`,
        'success'
      );
      return { success: true, data: res.data };
    } catch (err) {
      console.error('Instagram verification error:', err);
      const errMsg = err.response?.data?.error || err.response?.data?.resolution || 'Failed to verify Instagram account.';
      showToast(errMsg, 'error');
      return { success: false, error: errMsg, details: err.response?.data };
    } finally {
      setLoading(false);
    }
  };

  // Look up real Instagram Business/Creator accounts live via Meta Graph API
  const lookupInstagramLive = async (usernames) => {
    try {
      const res = await api.post('/api/social/lookup-instagram/', { usernames });
      return { success: true, data: res.data };
    } catch (err) {
      const errMsg = err.response?.data?.error || 'Could not find that Instagram account.';
      return {
        success: false,
        error: errMsg,
        requires_oauth: Boolean(err.response?.data?.requires_oauth),
      };
    }
  };

  // Fetch all real accounts detected under authenticated Meta login
  const fetchDetectedAccounts = async (platform = 'instagram') => {
    try {
      const res = await api.get(`/api/social/detected-accounts/?platform=${platform}`);
      return res.data;
    } catch (err) {
      console.warn('Failed to fetch detected accounts:', err.message);
      return {
        success: false,
        requires_oauth: true,
        accounts: [],
      };
    }
  };

  // Connect multiple selected accounts in bulk
  const connectBulkAccounts = async (accountsToConnect = [], handles = null) => {
    setLoading(true);
    try {
      let payload = {};
      if (Array.isArray(accountsToConnect)) {
        payload.accounts = accountsToConnect;
      } else if (typeof accountsToConnect === 'object' && accountsToConnect !== null) {
        payload = { ...accountsToConnect };
      }
      if (handles) {
        payload.handles = handles;
      }

      const res = await api.post('/api/social/connect-bulk/', payload);

      if (res.data?.all_accounts) {
        setAccounts(res.data.all_accounts);
        if (res.data.connected_accounts?.length > 0) {
          setSelectedAccount(res.data.connected_accounts[0]);
        }
      } else {
        await fetchAccounts();
      }
      await fetchHomeSummary();
      clearPendingOAuthConfirmation();

      const count = res.data?.connected_accounts?.length || payload.accounts?.length || 1;
      showToast(
        res.data?.message || `Successfully connected ${count} account(s) via Meta OAuth!`,
        'success'
      );
      return { success: true, data: res.data };
    } catch (err) {
      console.error('Bulk connection error:', err);
      const errMsg = err.response?.data?.error || 'Failed to connect selected accounts.';
      showToast(errMsg, 'error');
      return { success: false, error: errMsg };
    } finally {
      setLoading(false);
    }
  };

  // Re-sync account
  const syncAccount = async (id) => {
    try {
      const res = await api.post(`/api/accounts/${id}/sync/`);
      await fetchAccounts();
      showToast(res.data?.detail || 'Account synced!', 'success');
      return { success: true };
    } catch (err) {
      await fetchAccounts();
      const errMsg = err.response?.data?.error || 'Could not sync this account. Please try again.';
      showToast(errMsg, 'error');
      return { success: false, error: errMsg };
    }
  };

  // Reconnect / Refresh token via POST /api/accounts/<id>/reconnect/ (never fakes 60d on error)
  const refreshToken = async (id) => {
    try {
      const res = await api.post(`/api/accounts/${id}/reconnect/`);
      await fetchAccounts();
      await fetchHomeSummary();
      showToast(res.data?.detail || 'Meta OAuth token refreshed cleanly!', 'success');
      return { success: true, data: res.data };
    } catch (err) {
      await fetchAccounts();
      const errMsg = err.response?.data?.error || 'Meta token refresh failed. Re-authentication required.';
      showToast(errMsg, 'error');
      return {
        success: false,
        error: errMsg,
        requiresReauth: Boolean(err.response?.data?.requires_reauth),
        oauthUrl: err.response?.data?.oauth_url || '',
      };
    }
  };

  // Step 1: Start guided connection flow with questionnaire answers
  const startConnectFlow = async (platform = 'instagram', answers = {}) => {
    try {
      const res = await api.post('/api/social/connect/start/', {
        platform,
        answers,
      });
      return { success: true, data: res.data };
    } catch (err) {
      console.error('Start connect error:', err);
      const errMsg = err.response?.data?.error || err.response?.data?.help_text || 'Failed to start connection.';
      return {
        success: false,
        error: errMsg,
        help_text: err.response?.data?.help_text,
        blocked: err.response?.data?.blocked,
        can_use_reminder: err.response?.data?.can_use_reminder,
      };
    }
  };

  // Connect Buffer-style Notification / Reminder Channel (IG Personal, FB Group, or non-Meta channels without OAuth keys)
  const connectReminderChannel = async (payload) => {
    setLoading(true);
    try {
      let body = payload;
      let config = undefined;
      if (payload?.avatarFile) {
        const formData = new FormData();
        Object.entries(payload).forEach(([k, v]) => {
          if (k === 'avatarFile' && v) {
            formData.append('avatar_file', v);
          } else if (v !== undefined && v !== null) {
            formData.append(k, String(v));
          }
        });
        body = formData;
        config = { headers: { 'Content-Type': 'multipart/form-data' } };
      }
      const res = await api.post('/api/social/connect/reminder/', body, config);
      if (res.data?.all_accounts) {
        setAccounts(res.data.all_accounts);
        if (res.data.account) {
          setSelectedAccount(res.data.account);
        }
      } else {
        await fetchAccounts();
      }
      await fetchHomeSummary();
      showToast(res.data?.message || 'Channel added in Notification / Reminder Mode!', 'success');
      return { success: true, data: res.data };
    } catch (err) {
      const errMsg = err.response?.data?.error || 'Failed to connect reminder channel.';
      showToast(errMsg, 'error');
      return { success: false, error: errMsg };
    } finally {
      setLoading(false);
    }
  };

  // Step 3: Fetch available accounts discovered for OAuth session
  const fetchAvailableAccounts = async (sessionId, platform = 'instagram') => {
    try {
      const res = await api.get(`/api/social/connect/available/?session=${sessionId || ''}&platform=${platform}`);
      return { success: true, data: res.data };
    } catch (err) {
      console.error('Fetch available error:', err);
      return { success: false, error: err.message, accounts: [] };
    }
  };

  // Step 4: Confirm selected accounts to connect
  const confirmConnectAccounts = async (sessionId, selectedAccounts) => {
    setLoading(true);
    try {
      const res = await api.post('/api/social/connect/confirm/', {
        session_id: sessionId,
        selected_accounts: selectedAccounts,
      });

      if (res.data?.all_accounts) {
        setAccounts(res.data.all_accounts);
        if (res.data.connected_accounts?.length > 0) {
          setSelectedAccount(res.data.connected_accounts[0]);
        }
      } else {
        await fetchAccounts();
      }
      await fetchHomeSummary();
      clearPendingOAuthConfirmation();

      showToast(
        res.data?.message || `Successfully connected ${selectedAccounts.length} account(s)!`,
        'success'
      );
      return { success: true, data: res.data };
    } catch (err) {
      console.error('Confirm connect error:', err);
      const errMsg = err.response?.data?.error || 'Failed to confirm account connection.';
      showToast(errMsg, 'error');
      return { success: false, error: errMsg };
    } finally {
      setLoading(false);
    }
  };

  // End-to-end publishing via Meta Graph API
  const publishPostDirectly = async (payload) => {
    try {
      const res = await api.post('/api/social/publish/', payload);
      showToast(res.data?.message || 'Post published successfully!', 'success');
      return { success: true, data: res.data };
    } catch (err) {
      console.error('Direct publish error:', err);
      const errMsg = err.response?.data?.error || 'Failed to publish post.';
      showToast(errMsg, 'error');
      return { success: false, error: errMsg };
    }
  };

  // Disconnect account cleanly via POST /api/accounts/<id>/disconnect/ (no silent failure)
  const disconnectAccount = async (id) => {
    try {
      const res = await api.post(`/api/accounts/${id}/disconnect/`);
      await fetchAccounts();
      await fetchHomeSummary();
      showToast(res.data?.detail || 'Account disconnected successfully.', 'info');
      return { success: true };
    } catch (err) {
      const errMsg = err.response?.data?.error || 'Failed to disconnect account.';
      showToast(errMsg, 'error');
      return { success: false, error: errMsg };
    }
  };

  // Disconnect / remove all accounts in org cleanly
  const disconnectAllAccounts = async () => {
    setLoading(true);
    try {
      const res = await api.delete('/api/accounts/');
      setAccounts([]);
      setSelectedAccount(null);
      localStorage.removeItem('socialsync_selected_account_id');
      await fetchHomeSummary();
      showToast(res.data?.message || 'All accounts disconnected cleanly.', 'info');
      return { success: true };
    } catch (err) {
      const errMsg = err.response?.data?.error || 'Failed to disconnect accounts.';
      showToast(errMsg, 'error');
      return { success: false, error: errMsg };
    } finally {
      setLoading(false);
    }
  };

  // Update weekly posting goal in PostgreSQL
  const updatePostingGoal = async (weeklyPostingGoal) => {
    try {
      const res = await api.patch('/api/social/home-summary/', {
        weekly_posting_goal: weeklyPostingGoal,
      });
      setHomeSummary(res.data);
      showToast(`Weekly posting goal set to ${res.data?.posting_goal_target || weeklyPostingGoal} posts/week.`, 'success');
      return { success: true, data: res.data };
    } catch {
      showToast('Could not update weekly posting goal.', 'error');
      return { success: false };
    }
  };

  // Apply Buffer-style Weekly Posting Goal & auto-seed Recommended Schedule Slots for a channel
  const applyChannelPostingGoal = async (accountId, goalCount) => {
    try {
      const parsed = Math.max(1, Math.min(21, parseInt(goalCount, 10) || 3));
      const res = await api.post(`/api/scheduling/slots/${accountId}/`, {
        goal_count: parsed,
      });
      await fetchAccounts();
      await fetchHomeSummary();
      showToast(
        `Posting goal set to ${parsed}x/week with ${res.data?.slots?.length || parsed} recommended queue slots!`,
        'success'
      );
      return { success: true, data: res.data };
    } catch {
      showToast('Could not save weekly posting goal slots.', 'error');
      return { success: false };
    }
  };

  return (
    <SocialAccountsContext.Provider
      value={{
        accounts,
        accountsError,
        homeSummary,
        fetchHomeSummary,
        // Alias used by Approvals & Content Factory to refresh badge counts.
        refreshSummary: fetchHomeSummary,
        updatePostingGoal,
        applyChannelPostingGoal,
        connectChannelModal,
        openConnectChannelModal,
        closeConnectChannelModal,
        createPostModal,
        openCreatePostModal,
        closeCreatePostModal,
        pendingOAuthConfirmation,
        setPendingOAuthConfirmation,
        clearPendingOAuthConfirmation,
        connectReminderChannel,
        selectedAccount,
        setSelectedAccount,
        loading,
        metaConfigured,
        instagramDirectConfigured,
        fetchAccounts,
        connectAccount,
        handleCallback,
        verifyAndConnectInstagram,
        lookupInstagramLive,
        fetchDetectedAccounts,
        connectBulkAccounts,
        syncAccount,
        refreshToken,
        disconnectAccount,
        disconnectAllAccounts,
        startConnectFlow,
        fetchAvailableAccounts,
        confirmConnectAccounts,
        publishPostDirectly,
      }}
    >
      {children}
    </SocialAccountsContext.Provider>
  );
}

export function useSocialAccounts() {
  const context = useContext(SocialAccountsContext);
  if (!context) {
    throw new Error('useSocialAccounts must be used within a SocialAccountsProvider');
  }
  return context;
}

