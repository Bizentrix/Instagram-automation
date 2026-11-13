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
import AiInsights from '../ai-insights/AiInsights';
import Reports from '../reports/Reports';

const INSIGHTS_TABS = [
  { id: 'summary', label: 'Summary', icon: 'monitoring' },
  { id: 'posts', label: 'Post Analytics', icon: 'analytics' },
  { id: 'best-time', label: 'Best Time to Post', icon: 'schedule' },
  { id: 'ai', label: 'AI Insights', icon: 'auto_awesome' },
  { id: 'reports', label: 'Reports', icon: 'description' },
];

const DATE_RANGES = [
  { id: '7d', label: '7 Days' },
  { id: '30d', label: '30 Days' },
  { id: 'mtd', label: 'Month to Date' },
  { id: 'last_month', label: 'Last Month' },
  { id: 'custom', label: 'Custom' },
];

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

  const switchTab = (tabId) => {
    setSearchParams({ tab: tabId }, { replace: true });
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
  const [selectedChannelFilter, setSelectedChannelFilter] = useState('all');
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
      const msg = err?.response?.data?.error || 'Could not load insights from PostgreSQL.';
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

  return (
    <div className="flex flex-col w-full space-y-5">
      {/* Top Insights Header & Center Panel Tab Hub */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-primary/12 text-primary flex items-center justify-center">
            <span className="material-symbols-outlined text-[20px]">monitoring</span>
          </div>
          <div>
            <h1 className="font-headline-lg text-2xl text-on-surface tracking-tight font-bold">
              Insights
            </h1>
            <p className="text-xs text-on-surface-variant">
              Performance summary, post metrics, optimal timing, AI analysis &amp; exportable reports
            </p>
          </div>
        </div>

        {/* Center Panel Sub-Module Switcher */}
        <div
          role="tablist"
          aria-label="Insights sections"
          className="inline-flex items-center flex-wrap gap-1 p-1 rounded-xl bg-surface-container-low border border-outline-variant/35"
        >
          {INSIGHTS_TABS.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => switchTab(tab.id)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  active
                    ? 'bg-primary-container text-on-primary shadow-xs'
                    : 'text-on-surface-variant hover:text-on-surface hover:bg-surface-container/60'
                }`}
              >
                <span className="material-symbols-outlined text-[15px]">{tab.icon}</span>
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>
      </div>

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
      ) : activeTab === 'ai' ? (
        <AiInsights />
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
                  <span>{syncing ? 'Syncing...' : 'Sync'}</span>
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
                  <span className="material-symbols-outlined text-[16px]">grid_view</span>
                  <span>
                    {selectedChannelObj
                      ? `@${String(selectedChannelObj.username).replace(/^@/, '')}`
                      : 'Channels'}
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
                      <span>All Channels ({uniqueAccounts.length})</span>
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
                            <ChannelBrandIcon platform={acc.platform} size={20} rounded="rounded-md" />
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
                  <span>{selectedTag ? `#${selectedTag}` : 'Tags'}</span>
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
                      All Tags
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
                      <span>Download Summary CSV</span>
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
                      <span>Open Full Reports</span>
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Custom Date Picker Strip */}
          {dateRange === 'custom' && (
            <div className="flex flex-wrap items-center gap-3 px-4 py-2.5 rounded-xl bg-surface-container-lowest border border-outline-variant/35 text-xs">
              <span className="font-semibold text-on-surface-variant">Custom Period:</span>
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
                  'linear-gradient(to right, rgba(74, 63, 209, 0.055) 1px, transparent 1px), linear-gradient(to bottom, rgba(74, 63, 209, 0.055) 1px, transparent 1px)',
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
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-primary-container hover:bg-primary text-on-primary text-xs font-bold shadow-sm transition-colors cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[17px]">add</span>
                    <span>Connect a Channel</span>
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Summary 4 Metric Cards (Likes, Comments, Impressions, Engagement Rate) */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <h2 className="text-base font-bold text-on-surface tracking-tight">Summary</h2>
                {analyticsPayload?.filters?.start_date && (
                  <span className="text-[11px] text-on-surface-variant">
                    ({analyticsPayload.filters.start_date} → {analyticsPayload.filters.end_date})
                  </span>
                )}
              </div>
              {loading && (
                <span className="text-[11px] font-medium text-on-surface-variant">
                  Refreshing metrics...
                </span>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {summaryCards.map((card) => (
                <div
                  key={card.id}
                  className={`rounded-2xl border p-4 transition-colors ${
                    isConnected
                      ? 'bg-surface-container-lowest border-outline-variant/35 shadow-xs'
                      : 'bg-surface-container-lowest/70 border-outline-variant/30 opacity-85'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-on-surface-variant">
                      {card.label}
                    </span>
                    <span
                      title={card.tooltip}
                      className="material-symbols-outlined text-[16px] text-outline cursor-help"
                    >
                      info
                    </span>
                  </div>

                  <div className="mt-3 flex items-baseline justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className={`material-symbols-outlined text-[18px] ${
                          !isConnected
                            ? 'text-outline'
                            : card.trendUp
                              ? 'text-emerald-600'
                              : 'text-rose-500'
                        }`}
                      >
                        {card.trendUp ? 'trending_up' : 'trending_down'}
                      </span>
                      <span className="font-headline-md text-xl font-bold text-on-surface">
                        {card.value}
                      </span>
                    </div>
                    {card.delta && (
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                          card.trendUp
                            ? 'bg-emerald-500/12 text-emerald-700'
                            : 'bg-rose-500/12 text-rose-700'
                        }`}
                      >
                        {card.delta}
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {!isConnected ? (
            <div className="space-y-3 pt-1">
              <h2 className="text-base font-bold text-on-surface tracking-tight">Top Posts</h2>
              <div className="rounded-2xl border border-outline-variant/30 bg-surface-container-lowest/70 p-8 text-center space-y-2">
                <p className="text-sm font-semibold text-on-surface">No published channel data yet</p>
                <p className="text-xs text-on-surface-variant max-w-md mx-auto">
                  Connect an Instagram Business or Facebook Page channel to rank top-performing posts, audience growth curves, and demographic hubs.
                </p>
              </div>
            </div>
          ) : (
            <div className="space-y-5">
              {/* Connected KPI Strip */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="bg-surface-container-lowest p-4 rounded-2xl border border-outline-variant/30 shadow-xs space-y-1">
                  <span className="font-label-sm text-[11px] text-outline uppercase font-semibold">
                    {selectedChannelObj
                      ? `${getChannelConfig(selectedChannelObj.platform).label} Followers`
                      : 'Combined Audience Followers'}
                  </span>
                  <div className="flex items-baseline gap-2">
                    <span className="font-headline-lg text-2xl font-bold text-on-surface">
                      {formatCompact(kpis.combined_followers ?? 0)}
                    </span>
                    <span className="text-xs font-bold text-emerald-600">
                      {kpis.followers_change_pct || '0.0%'}
                    </span>
                  </div>
                </div>

                <div className="bg-surface-container-lowest p-4 rounded-2xl border border-outline-variant/30 shadow-xs space-y-1">
                  <span className="font-label-sm text-[11px] text-outline uppercase font-semibold">
                    Active Profile Visits
                  </span>
                  <div className="flex items-baseline gap-2">
                    <span className="font-headline-lg text-2xl font-bold text-on-surface">
                      {formatCompact(kpis.profile_visits ?? 0)}
                    </span>
                    <span className="text-xs font-bold text-primary">
                      {kpis.profile_visits_growth || '0.0%'}
                    </span>
                  </div>
                </div>

                <div className="bg-surface-container-lowest p-4 rounded-2xl border border-outline-variant/30 shadow-xs space-y-1">
                  <span className="font-label-sm text-[11px] text-outline uppercase font-semibold">
                    Inbound Inquiries
                  </span>
                  <div className="flex items-baseline gap-2">
                    <span className="font-headline-lg text-2xl font-bold text-on-surface">
                      {formatCompact(kpis.inbound_inquiries ?? 0)}
                    </span>
                    <span className="text-xs font-bold text-secondary">
                      {kpis.inbound_growth || '0.0%'}
                    </span>
                  </div>
                </div>

                <div className="bg-surface-container-lowest p-4 rounded-2xl border border-outline-variant/30 shadow-xs space-y-1">
                  <span className="font-label-sm text-[11px] text-outline uppercase font-semibold">
                    Blended CTR &amp; Clicks
                  </span>
                  <div className="flex items-baseline gap-2">
                    <span className="font-headline-lg text-2xl font-bold text-on-surface">
                      {kpis.blended_ctr || '0.00%'}
                    </span>
                    <span className="text-xs font-bold text-emerald-600">
                      {kpis.blended_ctr_growth || '0.0%'}
                    </span>
                  </div>
                </div>
              </div>

              {/* Audience Growth & Top Posts Row */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                {/* Audience Growth Chart (7 cols) */}
                <div className="lg:col-span-7 bg-surface-container-lowest rounded-2xl border border-outline-variant/30 p-5 shadow-xs space-y-4">
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 className="font-headline-md text-base text-on-surface font-bold">
                        Audience Growth &amp; Velocity
                      </h2>
                      <p className="text-xs text-on-surface-variant">
                        Follower trajectory across {selectedChannelObj ? `@${String(selectedChannelObj.username).replace(/^@/, '')}` : 'connected channels'}
                      </p>
                    </div>
                    <span className="px-2.5 py-1 rounded-full bg-primary/10 text-primary text-[11px] font-bold">
                      {activeRangeMeta.label}
                    </span>
                  </div>

                  <div className="h-[230px] w-full">
                    {growthData.length === 0 ? (
                      <div className="h-full rounded-xl bg-surface-container-low/50 border border-dashed border-outline-variant/40 flex flex-col items-center justify-center text-center p-4">
                        <p className="text-xs font-semibold text-on-surface">No follower snapshots in this window yet</p>
                        <p className="text-[11px] text-on-surface-variant mt-1">Click Sync to record daily AccountInsightSnapshot history.</p>
                      </div>
                    ) : (
                      <ResponsiveContainer width="100%" height="100%">
                        <AreaChart data={growthData} margin={{ top: 10, right: 10, left: -12, bottom: 0 }}>
                          <defs>
                            <linearGradient id="growthGrad" x1="0" y1="0" x2="0" y2="1">
                              <stop offset="5%" stopColor="#4a3fd1" stopOpacity={0.35} />
                              <stop offset="95%" stopColor="#4a3fd1" stopOpacity={0} />
                            </linearGradient>
                          </defs>
                          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#C6C5D4" strokeOpacity={0.35} />
                          <XAxis dataKey="label" stroke="#85879A" fontSize={12} tickLine={false} />
                          <YAxis stroke="#85879A" fontSize={12} tickLine={false} />
                          <Tooltip />
                          <Area
                            type="monotone"
                            dataKey="followers"
                            stroke="#4a3fd1"
                            strokeWidth={3}
                            fillOpacity={1}
                            fill="url(#growthGrad)"
                          />
                        </AreaChart>
                      </ResponsiveContainer>
                    )}
                  </div>
                </div>

                {/* Top Posts (5 cols) */}
                <div className="lg:col-span-5 bg-surface-container-lowest rounded-2xl border border-outline-variant/30 p-5 shadow-xs space-y-4">
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 className="font-headline-md text-base text-on-surface font-bold">
                        Top Posts
                      </h2>
                      <p className="text-xs text-on-surface-variant">
                        Ranked posts matching active channel, date &amp; tag filters
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => switchTab('posts')}
                      className="text-xs font-bold text-primary hover:underline cursor-pointer"
                    >
                      Deep Dive →
                    </button>
                  </div>

                  {topPosts.length === 0 ? (
                    <div className="py-8 text-center rounded-xl bg-surface-container-low/50 border border-dashed border-outline-variant/40 text-xs text-on-surface-variant">
                      No post insight snapshots match this filter window yet.
                    </div>
                  ) : (
                    <div className="space-y-2.5">
                      {topPosts.slice(0, 5).map((post) => (
                        <div
                          key={post.id}
                          className="flex items-center gap-3 p-2.5 rounded-xl bg-surface-container-low/60 border border-outline-variant/25"
                        >
                          <ChannelBrandIcon platform={post.platform} size={28} rounded="rounded-lg" />
                          <div className="min-w-0 flex-1">
                            <p className="text-xs font-bold text-on-surface truncate">
                              {post.title || 'Published Social Post'}
                            </p>
                            <p className="text-[11px] text-on-surface-variant truncate">
                              {post.account_handle} · {formatCompact(post.reach)} reach · {formatCompact(post.likes)} likes
                            </p>
                          </div>
                          <span className="px-2 py-0.5 rounded-md bg-primary/10 text-primary text-[10px] font-bold">
                            {post.rate}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              {/* Demographics & Top Geographic Hubs Split */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                {/* Age & Gender Demographics (7 cols) */}
                <div className="lg:col-span-7 bg-surface-container-lowest rounded-2xl border border-outline-variant/30 p-5 shadow-xs space-y-4">
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 className="font-headline-md text-base text-on-surface font-bold">
                        Age &amp; Gender Demographics
                      </h2>
                      <p className="text-xs text-on-surface-variant">
                        Follower distribution from synced Meta audience demographics
                      </p>
                    </div>
                    <div className="flex items-center gap-3 text-[11px] font-semibold text-on-surface-variant">
                      <span className="inline-flex items-center gap-1.5">
                        <span className="w-2.5 h-2.5 rounded-xs bg-[#635beb]" /> Female
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <span className="w-2.5 h-2.5 rounded-xs bg-[#8B7CF6]" /> Male
                      </span>
                    </div>
                  </div>

                  <div className="h-[210px] w-full">
                    {demographicsData.length === 0 ? (
                      <div className="h-full rounded-xl bg-surface-container-low/50 border border-dashed border-outline-variant/40 flex items-center justify-center text-center p-4 text-xs text-on-surface-variant">
                        No demographic age/gender breakdown synced yet (requires Meta follower_demographics permission).
                      </div>
                    ) : (
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={demographicsData} margin={{ top: 10, right: 10, left: -25, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#C6C5D4" strokeOpacity={0.35} />
                          <XAxis dataKey="age" stroke="#85879A" fontSize={12} tickLine={false} />
                          <YAxis stroke="#85879A" fontSize={12} tickLine={false} />
                          <Tooltip />
                          <Bar dataKey="female" fill="#635beb" radius={[4, 4, 0, 0]} />
                          <Bar dataKey="male" fill="#8B7CF6" radius={[4, 4, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    )}
                  </div>
                </div>

                {/* Top Geographic Hubs (5 cols) */}
                <div className="lg:col-span-5 bg-surface-container-lowest rounded-2xl border border-outline-variant/30 p-5 shadow-xs space-y-4">
                  <div>
                    <h2 className="font-headline-md text-base text-on-surface font-bold">
                      Top Geographic Hubs
                    </h2>
                    <p className="text-xs text-on-surface-variant">
                      Cities with highest follower presence from synced Meta snapshots
                    </p>
                  </div>

                  {topCities.length === 0 ? (
                    <div className="py-12 rounded-xl bg-surface-container-low/50 border border-dashed border-outline-variant/40 text-center px-4 text-xs text-on-surface-variant">
                      No geographic city breakdown synced yet.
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
