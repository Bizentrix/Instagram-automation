import PageHeader from '../../components/common/PageHeader';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  BarChart,
  Bar,
} from 'recharts';
import analyticsService from '../../services/analyticsService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon, getChannelConfig } from '../../config/channelsConfig';
import PostAnalytics from './PostAnalytics';
import BestTimeToPost from './BestTimeToPost';
import Reports from '../reports/Reports';

const INSIGHTS_TABS = [
  { id: 'summary', label: 'Summary', icon: 'monitoring' },
  { id: 'posts', label: 'Post Analytics', icon: 'analytics' },
  { id: 'best-time', label: 'Best Time to Post', icon: 'schedule' },
  { id: 'reports', label: 'Reports', icon: 'description' },
];

const DATE_RANGES = [
  { id: '7d', label: 'Last 7 days', title: 'Last 7 days', prev: 'previous 7 days' },
  { id: '30d', label: 'Last 30 days', title: 'Last 30 days', prev: 'previous 30 days' },
  { id: 'mtd', label: 'This month', title: 'This month so far', prev: 'same days last month' },
  { id: 'last_month', label: 'Last month', title: 'Last month', prev: 'month before' },
  { id: 'custom', label: 'Pick dates', title: 'Your chosen dates', prev: 'same length of time before' },
];

const METRIC_META = {
  likes: { icon: 'favorite', tone: 'text-rose-500 bg-rose-500/10', label: 'Likes', hint: 'Hearts on your posts' },
  comments: { icon: 'chat_bubble', tone: 'text-sky-600 bg-sky-500/10', label: 'Comments', hint: 'Comments people left' },
  impressions: { icon: 'visibility', tone: 'text-violet-600 bg-violet-500/10', label: 'Views', hint: 'Times your posts were seen' },
  engagement_rate: { icon: 'bolt', tone: 'text-amber-600 bg-amber-500/10', label: 'Engagement', hint: 'Share of viewers who reacted' },
  followers: { icon: 'group', tone: 'text-primary bg-primary/10', label: 'Followers', hint: 'Total people following you' },
  profile_visits: { icon: 'person_search', tone: 'text-emerald-600 bg-emerald-500/10', label: 'Profile visits', hint: 'People who opened your profile' },
  inquiries: { icon: 'forum', tone: 'text-indigo-600 bg-indigo-500/10', label: 'Comment inquiries', hint: 'Questions and lead comments on your posts' },
  ctr: { icon: 'ads_click', tone: 'text-orange-600 bg-orange-500/10', label: 'Link clicks', hint: 'Visitors who tapped your profile link' },
};

function parseDelta(delta) {
  if (delta === null || delta === undefined || delta === '') return null;
  const n = parseFloat(String(delta).replace(/[^0-9.+-]/g, ''));
  return Number.isFinite(n) ? n : null;
}

function MetricCard({ meta, value, delta, extra, dimmed }) {
  const n = parseDelta(delta);
  const flat = n === null || n === 0;
  const up = !flat && n > 0;
  return (
    <div
      title={meta.hint}
      className={`rounded-2xl border p-3.5 sm:p-4 min-w-0 transition-colors ${
        dimmed
          ? 'bg-surface-container-lowest/70 border-outline-variant/30 opacity-85'
          : 'bg-surface-container-lowest border-outline-variant/35 shadow-xs hover:border-primary/25'
      }`}
    >
      <div className="flex items-center gap-2 min-w-0">
        <span className={`w-8 h-8 shrink-0 rounded-xl flex items-center justify-center ${meta.tone || 'text-primary bg-primary/10'}`}>
          <span className="material-symbols-outlined text-[18px]">{meta.icon}</span>
        </span>
        <span className="text-xs font-bold text-on-surface truncate">{meta.label}</span>
      </div>
      <div className="mt-3 font-headline-md text-xl sm:text-2xl font-bold text-on-surface truncate">{value}</div>
      <p className="mt-0.5 text-[11px] text-on-surface-variant leading-snug line-clamp-2">{extra || meta.hint}</p>
      {delta !== null && delta !== undefined && (
        <span
          className={`mt-2 inline-flex items-center gap-0.5 px-2 py-0.5 rounded-full text-[11px] font-bold ${
            flat
              ? 'bg-surface-container text-on-surface-variant'
              : up
                ? 'bg-emerald-500/12 text-emerald-700'
                : 'bg-rose-500/12 text-rose-700'
          }`}
        >
          <span className="material-symbols-outlined text-[14px]">
            {flat ? 'trending_flat' : up ? 'arrow_upward' : 'arrow_downward'}
          </span>
          {flat ? 'No change' : `${Math.abs(n).toFixed(1)}%`}
        </span>
      )}
    </div>
  );
}

function fmtDay(iso, withYear) {
  if (!iso) return '';
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', ...(withYear ? { year: 'numeric' } : {}) });
}

const SUMMARY_TOOLTIPS = {
  likes: 'Total likes accrued within the selected date window and filter.',
  comments: 'Audience comments and replies captured across selected channels.',
  impressions: 'Total feed and story impressions across selected channels.',
  engagement_rate: 'Combined interactions divided by impressions/reach over the selected period.',
};

