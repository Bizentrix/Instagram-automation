import React, { useState } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import logo from '../../assets/logo.png';
import { ChannelBrandIcon } from '../../config/channelsConfig';

// Floating Instagram / Facebook icons in the background: [platform, left%, top%, size, rotate, delay]
const BG_ICONS = [
  ['instagram', 8, 14, 56, -12, 0], ['facebook', 22, 70, 44, 10, 1.5], ['instagram', 14, 44, 34, 8, 3],
  ['facebook', 84, 12, 52, 12, 0.8], ['instagram', 90, 46, 40, -8, 2.2], ['facebook', 78, 78, 60, -10, 1.1],
  ['instagram', 62, 88, 36, 14, 2.8], ['facebook', 38, 8, 32, -6, 3.4], ['instagram', 4, 86, 46, 6, 1.9],
];

const BG_STYLES = `
@keyframes ss-drift { 0%,100% { transform: translateY(0) rotate(var(--r)) } 50% { transform: translateY(-14px) rotate(calc(var(--r) * -1)) } }
.ss-drift { animation: ss-drift 9s ease-in-out infinite }
@media (prefers-reduced-motion: reduce) { .ss-drift { animation: none } }
`;

function friendlyError(msg) {
  const text = String(msg || '');
  if (/csrf|origin/i.test(text)) return 'Sign-in was blocked by the server. Restart the backend and try again.';
  if (/network|failed to fetch|timeout|ECONN/i.test(text)) return "Can't reach the server. Make sure the backend is running.";
  if (/invalid|credentials|password/i.test(text)) return 'Wrong username or password.';
  return text || 'Wrong username or password.';
}

const inputClass =
  'w-full h-11 px-3.5 rounded-lg border border-slate-300 bg-white text-[15px] text-slate-900 placeholder:text-slate-400 outline-none focus:border-primary focus:ring-2 focus:ring-primary/20';

/** Sign-in only: accounts are created by the workspace admin. */
export default function LoginSignup() {
  const location = useLocation();
  const navigate = useNavigate();
  const { login, loading } = useAuth();
  const { showToast } = useToast();
  const [form, setForm] = useState({ username: '', password: '' });
  const [showPassword, setShowPassword] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');

  const from = location.state?.from?.pathname || '/dashboard';

  const handleChange = (e) => {
    setForm((prev) => ({ ...prev, [e.target.name]: e.target.value }));
    if (errorMessage) setErrorMessage('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!form.username.trim() || !form.password) return setErrorMessage('Enter your username and password.');
    const res = await login(form.username.trim(), form.password);
    if (res.success) {
      showToast('Welcome back!', 'success');
      navigate(from, { replace: true });
    } else {
      setErrorMessage(friendlyError(res.error));
    }
  };

  return (
    <div className="relative h-full w-full overflow-y-auto overflow-x-hidden bg-[#faf7ff] flex items-center justify-center p-4">
      <style>{BG_STYLES}</style>

      {/* Background: Instagram gradient + Facebook blue, with floating app icons */}
      <div className="pointer-events-none fixed inset-0" aria-hidden="true">
        <div className="absolute -top-40 -left-40 w-[620px] h-[620px] rounded-full bg-gradient-to-br from-amber-300 via-pink-500 to-purple-600 opacity-30 blur-[110px]" />
        <div className="absolute -bottom-48 -right-40 w-[640px] h-[640px] rounded-full bg-gradient-to-tr from-blue-600 to-sky-400 opacity-25 blur-[110px]" />
        <div className="absolute top-1/3 left-1/2 w-[380px] h-[380px] -translate-x-1/2 rounded-full bg-fuchsia-300 opacity-15 blur-[100px]" />
        {BG_ICONS.map(([platform, left, top, size, rot, delay], i) => (
          <span
            key={i}
            className="ss-drift absolute hidden sm:block opacity-[0.22] drop-shadow-xl"
            style={{ left: `${left}%`, top: `${top}%`, '--r': `${rot}deg`, animationDelay: `-${delay}s` }}
          >
            <ChannelBrandIcon platform={platform} size={size} rounded="rounded-2xl" />
          </span>
        ))}
      </div>

      <div className="relative w-full max-w-[380px]">
        <div className="flex flex-col items-center text-center mb-6">
          <img src={logo} alt="SocialSync" className="w-12 h-12 object-contain" />
          <h1 className="mt-3 text-2xl font-bold text-slate-900">Sign in to SocialSync</h1>
          <p className="mt-2 flex items-center gap-2 text-sm text-slate-600">
            <ChannelBrandIcon platform="instagram" size={20} rounded="rounded-md" />
            Instagram
            <span className="text-slate-300">·</span>
            <ChannelBrandIcon platform="facebook" size={20} rounded="rounded-md" />
            Facebook
          </p>
        </div>

        <form onSubmit={handleSubmit} noValidate className="bg-white/90 backdrop-blur-md border border-white rounded-2xl shadow-[0_20px_50px_-20px_rgba(91,33,182,0.35)] p-6 space-y-4">
          {errorMessage && (
            <p role="alert" className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700 text-sm">
              {errorMessage}
            </p>
          )}

          <div>
            <label htmlFor="username" className="block text-sm font-medium text-slate-700 mb-1">Username</label>
            <input
              id="username"
              name="username"
              type="text"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              autoFocus
              value={form.username}
              onChange={handleChange}
              className={inputClass}
            />
          </div>

          <div>
            <label htmlFor="password" className="block text-sm font-medium text-slate-700 mb-1">Password</label>
            <div className="relative">
              <input
                id="password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                value={form.password}
                onChange={handleChange}
                className={`${inputClass} pr-11`}
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                className="absolute right-2 top-1/2 -translate-y-1/2 w-8 h-8 flex items-center justify-center text-slate-400 hover:text-slate-700 cursor-pointer"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
              >
                <span className="material-symbols-outlined text-[20px]">{showPassword ? 'visibility_off' : 'visibility'}</span>
              </button>
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full h-11 rounded-lg bg-primary text-on-primary text-[15px] font-semibold hover:opacity-95 disabled:opacity-60 cursor-pointer"
          >
            {loading ? 'Signing in…' : 'Sign in'}
          </button>
        </form>

        <p className="mt-5 text-center text-sm text-slate-600">
          Need an account or a new password? Ask your admin.
        </p>
      </div>
    </div>
  );
}
