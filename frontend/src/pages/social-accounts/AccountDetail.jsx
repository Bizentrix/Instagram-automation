import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { NavLink, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import api from '../../services/api';
import socialService from '../../services/socialService';
import schedulingService from '../../services/schedulingService';
import { resolveMediaUrl } from '../../services/contentService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon } from '../../config/channelsConfig';
import { initialsAvatar } from '../../config/avatar';

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

const TABS = [
  { id: 'overview', label: 'Overview', icon: 'space_dashboard' },
  { id: 'queue', label: 'Queue', icon: 'schedule', countKey: 'upcoming' },
  { id: 'sent', label: 'Sent', icon: 'task_alt', countKey: 'sent' },
  { id: 'comments', label: 'Comments', icon: 'forum', countKey: 'comments_unread' },
  { id: 'details', label: 'Account details', icon: 'badge' },
];

const fmt = (n) => {
  const v = Number(n || 0);
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 10_000) return `${Math.round(v / 1000)}K`;
  if (v >= 1000) return `${(v / 1000).toFixed(1)}K`;
  return v.toLocaleString();
};

const fmtDate = (iso, withTime = true) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return d.toLocaleString(undefined, {
    weekday: 'short', month: 'short', day: 'numeric',
    ...(withTime ? { hour: 'numeric', minute: '2-digit' } : {}),
  });
};

const SENTIMENT_STYLE = {
  positive: 'bg-emerald-500/12 text-emerald-700',
  negative: 'bg-rose-500/12 text-rose-700',
  inquiry: 'bg-sky-500/12 text-sky-700',
  spam: 'bg-amber-500/15 text-amber-700',
  neutral: 'bg-surface-container text-on-surface-variant',
};

function Stat({ icon, label, value, hint }) {
  return (
    <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
      <div className="flex items-center gap-2 text-xs font-medium text-on-surface-variant">
        <span className="material-symbols-outlined text-[17px] text-primary">{icon}</span>
        {label}
      </div>
      <div className="mt-1.5 text-2xl font-bold text-on-surface tabular-nums">{value}</div>
      {hint && <div className="text-[11px] text-on-surface-variant mt-0.5">{hint}</div>}
    </div>
  );
}

