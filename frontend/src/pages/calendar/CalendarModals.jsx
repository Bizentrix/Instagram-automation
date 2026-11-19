import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ChannelBrandIcon, getChannelConfig } from '../../config/channelsConfig';
import AccountAvatars from '../../components/common/AccountAvatars';
import { accountLabel, scheduledAccounts } from '../../config/accountLabel';

function formatStatusLabel(status) {
  const s = (status || '').toLowerCase();
  if (s === 'completed' || s === 'published') return { label: 'Published', cls: 'bg-emerald-100 text-emerald-800' };
  if (s === 'reminder_sent') return { label: 'Reminder Sent', cls: 'bg-amber-100 text-amber-800' };
  if (s === 'failed') return { label: 'Failed', cls: 'bg-error-container text-on-error-container' };
  if (s === 'draft') return { label: 'Draft (No Date)', cls: 'bg-surface-container-high text-on-surface-variant' };
  return { label: 'Queued', cls: 'bg-primary/12 text-primary' };
}

export function QuickSlotScheduleModal({
  slotTarget,
  channels,
  noDateDrafts,
  displayTimezone,
  onClose,
  onScheduleSubmit,
}) {
  const navigate = useNavigate();
  const defaultAccountId = slotTarget?.accountId || channels[0]?.id || '';
  const [accountId, setAccountId] = useState(defaultAccountId);
  const [selectedDraftId, setSelectedDraftId] = useState(slotTarget?.draft?.id || '');
  const [title, setTitle] = useState(slotTarget?.draft?.title || '');
  const [caption, setCaption] = useState(slotTarget?.draft?.caption_text || '');
  const [tag, setTag] = useState(slotTarget?.draft?.location || '');
  const [dateStr, setDateStr] = useState(slotTarget?.dateKey || new Date().toISOString().split('T')[0]);
  const [timeStr, setTimeStr] = useState(slotTarget?.timeValue || '13:00');
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  if (!slotTarget) return null;

  const handleDraftSelect = (draftId) => {
    setSelectedDraftId(draftId);
    if (!draftId) return;
    const found = noDateDrafts.find((d) => String(d.id) === String(draftId));
    if (found) {
      setTitle(found.title || '');
      setCaption(found.caption_text || '');
      setTag(found.location || '');
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!accountId) {
      setErrorMsg('Select or connect at least one social channel.');
      return;
    }
    if (!caption.trim() && !title.trim()) {
      setErrorMsg('Write a caption or title before scheduling.');
      return;
    }

    setErrorMsg('');
    setSubmitting(true);
    try {
      await onScheduleSubmit({
        post_id: selectedDraftId ? Number(selectedDraftId) : undefined,
        title: title.trim() || caption.trim().slice(0, 60),
        caption: caption.trim() || title.trim(),
        location: tag.trim(),
        account_ids: [Number(accountId)],
        dispatch_type: 'custom',
        scheduled_time: `${dateStr}T${timeStr}:00`,
        timezone: displayTimezone,
      });
      onClose();
    } catch (err) {
      setErrorMsg(err.response?.data?.error || 'Could not schedule post.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleOpenFullComposer = () => {
    onClose();
    navigate('/create-post', {
      state: {
        prefillAccountId: accountId ? Number(accountId) : undefined,
        prefillDate: dateStr,
        prefillTime: timeStr,
        ideaCaption: caption.trim() || title.trim() || undefined,
        ideaLocation: tag.trim() || undefined,
      },
    });
  };

  return (
    <div
      className="fixed inset-0 z-[90] bg-black/55 backdrop-blur-xs flex items-center justify-center p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-lg rounded-2xl bg-surface-container-lowest border border-outline-variant/45 shadow-2xl overflow-hidden">
        <div className="px-6 py-4 border-b border-outline-variant/25 flex items-center justify-between bg-surface-container-low/50">
          <div>
            <h2 className="text-base font-bold text-on-surface">Schedule to Calendar Slot</h2>
            <p className="text-xs text-on-surface-variant">
              {dateStr} at {timeStr} ({displayTimezone})
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Schedule Modal"
            className="p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high cursor-pointer"
          >
            <span className="material-symbols-outlined text-[20px]">close</span>
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4 max-h-[82vh] overflow-y-auto">
          {errorMsg && (
            <div className="px-3.5 py-2.5 rounded-xl bg-error-container/60 text-on-error-container text-xs font-medium">
              {errorMsg}
            </div>
          )}

          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-on-surface">Channel</label>
            {channels.length === 0 ? (
              <p className="text-xs text-on-surface-variant">No connected channels yet.</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {channels.map((acc) => {
                  const selected = String(accountId) === String(acc.id);
                  return (
                    <button
                      key={acc.id}
                      type="button"
                      onClick={() => setAccountId(acc.id)}
                      className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-xl border text-xs font-semibold transition-colors cursor-pointer ${
                        selected
                          ? 'bg-primary/12 border-primary text-primary'
                          : 'bg-surface border-outline-variant/45 text-on-surface hover:border-outline'
                      }`}
                    >
                      <ChannelBrandIcon platform={acc.platform} size={16} rounded="rounded" />
                      <span>{(acc.username || acc.name || '').replace(/^@/, '')}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-on-surface">Date</label>
              <input
                type="date"
                value={dateStr}
                onChange={(e) => setDateStr(e.target.value)}
                required
                className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/50 text-sm text-on-surface focus:outline-none focus:border-primary"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-on-surface">Time</label>
              <input
                type="time"
                value={timeStr}
                onChange={(e) => setTimeStr(e.target.value)}
                required
                className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/50 text-sm text-on-surface focus:outline-none focus:border-primary"
              />
            </div>
          </div>

          {noDateDrafts.length > 0 && (
            <div className="space-y-1">
              <label className="text-xs font-semibold text-on-surface">
                Schedule an Unscheduled Draft (optional)
              </label>
              <select
                value={selectedDraftId}
                onChange={(e) => handleDraftSelect(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/50 text-xs text-on-surface focus:outline-none focus:border-primary"
              >
                <option value="">Create a fresh post below</option>
                {noDateDrafts.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.title} ({d.post_type})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-on-surface">Title / Hook</label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Quick headline..."
                className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/50 text-sm text-on-surface focus:outline-none focus:border-primary"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-on-surface">Tag (optional)</label>
              <input
                type="text"
                value={tag}
                onChange={(e) => setTag(e.target.value)}
                placeholder="e.g. Launch, Campaign"
                className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/50 text-sm text-on-surface focus:outline-none focus:border-primary"
              />
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-xs font-semibold text-on-surface">Caption</label>
            <textarea
              rows={3}
              value={caption}
              onChange={(e) => setCaption(e.target.value)}
              placeholder="Write your post caption..."
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/50 text-sm text-on-surface focus:outline-none focus:border-primary resize-none"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-outline-variant/25">
            <button
              type="button"
              onClick={handleOpenFullComposer}
              className="text-xs font-semibold text-primary hover:underline flex items-center gap-1 cursor-pointer"
            >
              <span>Open Full Composer</span>
              <span className="material-symbols-outlined text-[15px]">arrow_forward</span>
            </button>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="px-3.5 py-2 rounded-xl border border-outline-variant/50 text-xs font-semibold text-on-surface hover:bg-surface-container cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="px-4 py-2 rounded-xl bg-primary-container hover:bg-primary text-on-primary-container text-xs font-bold shadow-xs cursor-pointer disabled:opacity-50"
              >
                {submitting ? 'Scheduling...' : 'Schedule Post'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}

export function CalendarEventInspectorModal({
  event,
  initialDateKey,
  initialTimeValue,
  displayTimezone,
  onClose,
  onReschedule,
  onShareNow,
  onMoveToDraft,
  onDelete,
  onRetry,
}) {
  const [dateStr, setDateStr] = useState(initialDateKey);
  const [timeStr, setTimeStr] = useState(initialTimeValue);
  const [busyAction, setBusyAction] = useState('');

  if (!event) return null;
  const props = event.extendedProps || {};
  const badge = formatStatusLabel(props.status);
  const isQueued = (props.status || '').toLowerCase() === 'queued';
  const cfg = getChannelConfig(props.platform);

  const runAction = async (name, fn) => {
    setBusyAction(name);
    try {
      await fn();
    } finally {
      setBusyAction('');
    }
  };

  return (
    <div
      className="fixed inset-0 z-[90] bg-black/55 backdrop-blur-xs flex items-center justify-center p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-lg rounded-2xl bg-surface-container-lowest border border-outline-variant/45 shadow-2xl overflow-hidden">
        <div className="px-6 py-4 border-b border-outline-variant/25 flex items-center justify-between bg-surface-container-low/50">
          <div className="flex items-center gap-2.5 min-w-0">
            <AccountAvatars accounts={scheduledAccounts(props)} size={30} />
            <div className="min-w-0">
              <h3 className="text-sm font-bold text-on-surface break-words">
                {scheduledAccounts(props).map(accountLabel).join(' · ') || cfg.name}
              </h3>
              <p className="text-[11px] text-on-surface-variant">
                {props.publishing_mode === 'notification' ? 'Notification Reminder' : 'Auto-Publish'}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${badge.cls}`}>
              {badge.label}
            </span>
            <button
              type="button"
              onClick={onClose}
              className="p-1 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high cursor-pointer"
            >
              <span className="material-symbols-outlined text-[20px]">close</span>
            </button>
          </div>
        </div>

        <div className="p-6 space-y-4 max-h-[78vh] overflow-y-auto">
          <div className="flex gap-4">
            {props.thumbnail && (
              <img
                src={props.thumbnail}
                alt={event.title}
                className="w-20 h-20 rounded-xl object-cover flex-shrink-0 border border-outline-variant/25"
              />
            )}
            <div className="space-y-1.5 min-w-0 flex-1">
              <h4 className="text-base font-bold text-on-surface">{event.title}</h4>
              {props.caption && (
                <p className="text-xs text-on-surface-variant whitespace-pre-line line-clamp-4">
                  {props.caption}
                </p>
              )}
              {props.location && (
                <span className="inline-block px-2 py-0.5 rounded-md bg-primary/10 text-primary text-[11px] font-semibold">
                  {props.location}
                </span>
              )}
            </div>
          </div>

          {Array.isArray(props.targets) && props.targets.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-[11px] font-bold uppercase tracking-wider text-outline">
                Per-Target Delivery Status
              </p>
              <div className="space-y-1">
                {props.targets.map((tgt) => (
                  <div
                    key={tgt.id}
                    className="p-2 rounded-xl bg-surface-container-low/70 border border-outline-variant/30 text-xs flex flex-col gap-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-on-surface">
                        {tgt.account_username} ({tgt.platform})
                      </span>
                      <span className="px-2 py-0.5 rounded-full bg-surface-container text-[10px] font-bold uppercase">
                        {tgt.status}
                      </span>
                    </div>
                    {tgt.error_message && (
                      <p className="text-[11px] text-error font-medium">{tgt.error_message}</p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {isQueued && (
            <div className="p-3.5 rounded-xl bg-surface-container-low/70 border border-outline-variant/30 space-y-2.5">
              <p className="text-xs font-bold text-on-surface">
                Reschedule Timing ({displayTimezone})
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="date"
                  value={dateStr}
                  onChange={(e) => setDateStr(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-surface border border-outline-variant/45 text-xs text-on-surface"
                />
                <input
                  type="time"
                  value={timeStr}
                  onChange={(e) => setTimeStr(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-surface border border-outline-variant/45 text-xs text-on-surface"
                />
                <button
                  type="button"
                  disabled={Boolean(busyAction)}
                  onClick={() =>
                    runAction('reschedule', () => onReschedule(event.id, `${dateStr}T${timeStr}:00`))
                  }
                  className="px-3 py-1.5 rounded-lg bg-surface-container-lowest border border-outline-variant/50 hover:border-primary text-xs font-bold text-on-surface cursor-pointer disabled:opacity-50"
                >
                  {busyAction === 'reschedule' ? 'Saving...' : 'Save Time'}
                </button>
              </div>
            </div>
          )}

          <div className="pt-3 border-t border-outline-variant/25 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              {onRetry && (props.status || '').toLowerCase() === 'failed' && (
                <button
                  type="button"
                  disabled={Boolean(busyAction)}
                  onClick={() => runAction('retry', () => onRetry(event.id))}
                  className="px-3.5 py-2 rounded-xl bg-primary text-on-primary text-xs font-bold flex items-center gap-1 cursor-pointer disabled:opacity-50"
                >
                  <span className={`material-symbols-outlined text-[16px] ${busyAction === 'retry' ? 'animate-spin' : ''}`}>
                    {busyAction === 'retry' ? 'progress_activity' : (props.status || '').toLowerCase() === 'failed' ? 'refresh' : 'send'}
                  </span>
                  <span>{busyAction === 'retry' ? 'Publishing…' : (props.status || '').toLowerCase() === 'failed' ? 'Retry now' : 'Post now'}</span>
                </button>
              )}
              <button
                type="button"
                disabled={Boolean(busyAction)}
                onClick={() => runAction('delete', () => onDelete(event.id))}
                className="px-3 py-2 rounded-xl text-error hover:bg-error-container/35 text-xs font-bold flex items-center gap-1 cursor-pointer disabled:opacity-50"
              >
                <span className="material-symbols-outlined text-[16px]">delete</span>
                <span>Delete</span>
              </button>
              {isQueued && (
                <button
                  type="button"
                  disabled={Boolean(busyAction)}
                  onClick={() => runAction('draft', () => onMoveToDraft(event.id))}
                  className="px-3 py-2 rounded-xl border border-outline-variant/50 hover:bg-surface-container text-xs font-semibold text-on-surface cursor-pointer disabled:opacity-50"
                >
                  Move to No Date
                </button>
              )}
            </div>

            {isQueued && (
              <button
                type="button"
                disabled={Boolean(busyAction)}
                onClick={() => runAction('share', () => onShareNow(event.id))}
                className="px-4 py-2 rounded-xl bg-primary-container hover:bg-primary text-on-primary-container text-xs font-bold shadow-xs cursor-pointer disabled:opacity-50"
              >
                {busyAction === 'share' ? 'Dispatching...' : 'Share Now'}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export function NoDateDraftsDrawer({ isOpen, drafts, onClose, onPickDraft }) {
  const navigate = useNavigate();
  const [search, setSearch] = useState('');
  if (!isOpen) return null;

  const filtered = drafts.filter((d) => {
    const q = search.trim().toLowerCase();
    return (
      !q ||
      (d.title || '').toLowerCase().includes(q) ||
      (d.caption_text || '').toLowerCase().includes(q)
    );
  });

  return (
    <div className="rounded-2xl bg-surface-container-lowest border border-outline-variant/40 p-4 shadow-md space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span className="material-symbols-outlined text-primary text-[19px]">upcoming</span>
          <h3 className="text-sm font-bold text-on-surface">
            Unscheduled Drafts ({drafts.length})
          </h3>
          <span className="text-xs text-on-surface-variant hidden sm:inline">
            Assign any draft onto a calendar slot
          </span>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter drafts..."
            className="px-3 py-1 rounded-lg bg-surface border border-outline-variant/45 text-xs text-on-surface focus:outline-none focus:border-primary"
          />
          <button
            type="button"
            onClick={() => navigate('/create-post')}
            className="px-2.5 py-1 rounded-lg bg-primary/10 text-primary text-xs font-bold hover:bg-primary/20 cursor-pointer"
          >
            + Create Post
          </button>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg text-on-surface-variant hover:text-on-surface cursor-pointer"
          >
            <span className="material-symbols-outlined text-[18px]">close</span>
          </button>
        </div>
      </div>

      {filtered.length === 0 ? (
        <p className="text-xs text-on-surface-variant py-2">
          No unscheduled drafts right now. Use &ldquo;Move to No Date&rdquo; on a scheduled post or compose a draft.
        </p>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
          {filtered.map((draft) => (
            <div
              key={draft.id}
              className="p-3 rounded-xl bg-surface-container-low/60 border border-outline-variant/30 flex items-start justify-between gap-3"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="px-1.5 py-0.5 rounded bg-surface-container text-[10px] font-bold uppercase text-on-surface-variant">
                    {draft.post_type}
                  </span>
                  {draft.location && (
                    <span className="text-[10px] text-primary font-semibold truncate">
                      {draft.location}
                    </span>
                  )}
                </div>
                <p className="text-xs font-bold text-on-surface truncate mt-1">{draft.title}</p>
                <p className="text-[11px] text-on-surface-variant line-clamp-2 mt-0.5">
                  {draft.caption_text}
                </p>
              </div>
              <button
                type="button"
                onClick={() => onPickDraft(draft)}
                className="px-2.5 py-1.5 rounded-lg bg-primary-container hover:bg-primary text-on-primary-container text-[11px] font-bold flex-shrink-0 cursor-pointer"
              >
                Schedule
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

