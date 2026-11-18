import React from 'react';
import { ChannelBrandIcon } from '../../config/channelsConfig';

export function StepTitle({ n, title, sub }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className="w-7 h-7 rounded-full bg-primary text-on-primary text-[13px] font-bold flex items-center justify-center shrink-0">{n}</span>
      <span className="leading-tight min-w-0">
        <span className="block text-[15px] font-bold text-on-surface">{title}</span>
        {sub && <span className="block text-[11.5px] text-on-surface-variant">{sub}</span>}
      </span>
    </div>
  );
}

export function timeAgo(value) {
  const t = typeof value === 'number' ? value : new Date(value).getTime();
  if (!t || Number.isNaN(t)) return '';
  const s = Math.max(1, Math.round((Date.now() - t) / 1000));
  if (s < 60) return 'just now';
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h} h ago`;
  const d = Math.round(h / 24);
  if (d < 7) return `${d} day${d === 1 ? '' : 's'} ago`;
  return new Date(t).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
}

export function accountLabel(a) {
  return a.platform === 'instagram' ? `@${String(a.username || a.name || '').replace(/^@/, '')}` : a.name || a.username;
}

export function AccountPicker({ accounts, selected, onChange }) {
  if (!accounts.length) {
    return <p className="text-[12px] text-on-surface-variant p-3 rounded-xl bg-surface-container-low">No Instagram or Facebook account is connected yet.</p>;
  }
  return (
    <div className="flex flex-wrap gap-2">
      {accounts.map((a) => {
        const on = selected.includes(a.id);
        const pic = a.avatar || a.profile_picture_url || '';
        return (
          <button key={a.id} type="button" aria-pressed={on}
            onClick={() => onChange(on ? selected.filter((x) => x !== a.id) : [...selected, a.id])}
            className={`h-10 pl-1.5 pr-3 rounded-full border inline-flex items-center gap-2 text-[12.5px] font-semibold cursor-pointer transition-colors ${on ? 'border-primary bg-primary/8 text-primary' : 'border-outline-variant/50 text-on-surface hover:bg-surface-container'}`}>
            <span className="relative">
              {pic ? <img src={pic} alt="" referrerPolicy="no-referrer" className="w-7 h-7 rounded-full object-cover" />
                : <span className="w-7 h-7 rounded-full bg-primary/10 text-primary flex items-center justify-center text-[11px] font-bold">{accountLabel(a).replace('@', '')[0]?.toUpperCase()}</span>}
              <span className="absolute -bottom-0.5 -right-0.5 rounded-full ring-2 ring-white bg-white"><ChannelBrandIcon platform={a.platform} size={11} rounded="rounded-full" /></span>
            </span>
            <span className="max-w-[150px] truncate">{accountLabel(a)}</span>
            {on && <span className="material-symbols-outlined text-[16px]">check</span>}
          </button>
        );
      })}
    </div>
  );
}
