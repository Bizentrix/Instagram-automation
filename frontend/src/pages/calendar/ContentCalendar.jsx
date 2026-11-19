import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import FullCalendar from '@fullcalendar/react';
import dayGridPlugin from '@fullcalendar/daygrid';
import timeGridPlugin from '@fullcalendar/timegrid';
import interactionPlugin from '@fullcalendar/interaction';
import schedulingService from '../../services/schedulingService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon } from '../../config/channelsConfig';
import SchedulePost from '../scheduling/SchedulePost';
import {
  CalendarEventInspectorModal,
  NoDateDraftsDrawer,
  QuickSlotScheduleModal,
} from './CalendarModals';
import './calendar-fullcalendar.css';
import AccountAvatars from '../../components/common/AccountAvatars';
import { accountLabel, scheduledAccounts } from '../../config/accountLabel';

const TIMEZONE_CHOICES = [
  { id: 'Asia/Kolkata', label: 'Kolkata (IST)' },
  { id: 'UTC', label: 'UTC' },
  { id: 'America/New_York', label: 'New York (ET)' },
  { id: 'America/Los_Angeles', label: 'Los Angeles (PT)' },
  { id: 'Europe/London', label: 'London (UK)' },
  { id: 'Europe/Berlin', label: 'Berlin (CET)' },
  { id: 'Asia/Tokyo', label: 'Tokyo (JST)' },
  { id: 'Australia/Sydney', label: 'Sydney (AEST)' },
];

function pad2(n) {
  return String(n).padStart(2, '0');
}

function parseDateKeyToParts(dateKey) {
  const [y, m, d] = dateKey.split('-').map(Number);
  return { y, m, d };
}

function shiftDateKey(dateKey, deltaDays) {
  const { y, m, d } = parseDateKeyToParts(dateKey);
  const dt = new Date(Date.UTC(y, m - 1, d + deltaDays, 12, 0, 0));
  return `${dt.getUTCFullYear()}-${pad2(dt.getUTCMonth() + 1)}-${pad2(dt.getUTCDate())}`;
}

function shiftMonthKey(dateKey, deltaMonths) {
  const { y, m } = parseDateKeyToParts(dateKey);
  const dt = new Date(Date.UTC(y, m - 1 + deltaMonths, 1, 12, 0, 0));
  return `${dt.getUTCFullYear()}-${pad2(dt.getUTCMonth() + 1)}-01`;
}

function getDateKeyInTz(dateInput, timeZone) {
  try {
    return new Intl.DateTimeFormat('en-CA', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).format(new Date(dateInput));
  } catch {
    return new Date(dateInput).toISOString().split('T')[0];
  }
}

function getHourMinuteInTz(dateInput, timeZone) {
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone,
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).formatToParts(new Date(dateInput));
    const hRaw = Number(parts.find((p) => p.type === 'hour')?.value ?? 0);
    const mRaw = Number(parts.find((p) => p.type === 'minute')?.value ?? 0);
    return { hour: hRaw === 24 ? 0 : hRaw, minute: mRaw };
  } catch {
    const dt = new Date(dateInput);
    return { hour: dt.getHours(), minute: dt.getMinutes() };
  }
}

function formatTimeInTz(dateInput, timeZone) {
  try {
    return new Intl.DateTimeFormat('en-US', {
      timeZone,
      hour: 'numeric',
      minute: '2-digit',
    }).format(new Date(dateInput));
  } catch {
    return new Date(dateInput).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  }
}

function getWeekdaySun0(dateKey) {
  const { y, m, d } = parseDateKeyToParts(dateKey);
  return new Date(Date.UTC(y, m - 1, d, 12, 0, 0)).getUTCDay();
}

function buildWeekDays(anchorDateKey) {
  const dow = getWeekdaySun0(anchorDateKey);
  const sundayKey = shiftDateKey(anchorDateKey, -dow);
  return Array.from({ length: 7 }, (_, i) => {
    const dateKey = shiftDateKey(sundayKey, i);
    const { y, m, d } = parseDateKeyToParts(dateKey);
    const utcMid = new Date(Date.UTC(y, m - 1, d, 12, 0, 0));
    const weekdayLabel = utcMid.toLocaleDateString('en-US', { weekday: 'long', timeZone: 'UTC' });
    return { dateKey, dayNum: d, weekdayLabel };
  });
}

function buildMonthCells(anchorDateKey) {
  const { y, m } = parseDateKeyToParts(anchorDateKey);
  const firstOfMonth = `${y}-${pad2(m)}-01`;
  const startOffset = getWeekdaySun0(firstOfMonth);
  const gridStartKey = shiftDateKey(firstOfMonth, -startOffset);
  return Array.from({ length: 42 }, (_, i) => {
    const dateKey = shiftDateKey(gridStartKey, i);
    const parts = parseDateKeyToParts(dateKey);
    return {
      dateKey,
      dayNum: parts.d,
      inCurrentMonth: parts.m === m && parts.y === y,
    };
  });
}

function formatMonthHeading(anchorDateKey) {
  const { y, m } = parseDateKeyToParts(anchorDateKey);
  return new Date(Date.UTC(y, m - 1, 1, 12, 0, 0)).toLocaleDateString('en-US', {
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  });
}

function getTimezoneCityLabel(tz) {
  const found = TIMEZONE_CHOICES.find((c) => c.id === tz);
  if (found) return found.label.split(' ')[0];
  const segment = (tz || 'UTC').split('/').pop() || 'UTC';
  return segment.replace(/_/g, ' ');
}

