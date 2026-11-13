import React, { useState, useEffect, useMemo } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon, getChannelConfig } from '../../config/channelsConfig';

function CircleRingStat({ value, displayValue, progressPct, label, sublabel, infoText, tooltipOpen, onToggleTooltip, extraAction }) {
  const radius = 19;
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.max(0, Math.min(100, Number(progressPct) || 0));
  const strokeDashoffset = circumference - (clamped / 100) * circumference;

  return (
    <div className="relative flex items-center gap-3.5 px-4 py-3.5">
      <div className="relative w-12 h-12 flex-shrink-0 flex items-center justify-center">
        <svg className="w-12 h-12 -rotate-90" viewBox="0 0 48 48">
          <circle
            cx="24"
            cy="24"
            r={radius}
            fill="none"
            stroke="currentColor"
            strokeWidth="4"
            className="text-surface-container-high"
          />
          <circle
            cx="24"
            cy="24"
            r={radius}
            fill="none"
            stroke="currentColor"
            strokeWidth="4"
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={strokeDashoffset}
            className={value > 0 ? 'text-primary transition-all duration-500' : 'text-outline-variant/40 transition-all duration-500'}
          />
        </svg>
        <span className="absolute text-sm font-bold text-on-surface">
          {displayValue ?? value}
        </span>
      </div>

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="text-sm font-semibold text-on-surface truncate">{label}</span>
          <button
            type="button"
            onClick={onToggleTooltip}
            className="text-outline hover:text-primary transition-colors cursor-pointer flex items-center"
            title={infoText}
            aria-label={`${label} details`}
          >
            <span className="material-symbols-outlined text-[15px]">info</span>
          </button>
        </div>
        <div className="flex items-center gap-2 mt-0.5 flex-wrap">
          {sublabel && <span className="text-xs text-on-surface-variant">{sublabel}</span>}
          {extraAction}
        </div>
      </div>

      {tooltipOpen && (
        <div className="absolute left-4 top-full mt-1 z-30 w-64 p-2.5 rounded-xl bg-surface-container-lowest border border-outline-variant/40 shadow-lg text-xs text-on-surface-variant">
          {infoText}
        </div>
      )}
    </div>
  );
}

