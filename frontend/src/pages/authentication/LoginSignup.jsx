import React, { useState } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import logo from '../../assets/logo.png';

const TESTIMONIAL_AVATAR = "https://lh3.googleusercontent.com/aida-public/AB6AXuBhLgtr1QB4-mGT1VbeNqORDbyimZV4Z8CfoQ3-aKD2NEIsc1cly8lg9C-dSqbLrwUDNyTuUWycVhgshBuiL8MQj-RehsqPEv2tqVD2DGq3YYHzJVgRwnDZWKav-M0soCFOkok8JZhsh1rD7nvIepjb6UUDvWyhHG2-ynur89mOP6HV9eeaDaQ0vP0AeaZZOnRQGFn1nl4eeUxK7oq4T5urxFPGg-3rDedNteI6";

export default function LoginSignup() {
  const [isLogin, setIsLogin] = useState(true);
  const [formData, setFormData] = useState({
    fullName: '',
    email: '',
    password: '',
    orgName: '',
    rememberMe: true,
  });
  const [errorMessage, setErrorMessage] = useState('');
  const { login, signup, loading } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const location = useLocation();

  const from = location.state?.from?.pathname || '/dashboard';

  const handleChange = (e) => {
    const { name, value, type, checked } = e.target;
    setFormData((prev) => ({
      ...prev,
      [name]: type === 'checkbox' ? checked : value,
    }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setErrorMessage('');

    if (isLogin) {
      if (!formData.email || !formData.password) {
        setErrorMessage('Please enter both your work email and password.');
        return;
      }
      const res = await login(formData.email, formData.password);
      if (res.success) {
        showToast('Welcome back to SocialSync!', 'success');
        navigate(from, { replace: true });
      } else {
        setErrorMessage(res.error || 'Invalid email or password credentials.');
      }
    } else {
      if (!formData.email || !formData.password || !formData.fullName) {
        setErrorMessage('Please complete all required fields.');
        return;
      }
      const res = await signup(formData);
      if (res.success) {
        showToast('Account created successfully!', 'success');
        navigate('/social-accounts', { replace: true });
      } else {
        setErrorMessage(res.error || 'Failed to register your workspace.');
      }
    }
  };

  return (
    <div className="h-full w-full overflow-y-auto app-main-scroll bg-background font-body-md text-on-surface antialiased flex flex-col justify-center items-center p-4 sm:p-6 lg:p-8">
      <main className="w-full max-w-7xl mx-auto flex flex-col justify-center items-center">
        {/* Meta Flow & State Indicator */}
        <div className="w-full flex items-center justify-between mb-8">
          <div className="inline-flex items-center gap-2.5 px-3 py-1.5 rounded-full bg-surface-container text-primary text-label-md font-label-md shadow-sm">
            <span className="inline-block w-2 h-2 rounded-full bg-primary animate-pulse"></span>
            <span>Authentication</span>
          </div>
          <div className="hidden sm:flex items-center gap-4 text-caption font-caption text-on-surface-variant">
            <span className="inline-flex items-center gap-1.5">
              <span className="material-symbols-outlined text-[16px] text-tertiary">lock</span> 256-bit TLS Encrypted
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="material-symbols-outlined text-[16px] text-tertiary">verified_user</span> Meta Verified Tech Partner
            </span>
          </div>
        </div>

        {/* Main Asymmetric Workspace Split */}
        <div className="w-full grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-stretch">
          {/* LEFT HERO / BRAND SHOWCASE PANEL (5 cols) */}
          <div className="lg:col-span-5 flex flex-col justify-between p-8 sm:p-10 rounded-xl bg-gradient-to-br from-surface-container-low via-surface to-surface-variant/40 shadow-sm relative overflow-hidden">
            <div className="absolute -top-24 -left-24 w-72 h-72 rounded-full bg-primary-fixed/30 blur-3xl pointer-events-none"></div>
            <div className="absolute -bottom-20 -right-20 w-80 h-80 rounded-full bg-secondary-fixed/40 blur-3xl pointer-events-none"></div>

            <div className="relative z-10 flex flex-col">
              {/* Logo & Platform Identity */}
              <div className="flex items-center gap-3.5 mb-10">
                <img
                  alt="SocialSync Logo"
                  className="w-10 h-10 object-contain rounded-md"
                  src={logo}
                  onError={(e) => {
                    e.currentTarget.src = '/fallback-logo.png';
                  }}
                />
                <div className="flex flex-col">
                  <span className="font-headline-lg text-headline-lg tracking-tight text-on-surface">SocialSync</span>
                  <span className="font-label-sm text-label-sm uppercase tracking-wider text-primary font-semibold">Meta Growth Engine</span>
                </div>
              </div>

              {/* Hero Headline & Core Tagline */}
              <div className="space-y-3 mb-10">
                <h1 className="font-headline-xl text-headline-xl text-on-surface leading-tight font-bold">
                  Create Smarter.<br />
                  Schedule Better.<br />
                  <span className="text-primary">Grow Faster.</span>
                </h1>
                <p className="font-body-md text-body-md text-on-surface-variant">
                  The high-velocity orchestration platform for creator teams, agencies, and performance digital operators.
                </p>
              </div>

              {/* Feature Cards Bento Stack */}
              <div className="space-y-3.5 mb-10">
                <div className="p-4 rounded-xl bg-surface-container-lowest/80 backdrop-blur-sm shadow-sm flex items-start gap-3.5 transition-transform duration-200 hover:-translate-y-0.5">
                  <div className="w-9 h-9 rounded-lg bg-surface-container flex items-center justify-center text-primary shrink-0">
                    <span className="material-symbols-outlined text-[20px]">auto_awesome</span>
                  </div>
                  <div className="flex flex-col">
                    <span className="font-label-md text-label-md font-semibold text-on-surface">AI Captions in 3 seconds</span>
                    <span className="font-caption text-caption text-on-surface-variant">
                      Generates verified high-converting hook captions tailored to IG Reels &amp; FB Carousels.
                    </span>
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-surface-container-lowest/80 backdrop-blur-sm shadow-sm flex items-start gap-3.5 transition-transform duration-200 hover:-translate-y-0.5">
                  <div className="w-9 h-9 rounded-lg bg-surface-container flex items-center justify-center text-primary shrink-0">
                    <span className="material-symbols-outlined text-[20px]">sync_alt</span>
                  </div>
                  <div className="flex flex-col">
                    <span className="font-label-md text-label-md font-semibold text-on-surface">Multi-account Meta sync</span>
                    <span className="font-caption text-caption text-on-surface-variant">
                      Simultaneous batch publishing across 20+ Instagram profiles and Facebook Pages.
                    </span>
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-surface-container-lowest/80 backdrop-blur-sm shadow-sm flex items-start gap-3.5 transition-transform duration-200 hover:-translate-y-0.5">
                  <div className="w-9 h-9 rounded-lg bg-surface-container flex items-center justify-center text-tertiary shrink-0">
                    <span className="material-symbols-outlined text-[20px]">bolt</span>
                  </div>
                  <div className="flex flex-col">
                    <span className="font-label-md text-label-md font-semibold text-on-surface">Smart engagement triggers</span>
                    <span className="font-caption text-caption text-on-surface-variant">
                      Automated instant DM replies on key viral keyword triggers in under 120ms.
                    </span>
                  </div>
                </div>
              </div>
            </div>

            {/* Creator Testimonial Quotation */}
            <div className="relative z-10 p-5 rounded-xl bg-surface-container-lowest shadow-sm">
              <div className="flex items-center gap-1 mb-2 text-primary">
                {[...Array(5)].map((_, i) => (
                  <span key={i} className="material-symbols-outlined text-[16px] text-amber-500 material-symbols-fill">
                    star
                  </span>
                ))}
              </div>
              <p className="font-body-sm text-body-sm text-on-surface italic mb-3">
                “SocialSync replaced 4 disparate social schedulers. We deployed 420+ videos last month with absolute zero sync failures and saw a 3.4x reach lift.”
              </p>
              <div className="flex items-center gap-3">
                <img
                  className="w-9 h-9 rounded-full object-cover shrink-0"
                  src={TESTIMONIAL_AVATAR}
                  alt="Elena Rostova"
                  onError={(e) => {
                    e.currentTarget.src = 'https://images.unsplash.com/photo-1534528741775-53994a69daeb?w=150';
                  }}
                />
                <div className="flex flex-col">
                  <span className="font-label-md text-label-md font-semibold text-on-surface">Elena Rostova</span>
                  <span className="font-caption text-caption text-on-surface-variant">Director of Growth, Studio Pulse Media</span>
                </div>
              </div>
            </div>
          </div>

          {/* RIGHT FORM / AUTHENTICATION PANEL (7 cols) */}
          <div className="lg:col-span-7 flex flex-col justify-center">
            <div className="bg-surface-container-lowest p-8 sm:p-12 rounded-xl shadow-sm border border-outline-variant/30 flex flex-col">
              {/* Form Navigation Tabs */}
              <div className="flex items-center justify-between pb-6 border-b border-outline-variant/20 mb-8">
                <div className="flex gap-4">
                  <button
                    type="button"
                    onClick={() => { setIsLogin(true); setErrorMessage(''); }}
                    className={`font-headline-md text-headline-md pb-2 transition-colors relative ${isLogin ? 'text-primary font-bold' : 'text-on-surface-variant hover:text-on-surface'
                      }`}
                  >
                    Welcome back
                    {isLogin && <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-primary rounded-full"></span>}
                  </button>
                  <button
                    type="button"
                    onClick={() => { setIsLogin(false); setErrorMessage(''); }}
                    className={`font-headline-md text-headline-md pb-2 transition-colors relative ${!isLogin ? 'text-primary font-bold' : 'text-on-surface-variant hover:text-on-surface'
                      }`}
                  >
                    Start 14-day free trial
                    {!isLogin && <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-primary rounded-full"></span>}
                  </button>
                </div>
              </div>

              {/* Error Message Alert */}
              {errorMessage && (
                <div className="mb-6 p-3 rounded-lg bg-error-container text-on-error-container text-body-sm flex items-center gap-2">
                  <span className="material-symbols-outlined text-[18px]">error</span>
                  <span>{errorMessage}</span>
                </div>
              )}

              {/* Social Login Triggers */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-6">
                <button
                  type="button"
                  onClick={() =>
                    setErrorMessage('Google SSO is not enabled on this workspace. Sign in using your work email and password.')
                  }
                  className="flex items-center justify-center gap-2.5 px-4 py-2.5 rounded-lg border border-outline-variant/40 hover:bg-surface-container transition-colors text-on-surface font-label-md text-label-md"
                >
                  <svg className="w-4 h-4" viewBox="0 0 24 24">
                    <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.66-5.17 3.66-9.17z" />
                    <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.1-6.72-4.93H1.25v3.15C3.26 21.36 7.33 24 12 24z" />
                    <path fill="#FBBC05" d="M5.28 14.27c-.25-.72-.38-1.49-.38-2.27s.13-1.55.38-2.27V6.58H1.25C.45 8.18 0 9.99 0 12s.45 3.82 1.25 5.42l4.03-3.15z" />
                    <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.33 0 3.26 2.64 1.25 6.58l4.03 3.15c.95-2.83 3.6-4.98 6.72-4.98z" />
                  </svg>
                  <span>Continue with Google</span>
                </button>

                <button
                  type="button"
                  onClick={() =>
                    setErrorMessage('Sign in or create a SocialSync workspace account first, then connect Meta pages inside Manage All Accounts.')
                  }
                  className="flex items-center justify-center gap-2.5 px-4 py-2.5 rounded-lg bg-[#1877F2]/10 border border-[#1877F2]/20 hover:bg-[#1877F2]/15 text-[#1877F2] font-label-md text-label-md transition-colors"
                >
                  <svg className="w-4 h-4 fill-current" viewBox="0 0 24 24">
                    <path d="M24 12.073c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.99 4.388 10.954 10.125 11.854v-8.385H7.078v-3.47h3.047V9.43c0-3.007 1.792-4.669 4.533-4.669 1.312 0 2.686.235 2.686.235v2.953H15.83c-1.491 0-1.956.925-1.956 1.874v2.25h3.328l-.532 3.47h-2.796v8.385C19.612 23.027 24 18.062 24 12.073z" />
                  </svg>
                  <span>Continue with Meta</span>
                </button>
              </div>

              <div className="relative flex items-center justify-center my-6">
                <div className="absolute inset-0 flex items-center"><div className="w-full border-t border-outline-variant/30"></div></div>
                <span className="relative bg-surface-container-lowest px-3 text-caption text-on-surface-variant uppercase tracking-wider">
                  or with work email
                </span>
              </div>

              {/* Form Body */}
              <form onSubmit={handleSubmit} className="space-y-4">
                {!isLogin && (
                  <div>
                    <label className="block font-label-md text-label-md text-on-surface mb-1 font-medium">Full Name</label>
                    <input
                      type="text"
                      name="fullName"
                      value={formData.fullName}
                      onChange={handleChange}
                      placeholder="e.g. Alex Rivera"
                      className="w-full px-3.5 py-2.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-on-surface placeholder:text-outline font-body-md text-body-md focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20"
                    />
                  </div>
                )}

                <div>
                  <label className="block font-label-md text-label-md text-on-surface mb-1 font-medium">Work Email Address</label>
                  <input
                    type="email"
                    name="email"
                    value={formData.email}
                    onChange={handleChange}
                    placeholder="name@company.com"
                    required
                    className="w-full px-3.5 py-2.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-on-surface placeholder:text-outline font-body-md text-body-md focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20"
                  />
                </div>

                {!isLogin && (
                  <div>
                    <label className="block font-label-md text-label-md text-on-surface mb-1 font-medium">Agency / Organization Name</label>
                    <input
                      type="text"
                      name="orgName"
                      value={formData.orgName}
                      onChange={handleChange}
                      placeholder="e.g. Studio Pulse Media"
                      className="w-full px-3.5 py-2.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-on-surface placeholder:text-outline font-body-md text-body-md focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20"
                    />
                  </div>
                )}

                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="font-label-md text-label-md text-on-surface font-medium">Password</label>
                    {isLogin && (
                      <button
                        type="button"
                        onClick={() =>
                          showToast('Ask your workspace owner or administrator to reset your password in Settings.', 'info')
                        }
                        className="font-caption text-caption text-primary hover:underline cursor-pointer"
                      >
                        Forgot password?
                      </button>
                    )}
                  </div>
                  <input
                    type="password"
                    name="password"
                    value={formData.password}
                    onChange={handleChange}
                    placeholder="••••••••••••"
                    required
                    className="w-full px-3.5 py-2.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-on-surface placeholder:text-outline font-body-md text-body-md focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20"
                  />
                </div>

                <div className="flex items-center justify-between pt-2">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      name="rememberMe"
                      checked={formData.rememberMe}
                      onChange={handleChange}
                      className="w-4 h-4 rounded border-outline-variant text-primary focus:ring-primary"
                    />
                    <span className="font-body-sm text-body-sm text-on-surface-variant">
                      {isLogin ? 'Remember this browser for 30 days' : 'I agree to the Terms of Service & Privacy Policy'}
                    </span>
                  </label>
                </div>

                <button
                  type="submit"
                  disabled={loading}
                  className="w-full mt-4 py-3 px-4 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-all duration-150 shadow-md hover:shadow-lg active:scale-[0.99] flex items-center justify-center gap-2"
                >
                  {loading && <span className="material-symbols-outlined text-[18px] animate-spin">progress_activity</span>}
                  <span>{isLogin ? 'Sign In to SocialSync' : 'Create Free Workspace'}</span>
                  <span className="material-symbols-outlined text-[18px]">arrow_forward</span>
                </button>
              </form>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}

