import React, { useEffect, useRef, useState } from 'react';
import { useSocialAccounts } from '../../context/SocialAccountsContext';

function SproutIcon({ active = false, className = 'w-5 h-5' }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      <path
        d="M12 13V9.5M12 9.5C12 6.8 9.8 5 7 5C7 7.8 9 9.5 12 9.5ZM12 9.5C12 6.2 14.5 4 17.5 4C17.5 7.2 15.2 9.5 12 9.5Z"
        stroke={active ? '#10B981' : 'currentColor'}
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M7.5 13H16.5L15.4 19.2C15.28 19.68 14.85 20 14.35 20H9.65C9.15 20 8.72 19.68 8.6 19.2L7.5 13Z"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      <path d="M6.5 13H17.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  );
}

function BannerSproutArtwork({ postedThisWeek, weekStreak }) {
  const isActive = postedThisWeek || weekStreak > 0;
  return (
    <div className="relative h-28 bg-gradient-to-br from-[#EDE9FE] via-[#E4DDFF] to-[#D8CEFF] flex items-center justify-center overflow-hidden border-b border-outline-variant/25">
      {/* Subtle decorative leaves/sparkles */}
      <svg
        viewBox="0 0 280 112"
        fill="none"
        className="absolute inset-0 w-full h-full pointer-events-none opacity-65"
        aria-hidden="true"
      >
        <path d="M22 85C38 66 56 62 72 78" stroke="#FFFFFF" strokeWidth="2.5" strokeLinecap="round" />
        <path d="M210 22C225 40 245 42 260 28" stroke="#FFFFFF" strokeWidth="2.5" strokeLinecap="round" />
        <circle cx="48" cy="28" r="5" fill="#FFFFFF" fillOpacity="0.7" />
        <circle cx="242" cy="82" r="4" fill="#0B7A4B" fillOpacity="0.18" />
        <path d="M74 26L76 31L81 33L76 35L74 40L72 35L67 33L72 31L74 26Z" fill="#FFFFFF" />
        <path d="M216 68L217.5 72L221.5 73.5L217.5 75L216 79L214.5 75L210.5 73.5L214.5 72L216 68Z" fill="#FFFFFF" />
      </svg>

      {/* Center Circle + Sprout Pot */}
      <div className="relative">
        <div className="w-16 h-16 rounded-full bg-white shadow-sm border border-[#0B7A4B]/20 flex items-center justify-center">
          <svg viewBox="0 0 40 40" fill="none" className="w-10 h-10" aria-hidden="true">
            <path
              d="M20 21V15M20 15C20 11.2 16.8 8.5 13 8.5C13 12.2 16 15 20 15ZM20 15C20 10.6 23.4 7.5 27.5 7.5C27.5 11.8 24.4 15 20 15Z"
              fill={isActive ? '#34D399' : '#6EE7B7'}
              stroke="#059669"
              strokeWidth="1.6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <path
              d="M14 21H26L24.7 30.2C24.55 31.2 23.7 32 22.7 32H17.3C16.3 32 15.45 31.2 15.3 30.2L14 21Z"
              fill="#EDE9FE"
              stroke="#0B7A4B"
              strokeWidth="1.7"
              strokeLinejoin="round"
            />
            <path d="M12.5 21H27.5" stroke="#0B7A4B" strokeWidth="1.8" strokeLinecap="round" />
          </svg>
        </div>

        {/* Bottom-left checkmark pill */}
        <span
          className={`absolute -bottom-1 -left-2 w-6 h-6 rounded-full border flex items-center justify-center shadow-xs ${
            isActive
              ? 'bg-emerald-500 border-emerald-600 text-white'
              : 'bg-white border-outline-variant/60 text-outline'
          }`}
        >
          <span className="material-symbols-outlined text-[14px] font-bold">check</span>
        </span>

        {/* Top-right +1 pill */}
        <span
          className={`absolute -top-1 -right-3 px-2 py-0.5 rounded-full border text-[11px] font-bold shadow-xs ${
            postedThisWeek
              ? 'bg-emerald-500 border-emerald-600 text-white'
              : 'bg-white border-outline-variant/60 text-on-surface'
          }`}
        >
          +1
        </span>
      </div>
    </div>
  );
}