export default function ContentCalendar() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { showToast } = useToast();
  const { accounts, fetchAccounts, fetchHomeSummary, openConnectChannelModal, openCreatePostModal } = useSocialAccounts();

  const paramView = searchParams.get('view');
  const viewMode = paramView === 'list' || paramView === 'slots' ? paramView : 'calendar'; // 'calendar' | 'list' | 'slots'
  const [granularity, setGranularity] = useState('week'); // 'week' | 'month'

  const [displayTimezone, setDisplayTimezone] = useState(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata'
  );
  const todayKey = useMemo(
    () => getDateKeyInTz(new Date().toISOString(), displayTimezone),
    [displayTimezone]
  );
  const [anchorDateKey, setAnchorDateKey] = useState(() =>
    getDateKeyInTz(new Date().toISOString(), Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata')
  );

  // Filters & Toolbar menus
  const [selectedChannelId, setSelectedChannelId] = useState(
    () => searchParams.get('account') || 'all'
  );
  const [statusFilter, setStatusFilter] = useState('all'); // 'all' | 'queued' | 'published' | 'reminders' | 'draft'
  const [tagFilter, setTagFilter] = useState('');
  const [showQueueSlots, setShowQueueSlots] = useState(false) // only real scheduled posts by default; empty queue slots can be turned on from the ⋮ menu;
  const [noDateOpen, setNoDateOpen] = useState(false);
  const [openDropdown, setOpenDropdown] = useState(null); // 'granularity' | 'channels' | 'posts' | 'tags' | 'tz' | 'more' | null

  // Data state from PostgreSQL
  const [events, setEvents] = useState([]);
  const [emptySlots, setEmptySlots] = useState([]);
  const [noDatePosts, setNoDatePosts] = useState([]);
  const [availableTags, setAvailableTags] = useState([]);
  const [isLoading, setIsLoading] = useState(true);

  // Interaction modals
  const [quickSlotTarget, setQuickSlotTarget] = useState(null);
  const [inspectedEvent, setInspectedEvent] = useState(null);

  const fullCalendarRef = useRef(null);
  const toolbarRef = useRef(null);

  const weekDays = useMemo(() => buildWeekDays(anchorDateKey), [anchorDateKey]);
  const monthCells = useMemo(() => buildMonthCells(anchorDateKey), [anchorDateKey]);

  const activeRange = useMemo(() => {
    if (viewMode === 'calendar' && granularity === 'month') {
      return {
        start: monthCells[0].dateKey,
        end: monthCells[monthCells.length - 1].dateKey,
      };
    }
    return {
      start: weekDays[0].dateKey,
      end: weekDays[6].dateKey,
    };
  }, [viewMode, granularity, monthCells, weekDays]);

  const loadCalendarFeed = useCallback(async () => {
    setIsLoading(true);
    try {
      const payload = await schedulingService.getCalendarFeed({
        include_slots: 1,
        start: activeRange.start,
        end: activeRange.end,
        account_id: selectedChannelId !== 'all' ? selectedChannelId : undefined,
        status: statusFilter,
        tag: tagFilter || undefined,
        tz: displayTimezone,
      });
      setEvents(Array.isArray(payload?.events) ? payload.events : []);
      setEmptySlots(Array.isArray(payload?.empty_slots) ? payload.empty_slots : []);
      setNoDatePosts(Array.isArray(payload?.no_date_posts) ? payload.no_date_posts : []);
      setAvailableTags(Array.isArray(payload?.tags) ? payload.tags : []);
    } catch {
      showToast('Could not load the calendar. Please refresh.', 'error');
    } finally {
      setIsLoading(false);
    }
  }, [activeRange.start, activeRange.end, selectedChannelId, statusFilter, tagFilter, displayTimezone, showToast]);

  useEffect(() => {
    loadCalendarFeed();
  }, [loadCalendarFeed]);

  useEffect(() => {
    const onScheduleUpdated = () => loadCalendarFeed();
    window.addEventListener('socialsync:schedule-updated', onScheduleUpdated);
    return () => window.removeEventListener('socialsync:schedule-updated', onScheduleUpdated);
  }, [loadCalendarFeed]);

  // Sync FullCalendar view and date cursor with top toolbar state
  useEffect(() => {
    const api = fullCalendarRef.current?.getApi();
    if (!api || viewMode !== 'calendar') return;
    const targetView = granularity === 'month' ? 'dayGridMonth' : 'timeGridWeek';
    if (api.view?.type !== targetView) {
      api.changeView(targetView);
    }
    api.gotoDate(anchorDateKey);
  }, [viewMode, granularity, anchorDateKey]);

  // Close open filter dropdown on outside click or Escape
  useEffect(() => {
    if (!openDropdown) return undefined;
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

  const switchViewMode = (mode) => {
    setSearchParams({ view: mode }, { replace: true });
    setOpenDropdown(null);
  };

  const handleStepDate = (direction) => {
    if (viewMode === 'calendar' && granularity === 'month') {
      setAnchorDateKey((prev) => shiftMonthKey(prev, direction));
    } else {
      setAnchorDateKey((prev) => shiftDateKey(prev, direction * 7));
    }
  };

  const uniqueChannels = useMemo(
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

  // Day-grouped items for Chronological List view & Month view
  const itemsByDay = useMemo(() => {
    const map = {};
    events.forEach((ev) => {
      const dKey = getDateKeyInTz(ev.start, displayTimezone);
      if (!map[dKey]) map[dKey] = { posts: [], slots: [] };
      map[dKey].posts.push(ev);
    });
    if (showQueueSlots) {
      emptySlots.forEach((slot) => {
        if (!map[slot.date_key]) map[slot.date_key] = { posts: [], slots: [] };
        map[slot.date_key].slots.push(slot);
      });
    }
    return map;
  }, [events, emptySlots, showQueueSlots, displayTimezone]);

  const handleScheduleToSlot = async (payload) => {
    const res = await schedulingService.schedulePost(payload);
    showToast(
      res?.confirmation?.confirmation_message || 'Post scheduled!',
      'success'
    );
    await Promise.all([loadCalendarFeed(), fetchAccounts(), fetchHomeSummary()]);
  };

  const handleReschedule = async (scheduleId, naiveLocalIso, eventObj = inspectedEvent) => {
    const postId = eventObj?.extendedProps?.post_id;
    const res = await schedulingService.updateScheduledPost(scheduleId, {
      post_id: postId,
      schedule_id: scheduleId,
      scheduled_at: naiveLocalIso,
      scheduled_time: naiveLocalIso,
      timezone: displayTimezone,
    });
    showToast(
      res?.confirmation?.confirmation_message || 'Post time and ScheduledJob updated',
      'success'
    );
    setInspectedEvent(null);
    await Promise.all([loadCalendarFeed(), fetchAccounts()]);
  };

  const handleShareNow = async (scheduleId, eventObj = inspectedEvent) => {
    const postId = eventObj?.extendedProps?.post_id;
    await schedulingService.updateScheduledPost(scheduleId, {
      post_id: postId,
      schedule_id: scheduleId,
      action: 'share_now',
    });
    showToast('Post dispatched now!', 'success');
    setInspectedEvent(null);
    await Promise.all([loadCalendarFeed(), fetchAccounts(), fetchHomeSummary()]);
  };

  const handleMoveToDraft = async (scheduleId, eventObj = inspectedEvent) => {
    const postId = eventObj?.extendedProps?.post_id;
    await schedulingService.updateScheduledPost(scheduleId, {
      post_id: postId,
      schedule_id: scheduleId,
      action: 'move_to_draft',
    });
    showToast('Moved post to Unscheduled Drafts (No Date)', 'info');
    setInspectedEvent(null);
    await Promise.all([loadCalendarFeed(), fetchAccounts(), fetchHomeSummary()]);
  };

  const confirmAndDelete = async (ev) => {
    if (!ev) return;
    const ok = window.confirm('Delete this post? It will be removed from the schedule and will not be published.');
    if (!ok) return;
    try {
      await handleDeleteSchedule(ev.id, ev);
    } catch {
      showToast('Could not delete the post. Please try again.', 'error');
    }
  };

  const handleDeleteSchedule = async (scheduleId, eventObj = inspectedEvent) => {
    const postId = eventObj?.extendedProps?.post_id;
    await schedulingService.deleteScheduledPost(scheduleId, postId);
    showToast('Post deleted', 'success');
    setInspectedEvent(null);
    await Promise.all([loadCalendarFeed(), fetchAccounts(), fetchHomeSummary()]);
  };

  const handleRetrySchedule = async (scheduleId) => {
    try {
      const res = await schedulingService.retryScheduledPost(scheduleId);
      const results = Array.isArray(res?.results) ? res.results : [];
      const failed = results.filter((r) => r && r.success === false);
      if (failed.length) {
        showToast(failed[0].error || 'Publishing failed again. See the error on the post.', 'error');
      } else {
        showToast('Published! 🎉', 'success');
        setInspectedEvent(null);
      }
    } catch (err) {
      showToast(err?.response?.data?.error || 'Could not retry this post.', 'error');
    }
    await Promise.all([loadCalendarFeed(), fetchAccounts(), fetchHomeSummary()]);
  };

  const fullCalendarEvents = useMemo(() => {
    const postEvents = events.map((ev) => ({
      ...ev,
      end: ev.start ? new Date(new Date(ev.start).getTime() + 30 * 60000).toISOString() : undefined,
      editable: (ev.extendedProps?.status || '').toLowerCase() === 'queued',
      durationEditable: false,
      extendedProps: {
        ...(ev.extendedProps || {}),
        kind: 'post',
      },
    }));

    const slotEvents = showQueueSlots
      ? emptySlots.map((slot) => ({
          id: slot.key,
          title: slot.time_label,
          start: slot.utc_start,
          editable: false,
          startEditable: false,
          extendedProps: {
            kind: 'slot',
            slot,
          },
        }))
      : [];

    // Everything in the same hour becomes ONE tidy card (no overlapping / cascading chips).
    // A post that is alone in its hour stays a normal draggable chip.
    const all = [...postEvents, ...slotEvents].filter((e) => e.start);
    const buckets = new Map();
    all.forEach((e) => {
      const d = new Date(e.start);
      const key = `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}-${d.getHours()}`;
      if (!buckets.has(key)) buckets.set(key, []);
      buckets.get(key).push(e);
    });
    const out = [];
    buckets.forEach((items, key) => {
      if (items.length === 1) {
        out.push(items[0]);
        return;
      }
      items.sort((a, b) => new Date(a.start) - new Date(b.start));
      const hourStart = new Date(items[0].start);
      hourStart.setMinutes(0, 0, 0);
      out.push({
        id: `group-${key}`,
        start: hourStart.toISOString(),
        end: new Date(hourStart.getTime() + 60 * 60000).toISOString(),
        editable: false,
        startEditable: false,
        extendedProps: { kind: 'group', items },
      });
    });
    return out;
  }, [events, emptySlots, showQueueSlots]);

  const handleFullCalendarEventDrop = async (dropInfo) => {
    const fcEv = dropInfo.event;
    const props = fcEv.extendedProps || {};
    if (props.kind !== 'post' || (props.status || '').toLowerCase() !== 'queued') {
      dropInfo.revert();
      showToast('Only queued posts can be rescheduled by dragging.', 'warning');
      return;
    }

    const scheduleId = props.schedule_id || fcEv.id;
    const nextIso = fcEv.start ? fcEv.start.toISOString() : null;
    if (!nextIso) {
      dropInfo.revert();
      return;
    }

    try {
      const res = await schedulingService.updateScheduledPost(scheduleId, {
        post_id: props.post_id,
        schedule_id: scheduleId,
        scheduled_at: nextIso,
        scheduled_time: nextIso,
        timezone: displayTimezone,
      });
      showToast(
        res?.confirmation?.confirmation_message || 'Post rescheduled and ScheduledJob updated',
        'success'
      );
      await Promise.all([loadCalendarFeed(), fetchAccounts()]);
    } catch (err) {
      dropInfo.revert();
      showToast(err?.response?.data?.error || 'Could not reschedule post.', 'error');
    }
  };

  const handleFullCalendarEventClick = (clickInfo) => {
    const fcEv = clickInfo.event;
    const props = fcEv.extendedProps || {};
    if (props.kind === 'group') return; // rows inside the group card handle their own clicks
    if (props.kind === 'slot' && props.slot) {
      const slot = props.slot;
      setQuickSlotTarget({
        accountId: slot.account_id,
        dateKey: slot.date_key,
        timeValue: `${pad2(slot.hour)}:${pad2(slot.minute)}`,
      });
      return;
    }

    const matched = events.find((e) => String(e.id) === String(props.schedule_id || fcEv.id));
    if (matched) {
      setInspectedEvent(matched);
    }
  };

  const handleFullCalendarDateClick = (dateClickInfo) => {
    const clickedDate = dateClickInfo.date;
    const dKey = getDateKeyInTz(clickedDate, displayTimezone);
    const hm = dateClickInfo.allDay
      ? { hour: 13, minute: 0 }
      : getHourMinuteInTz(clickedDate, displayTimezone);
    setQuickSlotTarget({
      accountId:
        selectedChannelId !== 'all' ? Number(selectedChannelId) : uniqueChannels[0]?.id,
      dateKey: dKey,
      timeValue: `${pad2(hm.hour)}:${pad2(hm.minute)}`,
    });
  };

  const statusTone = (status) => {
    const st = String(status || '').toLowerCase();
    if (st === 'failed') return { row: 'bg-rose-50 border-rose-300 text-rose-800', dot: 'bg-rose-500', label: 'Failed' };
    if (st === 'published' || st === 'completed') return { row: 'bg-emerald-50 border-emerald-300 text-emerald-800', dot: 'bg-emerald-500', label: 'Published' };
    return { row: 'bg-surface-container border-primary/25 text-on-surface', dot: 'bg-primary', label: 'Queued' };
  };

  const openCalendarItem = (item) => {
    const props = item.extendedProps || {};
    if (props.kind === 'slot' && props.slot) {
      const slot = props.slot;
      setQuickSlotTarget({
        accountId: slot.account_id,
        dateKey: slot.date_key,
        timeValue: `${pad2(slot.hour)}:${pad2(slot.minute)}`,
      });
      return;
    }
    const matched = events.find((e) => String(e.id) === String(props.schedule_id || item.id));
    if (matched) setInspectedEvent(matched);
  };

  const renderFullCalendarEvent = (arg) => {
    const props = arg.event.extendedProps || {};
    if (props.kind === 'group') {
      const rank = (i) => ({ failed: 0, queued: 1 }[String(i.extendedProps?.status || '').toLowerCase()] ?? 2);
      const posts = props.items
        .filter((i) => i.extendedProps?.kind === 'post')
        .sort((a, b) => rank(a) - rank(b) || new Date(a.start) - new Date(b.start));
      const slots = props.items.filter((i) => i.extendedProps?.kind === 'slot');
      const failedN = posts.filter((i) => String(i.extendedProps?.status || '').toLowerCase() === 'failed').length;
      return (
        <div className="w-full h-full overflow-y-auto rounded-lg bg-surface-container-lowest border border-outline-variant/50 p-1 space-y-0.5 cursor-default">
          {posts.length > 0 && (
            <div className="flex items-center justify-between px-1 text-[9.5px] font-bold text-on-surface-variant">
              <span>{posts.length} post{posts.length > 1 ? 's' : ''}</span>
              {failedN > 0 && <span className="text-rose-600">{failedN} failed</span>}
            </div>
          )}
          <div className={posts.length > 2 ? 'grid grid-cols-2 gap-0.5' : 'space-y-0.5'}>
          {posts.map((it) => {
            const t = statusTone(it.extendedProps?.status);
            return (
              <button
                key={it.id}
                type="button"
                title={`${it.title || 'Post'} · ${t.label}`}
                onClick={(e) => { e.stopPropagation(); openCalendarItem(it); }}
                className={`w-full flex items-center gap-1 px-1 py-0.5 rounded-md border text-left cursor-pointer hover:brightness-95 ${t.row}`}
              >
                <ChannelBrandIcon platform={it.extendedProps?.platform || 'instagram'} size={12} rounded="rounded" />
                <span className="text-[9.5px] font-bold tabular-nums truncate">{formatTimeInTz(it.start, displayTimezone).replace(' AM', 'a').replace(' PM', 'p')}</span>
                <span className={`ml-auto w-1.5 h-1.5 rounded-full flex-shrink-0 ${t.dot}`} />
              </button>
            );
          })}
          </div>
          {slots.length > 0 && (
            <div className="flex flex-wrap items-center gap-0.5 pt-0.5">
              {slots.map((it) => (
                <button
                  key={it.id}
                  type="button"
                  title={`Empty ${it.extendedProps.slot.username} slot at ${it.extendedProps.slot.time_label} — click to schedule`}
                  onClick={(e) => { e.stopPropagation(); openCalendarItem(it); }}
                  className="flex items-center gap-0.5 px-1 py-0.5 rounded-md border border-dashed border-outline-variant/75 hover:border-primary bg-surface-container-low/70 cursor-pointer"
                >
                  <ChannelBrandIcon platform={it.extendedProps.slot.platform} size={11} rounded="rounded" />
                  <span className="material-symbols-outlined text-[11px] text-primary">add</span>
                </button>
              ))}
              <span className="text-[9px] text-on-surface-variant ml-0.5">{slots[0].extendedProps.slot.time_label}</span>
            </div>
          )}
        </div>
      );
    }
    if (props.kind === 'slot' && props.slot) {
      const slot = props.slot;
      return (
        <div
          title={`Click to schedule into ${slot.username} (${slot.time_label}) queue slot`}
          className="w-full px-2 py-1 rounded-lg border border-dashed border-outline-variant/75 hover:border-primary bg-surface-container-low/80 hover:bg-primary/8 text-left flex items-center justify-between gap-1.5 cursor-pointer"
        >
          <span className="flex items-center gap-1.5 min-w-0">
            <ChannelBrandIcon platform={slot.platform} size={14} rounded="rounded" />
            <span className="text-[10px] font-semibold text-on-surface-variant truncate">
              {slot.time_label}
            </span>
          </span>
          <span className="material-symbols-outlined text-[13px] text-primary">add</span>
        </div>
      );
    }

    const chipEvent = events.find((e) => String(e.id) === String(props.schedule_id || arg.event.id));
    const st = String(props.status || '').toLowerCase();
    const tone =
      st === 'failed'
        ? 'bg-rose-50 border-rose-300 hover:border-rose-500'
        : st === 'published' || st === 'completed'
          ? 'bg-emerald-50 border-emerald-300 hover:border-emerald-500'
          : 'bg-surface-container border-primary/25 hover:border-primary';
    return (
      <div className={`group/chip relative w-full h-full overflow-hidden text-left px-2 py-1 rounded-lg border shadow-2xs transition-all cursor-pointer flex items-center gap-1.5 ${tone}`}>
        <button
          type="button"
          title="Delete post"
          aria-label="Delete post"
          onClick={(e) => {
            e.stopPropagation();
            confirmAndDelete(chipEvent);
          }}
          className="absolute -top-1.5 -right-1.5 hidden group-hover/chip:flex w-4 h-4 rounded-full bg-error text-white items-center justify-center shadow cursor-pointer z-10"
        >
          <span className="material-symbols-outlined text-[12px]">close</span>
        </button>
        <ChannelBrandIcon platform={props.platform || 'instagram'} size={15} rounded="rounded" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-1">
            <span className="text-[10px] font-bold text-on-surface truncate">
              {arg.event.start ? formatTimeInTz(arg.event.start, displayTimezone) : ''}
            </span>
            <span
              className="w-1.5 h-1.5 rounded-full flex-shrink-0"
              style={{ backgroundColor: props.color || '#0B7A4B' }}
            />
          </div>
          <p className={`text-[10px] truncate ${st === 'failed' ? 'text-rose-700 font-semibold' : 'text-on-surface-variant'}`}>
            {st === 'failed' ? 'Failed · tap to retry' : arg.event.title}
          </p>
        </div>
      </div>
    );
  };

  const selectedChannelObj = uniqueChannels.find((c) => String(c.id) === String(selectedChannelId));
  const queuedCount = events.filter((e) => (e.extendedProps?.status || '').toLowerCase() === 'queued').length;

  return (
    <div className="flex flex-col w-full space-y-4">
      {/* 1. Buffer-Style Publish Top Bar: Title Left | List/Calendar Toggle + New Post Right */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-2xl sm:text-[28px] font-bold tracking-tight text-on-surface">Publish</h1>
          <div className="mt-1 flex items-center gap-2 flex-wrap text-sm text-on-surface-variant">
            <span>Plan, reschedule and track every post across your channels</span>
            <span className="px-2 py-0.5 rounded-full bg-primary/10 text-primary text-xs font-semibold">
              {queuedCount} queued
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2.5 flex-wrap">
          {/* List | Calendar | Time Slots Segmented Switcher */}
          <div
            role="tablist"
            aria-label="Publish workspace view switcher"
            className="inline-flex items-center p-1 rounded-xl bg-surface-container-low border border-outline-variant/35"
          >
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'list'}
              onClick={() => switchViewMode('list')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                viewMode === 'list'
                  ? 'bg-primary-container text-on-primary-container shadow-xs'
                  : 'text-on-surface-variant hover:text-on-surface'
              }`}
            >
              <span className="material-symbols-outlined text-[16px]">format_list_bulleted</span>
              <span>List</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'calendar'}
              onClick={() => switchViewMode('calendar')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                viewMode === 'calendar'
                  ? 'bg-primary-container text-on-primary-container shadow-xs'
                  : 'text-on-surface-variant hover:text-on-surface'
              }`}
            >
              <span className="material-symbols-outlined text-[16px]">calendar_view_week</span>
              <span>Calendar</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'slots'}
              onClick={() => switchViewMode('slots')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                viewMode === 'slots'
                  ? 'bg-primary-container text-on-primary-container shadow-xs'
                  : 'text-on-surface-variant hover:text-on-surface'
              }`}
            >
              <span className="material-symbols-outlined text-[16px]">tune</span>
              <span>Time Slots</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => openCreatePostModal()}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary-container hover:bg-primary text-on-primary-container text-xs font-bold shadow-xs transition-colors cursor-pointer"
          >
            <span className="material-symbols-outlined text-[17px]">add</span>
            <span>New Post</span>
          </button>
        </div>
      </div>

      {viewMode === 'slots' ? (
        <SchedulePost embedded />
      ) : (
        <>
          {/* 2. Buffer Date Navigation & Filter Toolbar */}
          <div
            ref={toolbarRef}
            className="flex flex-wrap items-center justify-between gap-3 bg-surface-container-lowest px-3.5 py-2.5 rounded-2xl border border-outline-variant/35 shadow-xs relative z-30"
          >
        {/* Left Navigation: < > Month Today Week/Month */}
        <div className="flex items-center gap-2 flex-wrap">
          <div className="inline-flex items-center gap-0.5">
            <button
              type="button"
              onClick={() => handleStepDate(-1)}
              aria-label="Previous period"
              className="p-1.5 rounded-lg hover:bg-surface-container text-on-surface-variant hover:text-on-surface cursor-pointer"
            >
              <span className="material-symbols-outlined text-[19px]">chevron_left</span>
            </button>
            <button
              type="button"
              onClick={() => handleStepDate(1)}
              aria-label="Next period"
              className="p-1.5 rounded-lg hover:bg-surface-container text-on-surface-variant hover:text-on-surface cursor-pointer"
            >
              <span className="material-symbols-outlined text-[19px]">chevron_right</span>
            </button>
          </div>

          <h2 className="text-base font-bold text-on-surface tracking-tight min-w-[130px]">
            {formatMonthHeading(anchorDateKey)}
          </h2>

          <button
            type="button"
            onClick={() => setAnchorDateKey(todayKey)}
            className={`px-3 py-1.5 rounded-lg border text-xs font-semibold transition-colors cursor-pointer ${
              anchorDateKey === todayKey
                ? 'bg-surface-container border-outline-variant/60 text-on-surface'
                : 'border-outline-variant/40 hover:bg-surface-container text-on-surface-variant'
            }`}
          >
            Today
          </button>

          {viewMode === 'calendar' && (
            <div className="relative">
              <button
                type="button"
                onClick={() => setOpenDropdown((p) => (p === 'granularity' ? null : 'granularity'))}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg hover:bg-surface-container text-xs font-semibold text-on-surface cursor-pointer"
              >
                <span className="capitalize">{granularity}</span>
                <span className="material-symbols-outlined text-[16px]">expand_more</span>
              </button>
              {openDropdown === 'granularity' && (
                <div className="absolute left-0 top-full mt-1 w-32 rounded-xl bg-surface-container-lowest border border-outline-variant/40 shadow-xl p-1 z-50">
                  {['week', 'month'].map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => {
                        setGranularity(mode);
                        setOpenDropdown(null);
                      }}
                      className={`w-full text-left px-3 py-1.5 rounded-lg text-xs font-semibold capitalize cursor-pointer ${
                        granularity === mode
                          ? 'bg-primary/10 text-primary'
                          : 'text-on-surface hover:bg-surface-container'
                      }`}
                    >
                      {mode}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Right Toolbar Filters: Channels | All Posts | Tags | No Date | Timezone | More */}
        <div className="flex items-center gap-1.5 flex-wrap">
          {/* Channels Dropdown */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setOpenDropdown((p) => (p === 'channels' ? null : 'channels'))}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                selectedChannelId !== 'all'
                  ? 'bg-primary/10 text-primary'
                  : 'text-on-surface hover:bg-surface-container'
              }`}
            >
              {selectedChannelObj ? (
                <ChannelBrandIcon platform={selectedChannelObj.platform} size={14} rounded="rounded" />
              ) : (
                <span className="material-symbols-outlined text-[16px] text-on-surface-variant">grid_view</span>
              )}
              <span>
                {selectedChannelObj
                  ? (selectedChannelObj.username || selectedChannelObj.name).replace(/^@/, '')
                  : 'Channels'}
              </span>
              <span className="material-symbols-outlined text-[15px]">expand_more</span>
            </button>

            {openDropdown === 'channels' && (
              <div className="absolute right-0 top-full mt-1.5 w-60 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-1.5 z-50 space-y-0.5">
                <button
                  type="button"
                  onClick={() => {
                    setSelectedChannelId('all');
                    setOpenDropdown(null);
                  }}
                  className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-xs font-semibold cursor-pointer ${
                    selectedChannelId === 'all'
                      ? 'bg-primary/10 text-primary'
                      : 'text-on-surface hover:bg-surface-container'
                  }`}
                >
                  <span>All Channels ({uniqueChannels.length})</span>
                  {selectedChannelId === 'all' && (
                    <span className="material-symbols-outlined text-[15px]">check</span>
                  )}
                </button>
                {uniqueChannels.map((acc) => (
                  <button
                    key={acc.id}
                    type="button"
                    onClick={() => {
                      setSelectedChannelId(acc.id);
                      setOpenDropdown(null);
                    }}
                    className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-xs font-semibold cursor-pointer ${
                      String(selectedChannelId) === String(acc.id)
                        ? 'bg-primary/10 text-primary'
                        : 'text-on-surface hover:bg-surface-container'
                    }`}
                  >
                    <span className="flex items-center gap-2 min-w-0">
                      <ChannelBrandIcon platform={acc.platform} size={16} rounded="rounded" />
                      <span className="truncate">{(acc.username || acc.name).replace(/^@/, '')}</span>
                    </span>
                    {String(selectedChannelId) === String(acc.id) && (
                      <span className="material-symbols-outlined text-[15px]">check</span>
                    )}
                  </button>
                ))}
                <div className="pt-1 border-t border-outline-variant/25">
                  <button
                    type="button"
                    onClick={() => {
                      setOpenDropdown(null);
                      openConnectChannelModal(null);
                    }}
                    className="w-full flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-bold text-primary hover:bg-primary/10 cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[15px]">add_circle</span>
                    <span>Connect a New Channel</span>
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* All Posts Status Filter */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setOpenDropdown((p) => (p === 'posts' ? null : 'posts'))}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                statusFilter !== 'all'
                  ? 'bg-primary/10 text-primary'
                  : 'text-on-surface hover:bg-surface-container'
              }`}
            >
              <span className="material-symbols-outlined text-[16px] text-on-surface-variant">layers</span>
              <span>
                {statusFilter === 'all'
                  ? 'All Posts'
                  : statusFilter === 'queued'
                  ? 'Queued'
                  : statusFilter === 'published'
                  ? 'Sent'
                  : statusFilter === 'reminders'
                  ? 'Reminders'
                  : 'Drafts'}
              </span>
              <span className="material-symbols-outlined text-[15px]">expand_more</span>
            </button>

            {openDropdown === 'posts' && (
              <div className="absolute right-0 top-full mt-1.5 w-44 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-1.5 z-50 space-y-0.5">
                {[
                  { id: 'all', label: 'All Posts' },
                  { id: 'queued', label: 'Queued / Scheduled' },
                  { id: 'published', label: 'Sent / Published' },
                  { id: 'reminders', label: 'Reminders' },
                  { id: 'draft', label: 'No Date Drafts' },
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => {
                      setStatusFilter(opt.id);
                      if (opt.id === 'draft') setNoDateOpen(true);
                      setOpenDropdown(null);
                    }}
                    className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                      statusFilter === opt.id
                        ? 'bg-primary/10 text-primary'
                        : 'text-on-surface hover:bg-surface-container'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Tags Filter */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setOpenDropdown((p) => (p === 'tags' ? null : 'tags'))}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                tagFilter ? 'bg-primary/10 text-primary' : 'text-on-surface hover:bg-surface-container'
              }`}
            >
              <span className="material-symbols-outlined text-[16px] text-on-surface-variant">sell</span>
              <span>{tagFilter || 'Tags'}</span>
              <span className="material-symbols-outlined text-[15px]">expand_more</span>
            </button>

            {openDropdown === 'tags' && (
              <div className="absolute right-0 top-full mt-1.5 w-48 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-1.5 z-50 space-y-0.5">
                <button
                  type="button"
                  onClick={() => {
                    setTagFilter('');
                    setOpenDropdown(null);
                  }}
                  className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                    !tagFilter ? 'bg-primary/10 text-primary' : 'text-on-surface hover:bg-surface-container'
                  }`}
                >
                  All Tags
                </button>
                {availableTags.length === 0 ? (
                  <p className="px-2.5 py-1.5 text-[11px] text-on-surface-variant">No tags added yet</p>
                ) : (
                  availableTags.map((t) => (
                    <button
                      key={t}
                      type="button"
                      onClick={() => {
                        setTagFilter(t);
                        setOpenDropdown(null);
                      }}
                      className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-semibold truncate cursor-pointer ${
                        tagFilter === t
                          ? 'bg-primary/10 text-primary'
                          : 'text-on-surface hover:bg-surface-container'
                      }`}
                    >
                      {t}
                    </button>
                  ))
                )}
              </div>
            )}
          </div>

          {/* No Date Drafts Drawer Button */}
          <button
            type="button"
            onClick={() => setNoDateOpen((prev) => !prev)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
              noDateOpen ? 'bg-primary/12 text-primary' : 'text-on-surface hover:bg-surface-container'
            }`}
          >
            <span className="material-symbols-outlined text-[16px] text-on-surface-variant">event_busy</span>
            <span>No Date</span>
            {noDatePosts.length > 0 && (
              <span className="px-1.5 py-0.2 rounded-full bg-surface-container-high text-[10px] font-bold text-on-surface">
                {noDatePosts.length}
              </span>
            )}
          </button>

          {/* Timezone Selector */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setOpenDropdown((p) => (p === 'tz' ? null : 'tz'))}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold text-on-surface hover:bg-surface-container cursor-pointer"
            >
              <span className="material-symbols-outlined text-[16px] text-on-surface-variant">public</span>
              <span>{getTimezoneCityLabel(displayTimezone)}</span>
              <span className="material-symbols-outlined text-[15px]">expand_more</span>
            </button>

            {openDropdown === 'tz' && (
              <div className="absolute right-0 top-full mt-1.5 w-52 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-1.5 z-50 space-y-0.5">
                {TIMEZONE_CHOICES.map((tz) => (
                  <button
                    key={tz.id}
                    type="button"
                    onClick={() => {
                      setDisplayTimezone(tz.id);
                      setOpenDropdown(null);
                    }}
                    className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                      displayTimezone === tz.id
                        ? 'bg-primary/10 text-primary'
                        : 'text-on-surface hover:bg-surface-container'
                    }`}
                  >
                    {tz.label}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* More Settings Menu */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setOpenDropdown((p) => (p === 'more' ? null : 'more'))}
              aria-label="Calendar options"
              className="p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container cursor-pointer"
            >
              <span className="material-symbols-outlined text-[18px]">more_vert</span>
            </button>

            {openDropdown === 'more' && (
              <div className="absolute right-0 top-full mt-1.5 w-56 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-xl p-1.5 z-50 space-y-1">
                <button
                  type="button"
                  onClick={() => {
                    setShowQueueSlots((prev) => !prev);
                    setOpenDropdown(null);
                  }}
                  className="w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-xs font-semibold text-on-surface hover:bg-surface-container cursor-pointer"
                >
                  <span>Show Queue Time Slots</span>
                  <span className="material-symbols-outlined text-[16px] text-primary">
                    {showQueueSlots ? 'check_box' : 'check_box_outline_blank'}
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => switchViewMode('slots')}
                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs font-semibold text-on-surface hover:bg-surface-container cursor-pointer"
                >
                  <span className="material-symbols-outlined text-[16px] text-primary">schedule</span>
                  <span>Edit Weekly Time Slots</span>
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Unscheduled No-Date Drafts Drawer */}
      <NoDateDraftsDrawer
        isOpen={noDateOpen}
        drafts={noDatePosts}
        onClose={() => setNoDateOpen(false)}
        onPickDraft={(draft) =>
          setQuickSlotTarget({
            dateKey: todayKey,
            timeValue: '13:00',
            accountId: selectedChannelId !== 'all' ? Number(selectedChannelId) : uniqueChannels[0]?.id,
            draft,
          })
        }
      />

      {/* 3. Main Workspace: CALENDAR (Week / Month) OR CHRONOLOGICAL LIST */}
      {isLoading && events.length === 0 ? (
        <div className="p-12 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 text-center text-sm text-on-surface-variant min-h-[500px] flex flex-col items-center justify-center gap-2">
          <span className="material-symbols-outlined text-[28px] text-primary animate-spin">progress_activity</span>
          <span>Loading schedule timeline...</span>
        </div>
      ) : viewMode === 'calendar' ? (
        /* FULLCALENDAR VIEW reading /api/posts/calendar/ with drag-drop PATCH rescheduling */
        <div className="rounded-2xl bg-surface-container-lowest border border-outline-variant/40 shadow-sm overflow-hidden p-3 socialsync-fc-wrapper">
          <FullCalendar
            ref={fullCalendarRef}
            plugins={[timeGridPlugin, dayGridPlugin, interactionPlugin]}
            initialView={granularity === 'month' ? 'dayGridMonth' : 'timeGridWeek'}
            initialDate={anchorDateKey}
            headerToolbar={false}
            allDaySlot={false}
            editable
            eventDurationEditable={false}
            eventStartEditable
            selectable={false}
            dayMaxEvents={3}
            eventMinHeight={30}
            height="640px"
            scrollTime="09:00:00"
            slotDuration="01:00:00"
            events={fullCalendarEvents}
            eventAllow={(_, draggedEvent) =>
              draggedEvent?.extendedProps?.kind === 'post' &&
              (draggedEvent?.extendedProps?.status || '').toLowerCase() === 'queued'
            }
            eventContent={renderFullCalendarEvent}
            eventDrop={handleFullCalendarEventDrop}
            eventClick={handleFullCalendarEventClick}
            dateClick={handleFullCalendarDateClick}
          />
        </div>
      ) : (
        /* BUFFER CHRONOLOGICAL LIST VIEW (Matches publish.buffer.com/schedule?tab=queue) */
        <div className="space-y-4">
          {weekDays.every((d) => d.dateKey !== todayKey && !((itemsByDay[d.dateKey]?.posts.length || 0) + (itemsByDay[d.dateKey]?.slots.length || 0))) && (
            <div className="rounded-2xl bg-surface-container-lowest border border-outline-variant/35 px-4 py-10 text-center">
              <span className="material-symbols-outlined text-[28px] text-on-surface-variant">event_available</span>
              <p className="mt-1 text-sm font-semibold text-on-surface">Nothing scheduled this week</p>
              <p className="text-xs text-on-surface-variant">Use the arrows to see other weeks, or create a new post.</p>
            </div>
          )}
          {weekDays.filter((d) => d.dateKey === todayKey || (itemsByDay[d.dateKey]?.posts.length || 0) + (itemsByDay[d.dateKey]?.slots.length || 0) > 0).map((day) => {
            const bucket = itemsByDay[day.dateKey] || { posts: [], slots: [] };
            const isToday = day.dateKey === todayKey;
            const combinedItems = [
              ...bucket.posts.map((ev) => ({ kind: 'post', sortKey: ev.start, ev })),
              ...bucket.slots.map((slot) => ({ kind: 'slot', sortKey: slot.utc_start, slot })),
            ].sort((a, b) => new Date(a.sortKey) - new Date(b.sortKey));

            return (
              <div
                key={day.dateKey}
                className={`rounded-2xl bg-surface-container-lowest border shadow-2xs overflow-hidden ${
                  isToday ? 'border-primary/45' : 'border-outline-variant/35'
                }`}
              >
                <div
                  className={`px-4 py-2.5 border-b border-outline-variant/20 flex items-center justify-between ${
                    isToday ? 'bg-primary/6' : 'bg-surface-container-low/50'
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <span className={`text-sm font-bold ${isToday ? 'text-primary' : 'text-on-surface'}`}>
                      {isToday ? `Today · ${day.weekdayLabel} ${day.dayNum}` : `${day.weekdayLabel} ${day.dayNum}`}
                    </span>
                    <span className="text-xs text-on-surface-variant">{day.dateKey}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      setQuickSlotTarget({
                        accountId:
                          selectedChannelId !== 'all'
                            ? Number(selectedChannelId)
                            : uniqueChannels[0]?.id,
                        dateKey: day.dateKey,
                        timeValue: '13:00',
                      })
                    }
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold text-primary hover:bg-primary/10 cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[15px]">add</span>
                    <span>Add Post</span>
                  </button>
                </div>

                {combinedItems.length === 0 ? (
                  <div className="px-4 py-4 text-xs text-on-surface-variant flex items-center justify-between">
                    <span>No posts or active queue slots on this day.</span>
                  </div>
                ) : (
                  <div className="divide-y divide-outline-variant/20">
                    {combinedItems.map((entry) => {
                      if (entry.kind === 'post') {
                        const ev = entry.ev;
                        const props = ev.extendedProps || {};
                        const isQueued = (props.status || '').toLowerCase() === 'queued';
                        return (
                          <div
                            key={`p_${ev.id}`}
                            className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-surface-container-low/40 transition-colors"
                          >
                            <div className="flex items-start gap-3.5 min-w-0">
                              <span className="text-xs font-bold text-on-surface min-w-[68px] pt-1">
                                {formatTimeInTz(ev.start, displayTimezone)}
                              </span>
                              <AccountAvatars accounts={scheduledAccounts(props)} size={28} />
                              <div className="min-w-0">
                                <div className="flex items-center gap-2 flex-wrap">
                                  <span className="text-xs font-bold text-on-surface">
                                    {scheduledAccounts(props).map(accountLabel).join(' · ') || props.platform}
                                  </span>
                                  <span className="px-2 py-0.5 rounded-full bg-primary/12 text-primary text-[10px] font-bold uppercase">
                                    {props.status}
                                  </span>
                                  {props.location && (
                                    <span className="px-1.5 py-0.5 rounded bg-surface-container text-on-surface-variant text-[10px] font-semibold">
                                      {props.location}
                                    </span>
                                  )}
                                </div>
                                <p className="text-sm font-semibold text-on-surface mt-0.5 truncate">
                                  {ev.title}
                                </p>
                                {props.caption && (
                                  <p className="text-xs text-on-surface-variant line-clamp-1">
                                    {props.caption}
                                  </p>
                                )}
                              </div>
                            </div>

                            <div className="flex items-center gap-2 self-end sm:self-center flex-shrink-0">
                              {isQueued && (
                                <button
                                  type="button"
                                  onClick={() => handleShareNow(ev.id, ev)}
                                  className="px-3 py-1.5 rounded-lg bg-primary/10 hover:bg-primary/20 text-primary text-xs font-bold cursor-pointer"
                                >
                                  Share Now
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => setInspectedEvent(ev)}
                                className="px-3 py-1.5 rounded-lg border border-outline-variant/45 hover:bg-surface-container text-xs font-semibold text-on-surface cursor-pointer"
                              >
                                Details
                              </button>
                              <button
                                type="button"
                                onClick={() => confirmAndDelete(ev)}
                                title="Delete post"
                                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-error/30 text-error hover:bg-error-container/30 text-xs font-semibold cursor-pointer"
                              >
                                <span className="material-symbols-outlined text-[15px]">delete</span>
                                Delete
                              </button>
                            </div>
                          </div>
                        );
                      }

                      const { slot } = entry;
                      return (
                        <div
                          key={slot.key}
                          className="px-4 py-3 flex items-center justify-between gap-3 bg-surface-container-low/25"
                        >
                          <div className="flex items-center gap-3.5 min-w-0">
                            <span className="text-xs font-semibold text-on-surface-variant min-w-[68px]">
                              {slot.time_label}
                            </span>
                            <ChannelBrandIcon platform={slot.platform} size={24} rounded="rounded-lg" />
                            <span className="text-xs text-on-surface-variant truncate">
                              Open queue slot for <strong className="text-on-surface">{slot.username}</strong>
                            </span>
                          </div>
                          <button
                            type="button"
                            onClick={() =>
                              setQuickSlotTarget({
                                accountId: slot.account_id,
                                dateKey: slot.date_key,
                                timeValue: `${pad2(slot.hour)}:${pad2(slot.minute)}`,
                              })
                            }
                            className="px-3 py-1.5 rounded-lg border border-dashed border-outline-variant/75 hover:border-primary hover:text-primary text-xs font-semibold text-on-surface-variant transition-colors cursor-pointer"
                          >
                            + Schedule Post
                          </button>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
        </>
      )}

      {/* Quick Schedule Modal (Triggered from any dotted slot, empty hour, or No Date Draft) */}
      <QuickSlotScheduleModal
        key={
          quickSlotTarget
            ? `${quickSlotTarget.dateKey}_${quickSlotTarget.timeValue}_${quickSlotTarget.accountId}_${quickSlotTarget.draft?.id || ''}`
            : 'closed'
        }
        slotTarget={quickSlotTarget}
        channels={uniqueChannels}
        noDateDrafts={noDatePosts}
        displayTimezone={displayTimezone}
        onClose={() => setQuickSlotTarget(null)}
        onScheduleSubmit={handleScheduleToSlot}
      />

      {/* Scheduled Post Details / Reschedule / Share Now / Move to Draft Modal */}
      {inspectedEvent && (
        <CalendarEventInspectorModal
          key={inspectedEvent.id}
          event={inspectedEvent}
          initialDateKey={getDateKeyInTz(inspectedEvent.start, displayTimezone)}
          initialTimeValue={(() => {
            const hm = getHourMinuteInTz(inspectedEvent.start, displayTimezone);
            return `${pad2(hm.hour)}:${pad2(hm.minute)}`;
          })()}
          displayTimezone={displayTimezone}
          onClose={() => setInspectedEvent(null)}
          onReschedule={handleReschedule}
          onShareNow={handleShareNow}
          onMoveToDraft={handleMoveToDraft}
          onDelete={handleDeleteSchedule}
          onRetry={handleRetrySchedule}
        />
      )}
    </div>
  );
}
