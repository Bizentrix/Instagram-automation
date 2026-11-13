import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import aiService, { formatAiError } from '../../services/aiService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';

const DATE_RANGE_OPTIONS = [
  { id: '7d', label: '7 Days' },
  { id: '30d', label: '30 Days' },
  { id: 'mtd', label: 'Month to Date' },
  { id: 'last_month', label: 'Last Month' },
  { id: 'custom', label: 'Custom' },
];

function getDefaultCustomDates() {
  const now = Date.now();
  return {
    start: new Date(now - 29 * 86400000).toISOString().split('T')[0],
    end: new Date(now).toISOString().split('T')[0],
  };
}

function matchesFilter(item, filter) {
  if (!item || filter === 'all') return true;
  const impact = String(item.impact || item.priority || '').toLowerCase();
  const category = String(item.category || '').toLowerCase();
  if (filter === 'high') return impact === 'high';
  if (filter === 'content') return category.includes('content') || category === 'educational' || category === 'audience';
  if (filter === 'timing') return category.includes('timing') || category.includes('cadence');
  return true;
}

export default function AiInsights() {
  const { accounts } = useSocialAccounts();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [selectedAccountId, setSelectedAccountId] = useState('all');
  const [dateRange, setDateRange] = useState('30d');
  const [customDates, setCustomDates] = useState(getDefaultCustomDates);
  const [filter, setFilter] = useState('all');

  const [insightData, setInsightData] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const requestIdRef = useRef(0);

  const runInsightsFetch = async ({ account, range, start, end, forceRefresh }) => {
    const reqId = ++requestIdRef.current;
    if (forceRefresh) {
      setIsRefreshing(true);
    } else {
      setIsLoading(true);
    }
    setErrorMsg('');
    try {
      const data = await aiService.generateAiInsights({
        account,
        range,
        start: range === 'custom' ? start : undefined,
        end: range === 'custom' ? end : undefined,
        refresh: forceRefresh,
      });
      if (reqId !== requestIdRef.current) return;
      setInsightData(data);
      if (forceRefresh) {
        showToast('AI insights regenerated cleanly from live analytics.', 'success');
      }
    } catch (err) {
      if (reqId !== requestIdRef.current) return;
      const msg = formatAiError(err, 'Unable to load Gemini AI insights.');
      setErrorMsg(msg);
      if (forceRefresh) {
        showToast(msg, 'error');
      }
    } finally {
      if (reqId === requestIdRef.current) {
        setIsLoading(false);
        setIsRefreshing(false);
      }
    }
  };

  useEffect(() => {
    const reqId = ++requestIdRef.current;
    aiService.generateAiInsights({
      account: selectedAccountId,
      range: dateRange,
      start: dateRange === 'custom' ? customDates.start : undefined,
      end: dateRange === 'custom' ? customDates.end : undefined,
      refresh: false,
    })
      .then((data) => {
        if (reqId !== requestIdRef.current) return;
        setInsightData(data);
        setErrorMsg('');
      })
      .catch((err) => {
        if (reqId !== requestIdRef.current) return;
        setErrorMsg(formatAiError(err, 'Unable to load Gemini AI insights.'));
      })
      .finally(() => {
        if (reqId !== requestIdRef.current) return;
        setIsLoading(false);
      });
    return () => {
      requestIdRef.current += 1;
    };
  }, [selectedAccountId, dateRange, customDates.start, customDates.end]);

  const loadInsights = (forceRefresh = false) =>
    runInsightsFetch({
      account: selectedAccountId,
      range: dateRange,
      start: customDates.start,
      end: customDates.end,
      forceRefresh,
    });

  const handleAccountChange = (nextAccount) => {
    setIsLoading(true);
    setErrorMsg('');
    setSelectedAccountId(nextAccount);
  };

  const handleRangeChange = (nextRange) => {
    setIsLoading(true);
    setErrorMsg('');
    setDateRange(nextRange);
  };

  const handleCustomDateChange = (field, value) => {
    setIsLoading(true);
    setErrorMsg('');
    setCustomDates((prev) => ({ ...prev, [field]: value }));
  };

  const rawMomentum = useMemo(() => insightData?.positive_momentum || [], [insightData]);
  const rawBottlenecks = useMemo(
    () => insightData?.bottlenecks || insightData?.needs_improvement || [],
    [insightData]
  );
  const rawRecommendations = useMemo(() => insightData?.recommendations || [], [insightData]);
  const rawContentIdeas = useMemo(() => insightData?.content_ideas || [], [insightData]);

  const counts = useMemo(() => {
    const allItems = [...rawMomentum, ...rawBottlenecks, ...rawRecommendations];
    return {
      all: allItems.length,
      high: allItems.filter((i) => matchesFilter(i, 'high')).length,
      content: allItems.filter((i) => matchesFilter(i, 'content')).length,
      timing: allItems.filter((i) => matchesFilter(i, 'timing')).length,
    };
  }, [rawMomentum, rawBottlenecks, rawRecommendations]);

  const momentumList = useMemo(
    () => rawMomentum.filter((item) => matchesFilter(item, filter)),
    [rawMomentum, filter]
  );
  const bottlenecksList = useMemo(
    () => rawBottlenecks.filter((item) => matchesFilter(item, filter)),
    [rawBottlenecks, filter]
  );
  const recommendationsList = useMemo(
    () => rawRecommendations.filter((item) => matchesFilter(item, filter)),
    [rawRecommendations, filter]
  );
  const contentIdeasList = useMemo(
    () => rawContentIdeas.filter((item) => matchesFilter(item, filter)),
    [rawContentIdeas, filter]
  );

  const postsAnalyzed = insightData?.posts_analyzed ?? insightData?.analytics_snapshot?.posts_analyzed ?? 0;
  const statusText = isRefreshing
    ? 'Regenerating'
    : isLoading
      ? 'Analyzing'
      : errorMsg
        ? 'Attention Needed'
        : 'Active';

  const handleDeployToComposer = (idea) => {
    const draftText = idea.caption_draft || [idea.hook, idea.title].filter(Boolean).join('\n\n');
    navigate('/create-post', {
      state: {
        ideaCaption: draftText,
      },
    });
  };

  return (
    <div className="flex flex-col w-full space-y-space-xl">
      {/* Top Banner */}
      <div className="relative overflow-hidden rounded-xl bg-surface-container-lowest p-space-lg lg:p-space-xl border border-outline-variant/30 shadow-sm">
        <div className="absolute -right-24 -top-24 h-96 w-96 rounded-full bg-gradient-to-br from-primary-fixed/30 to-secondary-fixed/10 blur-3xl pointer-events-none"></div>
        <div className="relative flex flex-col gap-space-md">
          <div className="flex flex-col gap-space-md lg:flex-row lg:items-start lg:justify-between">
            <div className="space-y-1 max-w-2xl">
              <div className="flex items-center gap-space-sm flex-wrap">
                <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-primary-fixed text-on-primary-fixed-variant font-label-sm text-label-sm tracking-wider uppercase font-semibold">
                  <span className="material-symbols-outlined text-[14px]">psychology</span>
                  PAGE 12 / 18 – AI Insights
                </span>
                <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-surface-container-low text-tertiary font-label-md text-label-md">
                  <span className="relative flex h-2 w-2">
                    <span className={`animate-ping absolute inline-flex h-full w-full rounded-full opacity-75 ${errorMsg ? 'bg-red-400' : 'bg-tertiary-fixed-dim'}`}></span>
                    <span className={`relative inline-flex rounded-full h-2 w-2 ${errorMsg ? 'bg-red-600' : 'bg-tertiary'}`}></span>
                  </span>
                  <span className="font-semibold text-on-surface">Gemini AI Status:</span>
                  <span className={`font-bold ${errorMsg ? 'text-red-600' : 'text-tertiary'}`}>{statusText}</span>
                  <span className="text-outline">/</span>
                  <span className="text-on-surface-variant font-caption text-caption">
                    {postsAnalyzed} {postsAnalyzed === 1 ? 'Post' : 'Posts'} Analyzed
                  </span>
                </div>
                {insightData && !errorMsg && (
                  <span className="px-2.5 py-1 rounded-full bg-surface-container-low text-on-surface-variant font-caption text-caption">
                    {insightData.cached ? 'Cached in AIInsight' : 'Fresh Gemini Analysis'}
                  </span>
                )}
              </div>
              <h1 className="font-headline-xl text-headline-xl text-on-surface tracking-tight font-bold">
                Intelligence &amp; Optimization Hub
              </h1>
              <p className="font-body-md text-body-md text-on-surface-variant">
                Actionable algorithmic intelligence and automated growth recommendations synthesized from real PostgreSQL analytics across connected Meta channels.
              </p>
            </div>

            {/* Channel + Date Range + Refresh Controls */}
            <div className="flex flex-wrap items-center gap-2 self-start">
              <select
                value={selectedAccountId}
                onChange={(e) => handleAccountChange(e.target.value)}
                disabled={isLoading || isRefreshing}
                aria-label="Filter AI insights by account"
                className="px-3 py-2 rounded-xl bg-surface-container-low border border-outline-variant/30 font-label-md text-label-md text-on-surface focus:outline-none focus:ring-2 focus:ring-primary/30"
              >
                <option value="all">All Connected Channels</option>
                {accounts.map((acc) => (
                  <option key={acc.id} value={String(acc.id)}>
                    @{acc.username || acc.display_name || acc.name} ({acc.platform})
                  </option>
                ))}
              </select>

              <select
                value={dateRange}
                onChange={(e) => handleRangeChange(e.target.value)}
                disabled={isLoading || isRefreshing}
                aria-label="Filter AI insights by date range"
                className="px-3 py-2 rounded-xl bg-surface-container-low border border-outline-variant/30 font-label-md text-label-md text-on-surface focus:outline-none focus:ring-2 focus:ring-primary/30"
              >
                {DATE_RANGE_OPTIONS.map((opt) => (
                  <option key={opt.id} value={opt.id}>{opt.label}</option>
                ))}
              </select>

              <button
                type="button"
                onClick={() => loadInsights(true)}
                disabled={isLoading || isRefreshing}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-colors disabled:opacity-60"
              >
                <span className={`material-symbols-outlined text-[18px] ${isRefreshing ? 'animate-spin' : ''}`}>
                  refresh
                </span>
                <span>{isRefreshing ? 'Regenerating...' : 'Refresh Insights'}</span>
              </button>
            </div>
          </div>

          {dateRange === 'custom' && (
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <div className="flex items-center gap-2">
                <label className="font-caption text-caption text-on-surface-variant">From</label>
                <input
                  type="date"
                  value={customDates.start}
                  onChange={(e) => handleCustomDateChange('start', e.target.value)}
                  className="px-3 py-1.5 rounded-lg bg-surface-container-low border border-outline-variant/30 font-label-md text-label-md text-on-surface"
                />
              </div>
              <div className="flex items-center gap-2">
                <label className="font-caption text-caption text-on-surface-variant">To</label>
                <input
                  type="date"
                  value={customDates.end}
                  onChange={(e) => handleCustomDateChange('end', e.target.value)}
                  className="px-3 py-1.5 rounded-lg bg-surface-container-low border border-outline-variant/30 font-label-md text-label-md text-on-surface"
                />
              </div>
            </div>
          )}

          {/* Filter Pills + Window Scope */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 pt-1">
            <div className="flex flex-wrap items-center gap-1.5 bg-surface-container-low p-1 rounded-xl self-start">
              {[
                { id: 'all', label: `All Insights (${counts.all})` },
                { id: 'high', label: `High Impact (${counts.high})` },
                { id: 'content', label: `Content Strategy (${counts.content})` },
                { id: 'timing', label: `Timing & Cadence (${counts.timing})` },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setFilter(tab.id)}
                  className={`px-3 py-1.5 rounded-lg font-label-md text-label-md transition-all ${filter === tab.id
                    ? 'bg-surface-container-lowest text-primary font-bold shadow-xs'
                    : 'text-on-surface-variant hover:text-on-surface'
                    }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {insightData && !errorMsg && (
              <div className="flex flex-wrap items-center gap-3 text-caption font-caption text-on-surface-variant">
                <span>Window: <strong className="text-on-surface">{insightData.date_range_start} – {insightData.date_range_end}</strong></span>
                <span>Scope: <strong className="text-on-surface">{insightData.account_handle}</strong></span>
                {insightData.analytics_snapshot?.impressions > 0 && (
                  <span>Impressions: <strong className="text-on-surface">{Number(insightData.analytics_snapshot.impressions).toLocaleString()}</strong></span>
                )}
                {insightData.analytics_snapshot?.engagement_rate > 0 && (
                  <span>Avg ER: <strong className="text-tertiary">{insightData.analytics_snapshot.engagement_rate}%</strong></span>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Error Alert Banner */}
      {errorMsg && (
        <div className="rounded-xl bg-red-50 border border-red-200 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="material-symbols-outlined text-red-600 mt-0.5">error</span>
            <div>
              <h3 className="font-label-md text-label-md text-red-900 font-bold">Could not synthesize Gemini AI Insights</h3>
              <p className="font-body-sm text-body-sm text-red-700">{errorMsg}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => loadInsights(true)}
            disabled={isRefreshing}
            className="px-4 py-2 rounded-lg bg-red-600 text-white font-label-sm text-label-sm font-semibold hover:bg-red-700 transition-colors self-start sm:self-center shrink-0"
          >
            {isRefreshing ? 'Retrying...' : 'Retry Generation'}
          </button>
        </div>
      )}

      {/* Split Canvas: What is Performing Well vs Bottlenecks */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-space-lg">
        {/* Positive Momentum */}
        <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm flex flex-col justify-between space-y-4">
          <div>
            <div className="flex items-center gap-2 mb-2">
              <span className="p-1.5 rounded-lg bg-tertiary-fixed text-on-tertiary-fixed flex items-center justify-center">
                <span className="material-symbols-outlined text-[18px]">trending_up</span>
              </span>
              <span className="font-label-sm text-label-sm uppercase tracking-wider text-tertiary font-bold">
                Positive Momentum
              </span>
            </div>
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold">What Is Performing Well</h2>
          </div>

          <div className="space-y-3">
            {isLoading ? (
              [1, 2, 3].map((k) => (
                <div key={k} className="p-4 rounded-xl bg-surface-container-low/50 border border-outline-variant/20 animate-pulse space-y-2">
                  <div className="h-4 w-2/3 bg-surface-container rounded"></div>
                  <div className="h-3 w-full bg-surface-container rounded"></div>
                </div>
              ))
            ) : momentumList.length === 0 ? (
              <div className="p-4 rounded-xl bg-surface-container-low/40 border border-outline-variant/20 text-on-surface-variant font-body-sm text-body-sm">
                No positive momentum insights match the current filter. Try &ldquo;All Insights&rdquo; or click Refresh Insights.
              </div>
            ) : (
              momentumList.map((item, idx) => (
                <div key={idx} className="p-3.5 rounded-xl bg-surface-container-low/50 border border-outline-variant/20 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="font-label-md text-label-md text-on-surface font-bold">{item.title}</h4>
                    {item.delta && (
                      <span className="font-caption text-caption text-tertiary font-bold shrink-0">{item.delta}</span>
                    )}
                  </div>
                  <p className="font-body-sm text-body-sm text-on-surface-variant">{item.desc}</p>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Bottlenecks / Areas for Improvement */}
        <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm flex flex-col justify-between space-y-4">
          <div>
            <div className="flex items-center gap-2 mb-2">
              <span className="p-1.5 rounded-lg bg-amber-100 text-amber-800 flex items-center justify-center">
                <span className="material-symbols-outlined text-[18px]">warning</span>
              </span>
              <span className="font-label-sm text-label-sm uppercase tracking-wider text-amber-700 font-bold">
                Optimization Needed
              </span>
            </div>
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold">Bottlenecks &amp; Areas for Improvement</h2>
          </div>

          <div className="space-y-3">
            {isLoading ? (
              [1, 2, 3].map((k) => (
                <div key={k} className="p-4 rounded-xl bg-surface-container-low/50 border border-outline-variant/20 animate-pulse space-y-2">
                  <div className="h-4 w-2/3 bg-surface-container rounded"></div>
                  <div className="h-3 w-full bg-surface-container rounded"></div>
                </div>
              ))
            ) : bottlenecksList.length === 0 ? (
              <div className="p-4 rounded-xl bg-surface-container-low/40 border border-outline-variant/20 text-on-surface-variant font-body-sm text-body-sm">
                No bottlenecks match the current filter. Try &ldquo;All Insights&rdquo; or click Refresh Insights.
              </div>
            ) : (
              bottlenecksList.map((item, idx) => (
                <div key={idx} className="p-3.5 rounded-xl bg-surface-container-low/50 border border-outline-variant/20 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="font-label-md text-label-md text-on-surface font-bold">{item.title}</h4>
                    {item.delta && (
                      <span className="font-caption text-caption text-amber-700 font-bold shrink-0">{item.delta}</span>
                    )}
                  </div>
                  <p className="font-body-sm text-body-sm text-on-surface-variant">{item.desc}</p>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Content Strategy Recommendations */}
      <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-4">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div>
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold">
              Content Strategy Recommendations
            </h2>
            <p className="font-caption text-caption text-on-surface-variant">
              Prioritized actions derived from your engagement trends, top post formats, and audience peak windows
            </p>
          </div>
          {insightData?.generated_at && (
            <span className="font-caption text-caption text-on-surface-variant">
              Updated {new Date(insightData.generated_at).toLocaleString()}
            </span>
          )}
        </div>

        {isLoading ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {[1, 2].map((k) => (
              <div key={k} className="p-4 rounded-xl bg-surface-container-low/50 border border-outline-variant/20 animate-pulse space-y-2">
                <div className="h-4 w-1/2 bg-surface-container rounded"></div>
                <div className="h-3 w-full bg-surface-container rounded"></div>
              </div>
            ))}
          </div>
        ) : recommendationsList.length === 0 ? (
          <div className="p-4 rounded-xl bg-surface-container-low/40 border border-outline-variant/20 text-on-surface-variant font-body-sm text-body-sm">
            No strategy recommendations match the selected filter.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {recommendationsList.map((rec, idx) => (
              <div key={idx} className="p-4 rounded-xl bg-surface-container-low/50 border border-outline-variant/20 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <h4 className="font-label-md text-label-md text-on-surface font-bold">{rec.title}</h4>
                  <span className={`px-2 py-0.5 rounded-full font-caption text-[11px] font-semibold uppercase ${rec.priority === 'high'
                    ? 'bg-primary-fixed text-on-primary-fixed-variant'
                    : 'bg-surface-container text-on-surface-variant'
                    }`}>
                    {rec.priority || 'high'} priority
                  </span>
                </div>
                <p className="font-body-sm text-body-sm text-on-surface-variant">{rec.desc}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Recommended Content Ideas Bento */}
      <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-4">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div>
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold">
              AI Recommended Content Ideas for Next Week
            </h2>
            <p className="font-caption text-caption text-on-surface-variant">
              Pre-synthesized topics and hooks tailored to your Brand Voice ready for 1-click deployment
            </p>
          </div>
          <span className="px-3 py-1 rounded-full bg-primary-fixed text-on-primary-fixed-variant font-label-sm text-label-sm font-semibold">
            {insightData?.cached ? 'Cached Strategy' : 'Freshly Synthesized'}
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {isLoading ? (
            [1, 2, 3].map((k) => (
              <div key={k} className="p-4 rounded-xl border border-outline-variant/30 bg-surface-container-low/30 animate-pulse space-y-3">
                <div className="h-4 w-1/3 bg-surface-container rounded"></div>
                <div className="h-5 w-3/4 bg-surface-container rounded"></div>
                <div className="h-16 w-full bg-surface-container rounded"></div>
              </div>
            ))
          ) : contentIdeasList.length === 0 ? (
            <div className="md:col-span-3 p-4 rounded-xl bg-surface-container-low/40 border border-outline-variant/20 text-on-surface-variant font-body-sm text-body-sm">
              No content ideas match the current filter. Switch to &ldquo;All Insights&rdquo; or click Refresh Insights.
            </div>
          ) : (
            contentIdeasList.map((idea, idx) => (
              <div
                key={idea.id || idx}
                className="p-4 rounded-xl border border-outline-variant/30 bg-surface-container-low/30 hover:bg-surface-container-low/60 transition-colors flex flex-col justify-between space-y-3"
              >
                <div>
                  <div className="flex items-center justify-between mb-2 gap-2">
                    <span className="px-2 py-0.5 rounded bg-surface-container text-on-surface-variant font-caption text-[11px] font-semibold">
                      {idea.format}
                    </span>
                    <span className="text-tertiary font-bold text-caption">{idea.expectedLift}</span>
                  </div>
                  <h3 className="font-label-md text-label-md text-on-surface font-bold">{idea.title}</h3>
                  <p className="font-body-sm text-body-sm text-on-surface-variant italic mt-1 bg-surface-container-lowest p-2.5 rounded-lg border border-outline-variant/20">
                    {idea.hook}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => handleDeployToComposer(idea)}
                  className="w-full py-2 px-3 rounded-lg bg-primary-container text-on-primary font-label-sm text-label-sm font-semibold hover:bg-primary transition-colors flex items-center justify-center gap-1.5"
                >
                  <span className="material-symbols-outlined text-[16px]">edit_square</span>
                  <span>Deploy to Composer</span>
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