export default function StreakMenuButton({ align = 'left' }) {
  const { homeSummary, openCreatePostModal } = useSocialAccounts();
  const [menuOpen, setMenuOpen] = useState(false);
  const containerRef = useRef(null);

  const weekStreak = homeSummary?.week_streak ?? 0;
  const lastStreak = homeSummary?.last_streak ?? 0;
  const longestStreak = homeSummary?.longest_streak ?? 0;
  const postedThisWeek = Boolean(homeSummary?.posted_this_week);
  const postsThisWeek = homeSummary?.posts_this_week ?? 0;
  const scheduledThisWeek = homeSummary?.scheduled_this_week ?? 0;

  useEffect(() => {
    if (!menuOpen) return undefined;
    const handlePointerDown = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setMenuOpen(false);
      }
    };
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') setMenuOpen(false);
    };
    document.addEventListener('mousedown', handlePointerDown);
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [menuOpen]);

  const handleSchedulePost = () => {
    setMenuOpen(false);
    openCreatePostModal();
  };

  const popoverAlignClass =
    align === 'right'
      ? 'right-0'
      : align === 'sidebar'
      ? '-left-[114px]'
      : 'left-0';

  return (
    <>
      <div ref={containerRef} className="relative">
        <button
          type="button"
          onClick={() => setMenuOpen((prev) => !prev)}
          aria-expanded={menuOpen}
          aria-haspopup="dialog"
          title={`Weekly Posting Streak: ${weekStreak} week${weekStreak === 1 ? '' : 's'}`}
          className={`relative w-8 h-8 rounded-lg flex items-center justify-center transition-colors cursor-pointer ${
            menuOpen
              ? 'bg-primary/12 text-primary'
              : weekStreak > 0
              ? 'text-emerald-700 hover:bg-emerald-500/10'
              : 'text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high'
          }`}
        >
          <SproutIcon active={weekStreak > 0 || postedThisWeek} className="w-5 h-5" />
          <span
            className={`absolute -bottom-0.5 -right-0.5 min-w-[16px] h-4 px-1 rounded-full text-[10px] font-bold leading-none flex items-center justify-center border border-surface-container-lowest shadow-xs ${
              weekStreak > 0
                ? 'bg-emerald-600 text-white'
                : 'bg-surface-container-highest text-on-surface'
            }`}
          >
            {weekStreak}
          </span>
        </button>

        {menuOpen && (
          <div
            role="dialog"
            aria-label="Posting Streak"
            className={`absolute ${popoverAlignClass} top-full mt-2 w-[272px] rounded-2xl bg-surface-container-lowest border border-outline-variant/45 shadow-2xl overflow-hidden z-[85]`}
          >
            <BannerSproutArtwork postedThisWeek={postedThisWeek} weekStreak={weekStreak} />

            <div className="p-4 text-center space-y-3">
              <div>
                <h3 className="text-base font-bold text-on-surface tracking-tight">
                  {weekStreak > 0
                    ? `${weekStreak} week streak!`
                    : 'Start a new streak'}
                </h3>
                <p className="text-xs text-on-surface-variant mt-0.5">
                  Last streak: {lastStreak}
                  {longestStreak > 0 ? ` · Best: ${longestStreak}` : ''}
                </p>
              </div>

              {(postedThisWeek || scheduledThisWeek > 0) && (
                <div
                  className={`px-2.5 py-1.5 rounded-lg text-[11px] font-semibold flex items-center justify-center gap-1.5 ${
                    postedThisWeek
                      ? 'bg-emerald-500/12 text-emerald-700'
                      : 'bg-primary/10 text-primary'
                  }`}
                >
                  <span className="material-symbols-outlined text-[14px]">
                    {postedThisWeek ? 'check_circle' : 'schedule'}
                  </span>
                  <span>
                    {postedThisWeek
                      ? `${postsThisWeek} post${postsThisWeek === 1 ? '' : 's'} published this week`
                      : `${scheduledThisWeek} post${scheduledThisWeek === 1 ? '' : 's'} queued this week`}
                  </span>
                </div>
              )}

              <button
                type="button"
                onClick={handleSchedulePost}
                className="w-full py-2.5 px-4 rounded-xl bg-primary-container hover:bg-primary text-on-primary-container text-xs font-bold shadow-sm transition-colors cursor-pointer"
              >
                Schedule Post
              </button>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
