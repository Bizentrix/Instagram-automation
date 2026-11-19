import PageHeader from '../../components/common/PageHeader';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import analyticsService from '../../services/analyticsService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon, getChannelConfig } from '../../config/channelsConfig';

const HOUR_SHORT_LABELS = Array.from({ length: 24 }, (_, h) => {
  if (h === 0) return '12a';
  if (h < 12) return `${h}a`;
  if (h === 12) return '12p';
  return `${h - 12}p`;
});

function getHeatmapColor(val) {
  if (val >= 90) return 'bg-[#0B7A4B] text-white';
  if (val >= 75) return 'bg-[#12C97A] text-white';
  if (val >= 60) return 'bg-[#8A9A5B] text-white';
  if (val >= 40) return 'bg-[#8A9A5B]/55 text-on-surface';
  if (val >= 20) return 'bg-[#8A9A5B]/30 text-on-surface';
  return 'bg-[#8A9A5B]/12 text-on-surface-variant';
}

export default function BestTimeToPost() {
  const navigate = useNavigate();
  const { accounts, selectedAccount, openConnectChannelModal } = useSocialAccounts();
  const { showToast } = useToast();

  const [urlParams] = useSearchParams();
  const [selectedAccountId, setSelectedAccountId] = useState(
    () => urlParams.get('account') || (selectedAccount?.id ? String(selectedAccount.id) : '')
  );
  const [bestTimeData, setBestTimeData] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSyncing, setIsSyncing] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [hoveredCell, setHoveredCell] = useState(null);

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

  const loadBestTime = useCallback(
    async (accId = selectedAccountId) => {
      setIsLoading(true);
      setErrorMsg('');
      try {
        const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
        const data = await analyticsService.getBestTimeToPost(accId || null, tz);
        setBestTimeData(data);
        if (!accId && data?.account_id) {
          setSelectedAccountId(String(data.account_id));
        }
      } catch (err) {
        const msg = err?.response?.data?.error || 'Failed to load best-time analytics.';
        setErrorMsg(msg);
      } finally {
        setIsLoading(false);
      }
    },
    [selectedAccountId]
  );

  useEffect(() => {
    loadBestTime(selectedAccountId);
  }, [loadBestTime, selectedAccountId]);

  const handleSyncAudienceData = async () => {
    setIsSyncing(true);
    setErrorMsg('');
    try {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
      const data = await analyticsService.syncBestTimeActivity(selectedAccountId || null, tz);
      setBestTimeData(data);
      const syncItem = Array.isArray(data?.sync_result) ? data.sync_result[0] : data?.sync_result;
      if (syncItem?.source === 'meta_online_followers') {
        showToast('Synced live Meta online followers into 24x7 heatmap!', 'success');
      } else if (syncItem?.source === 'historical_posts') {
        showToast('Meta online followers unavailable; computed scores from past post engagement!', 'info');
      } else {
        showToast('No Meta insights or past published posts found yet for this channel.', 'warning');
      }
    } catch (err) {
      const msg = err?.response?.data?.error || 'Could not sync audience activity right now.';
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setIsSyncing(false);
    }
  };

  const handleScheduleAtSlot = (slot = null) => {
    const chosenSlot = slot || bestTimeData?.top_slots?.[0] || null;
    const targetAccId = selectedAccountId || bestTimeData?.account_id || uniqueAccounts[0]?.id;
    if (!targetAccId) {
      openConnectChannelModal(null);
      return;
    }
    navigate(`/schedule-post?account=${targetAccId}`, {
      state: {
        recommendedSlot: chosenSlot,
        accountId: Number(targetAccId),
      },
    });
  };

  const heatmapRows = Array.isArray(bestTimeData?.heatmap) ? bestTimeData.heatmap : [];
  const topSlots = useMemo(
    () => (Array.isArray(bestTimeData?.top_slots) ? bestTimeData.top_slots : []),
    [bestTimeData?.top_slots]
  );
  const topSlotKeys = useMemo(
    () => new Set(topSlots.map((s) => `${s.weekday}-${s.hour}`)),
    [topSlots]
  );
  // Next real date for a weekday/hour slot (weekday 0 = Monday). Past today -> next week.
  const nextDate = (weekday, hour = 0) => {
    if (weekday === undefined || weekday === null) return null;
    const now = new Date();
    const d = new Date(now);
    const todayMon0 = (now.getDay() + 6) % 7;
    let add = (Number(weekday) - todayMon0 + 7) % 7;
    d.setHours(Number(hour) || 0, 0, 0, 0);
    if (add === 0 && d <= now) add = 7;
    d.setDate(d.getDate() + add);
    return d;
  };
  const fmtDate = (d, opts = {}) => (d ? d.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', ...opts }) : '');
  const relDay = (d) => {
    if (!d) return '';
    const days = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86400000);
    return days === 0 ? 'today' : days === 1 ? 'tomorrow' : `in ${days} days`;
  };
  const bestNext = topSlots[0] ? nextDate(topSlots[0].weekday, topSlots[0].hour) : null;
  const secondNext = topSlots[1] ? nextDate(topSlots[1].weekday, topSlots[1].hour) : null;
  const igSummary = bestTimeData?.platform_summary?.instagram;
  const fbSummary = bestTimeData?.platform_summary?.facebook;

  return (
    <div className="flex flex-col w-full space-y-space-xl">
      <PageHeader compact
        title={<>Best Time to Post</>}
        subtitle={<>When your audience is most active, so every post reaches more people.</>}
        actions={
          <>
    
            <div className="flex flex-wrap xl:flex-nowrap items-center justify-end gap-space-sm min-w-0 w-full sm:w-auto">
              {uniqueAccounts.length > 0 && (
                <select
                  value={selectedAccountId}
                  onChange={(e) => setSelectedAccountId(e.target.value)}
                  aria-label="Select social account"
                  className="w-full sm:w-auto sm:max-w-[190px] max-w-full px-3 py-2.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-on-surface text-xs font-semibold focus:outline-none focus:border-primary"
                >
                  {uniqueAccounts.map((acc) => (
                    <option key={acc.id} value={acc.id}>
                      {getChannelConfig(acc.platform).name} — {acc.username}
                    </option>
                  ))}
                </select>
              )}
    
              <button
                type="button"
                disabled={isSyncing}
                onClick={handleSyncAudienceData}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest hover:bg-surface-container text-on-surface font-label-md text-label-md font-semibold transition-colors cursor-pointer disabled:opacity-50 whitespace-nowrap"
              >
                <span className={`material-symbols-outlined text-[18px] text-primary ${isSyncing ? 'animate-spin' : ''}`}>
                  sync
                </span>
                <span>{isSyncing ? 'Syncing...' : 'Sync Audience Data'}</span>
              </button>
    
              <button
                type="button"
                onClick={() => handleScheduleAtSlot(topSlots[0] || null)}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-primary-container text-on-primary-container hover:bg-primary hover:text-on-primary transition-all shadow-md hover:shadow-lg font-label-md text-label-md font-semibold cursor-pointer whitespace-nowrap"
              >
                <span className="material-symbols-outlined text-[18px]">magic_button</span>
                <span>Schedule at best time</span>
              </button>
            </div>
          </>
        }
      />

      {errorMsg && (
        <div className="p-3.5 rounded-xl bg-error-container/35 border border-error/30 text-xs text-error flex items-center justify-between gap-2">
          <span>{errorMsg}</span>
          <button
            type="button"
            onClick={() => loadBestTime(selectedAccountId)}
            className="font-bold underline cursor-pointer"
          >
            Retry
          </button>
        </div>
      )}

      {/* Top KPI Bento Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-space-md">
        {/* Card 1: Best Day */}
        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm flex flex-col">
          <div className="flex items-center justify-between mb-space-sm">
            <span className="font-label-sm text-label-sm text-outline uppercase tracking-wider font-semibold">
              Best Day to Post
            </span>
            <span className="w-8 h-8 rounded-lg bg-secondary-fixed flex items-center justify-center text-on-secondary-fixed-variant">
              <span className="material-symbols-outlined text-[18px]">calendar_today</span>
            </span>
          </div>
          <div>
            <h3 className="font-headline-xl text-headline-xl text-on-surface font-bold tracking-tight">
              {isLoading ? '...' : bestTimeData?.best_day || 'No data yet'}
            </h3>
            {bestNext && (
              <p className="text-[13px] font-semibold text-primary mt-0.5">
                Next: {fmtDate(bestNext, { year: 'numeric' })} <span className="text-on-surface-variant font-normal">({relDay(bestNext)})</span>
              </p>
            )}
            <p className="font-caption text-caption text-tertiary flex items-center gap-1 mt-1 font-semibold">
              <span className="material-symbols-outlined text-[14px]">trending_up</span>
              <span>
                {bestTimeData?.uplift_pct !== null && bestTimeData?.uplift_pct !== undefined
                  ? `+${bestTimeData.uplift_pct}% higher activity vs hourly average`
                  : 'Sync audience insights or publish posts to compute'}
              </span>
            </p>
          </div>
        </div>

        {/* Card 2: Peak Slot */}
        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm flex flex-col">
          <div className="flex items-center justify-between mb-space-sm">
            <span className="font-label-sm text-label-sm text-outline uppercase tracking-wider font-semibold">
              Peak Time Slot
            </span>
            <span className="w-8 h-8 rounded-lg bg-primary-fixed flex items-center justify-center text-on-primary-fixed-variant">
              <span className="material-symbols-outlined text-[18px]">schedule</span>
            </span>
          </div>
          <div>
            <h3 className="font-headline-xl text-headline-xl text-on-surface font-bold tracking-tight">
              {isLoading ? '...' : bestTimeData?.peak_time_slot || '—'}
            </h3>
            {bestNext && (
              <p className="text-[13px] font-semibold text-primary mt-0.5">on {fmtDate(bestNext, { weekday: 'long' })}</p>
            )}
            <p className="font-caption text-caption text-tertiary flex items-center gap-1 mt-1 font-semibold">
              <span className="material-symbols-outlined text-[14px]">bolt</span>
              <span>
                {bestTimeData?.has_data
                  ? bestTimeData.source === 'meta_online_followers'
                    ? 'From Meta online followers'
                    : 'From account post engagement'
                  : 'Awaiting synced audience data'}
              </span>
            </p>
          </div>
        </div>

        {/* Card 3: Secondary Sweetspot */}
        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm flex flex-col">
          <div className="flex items-center justify-between mb-space-sm">
            <span className="font-label-sm text-label-sm text-outline uppercase tracking-wider font-semibold">
              Secondary Sweetspot
            </span>
            <span className="w-8 h-8 rounded-lg bg-surface-container-high flex items-center justify-center text-primary">
              <span className="material-symbols-outlined text-[18px]">wb_sunny</span>
            </span>
          </div>
          <div>
            <h3 className="font-headline-xl text-headline-xl text-on-surface font-bold tracking-tight">
              {isLoading ? '...' : bestTimeData?.secondary_sweetspot || '—'}
            </h3>
            {secondNext && (
              <p className="text-[13px] font-semibold text-primary mt-0.5">Next: {fmtDate(secondNext, { year: 'numeric' })}</p>
            )}
            <p className="font-caption text-caption text-on-surface-variant flex items-center gap-1 mt-1">
              {topSlots[2]
                ? `#3 Slot: ${fmtDate(nextDate(topSlots[2].weekday, topSlots[2].hour))} at ${topSlots[2].time_label}`
                : 'Second highest audience window'}
            </p>
          </div>
        </div>

        {/* Card 4: Confidence Score */}
        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm flex flex-col">
          <div className="flex items-center justify-between mb-space-sm">
            <span className="font-label-sm text-label-sm text-outline uppercase tracking-wider font-semibold">
              Confidence Score
            </span>
            <span className="w-8 h-8 rounded-lg bg-tertiary-fixed flex items-center justify-center text-on-tertiary-fixed">
              <span className="material-symbols-outlined text-[18px]">verified</span>
            </span>
          </div>
          <div>
            <h3 className="font-headline-xl text-headline-xl text-on-surface font-bold tracking-tight">
              {isLoading ? '...' : bestTimeData?.confidence_score || '—'}
            </h3>
            <p className="font-caption text-caption text-tertiary flex items-center gap-1 mt-1 font-semibold">
              {bestTimeData?.sample_size
                ? `Computed from ${bestTimeData.sample_size} synced sample(s)`
                : 'No samples synced yet'}
            </p>
          </div>
        </div>
      </div>

      {/* Best next date + time */}
      {bestNext && (
        <button type="button" onClick={() => handleScheduleAtSlot(topSlots[0])}
          className="w-full text-left p-space-md rounded-xl bg-gradient-to-r from-[#0A0A0A] via-primary to-[#12C97A] text-white shadow-sm flex flex-wrap items-center justify-between gap-3 cursor-pointer hover:opacity-95">
          <span className="flex items-center gap-3">
            <span className="w-11 h-11 rounded-xl bg-white/20 flex flex-col items-center justify-center leading-none">
              <span className="text-[10px] uppercase font-semibold">{bestNext.toLocaleDateString(undefined, { month: 'short' })}</span>
              <span className="text-lg font-bold">{bestNext.getDate()}</span>
            </span>
            <span>
              <span className="block text-[11px] uppercase tracking-wider font-semibold opacity-85">Best date &amp; time to post next</span>
              <span className="block text-lg font-bold">
                {bestNext.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })} at {topSlots[0].time_label}
              </span>
            </span>
          </span>
          <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white text-primary text-xs font-bold">
            <span className="material-symbols-outlined text-[16px]">event</span>Schedule for this time
          </span>
        </button>
      )}

      {/* Top 3 Slots Action Strip */}
      {topSlots.length > 0 && (
        <div className="bg-surface-container-lowest p-space-md rounded-xl border border-outline-variant/30 shadow-sm flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="material-symbols-outlined text-primary text-[18px]">stars</span>
            <span className="text-xs font-bold uppercase tracking-wider text-outline">
              Top 3 Recommended Slots ({bestTimeData?.timezone || 'UTC'})
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {topSlots.map((slot, idx) => (
              <button
                key={`${slot.weekday}-${slot.hour}`}
                type="button"
                onClick={() => handleScheduleAtSlot(slot)}
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-primary/10 hover:bg-primary/20 border border-primary/25 text-xs font-semibold text-primary transition-colors cursor-pointer"
              >
                <span className="font-bold">#{idx + 1}</span>
                <span>
                  {fmtDate(nextDate(slot.weekday, slot.hour))} · {slot.time_label}
                </span>
                <span className="text-[11px] opacity-80">({Math.round(slot.score)}%)</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Weekly 24x7 Audience Activity Heatmap */}
      <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold">
              Weekly 24x7 Audience Activity Heatmap
            </h2>
            <p className="font-caption text-caption text-on-surface-variant">
              Hover any hour cell to inspect score, or click a cell to schedule at that exact time
            </p>
          </div>

          <div className="flex items-center gap-2 text-caption">
            <span className="text-on-surface-variant font-medium">Low Activity</span>
            <div className="flex gap-1">
              {['rgba(138,154,91,.12)', 'rgba(138,154,91,.3)', 'rgba(138,154,91,.55)', '#8A9A5B', '#12C97A', '#0B7A4B'].map((c, i) => (
                <span key={i} className="w-3.5 h-3.5 rounded" style={{ backgroundColor: c }}></span>
              ))}
            </div>
            <span className="text-on-surface-variant font-medium">Peak Traffic</span>
          </div>
        </div>

        {isLoading ? (
          <div className="p-8 text-center text-sm text-on-surface-variant min-h-[320px] flex flex-col items-center justify-center gap-2">
            <span className="material-symbols-outlined text-[24px] text-primary animate-spin">progress_activity</span>
            <span>Computing your 24x7 audience heatmap...</span>
          </div>
        ) : heatmapRows.length === 0 ? (
          <div className="p-8 rounded-xl bg-surface-container-low/40 border border-dashed border-outline-variant/40 text-center space-y-3">
            <p className="text-sm font-bold text-on-surface">No Connected Channel Selected</p>
            <p className="text-xs text-on-surface-variant">
              Connect an Instagram Business or Facebook Page channel to sync follower activity or compute engagement peaks.
            </p>
            <button
              type="button"
              onClick={() => openConnectChannelModal(null)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-primary-container text-on-primary-container text-xs font-bold cursor-pointer"
            >
              Connect Channel
            </button>
          </div>
        ) : (
          <div className="overflow-x-auto pb-2">
            <div className="min-w-[920px]">
              {/* Header Hours (0..23) */}
              <div
                className="grid gap-1 mb-1 text-center font-caption text-[10px] text-outline font-semibold"
                style={{ gridTemplateColumns: '48px repeat(24, minmax(30px, 1fr))' }}
              >
                <div></div>
                {HOUR_SHORT_LABELS.map((hLabel, idx) => (
                  <div key={idx}>{hLabel}</div>
                ))}
              </div>

              {/* 7 Weekday Rows x 24 Hours */}
              {heatmapRows.map((row) => (
                <div
                  key={row.weekday}
                  className="grid gap-1 items-center mb-1"
                  style={{ gridTemplateColumns: '48px repeat(24, minmax(30px, 1fr))' }}
                >
                  <span className="font-label-sm text-label-sm font-bold text-on-surface text-right pr-2">
                    {row.short_day}
                    <span className="block text-[10px] font-normal text-on-surface-variant">
                      {nextDate(row.weekday, 23)?.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}
                    </span>
                  </span>
                  {row.hours.map((cell) => {
                    const isTop = topSlotKeys.has(`${row.weekday}-${cell.hour}`);
                    const scoreRounded = Math.round(cell.score);
                    return (
                      <button
                        key={cell.hour}
                        type="button"
                        onClick={() =>
                          handleScheduleAtSlot({
                            weekday: row.weekday,
                            weekday_name: row.day,
                            hour: cell.hour,
                            time_label: cell.label,
                            score: cell.score,
                          })
                        }
                        onMouseEnter={() =>
                          setHoveredCell({
                            day: row.day,
                            hour: cell.label,
                            val: scoreRounded,
                            isTop,
                          })
                        }
                        onMouseLeave={() => setHoveredCell(null)}
                        title={`${row.day} ${cell.label}: ${scoreRounded}%`}
                        className={`h-8 rounded-md flex items-center justify-center font-caption text-[10px] font-semibold cursor-pointer transition-transform hover:scale-105 ${getHeatmapColor(
                          scoreRounded
                        )} ${isTop ? 'ring-2 ring-tertiary ring-offset-1' : ''}`}
                      >
                        {scoreRounded > 0 ? scoreRounded : '·'}
                      </button>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>
        )}

        {hoveredCell && (
          <div className="p-3 rounded-lg bg-surface-container font-body-sm text-body-sm text-on-surface flex items-center justify-between">
            <span>
              <strong>{hoveredCell.day} at {hoveredCell.hour}:</strong> Active follower score is{' '}
              <strong className="text-primary">{hoveredCell.val}%</strong> of peak capacity.
            </span>
            <span className="text-tertiary font-bold text-caption">
              {hoveredCell.isTop
                ? '★ Top 3 Peak Slot'
                : hoveredCell.val >= 75
                  ? 'High Traffic Window'
                  : 'Normal Cadence'}
            </span>
          </div>
        )}
      </div>

      {/* Platform Comparison Bento */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-space-lg">
        {/* Instagram */}
        <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <ChannelBrandIcon platform="instagram" size={28} rounded="rounded-full" />
              <h3 className="font-headline-md text-headline-md text-on-surface font-bold">
                Instagram Intelligence
              </h3>
            </div>
            {igSummary?.account_username && (
              <span className="text-xs font-semibold text-primary">{igSummary.account_username}</span>
            )}
          </div>
          <p className="font-body-sm text-body-sm text-on-surface-variant">
            {igSummary?.connected ? (
              igSummary.has_data ? (
                <>
                  Top detected window is <strong>{igSummary.peak_window}</strong> (computed from{' '}
                  {igSummary.source === 'meta_online_followers' ? 'online_followers insight' : 'past IG post engagement'}).
                </>
              ) : (
                'Instagram account connected. Click Sync Audience Data or publish posts to compute peak windows.'
              )
            ) : (
              'No Instagram Business account connected yet.'
            )}
          </p>
          <div className="pt-2 flex items-center gap-2 flex-wrap">
            {(igSummary?.top_slots || []).slice(0, 2).map((s, idx) => (
              <span
                key={`ig-${idx}`}
                className="px-2.5 py-1 rounded bg-pink-50 text-pink-700 font-label-sm text-label-sm font-semibold"
              >
                #{idx + 1}: {s.weekday_short} {s.time_label}
              </span>
            ))}
          </div>
        </div>

        {/* Facebook */}
        <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <ChannelBrandIcon platform="facebook" size={28} rounded="rounded-full" />
              <h3 className="font-headline-md text-headline-md text-on-surface font-bold">
                Facebook Page Intelligence
              </h3>
            </div>
            {fbSummary?.account_username && (
              <span className="text-xs font-semibold text-primary">{fbSummary.account_username}</span>
            )}
          </div>
          <p className="font-body-sm text-body-sm text-on-surface-variant">
            {fbSummary?.connected ? (
              fbSummary.has_data ? (
                <>
                  Top detected window is <strong>{fbSummary.peak_window}</strong> (computed from{' '}
                  {fbSummary.source === 'meta_online_followers' ? 'page_fans_online insight' : 'past FB Page engagement'}).
                </>
              ) : (
                'Facebook Page connected. Click Sync Audience Data or publish posts to compute peak windows.'
              )
            ) : (
              'No Facebook Page connected yet.'
            )}
          </p>
          <div className="pt-2 flex items-center gap-2 flex-wrap">
            {(fbSummary?.top_slots || []).slice(0, 2).map((s, idx) => (
              <span
                key={`fb-${idx}`}
                className="px-2.5 py-1 rounded bg-blue-50 text-blue-700 font-label-sm text-label-sm font-semibold"
              >
                #{idx + 1}: {s.weekday_short} {s.time_label}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
