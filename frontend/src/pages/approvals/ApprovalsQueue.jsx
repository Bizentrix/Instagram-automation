import React, { useEffect, useState } from 'react';
import factoryService from '../../services/factoryService';
import { useToast } from '../../context/ToastContext';
import { useSocialAccounts } from '../../context/SocialAccountsContext';

export default function ApprovalsQueue() {
  const { showToast } = useToast();
  const { refreshSummary } = useSocialAccounts();
  const [filter, setFilter] = useState('pending_approval');
  const [data, setData] = useState({ posts: [], pending_count: 0, safety: {}, can_approve: false });
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [rejectId, setRejectId] = useState(null);
  const [rejectReason, setRejectReason] = useState('');
  const [safeZoneMap, setSafeZoneMap] = useState({});

  const load = async (tab = filter) => {
    setLoading(true);
    try {
      const res = await factoryService.getApprovalQueue(tab);
      setData(res);
    } catch {
      showToast('Could not load approval queue.', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(filter);
  }, [filter]); // eslint-disable-line react-hooks/exhaustive-deps

  const updateSafety = async (patch) => {
    try {
      const updated = await factoryService.updateSafetySettings(patch);
      setData((prev) => ({ ...prev, safety: updated }));
      if (refreshSummary) refreshSummary();
      showToast(
        updated.publishing_paused
          ? 'Global PAUSE active — all publishing stopped.'
          : 'Safety rules updated.',
        updated.publishing_paused ? 'warning' : 'success'
      );
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not update safety settings.', 'error');
    }
  };

  const handleApprove = async (postId, dispatchNow = false) => {
    setBusyId(postId);
    try {
      const res = await factoryService.approvePost(postId, dispatchNow);
      const failed = dispatchNow ? (res?.results || []).find((r) => !r.success && !r.deferred) : null;
      if (failed) {
        showToast(`Approved, but publishing failed: ${failed.error || 'unknown error'}`, 'error');
      } else if (dispatchNow && !(res?.results || []).some((r) => r.success)) {
        showToast('Approved, but nothing was published yet (deferred by safety rules or no targets).', 'warning');
      } else {
        showToast(dispatchNow ? 'Approved & dispatched live.' : 'Approved & SHA-256 locked for its scheduled slot.', 'success');
      }
      await load(filter);
      if (refreshSummary) refreshSummary();
    } catch (e) {
      showToast(e?.response?.data?.error || 'Approval failed.', 'error');
    } finally {
      setBusyId(null);
    }
  };

  const handleReject = async (postId) => {
    setBusyId(postId);
    try {
      await factoryService.rejectPost(postId, rejectReason);
      showToast('Changes requested — post returned to draft/edited.', 'info');
      setRejectId(null);
      setRejectReason('');
      await load(filter);
      if (refreshSummary) refreshSummary();
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not reject post.', 'error');
    } finally {
      setBusyId(null);
    }
  };

  const safety = data.safety || {};
  const canApprove = !!data.can_approve;

  return (
    <div className="p-4 sm:p-6 max-w-6xl mx-auto space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-on-surface flex items-center gap-2">
            <span className="material-symbols-outlined text-primary">verified_user</span>
            In-App Approval Gate (Your OK)
          </h1>
          <p className="text-sm text-on-surface-variant">
            Every approved post receives a SHA-256 content lock. If caption, media, or accounts change afterward, approval resets automatically.
          </p>
        </div>

        <button
          type="button"
          disabled={!canApprove}
          onClick={() => updateSafety({ publishing_paused: !safety.publishing_paused })}
          className={`px-4 py-2.5 rounded-xl font-bold text-sm flex items-center gap-2 cursor-pointer transition ${
            safety.publishing_paused
              ? 'bg-emerald-600 text-white hover:bg-emerald-700'
              : 'bg-error text-on-error hover:opacity-95'
          } disabled:opacity-50`}
        >
          <span className="material-symbols-outlined text-[19px]">
            {safety.publishing_paused ? 'play_circle' : 'pause_circle'}
          </span>
          {safety.publishing_paused ? 'RESUME All Publishing' : 'PAUSE All Publishing'}
        </button>
      </div>

      {safety.publishing_paused && (
        <div className="p-3.5 rounded-2xl bg-error/10 border border-error/40 text-error text-sm font-semibold flex items-center gap-2">
          <span className="material-symbols-outlined">warning</span>
          GLOBAL PAUSE ACTIVE — Scheduled dispatches and AI Auto-Post are halted across the entire workspace.
        </div>
      )}

      {/* Safety Controls Strip */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 flex items-center justify-between gap-3">
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-on-surface-variant">Mandatory OK Gate</p>
            <p className="text-[12.5px] text-on-surface mt-0.5">Require admin OK on all scheduled posts</p>
          </div>
          <button
            type="button"
            disabled={!canApprove}
            onClick={() => updateSafety({ require_post_approval: !safety.require_post_approval })}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer ${
              safety.require_post_approval
                ? 'bg-emerald-600 text-white'
                : 'bg-surface-container text-on-surface-variant'
            }`}
          >
            {safety.require_post_approval ? 'ON' : 'OFF'}
          </button>
        </div>

        <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 flex items-center justify-between gap-3">
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-on-surface-variant">Daily Post Cap</p>
            <p className="text-[12.5px] text-on-surface mt-0.5">Max published posts / account / day</p>
          </div>
          <select
            disabled={!canApprove}
            value={safety.max_posts_per_day ?? 2}
            onChange={(e) => updateSafety({ max_posts_per_day: Number(e.target.value) })}
            className="px-2.5 py-1.5 rounded-lg bg-surface-container text-sm font-bold text-on-surface border border-outline-variant/40"
          >
            {[1, 2, 3, 4, 5, 10].map((n) => (
              <option key={n} value={n}>{n} / day</option>
            ))}
          </select>
        </div>

        <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 flex items-center justify-between gap-3">
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-on-surface-variant">Quiet Hours Guard</p>
            <p className="text-[12.5px] text-on-surface mt-0.5">Missed overnight slots roll to next day</p>
          </div>
          <span className="px-2.5 py-1 rounded-lg bg-surface-container text-xs font-bold text-on-surface">
            {String(safety.quiet_hours_start ?? 23).padStart(2, '0')}:00 – {String(safety.quiet_hours_end ?? 7).padStart(2, '0')}:00
          </span>
        </div>
      </div>

      {/* Filter Tabs */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: 'pending_approval', label: `Waiting OK (${data.pending_count || 0})` },
          { id: 'scheduled', label: 'Approved & Scheduled' },
          { id: 'rejected', label: 'Changes Requested' },
          { id: 'all', label: 'All Recent' },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setFilter(t.id)}
            className={`px-3.5 py-2 rounded-xl text-xs font-bold cursor-pointer transition ${
              filter === t.id
                ? 'bg-primary text-on-primary shadow-xs'
                : 'bg-surface-container-lowest border border-outline-variant/30 text-on-surface-variant hover:text-on-surface'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="p-10 text-center text-sm text-on-surface-variant">Loading queue...</div>
      ) : (data.posts || []).length === 0 ? (
        <div className="p-10 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 text-center space-y-2">
          <span className="material-symbols-outlined text-[40px] text-on-surface-variant/60">task_alt</span>
          <p className="text-sm font-semibold text-on-surface">No posts in this queue</p>
          <p className="text-xs text-on-surface-variant">Posts submitted from Content Factory or Auto-Post appear here for your OK.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {data.posts.map((post) => {
            const firstMedia = post.media_items?.[0]?.media_file;
            const mediaUrl = firstMedia?.file_url || '';
            const isVideo = firstMedia?.file_type === 'video';
            const showSafeZone = !!safeZoneMap[post.id];
            return (
              <div
                key={post.id}
                className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 shadow-xs space-y-3 flex flex-col justify-between"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="text-[15px] font-bold text-on-surface">{post.title}</h3>
                      <p className="text-[11.5px] text-on-surface-variant">
                        {post.post_type?.toUpperCase()} · {post.targets?.map((t) => t.account_username).join(', ') || 'No channels'}
                        {post.scheduled_at ? ` · Slot: ${new Date(post.scheduled_at).toLocaleString()}` : ''}
                      </p>
                    </div>
                    <span
                      className={`px-2.5 py-1 rounded-full text-[11px] font-bold ${
                        post.status === 'pending_approval'
                          ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                          : post.status === 'rejected'
                            ? 'bg-error/15 text-error'
                            : post.is_approval_valid
                              ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                              : 'bg-surface-container text-on-surface-variant'
                      }`}
                    >
                      {post.status === 'pending_approval'
                        ? 'Needs Your OK'
                        : post.status === 'rejected'
                          ? 'Changes Requested'
                          : post.is_approval_valid
                            ? 'SHA-256 Locked'
                            : post.status}
                    </span>
                  </div>

                  {mediaUrl && (
                    <div className="relative rounded-xl overflow-hidden bg-black/90 aspect-[9/16] max-h-72 mx-auto flex items-center justify-center">
                      {isVideo ? (
                        <video src={mediaUrl} controls className="w-full h-full object-contain" />
                      ) : (
                        <img src={mediaUrl} alt={post.title} className="w-full h-full object-contain" />
                      )}
                      {showSafeZone && (
                        <div className="pointer-events-none absolute inset-0 border-2 border-dashed border-amber-400/80">
                          <div className="absolute right-1.5 bottom-16 w-10 h-36 rounded-lg bg-red-500/35 border border-red-400 flex items-center justify-center text-[9px] font-bold text-white text-center px-1">
                            IG Icons
                          </div>
                          <div className="absolute left-2 right-14 bottom-2 h-14 rounded-lg bg-red-500/35 border border-red-400 flex items-center justify-center text-[10px] font-bold text-white">
                            IG Caption Safe Zone
                          </div>
                        </div>
                      )}
                      <button
                        type="button"
                        onClick={() => setSafeZoneMap((m) => ({ ...m, [post.id]: !m[post.id] }))}
                        className="absolute top-2 right-2 px-2 py-1 rounded-lg bg-black/70 text-white text-[10.5px] font-semibold cursor-pointer"
                      >
                        {showSafeZone ? 'Hide Safe Zone' : '9:16 Safe Zone'}
                      </button>
                    </div>
                  )}

                  <p className="text-[12.5px] text-on-surface whitespace-pre-wrap bg-surface-container/60 p-3 rounded-xl max-h-32 overflow-y-auto">
                    {post.caption_text}
                  </p>

                  {post.rejection_reason && (
                    <p className="text-[12px] text-error bg-error/10 p-2.5 rounded-xl">
                      <strong>Feedback:</strong> {post.rejection_reason}
                    </p>
                  )}

                  {post.approval_hash && (
                    <p className="text-[10.5px] font-mono text-on-surface-variant truncate">
                      Lock Mark: sha256:{post.approval_hash}
                    </p>
                  )}
                </div>

                {canApprove && (
                  <div className="pt-2 border-t border-outline-variant/20 space-y-2">
                    {rejectId === post.id ? (
                      <div className="flex gap-2">
                        <input
                          type="text"
                          value={rejectReason}
                          onChange={(e) => setRejectReason(e.target.value)}
                          placeholder="What should change?"
                          className="flex-1 px-3 py-1.5 rounded-lg bg-surface-container text-xs border border-outline-variant/40"
                        />
                        <button
                          type="button"
                          onClick={() => handleReject(post.id)}
                          disabled={busyId === post.id}
                          className="px-3 py-1.5 rounded-lg bg-error text-on-error text-xs font-bold cursor-pointer"
                        >
                          Send Back
                        </button>
                        <button
                          type="button"
                          onClick={() => setRejectId(null)}
                          className="px-2.5 py-1.5 rounded-lg bg-surface-container text-xs cursor-pointer"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={busyId === post.id}
                          onClick={() => handleApprove(post.id, false)}
                          className="flex-1 py-2 px-3 rounded-xl bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700 cursor-pointer flex items-center justify-center gap-1"
                        >
                          <span className="material-symbols-outlined text-[16px]">check_circle</span>
                          Approve &amp; Lock (OK)
                        </button>
                        <button
                          type="button"
                          disabled={busyId === post.id || safety.publishing_paused}
                          onClick={() => handleApprove(post.id, true)}
                          className="py-2 px-3 rounded-xl bg-primary text-on-primary text-xs font-bold hover:opacity-95 cursor-pointer disabled:opacity-50"
                        >
                          OK &amp; Publish Now
                        </button>
                        <button
                          type="button"
                          disabled={busyId === post.id}
                          onClick={() => { setRejectId(post.id); setRejectReason(''); }}
                          className="py-2 px-3 rounded-xl border border-error/40 text-error text-xs font-bold hover:bg-error/10 cursor-pointer"
                        >
                          Reject
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
