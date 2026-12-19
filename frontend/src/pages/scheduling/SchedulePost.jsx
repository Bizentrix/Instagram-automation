import PageHeader from '../../components/common/PageHeader';
import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { NavLink, useLocation, useSearchParams } from 'react-router-dom';
import api from '../../services/api';
import analyticsService from '../../services/analyticsService';
import schedulingService, { formatScheduleTimeX } from '../../services/schedulingService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon, getChannelConfig } from '../../config/channelsConfig';

const DAYS_OF_WEEK = [
  { id: 0, short: 'Mon', label: 'Monday' },
  { id: 1, short: 'Tue', label: 'Tuesday' },
  { id: 2, short: 'Wed', label: 'Wednesday' },
  { id: 3, short: 'Thu', label: 'Thursday' },
  { id: 4, short: 'Fri', label: 'Friday' },
  { id: 5, short: 'Sat', label: 'Saturday' },
  { id: 6, short: 'Sun', label: 'Sunday' },
];

function computeNextDateTimeForSlot(slot) {
  if (!slot || slot.weekday === undefined || slot.hour === undefined) return null;
  const targetJsDay = (Number(slot.weekday) + 1) % 7; // 0=Mon..6=Sun -> 0=Sun..6=Sat
  const targetHour = Number(slot.hour) || 0;
  const now = new Date();
  const candidate = new Date(now);
  let deltaDays = (targetJsDay - now.getDay() + 7) % 7;
  candidate.setDate(now.getDate() + deltaDays);
  candidate.setHours(targetHour, 0, 0, 0);
  if (candidate.getTime() <= now.getTime() + 10 * 60 * 1000) {
    candidate.setDate(candidate.getDate() + 7);
  }
  const yyyy = candidate.getFullYear();
  const mm = String(candidate.getMonth() + 1).padStart(2, '0');
  const dd = String(candidate.getDate()).padStart(2, '0');
  const hh = String(targetHour).padStart(2, '0');
  return { date: `${yyyy}-${mm}-${dd}`, time: `${hh}:00` };
}

