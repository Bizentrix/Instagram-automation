import React, { useState, useEffect, useRef } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { ENABLED_CHANNELS, ChannelBrandIcon, getChannelConfig } from '../../config/channelsConfig';
import logo from '../../assets/logo.png';

export default function SocialAccounts() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeHubTab = searchParams.get('tab') === 'connect' ? 'connect' : 'accounts';
  const switchHubTab = (tab) => {
    setSearchParams(tab === 'connect' ? { tab: 'connect' } : {}, { replace: true });
  };
  const navigate = useNavigate();
  const { showToast } = useToast();
  const {
    accounts,
    accountsError,
    loading,
    metaConfigured,
    fetchAccounts,
    syncAccount,
    refreshToken,
    disconnectAccount,
    disconnectAllAccounts,
    setSelectedAccount,
    startConnectFlow,
    fetchAvailableAccounts,
    fetchDetectedAccounts,
    lookupInstagramLive,
    confirmConnectAccounts,
    connectBulkAccounts,
    handleCallback,
    verifyAndConnectInstagram,
    openConnectChannelModal,
    openCreatePostModal,
  } = useSocialAccounts();

  const [syncingId, setSyncingId] = useState(null);
  const [reconnectingId, setReconnectingId] = useState(null);
  const [disconnectingId, setDisconnectingId] = useState(null);
  const [isRemovingAll, setIsRemovingAll] = useState(false);
  const [actionError, setActionError] = useState(null);
  const [showSetupGuide, setShowSetupGuide] = useState(false);
  const [directHandle, setDirectHandle] = useState('');
  const [isDirectConnecting, setIsDirectConnecting] = useState(false);

  // Multi-Account Switcher & Connect Modal State (100% live Meta Graph API accounts)
  const [multiModalOpen, setMultiModalOpen] = useState(false);
  const [multiAccountsList, setMultiAccountsList] = useState([]);
  const [multiLoading, setMultiLoading] = useState(false);
  const [multiRequiresOAuth, setMultiRequiresOAuth] = useState(false);
  const [multiSelectedIds, setMultiSelectedIds] = useState([]);
  const [customHandlesInput, setCustomHandlesInput] = useState('');
  const [isLookingUpHandle, setIsLookingUpHandle] = useState(false);
  const [lookupError, setLookupError] = useState('');
  const [isBulkConnecting, setIsBulkConnecting] = useState(false);
  const [bulkSuccessModal, setBulkSuccessModal] = useState(false);
  const [lastConnectedList, setLastConnectedList] = useState([]);

  // Guard to prevent Meta OAuth ?code=... from submitting twice
  const processedCodeRef = useRef(null);

  // 4-Step Guided Modal Wizard State
  const [wizardOpen, setWizardOpen] = useState(false);
  const [platformFilter, setPlatformFilter] = useState('all'); // 'all' | 'instagram' | 'facebook'
  const [headerMenuOpen, setHeaderMenuOpen] = useState(false);
  const [wizardPlatform, setWizardPlatform] = useState('instagram'); // 'instagram' | 'facebook'
  const [wizardStep, setWizardStep] = useState(1); // 1: Questions, 2: Authorize, 3: Select, 4: Success
  const [wizardSessionId, setWizardSessionId] = useState('');
  const [wizardAuthUrl, setWizardAuthUrl] = useState('');
  const [wizardMode, setWizardMode] = useState('simulated');
  const [wizardError, setWizardError] = useState(null);
  const [wizardBlockedHelp, setWizardBlockedHelp] = useState(null);
  const [isWizardLoading, setIsWizardLoading] = useState(false);

  // Step 1: Questionnaire state
  // Instagram
  const [igAccountType, setIgAccountType] = useState('creator'); // 'creator' | 'business'
  const [igIsLinkedToPage, setIgIsLinkedToPage] = useState('yes'); // 'yes' | 'no'
  const [igUseFor, setIgUseFor] = useState('both'); // 'posts' | 'reels' | 'both'
  // Facebook
  const [fbAccountType, setFbAccountType] = useState('page'); // 'page' | 'profile'
  const [fbUseFor, setFbUseFor] = useState('both'); // 'posts' | 'videos' | 'both'

  // Step 3: Available accounts state
  const [availableAccounts, setAvailableAccounts] = useState([]);
  const [selectedAccountIds, setSelectedAccountIds] = useState([]);
  const [connectingInWizard, setConnectingInWizard] = useState(false);

  // Step 4: Newly connected accounts for success screen
  const [newlyConnected, setNewlyConnected] = useState([]);



  // Close the wizard and refresh cards
  const closeWizard = () => {
    setWizardOpen(false);
    fetchAccounts();
  };

  // Load real accounts from authenticated Meta Graph API session for the Multi-Account Modal
  const openMultiAccountModal = async () => {
    setBulkSuccessModal(false);
    setLookupError('');
    setMultiModalOpen(true);
    setMultiLoading(true);
    try {
      const [igRes, fbRes] = await Promise.all([
        fetchDetectedAccounts('instagram'),
        fetchDetectedAccounts('facebook'),
      ]);
      const detected = [
        ...(igRes?.accounts || []),
        ...(fbRes?.accounts || []),
      ];
      setMultiRequiresOAuth(Boolean(igRes?.requires_oauth && detected.length === 0));

      // Merge any custom already-connected real accounts not duplicated
      const merged = [...detected];
      setMultiAccountsList(merged);
      setMultiSelectedIds(merged.map((a) => String(a.id || a.account_id)));
    } catch {
      setMultiAccountsList([]);
      setMultiRequiresOAuth(true);
    } finally {
      setMultiLoading(false);
    }
  };

  // Start direct Meta OAuth login from inside Multi-Account modal
  const handleMetaAuthFromMulti = async () => {
    const res = await startConnectFlow('instagram', { is_linked_to_page: true, account_type: 'business' });
    if (res?.success && res.data?.auth_url) {
      try {
        sessionStorage.setItem('socialsync_oauth_platform', 'instagram');
      } catch { }
      window.location.href = res.data.auth_url;
    } else {
      showToast(res?.error || 'Could not generate Meta OAuth URL.', 'error');
    }
  };

  // Handle URL query parameters (e.g. Meta redirect return: ?session=...&step=select)
  useEffect(() => {
    const session = searchParams.get('session');
    const step = searchParams.get('step');
    const platform = searchParams.get('platform') || 'instagram';

    if (searchParams.get('connect_multi') === 'true') {
      navigate('/social-accounts', { replace: true });
      openMultiAccountModal();
    } else if (session && step === 'select') {
      setWizardPlatform(platform);
      setWizardSessionId(session);
      setWizardStep(3);
      setWizardOpen(true);
      loadAvailableForSession(session, platform);
      navigate('/social-accounts', { replace: true });
    } else if (searchParams.get('connect') === 'instagram') {
      openConnectChannelModal('instagram');
      navigate('/social-accounts', { replace: true });
    } else if (searchParams.get('connect') === 'facebook') {
      openConnectChannelModal('facebook');
      navigate('/social-accounts', { replace: true });
    }
  }, [searchParams, navigate]);

  // Toggle account in Multi-Account modal
  const handleToggleMultiSelect = (id) => {
    setMultiSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  // Toggle select all in Multi-Account modal
  const handleToggleSelectAllMulti = () => {
    if (multiSelectedIds.length === multiAccountsList.length) {
      setMultiSelectedIds([]);
    } else {
      setMultiSelectedIds(multiAccountsList.map((a) => String(a.id || a.account_id)));
    }
  };

  // Fetch genuine Instagram account(s) live via Meta Graph API business_discovery
  const handleAddCustomHandle = async (e) => {
    if (e) e.preventDefault();
    if (!customHandlesInput.trim()) return;
    setLookupError('');
    setIsLookingUpHandle(true);
    const res = await lookupInstagramLive(customHandlesInput.trim());
    setIsLookingUpHandle(false);

    if (res?.success && res.data?.accounts?.length > 0) {
      const fetched = res.data.accounts;
      setMultiAccountsList((prev) => {
        const existingIds = new Set(prev.map((x) => String(x.id || x.account_id)));
        const additions = fetched.filter((f) => !existingIds.has(String(f.id || f.account_id)));
        return [...prev, ...additions];
      });
      setMultiSelectedIds((prev) => {
        const s = new Set(prev);
        fetched.forEach((f) => s.add(String(f.id || f.account_id)));
        return Array.from(s);
      });
      setMultiRequiresOAuth(false);
      setCustomHandlesInput('');
      showToast(`Found ${fetched.length} authentic Instagram profile(s) from Meta!`, 'success');
      if (res.data.errors?.length > 0) {
        setLookupError(res.data.errors.join(' | '));
      }
    } else {
      setLookupError(res?.error || 'Could not find that Instagram account.');
      if (res?.requires_oauth) {
        setMultiRequiresOAuth(true);
      }
    }
  };

  // Connect all selected real accounts in Multi-Account modal
  const handleConnectSelectedMulti = async () => {
    const selectedObjs = multiAccountsList.filter((a) =>
      multiSelectedIds.includes(String(a.id || a.account_id))
    );
    if (selectedObjs.length === 0) {
      showToast('Please select at least one account to connect.', 'warning');
      return;
    }

    setIsBulkConnecting(true);
    const res = await connectBulkAccounts(selectedObjs);
    setIsBulkConnecting(false);

    if (res?.success) {
      setLastConnectedList(res.data?.connected_accounts || selectedObjs);
      setBulkSuccessModal(true);
      await fetchAccounts();
    }
  };

  // Handle OAuth code return from Meta redirect (guarded strictly to run once per code)
  useEffect(() => {
    const code = searchParams.get('code');
    const state = searchParams.get('state');
    const error = searchParams.get('error');
    const errorDesc = searchParams.get('error_description');

    if (error) {
      showToast(errorDesc || 'Meta OAuth authorization was declined or cancelled.', 'error');
      navigate('/social-accounts', { replace: true });
      return;
    }

    if (code && processedCodeRef.current !== code) {
      processedCodeRef.current = code;
      (async () => {
        setIsWizardLoading(true);
        setActionError(null);
        const res = await handleCallback(code, state, { previewOnly: false });
        setIsWizardLoading(false);
        if (res?.pendingConfirmation) {
          navigate('/social-accounts', { replace: true });
        } else if (res.success) {
          navigate('/social-accounts', { replace: true });
        } else if (res?.no_accounts_found) {
          setWizardError(res.error);
          setWizardBlockedHelp(res.help_text);
          setWizardPlatform('instagram');
          setWizardStep(1);
          setWizardOpen(true);
          navigate('/social-accounts', { replace: true });
        } else {
          if (res?.error) setActionError({ message: res.error });
          navigate('/social-accounts', { replace: true });
        }
      })();
    }
  }, [searchParams, handleCallback, navigate, showToast]);

  // Load available accounts for Step 3
  const loadAvailableForSession = async (sessionId, platform) => {
    setIsWizardLoading(true);
    setWizardError(null);
    try {
      const res = await fetchAvailableAccounts(sessionId, platform);
      if (res.success && res.data?.accounts) {
        setAvailableAccounts(res.data.accounts);
        // Pre-select not-yet-connected accounts by default
        const defaultSelected = res.data.accounts
          .filter((a) => !a.already_connected)
          .map((a) => a.id);
        setSelectedAccountIds(
          defaultSelected.length > 0 ? defaultSelected : [res.data.accounts[0]?.id].filter(Boolean)
        );
      } else {
        setAvailableAccounts([]);
        setWizardError('No Meta accounts or pages were found. Make sure your account has admin access.');
      }
    } catch {
      setWizardError('Could not load your accounts from Meta. Please try again.');
    } finally {
      setIsWizardLoading(false);
    }
  };

  // Direct connect by Instagram handle (fallback when Meta Graph returns 0 accounts due to unlinked FB page)
  const handleDirectConnect = async (e) => {
    if (e) e.preventDefault();
    if (!directHandle.trim()) {
      showToast('Please enter an Instagram username.', 'warning');
      return;
    }
    setIsDirectConnecting(true);
    const raw = directHandle.trim();
    if (raw.includes(',') || raw.includes(' ')) {
      const handles = raw.split(/[\s,]+/).map((h) => h.trim().replace(/^@/, '')).filter(Boolean);
      const res = await connectBulkAccounts([], handles);
      setIsDirectConnecting(false);
      if (res?.success) {
        setWizardOpen(false);
        setDirectHandle('');
        setWizardError(null);
        setWizardBlockedHelp(null);
        await fetchAccounts();
      }
    } else {
      const clean = raw.replace('@', '');
      const res = await verifyAndConnectInstagram({
        username: clean,
        is_business_or_creator: true,
        is_linked_to_page: true,
      });
      setIsDirectConnecting(false);
      if (res?.success) {
        setWizardOpen(false);
        setDirectHandle('');
        setWizardError(null);
        setWizardBlockedHelp(null);
        await fetchAccounts();
      }
    }
  };

  // Step 1 -> Step 2 submission
  const handleStep1Submit = async (e) => {
    e.preventDefault();
    setWizardError(null);
    setWizardBlockedHelp(null);

    // Front-end sanity checks
    if (wizardPlatform === 'instagram') {
      if (igIsLinkedToPage === 'no') {
        setWizardError('Instagram account must be linked to a Facebook Page.');
        setWizardBlockedHelp(
          'Meta OAuth requires an associated Facebook Page to manage your Instagram professional profile. In Instagram app: Edit Profile -> Public Business Information -> Page -> Connect or Create a Facebook Page.'
        );
        return;
      }
    } else {
      if (fbAccountType === 'profile') {
        setWizardError('Personal Facebook profiles are not supported.');
        setWizardBlockedHelp(
          'Meta only allows posting, scheduling and insights on Facebook Pages.'
        );
        return;
      }
    }

    setIsWizardLoading(true);
    const answers =
      wizardPlatform === 'instagram'
        ? { account_type: igAccountType, is_linked_to_page: igIsLinkedToPage === 'yes', use_for: igUseFor }
        : { account_type: fbAccountType, use_for: fbUseFor };

    const res = await startConnectFlow(wizardPlatform, answers);
    setIsWizardLoading(false);

    if (res.success) {
      setWizardSessionId(res.data.session_id);
      setWizardAuthUrl(res.data.auth_url || '');
      setWizardMode(res.data.mode || 'simulated');
      setWizardStep(2);
    } else {
      setWizardError(res.error || 'Failed to start connection.');
      setWizardBlockedHelp(res.help_text);
    }
  };

  // Step 2 -> Step 3
  // In live mode (META_APP_ID is set), redirect to Meta OAuth.
  // In simulated mode, skip the redirect and go straight to Step 3.
  const handleAuthorize = () => {
    try {
      sessionStorage.setItem('socialsync_oauth_platform', wizardPlatform);
    } catch { }
    if (metaConfigured && wizardAuthUrl && wizardMode === 'live') {
      window.location.href = wizardAuthUrl;
    } else {
      setWizardStep(3);
      loadAvailableForSession(wizardSessionId, wizardPlatform);
    }
  };

  // Toggle account selection in Step 3
  const handleToggleSelectAccount = (id) => {
    setSelectedAccountIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleToggleAllAvailable = () => {
    if (selectedAccountIds.length === availableAccounts.length) {
      setSelectedAccountIds([]);
    } else {
      setSelectedAccountIds(availableAccounts.map((a) => a.id));
    }
  };

  // Step 3 -> Step 4 (Confirm selected accounts)
  const handleConfirmSelected = async () => {
    const toConnect = availableAccounts.filter((a) => selectedAccountIds.includes(a.id));
    if (toConnect.length === 0) {
      showToast('Please select at least one account to connect.', 'info');
      return;
    }

    setConnectingInWizard(true);
    const res = await confirmConnectAccounts(wizardSessionId, toConnect);
    setConnectingInWizard(false);

    if (res.success) {
      setNewlyConnected(res.data?.connected_accounts || toConnect);
      setWizardStep(4);
    } else {
      setWizardError(res.error || 'Failed to connect selected accounts.');
    }
  };

  // Sync account handler
  const handleSync = async (id) => {
    setSyncingId(id);
    setActionError(null);
    const res = await syncAccount(id);
    setSyncingId(null);
    if (!res?.success && res?.error) {
      setActionError({ message: res.error });
    }
  };

  // Reconnect account handler
  const handleReconnect = async (id) => {
    setReconnectingId(id);
    setActionError(null);
    const res = await refreshToken(id);
    setReconnectingId(null);
    if (!res?.success) {
      setActionError({
        message: res?.error || 'Could not refresh OAuth token.',
        oauthUrl: res?.oauthUrl || '',
      });
    }
  };

  // Disconnect handler with confirmation
  const handleDisconnect = async (id, name) => {
    if (
      window.confirm(
        `Are you sure you want to disconnect ${name}? Other accounts will remain completely active and unaffected.`
      )
    ) {
      setDisconnectingId(id);
      setActionError(null);
      const res = await disconnectAccount(id);
      setDisconnectingId(null);
      if (!res?.success && res?.error) {
        setActionError({ message: res.error });
      }
    }
  };

  // Disconnect all accounts handler with confirmation
  const handleDisconnectAll = async () => {
    if (
      window.confirm(
        'Are you sure you want to remove all connected accounts? This will clear all channels.'
      )
    ) {
      setIsRemovingAll(true);
      setActionError(null);
      const res = await disconnectAllAccounts();
      setIsRemovingAll(false);
      if (!res?.success && res?.error) {
        setActionError({ message: res.error });
      }
    }
  };

  // Deduplicate all saved accounts by platform + account_id/username
  const uniqueAccounts = Array.from(
    new Map(
      accounts.map((a) => [
        `${a.platform}:${(a.account_id || a.name || a.username || '').toLowerCase()}`,
        a,
      ])
    ).values()
  );

  // Real token-expiry warnings derived strictly from PostgreSQL token_expires_at / status
  const expiringOrExpiredAccounts = uniqueAccounts.filter(
    (a) =>
      a.publishing_mode !== 'notification' &&
      (a.is_token_expired ||
        a.is_token_expiring_soon ||
        (a.status || '').toLowerCase().includes('expir') ||
        (a.tokenDaysLeft !== null && a.tokenDaysLeft !== undefined && a.tokenDaysLeft <= 7))
  );

  // Dynamic counts calculated from real saved accounts
  const instagramCount = uniqueAccounts.filter((a) => a.platform === 'instagram').length;
  const facebookCount = uniqueAccounts.filter((a) => a.platform === 'facebook').length;
  const totalCount = uniqueAccounts.length;

  return (
    <div className="flex flex-col w-full space-y-space-lg">
      {/* ========================================================================= */}
      {/* 1. HEADER                                                                 */}
      {/* ========================================================================= */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl sm:text-[28px] font-bold tracking-tight text-on-surface">Manage All Accounts</h1>
          <div className="mt-1.5 flex items-center gap-2 flex-wrap text-sm text-on-surface-variant">
            <span>
              {totalCount} connected
              {totalCount > 0 && (
                <span className="text-outline"> · {instagramCount} Instagram · {facebookCount} Facebook</span>
              )}
            </span>
            <span className="hidden sm:inline text-outline-variant">|</span>
            <button
              type="button"
              onClick={() => setShowSetupGuide(!showSetupGuide)}
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-semibold cursor-pointer ${
                metaConfigured ? 'bg-emerald-500/10 text-emerald-700' : 'bg-amber-500/12 text-amber-800'
              }`}
              title={metaConfigured ? 'Connected to your Meta app' : 'Add META_APP_ID & META_APP_SECRET in backend/.env to connect real accounts'}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${metaConfigured ? 'bg-emerald-500' : 'bg-amber-500'}`} />
              {metaConfigured ? 'Meta connected' : 'Demo mode'}
            </button>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => openCreatePostModal()}
            className="inline-flex items-center gap-1.5 h-10 px-4 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-on-surface text-sm font-semibold hover:bg-surface-container transition-colors cursor-pointer"
          >
            <span className="material-symbols-outlined text-[18px]">edit_square</span>
            Create post
          </button>
          <button
            type="button"
            onClick={() => openConnectChannelModal(null)}
            className="inline-flex items-center gap-1.5 h-10 px-4 rounded-lg bg-primary text-on-primary text-sm font-semibold shadow-sm hover:opacity-95 transition-opacity cursor-pointer"
          >
            <span className="material-symbols-outlined text-[18px]">add</span>
            Connect channel
          </button>
          <div className="relative">
            <button
              type="button"
              onClick={() => setHeaderMenuOpen((v) => !v)}
              className="inline-flex items-center justify-center w-10 h-10 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-on-surface-variant hover:bg-surface-container cursor-pointer"
              aria-label="More actions"
            >
              <span className="material-symbols-outlined text-[20px]">more_horiz</span>
            </button>
            {headerMenuOpen && (
              <>
                <div className="fixed inset-0 z-30" onClick={() => setHeaderMenuOpen(false)} />
                <div className="absolute right-0 mt-2 w-60 z-40 rounded-xl border border-outline-variant/40 bg-surface-container-lowest shadow-lg py-1.5">
                  <button
                    type="button"
                    onClick={() => { setHeaderMenuOpen(false); openMultiAccountModal(); }}
                    className="w-full flex items-center gap-2.5 px-3.5 py-2 text-sm text-on-surface hover:bg-surface-container cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[18px] text-on-surface-variant">switch_account</span>
                    Connect multiple accounts
                  </button>
                  <button
                    type="button"
                    onClick={() => { setHeaderMenuOpen(false); setShowSetupGuide(true); }}
                    className="w-full flex items-center gap-2.5 px-3.5 py-2 text-sm text-on-surface hover:bg-surface-container cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[18px] text-on-surface-variant">menu_book</span>
                    Meta setup guide
                  </button>
                  {uniqueAccounts.length > 0 && (
                    <>
                      <div className="my-1.5 border-t border-outline-variant/30" />
                      <button
                        type="button"
                        disabled={isRemovingAll}
                        onClick={() => { setHeaderMenuOpen(false); handleDisconnectAll(); }}
                        className="w-full flex items-center gap-2.5 px-3.5 py-2 text-sm text-error hover:bg-error-container/30 cursor-pointer disabled:opacity-50"
                      >
                        <span className="material-symbols-outlined text-[18px]">delete_sweep</span>
                        {isRemovingAll ? 'Removing…' : 'Disconnect all channels'}
                      </button>
                    </>
                  )}
                </div>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Platform filter */}
      {uniqueAccounts.length > 0 && (
        <div className="flex items-center gap-1.5 border-b border-outline-variant/30">
          {[
            { id: 'all', label: 'All channels', count: uniqueAccounts.length },
            { id: 'instagram', label: 'Instagram', count: instagramCount },
            { id: 'facebook', label: 'Facebook', count: facebookCount },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => { setPlatformFilter(tab.id); if (activeHubTab !== 'accounts') switchHubTab('accounts'); }}
              className={`relative -mb-px inline-flex items-center gap-2 px-3 py-2.5 text-sm font-semibold border-b-2 transition-colors cursor-pointer ${
                platformFilter === tab.id
                  ? 'border-primary text-primary'
                  : 'border-transparent text-on-surface-variant hover:text-on-surface'
              }`}
            >
              {tab.id !== 'all' && <ChannelBrandIcon platform={tab.id} size={16} rounded="rounded" />}
              {tab.label}
              <span className={`px-1.5 rounded-md text-[11px] ${platformFilter === tab.id ? 'bg-primary/10' : 'bg-surface-container'}`}>
                {tab.count}
              </span>
            </button>
          ))}
        </div>
      )}

      {(accountsError || actionError) && (
        <div className="px-4 py-3 rounded-xl bg-error-container/35 border border-error/30 text-error text-xs flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="material-symbols-outlined text-[18px]">error</span>
            <span className="font-semibold">{actionError?.message || accountsError}</span>
          </div>
          {actionError?.oauthUrl && (
            <a
              href={actionError.oauthUrl}
              className="px-3 py-1.5 rounded-lg bg-error text-white font-bold hover:opacity-90 transition-opacity"
            >
              Re-authorize with Meta →
            </a>
          )}
        </div>
      )}

      {expiringOrExpiredAccounts.length > 0 && (
        <div className="p-4 rounded-xl bg-amber-500/12 border border-amber-500/35 space-y-2.5">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-2 text-amber-950 font-bold text-sm">
              <span className="material-symbols-outlined text-amber-700 text-[20px]">warning</span>
              <span>
                Token Expiry Warning ({expiringOrExpiredAccounts.length} channel{expiringOrExpiredAccounts.length === 1 ? '' : 's'} need attention)
              </span>
            </div>
          </div>
          <div className="space-y-1.5">
            {expiringOrExpiredAccounts.map((expAcc) => {
              const isBusy = reconnectingId === expAcc.id;
              return (
                <div
                  key={`warn-${expAcc.id}`}
                  className="flex items-center justify-between gap-3 px-3 py-2 rounded-lg bg-surface-container-lowest/90 border border-outline-variant/30 text-xs"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <ChannelBrandIcon platform={expAcc.platform} size={20} rounded="rounded-md" />
                    <span className="font-bold text-on-surface truncate">{expAcc.name || expAcc.username}</span>
                    <span className="text-on-surface-variant truncate">
                      — {expAcc.is_token_expired || (expAcc.status || '').toLowerCase() === 'expired'
                        ? 'Token expired. Reconnect required.'
                        : `Expires in ${expAcc.tokenDaysLeft ?? 0} day(s).`}
                    </span>
                  </div>
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => handleReconnect(expAcc.id)}
                    className="px-3 py-1 rounded-lg bg-primary text-on-primary font-bold hover:opacity-95 cursor-pointer disabled:opacity-50 inline-flex items-center gap-1 flex-shrink-0"
                  >
                    <span className={`material-symbols-outlined text-[14px] ${isBusy ? 'animate-spin' : ''}`}>
                      {isBusy ? 'progress_activity' : 'refresh'}
                    </span>
                    <span>{isBusy ? 'Reconnecting...' : 'Reconnect'}</span>
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Expandable Meta Setup Guide */}
      {showSetupGuide && (
        <div className="p-5 rounded-xl bg-surface-container-lowest border border-outline-variant/30 space-y-4 shadow-sm animate-in fade-in duration-150">
          <h3 className="font-headline-sm text-headline-sm font-bold text-on-surface flex items-center gap-2">
            <span className="material-symbols-outlined text-primary text-[20px]">settings_suggest</span>
            <span>Meta App Configuration Steps</span>
          </h3>
          <ol className="list-decimal list-inside space-y-2 text-body-sm text-on-surface-variant leading-relaxed">
            <li>
              Go to{' '}
              <a
                href="https://developers.facebook.com/apps"
                target="_blank"
                rel="noreferrer"
                className="text-primary underline font-medium"
              >
                Meta for Developers
              </a>{' '}
              and click <strong>Create App</strong> &rarr; Select <strong>Business</strong> type.
            </li>
            <li>
              Add the <strong>Facebook Login for Business</strong> and <strong>Instagram Graph API</strong> products to your app.
            </li>
            <li>
              Under <strong>Facebook Login &rarr; Settings</strong>, add Valid OAuth Redirect URIs:{' '}
              <code className="px-2 py-0.5 rounded bg-surface-container text-primary font-mono text-[12px]">
                http://localhost:5173/social-accounts
              </code>
            </li>
            <li>
              Navigate to <strong>App Settings &rarr; Basic</strong> to copy your <strong>App ID</strong> and <strong>App Secret</strong>.
            </li>
            <li>
              Paste them into <code className="px-1.5 py-0.5 rounded bg-surface-container font-mono text-[12px]">backend/.env</code>:
              <pre className="mt-2 p-3 rounded-lg bg-surface-container-highest text-on-surface font-mono text-[12px] overflow-x-auto">
                {`META_APP_ID=your_meta_app_id
META_APP_SECRET=your_meta_app_secret
META_REDIRECT_URI=http://localhost:5173/social-accounts`}
              </pre>
            </li>
          </ol>
        </div>
      )}

      {/* ========================================================================= */}
      {/* 3. CONNECT CHANNELS PAGE VIEW OR CONNECTED ACCOUNT CARDS                  */}
      {/* ========================================================================= */}
      {activeHubTab === 'connect' ? (
        <div className="space-y-5">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {ENABLED_CHANNELS.map((ch) => {
              const connectedForPlatform = uniqueAccounts.filter((a) => a.platform === ch.id);
              return (
                <div
                  key={ch.id}
                  onClick={() => openConnectChannelModal(ch.id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => e.key === 'Enter' && openConnectChannelModal(ch.id)}
                  className="group rounded-2xl border border-outline-variant/35 bg-surface-container-lowest hover:border-primary/50 hover:shadow-md p-6 transition-all cursor-pointer flex flex-col justify-between space-y-4"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <ChannelBrandIcon platform={ch.id} size={44} rounded="rounded-xl" />
                      <div>
                        <h3 className="font-headline-sm text-base font-bold text-on-surface group-hover:text-primary transition-colors">
                          {ch.name}
                        </h3>
                        <p className="text-xs text-on-surface-variant">{ch.subtitle}</p>
                      </div>
                    </div>
                    {connectedForPlatform.length > 0 && (
                      <div className="flex flex-col items-end gap-1">
                        <span className="px-2 py-0.5 rounded-full bg-emerald-500/12 text-emerald-700 text-[11px] font-bold">
                          {connectedForPlatform.length} connected
                        </span>
                        {connectedForPlatform.some((a) => a.is_token_expired || a.is_token_expiring_soon) && (
                          <span className="px-2 py-0.5 rounded-full bg-error-container/60 text-error text-[10px] font-bold">
                            Token action needed
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                  <p className="text-xs text-on-surface-variant leading-relaxed">
                    {ch.infoTooltip}
                  </p>
                  <div className="pt-2 border-t border-outline-variant/20 flex items-center justify-between">
                    <span className="text-[11px] font-semibold text-outline">
                      {ch.supportsAutoPublish ? 'Auto-Publish via Meta OAuth' : 'Queue & Reminder Mode'}
                    </span>
                    <span className="inline-flex items-center gap-1 text-xs font-bold text-primary">
                      <span>Connect</span>
                      <span className="material-symbols-outlined text-[15px]">arrow_forward</span>
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="bg-surface-container-lowest rounded-2xl border border-outline-variant/30 p-5 space-y-4 animate-pulse min-h-[220px]"
            >
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 rounded-full bg-surface-container-low" />
                <div className="space-y-1.5 flex-1">
                  <div className="h-4 bg-surface-container-low rounded w-1/2" />
                  <div className="h-3 bg-surface-container-low rounded w-1/3" />
                </div>
              </div>
              <div className="h-10 bg-surface-container-low rounded-xl" />
              <div className="h-8 bg-surface-container-low rounded-lg w-2/3" />
            </div>
          ))}
        </div>
      ) : uniqueAccounts.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-outline-variant/50 bg-surface-container-lowest p-10 text-center space-y-4">
          <div className="w-12 h-12 mx-auto rounded-2xl bg-primary/12 text-primary flex items-center justify-center">
            <span className="material-symbols-outlined text-[24px]">manage_accounts</span>
          </div>
          <div className="max-w-md mx-auto space-y-1">
            <h2 className="font-headline-md text-lg font-bold text-on-surface">
              No channels connected yet
            </h2>
            <p className="text-xs text-on-surface-variant">
              Connect your Instagram accounts and Facebook Pages to schedule posts, reply to comments and track insights in one place.
            </p>
          </div>
          <div className="flex items-center justify-center gap-2.5 flex-wrap pt-1">
            <button
              type="button"
              onClick={() => openConnectChannelModal(null)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary-container hover:bg-primary text-on-primary text-xs font-bold shadow-xs cursor-pointer"
            >
              <span className="material-symbols-outlined text-[17px]">add_circle</span>
              <span>Connect a Channel</span>
            </button>
            <button
              type="button"
              onClick={openMultiAccountModal}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-outline-variant/45 bg-surface-container-low hover:bg-surface-container text-xs font-bold text-on-surface cursor-pointer"
            >
              <span className="material-symbols-outlined text-[17px] text-primary">switch_account</span>
              <span>Connect Multiple</span>
            </button>
          </div>
        </div>
      ) : (
        /* Account cards */
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {uniqueAccounts
            .filter((a) => platformFilter === 'all' || a.platform === platformFilter)
            .map((acc) => {
            const channelCfg = getChannelConfig(acc.platform);
            const isSyncing = syncingId === acc.id;
            const isReconnecting = reconnectingId === acc.id;
            const isDisconnecting = disconnectingId === acc.id;
            const isReminderMode = acc.publishing_mode === 'notification';
            const statusLabel = acc.status || (isReminderMode ? 'Reminder Mode' : 'Active');
            const isExpired = Boolean(acc.is_token_expired || statusLabel.toLowerCase() === 'expired');
            const isExpiringSoon = Boolean(acc.is_token_expiring_soon || statusLabel.toLowerCase().includes('expiring'));
            const daysLeft = acc.tokenDaysLeft;
            const avatarSrc = acc.avatar || acc.profile_picture_url || '';
            const isVerified = Boolean(acc.is_verified);
            const displayName = acc.name || acc.username;
            const followers = Number(acc.followers_count || 0);
            const fmt = (n) => (n >= 1000000 ? `${(n / 1000000).toFixed(1)}M` : n >= 1000 ? `${(n / 1000).toFixed(1)}K` : `${n}`);
            const tierLabel = acc.platform === 'facebook'
              ? 'Facebook Page'
              : `Instagram ${acc.account_tier ? acc.account_tier.charAt(0).toUpperCase() + acc.account_tier.slice(1) : 'Business'}`;
            const status = isExpired
              ? { label: 'Reconnect needed', cls: 'bg-error-container/60 text-error', dot: 'bg-error' }
              : isExpiringSoon
                ? { label: 'Expiring soon', cls: 'bg-amber-500/12 text-amber-800', dot: 'bg-amber-500' }
                : isReminderMode
                  ? { label: 'Reminder mode', cls: 'bg-amber-500/12 text-amber-800', dot: 'bg-amber-500' }
                  : { label: 'Connected', cls: 'bg-emerald-500/10 text-emerald-700', dot: 'bg-emerald-500' };

            return (
              <div
                key={acc.id}
                className="group bg-surface-container-lowest rounded-2xl border border-outline-variant/35 hover:border-outline-variant/70 hover:shadow-md transition-all flex flex-col overflow-hidden"
              >
                {/* Brand accent */}
                <div className="h-1 w-full" style={{ background: channelCfg.gradient }} />

                <div className="p-5 flex flex-col gap-4 flex-1">
                  {/* Identity */}
                  <div className="flex items-start gap-3.5">
                    <div className="relative flex-shrink-0">
                      {avatarSrc ? (
                        <img
                          alt={displayName}
                          referrerPolicy="no-referrer"
                          className="w-14 h-14 rounded-full object-cover bg-surface-container ring-1 ring-outline-variant/40"
                          src={avatarSrc}
                          onError={(e) => { e.currentTarget.style.display = 'none'; }}
                        />
                      ) : (
                        <div className="w-14 h-14 rounded-full bg-surface-container flex items-center justify-center text-lg font-bold text-on-surface-variant ring-1 ring-outline-variant/40">
                          {(displayName || '?').replace('@', '').charAt(0).toUpperCase()}
                        </div>
                      )}
                      <div className="absolute -bottom-0.5 -right-0.5 rounded-full ring-2 ring-surface-container-lowest">
                        <ChannelBrandIcon platform={acc.platform} size={20} rounded="rounded-full" />
                      </div>
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => navigate(`/accounts/${acc.id}`)}
                          className="text-[15px] font-bold text-on-surface truncate hover:text-primary hover:underline cursor-pointer text-left"
                          title="Open account details"
                        >
                          {displayName}
                        </button>
                        {isVerified && (
                          <span className="material-symbols-outlined text-[#1877F2] text-[16px]" style={{ fontVariationSettings: "'FILL' 1" }} title="Verified">
                            verified
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-on-surface-variant truncate mt-0.5">
                        {tierLabel}
                        {acc.display_name && acc.display_name !== displayName ? ` · ${acc.display_name}` : ''}
                      </p>
                      <span className={`mt-2 inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-semibold ${status.cls}`}>
                        <span className={`w-1.5 h-1.5 rounded-full ${status.dot}`} />
                        {status.label}
                      </span>
                    </div>
                  </div>

                  {/* Stats */}
                  <div className="grid grid-cols-3 rounded-xl bg-surface-container-low/70 border border-outline-variant/25 divide-x divide-outline-variant/25">
                    {[
                      { label: 'Followers', value: fmt(followers) },
                      { label: 'Posts', value: fmt(Number(acc.posts_count || acc.media_count || 0)) },
                      { label: 'Queued', value: acc.queued_count || 0 },
                    ].map((st) => (
                      <div key={st.label} className="py-2.5 text-center">
                        <p className="text-base font-bold text-on-surface leading-tight">{st.value}</p>
                        <p className="text-[11px] text-on-surface-variant mt-0.5">{st.label}</p>
                      </div>
                    ))}
                  </div>

                  {/* Details */}
                  <div className="space-y-1.5 text-xs">
                    {acc.linked_page_name && (
                      <div className="flex items-center gap-1.5 text-on-surface-variant">
                        <span className="material-symbols-outlined text-[15px]">link</span>
                        <span className="truncate">Linked to <span className="font-semibold text-on-surface">{acc.linked_page_name}</span></span>
                      </div>
                    )}
                    {acc.category && (
                      <div className="flex items-center gap-1.5 text-on-surface-variant">
                        <span className="material-symbols-outlined text-[15px]">sell</span>
                        <span className="truncate">{acc.category}</span>
                      </div>
                    )}
                    {!isReminderMode && (
                      <div className="flex items-center gap-1.5 text-on-surface-variant">
                        <span className="material-symbols-outlined text-[15px]">key</span>
                        <span className={isExpired || (daysLeft !== null && daysLeft !== undefined && daysLeft <= 7) ? 'text-error font-semibold' : ''}>
                          {isExpired
                            ? 'Access expired — reconnect to keep publishing'
                            : daysLeft !== null && daysLeft !== undefined
                              ? daysLeft > 365 ? 'Access never expires' : `Access valid for ${daysLeft} days`
                              : 'Access active'}
                        </span>
                      </div>
                    )}
                    {acc.token_warning && <p className="text-[11px] font-medium text-error">{acc.token_warning}</p>}
                  </div>
                </div>

                {/* Actions */}
                <div className="px-5 py-3 border-t border-outline-variant/25 bg-surface-container-low/40 flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => { setSelectedAccount(acc); navigate('/create-post', { state: { prefillAccountId: acc.id } }); }}
                    className="flex-1 min-w-0 whitespace-nowrap inline-flex items-center justify-center gap-1.5 h-9 px-2 rounded-lg bg-primary text-on-primary text-sm font-semibold hover:opacity-95 cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[17px]">edit</span>
                    Post
                  </button>
                  <button
                    type="button"
                    onClick={() => navigate(`/accounts/${acc.id}`)}
                    className="whitespace-nowrap inline-flex items-center justify-center gap-1.5 h-9 px-3 rounded-lg border border-outline-variant/50 text-sm font-semibold text-on-surface hover:bg-surface-container-low cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[17px]">insights</span>
                    Details
                  </button>
                  {!isReminderMode && (
                    <>
                      <button
                        type="button"
                        onClick={() => handleSync(acc.id)}
                        disabled={isSyncing}
                        className="inline-flex items-center justify-center w-9 h-9 rounded-lg border border-outline-variant/45 bg-surface-container-lowest text-on-surface-variant hover:text-on-surface hover:bg-surface-container cursor-pointer disabled:opacity-50"
                        title="Sync latest data"
                        aria-label="Sync"
                      >
                        <span className={`material-symbols-outlined text-[18px] ${isSyncing ? 'animate-spin text-primary' : ''}`}>sync</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => handleReconnect(acc.id)}
                        disabled={isReconnecting}
                        className={`inline-flex items-center justify-center w-9 h-9 rounded-lg border cursor-pointer disabled:opacity-50 ${
                          isExpired || isExpiringSoon
                            ? 'border-error/40 text-error bg-error-container/20 hover:bg-error-container/40'
                            : 'border-outline-variant/45 bg-surface-container-lowest text-on-surface-variant hover:text-on-surface hover:bg-surface-container'
                        }`}
                        title="Reconnect"
                        aria-label="Reconnect"
                      >
                        <span className={`material-symbols-outlined text-[18px] ${isReconnecting ? 'animate-spin' : ''}`}>
                          {isReconnecting ? 'progress_activity' : 'link'}
                        </span>
                      </button>
                    </>
                  )}
                  <button
                    type="button"
                    disabled={isDisconnecting}
                    onClick={() => handleDisconnect(acc.id, displayName)}
                    className="inline-flex items-center justify-center w-9 h-9 rounded-lg border border-outline-variant/45 bg-surface-container-lowest text-on-surface-variant hover:text-error hover:border-error/40 hover:bg-error-container/20 cursor-pointer disabled:opacity-50"
                    title="Disconnect"
                    aria-label="Disconnect"
                  >
                    <span className={`material-symbols-outlined text-[18px] ${isDisconnecting ? 'animate-spin' : ''}`}>
                      {isDisconnecting ? 'progress_activity' : 'link_off'}
                    </span>
                  </button>
                </div>
              </div>
            );
          })}

          {/* Add channel tile */}
          <button
            type="button"
            onClick={() => openConnectChannelModal(platformFilter === 'all' ? null : platformFilter)}
            className="min-h-[260px] rounded-2xl border-2 border-dashed border-outline-variant/50 hover:border-primary/50 hover:bg-primary/5 text-on-surface-variant hover:text-primary flex flex-col items-center justify-center gap-2 transition-colors cursor-pointer"
          >
            <span className="w-11 h-11 rounded-full bg-surface-container flex items-center justify-center">
              <span className="material-symbols-outlined text-[22px]">add</span>
            </span>
            <span className="text-sm font-semibold">Connect another channel</span>
            <span className="text-xs text-outline">Instagram or Facebook</span>
          </button>
        </div>
      )}

      {/* ========================================================================= */}
      {/* 4-STEP GUIDED MODAL WIZARD: CONNECT INSTAGRAM / CONNECT FACEBOOK         */}
      {/* ========================================================================= */}
      {wizardOpen && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-surface-container-lowest w-full max-w-xl rounded-2xl border border-outline-variant/30 shadow-2xl p-6 space-y-5 animate-in zoom-in-95 duration-150 max-h-[92vh] overflow-y-auto">
            {/* Modal Header */}
            <div className="flex items-center justify-between border-b border-outline-variant/20 pb-3">
              <div className="flex items-center gap-3">
                <div
                  className={`w-10 h-10 rounded-xl flex items-center justify-center text-white font-bold shadow-sm ${wizardPlatform === 'instagram'
                    ? 'bg-gradient-to-tr from-amber-500 via-rose-500 to-purple-600'
                    : 'bg-[#1877F2]'
                    }`}
                >
                  <span className="material-symbols-outlined text-[20px]">
                    {wizardPlatform === 'instagram' ? 'photo_camera' : 'thumb_up'}
                  </span>
                </div>
                <div>
                  <h3 className="font-headline-md text-headline-md text-on-surface font-bold">
                    Connect {wizardPlatform === 'instagram' ? 'Instagram Account' : 'Facebook Page'}
                  </h3>
                  <p className="font-body-sm text-body-sm text-on-surface-variant">
                    Step {wizardStep} of 4:{' '}
                    {wizardStep === 1
                      ? 'Questions'
                      : wizardStep === 2
                        ? 'Authorize'
                        : wizardStep === 3
                          ? 'Select Account'
                          : 'Success'}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={closeWizard}
                className="p-1.5 text-on-surface-variant hover:text-on-surface rounded-lg hover:bg-surface-container transition-colors cursor-pointer"
              >
                <span className="material-symbols-outlined text-[20px]">close</span>
              </button>
            </div>

            {/* Stepper Progress Bar */}
            <div className="grid grid-cols-4 gap-2">
              {[
                { num: 1, label: 'Questions' },
                { num: 2, label: 'Authorize' },
                { num: 3, label: 'Select' },
                { num: 4, label: 'Done' },
              ].map((s) => (
                <div key={s.num} className="space-y-1">
                  <div
                    className={`h-1.5 rounded-full transition-all duration-200 ${wizardStep >= s.num
                      ? wizardPlatform === 'instagram'
                        ? 'bg-gradient-to-r from-amber-500 to-rose-500'
                        : 'bg-[#1877F2]'
                      : 'bg-surface-container'
                      }`}
                  />
                  <p
                    className={`text-[10px] text-center font-medium ${wizardStep === s.num ? 'text-primary font-bold' : 'text-on-surface-variant'
                      }`}
                  >
                    {s.label}
                  </p>
                </div>
              ))}
            </div>

            {/* Error & Blocked Callout */}
            {wizardError && (
              <div className="p-3.5 rounded-xl bg-error-container/40 border border-error/40 text-on-surface space-y-2.5 animate-in fade-in duration-150">
                <div className="flex items-center gap-2 text-error font-semibold text-body-sm">
                  <span className="material-symbols-outlined text-[18px]">error</span>
                  <span>{wizardError}</span>
                </div>
                {wizardBlockedHelp && (
                  <p className="text-caption text-on-surface-variant pl-6 leading-relaxed">
                    {wizardBlockedHelp}
                  </p>
                )}

                {/* Live Handle Verification or Multi-Account Hub */}
                {wizardPlatform === 'instagram' && (
                  <div className="mt-2 pt-2.5 border-t border-error/20 space-y-2.5">
                    <div className="flex items-center justify-between flex-wrap gap-2">
                      <p className="font-caption text-caption text-on-surface-variant font-medium">
                        Find accounts by username:
                      </p>
                      <button
                        type="button"
                        onClick={() => {
                          setWizardOpen(false);
                          openMultiAccountModal();
                        }}
                        className="text-caption text-primary font-bold hover:underline cursor-pointer"
                      >
                        Open Multi-Account Hub &rarr;
                      </button>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="relative flex-1">
                        <span className="absolute left-3 top-1/2 -translate-y-1/2 text-outline font-semibold text-label-sm">@</span>
                        <input
                          type="text"
                          placeholder="Enter handle(s) e.g. bizentrix, bizentrixtechnologies"
                          value={directHandle}
                          onChange={(e) => setDirectHandle(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') {
                              e.preventDefault();
                              handleDirectConnect();
                            }
                          }}
                          className="w-full pl-7 pr-3 py-1.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-on-surface font-body-sm focus:outline-none focus:border-primary shadow-xs"
                        />
                      </div>
                      <button
                        type="button"
                        disabled={isDirectConnecting}
                        onClick={handleDirectConnect}
                        className="px-4 py-1.5 rounded-lg bg-gradient-to-r from-amber-500 via-rose-500 to-purple-600 text-white font-label-sm text-label-sm font-bold shadow-xs hover:opacity-95 transition-all cursor-pointer disabled:opacity-50 flex items-center gap-1"
                      >
                        {isDirectConnecting ? (
                          <>
                            <div className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                            <span>Verifying...</span>
                          </>
                        ) : (
                          <span>Verify &amp; Connect</span>
                        )}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* ------------------------------------------------------------- */}
            {/* STEP 1: QUESTIONNAIRE                                         */}
            {/* ------------------------------------------------------------- */}
            {wizardStep === 1 && (
              <form onSubmit={handleStep1Submit} className="space-y-5">
                {wizardPlatform === 'instagram' ? (
                  <>
                    {/* Instagram Question 1: Account Type (Business / Creator) */}
                    <div className="space-y-2">
                      <label className="font-label-md text-label-md text-on-surface font-semibold block">
                        1. Account Type: Business or Creator?
                      </label>
                      <div className="grid grid-cols-2 gap-2">
                        {[
                          { id: 'business', label: 'Business', desc: 'Agency, Brand, E-commerce, Retail' },
                          { id: 'creator', label: 'Creator', desc: 'Influencer, Public Figure, Artist' },
                        ].map((t) => (
                          <button
                            key={t.id}
                            type="button"
                            onClick={() => {
                              setIgAccountType(t.id);
                              setWizardError(null);
                              setWizardBlockedHelp(null);
                            }}
                            className={`p-3 rounded-xl border text-left transition-all cursor-pointer ${igAccountType === t.id
                              ? 'border-primary bg-primary/5 ring-1 ring-primary'
                              : 'border-outline-variant/30 hover:bg-surface-container-low'
                              }`}
                          >
                            <p className="font-label-md text-label-md font-bold text-on-surface">{t.label}</p>
                            <p className="font-caption text-[11px] text-on-surface-variant mt-0.5">{t.desc}</p>
                          </button>
                        ))}
                      </div>
                    </div>

                    {/* Instagram Question 2: Linked to Facebook Page? */}
                    <div className="space-y-2">
                      <label className="font-label-md text-label-md text-on-surface font-semibold block">
                        2. Is this Instagram account linked to a Facebook Page?
                      </label>
                      <div className="grid grid-cols-2 gap-2">
                        {[
                          { val: 'yes', label: 'Yes, it is linked', desc: 'Ready for Meta OAuth' },
                          { val: 'no', label: 'No, not linked yet', desc: 'Requires linking first' },
                        ].map((opt) => (
                          <button
                            key={opt.val}
                            type="button"
                            onClick={() => {
                              setIgIsLinkedToPage(opt.val);
                              setWizardError(null);
                              setWizardBlockedHelp(null);
                            }}
                            className={`p-3 rounded-xl border text-left transition-all cursor-pointer ${igIsLinkedToPage === opt.val
                              ? 'border-primary bg-primary/5 ring-1 ring-primary'
                              : 'border-outline-variant/30 hover:bg-surface-container-low'
                              }`}
                          >
                            <p className="font-label-md text-label-md font-bold text-on-surface">{opt.label}</p>
                            <p className="font-caption text-[11px] text-on-surface-variant mt-0.5">{opt.desc}</p>
                          </button>
                        ))}
                      </div>

                      {/* Help text on how to link and disable Next if "No" */}
                      {igIsLinkedToPage === 'no' && (
                        <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-950 text-caption space-y-2">
                          <p className="font-bold text-body-sm flex items-center gap-1.5 text-amber-900">
                            <span className="material-symbols-outlined text-[18px]">help</span>
                            How to link your Instagram account to a Facebook Page:
                          </p>
                          <ol className="list-decimal list-inside space-y-1 pl-1 text-[11px] leading-relaxed">
                            <li>Open the <strong>Instagram mobile app</strong> on your phone.</li>
                            <li>Navigate to your profile and tap <strong>Edit Profile</strong>.</li>
                            <li>Under <strong>Public Business Information</strong>, tap <strong>Page</strong>.</li>
                            <li>Choose an existing Facebook Page you manage, or tap <strong>Create Facebook Page</strong>.</li>
                            <li>Once linked, come back here and select <strong>"Yes, it is linked"</strong> to continue.</li>
                          </ol>
                        </div>
                      )}
                    </div>

                    {/* Instagram Question 3: Use for (Posts / Reels / Both) */}
                    <div className="space-y-2">
                      <label className="font-label-md text-label-md text-on-surface font-semibold block">
                        3. What will you use SocialSync for?
                      </label>
                      <div className="grid grid-cols-3 gap-2">
                        {[
                          { id: 'both', label: 'Both', icon: 'auto_awesome' },
                          { id: 'posts', label: 'Posts Only', icon: 'grid_on' },
                          { id: 'reels', label: 'Reels Only', icon: 'play_circle' },
                        ].map((u) => (
                          <button
                            key={u.id}
                            type="button"
                            onClick={() => setIgUseFor(u.id)}
                            className={`p-2.5 rounded-xl border text-center transition-all cursor-pointer ${igUseFor === u.id
                              ? 'border-primary bg-primary/5 ring-1 ring-primary'
                              : 'border-outline-variant/30 hover:bg-surface-container-low'
                              }`}
                          >
                            <span className="material-symbols-outlined text-[20px] text-primary">{u.icon}</span>
                            <p className="font-label-sm text-label-sm font-bold text-on-surface mt-1">{u.label}</p>
                          </button>
                        ))}
                      </div>
                    </div>
                  </>
                ) : (
                  <>
                    {/* Facebook Question 1: Page or Profile */}
                    <div className="space-y-2">
                      <label className="font-label-md text-label-md text-on-surface font-semibold block">
                        1. Are you connecting a Facebook Page or Profile?
                      </label>
                      <div className="grid grid-cols-2 gap-2">
                        {[
                          { id: 'page', label: 'Facebook Page', desc: 'Business, Brand, Creator, or Public Page' },
                          { id: 'profile', label: 'Personal Profile', desc: 'Personal timeline (Unsupported)' },
                        ].map((t) => (
                          <button
                            key={t.id}
                            type="button"
                            onClick={() => {
                              setFbAccountType(t.id);
                              setWizardError(null);
                              setWizardBlockedHelp(null);
                            }}
                            className={`p-3 rounded-xl border text-left transition-all cursor-pointer ${fbAccountType === t.id
                              ? 'border-primary bg-primary/5 ring-1 ring-primary'
                              : 'border-outline-variant/30 hover:bg-surface-container-low'
                              }`}
                          >
                            <p className="font-label-md text-label-md font-bold text-on-surface">{t.label}</p>
                            <p className="font-caption text-[11px] text-on-surface-variant mt-0.5">{t.desc}</p>
                          </button>
                        ))}
                      </div>

                      {/* Warning that only Pages are supported */}
                      {fbAccountType === 'profile' && (
                        <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-950 text-caption space-y-1.5">
                          <p className="font-bold flex items-center gap-1 text-amber-900">
                            <span className="material-symbols-outlined text-[18px]">warning</span>
                            Personal Facebook Profiles are not supported.
                          </p>
                          <p className="leading-relaxed">
                            Meta only allows automated posting, scheduling and analytics on Facebook Pages. Personal profiles cannot be connected.
                          </p>
                        </div>
                      )}
                    </div>

                    {/* Facebook Question 2: Use for (Posts / Videos / Both) */}
                    <div className="space-y-2">
                      <label className="font-label-md text-label-md text-on-surface font-semibold block">
                        2. What will you use SocialSync for on this Page?
                      </label>
                      <div className="grid grid-cols-3 gap-2">
                        {[
                          { id: 'both', label: 'Both', icon: 'auto_awesome' },
                          { id: 'posts', label: 'Posts Only', icon: 'article' },
                          { id: 'videos', label: 'Videos Only', icon: 'movie' },
                        ].map((u) => (
                          <button
                            key={u.id}
                            type="button"
                            onClick={() => setFbUseFor(u.id)}
                            className={`p-2.5 rounded-xl border text-center transition-all cursor-pointer ${fbUseFor === u.id
                              ? 'border-primary bg-primary/5 ring-1 ring-primary'
                              : 'border-outline-variant/30 hover:bg-surface-container-low'
                              }`}
                          >
                            <span className="material-symbols-outlined text-[20px] text-primary">{u.icon}</span>
                            <p className="font-label-sm text-label-sm font-bold text-on-surface mt-1">{u.label}</p>
                          </button>
                        ))}
                      </div>
                    </div>
                  </>
                )}

                {/* Step 1 Actions */}
                <div className="pt-3 border-t border-outline-variant/20 flex items-center justify-between gap-3">
                  <button
                    type="button"
                    onClick={closeWizard}
                    className="px-4 py-2.5 rounded-xl border border-outline-variant/40 hover:bg-surface-container font-label-md text-label-md font-semibold text-on-surface transition-colors cursor-pointer"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={
                      isWizardLoading ||
                      (wizardPlatform === 'instagram' && igIsLinkedToPage === 'no') ||
                      (wizardPlatform === 'facebook' && fbAccountType === 'profile')
                    }
                    className={`px-5 py-2.5 rounded-xl text-white font-label-md text-label-md font-bold transition-all flex items-center gap-2 cursor-pointer shadow-sm disabled:opacity-50 disabled:cursor-not-allowed ${wizardPlatform === 'instagram'
                      ? 'bg-gradient-to-r from-amber-500 via-rose-500 to-purple-600 hover:opacity-95'
                      : 'bg-[#1877F2] hover:bg-[#166fe5]'
                      }`}
                  >
                    {isWizardLoading ? (
                      <>
                        <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                        <span>Validating...</span>
                      </>
                    ) : (
                      <>
                        <span>Next: Authorize</span>
                        <span className="material-symbols-outlined text-[18px]">arrow_forward</span>
                      </>
                    )}
                  </button>
                </div>
              </form>
            )}

            {/* ------------------------------------------------------------- */}
            {/* STEP 2: AUTHORIZE                                             */}
            {/* ------------------------------------------------------------- */}
            {wizardStep === 2 && (
              <div className="space-y-4">
                <div className="p-4 rounded-xl bg-surface-container-low border border-outline-variant/30 space-y-3">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-lg bg-blue-600 text-white flex items-center justify-center font-bold flex-shrink-0">
                      f
                    </div>
                    <div>
                      <h4 className="font-label-lg text-label-lg font-bold text-on-surface">
                        Meta OAuth 2.0 Authorization
                      </h4>
                      <p className="font-caption text-caption text-on-surface-variant">
                        SocialSync requests the following permissions to publish and retrieve insights:
                      </p>
                    </div>
                  </div>

                  {/* Scopes description */}
                  <div className="space-y-1.5 pt-2 border-t border-outline-variant/20">
                    {(wizardPlatform === 'instagram'
                      ? [
                        { scope: 'instagram_basic', desc: 'Read profile username, ID, and profile picture' },
                        { scope: 'instagram_content_publish', desc: 'Publish feed photos, carousels, and Reels' },
                        { scope: 'instagram_manage_comments', desc: 'Monitor and respond to comments' },
                        { scope: 'instagram_manage_insights', desc: 'Access reach and engagement analytics' },
                        { scope: 'pages_show_list', desc: 'Discover Facebook Pages linked to Instagram accounts' },
                        { scope: 'pages_read_engagement', desc: 'Verify engagement across connected channels' },
                      ]
                      : [
                        { scope: 'pages_show_list', desc: 'Discover Facebook Pages you manage' },
                        { scope: 'pages_manage_posts', desc: 'Publish photo, video, and text posts directly' },
                        { scope: 'pages_read_engagement', desc: 'Read comments, reactions, and interactions' },
                        { scope: 'pages_manage_engagement', desc: 'Reply to comments on behalf of the Page' },
                        { scope: 'read_insights', desc: 'Access Page analytics and engagement metrics' },
                      ]
                    ).map((item) => (
                      <div key={item.scope} className="flex items-start gap-2 text-caption">
                        <span className="text-tertiary font-bold mt-0.5">✓</span>
                        <div>
                          <code className="font-mono text-[11px] font-semibold text-primary">{item.scope}</code>
                          <span className="text-on-surface-variant ml-1.5">— {item.desc}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="p-3 rounded-xl bg-surface-container text-caption text-on-surface-variant flex items-center gap-2">
                  <span className="material-symbols-outlined text-[16px] text-tertiary">lock</span>
                  <span>Tokens are encrypted (AES Fernet) in the database. Passwords are never requested.</span>
                </div>

                {/* Step 2 Actions: Continue with Meta */}
                <div className="pt-3 border-t border-outline-variant/20 flex items-center justify-between gap-3">
                  <button
                    type="button"
                    onClick={() => setWizardStep(1)}
                    className="px-4 py-2.5 rounded-xl border border-outline-variant/40 hover:bg-surface-container font-label-md text-label-md font-semibold text-on-surface transition-colors cursor-pointer"
                  >
                    Back
                  </button>

                  <button
                    type="button"
                    onClick={handleAuthorize}
                    className={`px-5 py-2.5 rounded-xl text-white font-label-md text-label-md font-bold transition-all flex items-center gap-2 cursor-pointer shadow-md ${wizardPlatform === 'instagram'
                      ? 'bg-gradient-to-r from-amber-500 via-rose-500 to-purple-600 hover:opacity-95'
                      : 'bg-[#1877F2] hover:bg-[#166fe5]'
                      }`}
                  >
                    <span className="material-symbols-outlined text-[18px]">verified_user</span>
                    <span>Continue with Meta</span>
                  </button>
                </div>
              </div>
            )}

            {/* ------------------------------------------------------------- */}
            {/* STEP 3: SELECT ACCOUNT(S)                                     */}
            {/* ------------------------------------------------------------- */}
            {wizardStep === 3 && (
              <div className="space-y-4">
                <div className="flex items-center justify-between px-1">
                  <div>
                    <h4 className="font-label-lg text-label-lg font-bold text-on-surface">
                      Select Channels to Connect
                    </h4>
                    <p className="font-caption text-caption text-on-surface-variant">
                      Accounts available via your authenticated Meta profile.
                    </p>
                  </div>
                  {availableAccounts.length > 0 && (
                    <button
                      type="button"
                      onClick={handleToggleAllAvailable}
                      className="font-caption text-caption text-primary font-semibold hover:underline cursor-pointer"
                    >
                      {selectedAccountIds.length === availableAccounts.length ? 'Deselect All' : 'Select All'}
                    </button>
                  )}
                </div>

                {isWizardLoading ? (
                  <div className="py-12 flex flex-col items-center justify-center gap-3">
                    <div className="w-10 h-10 border-3 border-primary border-t-transparent rounded-full animate-spin" />
                    <p className="font-body-sm text-body-sm text-on-surface-variant">
                      Discovering Meta accounts &amp; permissions...
                    </p>
                  </div>
                ) : availableAccounts.length === 0 ? (
                  <div className="p-8 text-center space-y-3 rounded-xl bg-surface-container-low border border-dashed border-outline-variant/40">
                    <span className="material-symbols-outlined text-[36px] text-outline">search_off</span>
                    <p className="font-body-sm text-body-sm text-on-surface font-semibold">
                      No matching accounts or pages found.
                    </p>
                    <p className="font-caption text-caption text-on-surface-variant max-w-sm mx-auto">
                      Make sure your Meta account has admin access to an Instagram Professional profile or Facebook Page.
                    </p>
                    <button
                      type="button"
                      onClick={() => loadAvailableForSession(wizardSessionId, wizardPlatform)}
                      className="px-3 py-1.5 rounded-lg border border-primary text-primary font-label-sm text-label-sm font-semibold hover:bg-primary/5 cursor-pointer"
                    >
                      Retry Scan
                    </button>
                  </div>
                ) : (
                  <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                    {availableAccounts.map((acc) => {
                      const isSelected = selectedAccountIds.includes(acc.id);
                      const isIG = acc.platform === 'instagram' || wizardPlatform === 'instagram';
                      return (
                        <label
                          key={acc.id}
                          className={`flex items-center justify-between p-3 rounded-xl border cursor-pointer transition-all ${isSelected
                            ? 'border-primary bg-primary/5 ring-1 ring-primary'
                            : 'border-outline-variant/30 hover:bg-surface-container-low'
                            }`}
                        >
                          <div className="flex items-center gap-3 min-w-0">
                            <input
                              type="checkbox"
                              checked={isSelected}
                              onChange={() => handleToggleSelectAccount(acc.id)}
                              className="w-4 h-4 rounded text-primary focus:ring-primary flex-shrink-0 cursor-pointer"
                            />
                            <div className="relative flex-shrink-0">
                              <img
                                src={acc.avatar || acc.profile_picture_url || logo}
                                alt={acc.name || acc.username}
                                referrerPolicy="no-referrer"
                                className="w-10 h-10 rounded-full object-cover ring-1 ring-outline-variant/30 bg-surface-container"
                                onError={(e) => {
                                  e.currentTarget.src = logo;
                                }}
                              />
                              <span
                                className={`absolute -bottom-1 -right-1 w-4 h-4 rounded-full flex items-center justify-center text-[8px] text-white font-bold ring-1 ring-white ${isIG
                                  ? 'bg-gradient-to-tr from-amber-500 via-rose-500 to-purple-600'
                                  : 'bg-[#1877F2]'
                                  }`}
                              >
                                {isIG ? 'IG' : 'FB'}
                              </span>
                            </div>
                            <div className="min-w-0">
                              <div className="flex items-center gap-1.5 flex-wrap">
                                <p className="font-label-md text-label-md text-on-surface font-bold truncate">
                                  {isIG ? (acc.username || acc.name) : (acc.name || acc.username)}
                                </p>
                                <span className="px-1.5 py-0.2 rounded bg-surface-container text-on-surface-variant font-caption text-[10px] font-semibold">
                                  {acc.type}
                                </span>
                              </div>
                              {acc.display_name && acc.display_name !== acc.username && (
                                <p className="font-caption text-[11px] text-on-surface font-medium truncate">
                                  {acc.display_name}
                                </p>
                              )}
                              <p className="font-caption text-caption text-on-surface-variant truncate">
                                {(acc.followers_count || 0).toLocaleString()} followers
                                {acc.posts_count > 0 ? ` • ${acc.posts_count.toLocaleString()} posts` : ''}
                                {acc.linked_page ? ` • Linked: ${acc.linked_page}` : ''}
                              </p>
                            </div>
                          </div>

                          <div className="flex items-center gap-2 flex-shrink-0 ml-2">
                            {acc.already_connected ? (
                              <span className="px-2 py-0.5 rounded-full bg-tertiary-fixed text-on-tertiary-fixed font-caption text-[11px] font-semibold">
                                Connected
                              </span>
                            ) : (
                              <span className="px-2 py-0.5 rounded-full bg-surface-container text-primary font-caption text-[11px] font-semibold">
                                Ready
                              </span>
                            )}
                          </div>
                        </label>
                      );
                    })}
                  </div>
                )}

                {/* Step 3 Actions: Connect Selected */}
                <div className="pt-3 border-t border-outline-variant/20 flex items-center justify-between gap-3">
                  <button
                    type="button"
                    onClick={() => setWizardStep(2)}
                    className="px-4 py-2.5 rounded-xl border border-outline-variant/40 hover:bg-surface-container font-label-md text-label-md font-semibold text-on-surface transition-colors cursor-pointer"
                  >
                    Back
                  </button>

                  <button
                    type="button"
                    disabled={connectingInWizard || selectedAccountIds.length === 0}
                    onClick={handleConfirmSelected}
                    className={`px-5 py-2.5 rounded-xl text-white font-label-md text-label-md font-bold transition-all flex items-center gap-2 cursor-pointer shadow-md disabled:opacity-50 disabled:cursor-not-allowed ${wizardPlatform === 'instagram'
                      ? 'bg-gradient-to-r from-amber-500 via-rose-500 to-purple-600 hover:opacity-95'
                      : 'bg-[#1877F2] hover:bg-[#166fe5]'
                      }`}
                  >
                    {connectingInWizard ? (
                      <>
                        <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                        <span>Connecting Channels...</span>
                      </>
                    ) : (
                      <>
                        <span className="material-symbols-outlined text-[18px]">verified</span>
                        <span>Connect Selected ({selectedAccountIds.length})</span>
                      </>
                    )}
                  </button>
                </div>
              </div>
            )}

            {/* ------------------------------------------------------------- */}
            {/* STEP 4: SUCCESS                                               */}
            {/* ------------------------------------------------------------- */}
            {wizardStep === 4 && (
              <div className="space-y-5 text-center py-4">
                <div className="w-16 h-16 rounded-full bg-tertiary-container/30 text-tertiary flex items-center justify-center mx-auto shadow-inner ring-4 ring-tertiary/20 animate-in zoom-in-75 duration-200">
                  <span className="material-symbols-outlined text-[36px]">check_circle</span>
                </div>

                <div className="space-y-1">
                  <h3 className="font-headline-md text-headline-md font-bold text-on-surface">
                    Successfully Connected!
                  </h3>
                  <p className="font-body-md text-body-md text-on-surface-variant max-w-md mx-auto">
                    Your accounts are connected to SocialSync and ready for publishing, scheduling, and analytics.
                  </p>
                </div>

                {/* Newly connected channels summary */}
                <div className="p-4 rounded-xl bg-surface-container-low border border-outline-variant/30 space-y-2 text-left">
                  <p className="font-label-sm text-label-sm text-outline uppercase tracking-wider font-semibold">
                    Connected Channels:
                  </p>
                  <div className="space-y-2 max-h-40 overflow-y-auto">
                    {newlyConnected.map((acc, idx) => (
                      <div key={idx} className="flex items-center justify-between p-2 rounded-lg bg-surface-container-lowest">
                        <div className="flex items-center gap-2.5">
                          <img
                            src={acc.avatar || acc.profile_picture_url || logo}
                            alt={acc.name || acc.username}
                            referrerPolicy="no-referrer"
                            className="w-8 h-8 rounded-full object-cover bg-surface-container"
                            onError={(e) => { e.currentTarget.src = logo; }}
                          />
                          <div>
                            <p className="font-label-md text-label-md font-bold text-on-surface">
                              {acc.name || acc.username}
                            </p>
                            <p className="font-caption text-caption text-on-surface-variant">
                              {acc.type || (acc.platform === 'instagram' ? 'Instagram' : 'Facebook Page')}
                            </p>
                          </div>
                        </div>
                        <span className="px-2 py-0.5 rounded-full bg-tertiary-fixed text-on-tertiary-fixed font-caption text-[10px] font-bold">
                          ✓ Ready
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Quick actions: Done button closes modal and refreshes cards */}
                <div className="pt-2 flex items-center justify-center gap-3">
                  <button
                    type="button"
                    onClick={closeWizard}
                    className="px-5 py-2.5 rounded-xl border border-outline-variant/40 hover:bg-surface-container font-label-md text-label-md font-semibold text-on-surface transition-colors cursor-pointer"
                  >
                    Done
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      closeWizard();
                      navigate('/create-post');
                    }}
                    className="px-5 py-2.5 rounded-xl bg-primary-container text-on-primary font-label-md text-label-md font-bold hover:bg-primary transition-all flex items-center gap-2 cursor-pointer shadow-sm"
                  >
                    <span className="material-symbols-outlined text-[18px]">edit</span>
                    <span>Create a Post</span>
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ========================================================================= */}
      {/* 5. LIVE MULTI-ACCOUNT CONNECTION MODAL (FROM REAL META GRAPH API)         */}
      {/* ========================================================================= */}
      {multiModalOpen && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-surface-container-lowest w-full max-w-lg rounded-3xl border border-outline-variant/30 shadow-2xl p-6 space-y-5 animate-in zoom-in-95 duration-150 max-h-[92vh] overflow-y-auto">
            {/* Header */}
            <div className="flex items-center justify-between border-b border-outline-variant/20 pb-3">
              <div className="flex items-center gap-3">
                <div className="w-11 h-11 rounded-2xl bg-gradient-to-tr from-amber-500 via-rose-500 to-purple-600 text-white flex items-center justify-center shadow-md">
                  <span className="material-symbols-outlined text-[24px]">switch_account</span>
                </div>
                <div>
                  <h3 className="font-headline-md text-headline-md text-on-surface font-bold">
                    {metaConfigured ? 'Connect your Meta accounts' : 'Connect demo accounts'}
                  </h3>
                  <p className="font-caption text-caption text-on-surface-variant">
                    {metaConfigured ? 'Pick the Instagram accounts and Facebook Pages to add' : 'Demo mode: sample accounts to try every feature (add Meta keys to connect real ones)'}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setMultiModalOpen(false)}
                className="p-1.5 text-on-surface-variant hover:text-on-surface rounded-lg hover:bg-surface-container transition-colors cursor-pointer"
              >
                <span className="material-symbols-outlined text-[20px]">close</span>
              </button>
            </div>

            {bulkSuccessModal ? (
              /* Success View */
              <div className="text-center py-4 space-y-4">
                <div className="w-16 h-16 rounded-full bg-emerald-500/20 text-emerald-600 flex items-center justify-center mx-auto ring-4 ring-emerald-500/10">
                  <span className="material-symbols-outlined text-[36px]">check_circle</span>
                </div>
                <div>
                  <h4 className="font-headline-md text-headline-md font-bold text-on-surface">
                    Accounts connected!
                  </h4>
                  <p className="font-body-sm text-body-sm text-on-surface-variant mt-1">
                    {metaConfigured ? 'Your Meta accounts are connected and synced.' : 'Demo accounts are connected — try posting, scheduling and analytics.'}
                  </p>
                </div>

                <div className="p-3 rounded-2xl bg-surface-container-low border border-outline-variant/30 space-y-2 text-left">
                  <p className="font-caption text-[11px] font-bold text-outline uppercase tracking-wider px-1">
                    Connected Accounts ({lastConnectedList.length}):
                  </p>
                  <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                    {lastConnectedList.map((acc, i) => (
                      <div key={i} className="flex items-center justify-between p-2 rounded-xl bg-surface-container-lowest border border-outline-variant/15">
                        <div className="flex items-center gap-2.5">
                          <img
                            src={acc.avatar || acc.profile_picture_url || logo}
                            alt={acc.name || acc.username}
                            referrerPolicy="no-referrer"
                            className="w-8 h-8 rounded-full object-cover bg-surface-container"
                            onError={(e) => { e.currentTarget.src = logo; }}
                          />
                          <div>
                            <div className="flex items-center gap-1">
                              <span className="font-bold text-[13px] text-on-surface">{acc.username || acc.name}</span>
                              {acc.is_verified && (
                                <span className="material-symbols-outlined text-[#1877F2] text-[14px]" style={{ fontVariationSettings: "'FILL' 1" }}>
                                  verified
                                </span>
                              )}
                            </div>
                            <p className="font-caption text-[11px] text-on-surface-variant">{acc.display_name || acc.name}</p>
                          </div>
                        </div>
                        <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-[10px] font-bold">
                          ✓ Active
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="pt-2 flex items-center justify-center gap-3">
                  <button
                    type="button"
                    onClick={() => {
                      setMultiModalOpen(false);
                      setBulkSuccessModal(false);
                      fetchAccounts();
                    }}
                    className="px-5 py-2.5 rounded-xl border border-outline-variant/40 hover:bg-surface-container font-label-md text-label-md font-semibold text-on-surface transition-colors cursor-pointer"
                  >
                    Done
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMultiModalOpen(false);
                      setBulkSuccessModal(false);
                      navigate('/create-post');
                    }}
                    className="px-5 py-2.5 rounded-xl bg-primary-container text-on-primary font-label-md text-label-md font-bold hover:bg-primary transition-all flex items-center gap-2 cursor-pointer shadow-sm"
                  >
                    <span className="material-symbols-outlined text-[18px]">edit</span>
                    <span>Create a Post</span>
                  </button>
                </div>
              </div>
            ) : multiLoading ? (
              <div className="py-12 flex flex-col items-center justify-center gap-3">
                <div className="w-10 h-10 border-3 border-primary border-t-transparent rounded-full animate-spin" />
                <p className="font-body-sm text-body-sm text-on-surface-variant">
                  Loading your accounts from Meta...
                </p>
              </div>
            ) : multiRequiresOAuth && multiAccountsList.length === 0 ? (
              /* Prompt user to complete live Meta OAuth first */
              <div className="p-6 rounded-2xl bg-surface-container-low border border-outline-variant/30 text-center space-y-4">
                <div className="w-14 h-14 rounded-2xl bg-[#1877F2]/10 text-[#1877F2] flex items-center justify-center mx-auto">
                  <span className="material-symbols-outlined text-[30px]">verified_user</span>
                </div>
                <div className="space-y-1">
                  <h4 className="font-headline-sm text-headline-sm font-bold text-on-surface">
                    Authenticate with Meta
                  </h4>
                  <p className="font-body-sm text-body-sm text-on-surface-variant max-w-sm mx-auto leading-relaxed">
                    Sign in with your Facebook/Meta account once so SocialSync can discover and verify all of your real Instagram Business accounts and Facebook Pages.
                  </p>
                </div>
                <div className="flex items-center justify-center gap-3 pt-1">
                  <button
                    type="button"
                    onClick={() => setMultiModalOpen(false)}
                    className="px-4 py-2.5 rounded-xl border border-outline-variant/40 hover:bg-surface-container font-label-md text-label-md font-semibold text-on-surface transition-colors cursor-pointer"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={handleMetaAuthFromMulti}
                    className="px-5 py-2.5 rounded-xl bg-[#1877F2] hover:bg-[#166fe5] text-white font-label-md text-label-md font-bold transition-all flex items-center gap-2 cursor-pointer shadow-md"
                  >
                    <span className="material-symbols-outlined text-[18px]">login</span>
                    <span>Continue with Meta OAuth</span>
                  </button>
                </div>
              </div>
            ) : (
              /* Real Discovered Meta Accounts Selection View */
              <div className="space-y-4">
                <div className="flex items-center justify-between px-1">
                  <p className="font-label-sm text-label-sm font-bold text-on-surface">
                    Discovered Meta Accounts ({multiAccountsList.length}):
                  </p>
                  {multiAccountsList.length > 0 && (
                    <button
                      type="button"
                      onClick={handleToggleSelectAllMulti}
                      className="text-caption text-primary font-bold hover:underline cursor-pointer"
                    >
                      {multiSelectedIds.length === multiAccountsList.length ? 'Deselect All' : 'Select All'}
                    </button>
                  )}
                </div>

                {/* Real Accounts List */}
                <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                  {multiAccountsList.map((acc) => {
                    const accKey = String(acc.id || acc.account_id);
                    const isChecked = multiSelectedIds.includes(accKey);
                    const isIG = acc.platform === 'instagram';
                    const cleanUser = (acc.username || acc.name || '').replace('@', '');
                    const isAlreadyConnected = uniqueAccounts.some(
                      (u) =>
                        String(u.account_id) === accKey ||
                        (u.username || u.name || '').toLowerCase().replace('@', '') === cleanUser.toLowerCase()
                    );
                    const avatarSrc = acc.avatar || acc.profile_picture_url || logo;

                    return (
                      <label
                        key={accKey}
                        className={`flex items-center justify-between p-3 rounded-2xl border cursor-pointer transition-all ${isChecked
                          ? 'bg-primary/5 border-primary ring-1 ring-primary/40 shadow-xs'
                          : 'bg-surface-container-low hover:bg-surface-container border-outline-variant/20'
                          }`}
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <input
                            type="checkbox"
                            checked={isChecked}
                            onChange={() => handleToggleMultiSelect(accKey)}
                            className="w-4 h-4 rounded text-primary focus:ring-primary flex-shrink-0 cursor-pointer"
                          />
                          <div className="relative flex-shrink-0">
                            <img
                              src={avatarSrc}
                              alt={acc.name || acc.username}
                              referrerPolicy="no-referrer"
                              className="w-10 h-10 rounded-full object-cover ring-2 ring-outline-variant/30 bg-surface-container"
                              onError={(e) => { e.currentTarget.src = logo; }}
                            />
                            <span
                              className={`absolute -bottom-1 -right-1 w-4 h-4 rounded-full flex items-center justify-center text-[7px] text-white font-bold ring-1 ring-white ${isIG ? 'bg-gradient-to-tr from-amber-500 via-rose-500 to-purple-600' : 'bg-[#1877F2]'
                                }`}
                            >
                              {isIG ? 'IG' : 'FB'}
                            </span>
                          </div>
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              <span className="font-bold text-on-surface text-[14px] truncate">
                                {isIG ? `@${cleanUser}` : acc.name}
                              </span>
                              {acc.is_verified && (
                                <span
                                  className="material-symbols-outlined text-[#1877F2] text-[16px]"
                                  style={{ fontVariationSettings: "'FILL' 1" }}
                                  title="Verified Account"
                                >
                                  verified
                                </span>
                              )}
                            </div>
                            <p className="font-caption text-[12px] text-on-surface font-medium truncate">
                              {acc.display_name || acc.name}
                            </p>
                            <p className="font-caption text-[11px] text-on-surface-variant truncate">
                              {acc.category ? `${acc.category} • ` : ''}
                              {`${(acc.followers_count || 0).toLocaleString()} followers`}
                              {acc.posts_count > 0 ? ` • ${acc.posts_count.toLocaleString()} posts` : ''}
                            </p>
                          </div>
                        </div>

                        <div className="flex items-center gap-1.5 flex-shrink-0 ml-2">
                          {isAlreadyConnected ? (
                            <span className="px-2 py-0.5 rounded-full bg-tertiary-fixed text-on-tertiary-fixed text-[10px] font-bold">
                              Connected
                            </span>
                          ) : (
                            <span className="px-2 py-0.5 rounded-full bg-primary/10 text-primary text-[10px] font-bold">
                              {acc.connection_source === 'demo' ? 'Demo' : 'Live Meta'}
                            </span>
                          )}
                        </div>
                      </label>
                    );
                  })}
                </div>

                {/* Live Instagram Business Discovery Lookup */}
                <div className="p-3.5 rounded-2xl bg-surface-container-low border border-outline-variant/30 space-y-2">
                  <p className="font-label-sm text-label-sm font-bold text-on-surface flex items-center gap-1.5">
                    <span className="material-symbols-outlined text-primary text-[16px]">manage_search</span>
                    <span>Look Up Another Real Instagram Business/Creator Account:</span>
                  </p>
                  <div className="flex items-center gap-2">
                    <div className="relative flex-1">
                      <span className="absolute left-3 top-1/2 -translate-y-1/2 text-outline font-semibold text-caption">@</span>
                      <input
                        type="text"
                        placeholder="e.g. bizentrixtechnologies, bizentrixbytes"
                        value={customHandlesInput}
                        onChange={(e) => setCustomHandlesInput(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            handleAddCustomHandle();
                          }
                        }}
                        className="w-full pl-7 pr-3 py-1.5 rounded-xl border border-outline-variant/40 bg-surface-container-lowest text-on-surface text-body-sm focus:outline-none focus:border-primary shadow-xs"
                      />
                    </div>
                    <button
                      type="button"
                      disabled={isLookingUpHandle}
                      onClick={handleAddCustomHandle}
                      className="px-3.5 py-1.5 rounded-xl bg-surface-container-high hover:bg-surface-container-highest text-on-surface font-label-sm text-label-sm font-semibold transition-colors cursor-pointer disabled:opacity-50 flex items-center gap-1"
                    >
                      {isLookingUpHandle ? (
                        <>
                          <div className="w-3.5 h-3.5 border-2 border-primary border-t-transparent rounded-full animate-spin" />
                          <span>Fetching...</span>
                        </>
                      ) : (
                        <span>Fetch Live</span>
                      )}
                    </button>
                  </div>
                  {lookupError && (
                    <p className="text-[11px] text-error font-medium">{lookupError}</p>
                  )}
                  <p className="text-[10px] text-on-surface-variant">
                    Shows the profile picture, followers and posts from Instagram.
                  </p>
                </div>

                {/* Footer Actions */}
                <div className="pt-3 border-t border-outline-variant/20 flex items-center justify-between gap-3">
                  <button
                    type="button"
                    onClick={handleMetaAuthFromMulti}
                    className="px-3.5 py-2.5 rounded-xl border border-outline-variant/40 hover:bg-surface-container font-label-sm text-label-sm font-semibold text-on-surface transition-colors cursor-pointer flex items-center gap-1"
                    title="Re-authenticate with another Meta account"
                  >
                    <span className="material-symbols-outlined text-[16px]">refresh</span>
                    <span>Switch Meta Login</span>
                  </button>

                  <button
                    type="button"
                    disabled={isBulkConnecting || multiSelectedIds.length === 0}
                    onClick={handleConnectSelectedMulti}
                    className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-amber-500 via-rose-500 to-purple-600 hover:opacity-95 text-white font-label-md text-label-md font-bold transition-all flex items-center gap-2 cursor-pointer shadow-md disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    {isBulkConnecting ? (
                      <>
                        <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                        <span>Connecting...</span>
                      </>
                    ) : (
                      <>
                        <span className="material-symbols-outlined text-[19px]">group_add</span>
                        <span>Connect Selected ({multiSelectedIds.length})</span>
                      </>
                    )}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Global Loading Spinner */}
      {loading && !wizardOpen && (
        <div className="fixed inset-0 bg-black/40 backdrop-blur-xs z-50 flex items-center justify-center">
          <div className="bg-surface-container-lowest p-6 rounded-2xl shadow-2xl border border-outline-variant/30 flex flex-col items-center gap-4 text-center max-w-sm">
            <div className="w-12 h-12 border-3 border-primary-container border-t-transparent rounded-full animate-spin" />
            <div>
              <h4 className="font-headline-sm text-headline-sm font-bold text-on-surface">Connecting Meta Accounts</h4>
              <p className="font-body-sm text-body-sm text-on-surface-variant mt-1">
                Connecting your accounts...
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
