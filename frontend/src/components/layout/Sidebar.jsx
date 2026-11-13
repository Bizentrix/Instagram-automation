import React, { useEffect, useRef, useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import logo from '../../assets/logo.png';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import ConnectChannelModal from '../channels/ConnectChannelModal';
import CreatePostModal from '../composer/CreatePostModal';
import StreakMenuButton from './StreakMenuButton';

const AVATAR_URL =
  'https://lh3.googleusercontent.com/aida-public/AB6AXuCv0ZB9nXUU4gm_tM5huzKxjOmMGiuaz5aX-mKimqSgpfoFgpYwWPxGZy8ADvnt9r7eeO-l07_tmfPcHvvoX4WeGkaZtW_OEVYvDDKqBThSDPO0wv3cPT4U2Szf0lQDib1TvQxu7-cRbfWzX9n0sJgzFJLON4BvqJQYTs_QzyAJEsC8Cvi-LqrVeGOGZHuJ8RhPjY1EnC3H8XBUWN_iV6pXwT3qPTqc3LkYU-QM';

const PRIMARY_NAV_ITEMS = [
  { path: '/dashboard', label: 'Home', icon: 'home', matchPaths: ['/dashboard'] },
  { path: '/social-accounts', label: 'Manage All Accounts', icon: 'manage_accounts', showAccountBadge: true },
  { path: '/create-post', label: 'Create Post', icon: 'edit_square', matchPaths: ['/create-post'] },
  { path: '/content-library', label: 'Create', icon: 'lightbulb', matchPaths: ['/content-library', '/ai-caption-generator'] },
  { path: '/calendar', label: 'Publish', icon: 'calendar_month', showQueueBadge: true, matchPaths: ['/calendar', '/schedule-post'] },
  { path: '/comments-inbox', label: 'Community', icon: 'forum', matchPaths: ['/comments-inbox', '/ai-comment-assistant', '/automation'] },
  { path: '/account-analytics', label: 'Insights', icon: 'bar_chart', matchPaths: ['/account-analytics', '/post-analytics', '/best-time-to-post', '/ai-insights', '/reports'] },
];

export default function Sidebar({ isOpen, onToggle }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const { showToast } = useToast();

  const [newMenuOpen, setNewMenuOpen] = useState(false);
  const [orgMenuOpen, setOrgMenuOpen] = useState(false);
  const [helpSubmenuOpen, setHelpSubmenuOpen] = useState(false);
  const [betaFeatures, setBetaFeatures] = useState(() => {
    try {
      return localStorage.getItem('socialsync_beta_features') === 'true';
    } catch {
      return false;
    }
  });

  const newMenuRef = useRef(null);
  const orgMenuRef = useRef(null);

  const {
    accounts,
    homeSummary,
    connectChannelModal,
    openConnectChannelModal,
    closeConnectChannelModal,
    createPostModal,
    openCreatePostModal,
    closeCreatePostModal,
  } = useSocialAccounts();

  useEffect(() => {
    if (!newMenuOpen && !orgMenuOpen) return undefined;
    const handlePointerDown = (e) => {
      if (newMenuRef.current && !newMenuRef.current.contains(e.target)) {
        setNewMenuOpen(false);
      }
      if (orgMenuRef.current && !orgMenuRef.current.contains(e.target)) {
        setOrgMenuOpen(false);
        setHelpSubmenuOpen(false);
      }
    };
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        setNewMenuOpen(false);
        setOrgMenuOpen(false);
        setHelpSubmenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [newMenuOpen, orgMenuOpen]);

  const totalQueued =
    homeSummary?.queued_posts_count ??
    accounts.reduce((sum, a) => sum + (a.queued_count || 0), 0);
  const unreadNotifications = homeSummary?.unread_notifications_count ?? 0;
  const streakCount = homeSummary?.last_streak ?? 0;

  const uniqueAccountsCount = new Map(
    accounts.map((a) => [
      `${a.platform}:${(a.account_id || a.name || a.username || '').toLowerCase()}`,
      a,
    ])
  ).size;

  const isNavItemActive = (item) => {
    return (item.matchPaths || [item.path]).includes(location.pathname);
  };

  const handleLogout = () => {
    setOrgMenuOpen(false);
    logout();
    showToast('Logged out successfully', 'success');
    navigate('/login', { replace: true });
  };

  return (
    <>
      <aside
        className={`fixed left-3 top-3 h-[calc(100vh-1.5rem)] bg-surface-container-lowest/95 backdrop-blur-xl z-50 flex flex-col rounded-2xl border border-outline-variant/40 shadow-[0_8px_30px_rgba(24,24,48,0.08)] transition-all duration-200 ease-in-out ${isOpen
            ? 'w-[300px] translate-x-0'
            : 'w-[300px] -translate-x-[calc(100%+1.5rem)] lg:w-[76px] lg:translate-x-0'
          }`}
      >
        {/* Top Row: Expanded Logo+Streak+Bell OR Collapsed Logo w/ Streak Pill */}
        {isOpen ? (
          <div className="h-16 px-3.5 flex items-center justify-between border-b border-outline-variant/20 flex-shrink-0">
            <NavLink to="/dashboard" className="flex items-center gap-2 min-w-0">
              <img
                alt="SocialSync Logo"
                className="h-8 w-8 object-contain rounded-md flex-shrink-0"
                src={logo}
                onError={(e) => {
                  e.currentTarget.src = '/fallback-logo.png';
                }}
              />
              <span className="font-headline-md text-base font-bold tracking-tight text-on-surface truncate">
                SocialSync
              </span>
            </NavLink>

            <div className="flex items-center gap-1 flex-shrink-0">
              <StreakMenuButton align="sidebar" />
              <NavLink
                to="/notifications"
                title="Notifications"
                aria-label="Notifications"
                className={`relative w-8 h-8 rounded-lg flex items-center justify-center transition-colors ${location.pathname === '/notifications'
                    ? 'bg-primary/12 text-primary'
                    : 'text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high'
                  }`}
              >
                <span className="material-symbols-outlined text-[19px]">notifications</span>
                {unreadNotifications > 0 && (
                  <span className="absolute -top-0.5 -right-0.5 min-w-[15px] h-[15px] px-1 rounded-full bg-primary text-on-primary text-[9px] font-bold flex items-center justify-center">
                    {unreadNotifications}
                  </span>
                )}
              </NavLink>
            </div>
          </div>
        ) : (
          <div className="h-14 flex items-center justify-center flex-shrink-0 pt-2">
            <NavLink
              to="/dashboard"
              title={`SocialSync (${streakCount} week streak)`}
              className="relative flex items-center justify-center w-10 h-10 rounded-xl hover:bg-surface-container-high/60 transition-colors"
            >
              <img
                alt="SocialSync Logo"
                className="h-7 w-7 object-contain rounded-md"
                src={logo}
                onError={(e) => {
                  e.currentTarget.src = '/fallback-logo.png';
                }}
              />
              <span className="absolute -bottom-0.5 -right-0.5 min-w-[16px] h-4 px-1 rounded-full bg-surface-container-highest border border-outline-variant/40 text-on-surface text-[10px] font-bold flex items-center justify-center">
                {streakCount}
              </span>
            </NavLink>
          </div>
        )}

        {/* "+ New" CTA + Quick Action Popover */}
        <div
          ref={newMenuRef}
          className={`${isOpen ? 'px-3.5 pt-3.5 pb-2' : 'px-2 pt-2 pb-2 flex justify-center'} flex-shrink-0 relative`}
        >
          {isOpen ? (
            <button
              type="button"
              onClick={() => setNewMenuOpen((prev) => !prev)}
              aria-expanded={newMenuOpen}
              aria-haspopup="menu"
              className="w-full py-2.5 px-4 rounded-full bg-primary-container hover:bg-primary text-on-primary font-label-md text-sm font-bold transition-colors flex items-center justify-center gap-2 shadow-sm cursor-pointer"
            >
              <span className="material-symbols-outlined text-[19px]">add</span>
              <span>New</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setNewMenuOpen((prev) => !prev)}
              aria-expanded={newMenuOpen}
              aria-haspopup="menu"
              title="New Post or Channel"
              aria-label="New"
              className="w-10 h-10 rounded-xl bg-primary-container hover:bg-primary text-on-primary flex items-center justify-center shadow-sm transition-colors cursor-pointer"
            >
              <span className="material-symbols-outlined text-[21px]">add</span>
            </button>
          )}

          {newMenuOpen && (
            <div
              role="menu"
              aria-label="Quick create menu"
              className={`absolute w-[264px] rounded-2xl bg-surface-container-lowest border border-outline-variant/45 shadow-2xl p-2 z-[80] ${isOpen ? 'left-3.5 top-full mt-2' : 'left-full top-2 ml-2'
                }`}
            >
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setNewMenuOpen(false);
                  openCreatePostModal();
                }}
                className="w-full flex items-center gap-3 px-2.5 py-2.5 rounded-xl hover:bg-surface-container-high/80 transition-colors text-left cursor-pointer"
              >
                <span className="w-9 h-9 rounded-lg bg-[#5B8DEF]/15 text-[#4361EE] flex items-center justify-center flex-shrink-0">
                  <span className="material-symbols-outlined text-[20px]">article</span>
                </span>
                <span className="min-w-0">
                  <span className="block text-sm font-semibold text-on-surface leading-tight">
                    Post
                  </span>
                  <span className="block text-[11px] text-on-surface-variant leading-tight mt-0.5">
                    Publish content to a channel
                  </span>
                </span>
              </button>

              <div className="my-1.5 border-t border-outline-variant/25" />

              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setNewMenuOpen(false);
                  openConnectChannelModal(null);
                }}
                className="w-full flex items-center gap-3 px-2.5 py-2.5 rounded-xl hover:bg-surface-container-high/80 transition-colors text-left cursor-pointer"
              >
                <span className="w-9 flex items-center justify-center flex-shrink-0 text-on-surface-variant">
                  <span className="material-symbols-outlined text-[19px]">grid_view</span>
                </span>
                <span className="text-sm font-medium text-on-surface">
                  Connect a New Channel
                </span>
              </button>
            </div>
          )}
        </div>

        {/* Scrollable Pages Navigation (Expanded Full Sidebar OR Collapsed Mini-Rail) */}
        {!isOpen ? (
          <div className="flex-1 overflow-y-auto px-2 py-2 flex flex-col items-center">
            <nav className="space-y-1 flex flex-col items-center w-full">
              {PRIMARY_NAV_ITEMS.map((item) => {
                const isActive = isNavItemActive(item);
                const badgeDot =
                  (item.showQueueBadge && totalQueued > 0) ||
                  (item.showAccountBadge && uniqueAccountsCount > 0);
                return (
                  <NavLink
                    key={item.path}
                    to={item.path}
                    title={item.label}
                    aria-label={item.label}
                    className={`relative w-11 h-11 rounded-xl flex items-center justify-center transition-colors ${isActive
                        ? 'bg-primary/12 text-primary'
                        : 'text-on-surface-variant hover:bg-surface-container-high/70 hover:text-on-surface'
                      }`}
                  >
                    <span className="material-symbols-outlined text-[21px]">{item.icon}</span>
                    {badgeDot && (
                      <span className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-primary" />
                    )}
                  </NavLink>
                );
              })}
            </nav>
          </div>
        ) : (
          <div className="flex-1 overflow-y-auto px-4 py-1.5">
            {/* Primary Pages Navigation */}
            <nav className="space-y-1">
              {PRIMARY_NAV_ITEMS.map((item) => {
                const isActive = isNavItemActive(item);
                const countBadge = item.showQueueBadge
                  ? totalQueued
                  : item.showAccountBadge
                    ? uniqueAccountsCount
                    : null;
                return (
                  <NavLink
                    key={item.path}
                    to={item.path}
                    className={`flex items-center justify-between gap-3 px-3.5 py-2.5 rounded-xl transition-colors text-[14px] ${isActive
                        ? 'bg-primary/12 text-primary font-bold'
                        : 'text-on-surface-variant hover:bg-surface-container-high/70 hover:text-on-surface font-medium'
                      }`}
                  >
                    <span className="flex items-center gap-3 min-w-0">
                      <span className="material-symbols-outlined text-[20px]">{item.icon}</span>
                      <span className="truncate">{item.label}</span>
                    </span>
                    {countBadge !== null && (
                      <span
                        className={`px-2 py-0.5 rounded-md text-[11px] font-semibold ${isActive
                            ? 'bg-primary text-on-primary'
                            : 'bg-surface-container-high text-on-surface-variant'
                          }`}
                      >
                        {countBadge}
                      </span>
                    )}
                  </NavLink>
                );
              })}
            </nav>
          </div>
        )}

        {/* Footer Area: Workspace/Organization Popover + Collapse/Expand Toggle */}
        <div
          ref={orgMenuRef}
          className={`border-t border-outline-variant/20 bg-surface-container-low/40 rounded-b-2xl flex-shrink-0 relative ${isOpen
              ? 'px-3 py-2.5 flex items-center justify-between gap-2'
              : 'px-2 py-2.5 flex flex-col items-center gap-2'
            }`}
        >
          {orgMenuOpen && (
            <div
              role="menu"
              aria-label="Workspace and Account Menu"
              className={`absolute w-[252px] rounded-2xl bg-surface-container-lowest border border-outline-variant/45 shadow-2xl p-2 z-[85] ${isOpen ? 'left-3 bottom-full mb-2' : 'left-full bottom-2 ml-2'
                }`}
            >
              {/* Header: Email, Organization, Plan & Upgrade CTA (Matches Buffer media_1794378995584_d2798eb8.jpg) */}
              <div className="px-2 pt-1.5 pb-2.5">
                <p className="text-[11px] text-on-surface-variant truncate">
                  {user?.email || 'admin@socialsync.ai'}
                </p>
                <p className="text-sm font-bold text-on-surface truncate mt-0.5">
                  {user?.organization || user?.name || 'My organization'}
                </p>
                <p className="text-xs text-on-surface-variant mt-0.5">
                  {user?.role || 'Free plan'} · {uniqueAccountsCount} channel
                  {uniqueAccountsCount === 1 ? '' : 's'}
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setOrgMenuOpen(false);
                    setHelpSubmenuOpen(false);
                    navigate('/settings-profile');
                    showToast('Explore Creator & Team plans in Settings', 'info');
                  }}
                  className="mt-2.5 w-full py-2 px-3 rounded-xl border border-outline-variant/50 bg-surface-container-low hover:bg-primary/8 hover:border-primary/35 text-xs font-bold text-on-surface flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
                >
                  <span className="material-symbols-outlined text-[16px] text-primary">bolt</span>
                  <span>Upgrade Plan</span>
                </button>
              </div>

              <div className="my-1 border-t border-outline-variant/25" />

              {/* Core Organization Links */}
              <div className="space-y-0.5 py-0.5">
                <button
                  type="button"
                  onClick={() => {
                    setOrgMenuOpen(false);
                    setHelpSubmenuOpen(false);
                    navigate('/settings-profile');
                  }}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-xs font-medium text-on-surface hover:bg-surface-container-high/75 transition-colors cursor-pointer"
                >
                  <span className="flex items-center gap-2.5">
                    <span className="material-symbols-outlined text-[17px] text-on-surface-variant">settings</span>
                    <span>Settings</span>
                  </span>
                  <span className="w-2 h-2 rounded-full bg-amber-400" />
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setOrgMenuOpen(false);
                    setHelpSubmenuOpen(false);
                    navigate('/social-accounts');
                  }}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-xs font-medium text-on-surface hover:bg-surface-container-high/75 transition-colors cursor-pointer"
                >
                  <span className="flex items-center gap-2.5">
                    <span className="material-symbols-outlined text-[17px] text-on-surface-variant">grid_view</span>
                    <span>Channels</span>
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setOrgMenuOpen(false);
                    setHelpSubmenuOpen(false);
                    navigate('/settings-profile');
                  }}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-xs font-medium text-on-surface hover:bg-surface-container-high/75 transition-colors cursor-pointer"
                >
                  <span className="flex items-center gap-2.5">
                    <span className="material-symbols-outlined text-[17px] text-on-surface-variant">monetization_on</span>
                    <span>Plans and Billing</span>
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => setHelpSubmenuOpen((prev) => !prev)}
                  aria-expanded={helpSubmenuOpen}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-xs font-medium text-on-surface hover:bg-surface-container-high/75 transition-colors cursor-pointer"
                >
                  <span className="flex items-center gap-2.5">
                    <span className="material-symbols-outlined text-[17px] text-on-surface-variant">help</span>
                    <span>Help &amp; Support</span>
                  </span>
                  <span className="material-symbols-outlined text-[16px] text-on-surface-variant">
                    {helpSubmenuOpen ? 'expand_more' : 'chevron_right'}
                  </span>
                </button>

                {helpSubmenuOpen && (
                  <div className="mx-2 px-2.5 py-2 rounded-xl bg-surface-container-low border border-outline-variant/30 space-y-1 text-[11px] text-on-surface-variant">
                    <p className="font-semibold text-on-surface">Quick Support</p>
                    <p>Shortcut: Press Ctrl+B to collapse or expand the sidebar.</p>
                    <button
                      type="button"
                      onClick={() => {
                        setOrgMenuOpen(false);
                        setHelpSubmenuOpen(false);
                        showToast('Support team is reachable at support@socialsync.ai', 'info');
                      }}
                      className="text-primary font-semibold hover:underline cursor-pointer"
                    >
                      Contact Support →
                    </button>
                  </div>
                )}
              </div>

              <div className="my-1 border-t border-outline-variant/25" />

              {/* Developer & Extras */}
              <div className="space-y-0.5 py-0.5">
                <button
                  type="button"
                  onClick={() => {
                    setOrgMenuOpen(false);
                    setHelpSubmenuOpen(false);
                    navigate('/comments-inbox?tab=automation');
                  }}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-xs font-medium text-on-surface hover:bg-surface-container-high/75 transition-colors cursor-pointer"
                >
                  <span className="flex items-center gap-2.5">
                    <span className="material-symbols-outlined text-[17px] text-on-surface-variant">code</span>
                    <span>API</span>
                  </span>
                  <span className="px-1.5 py-0.5 rounded-md bg-primary/15 text-primary text-[10px] font-bold">
                    New
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setOrgMenuOpen(false);
                    setHelpSubmenuOpen(false);
                    navigate('/social-accounts');
                  }}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-xs font-medium text-on-surface hover:bg-surface-container-high/75 transition-colors cursor-pointer"
                >
                  <span className="flex items-center gap-2.5">
                    <span className="material-symbols-outlined text-[17px] text-on-surface-variant">apps</span>
                    <span>Apps &amp; Integrations</span>
                  </span>
                  <span className="material-symbols-outlined text-[16px] text-on-surface-variant">
                    chevron_right
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    const next = !betaFeatures;
                    setBetaFeatures(next);
                    try {
                      localStorage.setItem('socialsync_beta_features', String(next));
                    } catch {
                      // ignore storage error
                    }
                    showToast(next ? 'Beta Features enabled' : 'Beta Features turned off', 'info');
                  }}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-xs font-medium text-on-surface hover:bg-surface-container-high/75 transition-colors cursor-pointer"
                >
                  <span className="flex items-center gap-2.5">
                    <span className="material-symbols-outlined text-[17px] text-on-surface-variant">science</span>
                    <span>Beta Features</span>
                  </span>
                  <span
                    className={`px-1.5 py-0.5 rounded-md text-[10px] font-bold ${betaFeatures
                        ? 'bg-primary/15 text-primary'
                        : 'bg-surface-container-high text-on-surface-variant'
                      }`}
                  >
                    {betaFeatures ? 'On' : 'Off'}
                  </span>
                </button>

                <button
                  type="button"
                  onClick={async () => {
                    setOrgMenuOpen(false);
                    setHelpSubmenuOpen(false);
                    try {
                      await navigator.clipboard.writeText(`${window.location.origin}/login`);
                      showToast('Referral invite link copied to clipboard!', 'success');
                    } catch {
                      showToast('Share SocialSync with your team!', 'info');
                    }
                  }}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-xs font-medium text-on-surface hover:bg-surface-container-high/75 transition-colors cursor-pointer"
                >
                  <span className="flex items-center gap-2.5">
                    <span className="material-symbols-outlined text-[17px] text-on-surface-variant">card_giftcard</span>
                    <span>Refer a Friend</span>
                  </span>
                </button>
              </div>

              <div className="my-1 border-t border-outline-variant/25" />

              {/* Footer Logout */}
              <div className="pt-0.5">
                <button
                  type="button"
                  onClick={handleLogout}
                  className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-xl text-xs font-semibold text-error hover:bg-error/10 transition-colors cursor-pointer"
                >
                  <span className="material-symbols-outlined text-[17px]">logout</span>
                  <span>Log out</span>
                </button>
              </div>
            </div>
          )}

          {isOpen ? (
            <>
              <button
                type="button"
                onClick={() => setOrgMenuOpen((p) => !p)}
                aria-expanded={orgMenuOpen}
                aria-haspopup="menu"
                className="flex items-center gap-2.5 min-w-0 flex-1 p-1.5 rounded-xl hover:bg-surface-container-high/70 transition-colors text-left cursor-pointer"
              >
                <img
                  alt="Profile"
                  className="w-8 h-8 rounded-lg object-cover flex-shrink-0"
                  src={user?.avatar || AVATAR_URL}
                  onError={(e) => {
                    e.currentTarget.src = AVATAR_URL;
                  }}
                />
                <div className="min-w-0">
                  <p className="text-xs font-bold text-on-surface truncate">
                    {user?.organization || user?.name || 'My organization'}
                  </p>
                  <p className="text-[11px] text-on-surface-variant truncate">
                    {user?.role || 'Creator Plan'}
                  </p>
                </div>
              </button>

              {/* Bottom-right Sidebar Toggle Button (Matches Buffer bottom-right [|<] icon) */}
              <button
                type="button"
                onClick={onToggle}
                className="p-2 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high transition-colors cursor-pointer flex items-center justify-center flex-shrink-0"
                title="Collapse Sidebar (Ctrl+B)"
                aria-label="Collapse Sidebar"
              >
                <span className="material-symbols-outlined text-[19px]">dock_to_right</span>
              </button>
            </>
          ) : (
            <>
              {/* Mini-Rail Expand Toggle stacked above Avatar (Matches media_1794379280641_3dbd46f4.png) */}
              <button
                type="button"
                onClick={onToggle}
                className="w-10 h-9 rounded-xl text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high transition-colors cursor-pointer flex items-center justify-center"
                title="Expand Sidebar (Ctrl+B)"
                aria-label="Expand Sidebar"
              >
                <span className="material-symbols-outlined text-[19px]">dock_to_left</span>
              </button>

              <button
                type="button"
                onClick={() => setOrgMenuOpen((p) => !p)}
                aria-expanded={orgMenuOpen}
                aria-haspopup="menu"
                title={user?.organization || user?.name || 'Account Menu'}
                className="p-0.5 rounded-xl hover:ring-2 hover:ring-primary/35 transition-all cursor-pointer"
              >
                <img
                  alt="Profile"
                  className="w-9 h-9 rounded-xl object-cover"
                  src={user?.avatar || AVATAR_URL}
                  onError={(e) => {
                    e.currentTarget.src = AVATAR_URL;
                  }}
                />
              </button>
            </>
          )}
        </div>
      </aside>

      <ConnectChannelModal
        isOpen={connectChannelModal.isOpen}
        initialPlatform={connectChannelModal.initialPlatform}
        onClose={closeConnectChannelModal}
        onOpenBulkLookup={() => navigate('/social-accounts')}
      />

      <CreatePostModal
        modalState={createPostModal}
        onClose={closeCreatePostModal}
      />
    </>
  );
}