function formatCompact(num) {
  if (num === null || num === undefined || !Number.isFinite(Number(num))) return '--';
  const n = Number(num);
  if (n >= 1000000) return `${(n / 1000000).toFixed(1)}M`;
  if (n >= 1000) return n.toLocaleString('en-US');
  return String(n);
}

function AccountAvatar({ acc, size = 24 }) {
  const [broken, setBroken] = useState(false);
  const pic = acc.avatar || acc.profile_picture_url || '';
  const initial = String(acc.username || acc.name || '?').replace(/^@+/, '')[0]?.toUpperCase() || '?';
  return (
    <span className="relative shrink-0" style={{ width: size, height: size }}>
      {pic && !broken ? (
        <img src={pic} alt="" referrerPolicy="no-referrer" onError={() => setBroken(true)}
          className="rounded-full object-cover border border-outline-variant/30" style={{ width: size, height: size }} />
      ) : (
        <span className="rounded-full bg-primary/10 text-primary flex items-center justify-center text-[11px] font-bold" style={{ width: size, height: size }}>{initial}</span>
      )}
      <span className="absolute -bottom-0.5 -right-0.5 rounded-full ring-2 ring-white bg-white">
        <ChannelBrandIcon platform={acc.platform} size={11} rounded="rounded-full" />
      </span>
    </span>
  );
}

