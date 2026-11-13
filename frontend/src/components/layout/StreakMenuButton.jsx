import React, { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import { useSocialAccounts } from '../../context/SocialAccountsContext';

const STARTER_TEMPLATES = [
  {
    id: 'behind-scenes',
    title: 'Behind the Scenes',
    category: 'Storytelling',
    tag: '#BehindTheScenes',
    caption:
      "A quick look behind the scenes of what we're building this week.\n\nHere's one small decision that made a big difference:\n- What we tested\n- What surprised us\n- What we're shipping next\n\nWould you try this workflow? Let us know below.",
  },
  {
    id: 'three-tips',
    title: '3 Actionable Takeaways',
    category: 'Educational',
    tag: '#CreatorTips',
    caption:
      '3 practical lessons we learned the hard way (so you can skip the trial & error):\n\n1. Keep your hook under 10 words\n2. Focus on one concrete outcome per post\n3. End with a direct question to spark conversation\n\nSave this post for your next content sprint!',
  },
  {
    id: 'community-poll',
    title: 'Audience Question & Poll',
    category: 'Engagement',
    tag: '#Community',
    caption:
      'Quick question for your feed today:\n\nWhich part of your weekly publishing routine takes the longest?\nA) Brainstorming fresh hooks\nB) Designing visuals & editing clips\nC) Repurposing across channels\n\nDrop A, B, or C in the comments!',
  },
  {
    id: 'product-spotlight',
    title: 'Problem -> Solution Spotlight',
    category: 'Growth',
    tag: '#Launch',
    caption:
      'Stop spending Sunday nights scrambling for Monday posts.\n\nSet your weekly posting goal once, drop drafts into your queue, and stay consistent all week long.\n\nStart small with 1 post this week and build your momentum.',
  },
];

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
        <circle cx="242" cy="82" r="4" fill="#4A3FD1" fillOpacity="0.18" />
        <path d="M74 26L76 31L81 33L76 35L74 40L72 35L67 33L72 31L74 26Z" fill="#FFFFFF" />
        <path d="M216 68L217.5 72L221.5 73.5L217.5 75L216 79L214.5 75L210.5 73.5L214.5 72L216 68Z" fill="#FFFFFF" />
      </svg>

      {/* Center Circle + Sprout Pot */}
      <div className="relative">
        <div className="w-16 h-16 rounded-full bg-white shadow-sm border border-[#4a3fd1]/20 flex items-center justify-center">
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
              stroke="#4A3FD1"
              strokeWidth="1.7"
              strokeLinejoin="round"
            />
            <path d="M12.5 21H27.5" stroke="#4A3FD1" strokeWidth="1.8" strokeLinecap="round" />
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
  const navigate = useNavigate();
  const { homeSummary, openCreatePostModal } = useSocialAccounts();
  const [menuOpen, setMenuOpen] = useState(false);
  const [templatesOpen, setTemplatesOpen] = useState(false);
  const [savedIdeas, setSavedIdeas] = useState([]);
  const [loadingIdeas, setLoadingIdeas] = useState(false);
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

  useEffect(() => {
    if (!templatesOpen) return undefined;
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') setTemplatesOpen(false);
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [templatesOpen]);

  const openComposerWithText = (caption, tag = '') => {
    setMenuOpen(false);
    setTemplatesOpen(false);
    openCreatePostModal({
      initialCaption: caption,
      initialTag: tag,
    });
  };

  const handleOpenTemplates = async () => {
    setMenuOpen(false);
    setTemplatesOpen(true);
    setLoadingIdeas(true);
    try {
      const { data } = await api.get('/api/content/posts/');
      const drafts = Array.isArray(data) ? data.filter((p) => p.status === 'draft') : [];
      setSavedIdeas(drafts.slice(0, 4));
    } catch {
      setSavedIdeas([]);
    } finally {
      setLoadingIdeas(false);
    }
  };

  const handleSchedulePost = () => {
    setMenuOpen(false);
    setTemplatesOpen(false);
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

              <div className="text-xs text-on-surface-variant space-y-0.5">
                <p>Stuck for ideas?</p>
                <button
                  type="button"
                  onClick={handleOpenTemplates}
                  className="text-primary font-semibold underline underline-offset-2 hover:text-primary-container cursor-pointer"
                >
                  These templates can help.
                </button>
              </div>

              <button
                type="button"
                onClick={handleSchedulePost}
                className="w-full py-2.5 px-4 rounded-xl bg-primary-container hover:bg-primary text-on-primary text-xs font-bold shadow-sm transition-colors cursor-pointer"
              >
                Schedule Post
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Starter Templates & Saved Ideas Picker Modal */}
      {templatesOpen && (
        <div
          className="fixed inset-0 z-[95] flex items-center justify-center bg-black/55 backdrop-blur-xs p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) setTemplatesOpen(false);
          }}
        >
          <div className="w-full max-w-2xl rounded-2xl bg-surface-container-lowest border border-outline-variant/40 shadow-2xl overflow-hidden">
            <div className="px-6 py-4 border-b border-outline-variant/25 flex items-center justify-between bg-surface-container-low/50">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-xl bg-emerald-500/15 text-emerald-600 flex items-center justify-center">
                  <SproutIcon active className="w-5 h-5" />
                </div>
                <div>
                  <h2 className="text-base font-bold text-on-surface">
                    Post Templates to Keep Your Streak Going
                  </h2>
                  <p className="text-xs text-on-surface-variant">
                    Pick a proven framework or pull from your saved drafts into the Composer
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setTemplatesOpen(false)}
                aria-label="Close Templates Modal"
                className="p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high cursor-pointer"
              >
                <span className="material-symbols-outlined text-[20px]">close</span>
              </button>
            </div>

            <div className="p-6 space-y-5 max-h-[78vh] overflow-y-auto">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {STARTER_TEMPLATES.map((tpl) => (
                  <div
                    key={tpl.id}
                    className="p-4 rounded-xl border border-outline-variant/35 bg-surface-container-low/40 flex flex-col justify-between gap-3"
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="px-2 py-0.5 rounded-md bg-primary/10 text-primary text-[10px] font-bold uppercase">
                          {tpl.category}
                        </span>
                        <span className="text-[11px] text-on-surface-variant">{tpl.tag}</span>
                      </div>
                      <h3 className="text-sm font-bold text-on-surface">{tpl.title}</h3>
                      <p className="text-xs text-on-surface-variant whitespace-pre-line line-clamp-3">
                        {tpl.caption}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => openComposerWithText(tpl.caption, tpl.tag)}
                      className="w-full py-2 rounded-lg bg-surface-container-lowest border border-outline-variant/45 hover:border-primary hover:text-primary text-xs font-bold text-on-surface transition-colors cursor-pointer"
                    >
                      Use Template
                    </button>
                  </div>
                ))}
              </div>

              {(loadingIdeas || savedIdeas.length > 0) && (
                <div className="pt-3 border-t border-outline-variant/25 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-on-surface-variant">
                      Your Saved Draft Ideas ({savedIdeas.length})
                    </h3>
                    {loadingIdeas && <span className="text-[11px] text-on-surface-variant">Loading...</span>}
                  </div>
                  <div className="space-y-2">
                    {savedIdeas.map((idea) => (
                      <div
                        key={idea.id}
                        className="p-3 rounded-xl bg-surface-container-low/60 border border-outline-variant/25 flex items-center justify-between gap-3"
                      >
                        <div className="min-w-0">
                          <p className="text-xs font-bold text-on-surface truncate">{idea.title}</p>
                          <p className="text-[11px] text-on-surface-variant truncate">
                            {idea.caption_text}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            openComposerWithText(
                              `${idea.title}\n\n${idea.caption_text || ''}`.trim(),
                              idea.location || ''
                            )
                          }
                          className="px-3 py-1.5 rounded-lg bg-primary/10 hover:bg-primary/20 text-primary text-xs font-bold flex-shrink-0 cursor-pointer"
                        >
                          Use Idea
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="pt-2 flex flex-wrap items-center justify-between gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setTemplatesOpen(false);
                    navigate('/ai-caption-generator');
                  }}
                  className="inline-flex items-center gap-1.5 text-xs font-bold text-primary hover:underline cursor-pointer"
                >
                  <span className="material-symbols-outlined text-[16px]">auto_awesome</span>
                  <span>Generate custom caption with AI</span>
                </button>
                <button
                  type="button"
                  onClick={handleSchedulePost}
                  className="px-4 py-2 rounded-xl bg-primary-container hover:bg-primary text-on-primary text-xs font-bold cursor-pointer"
                >
                  Open Blank Composer
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
