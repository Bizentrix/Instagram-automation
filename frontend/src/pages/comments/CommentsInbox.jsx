import PageHeader from '../../components/common/PageHeader';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams, Navigate } from 'react-router-dom';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import commentService, { formatCommentError } from '../../services/commentService';
import { formatAiError } from '../../services/aiService';
import { accountLabel } from '../../config/accountLabel';
import { resolveMediaUrl } from '../../services/contentService';


const SENTIMENT_LABELS = {
  positive: 'Positive',
  inquiry: 'Inquiry',
  spam: 'Spam',
  neutral: 'Neutral',
  negative: 'Negative',
};

function formatTimestamp(isoStr) {
  if (!isoStr) return '';
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}

function getInitials(name) {
  const clean = String(name || '?').replace(/^@/, '').trim();
  return clean ? clean.slice(0, 2).toUpperCase() : '?';
}

export default function CommentsInbox() {
  const [searchParams] = useSearchParams();
  const { accounts } = useSocialAccounts();
  const { showToast } = useToast();

  const tabParam = searchParams.get('tab');


  const [threads, setThreads] = useState([]);
  const [counts, setCounts] = useState({
    all: 0,
    unread: 0,
    positive: 0,
    inquiry: 0,
    spam: 0,
    neutral: 0,
    hidden: 0,
  });
  const [selectedThreadId, setSelectedThreadId] = useState(null);
  const [filter, setFilter] = useState('all');
  const [accountFilter, setAccountFilter] = useState('all');
  const [searchTerm, setSearchTerm] = useState('');
  const [replyText, setReplyText] = useState('');

  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [sendingReply, setSendingReply] = useState(false);
  const [draftingAi, setDraftingAi] = useState(false);
  const [moderatingId, setModeratingId] = useState(null);
  const [errorMsg, setErrorMsg] = useState('');
  const [reloadNonce, setReloadNonce] = useState(0);
  const requestIdRef = useRef(0);

  const buildQueryParams = (f = filter, acc = accountFilter, q = searchTerm) => {
    const params = { account: acc, search: q.trim() || undefined };
    if (f === 'unread') params.status = 'unread';
    else if (f === 'hidden') params.status = 'hidden';
    else if (['positive', 'inquiry', 'spam', 'neutral'].includes(f)) params.sentiment = f;
    return params;
  };

  useEffect(() => {
    const reqId = ++requestIdRef.current;
    commentService
      .getComments(buildQueryParams(filter, accountFilter, searchTerm))
      .then((data) => {
        if (reqId !== requestIdRef.current) return;
        const rows = Array.isArray(data?.results) ? data.results : Array.isArray(data) ? data : [];
        setThreads(rows);
        if (data?.counts) setCounts(data.counts);
        setErrorMsg('');
        setSelectedThreadId((prev) => (rows.some((r) => r.id === prev) ? prev : rows[0]?.id || null));
      })
      .catch((err) => {
        if (reqId !== requestIdRef.current) return;
        setErrorMsg(formatCommentError(err, 'Failed to load comments inbox.'));
      })
      .finally(() => {
        if (reqId === requestIdRef.current) setLoading(false);
      });
    return () => {
      requestIdRef.current += 1;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter, accountFilter, searchTerm, reloadNonce]);

  const triggerReload = () => {
    setLoading(true);
    setReloadNonce((n) => n + 1);
  };

  const activeThread = useMemo(
    () => threads.find((t) => t.id === selectedThreadId) || threads[0] || null,
    [threads, selectedThreadId]
  );

  // Which post each comment is on (picture + caption + link), one lookup per post
  const [postPreviews, setPostPreviews] = useState({});
  useEffect(() => {
    const seen = new Set();
    const ids = [];
    threads.forEach((t) => {
      if (t.post_id && !seen.has(t.post_id) && !postPreviews[t.post_id]) { seen.add(t.post_id); ids.push(t.id); }
    });
    if (!ids.length) return undefined;
    let cancelled = false;
    commentService.getPostPreviews(ids.slice(0, 60))
      .then((map) => { if (!cancelled) setPostPreviews((prev) => ({ ...prev, ...map })); })
      .catch(() => {});
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [threads]);
  const postOf = (t) => (t?.post_id ? postPreviews[t.post_id] : null) || {};
  const postImage = (t) => resolveMediaUrl(postOf(t).image || t?.post_thumbnail || '');
  const postCaption = (t) => postOf(t).caption || (t?.post_title && !/^(instagram|facebook) post$/i.test(t.post_title) ? t.post_title : '');

  const handleSyncComments = async () => {
    setSyncing(true);
    setErrorMsg('');
    try {
      const res = await commentService.syncComments(accountFilter, true);
      showToast(
        `Synced ${res.new_comments || 0} new comment(s) across ${res.accounts_processed || 0} account(s).`,
        'success'
      );
      triggerReload();
    } catch (err) {
      const msg = formatCommentError(err, 'Could not sync comments. Please try again.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setSyncing(false);
    }
  };

  const handleSendReply = async () => {
    if (!activeThread || !replyText.trim()) return;
    setSendingReply(true);
    setErrorMsg('');
    try {
      const updated = await commentService.replyToComment(activeThread.id, replyText.trim(), false);
      setThreads((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
      setReplyText('');
      showToast('Reply sent!', 'success');
      triggerReload();
    } catch (err) {
      const msg = formatCommentError(err, 'Meta could not send this reply. Please try again.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setSendingReply(false);
    }
  };

  const handleAiSuggest = async () => {
    if (!activeThread) return;
    setDraftingAi(true);
    setErrorMsg('');
    try {
      const data = await commentService.suggestReply(activeThread.id);
      setReplyText(data.suggested_reply || data.reply || '');
      showToast('AI drafted an on-brand reply.', 'success');
    } catch (err) {
      const msg = formatAiError(err, 'Failed to draft AI reply.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setDraftingAi(false);
    }
  };

  const handleHideComment = async (id) => {
    setModeratingId(id);
    setErrorMsg('');
    try {
      await commentService.hideComment(id);
      showToast('Comment hidden.', 'success');
      triggerReload();
    } catch (err) {
      const msg = formatCommentError(err, 'Unable to hide comment on Meta.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setModeratingId(null);
    }
  };

  const handleDeleteComment = async (id) => {
    setModeratingId(id);
    setErrorMsg('');
    try {
      await commentService.deleteComment(id);
      showToast('Comment deleted.', 'success');
      triggerReload();
    } catch (err) {
      const msg = formatCommentError(err, 'Unable to delete comment on Meta.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setModeratingId(null);
    }
  };

  // Old links to the removed Automation tab go to Auto DM
  if (tabParam === 'automation') return <Navigate to="/auto-dm" replace />;

  return (
    <div className="flex flex-col w-full space-y-space-md">
      <PageHeader
        title="Community"
        subtitle="Read and reply to comments from all your Instagram and Facebook accounts in one place"
      />

      <>
          {errorMsg && (
            <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-800 font-label-md text-label-md flex items-center justify-between gap-2 shadow-xs">
              <div className="flex items-center gap-2">
                <span className="material-symbols-outlined text-[18px] text-red-600">error</span>
                <span>{errorMsg}</span>
              </div>
              <button
                type="button"
                onClick={triggerReload}
                className="text-xs font-bold underline shrink-0"
              >
                Retry
              </button>
            </div>
          )}

          {/* Toolbar: Account Filter + Search + Manual Sync */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-surface-container-lowest p-3 rounded-xl border border-outline-variant/30 shadow-xs">
            <div className="flex flex-wrap items-center gap-2 flex-1">
              <select
                value={accountFilter}
                onChange={(e) => {
                  setLoading(true);
                  setAccountFilter(e.target.value);
                }}
                aria-label="Filter comments by social account"
                className="px-3 py-1.5 rounded-lg bg-surface-container-low border border-outline-variant/30 text-xs font-semibold text-on-surface"
              >
                <option value="all">All Connected Accounts</option>
                {accounts.map((acc) => (
                  <option key={acc.id} value={String(acc.id)}>
                    {accountLabel(acc)} ({acc.platform})
                  </option>
                ))}
              </select>

              <div className="relative flex-1 min-w-[200px] max-w-sm">
                <span className="material-symbols-outlined text-[16px] text-outline absolute left-2.5 top-1/2 -translate-y-1/2">
                  search
                </span>
                <input
                  type="text"
                  value={searchTerm}
                  onChange={(e) => {
                    setLoading(true);
                    setSearchTerm(e.target.value);
                  }}
                  placeholder="Search commenter, keyword, or post..."
                  className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-surface-container-low border border-outline-variant/30 text-xs text-on-surface focus:outline-none focus:border-primary"
                />
              </div>
            </div>

            <button
              type="button"
              onClick={handleSyncComments}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-primary-container text-on-primary text-xs font-bold hover:bg-primary transition-colors disabled:opacity-60"
            >
              <span className={`material-symbols-outlined text-[16px] ${syncing ? 'animate-spin' : ''}`}>
                sync
              </span>
              <span>{syncing ? 'Syncing Comments...' : 'Sync Comments'}</span>
            </button>
          </div>

          {/* 3-Column Master-Detail Layout */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-space-md bg-surface-container-lowest rounded-xl border border-outline-variant/30 shadow-sm overflow-hidden min-h-[580px]">
            {/* Rail 1: Filter Column (3 cols) */}
            <div className="lg:col-span-3 border-r border-outline-variant/20 p-space-md space-y-4 bg-surface-container-low/30">
              <div className="space-y-1">
                <span className="font-label-sm text-label-sm text-outline uppercase tracking-wider font-semibold">
                  Filter Views
                </span>
                <div className="space-y-1">
                  {[
                    { id: 'all', label: 'All Messages', icon: 'all_inbox', count: counts.all || 0 },
                    { id: 'unread', label: 'Unread', icon: 'mark_email_unread', count: counts.unread || 0 },
                    { id: 'positive', label: 'Positive Sentiment', icon: 'sentiment_very_satisfied', count: counts.positive || 0 },
                    { id: 'inquiry', label: 'Client Inquiries', icon: 'help', count: counts.inquiry || 0 },
                    { id: 'neutral', label: 'Neutral', icon: 'chat_bubble_outline', count: counts.neutral || 0 },
                    { id: 'spam', label: 'Spam & Promo', icon: 'gpp_bad', count: counts.spam || 0 },
                    { id: 'hidden', label: 'Hidden / Moderated', icon: 'visibility_off', count: counts.hidden || 0 },
                  ].map((f) => (
                    <button
                      key={f.id}
                      type="button"
                      onClick={() => {
                        setLoading(true);
                        setFilter(f.id);
                      }}
                      className={`w-full flex items-center justify-between px-3 py-2 rounded-lg font-label-md text-label-md transition-colors ${
                        filter === f.id
                          ? 'bg-primary-container text-on-primary font-bold shadow-xs'
                          : 'text-on-surface-variant hover:bg-surface-container hover:text-on-surface'
                      }`}
                    >
                      <div className="flex items-center gap-2">
                        <span className="material-symbols-outlined text-[18px]">{f.icon}</span>
                        <span>{f.label}</span>
                      </div>
                      <span className="font-caption text-[11px] opacity-80">{f.count}</span>
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Rail 2: Threads List (4 cols) */}
            <div className="lg:col-span-4 border-r border-outline-variant/20 overflow-y-auto overscroll-contain divide-y divide-outline-variant/20 max-h-[640px]">
              {loading ? (
                <div className="p-4 space-y-3">
                  {[1, 2, 3].map((k) => (
                    <div key={k} className="p-3 rounded-lg bg-surface-container-low/50 animate-pulse space-y-2">
                      <div className="h-3.5 w-1/2 bg-surface-container rounded" />
                      <div className="h-3 w-full bg-surface-container rounded" />
                    </div>
                  ))}
                </div>
              ) : threads.length === 0 ? (
                <div className="p-8 text-center space-y-2 text-on-surface-variant">
                  <span className="material-symbols-outlined text-[32px] text-outline block">inbox</span>
                  <p className="font-label-md text-label-md font-bold text-on-surface">No comments in this view</p>
                  <p className="font-caption text-caption">
                    Click &ldquo;Sync Comments&rdquo; or connect a Meta webhook to stream live IG &amp; FB comments.
                  </p>
                </div>
              ) : (
                threads.map((item) => {
                  const sentimentLabel = SENTIMENT_LABELS[item.sentiment] || 'Neutral';
                  const handleLabel = item.author_username
                    ? `@${item.author_username.replace(/^@/, '')}`
                    : item.author_name;
                  return (
                    <div
                      key={item.id}
                      onClick={() => {
                        setSelectedThreadId(item.id);
                        setReplyText(item.pending_suggestion?.text || '');
                      }}
                      className={`p-3.5 cursor-pointer transition-colors flex items-start gap-3 ${
                        activeThread?.id === item.id ? 'bg-primary-fixed/20' : 'hover:bg-surface-container-low/60'
                      }`}
                    >
                      {item.author_avatar ? (
                        <img
                          alt={item.author_name}
                          className="w-10 h-10 rounded-full object-cover flex-shrink-0"
                          src={item.author_avatar}
                        />
                      ) : (
                        <div className="w-10 h-10 rounded-full bg-primary/15 text-primary font-bold text-xs flex items-center justify-center flex-shrink-0">
                          {getInitials(item.author_username || item.author_name)}
                        </div>
                      )}
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-label-md text-label-md text-on-surface font-bold truncate">
                            {handleLabel}
                          </span>
                          <span className="font-caption text-[11px] text-on-surface-variant shrink-0">
                            {formatTimestamp(item.external_created_at || item.created_at)}
                          </span>
                        </div>
                        <p className="font-body-sm text-body-sm text-on-surface-variant line-clamp-2">{item.content}</p>
                        <div className="flex items-center gap-2 pt-0.5 flex-wrap">
                          <span className="font-caption text-[10px] text-outline font-semibold uppercase">
                            {item.platform} • {item.account_handle}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded font-caption text-[10px] font-bold ${
                              item.sentiment === 'positive'
                                ? 'bg-tertiary-fixed text-on-tertiary-fixed'
                                : item.sentiment === 'spam'
                                ? 'bg-error-container text-on-error-container'
                                : 'bg-secondary-fixed text-on-secondary-fixed-variant'
                            }`}
                          >
                            {sentimentLabel}
                          </span>
                          {item.status === 'unread' && (
                            <span className="w-2 h-2 rounded-full bg-primary inline-block" title="Unread" />
                          )}
                        </div>
                        {postCaption(item) && (
                          <p className="text-[11px] text-on-surface-variant truncate">
                            <span className="material-symbols-outlined text-[12px] align-[-2px] mr-0.5">photo</span>
                            on: {postCaption(item)}
                          </p>
                        )}
                      </div>
                      {postImage(item) ? (
                        <img src={postImage(item)} alt="" title={postCaption(item) || 'Post'} referrerPolicy="no-referrer"
                          className="w-11 h-11 rounded-md object-cover flex-shrink-0 border border-outline-variant/30" />
                      ) : null}
                    </div>
                  );
                })
              )}
            </div>

            {/* Rail 3: Active Thread & Reply Composer (5 cols) */}
            <div className="lg:col-span-5 p-space-lg flex flex-col justify-between space-y-4">
              {!activeThread ? (
                <div className="flex-1 flex flex-col items-center justify-center text-center text-on-surface-variant py-16">
                  <span className="material-symbols-outlined text-[40px] text-outline mb-2">mark_chat_read</span>
                  <p className="font-label-md text-label-md font-semibold text-on-surface">Select a comment thread</p>
                  <p className="font-caption text-caption max-w-xs mt-1">
                    Review sentiment tags, draft replies with AI, or hide spam.
                  </p>
                </div>
              ) : (
                <>
                  <div className="space-y-4">
                    {/* Thread Header */}
                    <div className="flex items-center justify-between border-b border-outline-variant/20 pb-3 gap-2">
                      <div className="flex items-center gap-3 min-w-0">
                        {activeThread.author_avatar ? (
                          <img alt={activeThread.author_name} className="w-10 h-10 rounded-full object-cover" src={activeThread.author_avatar} />
                        ) : (
                          <div className="w-10 h-10 rounded-full bg-primary/15 text-primary font-bold text-xs flex items-center justify-center shrink-0">
                            {getInitials(activeThread.author_username || activeThread.author_name)}
                          </div>
                        )}
                        <div className="min-w-0">
                          <h3 className="font-label-md text-label-md text-on-surface font-bold truncate">
                            {activeThread.author_name}
                          </h3>
                          <p className="font-caption text-caption text-on-surface-variant truncate">
                            @{String(activeThread.author_username || activeThread.author_name).replace(/^@/, '')} • {activeThread.platform} ({activeThread.account_handle})
                          </p>
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5 shrink-0">
                        {!activeThread.is_hidden && (
                          <button
                            type="button"
                            disabled={moderatingId === activeThread.id}
                            onClick={() => handleHideComment(activeThread.id)}
                            className="px-2.5 py-1 rounded bg-surface-container-high text-on-surface font-label-sm text-label-sm font-semibold hover:bg-error-container hover:text-on-error-container disabled:opacity-50"
                          >
                            {moderatingId === activeThread.id ? 'Working...' : 'Hide'}
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={moderatingId === activeThread.id}
                          onClick={() => handleDeleteComment(activeThread.id)}
                          className="px-2.5 py-1 rounded bg-error text-white font-label-sm text-label-sm font-semibold hover:bg-error/90 disabled:opacity-50"
                        >
                          Delete
                        </button>
                      </div>
                    </div>

                    {/* Post Context Preview */}
                    {(() => {
                      const img = postImage(activeThread);
                      const cap = postCaption(activeThread);
                      const link = postOf(activeThread).permalink;
                      const ts = postOf(activeThread).timestamp;
                      return (
                        <div className="p-3 rounded-xl bg-surface-container-low/60 border border-outline-variant/25 flex items-start gap-3">
                          {img ? (
                            <a href={link || img} target="_blank" rel="noreferrer" className="flex-shrink-0">
                              <img alt="Post" referrerPolicy="no-referrer" className="w-20 h-20 rounded-lg object-cover" src={img} />
                            </a>
                          ) : (
                            <div className="w-20 h-20 rounded-lg bg-surface-container flex items-center justify-center text-outline flex-shrink-0">
                              <span className="material-symbols-outlined text-[24px]">image</span>
                            </div>
                          )}
                          <div className="min-w-0 flex-1">
                            <p className="font-caption text-[11px] text-outline uppercase font-semibold">Comment on this post</p>
                            <p className="text-[13px] text-on-surface font-semibold line-clamp-2 whitespace-pre-line mt-0.5">
                              {cap || 'Instagram post'}
                            </p>
                            <p className="text-[11px] text-on-surface-variant mt-1 flex items-center gap-2 flex-wrap">
                              {ts && <span>Posted {new Date(ts).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}</span>}
                              {link && (
                                <a href={link} target="_blank" rel="noreferrer" className="font-semibold text-primary hover:underline inline-flex items-center gap-0.5">
                                  View post <span className="material-symbols-outlined text-[13px]">open_in_new</span>
                                </a>
                              )}
                            </p>
                          </div>
                        </div>
                      );
                    })()}

                    {/* Inbound Comment */}
                    <div className="p-3.5 rounded-xl bg-surface-container-low text-on-surface font-body-sm text-body-sm leading-relaxed">
                      {activeThread.content}
                    </div>

                    {/* Existing Outbound Replies */}
                    {(activeThread.replies || []).map((r) => (
                      <div key={r.id} className="p-3.5 rounded-xl bg-primary-container text-on-primary font-body-sm text-body-sm leading-relaxed ml-6 shadow-xs">
                        <div className="text-[10px] opacity-80 mb-1 font-semibold">
                          {r.author_name || (r.is_ai_generated ? 'AI Assistant' : 'Staff')} • {formatTimestamp(r.sent_at)}
                        </div>
                        {r.reply_text}
                      </div>
                    ))}
                  </div>

                  {/* Reply Box & AI Suggester */}
                  <div className="space-y-2 pt-3 border-t border-outline-variant/20">
                    <div className="flex items-center justify-between">
                      <span className="font-label-sm text-label-sm text-outline uppercase font-semibold">Write Reply</span>
                      <button
                        type="button"
                        disabled={draftingAi || sendingReply}
                        onClick={handleAiSuggest}
                        className="inline-flex items-center gap-1 text-primary hover:underline font-label-sm text-label-sm font-bold disabled:opacity-50"
                      >
                        <span className="material-symbols-outlined text-[16px]">auto_awesome</span>
                        <span>{draftingAi ? 'Drafting with AI...' : 'Draft with AI'}</span>
                      </button>
                    </div>

                    <textarea
                      rows={3}
                      value={replyText}
                      onChange={(e) => setReplyText(e.target.value)}
                      placeholder="Write a reply..."
                      className="w-full p-3 rounded-xl border border-outline-variant/30 bg-surface-container-low/30 text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary"
                    />

                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        disabled={sendingReply || !replyText.trim()}
                        onClick={handleSendReply}
                        className="px-4 py-2 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-colors flex items-center gap-1.5 shadow-sm disabled:opacity-50"
                      >
                        <span>{sendingReply ? 'Sending...' : 'Send Reply'}</span>
                        <span className="material-symbols-outlined text-[16px]">send</span>
                      </button>
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
      </>
    </div>
  );
}