export default function AccountAnalytics() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { showToast } = useToast();
  const {
    accounts,
    setSelectedAccount,
    openConnectChannelModal,
  } = useSocialAccounts();

  const tabParam = searchParams.get('tab');
  const activeTab = INSIGHTS_TABS.some((t) => t.id === tabParam) ? tabParam : 'summary';

  const accountParam = searchParams.get('account');
  const switchTab = (tabId) => {
    // keep the chosen account when moving between tabs
    setSearchParams(accountParam ? { tab: tabId, account: accountParam } : { tab: tabId }, { replace: true });
  };

  // Deduplicated connected channels
  const uniqueAccounts = useMemo(() => {
    const map = new Map();
    (accounts || []).forEach((acc) => {
      if (acc?.id && !map.has(acc.id)) map.set(acc.id, acc);
    });
    return Array.from(map.values());
  }, [accounts]);

  // Summary tab filter state
  const [dateRange, setDateRange] = useState('7d');
  const [customDates, setCustomDates] = useState(() => {
    const end = new Date();
    const start = new Date(end.getTime() - 14 * 86400000);
    return {
      start: start.toISOString().split('T')[0],
      end: end.toISOString().split('T')[0],
    };
  });
  const [selectedChannelFilter, setSelectedChannelFilter] = useState(() => searchParams.get('account') || 'all');
  const [selectedTag, setSelectedTag] = useState('');
  const [openDropdown, setOpenDropdown] = useState(null);
  const toolbarRef = useRef(null);

  // Live PostgreSQL analytics state
  const [analyticsPayload, setAnalyticsPayload] = useState(null);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [loadError, setLoadError] = useState('');

  // Close dropdown menus on outside click / Escape
  useEffect(() => {
    if (!openDropdown) return;
    const onPointerDown = (e) => {
      if (toolbarRef.current && !toolbarRef.current.contains(e.target)) {
        setOpenDropdown(null);
      }
    };
    const onKeyDown = (e) => {
      if (e.key === 'Escape') setOpenDropdown(null);
    };
    document.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [openDropdown]);

  const queryParams = useMemo(() => {
    const params = {
      range: dateRange,
      account: selectedChannelFilter !== 'all' ? selectedChannelFilter : undefined,
      tag: selectedTag || undefined,
    };
    if (dateRange === 'custom') {
      params.start = customDates.start;
      params.end = customDates.end;
    }
    return params;
  }, [dateRange, customDates, selectedChannelFilter, selectedTag]);

  const fetchFilteredAnalytics = useCallback(async () => {
    if (activeTab !== 'summary') return;
    setLoading(true);
    setLoadError('');
    try {
      const data = await analyticsService.getAccountAnalytics(queryParams);
      setAnalyticsPayload(data);
    } catch (err) {
      const msg = err?.response?.data?.error || 'Could not load insights. Please try again.';
      setLoadError(msg);
      showToast(msg, 'error');
    } finally {
      setLoading(false);
    }
  }, [activeTab, queryParams, showToast]);

  useEffect(() => {
    fetchFilteredAnalytics();
  }, [fetchFilteredAnalytics]);

  const handleSyncInsights = async () => {
    setSyncing(true);
    setLoadError('');
    try {
      const res = await analyticsService.syncInsights(selectedChannelFilter);
      showToast(`Synced live insights across ${res?.accounts_processed ?? 0} channel(s)!`, 'success');
      await fetchFilteredAnalytics();
    } catch (err) {
      const msg = err?.response?.data?.error || 'Failed to sync Meta insights.';
      showToast(msg, 'error');
    } finally {
      setSyncing(false);
    }
  };

  const handleExport = async (fileFormat = 'csv') => {
    setOpenDropdown(null);
    setExporting(true);
    try {
      const response = await analyticsService.exportInsights(queryParams, fileFormat);
      const blobUrl = URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = blobUrl;
      const ext = fileFormat === 'xlsx' ? 'xlsx' : 'csv';
      link.setAttribute('download', `socialsync-insights-${dateRange}.${ext}`);
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(blobUrl);
      showToast(`Exported filtered analytics as ${ext.toUpperCase()}.`, 'success');
    } catch (err) {
      showToast(err?.response?.data?.error || 'Failed to export analytics report.', 'error');
    } finally {
      setExporting(false);
    }
  };

  const activeRangeMeta = useMemo(
    () => DATE_RANGES.find((r) => r.id === dateRange) || DATE_RANGES[0],
    [dateRange]
  );

  const friendlyRangeTitle = activeRangeMeta.title;
  const previousPeriodLabel = activeRangeMeta.prev;
  const friendlyDates = useMemo(() => {
    const f = analyticsPayload?.filters;
    const start = f?.start_date || (dateRange === 'custom' ? customDates.start : '');
    const end = f?.end_date || (dateRange === 'custom' ? customDates.end : '');
    if (!start || !end) return '';
    return `${fmtDay(start, false)} – ${fmtDay(end, true)}`;
  }, [analyticsPayload, dateRange, customDates]);

  const selectedChannelObj = useMemo(() => {
    if (selectedChannelFilter === 'all') return null;
    return uniqueAccounts.find((a) => String(a.id) === String(selectedChannelFilter)) || null;
  }, [selectedChannelFilter, uniqueAccounts]);

  const isConnected = uniqueAccounts.length > 0;
  const availableTags = Array.isArray(analyticsPayload?.available_tags) ? analyticsPayload.available_tags : [];
  const kpis = analyticsPayload?.kpis || {};
  const growthData = Array.isArray(analyticsPayload?.growth_data) ? analyticsPayload.growth_data : [];
  const demographicsData = Array.isArray(analyticsPayload?.demographics_data) ? analyticsPayload.demographics_data : [];
  const topCities = Array.isArray(analyticsPayload?.top_cities) ? analyticsPayload.top_cities : [];
  const topPosts = Array.isArray(analyticsPayload?.top_posts) ? analyticsPayload.top_posts : [];

  const summaryCards = useMemo(() => {
    const apiCards = analyticsPayload?.summary_cards;
    if (!isConnected) {
      return [
        { id: 'likes', label: 'Likes', value: '--', delta: null, trendUp: true, tooltip: SUMMARY_TOOLTIPS.likes },
        { id: 'comments', label: 'Comments', value: '--', delta: null, trendUp: false, tooltip: SUMMARY_TOOLTIPS.comments },
        { id: 'impressions', label: 'Impressions', value: '--', delta: null, trendUp: true, tooltip: SUMMARY_TOOLTIPS.impressions },
        { id: 'engagement_rate', label: 'Engagement Rate', value: '--', delta: null, trendUp: true, tooltip: SUMMARY_TOOLTIPS.engagement_rate },
      ];
    }
    if (!Array.isArray(apiCards) || apiCards.length === 0) {
      return [
        { id: 'likes', label: 'Likes', value: loading ? '...' : '0', delta: '0.0%', trendUp: true, tooltip: SUMMARY_TOOLTIPS.likes },
        { id: 'comments', label: 'Comments', value: loading ? '...' : '0', delta: '0.0%', trendUp: true, tooltip: SUMMARY_TOOLTIPS.comments },
        { id: 'impressions', label: 'Impressions', value: loading ? '...' : '0', delta: '0.0%', trendUp: true, tooltip: SUMMARY_TOOLTIPS.impressions },
        { id: 'engagement_rate', label: 'Engagement Rate', value: loading ? '...' : '0.00%', delta: '0.0%', trendUp: true, tooltip: SUMMARY_TOOLTIPS.engagement_rate },
      ];
    }
    return apiCards.map((c) => ({
      id: c.id,
      label: c.label,
      value: c.display_value ?? formatCompact(c.value),
      delta: c.delta,
      trendUp: c.trend_up !== false,
      tooltip: SUMMARY_TOOLTIPS[c.id] || '',
    }));
  }, [analyticsPayload, isConnected, loading]);

  const overviewSentence = useMemo(() => {
    const byId = Object.fromEntries((analyticsPayload?.summary_cards || []).map((c) => [c.id, c]));
    const likes = Number(byId.likes?.value || 0);
    const comments = Number(byId.comments?.value || 0);
    const views = Number(byId.impressions?.value || 0);
    const net = Number(kpis.net_new_followers || 0);
    if (!likes && !comments && !views && !net) {
      return 'No activity recorded for these dates yet. Publish a post or press “Refresh data” to pull the latest numbers.';
    }
    const reactions = [];
    if (likes) reactions.push(`${formatCompact(likes)} like${likes === 1 ? '' : 's'}`);
    if (comments) reactions.push(`${formatCompact(comments)} comment${comments === 1 ? '' : 's'}`);
    const got = reactions.length ? `got ${reactions.join(' and ')}` : '';
    const seen = views ? `were seen ${formatCompact(views)} time${views === 1 ? '' : 's'}` : '';
    let sentence = seen || got ? `Your posts ${[seen, got].filter(Boolean).join(' and ')}.` : '';
    if (net > 0) sentence += ` You gained ${formatCompact(net)} new follower${net === 1 ? '' : 's'}.`;
    else if (net < 0) sentence += ` You lost ${formatCompact(Math.abs(net))} follower${net === -1 ? '' : 's'}.`;
    const eng = parseDelta(byId.engagement_rate?.delta);
    if (eng && Math.abs(eng) >= 1) sentence += ` Engagement is ${eng > 0 ? 'up' : 'down'} ${Math.abs(eng).toFixed(0)}% from the ${previousPeriodLabel}.`;
    return sentence.trim();
  }, [analyticsPayload, kpis, previousPeriodLabel]);

  return (
    <div className="flex flex-col w-full space-y-5">
      <PageHeader
        title="Insights"
        subtitle="Track performance and find your best posting times"
        tabs={INSIGHTS_TABS}
        activeTab={activeTab}
        onTabChange={switchTab}
      />

      {/* Sub-Module Panels Rendered Directly Inside Center Panel */}
      {activeTab === 'posts' ? (
        <PostAnalytics
          key={`${dateRange}-${selectedChannelFilter}-${selectedTag}-${customDates.start}-${customDates.end}`}
          sharedRange={dateRange}
          sharedCustomDates={customDates}
          sharedChannelFilter={selectedChannelFilter}
          sharedTag={selectedTag}
        />
      ) : activeTab === 'best-time' ? (
        <BestTimeToPost />
      ) : activeTab === 'reports' ? (
        <Reports />
      ) : (
        <div className="flex flex-col space-y-5">
          {/* Date Range + Channel / Tag / Sync / Export Toolbar */}
          <div
            ref={toolbarRef}
            className="flex flex-wrap items-center justify-between gap-3"
          >
            {/* Date Window Segmented Pills */}
            <div className="inline-flex items-center flex-wrap p-1 rounded-xl bg-surface-container-low border border-outline-variant/35">
              {DATE_RANGES.map((range) => {
                const selected = dateRange === range.id;
                return (
                  <button
                    key={range.id}
                    type="button"
                    onClick={() => setDateRange(range.id)}
                    className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                      selected
                        ? 'bg-surface-container-lowest text-on-surface shadow-xs border border-outline-variant/30'
                        : 'text-on-surface-variant hover:text-on-surface'
                    }`}
                  >
                    {range.label}
                  </button>
                );
              })}
            </div>

            {/* Right Controls: Sync | Channels v | Tags v | Export v */}
            <div className="flex items-center gap-2 flex-wrap relative z-30">
              {isConnected && (
                <button
                  type="button"
                  disabled={syncing}
                  onClick={handleSyncInsights}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-outline-variant/40 bg-surface-container-lowest text-on-surface hover:bg-surface-container text-xs font-semibold transition-colors cursor-pointer disabled:opacity-50"
                >
                  <span className={`material-symbols-outlined text-[15px] text-primary ${syncing ? 'animate-spin' : ''}`}>
                    sync
                  </span>
                  <span>{syncing ? 'Refreshing…' : 'Refresh data'}</span>
                </button>
              )}

              {/* Channels Dropdown */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setOpenDropdown((p) => (p === 'channels' ? null : 'channels'))}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-semibold transition-colors cursor-pointer ${
                    selectedChannelObj
                      ? 'border-primary/40 bg-primary/8 text-primary'
                      : 'border-outline-variant/40 bg-surface-container-lowest text-on-surface hover:bg-surface-container'
                  }`}
                >
                  {selectedChannelObj ? <AccountAvatar acc={selectedChannelObj} size={20} /> : <span className="material-symbols-outlined text-[16px]">grid_view</span>}
                  <span>
                    {selectedChannelObj
                      ? `@${String(selectedChannelObj.username).replace(/^@/, '')}`
                      : 'All accounts'}
                  </span>
                  <span className="material-symbols-outlined text-[15px]">expand_more</span>
                </button>

                {openDropdown === 'channels' && (
                  <div className="absolute right-0 top-full mt-1.5 w-60 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-1.5 z-50 space-y-0.5">
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedChannelFilter('all');
                        setOpenDropdown(null);
                      }}
                      className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-xs font-semibold cursor-pointer ${
                        selectedChannelFilter === 'all'
                          ? 'bg-primary/10 text-primary'
                          : 'text-on-surface hover:bg-surface-container'
                      }`}
                    >
                      <span>All accounts ({uniqueAccounts.length})</span>
                    </button>
                    {uniqueAccounts.map((acc) => {
                      const cfg = getChannelConfig(acc.platform);
                      const chosen = String(selectedChannelFilter) === String(acc.id);
                      return (
                        <button
                          key={acc.id}
                          type="button"
                          onClick={() => {
                            setSelectedChannelFilter(acc.id);
                            setSelectedAccount(acc);
                            setOpenDropdown(null);
                          }}
                          className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                            chosen
                              ? 'bg-primary/10 text-primary'
                              : 'text-on-surface hover:bg-surface-container'
                          }`}
                        >
                          <span className="flex items-center gap-2 min-w-0">
                            <AccountAvatar acc={acc} size={26} />
                            <span className="truncate">
                              @{String(acc.username || cfg.label).replace(/^@/, '')}
                            </span>
                          </span>
                          {chosen && (
                            <span className="material-symbols-outlined text-[15px] text-primary">
                              check
                            </span>
                          )}
                        </button>
                      );
                    })}
                    <div className="pt-1 mt-1 border-t border-outline-variant/25">
                      <button
                        type="button"
                        onClick={() => {
                          setOpenDropdown(null);
                          openConnectChannelModal(null);
                        }}
                        className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs font-bold text-primary hover:bg-primary/8 cursor-pointer"
                      >
                        <span className="material-symbols-outlined text-[16px]">add_circle</span>
                        <span>Connect a Channel</span>
                      </button>
                    </div>
                  </div>
                )}
              </div>

              {/* Tags Dropdown */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setOpenDropdown((p) => (p === 'tags' ? null : 'tags'))}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-semibold transition-colors cursor-pointer ${
                    selectedTag
                      ? 'border-primary/40 bg-primary/8 text-primary'
                      : 'border-outline-variant/40 bg-surface-container-lowest text-on-surface hover:bg-surface-container'
                  }`}
                >
                  <span className="material-symbols-outlined text-[16px]">sell</span>
                  <span>{selectedTag ? `#${selectedTag}` : 'Campaign tag'}</span>
                  <span className="material-symbols-outlined text-[15px]">expand_more</span>
                </button>

                {openDropdown === 'tags' && (
                  <div className="absolute right-0 top-full mt-1.5 w-52 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-1.5 z-50 space-y-0.5">
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedTag('');
                        setOpenDropdown(null);
                      }}
                      className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                        !selectedTag
                          ? 'bg-primary/10 text-primary'
                          : 'text-on-surface hover:bg-surface-container'
                      }`}
                    >
                      All posts (no tag filter)
                    </button>
                    {availableTags.length === 0 ? (
                      <p className="px-2.5 py-2 text-[11px] text-on-surface-variant">
                        No campaign tags found yet.
                      </p>
                    ) : (
                      availableTags.map((tag) => (
                        <button
                          key={tag}
                          type="button"
                          onClick={() => {
                            setSelectedTag(tag);
                            setOpenDropdown(null);
                          }}
                          className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                            selectedTag === tag
                              ? 'bg-primary/10 text-primary'
                              : 'text-on-surface hover:bg-surface-container'
                          }`}
                        >
                          #{tag}
                        </button>
                      ))
                    )}
                  </div>
                )}
              </div>

              {/* Export Dropdown */}
              <div className="relative">
                <button
                  type="button"
                  disabled={exporting}
                  onClick={() => setOpenDropdown((p) => (p === 'export' ? null : 'export'))}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-outline-variant/40 bg-surface-container-lowest text-on-surface hover:bg-surface-container text-xs font-semibold transition-colors cursor-pointer disabled:opacity-50"
                >
                  <span className="material-symbols-outlined text-[16px]">
                    {exporting ? 'hourglass_top' : 'download'}
                  </span>
                  <span>{exporting ? 'Exporting...' : 'Export'}</span>
                  <span className="material-symbols-outlined text-[15px]">expand_more</span>
                </button>

                {openDropdown === 'export' && (
                  <div className="absolute right-0 top-full mt-1.5 w-52 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-1.5 z-50 space-y-0.5">
                    <button
                      type="button"
                      onClick={() => handleExport('csv')}
                      className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs font-semibold text-on-surface hover:bg-surface-container cursor-pointer"
                    >
                      <span className="material-symbols-outlined text-[16px] text-primary">table_view</span>
                      <span>Download as CSV</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleExport('xlsx')}
                      className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs font-semibold text-on-surface hover:bg-surface-container cursor-pointer"
                    >
                      <span className="material-symbols-outlined text-[16px] text-primary">grid_on</span>
                      <span>Download Excel (.xlsx)</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setOpenDropdown(null);
                        switchTab('reports');
                      }}
                      className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs font-semibold text-on-surface hover:bg-surface-container cursor-pointer"
                    >
                      <span className="material-symbols-outlined text-[16px] text-primary">description</span>
                      <span>Create a full report</span>
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Custom Date Picker Strip */}
          {dateRange === 'custom' && (
            <div className="flex flex-wrap items-center gap-3 px-4 py-2.5 rounded-xl bg-surface-container-lowest border border-outline-variant/35 text-xs">
              <span className="font-semibold text-on-surface-variant">Show from</span>
              <input
                type="date"
                value={customDates.start}
                onChange={(e) => setCustomDates((p) => ({ ...p, start: e.target.value }))}
                className="px-2.5 py-1 rounded-lg border border-outline-variant/40 bg-surface-container-low text-on-surface text-xs"
              />
              <span className="text-outline">to</span>
              <input
                type="date"
                value={customDates.end}
                onChange={(e) => setCustomDates((p) => ({ ...p, end: e.target.value }))}
                className="px-2.5 py-1 rounded-lg border border-outline-variant/40 bg-surface-container-low text-on-surface text-xs"
              />
            </div>
          )}

          {loadError && (
            <div className="p-3 rounded-xl bg-error-container/35 border border-error/30 text-xs text-error flex items-center justify-between gap-2">
              <span>{loadError}</span>
              <button type="button" onClick={fetchFilteredAnalytics} className="font-bold underline cursor-pointer">
                Retry
              </button>
            </div>
          )}

          {/* Disconnected Empty State */}
          {!isConnected && (
            <div
              className="relative overflow-hidden rounded-2xl border border-primary/15 bg-gradient-to-br from-surface-container-lowest via-primary/5 to-surface-container-low px-6 py-16 text-center shadow-xs"
              style={{
                backgroundImage:
                  'linear-gradient(to right, rgba(11, 122, 75, 0.055) 1px, transparent 1px), linear-gradient(to bottom, rgba(11, 122, 75, 0.055) 1px, transparent 1px)',
                backgroundSize: '44px 44px',
              }}
            >
              <div className="relative z-10 max-w-lg mx-auto space-y-3">
                <h2 className="font-headline-lg text-2xl sm:text-[26px] font-bold text-on-surface tracking-tight">
                  Turn your posts into insights 🔥
                </h2>
                <p className="text-sm text-on-surface-variant">
                  Understand your performance and spot opportunities without the guesswork.
                </p>
                <div className="pt-2">
                  <button
                    type="button"
                    onClick={() => openConnectChannelModal(null)}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-primary-container hover:bg-primary text-on-primary-container text-xs font-bold shadow-sm transition-colors cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[17px]">add</span>
                    <span>Connect a Channel</span>
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Plain-language overview */}
          {isConnected && (
            <div className="rounded-2xl border border-primary/15 bg-gradient-to-br from-primary/8 via-surface-container-lowest to-surface-container-lowest p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center gap-3 sm:gap-4">
              <div className="hidden sm:flex w-11 h-11 shrink-0 rounded-2xl bg-primary/12 text-primary items-center justify-center">
                <span className="material-symbols-outlined text-[24px]">insights</span>
              </div>
              <div className="min-w-0 flex-1">
                <p className="text-[11px] font-bold uppercase tracking-wide text-primary">
                  {friendlyRangeTitle} · {friendlyDates}
                </p>
                <p className="mt-0.5 text-sm sm:text-[15px] font-semibold text-on-surface leading-snug">
                  {loading && !analyticsPayload ? 'Loading your numbers…' : overviewSentence}
                </p>
                <p className="mt-1 text-xs text-on-surface-variant">
                  {selectedChannelObj
                    ? `Showing @${String(selectedChannelObj.username).replace(/^@/, '')} only.`
                    : `Showing all ${uniqueAccounts.length} connected account${uniqueAccounts.length === 1 ? '' : 's'}.`}
                  {' '}Percentages compare with the {previousPeriodLabel}.
                </p>
              </div>
              {loading && (
                <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-on-surface-variant">
                  <span className="material-symbols-outlined text-[15px] animate-spin">progress_activity</span>
                  Updating…
                </span>
              )}
            </div>
          )}

          {/* Metric cards */}
          <div className="space-y-3">
            <div className="flex items-end justify-between gap-2">
              <div>
                <h2 className="text-base font-bold text-on-surface tracking-tight">How your posts did</h2>
                <p className="text-xs text-on-surface-variant">Reactions to the posts you published in this period</p>
              </div>
            </div>

            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
              {summaryCards.map((card) => (
                <MetricCard
                  key={card.id}
                  meta={METRIC_META[card.id] || { icon: 'analytics', label: card.label, hint: card.tooltip }}
                  value={card.value}
                  delta={isConnected ? card.delta : null}
                  dimmed={!isConnected}
                />
              ))}
            </div>
          </div>

          {isConnected && (
            <div className="space-y-3">
              <div>
                <h2 className="text-base font-bold text-on-surface tracking-tight">Your account</h2>
                <p className="text-xs text-on-surface-variant">Followers and what people did on your profile</p>
              </div>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
                <MetricCard
                  meta={{
                    ...METRIC_META.followers,
                    label: selectedChannelObj
                      ? `${getChannelConfig(selectedChannelObj.platform)?.name || 'Account'} followers`
                      : METRIC_META.followers.label,
                  }}
                  value={formatCompact(kpis.combined_followers ?? 0)}
                  delta={kpis.followers_change_pct || '0.0%'}
                  extra={
                    Number(kpis.net_new_followers)
                      ? `${Number(kpis.net_new_followers) > 0 ? '+' : ''}${formatCompact(kpis.net_new_followers)} in this period`
                      : null
                  }
                />
                <MetricCard
                  meta={METRIC_META.profile_visits}
                  value={formatCompact(kpis.profile_visits ?? 0)}
                  delta={kpis.profile_visits_growth || '0.0%'}
                />
                <MetricCard
                  meta={METRIC_META.inquiries}
                  value={formatCompact(kpis.inbound_inquiries ?? 0)}
                  delta={kpis.inbound_growth || '0.0%'}
                />
                <MetricCard
                  meta={METRIC_META.ctr}
                  value={formatCompact(kpis.website_clicks ?? 0)}
                  delta={kpis.blended_ctr_growth || '0.0%'}
                  extra={
                    Number(kpis.website_clicks)
                      ? `${kpis.blended_ctr || '0%'} of profile visitors tapped your link`
                      : null
                  }
                />
              </div>
            </div>
          )}

          {!isConnected ? (
            <div className="space-y-3 pt-1">
              <h2 className="text-base font-bold text-on-surface tracking-tight">Your best posts</h2>
              <div className="rounded-2xl border border-outline-variant/30 bg-surface-container-lowest/70 p-8 text-center space-y-2">
                <p className="text-sm font-semibold text-on-surface">Nothing to show yet</p>
                <p className="text-xs text-on-surface-variant max-w-md mx-auto">
                  Connect your Instagram or Facebook account and your best posts, follower growth and audience details will appear here.
                </p>
              </div>
            </div>
          ) : (
            <div className="space-y-5">
              {/* Follower growth & best posts */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                <div className="lg:col-span-7 bg-surface-container-lowest rounded-2xl border border-outline-variant/30 p-4 sm:p-5 shadow-xs flex flex-col gap-4 min-w-0">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h2 className="font-headline-md text-base text-on-surface font-bold">Follower growth</h2>
                      <p className="text-xs text-on-surface-variant">
                        Your follower count day by day for{' '}
                        {selectedChannelObj ? `@${String(selectedChannelObj.username).replace(/^@/, '')}` : 'all accounts'}
                      </p>
                    </div>
                    <span className="shrink-0 px-2.5 py-1 rounded-full bg-primary/10 text-primary text-[11px] font-bold">
                      {friendlyRangeTitle}
                    </span>
                  </div>

                  <div className="flex-1 min-h-[230px] w-full">
                    {growthData.length === 0 ? (
                      <div className="h-full rounded-xl bg-surface-container-low/50 border border-dashed border-outline-variant/40 flex flex-col items-center justify-center text-center p-4 gap-2">
                        <span className="material-symbols-outlined text-[28px] text-outline">show_chart</span>
                        <p className="text-xs font-semibold text-on-surface">No follower history for these dates yet</p>
                        <p className="text-[11px] text-on-surface-variant max-w-xs">
                          We save your follower count once a day. Press “Refresh data” to save today’s count now.
                        </p>
                        <button
                          type="button"
                          disabled={syncing}
                          onClick={handleSyncInsights}
                          className="mt-1 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-primary/10 text-primary text-xs font-bold hover:bg-primary/15 cursor-pointer disabled:opacity-50"
                        >
                          <span className={`material-symbols-outlined text-[15px] ${syncing ? 'animate-spin' : ''}`}>sync</span>
                          {syncing ? 'Refreshing…' : 'Refresh data'}
                        </button>
                      </div>
                    ) : (
                      <ResponsiveContainer width="100%" height="100%">
                        <AreaChart data={growthData} margin={{ top: 10, right: 10, left: -12, bottom: 0 }}>
                          <defs>
                            <linearGradient id="growthGrad" x1="0" y1="0" x2="0" y2="1">
                              <stop offset="5%" stopColor="#0B7A4B" stopOpacity={0.35} />
                              <stop offset="95%" stopColor="#0B7A4B" stopOpacity={0} />
                            </linearGradient>
                          </defs>
                          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#C6C5D4" strokeOpacity={0.35} />
                          <XAxis dataKey="label" stroke="#85879A" fontSize={11} tickLine={false} minTickGap={16} />
                          <YAxis stroke="#85879A" fontSize={11} tickLine={false} width={48} allowDecimals={false} tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 100) / 10}k` : v)} />
                          <Tooltip
                            formatter={(v) => [Number(v).toLocaleString('en-US'), 'Followers']}
                            contentStyle={{ borderRadius: 12, fontSize: 12 }}
                          />
                          <Area
                            type="monotone"
                            dataKey="followers"
                            name="Followers"
                            stroke="#0B7A4B"
                            strokeWidth={3}
                            fillOpacity={1}
                            fill="url(#growthGrad)"
                          />
                        </AreaChart>
                      </ResponsiveContainer>
                    )}
                  </div>
                </div>

                <div className="lg:col-span-5 bg-surface-container-lowest rounded-2xl border border-outline-variant/30 p-4 sm:p-5 shadow-xs flex flex-col gap-4 min-w-0">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h2 className="font-headline-md text-base text-on-surface font-bold">Your best posts</h2>
                      <p className="text-xs text-on-surface-variant">Ranked by how many viewers reacted</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => switchTab('posts')}
                      className="shrink-0 text-xs font-bold text-primary hover:underline cursor-pointer"
                    >
                      See all →
                    </button>
                  </div>

                  {topPosts.length === 0 ? (
                    <div className="py-8 px-4 text-center rounded-xl bg-surface-container-low/50 border border-dashed border-outline-variant/40 space-y-1">
                      <span className="material-symbols-outlined text-[28px] text-outline">image</span>
                      <p className="text-xs font-semibold text-on-surface">No posts in this period</p>
                      <p className="text-[11px] text-on-surface-variant">Try a longer date range, or publish a post from Create Post.</p>
                    </div>
                  ) : (
                    <ol className="space-y-2">
                      {topPosts.slice(0, 5).map((post, idx) => {
                        const Wrapper = post.permalink ? 'a' : 'div';
                        const wrapperProps = post.permalink
                          ? { href: post.permalink, target: '_blank', rel: 'noreferrer', title: 'Open on Instagram/Facebook' }
                          : {};
                        return (
                          <li key={post.id}>
                            <Wrapper
                              {...wrapperProps}
                              className="flex items-center gap-3 p-2 rounded-xl bg-surface-container-low/60 border border-outline-variant/25 hover:border-primary/30 transition-colors"
                            >
                              <span className={`w-6 shrink-0 text-center text-xs font-extrabold ${idx === 0 ? 'text-amber-500' : 'text-outline'}`}>
                                {idx + 1}
                              </span>
                              <div className="relative w-11 h-11 shrink-0 rounded-lg overflow-hidden bg-surface-container">
                                {post.thumbnail_url ? (
                                  <img src={post.thumbnail_url} alt="" className="w-full h-full object-cover" loading="lazy" />
                                ) : (
                                  <div className="w-full h-full flex items-center justify-center">
                                    <ChannelBrandIcon platform={post.platform} size={24} rounded="rounded-md" />
                                  </div>
                                )}
                              </div>
                              <div className="min-w-0 flex-1">
                                <p className="text-xs font-bold text-on-surface truncate">
                                  {post.caption || post.title || 'Untitled post'}
                                </p>
                                <p className="text-[11px] text-on-surface-variant truncate">
                                  ❤ {formatCompact(post.likes)} · 💬 {formatCompact(post.comments)} · 👁 {formatCompact(post.reach)}
                                  {post.date ? ` · ${post.date}` : ''}
                                </p>
                              </div>
                              <span
                                title="Engagement rate"
                                className="shrink-0 px-2 py-0.5 rounded-md bg-primary/10 text-primary text-[10px] font-bold"
                              >
                                {post.rate}
                              </span>
                            </Wrapper>
                          </li>
                        );
                      })}
                    </ol>
                  )}
                </div>
              </div>
              
{/* Demographics & Where your followers live Split */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                {/* Age & Gender Demographics (7 cols) */}
                <div className="lg:col-span-7 bg-surface-container-lowest rounded-2xl border border-outline-variant/30 p-4 sm:p-5 shadow-xs flex flex-col gap-4 min-w-0">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h2 className="font-headline-md text-base text-on-surface font-bold">
                        Who follows you
                      </h2>
                      <p className="text-xs text-on-surface-variant">
                        Age groups and gender of your followers (%)
                      </p>
                    </div>
                    <div className="flex items-center gap-3 text-[11px] font-semibold text-on-surface-variant shrink-0">
                      <span className="inline-flex items-center gap-1.5">
                        <span className="w-2.5 h-2.5 rounded-xs bg-[#12C97A]" /> Female
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <span className="w-2.5 h-2.5 rounded-xs bg-[#8B7CF6]" /> Male
                      </span>
                    </div>
                  </div>

                  <div className="flex-1 min-h-[210px] w-full">
                    {demographicsData.length === 0 ? (
                      <div className="h-full rounded-xl bg-surface-container-low/50 border border-dashed border-outline-variant/40 flex items-center justify-center text-center p-4 text-xs text-on-surface-variant">
                        Instagram shares age and gender only for accounts with 100+ followers. Press “Refresh data” after you reach that.
                      </div>
                    ) : (
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={demographicsData} margin={{ top: 10, right: 10, left: -25, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#C6C5D4" strokeOpacity={0.35} />
                          <XAxis dataKey="age" stroke="#85879A" fontSize={12} tickLine={false} />
                          <YAxis stroke="#85879A" fontSize={12} tickLine={false} width={56} tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 100) / 10}k` : v)} />
                          <Tooltip />
                          <Bar dataKey="female" fill="#12C97A" radius={[4, 4, 0, 0]} />
                          <Bar dataKey="male" fill="#8B7CF6" radius={[4, 4, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    )}
                  </div>
                </div>

                {/* Where your followers live (5 cols) */}
                <div className="lg:col-span-5 bg-surface-container-lowest rounded-2xl border border-outline-variant/30 p-4 sm:p-5 shadow-xs flex flex-col gap-4 min-w-0">
                  <div>
                    <h2 className="font-headline-md text-base text-on-surface font-bold">
                      Where your followers live
                    </h2>
                    <p className="text-xs text-on-surface-variant">
                      Top cities by number of followers
                    </p>
                  </div>

                  {topCities.length === 0 ? (
                    <div className="flex-1 min-h-[160px] flex items-center justify-center rounded-xl bg-surface-container-low/50 border border-dashed border-outline-variant/40 text-center px-4 text-xs text-on-surface-variant">
                      No city details yet. Instagram shares this once you have 100+ followers.
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {topCities.map((hub) => (
                        <div key={hub.city} className="space-y-1.5">
                          <div className="flex items-center justify-between text-xs font-semibold">
                            <span className="text-on-surface">{hub.city}</span>
                            <span className="text-primary">
                              {formatCompact(hub.count)} ({hub.pct}%)
                            </span>
                          </div>
                          <div className="w-full h-2 rounded-full bg-surface-container overflow-hidden">
                            <div
                              className="bg-primary-container h-full rounded-full"
                              style={{ width: `${Math.min(100, hub.pct)}%` }}
                            />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
