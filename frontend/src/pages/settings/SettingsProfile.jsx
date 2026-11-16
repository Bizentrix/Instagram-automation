import { initialsAvatar } from '../../config/avatar';
import PageHeader from '../../components/common/PageHeader';
import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { useSocialAccounts } from '../../context/SocialAccountsContext';

const DEFAULT_AVATAR = initialsAvatar('SocialSync');

export default function SettingsProfile() {
  const { user, logout } = useAuth();
  const { accounts } = useSocialAccounts();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [profileName, setProfileName] = useState(user?.name || '');
  const [avatarUrl, setAvatarUrl] = useState(user?.avatar || '');
  const [organizationName, setOrganizationName] = useState('My Organization');
  const [planTier, setPlanTier] = useState('Creator Plan');
  const [brandVoice, setBrandVoice] = useState('');
  const [metaAppId, setMetaAppId] = useState('');
  const [members, setMembers] = useState([]);
  const [isSaving, setIsSaving] = useState(false);
  const [notification, setNotification] = useState('');

  // Team Invite Form State
  const [showInviteModal, setShowInviteModal] = useState(false);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteName, setInviteName] = useState('');
  const [inviteRole, setInviteRole] = useState('editor');
  const [isInviting, setIsInviting] = useState(false);

  // Security / Password State
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [isUpdatingPassword, setIsUpdatingPassword] = useState(false);

  const refreshWorkspaceData = async () => {
    try {
      const { data } = await api.get('/api/auth/team/');
      const org = data?.organization || {};
      const teamList = Array.isArray(data?.members) ? data.members : [];
      setOrganizationName(org.name || 'My Organization');
      setPlanTier(org.plan || 'Creator Plan');
      setBrandVoice(org.brand_voice || '');
      setMetaAppId(data?.meta_app_id || '');
      setMembers(teamList);
    } catch {
      showToast('Failed to load workspace settings', 'error');
    }
  };

  useEffect(() => {
    let isMounted = true;
    api.get('/api/auth/team/')
      .then(({ data }) => {
        if (!isMounted) return;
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
      })
      .catch(() => {
        if (!isMounted) return;
        showToast('Failed to load workspace settings', 'error');
      });

    return () => {
      isMounted = false;
    };
  }, [showToast, user?.name]);

  const handleSaveWorkspace = async (e) => {
    e.preventDefault();
    setIsSaving(true);
    try {
      const { data } = await api.patch('/api/auth/team/', {
        profile_name: profileName.trim(),
        organization_name: organizationName.trim(),
        brand_voice: brandVoice.trim(),
      });
      if (avatarUrl) {
        await api.patch('/api/auth/profile/', { avatar_url: avatarUrl.trim() });
      }
      if (data?.organization?.name) setOrganizationName(data.organization.name);
      if (data?.organization?.brand_voice !== undefined) {
        setBrandVoice(data.organization.brand_voice);
      }
      setNotification('Workspace, profile, and brand voice saved!');
      showToast('Settings saved successfully!', 'success');
      setTimeout(() => setNotification(''), 3500);
      await refreshWorkspaceData();
    } catch (err) {
      showToast(err.response?.data?.detail || 'Failed to save workspace settings', 'error');
    } finally {
      setIsSaving(false);
    }
  };

  const handleInviteMember = async (e) => {
    e.preventDefault();
    if (!inviteEmail.trim()) {
      showToast('Please enter an email address', 'error');
      return;
    }
    setIsInviting(true);
    try {
      const res = await api.post('/api/auth/team/', {
        email: inviteEmail.trim(),
        name: inviteName.trim(),
        role: inviteRole,
      });
      if (res.data?.dev_invite_url) {
        // No email server configured (development): copy the set-password link so it can be shared manually.
        try {
          await navigator.clipboard.writeText(res.data.dev_invite_url);
        } catch {
          /* clipboard not available */
        }
        showToast(`Added ${inviteEmail}. No email server is set up, so the invite link was copied to your clipboard (also printed in the backend console).`, 'success');
      } else {
        showToast(
          res.data?.invite_sent
            ? `Invite email sent to ${inviteEmail} — they can set a password from the link.`
            : `${inviteEmail} added to ${organizationName}.`,
          'success'
        );
      }
      setInviteEmail('');
      setInviteName('');
      setInviteRole('editor');
      setShowInviteModal(false);
      await refreshWorkspaceData();
    } catch (err) {
      showToast(err.response?.data?.detail || 'Failed to invite team member', 'error');
    } finally {
      setIsInviting(false);
    }
  };

  const handleRemoveMember = async (memberId, memberName) => {
    if (!window.confirm(`Are you sure you want to remove ${memberName || 'this member'}?`)) {
      return;
    }
    try {
      await api.delete('/api/auth/team/', { params: { id: memberId } });
      showToast('Team member removed', 'success');
      await refreshWorkspaceData();
    } catch (err) {
      showToast(err.response?.data?.detail || 'Failed to remove member', 'error');
    }
  };

  const handleUpdatePassword = async (e) => {
    e.preventDefault();
    if (!currentPassword) {
      showToast('Please enter your current password', 'error');
      return;
    }
    if (newPassword.length < 8) {
      showToast('New password must be at least 8 characters', 'error');
      return;
    }
    if (newPassword !== confirmPassword) {
      showToast('New passwords do not match', 'error');
      return;
    }

    setIsUpdatingPassword(true);
    try {
      await api.patch('/api/auth/profile/', {
        current_password: currentPassword,
        new_password: newPassword,
      });
      showToast('Password updated successfully!', 'success');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
    } catch (err) {
      showToast(err.response?.data?.detail || 'Failed to update password', 'error');
    } finally {
      setIsUpdatingPassword(false);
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

  const getRoleBadge = (role) => {
    switch (role?.toLowerCase()) {
      case 'owner':
        return 'bg-primary-container text-on-primary';
      case 'editor':
        return 'bg-tertiary-fixed text-on-tertiary-fixed';
      case 'analyst':
        return 'bg-secondary-fixed text-on-secondary-fixed-variant';
      default:
        return 'bg-surface-container text-on-surface';
    }
  };

  return (
    <div className="flex flex-col w-full space-y-space-xl max-w-5xl">
      <PageHeader title="Settings" subtitle={<>Your profile, the {organizationName} workspace, brand voice for AI and team members.</>} />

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
              src={avatarUrl || user?.avatar || DEFAULT_AVATAR}
              onError={(e) => { e.currentTarget.src = initialsAvatar(profileName || user?.name); }}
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

          <div>
            <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
              Avatar Image URL
            </label>
            <input
              type="url"
              value={avatarUrl}
              onChange={(e) => setAvatarUrl(e.target.value)}
              placeholder="https://images.unsplash.com/... or paste image URL"
              className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
            />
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
                Saved to your workspace preferences for AI captions, insights, and replies
              </p>
            </div>
            <span className="px-2.5 py-0.5 rounded-full bg-secondary-fixed text-on-secondary-fixed-variant font-label-sm text-label-sm font-semibold">
              Saved
            </span>
          </div>

          <textarea
            rows={3}
            value={brandVoice}
            onChange={(e) => setBrandVoice(e.target.value)}
            placeholder="Describe your tone, target audience, words to avoid, and preferred CTA style..."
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

      {/* Team Member Management Section */}
      <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-5">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold flex items-center gap-2">
              <span className="material-symbols-outlined text-[22px] text-primary">group</span>
              <span>Team Members &amp; Roles</span>
              <span className="px-2 py-0.5 rounded-full bg-surface-container text-on-surface-variant font-label-sm text-label-sm font-bold">
                {members.length}
              </span>
            </h2>
            <p className="font-caption text-caption text-on-surface-variant">
              Manage operators, editors, and analysts with role-based access control.
            </p>
          </div>

          <button
            type="button"
            onClick={() => setShowInviteModal(!showInviteModal)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-colors cursor-pointer"
          >
            <span className="material-symbols-outlined text-[18px]">
              {showInviteModal ? 'close' : 'person_add'}
            </span>
            <span>{showInviteModal ? 'Cancel' : 'Invite Member'}</span>
          </button>
        </div>

        {/* Inline Invite Form */}
        {showInviteModal && (
          <form
            onSubmit={handleInviteMember}
            className="p-4 rounded-xl border border-primary-container/40 bg-surface-container-low/40 space-y-3"
          >
            <h3 className="font-label-md text-label-md text-on-surface font-bold">
              Invite a New Team Member
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block font-label-sm text-label-sm text-on-surface font-medium mb-1">
                  Full Name
                </label>
                <input
                  type="text"
                  placeholder="e.g. Alex Rivera"
                  value={inviteName}
                  onChange={(e) => setInviteName(e.target.value)}
                  className="w-full p-2 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
                />
              </div>

              <div>
                <label className="block font-label-sm text-label-sm text-on-surface font-medium mb-1">
                  Email Address *
                </label>
                <input
                  type="email"
                  required
                  placeholder="alex@agency.com"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  className="w-full p-2 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
                />
              </div>

              <div>
                <label className="block font-label-sm text-label-sm text-on-surface font-medium mb-1">
                  Access Role
                </label>
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value)}
                  className="w-full p-2 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary cursor-pointer"
                >
                  <option value="editor">Editor (Publishing &amp; Schedules)</option>
                  <option value="analyst">Analyst (Insights &amp; Reports)</option>
                  <option value="owner">Owner (Full Admin Access)</option>
                </select>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setShowInviteModal(false)}
                className="px-3 py-1.5 rounded-lg border border-outline-variant/30 hover:bg-surface-container text-on-surface font-label-md text-label-md font-semibold cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isInviting}
                className="px-4 py-1.5 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary cursor-pointer disabled:opacity-50"
              >
                {isInviting ? 'Inviting...' : 'Add Team Member'}
              </button>
            </div>
          </form>
        )}

        {/* Member Roster List */}
        <div className="divide-y divide-outline-variant/20 border border-outline-variant/20 rounded-xl overflow-hidden">
          {members.map((m) => {
            const isOwner = m.role === 'owner';
            const ownerCount = members.filter((x) => x.role === 'owner').length;
            const canDelete = !(isOwner && ownerCount <= 1);

            return (
              <div
                key={m.id}
                className="p-3.5 flex items-center justify-between bg-surface-container-lowest hover:bg-surface-container-low/30 transition-colors"
              >
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-full bg-surface-container flex items-center justify-center font-bold text-primary font-label-md text-label-md">
                    {(m.name || m.username || 'U')[0].toUpperCase()}
                  </div>
                  <div>
                    <p className="font-label-md text-label-md font-bold text-on-surface">
                      {m.name || m.username}
                    </p>
                    <p className="font-caption text-caption text-on-surface-variant">
                      {m.email}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-3">
                  <span
                    className={`px-2.5 py-0.5 rounded-full font-label-sm text-label-sm font-semibold capitalize ${getRoleBadge(
                      m.role
                    )}`}
                  >
                    {m.role_label || m.role}
                  </span>

                  <button
                    type="button"
                    onClick={() => handleRemoveMember(m.id, m.name || m.email)}
                    disabled={!canDelete}
                    title={
                      canDelete
                        ? 'Remove member from workspace'
                        : 'Cannot remove the last owner'
                    }
                    className="p-1.5 rounded-lg text-on-surface-variant hover:text-error hover:bg-error-container/20 transition-colors disabled:opacity-30 disabled:cursor-not-allowed cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[18px]">delete</span>
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Security & Password Change Section */}
      <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-4">
        <div>
          <h2 className="font-headline-md text-headline-md text-on-surface font-bold flex items-center gap-2">
            <span className="material-symbols-outlined text-[20px] text-primary">lock</span>
            <span>Security &amp; Password</span>
          </h2>
          <p className="font-caption text-caption text-on-surface-variant">
            Update your account password stored securely with PBKDF2 hash encryption.
          </p>
        </div>

        <form onSubmit={handleUpdatePassword} className="space-y-3 max-w-xl">
          <div>
            <label className="block font-label-sm text-label-sm text-on-surface font-medium mb-1">
              Current Password
            </label>
            <input
              type="password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              placeholder="Enter current password"
              className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-label-sm text-label-sm text-on-surface font-medium mb-1">
                New Password
              </label>
              <input
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="At least 6 characters"
                className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
              />
            </div>
            <div>
              <label className="block font-label-sm text-label-sm text-on-surface font-medium mb-1">
                Confirm New Password
              </label>
              <input
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter new password"
                className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
              />
            </div>
          </div>

          <div className="pt-1">
            <button
              type="submit"
              disabled={isUpdatingPassword}
              className="px-4 py-2 rounded-lg bg-surface-container text-on-surface hover:bg-surface-container-high font-label-md text-label-md font-semibold transition-colors cursor-pointer disabled:opacity-50"
            >
              {isUpdatingPassword ? 'Updating Password...' : 'Update Password'}
            </button>
          </div>
        </form>
      </div>

      {/* Meta API & Subscription Plan */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-space-lg">
        <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-3">
          <div className="flex items-center gap-2">
            <span className="material-symbols-outlined text-[20px] text-primary">api</span>
            <h3 className="font-headline-md text-headline-md text-on-surface font-bold">
              Meta connection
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
              <strong className="text-on-surface font-mono">/api/accounts/callback/meta/</strong>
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
                {metaAppId ? 'Configured' : 'Live Mode'}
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
