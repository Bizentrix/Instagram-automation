import React, { useEffect, useState } from 'react';

const KEY = 'socialsync_theme';

export function getTheme() {
  try { return localStorage.getItem(KEY) === 'dark' ? 'dark' : 'light'; } catch { return 'light'; }
}

export function applyTheme(theme) {
  document.documentElement.classList.toggle('dark', theme === 'dark');
  try { localStorage.setItem(KEY, theme); } catch { /* storage blocked */ }
  window.dispatchEvent(new CustomEvent('socialsync-theme', { detail: theme }));
}

/** One-button theme switch: the sun spins away and the moon rises in (and back). Remembered on this browser. */
export default function ThemeToggle({ className = '' }) {
  const [theme, setTheme] = useState(getTheme);

  useEffect(() => {
    const onChange = (e) => setTheme(e.detail);
    window.addEventListener('socialsync-theme', onChange);
    return () => window.removeEventListener('socialsync-theme', onChange);
  }, []);

  const dark = theme === 'dark';
  const toggle = () => { const t = dark ? 'light' : 'dark'; setTheme(t); applyTheme(t); };

  return (
    <button type="button" onClick={toggle} role="switch" aria-checked={dark}
      aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'} title={dark ? 'Light theme' : 'Dark theme'}
      className={`group relative w-10 h-10 rounded-xl border border-outline-variant/35 bg-surface-container-lowest overflow-hidden cursor-pointer transition-colors hover:border-primary/50 ${className}`}>
      {/* soft glow behind the icon: warm sun by day, emerald by night */}
      <span aria-hidden className={`absolute inset-0 transition-opacity duration-500 ${dark ? 'opacity-100' : 'opacity-0'}`}
        style={{ background: 'radial-gradient(circle at 50% 60%, rgb(var(--c-primary) / .28), transparent 65%)' }} />
      <span aria-hidden className={`absolute inset-0 transition-opacity duration-500 ${dark ? 'opacity-0' : 'opacity-100'}`}
        style={{ background: 'radial-gradient(circle at 50% 50%, rgba(251,191,36,.25), transparent 65%)' }} />
      {/* sun */}
      <span aria-hidden className={`material-symbols-outlined absolute inset-0 flex items-center justify-center text-[22px] text-amber-500 transition-all duration-500 ease-[cubic-bezier(.34,1.56,.64,1)] ${dark ? 'opacity-0 -rotate-90 scale-50 translate-y-3' : 'opacity-100 rotate-0 scale-100 translate-y-0 group-hover:rotate-45'}`}
        style={{ fontVariationSettings: "'FILL' 1" }}>light_mode</span>
      {/* moon */}
      <span aria-hidden className={`material-symbols-outlined absolute inset-0 flex items-center justify-center text-[21px] text-primary transition-all duration-500 ease-[cubic-bezier(.34,1.56,.64,1)] ${dark ? 'opacity-100 rotate-0 scale-100 translate-y-0 group-hover:-rotate-12' : 'opacity-0 rotate-90 scale-50 -translate-y-3'}`}
        style={{ fontVariationSettings: "'FILL' 1" }}>dark_mode</span>
      {/* twinkling stars at night */}
      <span aria-hidden className={`absolute top-2 right-2 w-1 h-1 rounded-full bg-primary transition-all duration-500 delay-150 ${dark ? 'opacity-90 scale-100 animate-pulse' : 'opacity-0 scale-0'}`} />
      <span aria-hidden className={`absolute bottom-2.5 left-2 w-[3px] h-[3px] rounded-full bg-primary transition-all duration-500 delay-300 ${dark ? 'opacity-70 scale-100 animate-pulse' : 'opacity-0 scale-0'}`} />
    </button>
  );
}
