import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import api from '../../services/api';
import { useToast } from '../../context/ToastContext';
import logo from '../../assets/logo.png';

const inputClass =
  'w-full px-3.5 py-2.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-on-surface placeholder:text-outline font-body-md text-body-md focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20';

/** Set a new password from an emailed link (password reset or team invitation). */
export default function ResetPassword() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { showToast } = useToast();
  const uid = params.get('uid') || '';
  const token = params.get('token') || '';
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    if (password.length < 8) return setError('Use at least 8 characters.');
    if (password !== confirm) return setError('The two passwords do not match.');
    setBusy(true);
    try {
      await api.post('/api/auth/password-reset/confirm/', { uid, token, new_password: password });
      showToast('Password saved. Please sign in.', 'success');
      navigate('/login', { replace: true });
    } catch (err) {
      setError(err.response?.data?.detail || 'Could not save the password. Request a new link.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="h-full w-full overflow-y-auto bg-background flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-surface-container-lowest p-8 sm:p-10 rounded-xl shadow-sm border border-outline-variant/30">
        <div className="flex items-center gap-3 mb-8">
          <img src={logo} alt="SocialSync" className="w-9 h-9 object-contain" />
          <span className="font-headline-md text-headline-md font-bold text-on-surface">SocialSync</span>
        </div>
        <h1 className="font-headline-md text-headline-md font-bold text-on-surface mb-1">Choose a new password</h1>
        <p className="text-body-sm text-on-surface-variant mb-6">You&apos;ll use it to sign in to SocialSync.</p>

        {!uid || !token ? (
          <div role="alert" className="p-3 rounded-lg bg-error-container text-on-error-container text-body-sm">
            This link is incomplete. <Link to="/login" className="underline">Request a new one</Link>.
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-4" noValidate>
            {error && (
              <div role="alert" className="p-3 rounded-lg bg-error-container text-on-error-container text-body-sm">{error}</div>
            )}
            <div>
              <label htmlFor="new-password" className="block font-label-md text-label-md text-on-surface mb-1 font-medium">New password</label>
              <input id="new-password" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} className={inputClass} />
            </div>
            <div>
              <label htmlFor="confirm-password" className="block font-label-md text-label-md text-on-surface mb-1 font-medium">Repeat password</label>
              <input id="confirm-password" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} className={inputClass} />
            </div>
            <button type="submit" disabled={busy} className="w-full py-3 rounded-lg bg-primary-container text-on-primary-container font-semibold hover:bg-primary disabled:opacity-60">
              {busy ? 'Saving…' : 'Save password'}
            </button>
            <p className="text-center text-body-sm text-on-surface-variant">
              <Link to="/login" className="text-primary hover:underline">Back to sign in</Link>
            </p>
          </form>
        )}
      </div>
    </div>
  );
}
