import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { useSocialAccounts } from '../../context/SocialAccountsContext';

const DEFAULT_AVATAR =
  'https://lh3.googleusercontent.com/aida-public/AB6AXuCv0ZB9nXUU4gm_tM5huzKxjOmMGiuaz5aX-mKimqSgpfoFgpYwWPxGZy8ADvnt9r7eeO-l07_tmfPcHvvoX4WeGkaZtW_OEVYvDDKqBThSDPO0wv3cPT4U2Szf0lQDib1TvQxu7-cRbfWzX9n0sJgzFJLON4BvqJQYTs_QzyAJEsC8Cvi-LqrVeGOGZHuJ8RhPjY1EnC3H8XBUWN_iV6pXwT3qPTqc3LkYU-QM';

export default function SettingsProfile() {
  const { user, logout } = useAuth();
  const { accounts } = useSocialAccounts();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [profileName, setProfileName] = useState(user?.name || '');
  const [organizationName, setOrganizationName] = useState('My Organization');
  const [planTier, setPlanTier] = useState('Creator Plan');
  const [brandVoice, setBrandVoice] = useState('');
  const [metaAppId, setMetaAppId] = useState('');
  const [members, setMembers] = useState([]);
  const [isSaving, setIsSaving] = useState(false);
  const [notification, setNotification] = useState('');

  const loadWorkspaceData = useCallback(async () => {
    try {
      const { data } = await api.get('/api/auth/team/');
      const org = data?.organization || {};
      const teamList = Array.isArray(data?.members) ? data.members : [];
      setOrganizationName(org.name || 'My Organization');
      setPlanTier(org.plan || 'Creator Plan');
      setBrandVoice(org.brand_voice || '');
      setMetaAppId(data?.meta_app_id || '');
      setMembers(teamList);

      const ownerOrFirst = teamList.find((m) => m.role === 'owner') || teamList[0];
      const fallbackName = user?.name || ownerOrFirst?.name || '';
      if (fallbackName) {
        setProfileName((prev) => prev || fallbackName);
      }
    } catch {
      showToast('Failed to load workspace settings', 'error');
    }
  }, [showToast, user?.name]);

  useEffect(() => {
    loadWorkspaceData();
  }, [loadWorkspaceData]);

  const handleSaveWorkspace = async (e) => {
    e.preventDefault();
    setIsSaving(true);
    try {
      const { data } = await api.patch('/api/auth/team/', {
        profile_name: profileName.trim(),
        organization_name: organizationName.trim(),
        brand_voice: brandVoice.trim(),
      });
      if (data?.organization?.name) setOrganizationName(data.organization.name);
      if (data?.organization?.brand_voice !== undefined) {
        setBrandVoice(data.organization.brand_voice);
      }
      setNotification('Workspace, profile, and brand voice saved to PostgreSQL!');
      showToast('Settings saved successfully!', 'success');
      setTimeout(() => setNotification(''), 3500);
      await loadWorkspaceData();
    } catch (err) {
      showToast(err.response?.data?.detail || 'Failed to save workspace settings', 'error');
    } finally {
      setIsSaving(false);
    }
  };

  const handleSignOut = () => {
    try {
      logout();
      showToast('Logged out successfully', 'success');
      navigate('/login', { replace: true });
    } catch (err) {
      console.error('Sign out error:', err);
      showToast('Failed to sign out. Please try again.', 'error');
    }
  };

  const activeOwner = members.find((m) => m.role === 'owner') || members[0];
  const displayEmail = user?.email || activeOwner?.email || 'Not signed in';

  return (
    <div className="flex flex-col w-full space-y-space-xl max-w-5xl mx-auto">
      <div>
        <h1 className="font-headline-xl text-headline-xl text-on-surface tracking-tight font-bold">
          Settings &amp; Profile
        </h1>
        <p className="font-body-md text-body-md text-on-surface-variant">
          Manage {organizationName} workspace members, brand voice AI guidelines, and Meta API configuration.
        </p>
      </div>

      {notification && (
        <div className="p-3.5 rounded-xl bg-tertiary-fixed text-on-tertiary-fixed font-label-md text-label-md flex items-center gap-2 shadow-xs">
          <span className="material-symbols-outlined text-[18px]">check_circle</span>
          <span>{notification}</span>
        </div>
      )}

      {/* User Profile & Organization Identity + Brand Voice Form */}
      <form onSubmit={handleSaveWorkspace} className="space-y-space-xl">
        <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-5">
          <h2 className="font-headline-md text-headline-md text-on-surface font-bold">
            User Profile &amp; Workspace Identity
          </h2>

          <div className="flex items-center gap-4">
            <img
              alt="Avatar"
              className="w-16 h-16 rounded-full object-cover ring-2 ring-primary-container"
              src={user?.avatar || DEFAULT_AVATAR}
            />
            <div>
              <p className="font-label-md text-label-md font-bold text-on-surface">
                {profileName || activeOwner?.name || 'Workspace Owner'}
              </p>
              <p className="font-caption text-caption text-on-surface-variant">{displayEmail}</p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
                Display Name
              </label>
              <input
                type="text"
                value={profileName}
                onChange={(e) => setProfileName(e.target.value)}
                placeholder="Your display name"
                className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
              />
            </div>

            <div>
              <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
                Organization Name
              </label>
              <input
                type="text"
                value={organizationName}
                onChange={(e) => setOrganizationName(e.target.value)}
                className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
              />
            </div>

            <div>
              <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
                Primary Email
              </label>
              <input
                type="email"
                disabled
                value={displayEmail}
                className="w-full p-2.5 rounded-lg border border-outline-variant/20 bg-surface-container-low text-on-surface-variant font-body-sm text-body-sm cursor-not-allowed"
              />
            </div>
          </div>
        </div>

        {/* Brand Voice AI Guidelines */}
        <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-4">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h2 className="font-headline-md text-headline-md text-on-surface font-bold flex items-center gap-2">
                <span>Brand Voice AI Guidelines</span>
                <span className="material-symbols-outlined text-[18px] text-primary">auto_awesome</span>
              </h2>
              <p className="font-caption text-caption text-on-surface-variant">
                Saved directly to PostgreSQL Organization preferences for AI captions and replies
              </p>
            </div>
            <span className="px-2.5 py-0.5 rounded-full bg-secondary-fixed text-on-secondary-fixed-variant font-label-sm text-label-sm font-semibold">
              Persisted in DB
            </span>
          </div>

          <textarea
            rows={3}
            value={brandVoice}
            onChange={(e) => setBrandVoice(e.target.value)}
            placeholder="Describe your tone, audience, words to avoid, and preferred CTA style..."
            className="w-full p-3 rounded-xl border border-outline-variant/30 bg-surface-container-low/30 text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary"
          />

          <div className="flex items-center justify-between pt-1">
            <button
              type="submit"
              disabled={isSaving}
              className="px-4 py-2 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary shadow-xs cursor-pointer disabled:opacity-50"
            >
              {isSaving ? 'Saving...' : 'Save Profile & Brand Voice'}
            </button>
            <button
              type="button"
              onClick={handleSignOut}
              className="px-3 py-2 rounded-lg text-error hover:bg-error-container/30 font-label-md text-label-md font-semibold cursor-pointer transition-colors"
            >
              Sign Out
            </button>
          </div>
        </div>
      </form>

      {/* Meta API & Subscription Plan */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-space-lg">
        <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-3">
          <div className="flex items-center gap-2">
            <span className="material-symbols-outlined text-[20px] text-primary">api</span>
            <h3 className="font-headline-md text-headline-md text-on-surface font-bold">
              Meta Graph API Settings
            </h3>
          </div>
          <div className="space-y-2 text-body-sm text-on-surface-variant">
            <p className="flex justify-between">
              <span>App ID:</span>
              <strong className="text-on-surface font-mono">
                {metaAppId || 'Not configured'}
              </strong>
            </p>
            <p className="flex justify-between">
              <span>OAuth Callback:</span>
              <strong className="text-on-surface font-mono">/api/social-accounts/connect/callback/</strong>
            </p>
            <p className="flex justify-between">
              <span>Integration Status:</span>
              <span
                className={`px-2 py-0.5 rounded font-bold text-caption ${
                  metaAppId
                    ? 'bg-tertiary-fixed text-on-tertiary-fixed'
                    : 'bg-surface-container text-on-surface-variant'
                }`}
              >
                {metaAppId ? 'Configured' : 'Reminder Mode Only'}
              </span>
            </p>
          </div>
        </div>

        <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-3">
          <div className="flex items-center gap-2">
            <span className="material-symbols-outlined text-[20px] text-tertiary">workspace_premium</span>
            <h3 className="font-headline-md text-headline-md text-on-surface font-bold">
              Plan &amp; Channels
            </h3>
          </div>
          <div className="space-y-2 text-body-sm text-on-surface-variant">
            <p className="flex justify-between">
              <span>Subscription Tier:</span>
              <span className="px-2 py-0.5 rounded-full bg-primary-container text-on-primary font-bold text-caption">
                {planTier}
              </span>
            </p>
            <p className="flex justify-between">
              <span>Connected Channels:</span>
              <strong className="text-on-surface">{accounts.length} Active</strong>
            </p>
            <p className="flex justify-between">
              <span>Database Storage:</span>
              <strong className="text-tertiary">PostgreSQL Live</strong>
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
