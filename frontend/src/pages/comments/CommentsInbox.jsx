import PageHeader from '../../components/common/PageHeader';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams, Navigate } from 'react-router-dom';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import commentService, { formatCommentError } from '../../services/commentService';
import { formatAiError } from '../../services/aiService';
import { accountLabel } from '../../config/accountLabel';
import { resolveMediaUrl } from '../../services/contentService';
import { ChannelBrandIcon } from '../../config/channelsConfig';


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
  const clean = String(name || '').replace(/[^a-z0-9]/gi, '');
  return clean ? clean.slice(0, 2).toUpperCase() : '?';
}

function timeAgo(isoStr) {
  if (!isoStr) return '';
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return '';
  const sec = Math.max(0, (Date.now() - d.getTime()) / 1000);
  if (sec < 60) return 'just now';
  if (sec < 3600) return `${Math.floor(sec / 60)}m`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h`;
  if (sec < 172800) return 'Yesterday';
  if (sec < 604800) return `${Math.floor(sec / 86400)}d`;
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
}

const QUICK_REPLIES = ['Thank you! 😊', 'Check your DMs 📩', 'We\'ve sent you the details 🙌', 'Please DM us for more info 💬', 'Glad you like it! ❤️'];

function PostThumbnail({ src, sizeClass = 'w-14 h-14' }) {
  const [failed, setFailed] = React.useState(false);
  React.useEffect(() => { setFailed(false); }, [src]);
  if (!src || failed) {
    return (
      <div className={`${sizeClass} rounded-lg bg-surface-container flex items-center justify-center text-outline flex-shrink-0 border border-outline-variant/25`}>
        <span className="material-symbols-outlined text-[20px]">image</span>
      </div>
    );
  }
  return (
    <img
      src={src}
      alt="Post"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className={`${sizeClass} rounded-lg object-cover flex-shrink-0 border border-outline-variant/30 bg-surface-container`}
    />
  );
}

function Avatar({ src, name, size = 40 }) {
  const [bad, setBad] = React.useState(false);
  const style = { width: size, height: size };
  if (src && !bad) {
    return <img alt="" src={src} onError={() => setBad(true)} style={style} className="rounded-full object-cover flex-shrink-0" />;
  }
  return (
    <div style={style} className="rounded-full bg-gradient-to-br from-fuchsia-500/15 to-amber-400/20 text-primary font-bold text-xs flex items-center justify-center flex-shrink-0">
      {getInitials(name)}
    </div>
  );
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
  const [accountFilter, setAccountFilter] = useState(() => searchParams.get('account') || 'all');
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

  const [mobileDetail, setMobileDetail] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  // quietly refresh the inbox every 30 s (new comments, replies sent by Auto DM)
  useEffect(() => {
    const t = setInterval(() => {
      if (document.hidden) return;
      commentService.getComments(buildQueryParams()).then((data) => {
        const rows = Array.isArray(data?.results) ? data.results : Array.isArray(data) ? data : [];
        setThreads(rows);
        if (data?.counts) setCounts(data.counts);
      }).catch(() => {});
    }, 30000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter, accountFilter, searchTerm]);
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
      .then((map) => {
        if (cancelled) return;
        setPostPreviews((prev) => ({ ...prev, ...map }));
        // posts that were deleted: their comments were removed on the server, take them off the list too
        const gone = Object.values(map || {}).filter((p) => p?.missing).map((p) => String(p.id));
        if (gone.length) {
          setThreads((prev) => prev.filter((t) => !gone.includes(String(t.post_id))));
          showToast('Comments on a deleted post were removed', 'info');
          setReloadNonce((n) => n + 1);
        }
      })
      .catch(() => {});
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [threads]);
  const postOf = (t) => (t?.post_id ? postPreviews[t.post_id] : null) || {};
  const postImage = (t) => resolveMediaUrl(postOf(t).image || t?.post_thumbnail || '');
  const postMissing = (t) => Boolean(t?.post_id && postPreviews[t.post_id] && !postPreviews[t.post_id].caption
    && !postPreviews[t.post_id].image && !t.post_thumbnail);
  const isReplied = (t) => (t?.replies || []).length > 0 || t?.status === 'replied';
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
      setConfirmDelete(false);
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

  const FILTERS = [
    { id: 'all', label: 'All', icon: 'forum', count: counts.all || 0 },
    { id: 'unread', label: 'Needs reply', icon: 'mark_chat_unread', count: counts.unread || 0 },
    { id: 'inquiry', label: 'Questions', icon: 'help', count: counts.inquiry || 0 },
    { id: 'positive', label: 'Positive', icon: 'sentiment_satisfied', count: counts.positive || 0 },
    { id: 'neutral', label: 'Neutral', icon: 'chat_bubble', count: counts.neutral || 0 },
    { id: 'spam', label: 'Spam', icon: 'gpp_bad', count: counts.spam || 0 },
    { id: 'hidden', label: 'Hidden', icon: 'visibility_off', count: counts.hidden || 0 },
  ];
  const openThread = (item) => {
    setSelectedThreadId(item.id);
    setMobileDetail(true);
    setConfirmDelete(false);
    setReplyText(item.pending_suggestion?.text || '');
  };
  const handleLabel = (t) => `@${String(t?.author_username || t?.author_name || 'user').replace(/^@/, '')}`;

  return (
    <div className="flex flex-col w-full space-y-space-md">
      <PageHeader
        title="Community"
        subtitle="Every comment from your Instagram and Facebook accounts in one inbox. Reply in one click."
        actions={
          <button type="button" onClick={handleSyncComments} disabled={syncing}
            className="inline-flex items-center gap-1.5 h-10 px-4 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-on-surface text-sm font-semibold hover:bg-surface-container transition-colors cursor-pointer disabled:opacity-60">
            <span className={`material-symbols-outlined text-[18px] text-primary ${syncing ? 'animate-spin' : ''}`}>sync</span>
            {syncing ? 'Checking…' : 'Check for new comments'}
          </button>
        }
      />

      {errorMsg && (
        <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-800 text-sm flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="material-symbols-outlined text-[18px] text-red-600">error</span>
            <span>{errorMsg}</span>
          </div>
          <button type="button" onClick={triggerReload} className="text-xs font-bold underline shrink-0 cursor-pointer">Retry</button>
        </div>
      )}

      {/* Search, account and filter chips */}
      <div className="space-y-3">
        <div className="flex flex-col sm:flex-row gap-2">
          <div className="relative flex-1">
            <span className="material-symbols-outlined text-[18px] text-outline absolute left-3 top-1/2 -translate-y-1/2">search</span>
            <input type="text" value={searchTerm}
              onChange={(e) => { setLoading(true); setSearchTerm(e.target.value); }}
              placeholder="Search by name, comment text or post…"
              className="w-full h-10 pl-10 pr-3 rounded-xl bg-surface-container-lowest border border-outline-variant/40 text-sm text-on-surface focus:outline-none focus:border-primary" />
          </div>
          <select value={accountFilter}
            onChange={(e) => { setLoading(true); setAccountFilter(e.target.value); }}
            aria-label="Filter comments by account"
            className="h-10 px-3 rounded-xl bg-surface-container-lowest border border-outline-variant/40 text-sm font-semibold text-on-surface sm:w-64">
            <option value="all">All accounts</option>
            {accounts.map((acc) => (
              <option key={acc.id} value={String(acc.id)}>{accountLabel(acc)} · {acc.platform === 'instagram' ? 'Instagram' : 'Facebook'}</option>
            ))}
          </select>
        </div>
        <div className="flex gap-1.5 overflow-x-auto no-scrollbar pb-1">
          {FILTERS.map((f) => (
            <button key={f.id} type="button" onClick={() => { setLoading(true); setFilter(f.id); }}
              className={`flex-shrink-0 inline-flex items-center gap-1.5 h-9 px-3 rounded-full text-[13px] font-semibold border transition-colors cursor-pointer whitespace-nowrap ${filter === f.id
                ? 'bg-primary text-on-primary border-primary shadow-sm'
                : 'bg-surface-container-lowest text-on-surface border-outline-variant/40 hover:border-primary/50'}`}>
              <span className="material-symbols-outlined text-[17px]">{f.icon}</span>
              {f.label}
              <span className={`min-w-[20px] px-1.5 rounded-full text-[11px] ${filter === f.id ? 'bg-white/20' : 'bg-surface-container'}`}>{f.count}</span>
            </button>
          ))}
        </div>
      </div>

      {/* List + conversation */}
      <div className="grid grid-cols-1 lg:grid-cols-12 bg-surface-container-lowest rounded-2xl border border-outline-variant/30 shadow-sm overflow-hidden lg:h-[calc(100dvh-300px)] lg:min-h-[560px]">
        {/* Comment list */}
        <div className="lg:col-span-5 xl:col-span-4 lg:border-r border-outline-variant/20 overflow-y-auto overscroll-contain min-w-0">
          {loading ? (
            <div className="p-3 space-y-2">
              {[1, 2, 3, 4, 5].map((k) => (
                <div key={k} className="p-3 rounded-xl bg-surface-container-low/50 animate-pulse flex gap-3">
                  <div className="w-10 h-10 rounded-full bg-surface-container" />
                  <div className="flex-1 space-y-2"><div className="h-3 w-1/3 bg-surface-container rounded" /><div className="h-3 w-full bg-surface-container rounded" /></div>
                </div>
              ))}
            </div>
          ) : threads.length === 0 ? (
            <div className="p-10 text-center space-y-2 text-on-surface-variant">
              <span className="material-symbols-outlined text-[40px] text-outline block">{filter === 'unread' ? 'task_alt' : 'inbox'}</span>
              <p className="text-sm font-bold text-on-surface">{filter === 'unread' ? 'All caught up! 🎉' : 'No comments here'}</p>
              <p className="text-xs">{filter === 'unread' ? 'Every comment has a reply.' : 'New comments appear here automatically.'}</p>
            </div>
          ) : (
            <ul className="divide-y divide-outline-variant/15">
              {threads.map((item) => {
                const active = activeThread?.id === item.id;
                const replied = isReplied(item);
                return (
                  <li key={item.id}>
                    <button type="button" onClick={() => openThread(item)}
                      className={`w-full text-left px-4 py-3 flex items-start gap-3 transition-colors cursor-pointer border-l-[3px] ${active ? 'bg-primary/6 border-primary' : 'border-transparent hover:bg-surface-container-low/70'}`}>
                      <div className="relative">
                        <Avatar src={item.author_avatar} name={item.author_username || item.author_name} />
                        <span className="absolute -bottom-0.5 -right-0.5 rounded-full ring-2 ring-surface-container-lowest">
                          <ChannelBrandIcon platform={item.platform} size={14} rounded="rounded-full" />
                        </span>
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span className={`text-[13.5px] truncate ${item.status === 'unread' ? 'font-bold text-on-surface' : 'font-semibold text-on-surface'}`}>{handleLabel(item)}</span>
                          <span className="text-[11.5px] text-on-surface-variant shrink-0">· {timeAgo(item.external_created_at || item.created_at)}</span>
                          {item.status === 'unread' && <span className="ml-auto w-2 h-2 rounded-full bg-primary shrink-0" title="Needs reply" />}
                        </div>
                        <p className={`text-[13px] line-clamp-2 mt-0.5 ${item.status === 'unread' ? 'text-on-surface' : 'text-on-surface-variant'}`}>{item.content}</p>
                        <div className="mt-1.5 flex items-center gap-1.5 flex-wrap">
                          {replied ? (
                            <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-md bg-emerald-500/10 text-emerald-700 text-[10.5px] font-semibold">
                              <span className="material-symbols-outlined text-[12px]">done_all</span>Replied
                            </span>
                          ) : item.is_hidden ? (
                            <span className="px-1.5 py-0.5 rounded-md bg-surface-container text-on-surface-variant text-[10.5px] font-semibold">Hidden</span>
                          ) : (
                            <span className="px-1.5 py-0.5 rounded-md bg-amber-500/12 text-amber-800 text-[10.5px] font-semibold">Needs reply</span>
                          )}
                          {item.sentiment === 'inquiry' && <span className="px-1.5 py-0.5 rounded-md bg-sky-500/10 text-sky-700 text-[10.5px] font-semibold">Question</span>}
                          {item.sentiment === 'positive' && <span className="px-1.5 py-0.5 rounded-md bg-pink-500/10 text-pink-700 text-[10.5px] font-semibold">Positive</span>}
                          {item.sentiment === 'spam' && <span className="px-1.5 py-0.5 rounded-md bg-rose-500/10 text-rose-700 text-[10.5px] font-semibold">Spam</span>}
                          <span className="text-[10.5px] text-on-surface-variant truncate">on {String(item.account_handle || '').replace(/^@?/, '@')}</span>
                        </div>
                      </div>
                      {postImage(item) ? (
                        <PostThumbnail src={postImage(item)} sizeClass="w-11 h-11" />
                      ) : null}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {/* Conversation */}
        <div className={`${mobileDetail ? 'fixed inset-0 z-[60] bg-surface-container-lowest' : 'hidden'} lg:static lg:z-auto lg:flex lg:col-span-7 xl:col-span-8 flex-col min-w-0 min-h-0`}>
          {!activeThread ? (
            <div className="flex-1 flex flex-col items-center justify-center text-center text-on-surface-variant p-10">
              <span className="material-symbols-outlined text-[44px] text-outline mb-2">forum</span>
              <p className="text-sm font-semibold text-on-surface">Pick a comment to reply</p>
              <p className="text-xs max-w-xs mt-1">You'll see the post it was made on and can answer in one click.</p>
            </div>
          ) : (
            <div className="flex flex-col h-full min-h-0">
              {/* Header */}
              <div className="flex items-center gap-3 px-4 py-3 border-b border-outline-variant/20">
                <button type="button" onClick={() => setMobileDetail(false)} aria-label="Back to comments"
                  className="lg:hidden w-9 h-9 -ml-1 rounded-lg flex items-center justify-center text-on-surface hover:bg-surface-container cursor-pointer">
                  <span className="material-symbols-outlined text-[22px]">arrow_back</span>
                </button>
                <Avatar src={activeThread.author_avatar} name={activeThread.author_username || activeThread.author_name} size={38} />
                <div className="min-w-0 flex-1">
                  <p className="text-[14px] font-bold text-on-surface truncate">{handleLabel(activeThread)}</p>
                  <p className="text-[11.5px] text-on-surface-variant truncate flex items-center gap-1">
                    <ChannelBrandIcon platform={activeThread.platform} size={12} rounded="rounded-full" />
                    Commented on {String(activeThread.account_handle || '').replace(/^@?/, '@')} · {formatTimestamp(activeThread.external_created_at || activeThread.created_at)}
                  </p>
                </div>
                {!confirmDelete ? (
                  <div className="flex items-center gap-1 shrink-0">
                    {!activeThread.is_hidden && (
                      <button type="button" disabled={moderatingId === activeThread.id} onClick={() => handleHideComment(activeThread.id)}
                        title="Hide this comment on Instagram (only the person who wrote it still sees it)"
                        className="inline-flex items-center gap-1 h-9 px-2.5 rounded-lg text-[13px] font-semibold text-on-surface-variant hover:bg-surface-container cursor-pointer disabled:opacity-50">
                        <span className="material-symbols-outlined text-[18px]">visibility_off</span><span className="hidden sm:inline">Hide</span>
                      </button>
                    )}
                    <button type="button" disabled={moderatingId === activeThread.id} onClick={() => setConfirmDelete(true)}
                      title="Delete this comment"
                      className="inline-flex items-center gap-1 h-9 px-2.5 rounded-lg text-[13px] font-semibold text-rose-600 hover:bg-rose-500/8 cursor-pointer disabled:opacity-50">
                      <span className="material-symbols-outlined text-[18px]">delete</span><span className="hidden sm:inline">Delete</span>
                    </button>
                  </div>
                ) : (
                  <div className="flex items-center gap-1.5 shrink-0">
                    <span className="text-[12.5px] text-on-surface-variant hidden sm:inline">Delete comment?</span>
                    <button type="button" onClick={() => setConfirmDelete(false)} className="h-8 px-2.5 rounded-lg border border-outline-variant/50 text-[12.5px] font-semibold cursor-pointer">Cancel</button>
                    <button type="button" disabled={moderatingId === activeThread.id} onClick={() => handleDeleteComment(activeThread.id)}
                      className="h-8 px-2.5 rounded-lg bg-rose-600 text-white text-[12.5px] font-semibold cursor-pointer disabled:opacity-50">
                      {moderatingId === activeThread.id ? 'Deleting…' : 'Delete'}
                    </button>
                  </div>
                )}
              </div>

              {/* Post + conversation */}
              <div className="flex-1 overflow-y-auto overscroll-contain px-4 py-4 space-y-4 bg-surface-container-low/30">
                {(() => {
                  const img = postImage(activeThread);
                  const cap = postCaption(activeThread);
                  const link = postOf(activeThread).permalink;
                  const ts = postOf(activeThread).timestamp;
                  if (postMissing(activeThread)) {
                    return (
                      <div className="p-3 rounded-xl border border-dashed border-outline-variant/50 flex items-center gap-3 text-on-surface-variant">
                        <span className="material-symbols-outlined text-[22px]">hide_image</span>
                        <p className="text-[12.5px]">This post is no longer available (it may have been deleted).</p>
                      </div>
                    );
                  }
                  return (
                    <div className="p-3 rounded-xl bg-surface-container-lowest border border-outline-variant/25 flex items-center gap-3">
                      {img ? (
                        <a href={link || img} target="_blank" rel="noreferrer" className="flex-shrink-0">
                          <PostThumbnail src={img} sizeClass="w-14 h-14" />
                        </a>
                      ) : (
                        <PostThumbnail src="" sizeClass="w-14 h-14" />
                      )}
                      <div className="min-w-0 flex-1">
                        <p className="text-[10.5px] text-outline uppercase font-semibold tracking-wide">On this post</p>
                        <p className="text-[13px] text-on-surface line-clamp-2">{cap || 'Instagram post'}</p>
                        <p className="text-[11px] text-on-surface-variant mt-0.5 flex items-center gap-2 flex-wrap">
                          {ts && <span>Posted {new Date(ts).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}</span>}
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

                {/* Their comment */}
                <div className="flex items-end gap-2 max-w-[85%]">
                  <Avatar src={activeThread.author_avatar} name={activeThread.author_username || activeThread.author_name} size={28} />
                  <div>
                    <div className="px-3.5 py-2.5 rounded-2xl rounded-bl-md bg-surface-container-lowest border border-outline-variant/30 text-[14px] text-on-surface whitespace-pre-line">
                      {activeThread.content}
                    </div>
                    <p className="text-[10.5px] text-on-surface-variant mt-1 ml-1">{timeAgo(activeThread.external_created_at || activeThread.created_at)}</p>
                  </div>
                </div>

                {/* Your replies */}
                {(activeThread.replies || []).map((r) => (
                  <div key={r.id} className="flex flex-col items-end">
                    <div className="max-w-[85%] px-3.5 py-2.5 rounded-2xl rounded-br-md bg-primary text-on-primary text-[14px] whitespace-pre-line shadow-sm">
                      {r.reply_text}
                    </div>
                    <p className="text-[10.5px] text-on-surface-variant mt-1 mr-1">
                      {r.is_ai_generated ? 'AI reply' : (r.author_name ? `${r.author_name}` : 'You')} · {timeAgo(r.sent_at)}
                    </p>
                  </div>
                ))}
              </div>

              {/* Composer */}
              <div className="border-t border-outline-variant/20 p-3 space-y-2 bg-surface-container-lowest">
                <div className="flex flex-wrap gap-1.5">
                  <button type="button" disabled={draftingAi || sendingReply} onClick={handleAiSuggest}
                    className="flex-shrink-0 inline-flex items-center gap-1 h-8 px-3 rounded-full bg-primary/10 text-primary text-[12.5px] font-semibold hover:bg-primary/15 cursor-pointer disabled:opacity-50">
                    <span className="material-symbols-outlined text-[15px]">auto_awesome</span>{draftingAi ? 'Writing…' : 'Write with AI'}
                  </button>
                  {QUICK_REPLIES.map((q) => (
                    <button key={q} type="button" onClick={() => setReplyText(q)}
                      className="flex-shrink-0 h-8 px-3 rounded-full border border-outline-variant/40 text-[12.5px] text-on-surface hover:border-primary/50 hover:bg-primary/5 cursor-pointer whitespace-nowrap">
                      {q}
                    </button>
                  ))}
                </div>
                <div className="flex items-end gap-2">
                  <textarea rows={2} value={replyText}
                    onChange={(e) => setReplyText(e.target.value)}
                    onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); handleSendReply(); } }}
                    placeholder={`Reply to ${handleLabel(activeThread)}…`}
                    className="flex-1 min-h-[44px] max-h-40 p-3 rounded-xl border border-outline-variant/40 bg-surface-container-low/40 text-on-surface text-sm focus:outline-none focus:border-primary resize-y" />
                  <button type="button" disabled={sendingReply || !replyText.trim()} onClick={handleSendReply}
                    className="h-11 px-4 rounded-xl bg-primary text-on-primary text-sm font-semibold hover:opacity-95 flex items-center gap-1.5 shadow-sm disabled:opacity-50 cursor-pointer">
                    <span className="material-symbols-outlined text-[18px]">send</span>
                    <span className="hidden sm:inline">{sendingReply ? 'Sending…' : 'Reply'}</span>
                  </button>
                </div>
                <p className="text-[11px] text-on-surface-variant">The reply is posted publicly under the comment on {activeThread.platform === 'facebook' ? 'Facebook' : 'Instagram'} · Ctrl + Enter to send</p>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
