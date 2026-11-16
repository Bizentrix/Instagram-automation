import React, { useState } from 'react';
import { useNavigate, useLocation, Link } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import api from '../../services/api';
import logo from '../../assets/logo.png';

const FEATURES = [
  { icon: 'switch_account', title: 'Many Instagram & Facebook accounts', text: 'Connect several Instagram accounts and Facebook Pages and post to all of them at once.' },
  { icon: 'auto_awesome', title: 'AI captions from your photo or video', text: 'Drop a picture or Reel and get ready-to-use captions, hashtags and emoji.' },
  { icon: 'schedule', title: 'Post when your audience is online', text: 'Schedule at your peak time, track analytics, download reports and auto-reply to comments.' },
];

const inputClass =
  'w-full px-3.5 py-2.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-on-surface placeholder:text-outline font-body-md text-body-md focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20';

function errorText(err, fallback) {
  const data = err?.response?.data;
  if (!data) return err?.message || fallback;
  if (typeof data === 'string') return fallback;
  if (data.detail) return data.detail;
  return Object.values(data).flat().join(' ') || fallback;
}

export default function LoginSignup() {
  const location = useLocation();
  const navigate = useNavigate();
  const { login, signup, loading } = useAuth();
  const { showToast } = useToast();
  // 'login' | 'signup' | 'forgot'
  const [mode, setMode] = useState(location.pathname === '/signup' ? 'signup' : 'login');
  const [form, setForm] = useState({ fullName: '', email: '', password: '', orgName: '', acceptTerms: false });
  const [errorMessage, setErrorMessage] = useState('');
  const [infoMessage, setInfoMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [devLink, setDevLink] = useState('');

  const from = location.state?.from?.pathname || '/dashboard';

  const switchMode = (next) => {
    setMode(next);
    setErrorMessage('');
    setInfoMessage('');
    navigate(next === 'signup' ? '/signup' : '/login', { replace: true });
  };

  const handleChange = (e) => {
    const { name, value, type, checked } = e.target;
    setForm((prev) => ({ ...prev, [name]: type === 'checkbox' ? checked : value }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setErrorMessage('');
    setInfoMessage('');

    if (mode === 'forgot') {
      if (!form.email) return setErrorMessage('Enter the email address you signed up with.');
      setBusy(true);
      try {
        const res = await api.post('/api/auth/password-reset/', { email: form.email });
        setInfoMessage(res.data?.detail || 'If an account exists for that email, a reset link has been sent.');
        // Local development without an email server: the backend also prints the email in its console.
        setDevLink(res.data?.dev_reset_url || '');
      } catch (err) {
        setErrorMessage(errorText(err, 'Could not send the reset link. Try again in a minute.'));
      } finally {
        setBusy(false);
      }
      return;
    }

    if (mode === 'login') {
      if (!form.email || !form.password) return setErrorMessage('Please enter your email and password.');
      const res = await login(form.email, form.password);
      if (res.success) {
        showToast('Welcome back to SocialSync!', 'success');
        navigate(from, { replace: true });
      } else {
        setErrorMessage(res.error || 'Invalid email or password.');
      }
      return;
    }

    if (!form.fullName || !form.email || !form.password) return setErrorMessage('Please complete all required fields.');
    if (!form.acceptTerms) return setErrorMessage('Please accept the Terms of Service and Privacy Policy.');
    const res = await signup({ fullName: form.fullName, email: form.email, password: form.password, orgName: form.orgName });
    if (res.success) {
      showToast('Account created! Connect your first channel.', 'success');
      navigate('/social-accounts', { replace: true });
    } else {
      setErrorMessage(res.error || 'Could not create your account.');
    }
  };

  const working = loading || busy;
  const title = { login: 'Sign in', signup: 'Create account', forgot: 'Reset password' }[mode];

  return (
    <div className="h-full w-full overflow-y-auto app-main-scroll bg-background font-body-md text-on-surface antialiased flex flex-col justify-center items-center p-4 sm:p-6 lg:p-8">
      <main className="w-full max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-stretch">
        <section className="lg:col-span-5 flex flex-col p-8 sm:p-10 rounded-xl bg-gradient-to-br from-surface-container-low via-surface to-surface-variant/40 shadow-sm">
          <div className="flex items-center gap-3.5 mb-10">
            <img alt="SocialSync" className="w-10 h-10 object-contain rounded-md" src={logo} />
            <div className="flex flex-col">
              <span className="font-headline-lg text-headline-lg tracking-tight text-on-surface">SocialSync</span>
              <span className="font-label-sm text-label-sm uppercase tracking-wider text-primary font-semibold">Instagram &amp; Facebook manager</span>
            </div>
          </div>
          <h1 className="font-headline-xl text-headline-xl text-on-surface leading-tight font-bold mb-3">
            Create. Schedule.<br /><span className="text-primary">Grow.</span>
          </h1>
          <p className="font-body-md text-body-md text-on-surface-variant mb-8">
            Plan, publish and measure your Instagram and Facebook content from one place.
          </p>
          <div className="space-y-3.5">
            {FEATURES.map((f) => (
              <div key={f.title} className="p-4 rounded-xl bg-surface-container-lowest/80 shadow-sm flex items-start gap-3.5">
                <div className="w-9 h-9 rounded-lg bg-surface-container flex items-center justify-center text-primary shrink-0">
                  <span className="material-symbols-outlined text-[20px]">{f.icon}</span>
                </div>
                <div className="flex flex-col">
                  <span className="font-label-md text-label-md font-semibold text-on-surface">{f.title}</span>
                  <span className="font-caption text-caption text-on-surface-variant">{f.text}</span>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="lg:col-span-7 flex flex-col justify-center">
          <div className="bg-surface-container-lowest p-8 sm:p-12 rounded-xl shadow-sm border border-outline-variant/30 flex flex-col">
            {mode === 'forgot' ? (
              <div className="pb-6 border-b border-outline-variant/20 mb-8">
                <h2 className="font-headline-md text-headline-md font-bold text-on-surface">{title}</h2>
                <p className="text-body-sm text-on-surface-variant mt-1">We&apos;ll email you a link to choose a new password.</p>
              </div>
            ) : (
              <div className="flex gap-6 pb-6 border-b border-outline-variant/20 mb-8" role="tablist">
                {[['login', 'Sign in'], ['signup', 'Create account']].map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    role="tab"
                    aria-selected={mode === id}
                    onClick={() => switchMode(id)}
                    className={`font-headline-md text-headline-md pb-2 relative transition-colors ${mode === id ? 'text-primary font-bold' : 'text-on-surface-variant hover:text-on-surface'}`}
                  >
                    {label}
                    {mode === id && <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-primary rounded-full" />}
                  </button>
                ))}
              </div>
            )}

            {errorMessage && (
              <div role="alert" className="mb-6 p-3 rounded-lg bg-error-container text-on-error-container text-body-sm flex items-center gap-2">
                <span className="material-symbols-outlined text-[18px]">error</span>
                <span>{errorMessage}</span>
              </div>
            )}
            {infoMessage && (
              <div className="mb-6 p-3 rounded-lg bg-tertiary-container/20 text-on-surface text-body-sm flex items-center gap-2">
                <span className="material-symbols-outlined text-[18px] text-tertiary">mark_email_read</span>
                <span>
                  {infoMessage}
                  {devLink && (
                    <> <a href={devLink} className="text-primary underline">Open reset link</a> (development mode — no email server configured)</>
                  )}
                </span>
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
              {mode === 'signup' && (
                <div>
                  <label htmlFor="fullName" className="block font-label-md text-label-md text-on-surface mb-1 font-medium">Full name</label>
                  <input id="fullName" type="text" name="fullName" autoComplete="name" value={form.fullName} onChange={handleChange} placeholder="e.g. Priya Raman" className={inputClass} />
                </div>
              )}

              <div>
                <label htmlFor="email" className="block font-label-md text-label-md text-on-surface mb-1 font-medium">Email address</label>
                <input id="email" type="email" name="email" autoComplete="email" value={form.email} onChange={handleChange} placeholder="name@company.com" className={inputClass} />
              </div>

              {mode === 'signup' && (
                <div>
                  <label htmlFor="orgName" className="block font-label-md text-label-md text-on-surface mb-1 font-medium">Business / workspace name <span className="text-on-surface-variant font-normal">(optional)</span></label>
                  <input id="orgName" type="text" name="orgName" autoComplete="organization" value={form.orgName} onChange={handleChange} placeholder="e.g. Bizentrix" className={inputClass} />
                </div>
              )}

              {mode !== 'forgot' && (
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label htmlFor="password" className="font-label-md text-label-md text-on-surface font-medium">Password</label>
                    {mode === 'login' && (
                      <button type="button" onClick={() => { setMode('forgot'); setErrorMessage(''); }} className="font-caption text-caption text-primary hover:underline">
                        Forgot password?
                      </button>
                    )}
                  </div>
                  <input
                    id="password"
                    type="password"
                    name="password"
                    autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
                    value={form.password}
                    onChange={handleChange}
                    placeholder={mode === 'signup' ? 'At least 8 characters, not too common' : '••••••••'}
                    className={inputClass}
                  />
                </div>
              )}

              {mode === 'signup' && (
                <label className="flex items-center gap-2 cursor-pointer pt-2">
                  <input type="checkbox" name="acceptTerms" checked={form.acceptTerms} onChange={handleChange} className="w-4 h-4 rounded border-outline-variant text-primary focus:ring-primary" />
                  <span className="font-body-sm text-body-sm text-on-surface-variant">I agree to the Terms of Service &amp; Privacy Policy</span>
                </label>
              )}

              <button
                type="submit"
                disabled={working}
                className="w-full mt-4 py-3 px-4 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-all shadow-md disabled:opacity-60 flex items-center justify-center gap-2"
              >
                {working && <span className="material-symbols-outlined text-[18px] animate-spin">progress_activity</span>}
                <span>{{ login: 'Sign in', signup: 'Create account', forgot: 'Send reset link' }[mode]}</span>
                <span className="material-symbols-outlined text-[18px]">arrow_forward</span>
              </button>

              {mode === 'forgot' && (
                <p className="text-center text-body-sm text-on-surface-variant pt-2">
                  Remembered it?{' '}
                  <Link to="/login" onClick={() => switchMode('login')} className="text-primary hover:underline">Back to sign in</Link>
                </p>
              )}
            </form>
          </div>
        </section>
      </main>
    </div>
  );
}