export default function SchedulePost({ embedded = false }) {
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const { showToast } = useToast();
  const {
    accounts,
    selectedAccount,
    setSelectedAccount,
    fetchAccounts,
    fetchHomeSummary,
    openConnectChannelModal,
  } = useSocialAccounts();

  const [activeTab, setActiveTab] = useState(() => {
    const t = searchParams.get('tab');
    return ['queue', 'sent', 'schedule'].includes(t) ? t : 'queue';
  }); // 'queue' | 'sent' | 'schedule'
  const [filterAccountId, setFilterAccountId] = useState(() => {
    const paramId = searchParams.get('account');
    return paramId ? Number(paramId) : null;
  });

  // Schedules state
  const [schedules, setSchedules] = useState([]);
  const [loadingSchedules, setLoadingSchedules] = useState(false);

  // Composer / Quick Queue form state
  const [draftCaption, setDraftCaption] = useState('');
  const [dispatchMode, setDispatchMode] = useState('queue'); // 'queue' | 'next' | 'custom' | 'now'
  const [selectedDate, setSelectedDate] = useState(
    new Date(Date.now() + 86400000).toISOString().split('T')[0]
  );
  const [selectedTime, setSelectedTime] = useState('09:30');
  const [timezone, setTimezone] = useState(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  );
  const [targetAccountIds, setTargetAccountIds] = useState([]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [queueError, setQueueError] = useState('');
  const [bestTimeInfo, setBestTimeInfo] = useState(null);
  const [lastConfirmation, setLastConfirmation] = useState(null);

  // Weekly Posting Schedule Slots state (per active channel)
  const [slotAccountId, setSlotAccountId] = useState(null);
  const [channelSlots, setChannelSlots] = useState([]);
  const [channelTimezone, setChannelTimezone] = useState('UTC');
  const [nextAvailableSlot, setNextAvailableSlot] = useState(null);
  const [loadingSlots, setLoadingSlots] = useState(false);
  const [newSlotDay, setNewSlotDay] = useState('weekdays'); // 'weekdays' | 'everyday' | 0..6
  const [newSlotTime, setNewSlotTime] = useState('12:00');

  // Unique channels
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

  // Initialize selected target & slot channel once accounts load
  useEffect(() => {
    if (uniqueAccounts.length === 0) return;
    const paramId = searchParams.get('account');
    const preferred =
      (paramId && uniqueAccounts.find((a) => String(a.id) === String(paramId))) ||
      (selectedAccount && uniqueAccounts.find((a) => a.id === selectedAccount.id)) ||
      uniqueAccounts[0];

    if (!slotAccountId && preferred) {
      setSlotAccountId(preferred.id);
    }
    if (targetAccountIds.length === 0 && preferred) {
      setTargetAccountIds([preferred.id]);
    }
  }, [uniqueAccounts, selectedAccount, searchParams, slotAccountId, targetAccountIds.length]);

  const loadSchedules = useCallback(async () => {
    setLoadingSchedules(true);
    try {
      const data = await schedulingService.getScheduledPosts('all', filterAccountId);
      setSchedules(Array.isArray(data) ? data : []);
    } catch {
      setSchedules([]);
    } finally {
      setLoadingSchedules(false);
    }
  }, [filterAccountId]);

  const loadSlotsForAccount = useCallback(async (accId) => {
    if (!accId) return;
    setLoadingSlots(true);
    try {
      const res = await api.get(`/api/scheduling/slots/${accId}/`);
      setChannelSlots(res.data?.slots || []);
      setChannelTimezone(res.data?.timezone || 'UTC');
      setNextAvailableSlot(res.data?.next_available_slot || null);
    } catch {
      setChannelSlots([]);
    } finally {
      setLoadingSlots(false);
    }
  }, []);

  const primaryBestTimeAccountId = targetAccountIds[0] || filterAccountId || slotAccountId || null;

  useEffect(() => {
    if (!primaryBestTimeAccountId) {
      setBestTimeInfo(null);
      return;
    }
    let active = true;
    analyticsService
      .getBestTimeToPost(primaryBestTimeAccountId, timezone)
      .then((data) => {
        if (active) setBestTimeInfo(data || null);
      })
      .catch(() => {
        if (active) setBestTimeInfo(null);
      });
    return () => {
      active = false;
    };
  }, [primaryBestTimeAccountId, timezone]);

  useEffect(() => {
    loadSchedules();
  }, [loadSchedules]);

  useEffect(() => {
    if (slotAccountId) {
      loadSlotsForAccount(slotAccountId);
    }
  }, [slotAccountId, loadSlotsForAccount]);

  const toggleTargetAccount = (id) => {
    setTargetAccountIds((prev) =>
      prev.includes(id) ? (prev.length > 1 ? prev.filter((x) => x !== id) : prev) : [...prev, id]
    );
  };

  const liveGoLivePreviewX = useMemo(() => {
    if (dispatchMode === 'now') return '';
    if (dispatchMode === 'custom') {
      // Parse in UTC reference so browser OS offset never shifts wall-clock date/time selected for channel timezone
      const parts = String(selectedDate || '').split('-').map(Number);
      const tparts = String(selectedTime || '09:30').split(':').map(Number);
      if (parts.length === 3 && tparts.length >= 2 && !parts.some(Number.isNaN) && !tparts.some(Number.isNaN)) {
        const refUtc = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2], tparts[0], tparts[1], 0));
        if (!Number.isNaN(refUtc.getTime())) {
          return new Intl.DateTimeFormat('en-US', {
            timeZone: 'UTC',
            month: 'short',
            day: '2-digit',
            year: 'numeric',
            hour: 'numeric',
            minute: '2-digit',
          }).format(refUtc);
        }
      }
      return `${selectedDate} ${selectedTime}`;
    }
    if (nextAvailableSlot) {
      return formatScheduleTimeX(nextAvailableSlot, timezone);
    }
    return 'next available queue slot';
  }, [dispatchMode, selectedDate, selectedTime, timezone, nextAvailableSlot]);

  const peakAudienceLabelY =
    bestTimeInfo?.peak_label || 'Not enough engagement history yet (sync insights to unlock peak times)';

  useEffect(() => {
    const recSlot = location.state?.recommendedSlot;
    if (recSlot) {
      const nextDt = computeNextDateTimeForSlot(recSlot);
      if (nextDt) {
        setDispatchMode('custom');
        setSelectedDate(nextDt.date);
        setSelectedTime(nextDt.time);
      }
    }
  }, [location.state]);

  const handleUseBestTime = () => {
    const topSlot = bestTimeInfo?.top_slots?.[0];
    if (!topSlot) {
      showToast('No peak time synced for this channel yet. Sync Audience Data or publish posts first.', 'warning');
      return;
    }
    const nextDt = computeNextDateTimeForSlot(topSlot);
    if (!nextDt) return;
    setDispatchMode('custom');
    setSelectedDate(nextDt.date);
    setSelectedTime(nextDt.time);
    showToast(`Schedule picker set to peak slot: ${topSlot.weekday_name} at ${topSlot.time_label}`, 'success');
  };

  const isOutsidePeakHours = useMemo(() => {
    if (dispatchMode === 'now' || !bestTimeInfo?.has_data || !Array.isArray(bestTimeInfo?.top_slots) || bestTimeInfo.top_slots.length === 0) {
      return false;
    }
    let dt = null;
    if (dispatchMode === 'custom') {
      dt = new Date(`${selectedDate}T${selectedTime || '09:30'}:00`);
    } else if (nextAvailableSlot) {
      dt = new Date(nextAvailableSlot);
    }
    if (!dt || Number.isNaN(dt.getTime())) return false;
    const chosenWeekdayMon0 = (dt.getDay() + 6) % 7;
    const chosenHour = dt.getHours();
    const matchesPeak = bestTimeInfo.top_slots.some(
      (s) => s.weekday === chosenWeekdayMon0 && Math.abs(Number(s.hour) - chosenHour) <= 1
    );
    return !matchesPeak;
  }, [dispatchMode, bestTimeInfo, selectedDate, selectedTime, nextAvailableSlot]);

  const handleConfirmQueue = async (e) => {
    e?.preventDefault();
    if (!targetAccountIds.length) {
      showToast('Select at least one connected channel first.', 'error');
      return;
    }
    if (!draftCaption.trim()) {
      showToast('Enter a post caption before adding to queue.', 'error');
      return;
    }
    setIsSubmitting(true);
    setQueueError('');
    setLastConfirmation(null);
    try {
      const scheduledIso =
        dispatchMode === 'custom'
          ? `${selectedDate}T${selectedTime || '09:30'}:00`
          : undefined;

      const res = await schedulingService.createPost({
        mode: dispatchMode === 'now' ? 'now' : 'schedule',
        title: draftCaption.trim().slice(0, 60),
        caption: draftCaption.trim(),
        account_ids: targetAccountIds,
        dispatch_type: dispatchMode,
        scheduled_time: scheduledIso,
        timezone,
      });

      const confirmData = res?.confirmation || null;
      if (dispatchMode !== 'now' && confirmData?.confirmation_message) {
        setLastConfirmation(confirmData);
      }

      const dtLabel = res?.scheduled_time
        ? formatScheduleTimeX(res.scheduled_time, timezone)
        : 'Queued';
      showToast(
        dispatchMode === 'now'
          ? res?.message || 'Dispatched immediately!'
          : confirmData?.confirmation_message ||
          (dispatchMode === 'next'
            ? `Prioritized (Share Next) for ${dtLabel}`
            : `Added to Queue for ${dtLabel}`),
        'success'
      );
      setDraftCaption('');
      await loadSchedules();
      await fetchAccounts();
      await fetchHomeSummary();
      if (slotAccountId) await loadSlotsForAccount(slotAccountId);
    } catch (err) {
      const msg = err.response?.data?.error || 'Could not queue post.';
      setQueueError(msg);
      showToast(msg, 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleShareQueuedNow = async (item) => {
    const scheduleId = typeof item === 'object' ? item.id : item;
    const postId = typeof item === 'object' ? item.post : null;
    try {
      const res = await schedulingService.updateScheduledPost(scheduleId, {
        post_id: postId,
        schedule_id: scheduleId,
        action: 'share_now',
      });
      const results = Array.isArray(res?.results) ? res.results : [];
      const failedRes = results.find((r) => !r.success && !r.skipped);
      if (!results.length) {
        showToast('Nothing was dispatched — this post was already sent, cancelled, or has no targets.', 'warning');
      } else if (failedRes) {
        showToast(failedRes.error || 'One or more target accounts failed to publish.', 'error');
      } else {
        showToast('Post dispatched immediately!', 'success');
      }
      await loadSchedules();
      await fetchAccounts();
      await fetchHomeSummary();
    } catch (err) {
      showToast(err?.response?.data?.error || 'Failed to dispatch post.', 'error');
    }
  };

  const handleRemoveQueued = async (item) => {
    const scheduleId = typeof item === 'object' ? item.id : item;
    try {
      await api.delete(`/api/scheduling/${scheduleId}/`);
      showToast('Removed from queue.', 'info');
      await loadSchedules();
      await fetchAccounts();
      await fetchHomeSummary();
    } catch (err) {
      showToast(err?.response?.data?.error || 'Failed to remove item.', 'error');
    }
  };

  const handleAddTimeSlot = async () => {
    if (!slotAccountId || !newSlotTime) return;
    let daysPayload = [0];
    if (newSlotDay === 'weekdays') daysPayload = [0, 1, 2, 3, 4];
    else if (newSlotDay === 'everyday') daysPayload = [0, 1, 2, 3, 4, 5, 6];
    else daysPayload = [Number(newSlotDay)];

    try {
      const res = await api.post(`/api/scheduling/slots/${slotAccountId}/`, {
        days_of_week: daysPayload,
        time_slot: newSlotTime,
      });
      setChannelSlots(res.data?.slots || []);
      setNextAvailableSlot(res.data?.next_available_slot || null);
      showToast('Posting schedule slot added!', 'success');
      await fetchAccounts();
    } catch (err) {
      showToast(err.response?.data?.error || 'Failed to add time slot.', 'error');
    }
  };

  const handleToggleSlot = async (slotId, currActive) => {
    try {
      const res = await api.patch(`/api/scheduling/slots/${slotAccountId}/`, {
        slot_id: slotId,
        is_active: !currActive,
      });
      setChannelSlots(res.data?.slots || []);
      setNextAvailableSlot(res.data?.next_available_slot || null);
    } catch {
      showToast('Could not update time slot.', 'error');
    }
  };

  const handleDeleteSlot = async (slotId) => {
    try {
      const res = await api.delete(`/api/scheduling/slots/${slotAccountId}/?slot_id=${slotId}`);
      setChannelSlots(res.data?.slots || []);
      setNextAvailableSlot(res.data?.next_available_slot || null);
    } catch {
      showToast('Could not delete time slot.', 'error');
    }
  };

  const handleTimezoneSave = async (nextTz) => {
    setChannelTimezone(nextTz);
    if (!slotAccountId) return;
    try {
      const res = await api.patch(`/api/scheduling/slots/${slotAccountId}/`, { timezone: nextTz });
      setNextAvailableSlot(res.data?.next_available_slot || null);
      showToast(`Channel timezone updated to ${nextTz}`, 'success');
    } catch {
      showToast('Failed to update timezone.', 'error');
    }
  };

  const queuedPosts = schedules.filter((s) => s.status === 'queued' || s.status === 'publishing');
  const sentPosts = schedules.filter((s) =>
    ['completed', 'reminder_sent', 'failed', 'cancelled'].includes(s.status)
  );

  return (
    <div className={`flex flex-col w-full space-y-6 ${embedded ? '' : 'max-w-5xl mx-auto'}`}>
      {/* Header + Channel Switcher Bar */}
      {!embedded && (
        <PageHeader
          title={<>Queue & Schedule</>}
          subtitle={<>Manage upcoming posts and the weekly time slots for each channel.</>}
          actions={
            <>
    
              <div className="flex items-center gap-2.5 flex-wrap">
                <NavLink
                  to="/calendar"
                  className="px-3.5 py-2 rounded-xl border border-outline-variant/40 bg-surface-container-lowest text-on-surface text-sm font-semibold hover:bg-surface-container-high transition-colors flex items-center gap-1.5"
                >
                  <span className="material-symbols-outlined text-[18px] text-primary">calendar_view_week</span>
                  <span>Calendar</span>
                </NavLink>
                <NavLink
                  to="/create-post"
                  className="px-4 py-2 rounded-xl bg-primary text-on-primary text-sm font-semibold hover:opacity-95 transition-opacity flex items-center gap-1.5 shadow-xs"
                >
                  <span className="material-symbols-outlined text-[18px]">post_add</span>
                  <span>New Post</span>
                </NavLink>
                <button
                  type="button"
                  onClick={() => openConnectChannelModal(null)}
                  className="px-3.5 py-2 rounded-xl border border-outline-variant/40 bg-surface-container-lowest text-on-surface text-sm font-semibold hover:bg-surface-container-high transition-colors flex items-center gap-1.5 cursor-pointer"
                >
                  <span className="material-symbols-outlined text-[18px]">add_circle</span>
                  <span>Connect Channel</span>
                </button>
              </div>
            </>
          }
        />
      )}

      {uniqueAccounts.length === 0 ? (
        <div className="p-10 rounded-2xl bg-surface-container-lowest border border-dashed border-outline-variant/40 text-center space-y-3">
          <div className="w-14 h-14 rounded-full bg-primary/10 text-primary flex items-center justify-center mx-auto">
            <span className="material-symbols-outlined text-[28px]">calendar_clock</span>
          </div>
          <h3 className="font-headline-sm text-lg font-bold text-on-surface">No Channels Connected</h3>
          <p className="text-sm text-on-surface-variant max-w-md mx-auto">
            Connect at least one social channel to set weekly posting time slots and build your publishing queue.
          </p>
          <button
            type="button"
            onClick={() => openConnectChannelModal(null)}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-primary text-on-primary text-sm font-semibold cursor-pointer"
          >
            <span className="material-symbols-outlined text-[18px]">add_circle</span>
            <span>Connect a New Channel</span>
          </button>
        </div>
      ) : (
        <>
          {/* Channel Filter Strip */}
          <div className="flex items-center gap-2 overflow-x-auto pb-1">
            <button
              type="button"
              onClick={() => setFilterAccountId(null)}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold border transition-colors whitespace-nowrap cursor-pointer ${filterAccountId === null
                ? 'bg-primary text-on-primary border-primary'
                : 'bg-surface-container-lowest border-outline-variant/40 text-on-surface-variant hover:text-on-surface'
                }`}
            >
              All Channels ({uniqueAccounts.length})
            </button>
            {uniqueAccounts.map((acc) => {
              const selected = filterAccountId === acc.id;
              return (
                <button
                  key={acc.id}
                  type="button"
                  onClick={() => {
                    setFilterAccountId(acc.id);
                    setSlotAccountId(acc.id);
                    setSelectedAccount(acc);
                  }}
                  className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs font-semibold border transition-colors whitespace-nowrap cursor-pointer ${selected
                    ? 'bg-primary/12 border-primary text-primary'
                    : 'bg-surface-container-lowest border-outline-variant/40 text-on-surface-variant hover:text-on-surface'
                    }`}
                >
                  <ChannelBrandIcon platform={acc.platform} size={16} rounded="rounded" />
                  <span>{acc.username}</span>
                  <span className="px-1.5 py-0.2 rounded bg-surface-container text-[10px] text-on-surface-variant">
                    {acc.queued_count || 0}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Buffer Tabs: Queue | Sent Posts | Posting Schedule */}
          <div className="flex items-center gap-2 border-b border-outline-variant/25">
            {[
              { id: 'queue', label: `Queue (${queuedPosts.length})`, icon: 'layers' },
              { id: 'sent', label: `Sent & Reminders (${sentPosts.length})`, icon: 'check_circle' },
              { id: 'schedule', label: 'Posting Schedule Slots', icon: 'schedule' },
            ].map((tab) => {
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-sm font-semibold border-b-2 transition-colors cursor-pointer ${active
                    ? 'border-primary text-primary'
                    : 'border-transparent text-on-surface-variant hover:text-on-surface'
                    }`}
                >
                  <span className="material-symbols-outlined text-[18px]">{tab.icon}</span>
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>

          {/* TAB 1: QUEUE + QUICK ADD TO QUEUE */}
          {activeTab === 'queue' && (
            <div className="space-y-6">
              {/* Quick Enqueue Box */}
              <form
                onSubmit={handleConfirmQueue}
                className="bg-surface-container-lowest p-5 rounded-2xl border border-outline-variant/35 shadow-sm space-y-4"
              >
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <span className="text-xs font-bold uppercase tracking-wider text-outline">
                    Quick Add to Queue
                  </span>
                  <span className="text-xs text-on-surface-variant">
                    {targetAccountIds.length} channel(s) selected
                  </span>
                </div>

                {/* Target Multi-Select Chips */}
                <div className="flex flex-wrap gap-2">
                  {uniqueAccounts.map((acc) => {
                    const checked = targetAccountIds.includes(acc.id);
                    return (
                      <button
                        key={acc.id}
                        type="button"
                        onClick={() => toggleTargetAccount(acc.id)}
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold cursor-pointer transition-all ${checked
                          ? 'border-primary bg-primary/10 text-primary'
                          : 'border-outline-variant/40 text-on-surface-variant hover:bg-surface-container-low'
                          }`}
                      >
                        <ChannelBrandIcon platform={acc.platform} size={14} rounded="rounded" />
                        <span>{acc.username}</span>
                        <span className="text-[10px] opacity-75">
                          ({acc.publishing_mode === 'notification' ? 'Reminder' : 'Auto'})
                        </span>
                      </button>
                    );
                  })}
                </div>

                <textarea
                  rows={3}
                  value={draftCaption}
                  onChange={(e) => setDraftCaption(e.target.value)}
                  placeholder="Write a quick update to add to your next queue slot..."
                  className="w-full p-3 rounded-xl border border-outline-variant/40 bg-surface-container-low/40 text-sm text-on-surface focus:outline-none focus:border-primary"
                />

                {/* Dispatch Mode Options */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  {[
                    { id: 'queue', label: 'Add to Queue', icon: 'layers', sub: 'Next free slot' },
                    { id: 'next', label: 'Share Next', icon: 'fast_forward', sub: 'Prioritize first slot' },
                    { id: 'custom', label: 'Custom Time', icon: 'event', sub: 'Pick date & time' },
                    { id: 'now', label: 'Share Now', icon: 'send', sub: 'Immediate dispatch' },
                  ].map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setDispatchMode(opt.id)}
                      className={`p-2.5 rounded-xl border text-left transition-all cursor-pointer ${dispatchMode === opt.id
                        ? 'border-primary bg-primary/8 ring-1 ring-primary/30'
                        : 'border-outline-variant/35 hover:bg-surface-container-low'
                        }`}
                    >
                      <div className="flex items-center gap-1.5 font-semibold text-xs text-on-surface">
                        <span className="material-symbols-outlined text-[16px] text-primary">{opt.icon}</span>
                        <span>{opt.label}</span>
                      </div>
                      <p className="text-[11px] text-on-surface-variant mt-0.5">{opt.sub}</p>
                    </button>
                  ))}
                </div>

                {dispatchMode === 'custom' && (
                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 pt-1 items-center">
                    <input
                      type="date"
                      value={selectedDate}
                      onChange={(e) => setSelectedDate(e.target.value)}
                      className="px-3 py-2 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-sm"
                    />
                    <input
                      type="time"
                      value={selectedTime}
                      onChange={(e) => setSelectedTime(e.target.value)}
                      className="px-3 py-2 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-sm"
                    />
                    <select
                      value={timezone}
                      onChange={(e) => setTimezone(e.target.value)}
                      className="px-3 py-2 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-sm"
                    >
                      <option value="UTC">UTC</option>
                      <option value="Asia/Kolkata">Asia/Kolkata (IST)</option>
                      <option value="America/New_York">America/New_York</option>
                      <option value="America/Los_Angeles">America/Los_Angeles</option>
                      <option value="Europe/London">Europe/London</option>
                    </select>
                    <button
                      type="button"
                      onClick={handleUseBestTime}
                      className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-primary/12 hover:bg-primary/20 border border-primary/30 text-primary text-xs font-bold cursor-pointer transition-colors"
                    >
                      <span className="material-symbols-outlined text-[15px]">auto_awesome</span>
                      <span>Use best time</span>
                    </button>
                  </div>
                )}

                {dispatchMode !== 'custom' && dispatchMode !== 'now' && (
                  <div className="flex items-center justify-between gap-2 pt-1">
                    <span className="text-[11px] text-on-surface-variant">
                      Want to target the peak engagement window directly?
                    </span>
                    <button
                      type="button"
                      onClick={handleUseBestTime}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-primary/12 hover:bg-primary/20 border border-primary/30 text-primary text-xs font-bold cursor-pointer transition-colors"
                    >
                      <span className="material-symbols-outlined text-[15px]">auto_awesome</span>
                      <span>Use best time</span>
                    </button>
                  </div>
                )}

                {queueError && (
                  <div className="p-3 rounded-xl bg-error-container/35 border border-error/30 text-xs text-error">
                    {queueError}
                  </div>
                )}

                {isOutsidePeakHours && (
                  <div className="p-3.5 rounded-xl bg-amber-500/12 border border-amber-500/35 text-xs text-amber-900 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-start gap-2">
                      <span className="material-symbols-outlined text-amber-700 text-[18px]">warning</span>
                      <span>
                        Selected time is outside peak audience hours for this account. Top peak window:{' '}
                        <strong>{peakAudienceLabelY}</strong>.
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={handleUseBestTime}
                      className="px-2.5 py-1 rounded-lg bg-amber-600 text-white text-[11px] font-bold hover:bg-amber-700 cursor-pointer flex-shrink-0"
                    >
                      Use best time
                    </button>
                  </div>
                )}

                {dispatchMode !== 'now' && (
                  <div className="p-3.5 rounded-xl bg-primary/8 border border-primary/25 text-xs text-on-surface flex items-start gap-2.5">
                    <span className="material-symbols-outlined text-primary text-[18px] mt-0.5">schedule</span>
                    <div className="space-y-0.5">
                      <p className="font-semibold">
                        Your post will go live at {liveGoLivePreviewX} ({timezone}). Peak audience time for this account is {peakAudienceLabelY}.
                      </p>
                      {bestTimeInfo?.has_data && bestTimeInfo?.source && (
                        <p className="text-[11px] text-on-surface-variant">
                          Computed from {bestTimeInfo.source === 'meta_online_followers' ? 'Meta online followers data' : 'account past post engagement'}.
                        </p>
                      )}
                    </div>
                  </div>
                )}

                {lastConfirmation?.confirmation_message && (
                  <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-900 flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2">
                      <span className="material-symbols-outlined text-emerald-700 text-[18px]">check_circle</span>
                      <span className="font-semibold">{lastConfirmation.confirmation_message}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => setLastConfirmation(null)}
                      className="text-emerald-800 hover:underline font-bold cursor-pointer flex-shrink-0"
                    >
                      Dismiss
                    </button>
                  </div>
                )}

                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="px-5 py-2.5 rounded-xl bg-primary text-on-primary text-sm font-semibold hover:opacity-95 transition-opacity flex items-center gap-2 cursor-pointer disabled:opacity-50"
                  >
                    {isSubmitting && (
                      <span className="material-symbols-outlined text-[17px] animate-spin">progress_activity</span>
                    )}
                    <span>
                      {dispatchMode === 'now'
                        ? 'Share Now'
                        : dispatchMode === 'next'
                          ? 'Prioritize Share Next'
                          : dispatchMode === 'custom'
                            ? 'Schedule Post'
                            : 'Add to Queue'}
                    </span>
                  </button>
                </div>
              </form>

              {/* Queued Items List */}
              <div className="space-y-3">
                <h2 className="text-sm font-bold text-on-surface uppercase tracking-wider">
                  Upcoming Queue ({queuedPosts.length})
                </h2>

                {loadingSchedules ? (
                  <p className="text-sm text-on-surface-variant py-4">Loading queue...</p>
                ) : queuedPosts.length === 0 ? (
                  <div className="p-8 rounded-2xl bg-surface-container-lowest border border-dashed border-outline-variant/40 text-center space-y-2">
                    <p className="font-semibold text-sm text-on-surface">Your queue is empty</p>
                    <p className="text-xs text-on-surface-variant">
                      Add a post above or switch to Posting Schedule Slots to configure your weekly publishing times.
                    </p>
                  </div>
                ) : (
                  queuedPosts.map((item) => (
                    <div
                      key={item.id}
                      className="p-4 rounded-xl bg-surface-container-lowest border border-outline-variant/35 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                    >
                      <div className="space-y-1.5 min-w-0 flex-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="px-2 py-0.5 rounded-md bg-primary/10 text-primary text-xs font-bold">
                            {new Date(item.scheduled_time).toLocaleString()}
                          </span>
                          <span className="px-2 py-0.5 rounded-md bg-surface-container text-on-surface-variant text-[11px] font-semibold uppercase">
                            {item.dispatch_type === 'next' ? 'Share Next' : item.dispatch_type}
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded-md text-[11px] font-semibold ${item.publishing_mode === 'notification'
                              ? 'bg-amber-500/15 text-amber-800'
                              : 'bg-emerald-500/15 text-emerald-700'
                              }`}
                          >
                            {item.publishing_mode === 'notification' ? 'Reminder' : 'Auto-Publish'}
                          </span>
                        </div>
                        <p className="text-sm font-semibold text-on-surface truncate">
                          {item.post_title || 'Queued Post'}
                        </p>
                        {item.post_caption && (
                          <p className="text-xs text-on-surface-variant line-clamp-2">{item.post_caption}</p>
                        )}
                        <div className="flex items-center gap-1.5 flex-wrap pt-1">
                          {(item.targets?.length ? item.targets : item.accounts || []).map((t) => {
                            const platform = t.account_platform || t.platform;
                            const username = t.account_username || t.username;
                            const tgtStatus = t.status;
                            return (
                              <span
                                key={`${item.id}-${t.id}`}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-surface-container-low border border-outline-variant/25 text-[11px] font-medium"
                              >
                                <ChannelBrandIcon platform={platform} size={13} rounded="rounded-xs" />
                                <span>{username}</span>
                                {tgtStatus && (
                                  <span className="text-[10px] uppercase opacity-75">• {tgtStatus}</span>
                                )}
                              </span>
                            );
                          })}
                        </div>
                        {(item.targets || []).some((t) => t.error_message) && (
                          <div className="mt-1.5 p-2 rounded-lg bg-error-container/30 border border-error/25 text-[11px] text-error">
                            {(item.targets || [])
                              .filter((t) => t.error_message)
                              .map((t) => `${t.account_username}: ${t.error_message}`)
                              .join(' | ')}
                          </div>
                        )}
                      </div>

                      <div className="flex items-center gap-2 flex-shrink-0">
                        <button
                          type="button"
                          onClick={() => handleShareQueuedNow(item)}
                          className="px-3 py-1.5 rounded-lg bg-primary text-on-primary text-xs font-semibold hover:opacity-95 cursor-pointer"
                        >
                          Share Now
                        </button>
                        <button
                          type="button"
                          onClick={() => handleRemoveQueued(item)}
                          className="px-3 py-1.5 rounded-lg border border-outline-variant/40 text-error hover:bg-error-container/20 text-xs font-semibold cursor-pointer"
                        >
                          Remove
                        </button>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {/* TAB 2: SENT & REMINDERS */}
          {activeTab === 'sent' && (
            <div className="space-y-3">
              {sentPosts.length === 0 ? (
                <div className="p-8 rounded-2xl bg-surface-container-lowest border border-dashed border-outline-variant/40 text-center">
                  <p className="text-sm font-semibold text-on-surface">No sent posts or reminders yet</p>
                  <p className="text-xs text-on-surface-variant mt-1">
                    Posts shared automatically or dispatched as reminders will appear here with real timestamps.
                  </p>
                </div>
              ) : (
                sentPosts.map((item) => (
                  <div
                    key={item.id}
                    className="p-4 rounded-xl bg-surface-container-lowest border border-outline-variant/35 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                  >
                    <div className="space-y-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${item.status === 'completed'
                            ? 'bg-emerald-500/15 text-emerald-700'
                            : item.status === 'reminder_sent'
                              ? 'bg-amber-500/15 text-amber-800'
                              : 'bg-red-500/15 text-red-700'
                            }`}
                        >
                          {item.status === 'reminder_sent'
                            ? 'Reminder Sent'
                            : item.status === 'completed'
                              ? 'Published'
                              : item.status}
                        </span>
                        <span className="text-xs text-on-surface-variant">
                          {new Date(item.scheduled_time).toLocaleString()}
                        </span>
                      </div>
                      <p className="text-sm font-semibold text-on-surface truncate">{item.post_title}</p>
                      <div className="flex items-center gap-2 flex-wrap pt-0.5">
                        {(item.targets?.length ? item.targets : item.accounts || []).map((t) => (
                          <span
                            key={`sent-${item.id}-${t.id}`}
                            className="inline-flex items-center gap-1 text-[11px] text-on-surface-variant"
                          >
                            <ChannelBrandIcon platform={t.account_platform || t.platform} size={13} rounded="rounded-xs" />
                            <span>{t.account_username || t.username}</span>
                            {t.status && <span className="text-[10px] uppercase">({t.status})</span>}
                          </span>
                        ))}
                      </div>
                      {(item.targets || []).some((t) => t.error_message) && (
                        <div className="mt-1.5 p-2 rounded-lg bg-error-container/30 border border-error/25 text-[11px] text-error">
                          {(item.targets || [])
                            .filter((t) => t.error_message)
                            .map((t) => `${t.account_username}: ${t.error_message}`)
                            .join(' | ')}
                        </div>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {/* TAB 3: BUFFER POSTING SCHEDULE SLOTS EDITOR */}
          {activeTab === 'schedule' && (
            <div className="space-y-5">
              {/* Channel + Timezone Controls */}
              <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
                <div className="flex items-center gap-3 flex-wrap">
                  <span className="text-xs font-bold uppercase tracking-wider text-outline">
                    Editing Schedule For:
                  </span>
                  <select
                    value={slotAccountId || ''}
                    onChange={(e) => setSlotAccountId(Number(e.target.value))}
                    className="px-3 py-2 rounded-xl border border-outline-variant/40 bg-surface-container-lowest text-sm font-semibold text-on-surface"
                  >
                    {uniqueAccounts.map((acc) => (
                      <option key={acc.id} value={acc.id}>
                        {getChannelConfig(acc.platform).name} — {acc.username}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex items-center gap-2">
                  <span className="text-xs font-semibold text-on-surface-variant">Timezone:</span>
                  <select
                    value={channelTimezone}
                    onChange={(e) => handleTimezoneSave(e.target.value)}
                    className="px-3 py-2 rounded-xl border border-outline-variant/40 bg-surface-container-lowest text-xs font-semibold text-on-surface"
                  >
                    <option value="UTC">UTC</option>
                    <option value="Asia/Kolkata">Asia/Kolkata (IST)</option>
                    <option value="America/New_York">America/New_York</option>
                    <option value="America/Los_Angeles">America/Los_Angeles</option>
                    <option value="Europe/London">Europe/London</option>
                  </select>
                </div>
              </div>

              {nextAvailableSlot && (
                <div className="p-3.5 rounded-xl bg-primary/8 border border-primary/25 flex items-center justify-between text-xs">
                  <span className="text-on-surface flex items-center gap-2 font-medium">
                    <span className="material-symbols-outlined text-primary text-[18px]">event_available</span>
                    Next free &quot;Add to Queue&quot; slot for this channel:
                  </span>
                  <span className="font-bold text-primary">
                    {new Date(nextAvailableSlot).toLocaleString()}
                  </span>
                </div>
              )}

              {/* Add Posting Time Bar */}
              <div className="p-4 rounded-xl bg-surface-container-lowest border border-outline-variant/35 flex flex-wrap items-center gap-3">
                <span className="text-xs font-bold text-on-surface">Add Posting Time:</span>
                <select
                  value={newSlotDay}
                  onChange={(e) => setNewSlotDay(e.target.value)}
                  className="px-3 py-1.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-xs font-semibold"
                >
                  <option value="weekdays">Every Weekday (Mon–Fri)</option>
                  <option value="everyday">Every Day (Mon–Sun)</option>
                  {DAYS_OF_WEEK.map((d) => (
                    <option key={d.id} value={String(d.id)}>
                      {d.label}
                    </option>
                  ))}
                </select>
                <input
                  type="time"
                  value={newSlotTime}
                  onChange={(e) => setNewSlotTime(e.target.value)}
                  className="px-3 py-1.5 rounded-lg border border-outline-variant/40 bg-surface-container-lowest text-xs font-semibold"
                />
                <button
                  type="button"
                  onClick={handleAddTimeSlot}
                  className="px-4 py-1.5 rounded-lg bg-primary text-on-primary text-xs font-semibold hover:opacity-95 cursor-pointer"
                >
                  + Add Posting Time
                </button>
              </div>

              {/* Weekly Slot Matrix */}
              {loadingSlots ? (
                <p className="text-sm text-on-surface-variant">Loading channel schedule slots...</p>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-3">
                  {DAYS_OF_WEEK.map((day) => {
                    const daySlots = channelSlots.filter((s) => s.day_of_week === day.id);
                    return (
                      <div
                        key={day.id}
                        className="p-3 rounded-xl bg-surface-container-lowest border border-outline-variant/35 space-y-2"
                      >
                        <p className="text-xs font-bold text-on-surface border-b border-outline-variant/20 pb-1.5">
                          {day.label}
                        </p>
                        {daySlots.length === 0 ? (
                          <p className="text-[11px] text-outline py-2">No slots</p>
                        ) : (
                          <div className="space-y-1.5">
                            {daySlots.map((slot) => (
                              <div
                                key={slot.id}
                                className={`flex items-center justify-between px-2 py-1 rounded-lg border text-xs ${slot.is_active
                                  ? 'bg-primary/8 border-primary/30 text-primary font-semibold'
                                  : 'bg-surface-container border-outline-variant/30 text-outline line-through'
                                  }`}
                              >
                                <button
                                  type="button"
                                  onClick={() => handleToggleSlot(slot.id, slot.is_active)}
                                  className="cursor-pointer hover:underline"
                                  title="Toggle slot active/paused"
                                >
                                  {String(slot.time_slot).slice(0, 5)}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleDeleteSlot(slot.id)}
                                  className="text-outline hover:text-error cursor-pointer ml-1"
                                  title="Delete time slot"
                                >
                                  ×
                                </button>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