function PostRow({ row, mode, onRetry, onDelete, busy }) {
  const media = row.media_url ? resolveMediaUrl(row.media_url) : '';
  return (
    <div className="flex gap-3 p-3 rounded-xl border border-outline-variant/30 bg-surface-container-lowest hover:border-outline-variant/60 transition-colors">
      <div className="w-16 h-16 rounded-lg bg-surface-container flex-shrink-0 overflow-hidden flex items-center justify-center">
        {media ? (
          row.media_type === 'video'
            ? <video src={media} className="w-full h-full object-cover" muted />
            : <img src={media} alt="" className="w-full h-full object-cover" />
        ) : (
          <span className="material-symbols-outlined text-on-surface-variant/60">
            {row.post_type === 'reel' ? 'movie' : 'image'}
          </span>
        )}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 text-[11px] text-on-surface-variant">
          <span className="px-1.5 py-0.5 rounded bg-surface-container font-semibold uppercase tracking-wide">
            {row.post_type || 'post'}
          </span>
          <span className="flex items-center gap-1">
            <span className="material-symbols-outlined text-[14px]">{mode === 'sent' ? 'check_circle' : 'schedule'}</span>
            {mode === 'sent' ? `Published ${fmtDate(row.published_at)}` : fmtDate(row.scheduled_at)}
          </span>
          {row.status === 'failed' && <span className="text-rose-600 font-semibold">Failed</span>}
        </div>
        <p className="mt-1 text-sm text-on-surface line-clamp-2">{row.caption || <i className="text-on-surface-variant">No caption</i>}</p>
        {mode === 'sent' && (
          <div className="mt-1.5 flex items-center gap-3.5 text-xs text-on-surface-variant tabular-nums">
            <span title="Likes" className="flex items-center gap-1"><span className="material-symbols-outlined text-[14px]">favorite</span>{fmt(row.stats?.likes)}</span>
            <span title="Comments" className="flex items-center gap-1"><span className="material-symbols-outlined text-[14px]">chat_bubble</span>{fmt(row.stats?.comments)}</span>
            <span title="Reach" className="flex items-center gap-1"><span className="material-symbols-outlined text-[14px]">visibility</span>{fmt(row.stats?.reach)}</span>
            <span title="Saves" className="flex items-center gap-1"><span className="material-symbols-outlined text-[14px]">bookmark</span>{fmt(row.stats?.saves)}</span>
            {row.permalink && (
              <a href={row.permalink} target="_blank" rel="noreferrer" className="ml-auto text-primary font-semibold hover:underline">View post</a>
            )}
          </div>
        )}
        {row.error && <p className="mt-1 text-xs text-rose-600">{row.error}</p>}
        {row.status === 'failed' && row.schedule_id && (onRetry || onDelete) && (
          <div className="mt-2 flex items-center gap-2">
            {onRetry && (
              <button type="button" disabled={busy} onClick={() => onRetry(row)}
                className="h-8 px-3 rounded-lg bg-primary text-on-primary text-xs font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-50">
                <span className={`material-symbols-outlined text-[16px] ${busy ? 'animate-spin' : ''}`}>{busy ? 'progress_activity' : 'refresh'}</span>
                {busy ? 'Publishing…' : 'Retry now'}
              </button>
            )}
            {onDelete && (
              <button type="button" disabled={busy} onClick={() => onDelete(row)}
                className="h-8 px-3 rounded-lg text-rose-600 hover:bg-rose-500/8 text-xs font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-50">
                <span className="material-symbols-outlined text-[16px]">delete</span>
                Delete
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function Empty({ icon, title, action }) {
  return (
    <div className="py-12 text-center rounded-2xl border border-dashed border-outline-variant/50">
      <span className="material-symbols-outlined text-[34px] text-on-surface-variant/50">{icon}</span>
      <p className="mt-2 text-sm text-on-surface-variant">{title}</p>
      {action}
    </div>
  );
}

export default function AccountDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') || 'overview';
  const { accounts, fetchAccounts } = useSocialAccounts();
  const { showToast } = useToast();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [syncing, setSyncing] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await api.get(`/api/accounts/${id}/overview/`);
      setData(res.data);
    } catch (e) {
      setError(e?.response?.status === 404 ? 'This account is not connected to your workspace.' : 'Could not load this account.');
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => { load(); }, [load]);

  // Quietly re-sync with Instagram/Facebook when the page opens, so follower/post counts are fresh and
  // posts you deleted on Instagram disappear from Sent.
  useEffect(() => {
    let cancelled = false;
    socialService.syncAccount(id)
      .then((res) => {
        if (cancelled) return;
        if (res?.removed_posts) showToast(`${res.removed_posts} post(s) you deleted on Instagram were removed from Sent`, 'info');
        load();
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const acc = data?.account;
  const siblings = useMemo(() => accounts || [], [accounts]);
  const isIg = acc?.platform === 'instagram';
  const handle = acc ? (isIg ? `@${String(acc.username || '').replace(/^@/, '')}` : acc.display_name || acc.username) : '';
  const avatar = acc?.profile_picture_url || initialsAvatar(acc?.display_name || acc?.username || '?');

  const setTab = (t) => setParams(t === 'overview' ? {} : { tab: t }, { replace: true });

  const handleSync = async () => {
    setSyncing(true);
    try {
      const res = await socialService.syncAccount(id);
      showToast(res?.detail || 'Account refreshed from Meta', 'success');
      await Promise.all([load(), fetchAccounts?.()]);
    } catch {
      showToast('Could not refresh this account right now', 'error');
    } finally {
      setSyncing(false);
    }
  };

  const [busyId, setBusyId] = useState(null);
  const retryRow = async (row) => {
    setBusyId(row.target_id);
    try {
      const res = await schedulingService.retryScheduledPost(row.schedule_id);
      const bad = (res?.results || []).find((r) => r && r.success === false);
      showToast(bad ? (bad.error || 'Failed again — see the message on the post.') : 'Published! 🎉', bad ? 'error' : 'success');
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not retry this post.', 'error');
    } finally {
      setBusyId(null);
      load();
    }
  };
  const deleteRow = async (row) => {
    if (!window.confirm('Delete this failed post?')) return;
    setBusyId(row.target_id);
    try {
      await schedulingService.deleteScheduledPost(row.schedule_id, row.post_id);
      showToast('Deleted', 'success');
    } catch {
      showToast('Could not delete this post.', 'error');
    } finally {
      setBusyId(null);
      load();
    }
  };
  const retryAllFailed = async () => {
    const rows = (data?.failed || []).filter((r) => r.schedule_id);
    let ok = 0;
    for (const r of rows) {
      setBusyId(r.target_id);
      try {
        const res = await schedulingService.retryScheduledPost(r.schedule_id);
        if (!(res?.results || []).some((x) => x && x.success === false)) ok += 1;
      } catch {
        // keep going with the next post
      }
    }
    setBusyId(null);
    showToast(`${ok} of ${rows.length} failed posts published`, ok === rows.length ? 'success' : 'error');
    load();
  };
  const deleteAllFailed = async () => {
    const rows = (data?.failed || []).filter((r) => r.schedule_id);
    if (!rows.length || !window.confirm(`Delete all ${rows.length} failed posts?`)) return;
    for (const r of rows) {
      try { await schedulingService.deleteScheduledPost(r.schedule_id, r.post_id); } catch { /* next */ }
    }
    showToast('Failed posts deleted', 'success');
    load();
  };

  const createForAccount = () => navigate('/create-post', { state: { prefillAccountId: Number(id) } });

  if (loading && !data) {
    return (
      <div className="max-w-6xl mx-auto space-y-4 animate-pulse">
        <div className="h-32 rounded-2xl bg-surface-container" />
        <div className="grid grid-cols-4 gap-3">{[0, 1, 2, 3].map((i) => <div key={i} className="h-24 rounded-2xl bg-surface-container" />)}</div>
      </div>
    );
  }

  if (error || !acc) {
    return (
      <div className="max-w-xl mx-auto mt-16">
        <Empty
          icon="person_off"
          title={error || 'Account not found.'}
          action={<NavLink to="/social-accounts" className="inline-block mt-3 text-sm font-semibold text-primary hover:underline">Back to all accounts</NavLink>}
        />
      </div>
    );
  }

  const counts = data.counts || {};
  const a = data.analytics || {};
  const t = a.totals || {};
  const engagementTotal = (t.likes || 0) + (t.comments || 0) + (t.shares || 0) + (t.saves || 0);
  const engRate = a.engagement_rate || (t.reach ? (engagementTotal / t.reach) * 100 : 0);
  const statusOk = ['active', 'connected'].includes(String(acc.status || '').toLowerCase());

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      {/* Breadcrumb + account switcher */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-1.5 text-sm text-on-surface-variant">
          <NavLink to="/social-accounts" className="hover:text-on-surface">Accounts</NavLink>
          <span className="material-symbols-outlined text-[16px]">chevron_right</span>
          <span className="text-on-surface font-semibold">{handle}</span>
        </div>
        {siblings.length > 1 && (
          <select
            value={id}
            onChange={(e) => navigate(`/accounts/${e.target.value}${tab !== 'overview' ? `?tab=${tab}` : ''}`)}
            className="h-9 px-3 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-sm text-on-surface cursor-pointer"
            aria-label="Switch account"
          >
            {siblings.map((s) => (
              <option key={s.id} value={s.id}>
                {s.platform === 'instagram' ? `Instagram · @${String(s.username || '').replace(/^@/, '')}` : `Facebook · ${s.display_name || s.username}`}
              </option>
            ))}
          </select>
        )}
      </div>

      {/* Profile header */}
      <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 shadow-sm">
        <div className="flex flex-col md:flex-row md:items-center gap-5">
          <div className="relative flex-shrink-0">
            <img src={avatar} alt="" referrerPolicy="no-referrer" className="w-20 h-20 rounded-full object-cover border border-outline-variant/30"
              onError={(e) => { e.currentTarget.src = initialsAvatar(acc.display_name || acc.username || '?'); }} />
            <span className="absolute bottom-0 right-0 rounded-full ring-[3px] ring-surface-container-lowest">
              <ChannelBrandIcon platform={acc.platform} size={22} rounded="rounded-full" />
            </span>
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-2xl font-bold text-on-surface truncate">{acc.display_name || handle}</h1>
              {acc.is_verified && <span className="material-symbols-outlined text-[20px] text-sky-500" title="Verified">verified</span>}
              <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${statusOk ? 'bg-emerald-500/12 text-emerald-700' : 'bg-amber-500/15 text-amber-700'}`}>
                {statusOk ? 'Connected' : (acc.status || 'Needs attention')}
              </span>
            </div>
            <p className="text-sm text-on-surface-variant mt-0.5">
              {handle} · {isIg ? 'Instagram' : 'Facebook Page'}{acc.category ? ` · ${acc.category}` : ''}
            </p>
            <div className="mt-2.5 flex items-center gap-5 text-sm">
              <span><b className="text-on-surface tabular-nums">{fmt(acc.followers_count)}</b> <span className="text-on-surface-variant">followers</span></span>
              {isIg && <span><b className="text-on-surface tabular-nums">{fmt(acc.follows_count)}</b> <span className="text-on-surface-variant">following</span></span>}
              <span><b className="text-on-surface tabular-nums">{fmt(acc.media_count || counts.sent)}</b> <span className="text-on-surface-variant">posts</span></span>
            </div>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <button type="button" onClick={handleSync} disabled={syncing}
              className="h-10 px-3.5 rounded-xl border border-outline-variant/50 text-sm font-semibold text-on-surface hover:bg-surface-container-low inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-60">
              <span className={`material-symbols-outlined text-[18px] ${syncing ? 'animate-spin' : ''}`}>{syncing ? 'progress_activity' : 'sync'}</span>
              Refresh
            </button>
            <button type="button" onClick={createForAccount}
              className="h-10 px-4 rounded-xl bg-primary text-on-primary text-sm font-semibold inline-flex items-center gap-1.5 shadow-sm hover:opacity-95 cursor-pointer">
              <span className="material-symbols-outlined text-[18px]">edit_square</span>
              Create post
            </button>
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div role="tablist" className="flex items-center gap-1 border-b border-outline-variant/30 overflow-x-auto">
        {TABS.map((tb) => {
          const active = tab === tb.id;
          const c = tb.countKey ? counts[tb.countKey] : null;
          return (
            <button key={tb.id} type="button" role="tab" aria-selected={active} onClick={() => setTab(tb.id)}
              className={`flex items-center gap-1.5 px-3.5 py-2.5 text-sm whitespace-nowrap border-b-2 -mb-px cursor-pointer transition-colors ${active ? 'border-primary text-primary font-semibold' : 'border-transparent text-on-surface-variant hover:text-on-surface'}`}>
              <span className="material-symbols-outlined text-[18px]">{tb.icon}</span>
              {tb.label}
              {c ? <span className={`px-1.5 rounded-md text-[11px] font-semibold ${active ? 'bg-primary text-on-primary' : 'bg-surface-container-high'}`}>{c}</span> : null}
            </button>
          );
        })}
      </div>

      {tab === 'overview' && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <Stat icon="group" label="Followers" value={fmt(a.followers ?? acc.followers_count)}
              hint={a.follower_growth_30d ? `${a.follower_growth_30d > 0 ? '+' : ''}${fmt(a.follower_growth_30d)} in 30 days` : 'Growth appears after a few syncs'} />
            <Stat icon="visibility" label="Total reach" value={fmt(t.reach)} hint={`${fmt(t.impressions)} impressions`} />
            <Stat icon="favorite" label="Engagement" value={fmt(engagementTotal)} hint={`${engRate.toFixed(1)}% engagement rate`} />
            <Stat icon="forum" label="Comments" value={fmt(counts.comments_total)} hint={`${counts.comments_unread || 0} waiting for a reply`} />
          </div>

          <div className="grid lg:grid-cols-3 gap-5">
            <div className="lg:col-span-2 p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="font-bold text-on-surface">Next up</h3>
                <button type="button" onClick={() => setTab('queue')} className="text-xs font-semibold text-primary hover:underline cursor-pointer">See queue</button>
              </div>
              {data.upcoming.length ? data.upcoming.slice(0, 3).map((r) => <PostRow key={r.target_id} row={r} mode="queue" />) : (
                <Empty icon="event_available" title="Nothing scheduled for this account."
                  action={<button type="button" onClick={createForAccount} className="mt-3 text-sm font-semibold text-primary hover:underline cursor-pointer">Schedule a post</button>} />
              )}
              <div className="flex items-center justify-between pt-2">
                <h3 className="font-bold text-on-surface">Recent posts</h3>
                <button type="button" onClick={() => setTab('sent')} className="text-xs font-semibold text-primary hover:underline cursor-pointer">See all sent</button>
              </div>
              {data.sent.length ? data.sent.slice(0, 3).map((r) => <PostRow key={r.target_id} row={r} mode="sent" />) : (
                <Empty icon="photo_library" title="No posts published from SocialSync yet." />
              )}
            </div>

            <div className="space-y-5">
              <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
                <h3 className="font-bold text-on-surface mb-3">Engagement breakdown</h3>
                {[['favorite', 'Likes', t.likes], ['chat_bubble', 'Comments', t.comments], ['share', 'Shares', t.shares], ['bookmark', 'Saves', t.saves]].map(([ic, l, v]) => {
                  const pct = engagementTotal ? Math.round(((v || 0) / engagementTotal) * 100) : 0;
                  return (
                    <div key={l} className="mb-2.5">
                      <div className="flex items-center justify-between text-xs">
                        <span className="flex items-center gap-1.5 text-on-surface-variant"><span className="material-symbols-outlined text-[15px]">{ic}</span>{l}</span>
                        <span className="font-semibold text-on-surface tabular-nums">{fmt(v)}</span>
                      </div>
                      <div className="mt-1 h-1.5 rounded-full bg-surface-container overflow-hidden"><div className="h-full rounded-full bg-primary" style={{ width: `${pct}%` }} /></div>
                    </div>
                  );
                })}
              </div>

              <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
                <h3 className="font-bold text-on-surface mb-3">Comment mood</h3>
                <div className="flex flex-wrap gap-1.5">
                  {Object.entries(data.comments.by_sentiment || {}).length ? Object.entries(data.comments.by_sentiment).map(([k, v]) => (
                    <span key={k} className={`px-2.5 py-1 rounded-full text-xs font-semibold capitalize ${SENTIMENT_STYLE[k] || SENTIMENT_STYLE.neutral}`}>{k} · {v}</span>
                  )) : <span className="text-xs text-on-surface-variant">No comments yet.</span>}
                </div>
              </div>

              <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 space-y-1">
                <h3 className="font-bold text-on-surface mb-2">Go deeper</h3>
                {[
                  ['bar_chart', 'Full insights', '/account-analytics'],
                  ['schedule', 'Best time to post', '/account-analytics?tab=best-time'],
                  ['forum', 'Reply in Community', '/comments-inbox'],
                  ['calendar_month', 'Open calendar', '/calendar'],
                ].map(([ic, l, to]) => (
                  <NavLink key={l} to={to} state={{ accountId: Number(id) }} className="flex items-center justify-between px-2 py-2 rounded-lg text-sm text-on-surface hover:bg-surface-container-low">
                    <span className="flex items-center gap-2"><span className="material-symbols-outlined text-[18px] text-primary">{ic}</span>{l}</span>
                    <span className="material-symbols-outlined text-[16px] text-on-surface-variant">arrow_forward</span>
                  </NavLink>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {tab === 'queue' && (
        <div className="space-y-2.5">
          {data.failed.length > 0 && (
            <div className="p-3 rounded-xl bg-rose-500/8 border border-rose-500/25 text-sm text-rose-700 flex items-center justify-between gap-3 flex-wrap">
              <span>{data.failed.length} post{data.failed.length > 1 ? 's' : ''} failed to publish. Retry them or delete them.</span>
              <span className="flex items-center gap-2">
                <button type="button" disabled={busyId !== null} onClick={retryAllFailed}
                  className="h-8 px-3 rounded-lg bg-primary text-on-primary text-xs font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-50">
                  <span className="material-symbols-outlined text-[16px]">refresh</span> Retry all
                </button>
                <button type="button" disabled={busyId !== null} onClick={deleteAllFailed}
                  className="h-8 px-3 rounded-lg border border-rose-300 text-rose-700 text-xs font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-50">
                  <span className="material-symbols-outlined text-[16px]">delete_sweep</span> Delete all failed
                </button>
              </span>
            </div>
          )}
          {[...data.failed, ...data.upcoming].length ? [...data.failed, ...data.upcoming].map((r) => (
            <PostRow key={r.target_id} row={r} mode="queue" onRetry={retryRow} onDelete={deleteRow} busy={busyId === r.target_id} />
          )) : (
            <Empty icon="event_available" title="The queue for this account is empty."
              action={<button type="button" onClick={createForAccount} className="mt-3 text-sm font-semibold text-primary hover:underline cursor-pointer">Create a post</button>} />
          )}
        </div>
      )}

      {tab === 'sent' && (
        <div className="space-y-2.5">
          {data.sent.length ? data.sent.map((r) => <PostRow key={r.target_id} row={r} mode="sent" />) : <Empty icon="photo_library" title="No posts sent from this account yet." />}
        </div>
      )}

      {tab === 'comments' && (
        <div className="space-y-2.5">
          <div className="flex justify-end">
            <NavLink to="/comments-inbox" state={{ accountId: Number(id) }} className="text-sm font-semibold text-primary hover:underline">Reply in Community →</NavLink>
          </div>
          {data.comments.recent.length ? data.comments.recent.map((c) => (
            <div key={c.id} className="flex gap-3 p-3 rounded-xl border border-outline-variant/30 bg-surface-container-lowest">
              <img src={c.avatar || initialsAvatar(c.author || '?')} alt="" className="w-9 h-9 rounded-full object-cover flex-shrink-0"
                onError={(e) => { e.currentTarget.src = initialsAvatar(c.author || '?'); }} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 flex-wrap text-xs">
                  <span className="font-semibold text-on-surface">{c.author}</span>
                  <span className={`px-1.5 py-0.5 rounded capitalize font-semibold ${SENTIMENT_STYLE[c.sentiment] || SENTIMENT_STYLE.neutral}`}>{c.sentiment}</span>
                  {c.status === 'unread' && <span className="w-1.5 h-1.5 rounded-full bg-primary" title="Unread" />}
                  <span className="text-on-surface-variant ml-auto">{fmtDate(c.created_at)}</span>
                </div>
                <p className="mt-1 text-sm text-on-surface">{c.text}</p>
                {c.post_title && <p className="mt-0.5 text-[11px] text-on-surface-variant truncate">on “{c.post_title}”</p>}
              </div>
            </div>
          )) : <Empty icon="forum" title="No comments on this account yet." />}
        </div>
      )}

      {tab === 'details' && (
        <div className="grid lg:grid-cols-2 gap-5">
          <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
            <h3 className="font-bold text-on-surface mb-3">Profile</h3>
            <dl className="divide-y divide-outline-variant/25 text-sm">
              {[
                ['Platform', isIg ? 'Instagram' : 'Facebook Page'],
                ['Name', acc.display_name || '—'],
                ['Username', handle],
                ['Account ID', acc.account_id],
                ['Account type', acc.account_tier ? acc.account_tier[0].toUpperCase() + acc.account_tier.slice(1) : '—'],
                ['Category', acc.category || '—'],
                ...(isIg ? [['Linked Facebook Page', acc.linked_page_name || '—']] : []),
                ['Bio', acc.biography || '—'],
              ].map(([k, v]) => (
                <div key={k} className="py-2.5 grid grid-cols-3 gap-3">
                  <dt className="text-on-surface-variant">{k}</dt>
                  <dd className="col-span-2 text-on-surface break-words whitespace-pre-line">{v}</dd>
                </div>
              ))}
            </dl>
          </div>
          <div className="space-y-5">
            <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
              <h3 className="font-bold text-on-surface mb-3">Connection</h3>
              <dl className="divide-y divide-outline-variant/25 text-sm">
                {[
                  ['Status', statusOk ? 'Connected' : acc.status],
                  ['Publishing', acc.publishing_mode === 'notification' ? 'Reminder (you post manually)' : 'Automatic'],
                  ['Time zone', acc.timezone || 'UTC'],
                  ['Token expires', acc.token_expires_at ? fmtDate(acc.token_expires_at, false) : 'No expiry'],
                  ['Last synced', fmtDate(acc.last_synced_at)],
                  ['Connected on', fmtDate(acc.created_at, false)],
                ].map(([k, v]) => (
                  <div key={k} className="py-2.5 grid grid-cols-3 gap-3">
                    <dt className="text-on-surface-variant">{k}</dt>
                    <dd className="col-span-2 text-on-surface">{v}</dd>
                  </div>
                ))}
              </dl>
            </div>
            <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
              <h3 className="font-bold text-on-surface mb-3">Posting schedule</h3>
              {data.schedule_slots.length ? (
                <div className="grid grid-cols-7 gap-1.5 text-center">
                  {DAYS.map((d, i) => (
                    <div key={d}>
                      <div className="text-[11px] font-semibold text-on-surface-variant mb-1">{d}</div>
                      {data.schedule_slots.filter((s) => s.day === i).map((s) => (
                        <div key={s.time} className="mb-1 px-1 py-0.5 rounded bg-primary/10 text-primary text-[11px] font-semibold tabular-nums">{s.time}</div>
                      ))}
                    </div>
                  ))}
                </div>
              ) : <p className="text-sm text-on-surface-variant">No queue time slots yet. Posts added to the queue use the best time instead.</p>}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
