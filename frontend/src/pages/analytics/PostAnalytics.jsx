import PageHeader from '../../components/common/PageHeader';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AreaChart,
  Area,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from 'recharts';
import analyticsService from '../../services/analyticsService';
import { resolveMediaUrl } from '../../services/contentService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon, getChannelConfig } from '../../config/channelsConfig';
import { accountLabel } from '../../config/accountLabel';

const DATE_CHIPS = [
  { id: '7d', label: '7 Days' },
  { id: '30d', label: '30 Days' },
  { id: 'mtd', label: 'Month to Date' },
  { id: 'last_month', label: 'Last Month' },
];

function formatNum(val) {
  const n = Number(val || 0);
  if (!Number.isFinite(n)) return '0';
  return n.toLocaleString('en-US');
}

export default function PostAnalytics({
  sharedRange = null,
  sharedCustomDates = null,
  sharedChannelFilter = null,
  sharedTag = null,
}) {
  const { accounts, setSelectedAccount } = useSocialAccounts();
  const { showToast } = useToast();

  const [dateRange, setDateRange] = useState(sharedRange || '30d');
  const [platformFilter, setPlatformFilter] = useState('all');
  const [selectedAccountFilter, setSelectedAccountFilter] = useState(sharedChannelFilter || 'all');
  const [selectedTag, setSelectedTag] = useState(sharedTag || '');
  const [customDates] = useState(
    sharedCustomDates || {
      start: new Date(Date.now() - 14 * 86400000).toISOString().split('T')[0],
      end: new Date().toISOString().split('T')[0],
    }
  );

  const [payload, setPayload] = useState(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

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

  const queryParams = useMemo(() => {
    const p = {
      range: dateRange,
      platform: platformFilter !== 'all' ? platformFilter : undefined,
      account: selectedAccountFilter !== 'all' ? selectedAccountFilter : undefined,
      tag: selectedTag || undefined,
    };
    if (dateRange === 'custom') {
      p.start = customDates.start;
      p.end = customDates.end;
    }
    return p;
  }, [dateRange, platformFilter, selectedAccountFilter, selectedTag, customDates]);

  const loadPostAnalytics = useCallback(async () => {
    setLoading(true);
    setErrorMsg('');
    try {
      const data = await analyticsService.getPostAnalytics(queryParams);
      setPayload(data);
    } catch (err) {
      const msg = err?.response?.data?.error || 'Could not load post analytics.';
      setErrorMsg(msg);
    } finally {
      setLoading(false);
    }
  }, [queryParams]);

  useEffect(() => {
    loadPostAnalytics();
  }, [loadPostAnalytics]);

  const handleSync = async () => {
    setSyncing(true);
    try {
      await analyticsService.syncInsights(selectedAccountFilter);
      showToast('Synced latest post insights!', 'success');
      await loadPostAnalytics();
    } catch (err) {
      showToast(err?.response?.data?.error || 'Failed to sync post insights.', 'error');
    } finally {
      setSyncing(false);
    }
  };

  const totals = payload?.post_totals || {};
  const timelineData = Array.isArray(payload?.timeline_data) ? payload.timeline_data : [];
  const formatBreakdown = Array.isArray(payload?.format_breakdown) ? payload.format_breakdown : [];
  const leaderboard = Array.isArray(payload?.leaderboard) ? payload.leaderboard : [];
  const availableTags = Array.isArray(payload?.available_tags) ? payload.available_tags : [];

  return (
    <div className="flex flex-col w-full space-y-space-xl">
      <PageHeader compact
        title={<>Post Analytics</>}
        subtitle={<>How each post performs: reach, engagement and format comparison.</>}
        actions={
          <>
    
            {/* Filter Pills */}
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-1 p-1 bg-surface-container rounded-lg">
                {DATE_CHIPS.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setDateRange(c.id)}
                    className={`px-2.5 py-1.5 rounded-md font-label-sm text-xs font-semibold transition-all cursor-pointer ${
                      dateRange === c.id
                        ? 'bg-surface-container-lowest text-primary shadow-xs'
                        : 'text-on-surface-variant hover:text-on-surface'
                    }`}
                  >
                    {c.label}
                  </button>
                ))}
              </div>
    
              <div className="flex items-center gap-1 p-1 bg-surface-container rounded-lg">
                {['all', 'instagram', 'facebook'].map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => setPlatformFilter(p)}
                    className={`px-3 py-1.5 rounded-md font-label-md text-label-md font-semibold capitalize transition-all cursor-pointer ${
                      platformFilter === p
                        ? 'bg-primary-container text-on-primary-container shadow-xs'
                        : 'text-on-surface-variant hover:text-on-surface'
                    }`}
                  >
                    {p}
                  </button>
                ))}
              </div>
    
              <select
                value={selectedAccountFilter}
                onChange={(e) => {
                  setSelectedAccountFilter(e.target.value);
                  const found = uniqueAccounts.find((a) => String(a.id) === e.target.value);
                  if (found) setSelectedAccount(found);
                }}
                className="px-3 py-2 rounded-lg bg-surface-container-low border border-outline-variant/30 text-on-surface font-label-md text-label-md focus:outline-none focus:border-primary-container"
              >
                <option value="all">All Connected Accounts</option>
                {uniqueAccounts.map((acc) => (
                  <option key={acc.id} value={acc.id}>
                    {accountLabel(acc)} ({getChannelConfig(acc.platform).name})
                  </option>
                ))}
              </select>
    
              {availableTags.length > 0 && (
                <select
                  value={selectedTag}
                  onChange={(e) => setSelectedTag(e.target.value)}
                  className="px-3 py-2 rounded-lg bg-surface-container-low border border-outline-variant/30 text-on-surface font-label-md text-label-md focus:outline-none focus:border-primary-container"
                >
                  <option value="">All Tags</option>
                  {availableTags.map((t) => (
                    <option key={t} value={t}>
                      #{t}
                    </option>
                  ))}
                </select>
              )}
    
              <button
                type="button"
                disabled={syncing}
                onClick={handleSync}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-outline-variant/40 bg-surface-container-lowest hover:bg-surface-container text-xs font-semibold text-on-surface cursor-pointer disabled:opacity-50"
              >
                <span className={`material-symbols-outlined text-[15px] text-primary ${syncing ? 'animate-spin' : ''}`}>
                  sync
                </span>
                <span>{syncing ? 'Syncing...' : 'Sync Insights'}</span>
              </button>
            </div>
          </>
        }
      />

      {errorMsg && (
        <div className="p-3 rounded-xl bg-error-container/35 border border-error/30 text-xs text-error flex items-center justify-between gap-2">
          <span>{errorMsg}</span>
          <button type="button" onClick={loadPostAnalytics} className="font-bold underline cursor-pointer">
            Retry
          </button>
        </div>
      )}

      {/* 4 Metric Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-space-md">
        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm">
          <span className="font-label-sm text-label-sm text-outline uppercase font-semibold">Cumulative Reach</span>
          <div className="font-headline-xl text-headline-xl text-on-surface font-bold mt-1">
            {loading ? '...' : formatNum(totals.reach)}
          </div>
          <span className="font-caption text-caption text-tertiary font-semibold flex items-center gap-1 mt-1">
            <span className="material-symbols-outlined text-[14px]">trending_up</span>
            <span>{totals.reach_delta || '0.0%'} vs previous period</span>
          </span>
        </div>

        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm">
          <span className="font-label-sm text-label-sm text-outline uppercase font-semibold">Total Impressions</span>
          <div className="font-headline-xl text-headline-xl text-on-surface font-bold mt-1">
            {loading ? '...' : formatNum(totals.impressions)}
          </div>
          <span className="font-caption text-caption text-tertiary font-semibold flex items-center gap-1 mt-1">
            <span className="material-symbols-outlined text-[14px]">visibility</span>
            <span>{totals.impressions_per_reach || 0} avg impressions/reach</span>
          </span>
        </div>

        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm">
          <span className="font-label-sm text-label-sm text-outline uppercase font-semibold">Saves &amp; Bookmarks</span>
          <div className="font-headline-xl text-headline-xl text-on-surface font-bold mt-1">
            {loading ? '...' : formatNum(totals.saves)}
          </div>
          <span className="font-caption text-caption text-primary font-semibold flex items-center gap-1 mt-1">
            <span className="material-symbols-outlined text-[14px]">bookmark</span>
            <span>{totals.saves_delta || '0.0%'} • {formatNum(totals.shares)} shares</span>
          </span>
        </div>

        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm">
          <span className="font-label-sm text-label-sm text-outline uppercase font-semibold">Engagement Rate</span>
          <div className="font-headline-xl text-headline-xl text-on-surface font-bold mt-1">
            {loading ? '...' : `${Number(totals.engagement_rate || 0).toFixed(2)}%`}
          </div>
          <span className="font-caption text-caption text-tertiary font-semibold flex items-center gap-1 mt-1">
            <span className="material-symbols-outlined text-[14px]">play_circle</span>
            <span>{formatNum(totals.video_views)} video views</span>
          </span>
        </div>
      </div>

      {/* Split Charts: Velocity Timeline vs Content Format Comparison */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-space-lg">
        {/* Velocity Over Time */}
        <div className="lg:col-span-8 bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-headline-md text-headline-md text-on-surface font-bold">Engagement Dynamics Over Time</h2>
              <p className="font-caption text-caption text-on-surface-variant">Daily reach, impressions, and saves in selected window</p>
            </div>
            <div className="flex items-center gap-3 text-caption text-on-surface-variant">
              <span className="flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-primary-container"></span> Reach</span>
              <span className="flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-tertiary"></span> Saves</span>
            </div>
          </div>

          <div className="h-64 w-full">
            {timelineData.length === 0 ? (
              <div className="h-full rounded-xl bg-surface-container-low/50 border border-dashed border-outline-variant/40 flex flex-col items-center justify-center text-center p-4">
                <p className="text-xs font-semibold text-on-surface">No post insight snapshots recorded in this window</p>
                <p className="text-[11px] text-on-surface-variant mt-1">Publish posts or click Sync Insights to populate daily post metrics.</p>
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={timelineData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                  <defs>
                    <linearGradient id="colorReach" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#12C97A" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="#12C97A" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E9EAF0" />
                  <XAxis dataKey="label" stroke="#85879A" fontSize={12} tickLine={false} />
                  <YAxis stroke="#85879A" fontSize={12} tickLine={false} width={56} tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 100) / 10}k` : v)} />
                  <Tooltip contentStyle={{ backgroundColor: '#ffffff', borderColor: '#E9EAF0', borderRadius: '8px', fontSize: '12px' }} />
                  <Area type="monotone" dataKey="reach" stroke="#12C97A" strokeWidth={2.5} fillOpacity={1} fill="url(#colorReach)" />
                  <Area type="monotone" dataKey="saves" stroke="#008052" strokeWidth={2} fillOpacity={0} />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        {/* Format Performance Breakdown */}
        <div className="lg:col-span-4 bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-4">
          <div>
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold">Format Engagement</h2>
            <p className="font-caption text-caption text-on-surface-variant">Average engagement rate by post type</p>
          </div>

          <div className="h-64 w-full">
            {formatBreakdown.length === 0 ? (
              <div className="h-full rounded-xl bg-surface-container-low/50 border border-dashed border-outline-variant/40 flex items-center justify-center text-center p-4 text-xs text-on-surface-variant">
                No format comparison data in this period.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={formatBreakdown} margin={{ top: 10, right: 10, left: -25, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E9EAF0" />
                  <XAxis dataKey="format" stroke="#85879A" fontSize={12} tickLine={false} />
                  <YAxis stroke="#85879A" fontSize={12} tickLine={false} width={56} tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 100) / 10}k` : v)} />
                  <Tooltip contentStyle={{ backgroundColor: '#ffffff', borderColor: '#E9EAF0', borderRadius: '8px', fontSize: '12px' }} />
                  <Bar dataKey="avg_engagement" fill="#008052" radius={[6, 6, 0, 0]} name="Avg Engagement %" />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>
      </div>

      {/* Top Performing Posts Table */}
      <div className="bg-surface-container-lowest rounded-xl border border-outline-variant/30 shadow-sm overflow-hidden">
        <div className="p-space-lg border-b border-outline-variant/20 flex items-center justify-between gap-2">
          <div>
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold">Top Performing Posts</h2>
            <p className="font-caption text-caption text-on-surface-variant">Ranked by interactions, reach, and engagement rate</p>
          </div>
          <span className="text-xs font-semibold text-on-surface-variant">
            {leaderboard.length} post{leaderboard.length === 1 ? '' : 's'}
          </span>
        </div>

        <div className="overflow-x-auto">
          {leaderboard.length === 0 ? (
            <div className="p-8 text-center text-xs text-on-surface-variant">
              No post snapshots match these filters yet. Publish posts and run Sync Insights to populate leaderboard metrics.
            </div>
          ) : (
            <table className="w-full text-left font-body-sm text-body-sm">
              <thead className="bg-surface-container-low/60 text-outline uppercase font-label-sm text-[11px] border-b border-outline-variant/20">
                <tr>
                  <th className="p-4">Post &amp; Handle</th>
                  <th className="p-4">Date</th>
                  <th className="p-4">Reach</th>
                  <th className="p-4">Likes</th>
                  <th className="p-4">Comments</th>
                  <th className="p-4">Saves</th>
                  <th className="p-4">Shares</th>
                  <th className="p-4">Rate</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant/20">
                {leaderboard.map((item) => {
                  const thumb = resolveMediaUrl(item.thumbnail_url);
                  return (
                    <tr key={item.id} className="hover:bg-surface-container-low/40 transition-colors">
                      <td className="p-4">
                        <div className="flex items-center gap-3">
                          {thumb ? (
                            <img alt={item.title} className="w-10 h-10 rounded-lg object-cover flex-shrink-0" src={thumb} />
                          ) : (
                            <ChannelBrandIcon platform={item.platform} size={36} rounded="rounded-lg" />
                          )}
                          <div className="min-w-0">
                            <p className="font-label-md text-label-md text-on-surface font-bold truncate max-w-[260px]">{item.title}</p>
                            <p className="font-caption text-caption text-on-surface-variant">
                              {item.account_handle} · {getChannelConfig(item.platform).name} ({item.post_type})
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="p-4 text-on-surface-variant whitespace-nowrap">{item.date}</td>
                      <td className="p-4 font-bold text-on-surface">{formatNum(item.reach)}</td>
                      <td className="p-4 text-on-surface">{formatNum(item.likes)}</td>
                      <td className="p-4 text-on-surface">{formatNum(item.comments)}</td>
                      <td className="p-4 font-bold text-primary">{formatNum(item.saves)}</td>
                      <td className="p-4 text-on-surface">{formatNum(item.shares)}</td>
                      <td className="p-4">
                        <span className="px-2 py-0.5 rounded-full bg-tertiary-fixed text-on-tertiary-fixed font-bold font-label-sm text-[11px]">
                          {item.rate}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
