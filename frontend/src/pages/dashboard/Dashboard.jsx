import React, { useState, useEffect, useMemo } from 'react';
import ThemeToggle from '../../components/common/ThemeToggle';
import { NavLink, useNavigate } from 'react-router-dom';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useAuth } from '../../context/AuthContext';
import { ChannelBrandIcon, getChannelConfig } from '../../config/channelsConfig';
import commentService from '../../services/commentService';

/** One key number on Home: icon tile, value, short hint, optional progress bar. Click opens the related page. */
function StatTile({ icon, tile, label, value, hint, progress = null, action = null, onClick }) {
  return (
    <div role="button" tabIndex={0} onClick={onClick} onKeyDown={(e) => { if (e.key === 'Enter') onClick?.(); }}
      className="group p-4 rounded-2xl border border-outline-variant/35 bg-surface-container-lowest hover:border-primary/40 hover:shadow-sm transition-all cursor-pointer flex flex-col gap-2 min-w-0">
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 min-w-0">
          <span className="icon-tile" style={{ '--tile': tile }}><span className="material-symbols-outlined">{icon}</span></span>
          <span className="text-[13px] font-semibold text-on-surface-variant truncate">{label}</span>
        </span>
        {action}
      </div>
      <p className="text-[26px] leading-none font-bold text-on-surface tabular-nums">{value}</p>
      <p className="text-[11.5px] text-on-surface-variant truncate">{hint}</p>
      {progress !== null && (
        <span className="h-1.5 rounded-full bg-surface-container overflow-hidden">
          <span className="block h-full rounded-full bg-primary transition-all duration-500" style={{ width: `${Math.max(0, Math.min(100, progress))}%` }} />
        </span>
      )}
    </div>
  );
}

