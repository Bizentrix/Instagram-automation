import React, { useEffect, useRef, useState } from 'react';
import commentService, { formatCommentError } from '../../services/commentService';
import { formatAiError } from '../../services/aiService';
import { useToast } from '../../context/ToastContext';

const QUEUE_STATUS_TABS = [
  { id: 'pending', label: 'Pending Approval' },
  { id: 'sent', label: 'Approved & Sent' },
  { id: 'rejected', label: 'Rejected' },
  { id: 'failed', label: 'Failed' },
];

export default function AiCommentAssistant() {
  const { showToast } = useToast();
  const [drafts, setDrafts] = useState([]);
  const [metrics, setMetrics] = useState({
    total_comments: 0,
    positive_count: 0,
    positive_pct: 0,
    inquiry_count: 0,
    inquiry_pct: 0,
    drafted_or_replied: 0,
    draft_coverage_pct: 0,
    shield_blocked_count: 0,
    pending_count: 0,
  });
  const [statusFilter, setStatusFilter] = useState('pending');
  const [editingId, setEditingId] = useState(null);
  const [editText, setEditText] = useState('');
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [approvingAll, setApprovingAll] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [reloadNonce, setReloadNonce] = useState(0);
  const requestIdRef = useRef(0);

  useEffect(() => {
    const reqId = ++requestIdRef.current;
    commentService
      .getAiSuggestions(statusFilter)
      .then((data) => {
        if (reqId !== requestIdRef.current) return;
        setDrafts(Array.isArray(data?.suggestions) ? data.suggestions : []);
        if (data?.metrics) setMetrics(data.metrics);
        setErrorMsg('');
      })
      .catch((err) => {
        if (reqId !== requestIdRef.current) return;
        setErrorMsg(formatCommentError(err, 'Unable to load AI Comment Assistant queue.'));
      })
      .finally(() => {
        if (reqId === requestIdRef.current) setLoading(false);
      });
    return () => {
      requestIdRef.current += 1;
    };
  }, [statusFilter, reloadNonce]);

  const reloadQueue = () => {
    setLoading(true);
    setReloadNonce((n) => n + 1);
  };

  const handleGenerateDrafts = async () => {
    setGenerating(true);
    setErrorMsg('');
    try {
      const res = await commentService.generateAiSuggestions();
      showToast(
        res.generated_count > 0
          ? `Generated ${res.generated_count} brand-tone reply draft(s) via Gemini.`
          : 'All unread non-spam comments already have pending drafts.',
        'success'
      );
      reloadQueue();
    } catch (err) {
      const msg = formatAiError(err, 'Failed to generate AI comment drafts.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setGenerating(false);
    }
  };

  const handleApprove = async (draft) => {
    setBusyId(draft.id);
    setErrorMsg('');
    try {
      const textToSend = editingId === draft.id ? editText.trim() : (draft.edited_text || draft.suggested_text);
      await commentService.approveAiSuggestion(draft.id, textToSend);
      setEditingId(null);
      showToast('AI Reply approved and dispatched via Meta Graph API!', 'success');
      reloadQueue();
    } catch (err) {
      const msg = formatCommentError(err, 'Meta Graph API rejected reply dispatch.');
      setErrorMsg(msg);
      showToast(msg, 'error');
      reloadQueue();
    } finally {
      setBusyId(null);
    }
  };

  const handleReject = async (id) => {
    setBusyId(id);
    setErrorMsg('');
    try {
      await commentService.rejectAiSuggestion(id);
      showToast('Draft rejected.', 'success');
      reloadQueue();
    } catch (err) {
      const msg = formatCommentError(err, 'Failed to reject draft.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setBusyId(null);
    }
  };

  const handleApproveAll = async () => {
    setApprovingAll(true);
    setErrorMsg('');
    try {
      const res = await commentService.approveAllAiSuggestions();
      if (res.failed_count > 0) {
        const firstErr = res.errors?.[0]?.error || 'Some replies failed Graph API dispatch.';
        setErrorMsg(`Approved ${res.approved_count}, failed ${res.failed_count}: ${firstErr}`);
        showToast(`${res.approved_count} sent, ${res.failed_count} failed.`, 'error');
      } else {
        showToast(`Approved and sent ${res.approved_count} AI reply draft(s)!`, 'success');
      }
      reloadQueue();
    } catch (err) {
      const msg = formatCommentError(err, 'Batch approval failed.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setApprovingAll(false);
    }
  };

  const startEdit = (draft) => {
    setEditingId(draft.id);
    setEditText(draft.edited_text || draft.suggested_text || '');
  };

  const saveEdit = async (id) => {
    if (!editText.trim()) return;
    setBusyId(id);
    setErrorMsg('');
    try {
      const updated = await commentService.editAiSuggestion(id, editText.trim());
      setDrafts((prev) => prev.map((d) => (d.id === id ? updated : d)));
      setEditingId(null);
      showToast('Edited reply saved.', 'success');
    } catch (err) {
      const msg = formatCommentError(err, 'Unable to save edited reply.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="flex flex-col w-full space-y-space-xl">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-space-base">
        <div>
          <h1 className="font-headline-xl text-headline-xl text-on-surface tracking-tight font-bold">
            AI Comment Assistant
          </h1>
          <p className="font-body-md text-body-md text-on-surface-variant">
            Automated sentiment classification, brand-voice response drafting, and 1-click moderator approval triage.
          </p>
        </div>

        <button
          type="button"
          disabled={generating}
          onClick={handleGenerateDrafts}
          className="inline-flex items-center gap-2 px-space-lg py-2.5 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-all shadow-sm disabled:opacity-60"
        >
          <span className={`material-symbols-outlined text-[18px] ${generating ? 'animate-spin' : ''}`}>
            auto_awesome
          </span>
          <span>{generating ? 'Drafting with Gemini...' : 'Generate AI Drafts'}</span>
        </button>
      </div>

      {errorMsg && (
        <div className="p-3.5 rounded-xl bg-red-50 border border-red-200 text-red-800 font-label-md text-label-md flex items-center justify-between gap-2 shadow-xs">
          <div className="flex items-center gap-2">
            <span className="material-symbols-outlined text-[18px] text-red-600">error</span>
            <span>{errorMsg}</span>
          </div>
          <button type="button" onClick={reloadQueue} className="text-xs font-bold underline shrink-0">
            Retry
          </button>
        </div>
      )}

      {/* Top Real Sentiment Distribution & Health Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-space-md">
        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm">
          <span className="font-label-sm text-label-sm text-outline uppercase font-semibold">Positive Sentiment</span>
          <div className="font-headline-xl text-headline-xl text-tertiary font-bold mt-1">{metrics.positive_pct}%</div>
          <span className="font-caption text-caption text-on-surface-variant mt-1 block">
            {metrics.positive_count} positive reactions
          </span>
        </div>

        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm">
          <span className="font-label-sm text-label-sm text-outline uppercase font-semibold">Inquiries &amp; Leads</span>
          <div className="font-headline-xl text-headline-xl text-primary font-bold mt-1">{metrics.inquiry_pct}%</div>
          <span className="font-caption text-caption text-on-surface-variant mt-1 block">
            {metrics.inquiry_count} client inquiries detected
          </span>
        </div>

        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm">
          <span className="font-label-sm text-label-sm text-outline uppercase font-semibold">AI Auto-Draft Coverage</span>
          <div className="font-headline-xl text-headline-xl text-on-surface font-bold mt-1">{metrics.draft_coverage_pct}%</div>
          <span className="font-caption text-caption text-tertiary font-semibold flex items-center gap-1 mt-1">
            <span className="material-symbols-outlined text-[14px]">bolt</span>
            {metrics.drafted_or_replied} of {metrics.total_comments} handled
          </span>
        </div>

        <div className="p-space-lg rounded-xl bg-surface-container-lowest border border-outline-variant/30 shadow-sm">
          <span className="font-label-sm text-label-sm text-outline uppercase font-semibold">Moderation Shield</span>
          <div className="font-headline-xl text-headline-xl text-on-surface font-bold mt-1">{metrics.shield_blocked_count}</div>
          <span className="font-caption text-caption text-tertiary font-semibold flex items-center gap-1 mt-1">
            <span className="material-symbols-outlined text-[14px]">shield</span>
            Spam comments hidden/blocked
          </span>
        </div>
      </div>

      {/* Pending Draft Approvals Queue */}
      <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold">
              AI Reply Queue ({drafts.length})
            </h2>
            <p className="font-caption text-caption text-on-surface-variant">
              Human-in-the-loop verification in your Brand Voice before public Meta Graph dispatch
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1 bg-surface-container-low p-1 rounded-lg">
              {QUEUE_STATUS_TABS.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => {
                    setLoading(true);
                    setStatusFilter(t.id);
                  }}
                  className={`px-2.5 py-1 rounded-md text-xs font-semibold transition-colors ${
                    statusFilter === t.id
                      ? 'bg-surface-container-lowest text-primary shadow-xs font-bold'
                      : 'text-on-surface-variant hover:text-on-surface'
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            {statusFilter === 'pending' && drafts.length > 0 && (
              <button
                type="button"
                disabled={approvingAll}
                onClick={handleApproveAll}
                className="px-3.5 py-1.5 rounded-lg bg-primary-container text-on-primary font-label-sm text-label-sm font-semibold hover:bg-primary transition-colors flex items-center gap-1.5 disabled:opacity-60"
              >
                <span className="material-symbols-outlined text-[16px]">done_all</span>
                <span>{approvingAll ? 'Approving...' : `Approve All (${drafts.length})`}</span>
              </button>
            )}
          </div>
        </div>

        {loading ? (
          <div className="space-y-3">
            {[1, 2].map((k) => (
              <div key={k} className="p-4 rounded-xl border border-outline-variant/30 bg-surface-container-low/40 animate-pulse space-y-2">
                <div className="h-4 w-1/3 bg-surface-container rounded" />
                <div className="h-12 w-full bg-surface-container rounded" />
              </div>
            ))}
          </div>
        ) : drafts.length === 0 ? (
          <div className="p-8 text-center text-on-surface-variant font-body-md text-body-md bg-surface-container-low/40 rounded-xl space-y-1">
            <span className="material-symbols-outlined text-[36px] text-tertiary block mb-2">task_alt</span>
            <p className="font-semibold text-on-surface">
              {statusFilter === 'pending'
                ? 'No pending AI reply drafts right now.'
                : `No ${statusFilter} AI suggestions found.`}
            </p>
            {statusFilter === 'pending' && (
              <p className="font-caption text-caption">
                Click &ldquo;Generate AI Drafts&rdquo; to synthesize brand-tone replies for unread comments.
              </p>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            {drafts.map((d) => {
              const handle = d.author_username ? `@${d.author_username.replace(/^@/, '')}` : d.author_name;
              const sentLabel = d.sentiment ? d.sentiment.charAt(0).toUpperCase() + d.sentiment.slice(1) : 'Neutral';
              const isBusy = busyId === d.id;
              return (
                <div
                  key={d.id}
                  className="p-4 rounded-xl border border-outline-variant/30 bg-surface-container-low/30 space-y-3"
                >
                  {/* Incoming Comment */}
                  <div className="flex items-start justify-between gap-3">
                    <div className="space-y-1 flex-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-label-md text-label-md text-on-surface font-bold">{handle}</span>
                        <span className="font-caption text-[11px] text-outline">
                          {d.platform} • {d.account_handle} • {d.post_title}
                        </span>
                      </div>
                      <p className="font-body-sm text-body-sm text-on-surface italic bg-surface-container-lowest p-2.5 rounded-lg border border-outline-variant/20">
                        &ldquo;{d.comment_content}&rdquo;
                      </p>
                    </div>
                    <span
                      className={`px-2 py-0.5 rounded font-caption text-[11px] font-bold shrink-0 ${
                        d.sentiment === 'positive'
                          ? 'bg-tertiary-fixed text-on-tertiary-fixed'
                          : 'bg-secondary-fixed text-on-secondary-fixed-variant'
                      }`}
                    >
                      {sentLabel}
                    </span>
                  </div>

                  {/* Gemini AI Suggested Reply */}
                  <div className="space-y-1.5 pl-3 border-l-2 border-primary-container">
                    <div className="flex items-center gap-1.5 text-primary font-label-sm text-[11px] font-bold">
                      <span className="material-symbols-outlined text-[14px]">smart_toy</span>
                      <span>Gemini AI Suggested Response ({d.tone_used || 'Brand Voice'})</span>
                    </div>

                    {editingId === d.id ? (
                      <div className="space-y-2">
                        <textarea
                          rows={3}
                          value={editText}
                          onChange={(e) => setEditText(e.target.value)}
                          className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
                        />
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => saveEdit(d.id)}
                            className="px-3 py-1 rounded bg-primary text-white font-label-sm text-label-sm font-semibold disabled:opacity-50"
                          >
                            {isBusy ? 'Saving...' : 'Save Edits'}
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingId(null)}
                            className="px-3 py-1 rounded border border-outline-variant/30 text-on-surface font-label-sm text-label-sm"
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    ) : (
                      <p className="font-body-md text-body-md text-on-surface leading-relaxed">
                        {d.effective_text || d.edited_text || d.suggested_text}
                      </p>
                    )}

                    {d.error_message && (
                      <p className="font-caption text-caption text-red-600 font-semibold">
                        Error: {d.error_message}
                      </p>
                    )}
                  </div>

                  {/* Approval Action Bar */}
                  {d.status === 'pending' && (
                    <div className="pt-2 flex items-center justify-between border-t border-outline-variant/20">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => startEdit(d)}
                        className="text-primary hover:underline font-label-sm text-label-sm font-semibold flex items-center gap-1 disabled:opacity-50"
                      >
                        <span className="material-symbols-outlined text-[14px]">edit</span>
                        <span>Edit Draft</span>
                      </button>

                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleReject(d.id)}
                          className="px-3 py-1.5 rounded-lg text-error hover:bg-error-container/30 font-label-sm text-label-sm font-semibold transition-colors disabled:opacity-50"
                        >
                          Reject
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleApprove(d)}
                          className="px-4 py-1.5 rounded-lg bg-primary-container text-on-primary font-label-sm text-label-sm font-semibold hover:bg-primary transition-colors flex items-center gap-1.5 shadow-xs disabled:opacity-50"
                        >
                          <span className="material-symbols-outlined text-[16px]">check</span>
                          <span>{isBusy ? 'Dispatching...' : 'Approve & Send'}</span>
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
