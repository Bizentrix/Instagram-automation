import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Navigate } from 'react-router-dom';
import api from '../../services/api';
import PageHeader from '../../components/common/PageHeader';
import AccountAvatars from '../../components/common/AccountAvatars';
import { ChannelBrandIcon } from '../../config/channelsConfig';
import { accountLabel } from '../../config/accountLabel';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';

const errorText = (err, fallback) => {
  const d = err?.response?.data;
  if (!d) return fallback;
  if (typeof d === 'string') return fallback;
  return d.detail || d.error || Object.values(d).flat().join(' ') || fallback;
};

const toAvatarAccount = (a) => ({ ...a, avatar: a.profile_picture_url || '' });

const initials = (name) =>
  String(name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('') || '?';

const EMPTY_FORM = { name: '', username: '', email: '', password: '', role: 'member', account_ids: [] };

function randomPassword() {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789';
  const bytes = new Uint32Array(10);
  window.crypto.getRandomValues(bytes);
  const body = Array.from(bytes, (b) => chars[b % chars.length]).join('');
  return `${body.slice(0, 5)}#${body.slice(5)}`;
}

function UserModal({ open, user, accounts, onClose, onSaved }) {
  const isEdit = Boolean(user);
  const { showToast } = useToast();
  const [form, setForm] = useState(EMPTY_FORM);
  const [showPw, setShowPw] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!open) return;
    setError('');
    setShowPw(false);
    setForm(
      user
        ? {
          name: user.name || '', username: user.username || '', email: user.email || '', password: '', role: user.role,
          // ignore accounts that are no longer connected
          account_ids: (user.account_ids || []).filter((id) => accounts.some((a) => a.id === id)),
        }
        : EMPTY_FORM,
    );
  }, [open, user]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!open) return null;

  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const toggleAccount = (id) =>
    setForm((f) => ({
      ...f,
      account_ids: f.account_ids.includes(id) ? f.account_ids.filter((x) => x !== id) : [...f.account_ids, id],
    }));
  // quick check before saving: the server refuses short, all-number and very common passwords
  const pwHint = (() => {
    const pw = form.password || '';
    if (!pw) return '';
    if (pw.length < 8) return 'Too short: use at least 8 characters.';
    if (/^\d+$/.test(pw)) return 'Use letters too, not only numbers.';
    const common = ['password', 'admin', 'qwerty', '123456', 'welcome', 'letmein', 'abc123', 'iloveyou', 'monkey', 'dragon'];
    const low = pw.toLowerCase();
    if (common.some((c) => low.includes(c)) && pw.length < 12) return 'Too easy to guess (like “admin123”). Press Generate or mix words, numbers and symbols.';
    if (form.username && low.includes(form.username.toLowerCase())) return 'Don’t use the username in the password.';
    return '';
  })();
  const allSelected = accounts.length > 0 && form.account_ids.length === accounts.length;

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    if (!form.username.trim()) return setError('Enter a username.');
    if (!isEdit && !form.password) return setError('Set a password for the user.');
    setBusy(true);
    const payload = {
      name: form.name.trim(),
      username: form.username.trim(),
      email: form.email.trim(),
      role: form.role,
      account_ids: form.role === 'admin' ? [] : form.account_ids,
    };
    if (form.password) payload.password = form.password;
    try {
      const res = isEdit
        ? await api.patch(`/api/auth/admin/users/${user.id}/`, payload)
        : await api.post('/api/auth/admin/users/', payload);
      showToast(
        isEdit
          ? `${res.data.name} updated${form.password ? ' — new password saved' : ''}.`
          : `${res.data.name} can now log in with username "${res.data.username}".`,
        'success',
      );
      onSaved(res.data);
    } catch (err) {
      const msg = errorText(err, 'Could not save this user.');
      setError(msg);
      showToast(msg, 'error');
      // the form scrolls; bring the message (or the password box) into view so it isn't missed
      setTimeout(() => {
        const target = /password/i.test(msg) ? document.getElementById('admin-user-password') : document.getElementById('admin-user-error');
        target?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        if (/password/i.test(msg)) target?.focus();
      }, 50);
    } finally {
      setBusy(false);
    }
  };

  const inputClass =
    'w-full h-10 px-3 rounded-lg border border-outline-variant/60 bg-surface-container-lowest text-sm text-on-surface focus:outline-none focus:ring-2 focus:ring-primary/40 focus:border-primary';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-black/40" onClick={busy ? undefined : onClose} />
      <form
        onSubmit={submit}
        className="relative w-full max-w-xl max-h-[92vh] overflow-y-auto rounded-2xl bg-surface-container-lowest shadow-xl border border-outline-variant/30"
      >
        <div className="sticky top-0 z-10 bg-surface-container-lowest px-6 pt-5 pb-3 border-b border-outline-variant/25 flex items-center justify-between">
          <h2 className="text-lg font-bold text-on-surface">{isEdit ? `Edit ${user.name}` : 'Add user'}</h2>
          <button type="button" onClick={onClose} className="w-8 h-8 rounded-lg hover:bg-surface-container flex items-center justify-center cursor-pointer" aria-label="Close">
            <span className="material-symbols-outlined text-[20px]">close</span>
          </button>
        </div>

        <div className="px-6 py-5 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="block">
              <span className="block text-xs font-semibold text-on-surface mb-1">Full name</span>
              <input className={inputClass} value={form.name} onChange={(e) => set('name', e.target.value)} placeholder="Full name" />
            </label>
            <label className="block">
              <span className="block text-xs font-semibold text-on-surface mb-1">Username <span className="text-error">*</span></span>
              <input className={inputClass} value={form.username} onChange={(e) => set('username', e.target.value)} placeholder="Login username" autoComplete="off" />
            </label>
            <label className="block sm:col-span-2">
              <span className="block text-xs font-semibold text-on-surface mb-1">Email <span className="font-normal text-on-surface-variant">(optional — they can log in with either)</span></span>
              <input className={inputClass} type="email" value={form.email} onChange={(e) => set('email', e.target.value)} placeholder="name@company.com" autoComplete="off" />
            </label>
            <div className="sm:col-span-2">
              <span className="block text-xs font-semibold text-on-surface mb-1">
                {isEdit ? 'Reset password' : 'Password'} {!isEdit && <span className="text-error">*</span>}
                {isEdit && <span className="font-normal text-on-surface-variant"> (leave blank to keep the current one)</span>}
              </span>
              <div className="flex gap-2">
                <div className="relative flex-1">
                  <input
                    className={`${inputClass} pr-10`}
                    id="admin-user-password"
                    type={showPw ? 'text' : 'password'}
                    value={form.password}
                    onChange={(e) => set('password', e.target.value)}
                    placeholder={isEdit ? 'New password' : 'At least 8 characters'}
                    autoComplete="new-password"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPw((v) => !v)}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-on-surface-variant hover:text-on-surface cursor-pointer"
                    aria-label={showPw ? 'Hide password' : 'Show password'}
                  >
                    <span className="material-symbols-outlined text-[18px]">{showPw ? 'visibility_off' : 'visibility'}</span>
                  </button>
                </div>
                <button
                  type="button"
                  onClick={() => { set('password', randomPassword()); setShowPw(true); }}
                  className="h-10 px-3 rounded-lg border border-outline-variant/50 text-xs font-semibold text-on-surface hover:bg-surface-container cursor-pointer whitespace-nowrap"
                >
                  Generate
                </button>
              </div>
              {form.password && pwHint && (
                <p className="mt-1 text-[11px] text-amber-700 flex items-center gap-1">
                  <span className="material-symbols-outlined text-[14px]">warning</span>{pwHint}
                </p>
              )}
              {error && /password/i.test(error) && (
                <p className="mt-1 text-[11.5px] text-error font-medium">{error}</p>
              )}
              {form.password && showPw && !pwHint && (
                <p className="mt-1 text-[11px] text-on-surface-variant">Share this password with the user privately.</p>
              )}
            </div>
          </div>

          <div>
            <span className="block text-xs font-semibold text-on-surface mb-1.5">Role</span>
            <div className="grid grid-cols-2 gap-2">
              {[
                { id: 'member', title: 'Member', desc: 'Posts only to the accounts you assign', icon: 'person' },
                { id: 'admin', title: 'Admin', desc: 'All accounts, connects channels, manages users', icon: 'admin_panel_settings' },
              ].map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => set('role', r.id)}
                  disabled={isEdit && user.is_self}
                  className={`text-left p-3 rounded-xl border transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-60 ${
                    form.role === r.id ? 'border-primary bg-primary/8 ring-1 ring-primary/40' : 'border-outline-variant/45 hover:bg-surface-container'
                  }`}
                >
                  <span className="flex items-center gap-1.5 text-sm font-bold text-on-surface">
                    <span className="material-symbols-outlined text-[18px] text-primary">{r.icon}</span>
                    {r.title}
                  </span>
                  <span className="block mt-0.5 text-[11.5px] text-on-surface-variant leading-snug">{r.desc}</span>
                </button>
              ))}
            </div>
          </div>

          {form.role === 'member' ? (
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-xs font-semibold text-on-surface">
                  Accounts this user can use <span className="font-normal text-on-surface-variant">({form.account_ids.length} of {accounts.length})</span>
                </span>
                {accounts.length > 0 && (
                  <button
                    type="button"
                    onClick={() => set('account_ids', allSelected ? [] : accounts.map((a) => a.id))}
                    className="text-xs font-semibold text-primary hover:underline cursor-pointer"
                  >
                    {allSelected ? 'Clear all' : 'Select all'}
                  </button>
                )}
              </div>
              {accounts.length === 0 ? (
                <p className="p-3 rounded-xl border border-dashed border-outline-variant/50 text-xs text-on-surface-variant">
                  No accounts connected yet. Connect Instagram or Facebook in Manage All Accounts, then assign them here.
                </p>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-64 overflow-y-auto p-0.5">
                  {accounts.map((a) => {
                    const checked = form.account_ids.includes(a.id);
                    return (
                      <label
                        key={a.id}
                        className={`flex items-center gap-2.5 p-2.5 rounded-xl border cursor-pointer transition-colors ${
                          checked ? 'border-primary bg-primary/8' : 'border-outline-variant/40 hover:bg-surface-container'
                        }`}
                      >
                        <input type="checkbox" className="w-4 h-4 accent-[var(--color-primary,#0B7A4B)]" checked={checked} onChange={() => toggleAccount(a.id)} />
                        <span className="relative shrink-0">
                          {a.profile_picture_url ? (
                            <img src={a.profile_picture_url} alt="" referrerPolicy="no-referrer" className="w-8 h-8 rounded-full object-cover" />
                          ) : (
                            <span className="w-8 h-8 rounded-full bg-primary/12 text-primary text-xs font-bold flex items-center justify-center">
                              {accountLabel(a).replace(/^@/, '').charAt(0).toUpperCase()}
                            </span>
                          )}
                          <span className="absolute -bottom-0.5 -right-0.5 rounded-full bg-white leading-none">
                            <ChannelBrandIcon platform={a.platform} size={12} rounded="rounded-full" />
                          </span>
                        </span>
                        <span className="min-w-0 text-[13px] font-semibold text-on-surface break-words leading-tight">{accountLabel(a)}</span>
                      </label>
                    );
                  })}
                </div>
              )}
              <p className="mt-1.5 text-[11px] text-on-surface-variant">
                Assigned accounts appear for the user right away — they never log in to Instagram or Facebook.
              </p>
            </div>
          ) : (
            <p className="p-3 rounded-xl bg-primary/8 text-xs text-on-surface">Admins can use every connected account.</p>
          )}

          {error && (
            <p id="admin-user-error" className="p-2.5 rounded-lg bg-error-container/40 text-error text-xs font-medium">{error}</p>
          )}
        </div>

        <div className="sticky bottom-0 bg-surface-container-lowest px-6 py-4 border-t border-outline-variant/25 flex justify-end gap-2">
          <button type="button" onClick={onClose} disabled={busy} className="h-10 px-4 rounded-lg border border-outline-variant/50 text-sm font-semibold hover:bg-surface-container cursor-pointer">
            Cancel
          </button>
          <button type="submit" disabled={busy} className="h-10 px-5 rounded-lg bg-primary text-on-primary text-sm font-semibold hover:opacity-95 cursor-pointer disabled:opacity-60">
            {busy ? 'Saving…' : isEdit ? 'Save changes' : 'Create user'}
          </button>
        </div>
      </form>
    </div>
  );
}

