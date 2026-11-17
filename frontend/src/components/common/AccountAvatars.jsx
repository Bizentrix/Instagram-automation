import React from 'react';
import { ChannelBrandIcon } from '../../config/channelsConfig';
import { accountLabel } from '../../config/accountLabel';

/** Overlapping profile pictures (with platform badge) for the channels of one post. */
export default function AccountAvatars({ accounts = [], size = 28, max = 4 }) {
  const shown = accounts.slice(0, max);
  const extra = accounts.length - shown.length;
  return (
    <div className="flex items-center shrink-0" style={{ paddingRight: 2 }}>
      {shown.map((acc, i) => {
        const name = accountLabel(acc);
        const initial = String(name || '?').replace(/^@/, '').charAt(0).toUpperCase();
        return (
          <span
            key={`${acc.id}-${i}`}
            title={name}
            className="relative rounded-full ring-2 ring-surface-container-lowest bg-surface-container"
            style={{ width: size, height: size, marginLeft: i === 0 ? 0 : -size * 0.3, zIndex: shown.length - i }}
          >
            {acc.avatar ? (
              <img src={acc.avatar} alt="" referrerPolicy="no-referrer" className="w-full h-full rounded-full object-cover" />
            ) : (
              <span className="w-full h-full rounded-full flex items-center justify-center text-primary font-bold bg-primary-fixed/40" style={{ fontSize: size * 0.4 }}>
                {initial}
              </span>
            )}
            <span className="absolute -bottom-0.5 -right-0.5 rounded-full bg-white leading-none">
              <ChannelBrandIcon platform={acc.platform} size={Math.max(9, Math.round(size * 0.38))} rounded="rounded-full" />
            </span>
          </span>
        );
      })}
      {extra > 0 && (
        <span
          className="rounded-full ring-2 ring-surface-container-lowest bg-surface-container-high text-on-surface-variant font-bold flex items-center justify-center"
          style={{ width: size, height: size, marginLeft: -size * 0.3, fontSize: size * 0.36 }}
        >
          +{extra}
        </span>
      )}
    </div>
  );
}