export default function Dashboard() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { showToast } = useToast();
  const {
    accounts,
    homeSummary,
    fetchHomeSummary,
    updatePostingGoal,
    openConnectChannelModal,
    openCreatePostModal,
  } = useSocialAccounts();

  const [openTooltip, setOpenTooltip] = useState(null);
  const [editingGoal, setEditingGoal] = useState(false);
  const [apiModalOpen, setApiModalOpen] = useState(false);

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
    return {
      greeting: part,
      dateLabel: `${weekday}, ${monthDay}`,
    };
  }, []);

  const displayUserName =
    user?.name || (user?.email ? user.email.split('@')[0] : 'Workspace Owner');

  // Live metrics from PostgreSQL /api/social/home-summary/
  const weekStreak = homeSummary?.week_streak ?? 0;
  const lastStreak = homeSummary?.last_streak ?? 0;
  const longestStreak = homeSummary?.longest_streak ?? 0;
  const postedThisWeek = Boolean(homeSummary?.posted_this_week);
  const postingGoalsCount = homeSummary?.posting_goals_count ?? 0;
  const postingGoalTarget = homeSummary?.posting_goal_target ?? 3;
  const postsThisWeek = homeSummary?.posts_this_week ?? 0;
  const postingGoalProgress = homeSummary?.posting_goal_progress ?? 0;
  const commentScore = homeSummary?.comment_score ?? 0;
  const totalComments = homeSummary?.total_comments ?? 0;
  const repliedComments = homeSummary?.replied_comments ?? 0;
  const queuedCount = homeSummary?.queued_posts_count ?? 0;
  const publishedCount = homeSummary?.published_posts_count ?? 0;
  const automationRulesCount = homeSummary?.automation_rules_count ?? 0;
  const unreadNotifications = homeSummary?.unread_notifications_count ?? 0;
  const recentQueued = homeSummary?.recent_queued || [];
  const recentComments = homeSummary?.recent_comments || [];

  // Completion flags for Buffer "First Steps" checklist
  const step1Done = uniqueAccounts.length > 0;
  const step2Done = publishedCount > 0 || queuedCount > 0;
  const step3Done = automationRulesCount > 0;

  const sampleCurl = `curl -X GET "http://127.0.0.1:8000/api/social/home-summary/" \\
  -H "Accept: application/json"`;

  const dashboardTemplates = [
    {
      id: 'bts',
      title: 'Behind the Scenes',
      tag: '#BehindTheScenes',
      subtitle: 'Share a quick look inside your workflow or team',
      caption:
        "A quick look behind the scenes of what we're working on this week.\n\nHere's one detail that made all the difference:\n- What we tested\n- What we learned\n\nWould you try this workflow?",
    },
    {
      id: 'tips',
      title: '3 Actionable Tips',
      tag: '#Tips',
      subtitle: 'Teach one practical takeaway in three crisp points',
      caption:
        '3 simple habits that leveled up our consistency this month:\n\n1. Start with a 1-sentence hook\n2. Focus on a single clear takeaway\n3. End with a conversation prompt',
    },
    {
      id: 'poll',
      title: 'Audience Question',
      tag: '#Community',
      subtitle: 'Spark replies & boost your Comment Score fast',
      caption:
        "Quick poll for your feed today:\n\nWhich content format performs best for you right now?\nA) Short-form video / Reels\nB) Educational carousels\nC) Behind-the-scenes stories\n\nDrop your vote below!",
    },
    {
      id: 'launch',
      title: 'Weekly Spotlight',
      tag: '#Spotlight',
      subtitle: 'Highlight a customer win, feature, or milestone',
      caption:
        "This week's highlight:\n\nConsistency beats perfection every single time. Pick your weekly posting goal, load your queue, and let your streak grow.",
    },
  ];

  const openTemplateInComposer = (tpl) => {
    openCreatePostModal({
      initialCaption: tpl.caption,
      initialTag: tpl.tag,
    });
  };

  return (
    <div className="flex flex-col w-full space-y-6 max-w-6xl mx-auto">
      {/* 1. Buffer-Style Personalized Greeting Header */}
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-3.5">
          <div className="w-10 h-10 rounded-full bg-amber-400/20 border border-amber-400/40 flex items-center justify-center flex-shrink-0">
            <span
              className="material-symbols-outlined text-amber-500 text-[22px]"
              style={{ fontVariationSettings: "'FILL' 1" }}
            >
              wb_sunny
            </span>
          </div>
          <div>
            <h1 className="text-xl sm:text-2xl font-bold text-on-surface tracking-tight leading-tight">
              {greetingInfo.greeting}, {displayUserName}!
            </h1>
            <p className="text-xs sm:text-sm text-on-surface-variant mt-0.5">{greetingInfo.dateLabel}</p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => navigate('/notifications')}
          title="Notifications & Updates"
          className="relative p-2 rounded-xl border border-outline-variant/35 bg-surface-container-lowest text-on-surface-variant hover:text-primary hover:bg-surface-container transition-colors cursor-pointer"
        >
          <span className="material-symbols-outlined text-[20px]">chat_bubble_outline</span>
          {unreadNotifications > 0 && (
            <span className="absolute -top-1 -right-1 px-1.5 py-0.2 rounded-full bg-primary text-on-primary text-[10px] font-bold">
              {unreadNotifications}
            </span>
          )}
        </button>
      </div>

      {/* 2. Scorecards Strip (Week Streak | Posting Goals | Comment Score) + Onboarding Callout */}
      <div className="rounded-2xl bg-surface-container-lowest border border-outline-variant/35 shadow-xs overflow-visible">
        <div className="grid grid-cols-1 md:grid-cols-3">
          <CircleRingStat
            value={weekStreak}
            progressPct={weekStreak > 0 ? Math.min(100, weekStreak * 25) : 0}
            label="Week Streak"
            sublabel={
              weekStreak > 0
                ? `${postedThisWeek ? 'Posted this week' : 'Active'} · Best: ${longestStreak}`
                : lastStreak > 0
                ? `Last streak: ${lastStreak}`
                : undefined
            }
            infoText="Consecutive calendar weeks with at least one published post or dispatched reminder across your connected channels."
            tooltipOpen={openTooltip === 'streak'}
            onToggleTooltip={() => setOpenTooltip((p) => (p === 'streak' ? null : 'streak'))}
          />

          <CircleRingStat
            value={postingGoalsCount}
            displayValue={postingGoalsCount}
            progressPct={postingGoalProgress}
            label="Posting Goals"
            sublabel={postsThisWeek > 0 ? `${postsThisWeek} / ${postingGoalTarget} this week` : undefined}
            infoText={`Weeks meeting your target of ${postingGoalTarget} posts/week. Current week: ${postsThisWeek} of ${postingGoalTarget}.`}
            tooltipOpen={openTooltip === 'goals'}
            onToggleTooltip={() => setOpenTooltip((p) => (p === 'goals' ? null : 'goals'))}
            extraAction={
              <button
                type="button"
                onClick={() => setEditingGoal((v) => !v)}
                className="text-[11px] font-semibold text-primary hover:underline cursor-pointer"
              >
                {editingGoal ? 'Done' : 'Edit'}
              </button>
            }
          />

          <CircleRingStat
            value={commentScore}
            displayValue={totalComments > 0 ? `${commentScore}%` : 0}
            progressPct={commentScore}
            label="Comment Score"
            sublabel={totalComments > 0 ? `${repliedComments}/${totalComments} replied` : undefined}
            infoText="Percentage of visible comments in your Community Inbox that have received a reply."
            tooltipOpen={openTooltip === 'comments'}
            onToggleTooltip={() => setOpenTooltip((p) => (p === 'comments' ? null : 'comments'))}
          />
        </div>

        {/* Inline Goal Adjuster Bar */}
        {editingGoal && (
          <div className="px-4 py-3 border-t border-outline-variant/20 bg-surface-container-low/50 flex items-center justify-between flex-wrap gap-3">
            <span className="text-xs font-semibold text-on-surface">
              Choose Weekly Posting Target:
            </span>
            <div className="flex items-center gap-2 flex-wrap">
              {[1, 3, 5, 7, 10].map((target) => (
                <button
                  key={target}
                  type="button"
                  onClick={async () => {
                    await updatePostingGoal(target);
                    setEditingGoal(false);
                  }}
                  className={`px-3 py-1 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                    postingGoalTarget === target
                      ? 'bg-primary text-on-primary border-primary'
                      : 'bg-surface-container-lowest border-outline-variant/40 text-on-surface hover:border-primary'
                  }`}
                >
                  {target} / week
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Contextual Callout Strip (Matches Buffer strip directly beneath gauges) */}
        {uniqueAccounts.length === 0 ? (
          <div className="px-4 py-3 bg-primary/10 border-t border-primary/20 flex items-center justify-between gap-3 rounded-b-2xl">
            <p className="text-xs sm:text-sm text-on-surface flex items-center gap-2">
              <span className="material-symbols-outlined text-primary text-[18px]">add_box</span>
              <span>
                <button
                  type="button"
                  onClick={() => openConnectChannelModal(null)}
                  className="font-semibold text-primary underline hover:opacity-80 cursor-pointer"
                >
                  Connect a channel
                </button>{' '}
                to start tracking your posting streak, set goals and more.
              </span>
            </p>
          </div>
        ) : (
          <div className="px-4 py-2.5 bg-primary/8 border-t border-primary/15 flex items-center justify-between flex-wrap gap-3 rounded-b-2xl">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-xs font-semibold text-primary flex items-center gap-1">
                <span className="material-symbols-outlined text-[16px]">check_circle</span>
                Live Tracking ({uniqueAccounts.length} channel{uniqueAccounts.length === 1 ? '' : 's'})
              </span>
              {uniqueAccounts.slice(0, 4).map((acc) => (
                <span
                  key={acc.id}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-surface-container-lowest border border-outline-variant/30 text-[11px] font-medium text-on-surface"
                >
                  <ChannelBrandIcon platform={acc.platform} size={13} rounded="rounded-xs" />
                  <span>{acc.username}</span>
                </span>
              ))}
            </div>
            <NavLink
              to="/schedule-post"
              className="text-xs font-semibold text-primary hover:underline"
            >
              {queuedCount} queued · {homeSummary?.weekly_slots_count ?? 0} slots/wk →
            </NavLink>
          </div>
        )}
      </div>

      {/* 3. First Steps 3-Card Row (Exact Buffer Structure) */}
      <div className="space-y-3">
        <h2 className="text-sm font-semibold text-on-surface">First Steps</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {/* Card 1: Connect a channel */}
          <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 shadow-xs flex flex-col justify-between space-y-4">
            <div className="space-y-1.5">
              <div className="flex items-start justify-between gap-2">
                <h3 className="text-base font-bold text-on-surface">1. Connect a channel</h3>
                <span
                  className={`material-symbols-outlined text-[20px] ${
                    step1Done ? 'text-emerald-600' : 'text-outline-variant'
                  }`}
                  style={step1Done ? { fontVariationSettings: "'FILL' 1" } : undefined}
                  title={step1Done ? 'Completed' : 'Pending'}
                >
                  check_circle
                </span>
              </div>
              <p className="text-xs text-on-surface-variant leading-relaxed">
                Personalize your profile to make the most out of SocialSync across Instagram, Threads, LinkedIn &amp; more.
              </p>
            </div>
            <div>
              <button
                type="button"
                onClick={() => openConnectChannelModal(null)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-outline-variant/45 bg-surface-container-low/50 hover:bg-surface-container text-xs font-semibold text-on-surface transition-colors cursor-pointer"
              >
                <span className="material-symbols-outlined text-[16px]">add</span>
                <span>{step1Done ? 'Add Channel' : 'Connect Channel'}</span>
              </button>
            </div>
          </div>

          {/* Card 2: Create a post */}
          <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 shadow-xs flex flex-col justify-between space-y-4">
            <div className="space-y-1.5">
              <div className="flex items-start justify-between gap-2">
                <h3 className="text-base font-bold text-on-surface">2. Create a post</h3>
                <span
                  className={`material-symbols-outlined text-[20px] ${
                    step2Done ? 'text-emerald-600' : 'text-outline-variant'
                  }`}
                  style={step2Done ? { fontVariationSettings: "'FILL' 1" } : undefined}
                  title={step2Done ? 'Completed' : 'Pending'}
                >
                  check_circle
                </span>
              </div>
              <p className="text-xs text-on-surface-variant leading-relaxed">
                Schedule your first post to your queue or share now in just a few clicks.
              </p>
            </div>
            <div>
              <button
                type="button"
                onClick={() => openCreatePostModal()}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-outline-variant/45 bg-surface-container-low/50 hover:bg-surface-container text-xs font-semibold text-on-surface transition-colors cursor-pointer"
              >
                <span className="material-symbols-outlined text-[16px]">edit</span>
                <span>Create Post</span>
              </button>
            </div>
          </div>

          {/* Card 3: Explore SocialSync API */}
          <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 shadow-xs flex flex-col justify-between space-y-4">
            <div className="space-y-1.5">
              <div className="flex items-start justify-between gap-2">
                <h3 className="text-base font-bold text-on-surface">3. Explore SocialSync API</h3>
                <span
                  className={`material-symbols-outlined text-[20px] ${
                    step3Done ? 'text-emerald-600' : 'text-outline-variant'
                  }`}
                  style={step3Done ? { fontVariationSettings: "'FILL' 1" } : undefined}
                  title={step3Done ? 'Active automation rules found' : 'Pending'}
                >
                  check_circle
                </span>
              </div>
              <p className="text-xs text-on-surface-variant leading-relaxed">
                Connect to your agents, automation rules, queue endpoints, and more.
              </p>
            </div>
            <div>
              <button
                type="button"
                onClick={() => setApiModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-outline-variant/45 bg-surface-container-low/50 hover:bg-surface-container text-xs font-semibold text-on-surface transition-colors cursor-pointer"
              >
                <span className="material-symbols-outlined text-[16px]">code</span>
                <span>Get Started</span>
              </button>
            </div>
          </div>
        </div>
      </div>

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
                      <ChannelBrandIcon platform={item.channel_platform || 'instagram'} size={34} rounded="rounded-lg" />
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
                      <p className="text-[11px] text-on-surface-variant mt-1">
                        {new Date(item.scheduled_time).toLocaleDateString()}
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
                        <p className="text-xs text-on-surface-variant line-clamp-2 mt-0.5">{c.content}</p>
                      </div>
                    </div>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold flex-shrink-0 ${
                        c.reply_count > 0
                          ? 'bg-emerald-500/15 text-emerald-700'
                          : 'bg-surface-container text-on-surface-variant'
                      }`}
                    >
                      {c.reply_count > 0 ? `${c.reply_count} Replied` : 'Needs Reply'}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 5. Templates Section (Matches Buffer Home Bottom Fold) */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-on-surface">Templates</h2>
          <NavLink
            to="/ai-caption-generator"
            className="text-xs font-semibold text-primary hover:underline"
          >
            AI Caption Generator →
          </NavLink>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {dashboardTemplates.map((tpl) => (
            <button
              key={tpl.id}
              type="button"
              onClick={() => openTemplateInComposer(tpl)}
              className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 hover:border-primary/60 shadow-2xs text-left flex flex-col justify-between gap-3 transition-all cursor-pointer group"
            >
              <div className="space-y-1">
                <div className="flex items-center justify-between">
                  <span className="px-2 py-0.5 rounded-md bg-primary/10 text-primary text-[10px] font-bold">
                    {tpl.tag}
                  </span>
                  <span className="material-symbols-outlined text-[16px] text-outline group-hover:text-primary transition-colors">
                    arrow_forward
                  </span>
                </div>
                <h3 className="text-sm font-bold text-on-surface pt-1">{tpl.title}</h3>
                <p className="text-xs text-on-surface-variant line-clamp-2">{tpl.subtitle}</p>
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* API & Automation Quickstart Modal ("3. Explore SocialSync API -> Get Started") */}
      {apiModalOpen && (
        <div
          className="fixed inset-0 z-[100] bg-on-surface/55 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={() => setApiModalOpen(false)}
        >
          <div
            className="w-full max-w-xl rounded-2xl bg-surface-container-lowest border border-outline-variant/40 shadow-2xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-6 py-4 border-b border-outline-variant/20 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="material-symbols-outlined text-primary text-[22px]">code</span>
                <h3 className="font-bold text-lg text-on-surface">SocialSync API &amp; Automation</h3>
              </div>
              <button
                type="button"
                onClick={() => setApiModalOpen(false)}
                className="p-1.5 rounded-lg hover:bg-surface-container text-on-surface-variant cursor-pointer"
              >
                <span className="material-symbols-outlined text-[18px]">close</span>
              </button>
            </div>
            <div className="p-6 space-y-4">
              <p className="text-xs text-on-surface-variant leading-relaxed">
                Automate queuing, multi-channel publishing, and Meta insights directly via your workspace REST endpoints or configure trigger-based replies in Automation Studio.
              </p>

              <div className="space-y-2 text-xs">
                <div className="p-2.5 rounded-lg bg-surface-container-low border border-outline-variant/30 flex items-center justify-between gap-2">
                  <span className="font-mono text-on-surface">GET /api/social/home-summary/</span>
                  <span className="text-on-surface-variant">Workspace streak, goals &amp; queue</span>
                </div>
                <div className="p-2.5 rounded-lg bg-surface-container-low border border-outline-variant/30 flex items-center justify-between gap-2">
                  <span className="font-mono text-on-surface">POST /api/scheduling/</span>
                  <span className="text-on-surface-variant">Add to Queue / Share Next / Custom</span>
                </div>
                <div className="p-2.5 rounded-lg bg-surface-container-low border border-outline-variant/30 flex items-center justify-between gap-2">
                  <span className="font-mono text-on-surface">POST /api/social/publish/</span>
                  <span className="text-on-surface-variant">Immediate Graph API / Reminder</span>
                </div>
              </div>

              <div className="p-3 rounded-xl bg-on-surface text-surface-container-lowest font-mono text-[11px] overflow-x-auto relative">
                <pre>{sampleCurl}</pre>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard?.writeText(sampleCurl);
                    showToast('Copied API snippet to clipboard!', 'success');
                  }}
                  className="mt-2 px-2.5 py-1 rounded bg-primary text-on-primary text-[11px] font-sans font-semibold cursor-pointer"
                >
                  Copy cURL
                </button>
              </div>

              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setApiModalOpen(false)}
                  className="px-4 py-2 rounded-xl border border-outline-variant/40 text-xs font-semibold text-on-surface-variant cursor-pointer"
                >
                  Close
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setApiModalOpen(false);
                    navigate('/automation');
                  }}
                  className="px-4 py-2 rounded-xl bg-primary text-on-primary text-xs font-semibold cursor-pointer"
                >
                  Open Automation Studio ({automationRulesCount} Active)
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