export default function AdminUsers() {
  const { isAdmin, user: me } = useAuth();
  const { showToast } = useToast();
  const [users, setUsers] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [modal, setModal] = useState({ open: false, user: null });
  const [confirmRemoveId, setConfirmRemoveId] = useState(null);
  const [busyId, setBusyId] = useState(null);

  const load = useCallback(async () => {
    try {
      const res = await api.get('/api/auth/admin/users/');
      setUsers(res.data.users || []);
      setAccounts(res.data.accounts || []);
      setLoadError('');
    } catch (err) {
      setLoadError(errorText(err, 'Could not load users.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (isAdmin) load();
  }, [isAdmin, load]);

  const accountsById = useMemo(() => Object.fromEntries(accounts.map((a) => [a.id, toAvatarAccount(a)])), [accounts]);

  if (me && !isAdmin) return <Navigate to="/dashboard" replace />;

  const toggleActive = async (u) => {
    setBusyId(u.id);
    try {
      await api.patch(`/api/auth/admin/users/${u.id}/`, { is_active: !u.is_active });
      showToast(u.is_active ? `${u.name} can no longer log in.` : `${u.name} can log in again.`, 'success');
      await load();
    } catch (err) {
      showToast(errorText(err, 'Could not update this user.'), 'error');
    } finally {
      setBusyId(null);
    }
  };

  const remove = async (u) => {
    setBusyId(u.id);
    try {
      await api.delete(`/api/auth/admin/users/${u.id}/`);
      showToast(`${u.name} was removed.`, 'success');
      setConfirmRemoveId(null);
      await load();
    } catch (err) {
      showToast(errorText(err, 'Could not remove this user.'), 'error');
    } finally {
      setBusyId(null);
    }
  };

  const memberCount = users.filter((u) => u.role === 'member').length;

  return (
    <div className="flex flex-col w-full max-w-6xl space-y-5">
      <PageHeader
        title="Admin"
        subtitle="Create users and choose which Instagram and Facebook accounts each one can post to."
        meta={!loading && (
          <span className="text-outline">· {users.length} user{users.length === 1 ? '' : 's'} · {memberCount} member{memberCount === 1 ? '' : 's'} · {accounts.length} account{accounts.length === 1 ? '' : 's'}</span>
        )}
        actions={(
          <button
            type="button"
            onClick={() => setModal({ open: true, user: null })}
            className="inline-flex items-center gap-1.5 h-10 px-4 rounded-lg bg-primary text-on-primary text-sm font-semibold shadow-sm hover:opacity-95 cursor-pointer"
          >
            <span className="material-symbols-outlined text-[18px]">person_add</span>
            Add user
          </button>
        )}
      />

      {loadError && <p className="p-3 rounded-xl bg-error-container/40 text-error text-sm">{loadError}</p>}

      {loading ? (
        <div className="p-10 text-center text-sm text-on-surface-variant">Loading users…</div>
      ) : (
        <div className="rounded-2xl border border-outline-variant/35 bg-surface-container-lowest overflow-hidden">
          <div className="hidden md:grid grid-cols-[minmax(0,2.2fr)_110px_minmax(0,2fr)_110px_170px] gap-3 px-5 py-2.5 text-[11px] font-bold uppercase tracking-wider text-on-surface-variant bg-surface-container-low/60 border-b border-outline-variant/25">
            <span>User</span><span>Role</span><span>Accounts</span><span>Status</span><span className="text-right">Actions</span>
          </div>
          {users.map((u) => {
            const assigned = u.account_ids.map((id) => accountsById[id]).filter(Boolean);
            const busy = busyId === u.id;
            return (
              <div
                key={u.id}
                className="grid grid-cols-1 md:grid-cols-[minmax(0,2.2fr)_110px_minmax(0,2fr)_110px_170px] gap-3 items-center px-5 py-3.5 border-b border-outline-variant/20 last:border-b-0"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <span className="w-9 h-9 shrink-0 rounded-full bg-primary/12 text-primary text-sm font-bold flex items-center justify-center">{initials(u.name)}</span>
                  <div className="min-w-0">
                    <p className="text-sm font-bold text-on-surface truncate">
                      {u.name}{u.is_self && <span className="ml-1.5 text-[11px] font-semibold text-on-surface-variant">(you)</span>}
                    </p>
                    <p className="text-xs text-on-surface-variant truncate">{u.username}{u.email ? ` · ${u.email}` : ''}</p>
                  </div>
                </div>
                <div>
                  <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold ${u.role === 'admin' ? 'bg-primary/12 text-primary' : 'bg-surface-container-high text-on-surface-variant'}`}>
                    <span className="material-symbols-outlined text-[14px]">{u.role === 'admin' ? 'admin_panel_settings' : 'person'}</span>
                    {u.role === 'admin' ? 'Admin' : 'Member'}
                  </span>
                </div>
                <div className="min-w-0">
                  {u.role === 'admin' ? (
                    <span className="text-xs text-on-surface-variant">All accounts</span>
                  ) : assigned.length === 0 ? (
                    <button type="button" onClick={() => setModal({ open: true, user: u })} className="text-xs font-semibold text-amber-700 hover:underline cursor-pointer">
                      No accounts — assign
                    </button>
                  ) : (
                    <div className="flex items-center gap-2 min-w-0">
                      <AccountAvatars accounts={assigned} size={28} max={5} />
                      <span className="text-xs text-on-surface-variant truncate" title={assigned.map(accountLabel).join(', ')}>
                        {assigned.length === 1 ? accountLabel(assigned[0]) : `${assigned.length} accounts`}
                      </span>
                    </div>
                  )}
                </div>
                <div>
                  <span className={`inline-flex items-center gap-1.5 text-xs font-semibold ${u.is_active ? 'text-emerald-700' : 'text-on-surface-variant'}`}>
                    <span className={`w-1.5 h-1.5 rounded-full ${u.is_active ? 'bg-emerald-500' : 'bg-outline'}`} />
                    {u.is_active ? 'Active' : 'Disabled'}
                  </span>
                </div>
                <div className="flex items-center md:justify-end gap-1.5">
                  {confirmRemoveId === u.id ? (
                    <>
                      <span className="text-xs text-error font-semibold mr-1">Remove?</span>
                      <button type="button" disabled={busy} onClick={() => remove(u)} className="h-8 px-2.5 rounded-lg bg-error text-on-error text-xs font-bold cursor-pointer disabled:opacity-50">Yes</button>
                      <button type="button" onClick={() => setConfirmRemoveId(null)} className="h-8 px-2.5 rounded-lg border border-outline-variant/50 text-xs font-semibold cursor-pointer">No</button>
                    </>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => setModal({ open: true, user: u })}
                        className="h-8 px-3 rounded-lg border border-outline-variant/50 text-xs font-semibold text-on-surface hover:bg-surface-container cursor-pointer inline-flex items-center gap-1"
                        title="Edit, assign accounts or reset password"
                      >
                        <span className="material-symbols-outlined text-[16px]">edit</span>
                        Edit
                      </button>
                      {!u.is_self && (
                        <>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => toggleActive(u)}
                            className="w-8 h-8 rounded-lg border border-outline-variant/50 text-on-surface-variant hover:bg-surface-container cursor-pointer flex items-center justify-center disabled:opacity-50"
                            title={u.is_active ? 'Disable login' : 'Enable login'}
                            aria-label={u.is_active ? 'Disable login' : 'Enable login'}
                          >
                            <span className="material-symbols-outlined text-[17px]">{u.is_active ? 'block' : 'check_circle'}</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmRemoveId(u.id)}
                            className="w-8 h-8 rounded-lg border border-outline-variant/50 text-on-surface-variant hover:text-error hover:border-error/40 hover:bg-error-container/20 cursor-pointer flex items-center justify-center"
                            title="Remove user"
                            aria-label="Remove user"
                          >
                            <span className="material-symbols-outlined text-[17px]">delete</span>
                          </button>
                        </>
                      )}
                    </>
                  )}
                </div>
              </div>
            );
          })}
          {users.length <= 1 && (
            <div className="px-5 py-6 text-center text-sm text-on-surface-variant border-t border-outline-variant/20">
              Add your first team member and pick the accounts they can post to.
            </div>
          )}
        </div>
      )}

      <UserModal
        open={modal.open}
        user={modal.user}
        accounts={accounts}
        onClose={() => setModal({ open: false, user: null })}
        onSaved={() => { setModal({ open: false, user: null }); load(); }}
      />
    </div>
  );
}
