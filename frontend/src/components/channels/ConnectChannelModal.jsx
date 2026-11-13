import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { CHANNELS_CONFIG, ChannelBrandIcon, getChannelConfig } from '../../config/channelsConfig';
import { useSocialAccounts } from '../../context/SocialAccountsContext';

export default function ConnectChannelModal({
  isOpen,
  onClose,
  initialPlatform = null,
  onOpenBulkLookup = null,
}) {
  const navigate = useNavigate();
  const {
    connectAccount,
    connectReminderChannel,
    lookupInstagramLive,
    confirmConnectAccounts,
    applyChannelPostingGoal,
    setSelectedAccount,
    pendingOAuthConfirmation,
    clearPendingOAuthConfirmation,
    instagramDirectConfigured,
  } = useSocialAccounts();

  const [selectedPlatform, setSelectedPlatform] = useState(initialPlatform);
  const [selectedTier, setSelectedTier] = useState('');
  const [showInfoTip, setShowInfoTip] = useState(null);
  const [igStepView, setIgStepView] = useState('compare'); // 'compare' | 'pre_check' | 'personal_form' | 'lookup_form'
  const [hasCheckedInstagram, setHasCheckedInstagram] = useState(false);
  const [showHelpPanel, setShowHelpPanel] = useState(false);
  const [showDifferentAccountPane, setShowDifferentAccountPane] = useState(false);

  // Reminder-mode / handle input state
  const [handleInput, setHandleInput] = useState('');
  const [displayNameInput, setDisplayNameInput] = useState('');
  const [avatarFile, setAvatarFile] = useState(null);
  const [avatarPreviewUrl, setAvatarPreviewUrl] = useState('');
  const [timezoneInput, setTimezoneInput] = useState(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  );
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  // Quick live Instagram Business Discovery state
  const [igLookupHandles, setIgLookupHandles] = useState('');
  const [igLookupResults, setIgLookupResults] = useState([]);
  const [igSelectedIds, setIgSelectedIds] = useState([]);

  // Post-connection Weekly Posting Goal Celebration Step ("How many times a week would you like to post?")
  const [goalSetupAccount, setGoalSetupAccount] = useState(null);
  const [goalOption, setGoalOption] = useState('3'); // '1' | '3' | '5' | 'custom'
  const [customGoalValue, setCustomGoalValue] = useState('3');
  const [showRecommendedHelp, setShowRecommendedHelp] = useState(false);

  useEffect(() => {
    if (isOpen) {
      setSelectedPlatform(initialPlatform);
      if (initialPlatform) {
        const cfg = getChannelConfig(initialPlatform);
        setSelectedTier(cfg.constraints.defaultTier);
      } else {
        setSelectedTier('');
      }
      setIgStepView('compare');
      setShowHelpPanel(false);
      setShowDifferentAccountPane(false);
      setErrorMsg('');
      setHandleInput('');
      setDisplayNameInput('');
      setAvatarFile(null);
      setAvatarPreviewUrl('');
      setIgLookupResults([]);
      setIgSelectedIds([]);
      setGoalSetupAccount(null);
      setGoalOption('3');
      setCustomGoalValue('3');
      setShowRecommendedHelp(false);
    }
  }, [isOpen, initialPlatform]);

  const isConfirmMode = Boolean(pendingOAuthConfirmation?.isOpen);
  const isGoalMode = Boolean(goalSetupAccount);
  if (!isOpen && !isConfirmMode && !isGoalMode) return null;

  const activeConfig = selectedPlatform ? getChannelConfig(selectedPlatform) : null;
  const activeTierObj = activeConfig?.tiers.find((t) => t.id === selectedTier) || activeConfig?.tiers[0];

  const handleCloseAll = () => {
    setGoalSetupAccount(null);
    setShowRecommendedHelp(false);
    if (isConfirmMode) {
      clearPendingOAuthConfirmation();
      setShowDifferentAccountPane(false);
      setShowHelpPanel(false);
    }
    if (isOpen) {
      onClose();
    }
  };

  const handleSelectChannel = (channel) => {
    setSelectedPlatform(channel.id);
    setSelectedTier(channel.tiers[0].id);
    setIgStepView('compare');
    setShowHelpPanel(false);
    setErrorMsg('');
    setHandleInput('');
    setDisplayNameInput('');
  };

  const handleOAuthConnect = async (platformOverride = null, tierOverride = null) => {
    const targetPlat = platformOverride || activeConfig?.id || 'instagram';
    const targetTier = tierOverride || selectedTier || 'business';
    try {
      sessionStorage.setItem('socialsync_oauth_platform', targetPlat);
      sessionStorage.setItem('socialsync_oauth_tier', targetTier);
    } catch (e) {
      // ignore storage errors
    }
    setSubmitting(true);
    setErrorMsg('');
    const res = await connectAccount(targetPlat);
    setSubmitting(false);
    if (!res?.redirected && res?.success) {
      handleCloseAll();
    } else if (!res?.success && res?.error) {
      setErrorMsg(res.error);
    }
  };

  const handleAvatarFileChange = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      setErrorMsg('Avatar image must be less than 2 MB.');
      return;
    }
    setErrorMsg('');
    setAvatarFile(file);
    setAvatarPreviewUrl(URL.createObjectURL(file));
  };

  const handleReminderConnect = async (e, platformOverride = null, tierOverride = null) => {
    e.preventDefault();
    const targetPlat = platformOverride || activeConfig?.id;
    const cfg = getChannelConfig(targetPlat);
    if (!handleInput.trim()) {
      setErrorMsg(`Please enter your real ${cfg.name} handle or channel name.`);
      return;
    }
    setSubmitting(true);
    setErrorMsg('');
    const res = await connectReminderChannel({
      platform: targetPlat,
      username: handleInput.trim(),
      display_name: displayNameInput.trim() || handleInput.trim().replace(/^@/, ''),
      account_tier: tierOverride || activeTierObj?.id || cfg.constraints.defaultTier,
      timezone: timezoneInput || 'UTC',
      avatarFile: avatarFile || undefined,
    });
    setSubmitting(false);
    if (res.success && res.data?.account) {
      setGoalOption('3');
      setCustomGoalValue('3');
      setShowRecommendedHelp(false);
      setGoalSetupAccount(res.data.account);
    } else if (res.success) {
      handleCloseAll();
    } else {
      setErrorMsg(res.error || 'Could not connect channel.');
    }
  };

  const handleLiveIgLookup = async () => {
    if (!igLookupHandles.trim()) return;
    setSubmitting(true);
    setErrorMsg('');
    const res = await lookupInstagramLive(igLookupHandles);
    setSubmitting(false);
    if (res.success && res.accounts?.length) {
      setIgLookupResults(res.accounts);
      setIgSelectedIds(res.accounts.map((a) => String(a.id || a.account_id)));
    } else {
      setErrorMsg(
        res.error || 'Authorize a Meta account via Meta OAuth first so Graph API discovery can inspect Business/Creator handles.'
      );
    }
  };

  const handleConnectLookedUp = async () => {
    const picked = igLookupResults.filter((a) => igSelectedIds.includes(String(a.id || a.account_id)));
    if (!picked.length) return;
    setSubmitting(true);
    const res = await confirmConnectAccounts('', picked);
    setSubmitting(false);
    const connectedAcc = res.data?.connected_accounts?.[0];
    if (res.success && connectedAcc) {
      setGoalOption('3');
      setCustomGoalValue('3');
      setShowRecommendedHelp(false);
      setGoalSetupAccount(connectedAcc);
    } else if (res.success) {
      handleCloseAll();
    }
  };

  const handleConfirmOAuthSelection = async (accountList) => {
    if (!accountList?.length) return;
    setSubmitting(true);
    const res = await confirmConnectAccounts(pendingOAuthConfirmation.sessionId, accountList);
    setSubmitting(false);
    const connectedAcc = res.data?.connected_accounts?.[0];
    if (res.success && connectedAcc) {
      setGoalOption('3');
      setCustomGoalValue('3');
      setShowRecommendedHelp(false);
      setGoalSetupAccount(connectedAcc);
    } else if (res.success) {
      handleCloseAll();
    }
  };

  const handleSaveWeeklyGoal = async () => {
    if (!goalSetupAccount) return;
    const goalNum =
      goalOption === 'custom'
        ? Math.max(1, Math.min(21, parseInt(customGoalValue, 10) || 3))
        : parseInt(goalOption, 10) || 3;

    setSubmitting(true);
    await applyChannelPostingGoal(goalSetupAccount.id, goalNum);
    setSelectedAccount(goalSetupAccount);
    setSubmitting(false);
    const targetAccId = goalSetupAccount.id;
    handleCloseAll();
    navigate(`/schedule-post?account=${targetAccId}`);
  };

  // =========================================================================
  // VIEW 0: Buffer Celebration + Weekly Posting Goal Step ("How many times a week would you like to post?")
  // =========================================================================
  if (isGoalMode) {
    const goalOptions = [
      {
        id: '1',
        badge: '1x',
        badgeClass: 'bg-indigo-500/20 text-indigo-700',
        label: 'Keep it steady · 1 time/week',
      },
      {
        id: '3',
        badge: '3x',
        badgeClass: 'bg-amber-500/20 text-amber-800',
        label: 'Build a presence · 3 times/week',
      },
      {
        id: '5',
        badge: '5x',
        badgeClass: 'bg-emerald-500/20 text-emerald-700',
        label: 'Reach new heights · 5 times/week',
      },
    ];

    return (
      <div
        className="fixed inset-0 z-[115] bg-on-surface/60 backdrop-blur-xs flex items-center justify-center p-4"
        onClick={handleCloseAll}
      >
        <div
          className="w-full max-w-[600px] rounded-2xl bg-surface-container-lowest border border-outline-variant/40 shadow-2xl overflow-hidden"
          onClick={(e) => e.stopPropagation()}
        >
          {/* Top-right Close */}
          <div className="px-6 pt-5 flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-700 bg-emerald-500/12 px-2.5 py-1 rounded-full">
              <span className="material-symbols-outlined text-[15px]">celebration</span>
              <span>Channel Connected!</span>
            </div>
            <button
              type="button"
              onClick={handleCloseAll}
              className="p-1.5 rounded-lg border border-outline-variant/30 text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high transition-colors cursor-pointer"
              aria-label="Close goal setup"
            >
              <span className="material-symbols-outlined text-[18px]">close</span>
            </button>
          </div>

          <div className="px-6 sm:px-10 pt-3 pb-6 space-y-6">
            {/* Avatar + Check + Platform Badge Emblem */}
            <div className="flex flex-col items-center text-center space-y-3">
              <div className="relative">
                {goalSetupAccount.avatar || goalSetupAccount.profile_picture_url ? (
                  <img
                    src={goalSetupAccount.avatar || goalSetupAccount.profile_picture_url}
                    alt={goalSetupAccount.username}
                    referrerPolicy="no-referrer"
                    className="w-16 h-16 rounded-2xl object-cover ring-2 ring-emerald-500/40 shadow-md"
                  />
                ) : (
                  <ChannelBrandIcon platform={goalSetupAccount.platform} size={64} rounded="rounded-2xl" />
                )}
                <span className="absolute -top-2 -left-2 w-6 h-6 rounded-full bg-emerald-600 text-white flex items-center justify-center ring-2 ring-surface-container-lowest shadow-xs">
                  <span className="material-symbols-outlined text-[15px] font-bold">check</span>
                </span>
                <span className="absolute -bottom-1.5 -right-1.5 ring-2 ring-surface-container-lowest rounded-lg">
                  <ChannelBrandIcon platform={goalSetupAccount.platform} size={24} rounded="rounded-lg" />
                </span>
              </div>

              <div className="space-y-1">
                <h2 className="text-[21px] sm:text-[23px] font-bold text-on-surface tracking-tight">
                  How many times a week would you like to post?
                </h2>
                <p className="text-xs sm:text-sm text-on-surface-variant">
                  This posting goal will tell us how many times to recommend per week.
                </p>
              </div>
            </div>

            {/* Goal Radio Option Cards */}
            <div className="space-y-2.5 max-w-md mx-auto">
              {goalOptions.map((opt) => {
                const selected = goalOption === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setGoalOption(opt.id)}
                    className={`w-full flex items-center justify-between gap-3 p-3.5 rounded-xl border text-left transition-all cursor-pointer ${
                      selected
                        ? 'border-emerald-600 bg-emerald-500/8 ring-1 ring-emerald-600/40'
                        : 'border-outline-variant/40 bg-surface-container-low/40 hover:border-outline'
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <span className={`w-9 h-8 rounded-lg font-bold text-xs flex items-center justify-center flex-shrink-0 ${opt.badgeClass}`}>
                        {opt.badge}
                      </span>
                      <span className="text-sm font-semibold text-on-surface">{opt.label}</span>
                    </div>
                    <span
                      className={`w-4.5 h-4.5 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                        selected ? 'border-emerald-600' : 'border-outline-variant'
                      }`}
                    >
                      {selected && <span className="w-2.5 h-2.5 rounded-full bg-emerald-600" />}
                    </span>
                  </button>
                );
              })}

              {/* Choose Your Goal (Custom) */}
              <div
                onClick={() => setGoalOption('custom')}
                className={`p-3.5 rounded-xl border transition-all cursor-pointer ${
                  goalOption === 'custom'
                    ? 'border-emerald-600 bg-emerald-500/8 ring-1 ring-emerald-600/40'
                    : 'border-outline-variant/40 bg-surface-container-low/40 hover:border-outline'
                }`}
              >
                <div className="flex items-center justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <span className="w-9 h-8 rounded-lg bg-purple-500/20 text-purple-700 flex items-center justify-center flex-shrink-0">
                      <span className="material-symbols-outlined text-[17px]">edit</span>
                    </span>
                    <span className="text-sm font-semibold text-on-surface">Choose your goal</span>
                  </div>
                  <span
                    className={`w-4.5 h-4.5 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                      goalOption === 'custom' ? 'border-emerald-600' : 'border-outline-variant'
                    }`}
                  >
                    {goalOption === 'custom' && <span className="w-2.5 h-2.5 rounded-full bg-emerald-600" />}
                  </span>
                </div>

                {goalOption === 'custom' && (
                  <div
                    className="mt-3 pt-2.5 border-t border-outline-variant/25 flex items-center gap-2"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <input
                      type="number"
                      min={1}
                      max={21}
                      value={customGoalValue}
                      onChange={(e) => setCustomGoalValue(e.target.value)}
                      className="w-20 px-2.5 py-1.5 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-sm font-bold text-on-surface focus:outline-none focus:border-primary"
                    />
                    <span className="text-xs text-on-surface-variant font-medium">
                      recommended posts per week (1–21)
                    </span>
                  </div>
                )}
              </div>
            </div>

            {/* Footer: What's a Recommended Time? + Next CTA */}
            <div className="pt-3 border-t border-outline-variant/20 space-y-3">
              <div className="flex items-center justify-between gap-3">
                <button
                  type="button"
                  onClick={() => setShowRecommendedHelp((v) => !v)}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-on-surface-variant hover:text-on-surface cursor-pointer"
                >
                  <span className="material-symbols-outlined text-[16px]">help</span>
                  <span>What&apos;s a Recommended Time?</span>
                </button>

                <button
                  type="button"
                  disabled={submitting}
                  onClick={handleSaveWeeklyGoal}
                  className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-bold transition-colors shadow-sm cursor-pointer disabled:opacity-50"
                >
                  <span>{submitting ? 'Saving...' : 'Next'}</span>
                  <span className="material-symbols-outlined text-[17px]">arrow_forward</span>
                </button>
              </div>

              {showRecommendedHelp && (
                <div className="p-3 rounded-xl bg-surface-container-low border border-outline-variant/30 text-xs text-on-surface-variant space-y-1">
                  <p>
                    <strong>Recommended Times</strong> automatically configure your weekly Buffer Queue slots based on your target cadence (e.g., <strong>3x/week</strong> schedules Mon 09:30, Wed 12:30, Fri 09:30 in {goalSetupAccount.timezone || 'UTC'}).
                  </p>
                  <p>You can customize, pause, or add extra slots anytime under <strong>Publish Queue &amp; Posting Schedule</strong>.</p>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }

  // =========================================================================
  // VIEW A: Buffer Post-OAuth Confirmation Screen ("Is this the account you want to connect?")
  // =========================================================================
  if (isConfirmMode) {
    const discovered = pendingOAuthConfirmation.accounts || [];
    const confirmPlatform = pendingOAuthConfirmation.platform || 'instagram';
    const platformCfg = getChannelConfig(confirmPlatform);

    return (
      <div
        className="fixed inset-0 z-[110] bg-on-surface/60 backdrop-blur-xs flex items-center justify-center p-4"
        onClick={handleCloseAll}
      >
        <div
          className="w-full max-w-[680px] rounded-2xl bg-surface-container-lowest border border-outline-variant/40 shadow-2xl overflow-hidden"
          onClick={(e) => e.stopPropagation()}
        >
          {/* Top Bar */}
          <div className="px-6 pt-5 pb-2 flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs font-semibold text-on-surface-variant">
              <ChannelBrandIcon platform={confirmPlatform} size={22} rounded="rounded-md" />
              <span>{platformCfg.name} Authorization</span>
            </div>
            <button
              type="button"
              onClick={handleCloseAll}
              className="p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high transition-colors cursor-pointer"
              aria-label="Close confirmation"
            >
              <span className="material-symbols-outlined text-[18px]">close</span>
            </button>
          </div>

          <div className="px-6 sm:px-10 py-6 space-y-6 text-center">
            <h2 className="text-[22px] font-bold text-on-surface tracking-tight">
              Is this the account you want to connect?
            </h2>

            {/* Returned Account Card(s) */}
            <div className="space-y-3 max-w-lg mx-auto">
              {discovered.map((acc) => (
                <div
                  key={acc.account_id || acc.id}
                  className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-4 rounded-xl border border-outline-variant/45 bg-surface-container-low/50 text-left shadow-xs"
                >
                  <div className="flex items-center gap-3.5 min-w-0">
                    {acc.avatar || acc.profile_picture_url ? (
                      <img
                        src={acc.avatar || acc.profile_picture_url}
                        alt={acc.display_name || acc.username}
                        referrerPolicy="no-referrer"
                        className="w-11 h-11 rounded-xl object-cover flex-shrink-0 ring-1 ring-outline-variant/30"
                      />
                    ) : (
                      <ChannelBrandIcon platform={confirmPlatform} size={44} rounded="rounded-xl" />
                    )}
                    <div className="min-w-0">
                      <p className="font-bold text-[15px] text-on-surface truncate">
                        {acc.display_name || acc.name || acc.username}
                      </p>
                      <p className="text-xs text-on-surface-variant truncate">
                        {(acc.account_tier || 'Business').replace(/^\w/, (c) => c.toUpperCase())}
                        {acc.username ? ` · ${acc.username}` : ''}
                      </p>
                    </div>
                  </div>

                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => handleConfirmOAuthSelection([acc])}
                    className="px-4 py-2.5 rounded-xl bg-primary text-on-primary text-xs sm:text-sm font-bold hover:opacity-95 transition-opacity whitespace-nowrap cursor-pointer disabled:opacity-50 shadow-sm"
                  >
                    {submitting ? 'Finishing...' : 'Yes, Finish Connection'}
                  </button>
                </div>
              ))}

              {discovered.length > 1 && (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => handleConfirmOAuthSelection(discovered)}
                  className="text-xs font-semibold text-primary hover:underline cursor-pointer"
                >
                  Connect all {discovered.length} accounts at once
                </button>
              )}
            </div>

            {/* "No, Connect a Different Account" */}
            <div className="space-y-3">
              <button
                type="button"
                onClick={() => setShowDifferentAccountPane((v) => !v)}
                className="text-sm font-semibold text-on-surface hover:text-primary transition-colors cursor-pointer"
              >
                No, Connect a Different Account
              </button>

              {showDifferentAccountPane && (
                <div className="max-w-lg mx-auto p-4 rounded-xl border border-outline-variant/40 bg-surface-container-low/60 text-left space-y-3">
                  <p className="text-xs text-on-surface-variant">
                    Switch to another Meta/Facebook profile during login, or search a sibling Business/Creator Instagram username directly:
                  </p>

                  {confirmPlatform === 'instagram' && (
                    <div className="space-y-2">
                      <div className="flex gap-2">
                        <input
                          type="text"
                          value={igLookupHandles}
                          onChange={(e) => setIgLookupHandles(e.target.value)}
                          placeholder="@bizentrixtechnologies, @bizentrixbytes"
                          className="flex-1 px-3 py-2 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-xs text-on-surface focus:outline-none focus:border-primary"
                        />
                        <button
                          type="button"
                          disabled={submitting}
                          onClick={handleLiveIgLookup}
                          className="px-3.5 py-2 rounded-lg bg-primary text-on-primary text-xs font-semibold cursor-pointer disabled:opacity-50"
                        >
                          Find Account
                        </button>
                      </div>

                      {errorMsg && <p className="text-xs text-red-700">{errorMsg}</p>}

                      {igLookupResults.length > 0 && (
                        <div className="space-y-2 pt-1">
                          {igLookupResults.map((acc) => {
                            const idStr = String(acc.id || acc.account_id);
                            return (
                              <div
                                key={idStr}
                                className="flex items-center justify-between p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest"
                              >
                                <div className="flex items-center gap-2 min-w-0">
                                  {acc.avatar && (
                                    <img
                                      src={acc.avatar}
                                      alt={acc.username}
                                      referrerPolicy="no-referrer"
                                      className="w-8 h-8 rounded-full object-cover"
                                    />
                                  )}
                                  <div className="min-w-0">
                                    <p className="text-xs font-bold text-on-surface truncate">
                                      {acc.display_name} ({acc.username})
                                    </p>
                                    <p className="text-[11px] text-on-surface-variant">
                                      {acc.followers_count} followers · {acc.media_count} posts
                                    </p>
                                  </div>
                                </div>
                                <button
                                  type="button"
                                  disabled={submitting}
                                  onClick={() => handleConfirmOAuthSelection([acc])}
                                  className="px-3 py-1.5 rounded-lg bg-primary text-on-primary text-xs font-semibold cursor-pointer"
                                >
                                  Connect This
                                </button>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  )}

                  <div className="pt-2 flex flex-wrap items-center justify-between gap-2 border-t border-outline-variant/25">
                    <a
                      href="https://www.instagram.com/"
                      target="_blank"
                      rel="noreferrer"
                      className="text-xs font-semibold text-on-surface hover:text-primary inline-flex items-center gap-1"
                    >
                      <span className="material-symbols-outlined text-[15px]">open_in_new</span>
                      <span>Switch Instagram Account</span>
                    </a>
                    <button
                      type="button"
                      onClick={() => handleOAuthConnect(confirmPlatform, 'business')}
                      className="text-xs font-semibold text-primary hover:underline cursor-pointer"
                    >
                      Restart OAuth Login →
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Bottom Help Footer */}
            <div className="pt-4 border-t border-outline-variant/20 space-y-2">
              <button
                type="button"
                onClick={() => setShowHelpPanel((v) => !v)}
                className="text-xs text-on-surface-variant hover:text-on-surface cursor-pointer"
              >
                If you&apos;re facing difficulties connecting to the right account, <span className="underline font-semibold">click help below</span>.
              </button>
              {showHelpPanel && (
                <div className="max-w-lg mx-auto p-3 rounded-xl bg-surface-container-low border border-outline-variant/30 text-left text-xs text-on-surface-variant space-y-1">
                  <p>1. Make sure you are signed into the right Instagram or Facebook account in this browser before authorizing.</p>
                  <p>2. In the Meta consent dialog, verify the checkbox next to your target Instagram Business profile and its linked Facebook Page is ticked.</p>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }

  // =========================================================================
  // VIEW B: Channel Grid (3x3) or Instagram Tier Comparison / Other Channel Setup
  // =========================================================================
  const isInstagramView = selectedPlatform === 'instagram';

  return (
    <div
      className="fixed inset-0 z-[100] bg-on-surface/55 backdrop-blur-xs flex items-center justify-center p-4 animate-fade-in"
      onClick={handleCloseAll}
    >
      <div
        className={`w-full rounded-2xl bg-surface-container-lowest border border-outline-variant/40 shadow-2xl overflow-hidden transition-all ${
          isInstagramView && igStepView === 'compare' ? 'max-w-[820px]' : 'max-w-[740px]'
        }`}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Modal Header */}
        <div className="px-6 py-4 border-b border-outline-variant/20 flex items-center justify-between">
          <div className="flex items-center gap-3">
            {selectedPlatform && (
              <button
                type="button"
                onClick={() => {
                  if (isInstagramView && igStepView !== 'compare') {
                    setIgStepView('compare');
                    setErrorMsg('');
                  } else {
                    setSelectedPlatform(null);
                    setErrorMsg('');
                  }
                }}
                className="p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high transition-colors cursor-pointer"
                title="Back"
              >
                <span className="material-symbols-outlined text-[20px]">arrow_back</span>
              </button>
            )}
            {!selectedPlatform && (
              <h2 className="text-[19px] font-bold text-on-surface tracking-tight">
                Connect a New Channel
              </h2>
            )}
          </div>

          {/* Center Buffer <-> Platform Pairing Icon on subviews */}
          {selectedPlatform && (
            <div className="flex items-center gap-2.5 text-outline">
              <span className="w-7 h-7 rounded-lg bg-primary/15 text-primary flex items-center justify-center font-bold text-xs">
                S
              </span>
              <span className="material-symbols-outlined text-[18px]">sync_alt</span>
              <ChannelBrandIcon platform={selectedPlatform} size={28} rounded="rounded-lg" />
            </div>
          )}

          <button
            type="button"
            onClick={handleCloseAll}
            className="p-1.5 rounded-lg border border-outline-variant/30 text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high transition-colors cursor-pointer"
            aria-label="Close modal"
          >
            <span className="material-symbols-outlined text-[18px]">close</span>
          </button>
        </div>

        {/* Body */}
        <div className="p-6 max-h-[82vh] overflow-y-auto">
          {!selectedPlatform ? (
            <>
              {/* Buffer 3x3 Provider Grid */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
                {CHANNELS_CONFIG.map((ch) => (
                  <div
                    key={ch.id}
                    role="button"
                    tabIndex={0}
                    onClick={() => handleSelectChannel(ch)}
                    onKeyDown={(e) => e.key === 'Enter' && handleSelectChannel(ch)}
                    className="group relative flex flex-col items-center justify-center text-center p-6 rounded-xl border border-outline-variant/35 bg-surface-container-low/40 hover:bg-surface-container-low hover:border-primary/60 hover:shadow-md transition-all cursor-pointer select-none min-h-[146px]"
                  >
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setShowInfoTip((prev) => (prev === ch.id ? null : ch.id));
                      }}
                      className="absolute top-3 left-3 text-outline hover:text-on-surface transition-colors cursor-pointer"
                      title={ch.infoTooltip}
                    >
                      <span className="material-symbols-outlined text-[16px]">info</span>
                    </button>

                    {ch.badge && (
                      <span className="absolute top-2.5 right-2.5 px-2 py-0.5 rounded-md bg-primary/15 text-primary text-[11px] font-semibold">
                        {ch.badge}
                      </span>
                    )}

                    <ChannelBrandIcon platform={ch.id} size={42} rounded="rounded-xl" />

                    <p className="mt-3.5 font-semibold text-[15px] text-on-surface group-hover:text-primary transition-colors">
                      {ch.name}
                    </p>
                    <p className="mt-0.5 text-[12px] text-on-surface-variant leading-snug">
                      {ch.subtitle}
                    </p>

                    {showInfoTip === ch.id && (
                      <div
                        onClick={(e) => e.stopPropagation()}
                        className="mt-2.5 p-2 rounded-lg bg-surface-container-lowest border border-outline-variant/40 text-[11px] text-on-surface-variant leading-relaxed shadow-sm"
                      >
                        {ch.infoTooltip}
                      </div>
                    )}
                  </div>
                ))}
              </div>

              <div className="mt-5 pt-4 border-t border-outline-variant/20 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <p className="text-xs text-on-surface-variant flex items-center gap-1.5">
                  <span className="material-symbols-outlined text-[16px] text-primary">verified_user</span>
                  Instagram Business/Creator &amp; Facebook Pages support Automatic Publishing via Meta OAuth. Personal &amp; other channels use Queue &amp; Reminder Mode.
                </p>
                {onOpenBulkLookup && (
                  <button
                    type="button"
                    onClick={() => {
                      handleCloseAll();
                      onOpenBulkLookup();
                    }}
                    className="text-xs font-semibold text-primary hover:underline flex items-center gap-1 whitespace-nowrap cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[15px]">group_add</span>
                    Bulk Meta Discovery
                  </button>
                )}
              </div>
            </>
          ) : isInstagramView ? (
            /* =============================================================== */
            /* Buffer Instagram Two-Card Comparison View                       */
            /* =============================================================== */
            igStepView === 'compare' ? (
              <div className="space-y-6">
                <div className="text-center space-y-1.5">
                  <h2 className="text-[21px] sm:text-[23px] font-bold text-on-surface tracking-tight">
                    How would you like to connect your Instagram Account?
                  </h2>
                  <p className="text-xs sm:text-sm text-on-surface-variant">
                    Features depend on the type of Instagram account you have and the connection you choose.
                  </p>
                </div>

                {errorMsg && (
                  <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-700 flex items-start gap-2">
                    <span className="material-symbols-outlined text-[16px] mt-0.5">error</span>
                    <span>{errorMsg}</span>
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-stretch">
                  {/* Left Card: Professional (Business & Creator) */}
                  <div className="md:col-span-7 p-5 rounded-2xl border border-outline-variant/45 bg-surface-container-low/40 flex flex-col justify-between space-y-5">
                    <div className="space-y-4">
                      <div>
                        <h3 className="text-base font-bold text-on-surface">
                          Professional (Business &amp; Creator)
                        </h3>
                        <span className="inline-flex items-center gap-1.5 mt-2 px-2.5 py-1 rounded-md bg-emerald-500/15 text-emerald-700 text-[11px] font-semibold">
                          <span className="material-symbols-outlined text-[14px]">autorenew</span>
                          Automatic &amp; Notification-based Posting
                        </span>
                      </div>

                      <ul className="space-y-2.5 text-xs sm:text-[13px] text-on-surface">
                        <li className="flex items-start gap-2">
                          <span className="material-symbols-outlined text-[16px] text-emerald-600 mt-0.5">check</span>
                          <span><strong>Automatic posting</strong> - You schedule and we&apos;ll post</span>
                        </li>
                        <li className="flex items-start gap-2">
                          <span className="material-symbols-outlined text-[16px] text-emerald-600 mt-0.5">check</span>
                          <span><strong>Notifications</strong> - We notify you, then you finish in app</span>
                        </li>
                        <li className="flex items-start gap-2">
                          <span className="material-symbols-outlined text-[16px] text-emerald-600 mt-0.5">check</span>
                          <span><strong>Community</strong> - Easily reply to comments</span>
                        </li>
                        <li className="flex items-start gap-2">
                          <span className="material-symbols-outlined text-[16px] text-emerald-600 mt-0.5">check</span>
                          <span><strong>Sent Post Metrics</strong> - View past post performance</span>
                        </li>
                      </ul>

                      {/* Account Tier Sub-pill */}
                      <div className="flex items-center gap-2 pt-1">
                        <span className="text-[11px] font-semibold text-on-surface-variant">Account Type:</span>
                        {['business', 'creator'].map((tier) => (
                          <button
                            key={tier}
                            type="button"
                            onClick={() => setSelectedTier(tier)}
                            className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold border transition-colors cursor-pointer ${
                              selectedTier === tier || (!selectedTier && tier === 'business')
                                ? 'border-primary bg-primary/12 text-primary'
                                : 'border-outline-variant/40 text-on-surface-variant hover:text-on-surface'
                            }`}
                          >
                            {tier.charAt(0).toUpperCase() + tier.slice(1)}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="space-y-2.5">
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => {
                          setErrorMsg('');
                          setShowHelpPanel(false);
                          setHasCheckedInstagram(false);
                          setIgStepView('pre_check');
                        }}
                        className="w-full py-2.5 px-4 rounded-xl bg-primary hover:opacity-95 text-on-primary font-bold text-sm transition-opacity shadow-sm cursor-pointer disabled:opacity-50"
                      >
                        Connect to Instagram
                      </button>

                      <p className="text-[11px] text-on-surface-variant flex items-start gap-1.5 leading-snug">
                        <span className="material-symbols-outlined text-[14px] text-outline mt-0.5">info</span>
                        <span>Instagram will prompt you to easily convert to a professional account if needed.</span>
                      </p>

                      <button
                        type="button"
                        onClick={() => {
                          setErrorMsg('');
                          setIgStepView('lookup_form');
                        }}
                        className="text-[11px] font-semibold text-primary hover:underline cursor-pointer block"
                      >
                        Or lookup another Business/Creator account by @username →
                      </button>
                    </div>
                  </div>

                  {/* Right Card: Personal */}
                  <div className="md:col-span-5 p-5 rounded-2xl border border-outline-variant/45 bg-surface-container-low/40 flex flex-col justify-between space-y-5">
                    <div className="space-y-4">
                      <div>
                        <h3 className="text-base font-bold text-on-surface">Personal</h3>
                        <span className="inline-flex items-center gap-1.5 mt-2 px-2.5 py-1 rounded-md bg-surface-container-high text-on-surface-variant text-[11px] font-semibold">
                          <span className="material-symbols-outlined text-[14px]">notifications_active</span>
                          Notification-Based Posting Only
                        </span>
                      </div>

                      <ul className="space-y-2.5 text-xs sm:text-[13px] text-on-surface">
                        <li className="flex items-start gap-2">
                          <span className="material-symbols-outlined text-[16px] text-emerald-600 mt-0.5">check</span>
                          <span><strong>Notifications</strong> - We notify you, then you finish in app</span>
                        </li>
                      </ul>
                    </div>

                    <button
                      type="button"
                      onClick={() => {
                        setSelectedTier('personal');
                        setErrorMsg('');
                        setIgStepView('personal_form');
                      }}
                      className="w-full py-2.5 px-4 rounded-xl border border-outline-variant/60 bg-surface-container-lowest hover:bg-surface-container text-on-surface font-semibold text-sm transition-colors cursor-pointer"
                    >
                      Setup a Personal Account
                    </button>
                  </div>
                </div>

                {/* Help Accordion */}
                <div className="pt-2 border-t border-outline-variant/20">
                  <button
                    type="button"
                    onClick={() => setShowHelpPanel((v) => !v)}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-on-surface-variant hover:text-on-surface cursor-pointer"
                  >
                    <span>Help</span>
                    <span className="material-symbols-outlined text-[16px]">
                      {showHelpPanel ? 'expand_less' : 'expand_more'}
                    </span>
                  </button>
                  {showHelpPanel && (
                    <div className="mt-2 p-3.5 rounded-xl bg-surface-container-low border border-outline-variant/30 text-xs text-on-surface-variant space-y-1.5">
                      <p>
                        • <strong>Professional (Business/Creator):</strong> Uses official Meta OAuth so SocialSync fetches your real profile, followers, post count, and lets you auto-publish &amp; confirm exact account (`Is this the account you want to connect?`).
                      </p>
                      <p>
                        • <strong>Personal:</strong> Meta Graph API restricts direct auto-publishing on Personal accounts, so SocialSync sets up weekly Queue Slots and sends actionable Reminders when posts are due.
                      </p>
                    </div>
                  )}
                </div>
              </div>
            ) : igStepView === 'pre_check' ? (
              /* =============================================================== */
              /* Buffer Pre-OAuth Check ("First, Check Your Instagram Account")   */
              /* =============================================================== */
              <div className="space-y-6 py-2">
                <div className="text-center space-y-1.5">
                  <h2 className="text-[21px] sm:text-[23px] font-bold text-on-surface tracking-tight">
                    First, Check Your Instagram Account
                  </h2>
                  <p className="text-xs sm:text-sm text-on-surface-variant">
                    Make sure you&apos;re signed in to the Instagram account you want to connect
                  </p>
                </div>

                {errorMsg && (
                  <div className="max-w-lg mx-auto p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-700">
                    {errorMsg}
                  </div>
                )}

                <div className="max-w-lg mx-auto p-5 sm:p-6 rounded-2xl border border-outline-variant/45 bg-surface-container-low/45 space-y-5">
                  <div className="flex items-start gap-3.5">
                    <span className="w-6 h-6 rounded-full bg-emerald-500/20 text-emerald-700 font-bold text-xs flex items-center justify-center flex-shrink-0 mt-0.5">
                      1
                    </span>
                    <div className="space-y-2.5 flex-1">
                      <p className="text-sm text-on-surface font-medium">
                        Open Instagram and check which account you&apos;re signed in to.
                      </p>
                      <a
                        href="https://www.instagram.com/"
                        target="_blank"
                        rel="noreferrer"
                        onClick={() => setHasCheckedInstagram(true)}
                        className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl font-bold text-xs transition-colors shadow-xs ${
                          hasCheckedInstagram
                            ? 'border border-outline-variant/50 bg-surface-container text-on-surface hover:bg-surface-container-high'
                            : 'bg-emerald-600 hover:bg-emerald-700 text-white'
                        }`}
                      >
                        <span className="material-symbols-outlined text-[16px]">open_in_new</span>
                        <span>{hasCheckedInstagram ? 'Open Instagram Again' : 'Open Instagram'}</span>
                      </a>
                    </div>
                  </div>

                  <div className="flex items-start gap-3.5">
                    <span className="w-6 h-6 rounded-full bg-emerald-500/20 text-emerald-700 font-bold text-xs flex items-center justify-center flex-shrink-0 mt-0.5">
                      2
                    </span>
                    <p className="text-sm text-on-surface">
                      If it&apos;s not the one you want to connect, <strong>switch accounts.</strong>
                    </p>
                  </div>

                  <div className="flex items-start gap-3.5">
                    <span className="w-6 h-6 rounded-full bg-emerald-500/20 text-emerald-700 font-bold text-xs flex items-center justify-center flex-shrink-0 mt-0.5">
                      3
                    </span>
                    <p className="text-sm text-on-surface">
                      Come back and <strong>&lsquo;Connect to Instagram&rsquo;</strong> below.
                    </p>
                  </div>
                </div>

                <div className="pt-4 border-t border-outline-variant/20 space-y-3">
                  <div className="flex items-center justify-between gap-3 flex-wrap">
                    <button
                      type="button"
                      onClick={() => setShowHelpPanel((v) => !v)}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-on-surface-variant hover:text-on-surface cursor-pointer"
                    >
                      <span>Help</span>
                      <span className="material-symbols-outlined text-[16px]">
                        {showHelpPanel ? 'expand_less' : 'expand_more'}
                      </span>
                    </button>

                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => handleOAuthConnect('instagram', selectedTier || 'business')}
                      className={`px-5 py-2.5 rounded-xl font-bold text-sm transition-all cursor-pointer disabled:opacity-50 ${
                        hasCheckedInstagram
                          ? 'bg-primary text-on-primary hover:opacity-95 shadow-sm'
                          : 'border border-outline-variant/50 bg-surface-container text-on-surface hover:bg-surface-container-high'
                      }`}
                    >
                      {submitting
                        ? 'Redirecting to Meta...'
                        : hasCheckedInstagram
                        ? 'Connect to Instagram'
                        : 'Skip Check and Connect to Instagram'}
                    </button>
                  </div>

                  {showHelpPanel && (
                    <div className="p-3.5 rounded-xl bg-surface-container-low border border-outline-variant/30 text-xs text-on-surface-variant space-y-1.5">
                      <p>
                        • Need to convert a Personal Instagram profile to Professional first?{' '}
                        <a
                          href="https://www.instagram.com/accounts/convert_to_professional_account/"
                          target="_blank"
                          rel="noreferrer"
                          className="text-primary font-semibold underline"
                        >
                          Switch to Professional on Instagram →
                        </a>
                      </p>
                      <p>
                        {instagramDirectConfigured
                          ? '• Instagram Login API is active: clicking Connect opens Instagram’s direct consent prompt (instagram.com/oauth/authorize) cleanly.'
                          : '• Currently authenticating via Facebook-linked Meta OAuth (META_APP_ID). To open Instagram’s direct Allow/Cancel prompt without Facebook Login, add your own INSTAGRAM_APP_ID & INSTAGRAM_APP_SECRET from Meta Developer Portal -> API setup with Instagram login into backend/.env.'}
                      </p>
                    </div>
                  )}
                </div>
              </div>
            ) : igStepView === 'lookup_form' ? (
              <div className="space-y-4">
                <div>
                  <h3 className="text-base font-bold text-on-surface">
                    Lookup Other Instagram Business / Creator Accounts
                  </h3>
                  <p className="text-xs text-on-surface-variant mt-0.5">
                    Fetch real public business profiles live from Meta Graph API (`business_discovery`).
                  </p>
                </div>

                {errorMsg && (
                  <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-700">
                    {errorMsg}
                  </div>
                )}

                <div className="flex gap-2">
                  <input
                    type="text"
                    value={igLookupHandles}
                    onChange={(e) => setIgLookupHandles(e.target.value)}
                    placeholder="@bizentrixtechnologies, @bizentrixbytes"
                    className="flex-1 px-3 py-2 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-sm text-on-surface focus:outline-none focus:border-primary"
                  />
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={handleLiveIgLookup}
                    className="px-4 py-2 rounded-lg bg-primary text-on-primary font-semibold text-xs hover:opacity-95 cursor-pointer disabled:opacity-50"
                  >
                    {submitting ? 'Searching...' : 'Fetch Live'}
                  </button>
                </div>

                {igLookupResults.length > 0 && (
                  <div className="space-y-2 pt-2">
                    {igLookupResults.map((acc) => {
                      const idStr = String(acc.id || acc.account_id);
                      const checked = igSelectedIds.includes(idStr);
                      return (
                        <label
                          key={idStr}
                          className="flex items-center justify-between p-3 rounded-xl border border-outline-variant/35 bg-surface-container-low/50 cursor-pointer"
                        >
                          <div className="flex items-center gap-3 min-w-0">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() =>
                                setIgSelectedIds((prev) =>
                                  prev.includes(idStr)
                                    ? prev.filter((x) => x !== idStr)
                                    : [...prev, idStr]
                                )
                              }
                              className="rounded text-primary"
                            />
                            {acc.avatar && (
                              <img
                                src={acc.avatar}
                                alt={acc.username}
                                referrerPolicy="no-referrer"
                                className="w-9 h-9 rounded-full object-cover"
                              />
                            )}
                            <div className="min-w-0">
                              <p className="text-xs font-bold text-on-surface truncate">
                                {acc.display_name} ({acc.username})
                              </p>
                              <p className="text-[11px] text-on-surface-variant">
                                {acc.followers_count} followers · {acc.media_count} posts
                              </p>
                            </div>
                          </div>
                        </label>
                      );
                    })}
                    <button
                      type="button"
                      disabled={submitting || !igSelectedIds.length}
                      onClick={handleConnectLookedUp}
                      className="w-full py-2.5 rounded-xl bg-primary text-on-primary text-sm font-semibold cursor-pointer disabled:opacity-50"
                    >
                      Yes, Finish Connection ({igSelectedIds.length})
                    </button>
                  </div>
                )}
              </div>
            ) : (
              /* Buffer-Accurate Instagram Personal Account Onboarding ("Add Your Instagram Personal Account to SocialSync") */
              <form onSubmit={(e) => handleReminderConnect(e, 'instagram', 'personal')} className="space-y-6 py-2">
                <div className="text-center space-y-1.5">
                  <h2 className="text-[21px] sm:text-[23px] font-bold text-on-surface tracking-tight">
                    Add Your Instagram Personal Account to SocialSync
                  </h2>
                  <p className="text-xs sm:text-sm text-on-surface-variant">
                    You&apos;ll be able to plan your posts and set up notifications to publish them.
                  </p>
                </div>

                {errorMsg && (
                  <div className="max-w-md mx-auto p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-700">
                    {errorMsg}
                  </div>
                )}

                <div className="max-w-md mx-auto space-y-5">
                  {/* Account Name Field */}
                  <div className="space-y-1.5">
                    <label className="block text-xs font-bold text-on-surface">
                      Account name (your Instagram username)
                    </label>
                    <input
                      type="text"
                      required
                      autoFocus
                      value={handleInput}
                      onChange={(e) => setHandleInput(e.target.value)}
                      placeholder="your_username"
                      className="w-full px-3.5 py-2.5 rounded-xl border-2 border-primary/50 focus:border-primary bg-surface-container-lowest text-sm text-on-surface focus:outline-none transition-colors"
                    />
                    <p className="text-[11px] text-on-surface-variant">
                      Find it after the slash: <span className="font-medium">www.instagram.com/<em>username</em></span>
                    </p>
                  </div>

                  {/* Avatar Optional Upload Box */}
                  <div className="space-y-1.5">
                    <label className="block text-xs font-bold text-on-surface">
                      Avatar (optional)
                    </label>
                    <div className="p-3.5 rounded-xl border border-outline-variant/45 bg-surface-container-low/40 flex items-center justify-between gap-3">
                      <div className="flex items-center gap-3 min-w-0">
                        {avatarPreviewUrl ? (
                          <img
                            src={avatarPreviewUrl}
                            alt="Avatar preview"
                            className="w-11 h-11 rounded-xl object-cover flex-shrink-0 ring-1 ring-outline-variant/30"
                          />
                        ) : (
                          <div className="w-11 h-11 rounded-xl bg-primary/15 text-primary flex items-center justify-center flex-shrink-0">
                            <span className="material-symbols-outlined text-[24px]">person</span>
                          </div>
                        )}
                        <div className="text-[11px] text-on-surface-variant leading-snug">
                          <p>At least 180×180 pixels, less than 2 MB</p>
                          {avatarFile && (
                            <button
                              type="button"
                              onClick={() => {
                                setAvatarFile(null);
                                setAvatarPreviewUrl('');
                              }}
                              className="text-error font-semibold hover:underline mt-0.5 cursor-pointer"
                            >
                              Remove image
                            </button>
                          )}
                        </div>
                      </div>

                      <label className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-outline-variant/50 bg-surface-container-lowest hover:bg-surface-container text-xs font-semibold text-on-surface cursor-pointer flex-shrink-0 transition-colors">
                        <span className="material-symbols-outlined text-[16px]">add_photo_alternate</span>
                        <span>Upload Image</span>
                        <input
                          type="file"
                          accept="image/png,image/jpeg,image/webp"
                          onChange={handleAvatarFileChange}
                          className="hidden"
                        />
                      </label>
                    </div>
                  </div>
                </div>

                {/* Footer: Left Help + Right Continue CTA */}
                <div className="pt-4 border-t border-outline-variant/20 space-y-3">
                  <div className="flex items-center justify-between gap-3">
                    <button
                      type="button"
                      onClick={() => setShowHelpPanel((v) => !v)}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-on-surface-variant hover:text-on-surface cursor-pointer"
                    >
                      <span>Help</span>
                      <span className="material-symbols-outlined text-[16px]">
                        {showHelpPanel ? 'expand_less' : 'expand_more'}
                      </span>
                    </button>

                    <button
                      type="submit"
                      disabled={submitting || !handleInput.trim()}
                      className="px-5 py-2.5 rounded-xl bg-primary text-on-primary text-sm font-bold hover:opacity-95 transition-all cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed shadow-xs"
                    >
                      {submitting ? 'Connecting...' : 'Continue'}
                    </button>
                  </div>

                  {showHelpPanel && (
                    <div className="p-3.5 rounded-xl bg-surface-container-low border border-outline-variant/30 text-xs text-on-surface-variant space-y-1.5">
                      <p>• Enter only your Instagram handle (for example <code className="font-mono">your_name</code> or <code className="font-mono">@your_name</code>).</p>
                      <p>• SocialSync will automatically seed default weekly posting slots ({timezoneInput}) and send reminder notifications whenever scheduled posts are ready to publish in Instagram.</p>
                    </div>
                  )}
                </div>
              </form>
            )
          ) : (
            /* =============================================================== */
            /* Non-Instagram Channels (Facebook Page/Group + 7 Other Networks) */
            /* =============================================================== */
            <div className="space-y-5">
              <div className="flex items-center gap-4 p-4 rounded-xl bg-surface-container-low border border-outline-variant/25">
                <ChannelBrandIcon platform={activeConfig.id} size={48} rounded="rounded-xl" />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <h3 className="font-bold text-base text-on-surface">{activeConfig.name}</h3>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                        activeTierObj?.publishingMode === 'automatic'
                          ? 'bg-emerald-500/15 text-emerald-700'
                          : 'bg-amber-500/15 text-amber-700'
                      }`}
                    >
                      {activeTierObj?.publishingMode === 'automatic'
                        ? 'Automatic Publishing (Meta Graph API)'
                        : 'Queue & Reminder Mode'}
                    </span>
                  </div>
                  <p className="text-xs text-on-surface-variant mt-1">{activeConfig.infoTooltip}</p>
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-on-surface-variant mb-2">
                  Select Account Type
                </label>
                <div className={`grid gap-2.5 ${activeConfig.tiers.length >= 2 ? 'grid-cols-1 sm:grid-cols-2' : 'grid-cols-1'}`}>
                  {activeConfig.tiers.map((tier) => {
                    const active = selectedTier === tier.id;
                    return (
                      <button
                        key={tier.id}
                        type="button"
                        onClick={() => {
                          setSelectedTier(tier.id);
                          setErrorMsg('');
                        }}
                        className={`text-left p-3.5 rounded-xl border transition-all cursor-pointer ${
                          active
                            ? 'border-primary bg-primary/8 ring-1 ring-primary/40'
                            : 'border-outline-variant/35 bg-surface-container-low/40 hover:border-outline'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-sm text-on-surface">{tier.label}</span>
                          <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-surface-container-high text-on-surface-variant">
                            {tier.publishingMode === 'automatic' ? 'Auto' : 'Reminders'}
                          </span>
                        </div>
                        <p className="text-[11px] text-on-surface-variant mt-1 leading-snug">
                          {tier.description}
                        </p>
                      </button>
                    );
                  })}
                </div>
              </div>

              {errorMsg && (
                <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-700 flex items-start gap-2">
                  <span className="material-symbols-outlined text-[16px] mt-0.5">error</span>
                  <span>{errorMsg}</span>
                </div>
              )}

              {activeTierObj?.publishingMode === 'automatic' ? (
                <div className="p-4 rounded-xl border border-primary/25 bg-primary/5 space-y-3">
                  <p className="text-sm font-semibold text-on-surface">
                    Connect {activeConfig.name} via Meta OAuth
                  </p>
                  <p className="text-xs text-on-surface-variant">
                    Redirects securely to Meta OAuth and lets you confirm your exact Page before saving.
                  </p>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => handleOAuthConnect(activeConfig.id, selectedTier || 'page')}
                    className="px-4 py-2.5 rounded-xl bg-primary text-on-primary font-semibold text-sm hover:opacity-95 transition-opacity flex items-center gap-2 cursor-pointer disabled:opacity-50"
                  >
                    <span className="material-symbols-outlined text-[18px]">add_link</span>
                    <span>{submitting ? 'Connecting...' : 'Continue with Meta OAuth'}</span>
                  </button>
                </div>
              ) : (
                <form onSubmit={handleReminderConnect} className="space-y-4">
                  <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/25 text-xs text-amber-900 flex items-start gap-2">
                    <span className="material-symbols-outlined text-[18px] text-amber-600 mt-0.5">notifications_active</span>
                    <div>
                      <p className="font-semibold">Notification &amp; Queue Scheduling Mode</p>
                      <p className="mt-0.5 opacity-90">
                        Schedule posts against this channel&apos;s weekly Buffer slots and receive ready-to-post reminders inside SocialSync.
                      </p>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-semibold text-on-surface mb-1">
                        {activeConfig.name} Handle / Name *
                      </label>
                      <input
                        type="text"
                        required
                        value={handleInput}
                        onChange={(e) => setHandleInput(e.target.value)}
                        placeholder={activeConfig.id === 'linkedin' ? 'Bizentrix Technologies' : '@your_handle'}
                        className="w-full px-3 py-2 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-sm text-on-surface focus:outline-none focus:border-primary"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-on-surface mb-1">
                        Display Name (Optional)
                      </label>
                      <input
                        type="text"
                        value={displayNameInput}
                        onChange={(e) => setDisplayNameInput(e.target.value)}
                        placeholder="Display title"
                        className="w-full px-3 py-2 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-sm text-on-surface focus:outline-none focus:border-primary"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-on-surface mb-1">
                      Queue Timezone
                    </label>
                    <input
                      type="text"
                      value={timezoneInput}
                      onChange={(e) => setTimezoneInput(e.target.value)}
                      placeholder="Asia/Kolkata or UTC"
                      className="w-full px-3 py-2 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-sm text-on-surface focus:outline-none focus:border-primary"
                    />
                  </div>

                  <div className="flex justify-end gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => setSelectedPlatform(null)}
                      className="px-4 py-2 rounded-xl border border-outline-variant/40 text-sm font-medium text-on-surface-variant hover:bg-surface-container-high cursor-pointer"
                    >
                      Back
                    </button>
                    <button
                      type="submit"
                      disabled={submitting}
                      className="px-5 py-2 rounded-xl bg-primary text-on-primary text-sm font-semibold hover:opacity-95 cursor-pointer disabled:opacity-50"
                    >
                      {submitting ? 'Adding Channel...' : `Add ${activeConfig.name} Channel`}
                    </button>
                  </div>
                </form>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