export default function Dashboard() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const {
    accounts,
    homeSummary,
    fetchHomeSummary,
    updatePostingGoal,
    openConnectChannelModal,
  } = useSocialAccounts();

  const [editingGoal, setEditingGoal] = useState(false);

  useEffect(() => {
    fetchHomeSummary();
  }, [fetchHomeSummary]);

  const uniqueAccounts = useMemo(
    () =>
      Array.from(
        new Map(
          accounts.map((a) => [
            `${a.platform}:${(a.account_id || a.name || a.username || '').toLowerCase()}`,
            a,
          ])
        ).values()
      ),
    [accounts]
  );

  // Greeting & live date (matches Buffer Home header)
  const greetingInfo = useMemo(() => {
    const now = new Date();
    const hour = now.getHours();
    const part = hour < 12 ? 'Good Morning' : hour < 17 ? 'Good Afternoon' : 'Good Evening';
    const weekday = now.toLocaleDateString('en-US', { weekday: 'short' });
    const monthDay = now.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }).replace(',', '');
    // time-of-day badge: sunrise, sun, sunset, moon
    const look = hour < 5 || hour >= 20
      ? { icon: 'bedtime', colors: ['#334155', '#0f172a'], rays: false }
      : hour < 12
        ? { icon: 'wb_twilight', colors: ['#fcd34d', '#fb923c'], rays: true }
        : hour < 17
          ? { icon: 'sunny', colors: ['#fde047', '#f59e0b'], rays: true }
          : { icon: 'wb_twilight', colors: ['#fb7185', '#7c3aed'], rays: false };
    return {
      greeting: part,
      dateLabel: `${weekday}, ${monthDay}`,
      ...look,
    };
  }, []);

  const displayUserName =
    user?.name || (user?.email ? user.email.split('@')[0] : 'Workspace Owner');

  // Live metrics from PostgreSQL /api/social/home-summary/
  const weekStreak = homeSummary?.week_streak ?? 0;
  const postingGoalTarget = homeSummary?.posting_goal_target ?? 3;
  const postsThisWeek = homeSummary?.posts_this_week ?? 0;
  const commentScore = homeSummary?.comment_score ?? 0;
  const totalComments = homeSummary?.total_comments ?? 0;
  const repliedComments = homeSummary?.replied_comments ?? 0;
  const queuedCount = homeSummary?.queued_posts_count ?? 0;
  const publishedCount = homeSummary?.published_posts_count ?? 0;
  const automationRulesCount = homeSummary?.automation_rules_count ?? 0;
  const unreadNotifications = homeSummary?.unread_notifications_count ?? 0;
  const recentQueued = homeSummary?.recent_queued || [];
  const recentComments = homeSummary?.recent_comments || [];
  // which post each recent comment is on (picture + caption)
  const [commentPosts, setCommentPosts] = useState({});
  const commentIdsKey = recentComments.map((c) => c.id).join(',');
  useEffect(() => {
    if (!commentIdsKey) return undefined;
    let off = false;
    commentService.getPostPreviews(commentIdsKey.split(','))
      .then((posts) => { if (!off) setCommentPosts(posts || {}); })
      .catch(() => {});
    return () => { off = true; };
  }, [commentIdsKey]);

  // Completion flags for Buffer "First Steps" checklist
  const step1Done = uniqueAccounts.length > 0;
  const step2Done = publishedCount > 0 || queuedCount > 0;
  const step3Done = automationRulesCount > 0;

  return (
    <div className="flex flex-col w-full space-y-6 max-w-6xl mx-auto">
      {/* 1. Buffer-Style Personalized Greeting Header */}
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-3.5">
          <div className="greet-badge" title={greetingInfo.greeting}
            style={{ '--g1': greetingInfo.colors[0], '--g2': greetingInfo.colors[1] }}>
            {greetingInfo.rays && <span className="rays" aria-hidden />}
            <span className="material-symbols-outlined relative">{greetingInfo.icon}</span>
          </div>
          <div>
            <h1 className="text-xl sm:text-2xl font-bold text-on-surface tracking-tight leading-tight">
              {greetingInfo.greeting}, {displayUserName}!
            </h1>
            <p className="text-xs sm:text-sm text-on-surface-variant mt-0.5">{greetingInfo.dateLabel}</p>
          </div>
        </div>

        <div className="flex items-center gap-2">
        <ThemeToggle />
        <button
          type="button"
          onClick={() => navigate('/notifications')}
          title="Notifications & Updates"
          className="relative p-2 rounded-xl border border-outline-variant/35 bg-surface-container-lowest text-on-surface-variant hover:text-primary hover:bg-surface-container transition-colors cursor-pointer"
        >
          <span className="material-symbols-outlined text-[20px]">notifications</span>
          {unreadNotifications > 0 && (
            <span className="absolute -top-1 -right-1 px-1.5 py-0.2 rounded-full bg-primary text-on-primary text-[10px] font-bold">
              {unreadNotifications}
            </span>
          )}
        </button>
        </div>
      </div>

      {/* 2. Key numbers - each one opens the page where you act on it */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatTile
          icon="event_upcoming" tile="14 165 233" label="Scheduled"
          value={queuedCount} hint={queuedCount ? 'posts waiting to go out' : 'nothing scheduled'}
          onClick={() => navigate('/calendar?view=list')}
        />
        <StatTile
          icon="flag" tile="16 185 129" label="This week"
          value={`${postsThisWeek}/${postingGoalTarget}`}
          hint={weekStreak > 0 ? `posts · ${weekStreak}-week streak` : 'posts of your weekly goal'}
          progress={postingGoalTarget ? Math.min(100, (postsThisWeek / postingGoalTarget) * 100) : 0}
          action={(
            <button type="button" onClick={(e) => { e.stopPropagation(); setEditingGoal((v) => !v); }}
              className="text-[11px] font-semibold text-primary hover:underline cursor-pointer">
              {editingGoal ? 'Done' : 'Change goal'}
            </button>
          )}
          onClick={() => navigate('/calendar')}
        />
        <StatTile
          icon="forum" tile="99 102 241" label="To reply"
          value={Math.max(0, totalComments - repliedComments)}
          hint={totalComments ? `${commentScore}% of ${totalComments} comments answered` : 'no comments yet'}
          progress={totalComments ? commentScore : 0}
          onClick={() => navigate('/comments-inbox')}
        />
        <StatTile
          icon="group" tile="236 72 153" label="Accounts"
          value={uniqueAccounts.length}
          hint={uniqueAccounts.length ? 'connected and posting' : 'connect one to start'}
          onClick={() => (uniqueAccounts.length ? navigate('/social-accounts') : openConnectChannelModal(null))}
        />
      </div>

      {editingGoal && (
        <div className="-mt-3 px-4 py-3 rounded-2xl border border-outline-variant/35 bg-surface-container-lowest flex items-center justify-between flex-wrap gap-3">
          <span className="text-xs font-semibold text-on-surface">Weekly posting goal</span>
          <div className="flex items-center gap-2 flex-wrap">
            {[1, 3, 5, 7, 10].map((target) => (
              <button key={target} type="button"
                onClick={async () => { await updatePostingGoal(target); setEditingGoal(false); }}
                className={`px-3 py-1 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${postingGoalTarget === target
                  ? 'bg-primary text-on-primary border-primary'
                  : 'bg-surface-container-lowest border-outline-variant/40 text-on-surface hover:border-primary'}`}>
                {target} / week
              </button>
            ))}
          </div>
        </div>
      )}

      {/* 3. Quick actions */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {[
          { icon: 'add_photo_alternate', tile: '236 72 153', label: 'Create post', sub: 'Photo, Reel or carousel', go: () => navigate('/create-post') },
          { icon: 'auto_awesome', tile: '168 85 247', label: 'AI Image', sub: 'Branded post from news', go: () => navigate('/ai-images') },
          { icon: 'bolt', tile: '234 88 12', label: 'Auto DM', sub: `${automationRulesCount} active flow${automationRulesCount === 1 ? '' : 's'}`, go: () => navigate('/auto-dm') },
          { icon: 'monitoring', tile: '20 184 166', label: 'Insights', sub: 'Reach, likes, best time', go: () => navigate('/account-analytics') },
        ].map((q) => (
          <button key={q.label} type="button" onClick={q.go}
            className="group flex items-center gap-2.5 sm:gap-3 p-2.5 sm:p-3 rounded-2xl border border-outline-variant/35 bg-surface-container-lowest hover:border-primary/40 hover:shadow-sm transition-all text-left cursor-pointer min-w-0">
            <span className="icon-tile shrink-0" style={{ '--tile': q.tile }}><span className="material-symbols-outlined">{q.icon}</span></span>
            <span className="min-w-0 flex-1">
              <span className="block text-[13px] sm:text-sm font-semibold text-on-surface leading-tight">{q.label}</span>
              <span className="block text-[11px] sm:text-[11.5px] text-on-surface-variant truncate">{q.sub}</span>
            </span>
            <span className="hidden sm:inline-flex material-symbols-outlined text-[18px] text-outline ml-auto group-hover:text-primary group-hover:translate-x-0.5 transition-transform">chevron_right</span>
          </button>
        ))}
      </div>

      {/* Setup - only while something is still missing */}
      {!(step1Done && step2Done && step3Done) && (
        <div className="rounded-2xl border border-primary/25 bg-primary/5 p-4 flex flex-col md:flex-row md:items-center gap-3">
          <div className="flex items-center gap-2.5 md:w-56 shrink-0">
            <span className="material-symbols-outlined text-primary text-[22px]">rocket_launch</span>
            <div>
              <p className="text-sm font-bold text-on-surface">Finish setting up</p>
              <p className="text-[11.5px] text-on-surface-variant">{[step1Done, step2Done, step3Done].filter(Boolean).length} of 3 done</p>
            </div>
          </div>
          <div className="grid sm:grid-cols-3 gap-2 flex-1">
            {[
              { done: step1Done, label: 'Connect a channel', go: () => openConnectChannelModal(null) },
              { done: step2Done, label: 'Create your first post', go: () => navigate('/create-post') },
              { done: step3Done, label: 'Set up an Auto DM', go: () => navigate('/auto-dm') },
            ].map((st) => (
              <button key={st.label} type="button" onClick={st.go} disabled={st.done}
                className={`flex items-center gap-2 px-3 py-2 rounded-xl text-[13px] font-semibold border text-left ${st.done
                  ? 'border-transparent bg-surface-container-lowest/60 text-on-surface-variant line-through cursor-default'
                  : 'border-outline-variant/40 bg-surface-container-lowest text-on-surface hover:border-primary/50 cursor-pointer'}`}>
                <span className={`material-symbols-outlined text-[18px] ${st.done ? 'text-primary' : 'text-outline'}`}
                  style={st.done ? { fontVariationSettings: "'FILL' 1" } : undefined}>{st.done ? 'check_circle' : 'radio_button_unchecked'}</span>
                {st.label}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* 4. Two-Column Bottom Section: Up Next & Comments (Buffer Heading-Above-Card Layout) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Up Next */}
        <div className="space-y-3 flex flex-col">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-on-surface">Up Next</h2>
            {recentQueued.length > 0 && (
              <NavLink
                to="/calendar?view=list"
                className="text-xs font-semibold text-primary hover:underline flex items-center gap-0.5"
              >
                <span>View Queue ({queuedCount})</span>
                <span className="material-symbols-outlined text-[15px]">chevron_right</span>
              </NavLink>
            )}
          </div>

          <div className="rounded-2xl bg-surface-container-lowest border border-outline-variant/35 shadow-xs flex-1 flex flex-col min-h-[240px]">
            {recentQueued.length === 0 ? (
              <div className="flex-1 flex flex-col items-center justify-center p-8 text-center space-y-2">
                <div className="w-10 h-10 rounded-xl bg-surface-container border border-outline-variant/30 flex items-center justify-center text-on-surface-variant">
                  <span className="material-symbols-outlined text-[20px]">calendar_today</span>
                </div>
                <p className="text-sm font-semibold text-on-surface">No posts scheduled yet.</p>
                <p className="text-xs text-on-surface-variant">
                  You&apos;ll see upcoming posts here.
                </p>
                <button type="button" onClick={() => navigate('/create-post')}
                  className="mt-1 inline-flex items-center gap-1.5 h-9 px-4 rounded-xl bg-primary text-on-primary text-xs font-semibold cursor-pointer">
                  <span className="material-symbols-outlined text-[16px]">add</span>Schedule a post
                </button>
              </div>
            ) : (
              <div className="p-4 divide-y divide-outline-variant/20">
                {recentQueued.map((item) => (
                  <div
                    key={item.id}
                    onClick={() => navigate('/calendar?view=list')}
                    className="py-3 first:pt-1 last:pb-1 flex items-center justify-between gap-3 cursor-pointer hover:bg-surface-container-low/40 rounded-lg px-2 transition-colors"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="relative w-12 h-12 shrink-0">
                        {item.thumbnail ? (
                          <img src={item.thumbnail} alt="" loading="lazy" className="w-12 h-12 rounded-lg object-cover bg-surface-container border border-outline-variant/30" />
                        ) : (
                          <span className="w-12 h-12 rounded-lg bg-surface-container border border-outline-variant/30 flex items-center justify-center text-on-surface-variant">
                            <span className="material-symbols-outlined text-[20px]">image</span>
                          </span>
                        )}
                        {item.media_count > 1 && (
                          <span className="absolute top-0.5 right-0.5 px-1 rounded bg-black/65 text-white text-[9px] font-bold inline-flex items-center" title={`${item.media_count} photos (carousel)`}>
                            <span className="material-symbols-outlined text-[11px]">view_carousel</span>{item.media_count}
                          </span>
                        )}
                        {item.media_count <= 1 && (item.post_type === 'reel' || item.media_type === 'video') && (
                          <span className="absolute top-0.5 right-0.5 w-4 h-4 rounded bg-black/65 text-white flex items-center justify-center" title="Reel / video">
                            <span className="material-symbols-outlined text-[11px]">movie</span>
                          </span>
                        )}
                        <span className="absolute -bottom-1 -right-1 rounded-full ring-2 ring-white bg-white">
                          <ChannelBrandIcon platform={item.channel_platform || 'instagram'} size={15} rounded="rounded-full" />
                        </span>
                      </span>
                      <div className="min-w-0">
                        <p className="text-sm font-semibold text-on-surface truncate">{item.title}</p>
                        <p className="text-xs text-on-surface-variant truncate">
                          {item.channel_username || getChannelConfig(item.channel_platform).name}
                          {item.caption ? ` · ${item.caption}` : ''}
                        </p>
                      </div>
                    </div>
                    <div className="text-right flex-shrink-0">
                      <span
                        className={`inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                          item.publishing_mode === 'notification'
                            ? 'bg-amber-500/15 text-amber-800'
                            : 'bg-primary/10 text-primary'
                        }`}
                      >
                        {item.publishing_mode === 'notification' ? 'Reminder' : 'Queued'}
                      </span>
                      <p className="text-[11px] text-on-surface-variant mt-1 whitespace-nowrap">
                        {new Date(item.scheduled_time).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}
                        {' · '}
                        {new Date(item.scheduled_time).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Comments */}
        <div className="space-y-3 flex flex-col">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-on-surface">Comments</h2>
            {recentComments.length > 0 && (
              <NavLink
                to="/comments-inbox"
                className="text-xs font-semibold text-primary hover:underline flex items-center gap-0.5"
              >
                <span>Community Inbox ({totalComments})</span>
                <span className="material-symbols-outlined text-[15px]">chevron_right</span>
              </NavLink>
            )}
          </div>

          <div className="rounded-2xl bg-surface-container-lowest border border-outline-variant/35 shadow-xs flex-1 flex flex-col min-h-[240px]">
            {recentComments.length === 0 ? (
              <div className="flex-1 flex flex-col items-center justify-center p-8 text-center space-y-2">
                <div className="w-10 h-10 rounded-xl bg-surface-container border border-outline-variant/30 flex items-center justify-center text-on-surface-variant">
                  <span className="material-symbols-outlined text-[20px]">chat_bubble_outline</span>
                </div>
                <p className="text-sm font-semibold text-on-surface">No comments yet.</p>
                <p className="text-xs text-on-surface-variant">
                  You&apos;ll see the latest comments here.
                </p>
              </div>
            ) : (
              <div className="p-4 divide-y divide-outline-variant/20">
                {recentComments.map((c) => (
                  <div
                    key={c.id}
                    onClick={() => navigate('/comments-inbox')}
                    className="py-3 first:pt-1 last:pb-1 flex items-start justify-between gap-3 cursor-pointer hover:bg-surface-container-low/40 rounded-lg px-2 transition-colors"
                  >
                    <div className="flex items-start gap-2.5 min-w-0">
                      <ChannelBrandIcon platform={c.platform || 'instagram'} size={30} rounded="rounded-full" />
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-xs font-bold text-on-surface">{c.author_name}</span>
                          {c.account_username && (
                            <span className="text-[11px] text-on-surface-variant">on {c.account_username}</span>
                          )}
                        </div>
                        <p className="text-xs text-on-surface line-clamp-2 mt-0.5">{c.content}</p>
                        {(() => {
                          const post = c.post_id ? commentPosts[c.post_id] : null;
                          if (!post || post.missing) return null;
                          return post.caption ? (
                            <p className="text-[11px] text-on-surface-variant truncate mt-0.5" title={post.caption}>
                              <span className="material-symbols-outlined text-[12px] align-[-2px] mr-0.5">image</span>
                              on post: {post.caption}
                            </p>
                          ) : null;
                        })()}
                      </div>
                    </div>
                    <span className="flex items-center gap-2 flex-shrink-0">
                    {(() => {
                      const post = c.post_id ? commentPosts[c.post_id] : null;
                      if (post && post.image && !post.missing) {
                        return <img src={post.image} alt="Post" referrerPolicy="no-referrer" loading="lazy" title={post.caption || 'Post'} className="w-10 h-10 rounded-md object-cover border border-outline-variant/30 bg-surface-container" />;
                      }
                      return null;
                    })()}
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold flex-shrink-0 ${
                        c.reply_count > 0
                          ? 'bg-emerald-500/15 text-emerald-700'
                          : 'bg-surface-container text-on-surface-variant'
                      }`}
                    >
                      {c.reply_count > 0 ? `${c.reply_count} Replied` : 'Needs Reply'}
                    </span>
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

    </div>
  );
}
