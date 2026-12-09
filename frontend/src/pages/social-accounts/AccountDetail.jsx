import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { NavLink, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import api from '../../services/api';
import socialService from '../../services/socialService';
import schedulingService from '../../services/schedulingService';
import { resolveMediaUrl } from '../../services/contentService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon } from '../../config/channelsConfig';
import { initialsAvatar } from '../../config/avatar';

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

const TABS = [
  { id: 'overview', label: 'Overview', icon: 'space_dashboard' },
  { id: 'queue', label: 'Queue', icon: 'schedule', countKey: 'upcoming' },
  { id: 'posts', label: 'Posts', icon: 'grid_view', countKey: 'posts' },
  { id: 'comments', label: 'Comments', icon: 'forum', countKey: 'comments_unread' },
  { id: 'details', label: 'Account details', icon: 'badge' },
];

const fmt = (n) => {
  const v = Number(n || 0);
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 10_000) return `${Math.round(v / 1000)}K`;
  if (v >= 1000) return `${(v / 1000).toFixed(1)}K`;
  return v.toLocaleString();
};

const fmtDate = (iso, withTime = true) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return d.toLocaleString(undefined, {
    weekday: 'short', month: 'short', day: 'numeric',
    ...(withTime ? { hour: 'numeric', minute: '2-digit' } : {}),
  });
};

const SENTIMENT_STYLE = {
  positive: 'bg-emerald-500/12 text-emerald-700',
  negative: 'bg-rose-500/12 text-rose-700',
  inquiry: 'bg-sky-500/12 text-sky-700',
  spam: 'bg-amber-500/15 text-amber-700',
  neutral: 'bg-surface-container text-on-surface-variant',
};

function Stat({ icon, label, value, hint }) {
  return (
    <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
      <div className="flex items-center gap-2 text-xs font-medium text-on-surface-variant">
        <span className="material-symbols-outlined text-[17px] text-primary">{icon}</span>
        {label}
      </div>
      <div className="mt-1.5 text-2xl font-bold text-on-surface tabular-nums">{value}</div>
      {hint && <div className="text-[11px] text-on-surface-variant mt-0.5">{hint}</div>}
    </div>
  );
}

function PostRow({ row, mode, onRetry, onDelete, busy }) {
  const media = row.media_url ? resolveMediaUrl(row.media_url) : '';
  return (
    <div className="flex gap-3 p-3 rounded-xl border border-outline-variant/30 bg-surface-container-lowest hover:border-outline-variant/60 transition-colors">
      <div className="w-16 h-16 rounded-lg bg-surface-container flex-shrink-0 overflow-hidden flex items-center justify-center">
        {media ? (
          row.media_type === 'video'
            ? <video src={media} className="w-full h-full object-cover" muted />
            : <img src={media} alt="" className="w-full h-full object-cover" />
        ) : (
          <span className="material-symbols-outlined text-on-surface-variant/60">
            {row.post_type === 'reel' ? 'movie' : 'image'}
          </span>
        )}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 text-[11px] text-on-surface-variant">
          <span className="px-1.5 py-0.5 rounded bg-surface-container font-semibold uppercase tracking-wide">
            {row.post_type || 'post'}
          </span>
          <span className="flex items-center gap-1">
            <span className="material-symbols-outlined text-[14px]">{mode === 'sent' ? 'check_circle' : 'schedule'}</span>
            {mode === 'sent' ? `Published ${fmtDate(row.published_at)}` : fmtDate(row.scheduled_at)}
          </span>
          {row.status === 'failed' && <span className="text-rose-600 font-semibold">Failed</span>}
        </div>
        <p className="mt-1 text-sm text-on-surface line-clamp-2">{row.caption || <i className="text-on-surface-variant">No caption</i>}</p>
        {mode === 'sent' && (
          <div className="mt-1.5 flex items-center gap-3.5 text-xs text-on-surface-variant tabular-nums">
            <span title="Likes" className="flex items-center gap-1"><span className="material-symbols-outlined text-[14px]">favorite</span>{fmt(row.stats?.likes)}</span>
            <span title="Comments" className="flex items-center gap-1"><span className="material-symbols-outlined text-[14px]">chat_bubble</span>{fmt(row.stats?.comments)}</span>
            <span title="Reach" className="flex items-center gap-1"><span className="material-symbols-outlined text-[14px]">visibility</span>{fmt(row.stats?.reach)}</span>
            <span title="Saves" className="flex items-center gap-1"><span className="material-symbols-outlined text-[14px]">bookmark</span>{fmt(row.stats?.saves)}</span>
            {row.permalink && (
              <a href={row.permalink} target="_blank" rel="noreferrer" className="ml-auto text-primary font-semibold hover:underline">View post</a>
            )}
          </div>
        )}
        {row.error && <p className="mt-1 text-xs text-rose-600">{row.error}</p>}
        {row.status === 'failed' && row.schedule_id && (onRetry || onDelete) && (
          <div className="mt-2 flex items-center gap-2">
            {onRetry && (
              <button type="button" disabled={busy} onClick={() => onRetry(row)}
                className="h-8 px-3 rounded-lg bg-primary text-on-primary text-xs font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-50">
                <span className={`material-symbols-outlined text-[16px] ${busy ? 'animate-spin' : ''}`}>{busy ? 'progress_activity' : 'refresh'}</span>
                {busy ? 'Publishing…' : 'Retry now'}
              </button>
            )}
            {onDelete && (
              <button type="button" disabled={busy} onClick={() => onDelete(row)}
                className="h-8 px-3 rounded-lg text-rose-600 hover:bg-rose-500/8 text-xs font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-50">
                <span className="material-symbols-outlined text-[16px]">delete</span>
                Delete
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function Empty({ icon, title, action }) {
  return (
    <div className="py-12 text-center rounded-2xl border border-dashed border-outline-variant/50">
      <span className="material-symbols-outlined text-[34px] text-on-surface-variant/50">{icon}</span>
      <p className="mt-2 text-sm text-on-surface-variant">{title}</p>
      {action}
    </div>
  );
}

const POST_STATS = [
  ['views', 'visibility', 'Views'],
  ['likes', 'favorite', 'Likes'],
  ['comments', 'chat_bubble', 'Comments'],
  ['shares', 'send', 'Shares'],
  ['saves', 'bookmark', 'Saves'],
  ['reach', 'groups', 'Accounts reached'],
];

const KIND_ICON = { reel: 'movie', story: 'auto_stories', carousel: 'collections', video: 'play_circle' };

function PostThumb({ item, compact = false, fit = 'cover' }) {
  const [broken, setBroken] = useState(false);
  const src = item.thumbnail ? resolveMediaUrl(item.thumbnail) : '';
  if (!src || broken) {
    return (
      <div className="w-full h-full flex items-center justify-center p-3 bg-gradient-to-br from-surface-container to-surface-container-high">
        {item.caption && !compact
          ? <p className="text-[12px] text-on-surface-variant line-clamp-5 text-center">{item.caption}</p>
          : <span className="material-symbols-outlined text-[30px] text-on-surface-variant/50">image</span>}
      </div>
    );
  }
  if (fit === 'contain') {
    // Whole photo visible; the empty space is filled with a soft blurred copy of it.
    return (
      <div className="relative w-full h-full overflow-hidden">
        <img src={src} alt="" aria-hidden="true" referrerPolicy="no-referrer" className="absolute inset-0 w-full h-full object-cover scale-110 blur-2xl opacity-60" />
        <img src={src} alt="" referrerPolicy="no-referrer" onError={() => setBroken(true)} className="relative w-full h-full object-contain" />
      </div>
    );
  }
  return <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)} className="w-full h-full object-cover" />;
}

/** All posts on the account (from Instagram/Facebook), admins can delete. */
function AccountPosts({ accountId, platform, handle, onChanged, onAboutAccount }) {
  const { showToast } = useToast();
  const [items, setItems] = useState([]);
  const [next, setNext] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState('');
  const [canDelete, setCanDelete] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState('');
  const [selected, setSelected] = useState(null);
  const [insightsError, setInsightsError] = useState('');
  const [loadingStats, setLoadingStats] = useState(false);
  const [menuFor, setMenuFor] = useState(null);
  const [editFor, setEditFor] = useState(null);
  const [editText, setEditText] = useState('');
  const [aboutFor, setAboutFor] = useState(null);
  const [working, setWorking] = useState(false);
  const isIgPlatform = platform === 'instagram';

  const patchItem = (id, changes) => {
    setItems((prev) => prev.map((i) => (i.id === id ? { ...i, ...changes } : i)));
    setSelected((sel) => (sel && sel.id === id ? { ...sel, ...changes } : sel));
  };

  const copyText = async (text, okMsg) => {
    try {
      await navigator.clipboard.writeText(text);
      showToast(okMsg, 'success');
    } catch {
      showToast('Could not copy. Your browser blocked the clipboard.', 'error');
    }
  };

  const embedCode = (it) => (isIgPlatform
    ? `<blockquote class="instagram-media" data-instgrm-permalink="${it.permalink}" data-instgrm-version="14"></blockquote><script async src="https://www.instagram.com/embed.js"></script>`
    : `<iframe src="https://www.facebook.com/plugins/post.php?href=${encodeURIComponent(it.permalink)}&show_text=true&width=500" width="500" height="600" style="border:none;overflow:hidden" scrolling="no" frameborder="0" allowfullscreen="true"></iframe>`);

  const toggleComments = async (it) => {
    const next = it.comments_enabled === false;
    setWorking(true);
    try {
      await api.patch(`/api/accounts/${accountId}/media/${encodeURIComponent(it.id)}/`, { comments_enabled: next });
      patchItem(it.id, { comments_enabled: next });
      showToast(next ? 'Commenting turned on' : 'Commenting turned off', 'success');
    } catch (e) {
      showToast(e?.response?.data?.detail || 'Could not change commenting', 'error');
    } finally {
      setWorking(false);
    }
  };

  const saveCaption = async () => {
    if (!editFor) return;
    setWorking(true);
    try {
      await api.patch(`/api/accounts/${accountId}/media/${encodeURIComponent(editFor.id)}/`, { caption: editText });
      patchItem(editFor.id, { caption: editText });
      showToast('Post updated', 'success');
      setEditFor(null);
    } catch (e) {
      showToast(e?.response?.data?.detail || 'Could not update the post', 'error');
    } finally {
      setWorking(false);
    }
  };

  const openLink = (url) => window.open(url, '_blank', 'noopener,noreferrer');

  const menuItems = (it) => {
    const list = [];
    const run = (fn) => () => { setMenuFor(null); fn(); };
    if (canDelete) list.push({ label: 'Delete', danger: true, onClick: run(() => setConfirm(it)) });
    if (canDelete) {
      if (it.can_edit_caption) list.push({ label: 'Edit', onClick: run(() => { setEditText(it.caption || ''); setEditFor(it); }) });
      else if (it.permalink) list.push({ label: 'Edit on Instagram', hint: "Instagram doesn't let apps edit captions", onClick: run(() => openLink(it.permalink)) });
      if (isIgPlatform && it.permalink) list.push({ label: 'Hide like count to others', hint: 'Opens the post on Instagram', onClick: run(() => openLink(it.permalink)) });
      if (isIgPlatform) list.push({ label: it.comments_enabled === false ? 'Turn on commenting' : 'Turn off commenting', onClick: run(() => toggleComments(it)) });
    }
    list.push({ label: 'View insights', onClick: run(() => setSelected(it)) });
    if (it.permalink) {
      list.push({ label: 'Go to post', onClick: run(() => openLink(it.permalink)) });
      list.push({
        label: 'Share to…',
        onClick: run(async () => {
          if (navigator.share) {
            try { await navigator.share({ title: handle, text: (it.caption || '').slice(0, 100), url: it.permalink }); } catch { /* cancelled */ }
          } else {
            copyText(it.permalink, 'Link copied. Paste it anywhere to share.');
          }
        }),
      });
      list.push({ label: 'Copy link', onClick: run(() => copyText(it.permalink, 'Link copied')) });
      list.push({ label: 'Embed', onClick: run(() => copyText(embedCode(it), 'Embed code copied. Paste it into your website.')) });
    }
    list.push({ label: 'About this account', onClick: run(() => { setSelected(null); onAboutAccount?.(); }) });
    list.push({ label: 'About this post', onClick: run(() => setAboutFor(it)) });
    return list;
  };

  // Views / reach / saves / shares arrive after the posts (one batch call per page).
  const loadStats = useCallback(async (list) => {
    if (platform !== 'instagram') return;
    const ids = list.filter((i) => i.views == null && i.reach == null && !String(i.id).startsWith('target-')).map((i) => i.id);
    if (!ids.length) return;
    setLoadingStats(true);
    try {
      const res = await api.get(`/api/accounts/${accountId}/media/insights/`, { params: { ids: ids.join(',') } });
      const map = res.data?.insights || {};
      setItems((prev) => prev.map((it) => {
        const v = map[it.id];
        return v ? { ...it, views: v.views ?? it.views, reach: v.reach ?? it.reach, shares: v.shares ?? it.shares, saves: v.saved ?? it.saves } : it;
      }));
      setSelected((sel) => {
        const v = sel && map[sel.id];
        return v ? { ...sel, views: v.views ?? sel.views, reach: v.reach ?? sel.reach, shares: v.shares ?? sel.shares, saves: v.saved ?? sel.saves } : sel;
      });
      if (res.data?.error) setInsightsError(res.data.error);
    } catch {
      /* numbers are optional: the posts still show */
    } finally {
      setLoadingStats(false);
    }
  }, [accountId, platform]);
  const where = platform === 'facebook' ? 'Facebook' : 'Instagram';

  const [order, setOrder] = useState('newest');
  const fetchPage = useCallback(async (after) => {
    const params = {};
    if (after) params.after = after;
    if (order === 'oldest') params.order = 'oldest';
    const res = await api.get(`/api/accounts/${accountId}/media/`, { params, timeout: order === 'oldest' ? 180000 : undefined });
    return res.data;
  }, [accountId, order]);

  const sortBar = (
    <div className="flex items-center justify-between gap-2 flex-wrap">
      <span className="text-[12px] text-on-surface-variant">
        {order === 'oldest' ? 'Showing the first posts first' : 'Showing the latest posts first'}
      </span>
      <div className="inline-flex p-0.5 rounded-lg bg-surface-container border border-outline-variant/30" role="group" aria-label="Sort posts">
        {[
          { id: 'newest', label: 'Newest first', icon: 'arrow_downward' },
          { id: 'oldest', label: 'Oldest first', icon: 'arrow_upward' },
        ].map((o) => (
          <button key={o.id} type="button" aria-pressed={order === o.id} onClick={() => setOrder(o.id)} disabled={loading}
            className={`px-3 py-1.5 rounded-md text-xs font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-60 ${order === o.id ? 'bg-surface-container-lowest text-primary shadow-xs' : 'text-on-surface-variant hover:text-on-surface'}`}>
            <span className="material-symbols-outlined text-[15px]">{o.icon}</span>{o.label}
          </button>
        ))}
      </div>
    </div>
  );

  useEffect(() => {
    let off = false;
    setLoading(true); setError(''); setItems([]); setNext(null);
    fetchPage(null)
      .then((d) => {
        if (off) return;
        setItems(d.items || []); setNext(d.next || null); setCanDelete(Boolean(d.can_delete));
        if (order === 'oldest' && d.source === 'meta' && d.total_loaded === undefined) {
          showToast('Oldest first needs the latest backend. Stop the backend and start it again, then reload.', 'error');
        }
        setInsightsError(d.insights_error || '');
        loadStats(d.items || []);
      })
      .catch((e) => { if (!off) setError(e?.response?.data?.detail || `Could not load posts from ${where}.`); })
      .finally(() => { if (!off) setLoading(false); });
    return () => { off = true; };
  }, [fetchPage, where]); // eslint-disable-line react-hooks/exhaustive-deps

  const loadMore = async () => {
    setLoadingMore(true);
    try {
      const d = await fetchPage(next);
      setItems((prev) => [...prev, ...(d.items || []).filter((i) => !prev.some((p) => p.id === i.id))]);
      setNext(d.next || null);
      loadStats(d.items || []);
    } catch (e) {
      showToast(e?.response?.data?.detail || 'Could not load more posts', 'error');
    } finally {
      setLoadingMore(false);
    }
  };

  const doDelete = async () => {
    if (!confirm) return;
    setDeleteError('');
    setDeleting(true);
    try {
      const res = await api.delete(`/api/accounts/${accountId}/media/${encodeURIComponent(confirm.id)}/`);
      setItems((prev) => prev.filter((i) => i.id !== confirm.id));
      const flows = res?.data?.flows || {};
      const extra = flows.deleted ? ` · ${flows.deleted} Auto DM flow${flows.deleted > 1 ? 's' : ''} for this post removed`
        : flows.updated ? ' · removed from its Auto DM flow' : '';
      showToast(`Post deleted from ${where}${extra}`, 'success');
      setConfirm(null);
      setSelected(null);
      onChanged?.();
    } catch (e) {
      setDeleteError(e?.response?.data?.detail || 'Could not delete this post');
    } finally {
      setDeleting(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-3">
        {sortBar}
        {order === 'oldest' && (
          <p className="flex items-center gap-1.5 text-[12px] text-on-surface-variant">
            <span className="material-symbols-outlined text-[15px] animate-spin">progress_activity</span>
            Finding your first posts… {where} lists newest first, so big accounts take a few seconds.
          </p>
        )}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
          {Array.from({ length: 8 }).map((_, i) => <div key={i} className="aspect-square rounded-xl bg-surface-container animate-pulse" />)}
        </div>
      </div>
    );
  }
  if (error) {
    return <div className="space-y-3">{sortBar}<Empty icon="error" title={error} /></div>;
  }
  if (!items.length) {
    return <Empty icon="photo_library" title={`No posts on this ${where} account yet.`} />;
  }

  return (
    <div className="space-y-4">
      {sortBar}
      {loadingStats && (
        <p className="flex items-center gap-1.5 text-[12px] text-on-surface-variant">
          <span className="material-symbols-outlined text-[15px] animate-spin">progress_activity</span>
          Loading views, reach, shares and saves…
        </p>
      )}
      {insightsError && (
        <div className="flex items-start gap-2.5 p-3 rounded-xl bg-amber-50 border border-amber-200 text-[13px] text-amber-900">
          <span className="material-symbols-outlined text-[18px] text-amber-600">info</span>
          <span>
            <b>Views, reach, shares and saves aren&apos;t available.</b> {where} said: “{insightsError}”.
            {' '}Fix: add the permission to the Meta login configuration, then Manage All Accounts → Connect channel and connect this account again.
          </span>
        </div>
      )}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
        {items.map((it) => {
          const kindIcon = KIND_ICON[it.kind] || KIND_ICON[it.media_type];
          return (
            <div key={it.id} className="group rounded-xl border border-outline-variant/35 bg-surface-container-lowest overflow-hidden flex flex-col">
              <div className="relative aspect-square bg-surface-container">
                <button type="button" onClick={() => setSelected(it)} className="w-full h-full cursor-pointer" aria-label="Open post details">
                  <PostThumb item={it} />
                </button>
                {kindIcon && (
                  <span className="absolute top-2 left-2 w-7 h-7 rounded-full bg-black/45 text-white flex items-center justify-center" title={it.kind === 'reel' ? 'Reel' : it.media_type}>
                    <span className="material-symbols-outlined text-[16px]">{kindIcon}</span>
                  </span>
                )}
                {it.via_app && (
                  <span className="absolute top-2 right-2 px-1.5 py-0.5 rounded-md bg-white/90 text-[10px] font-bold text-primary shadow-sm">SocialSync</span>
                )}
                <button
                  type="button"
                  onClick={() => setMenuFor(it)}
                  className="absolute bottom-2 right-2 w-8 h-8 rounded-full bg-white/95 text-on-surface shadow-md flex items-center justify-center cursor-pointer hover:bg-white"
                  title="More options"
                  aria-label="More options"
                >
                  <span className="material-symbols-outlined text-[20px]">more_horiz</span>
                </button>
                {it.comments_enabled === false && (
                  <span className="absolute bottom-2 left-2 px-1.5 py-0.5 rounded-md bg-black/55 text-white text-[10px] font-semibold flex items-center gap-0.5" title="Commenting is off">
                    <span className="material-symbols-outlined text-[13px]">comments_disabled</span>Comments off
                  </span>
                )}
              </div>
              <div className="p-2.5 flex-1 flex flex-col gap-1.5">
                <p className="text-[12.5px] text-on-surface line-clamp-2 min-h-[34px]">
                  {it.caption || <i className="text-on-surface-variant">No caption</i>}
                </p>
                <div className="mt-auto flex items-center gap-x-2.5 gap-y-1 flex-wrap text-[11.5px] text-on-surface-variant tabular-nums">
                  {POST_STATS.filter(([k]) => k !== 'reach' && it[k] != null).map(([k, icon, label]) => (
                    <span key={k} className="flex items-center gap-0.5" title={label}>
                      <span className="material-symbols-outlined text-[14px]">{icon}</span>{fmt(it[k])}
                    </span>
                  ))}
                </div>
                <div className="flex items-center text-[11px] text-on-surface-variant">
                  <span className="truncate">{fmtDate(it.timestamp, false)}</span>
                  <button type="button" onClick={() => setSelected(it)} className="ml-auto mr-2 text-primary font-semibold hover:underline cursor-pointer">Details</button>
                  {it.permalink && (
                    <a href={it.permalink} target="_blank" rel="noreferrer" className="text-primary hover:opacity-80" title={`Open on ${where}`}>
                      <span className="material-symbols-outlined text-[16px]">open_in_new</span>
                    </a>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {next && (
        <div className="flex justify-center">
          <button type="button" onClick={loadMore} disabled={loadingMore}
            className="h-10 px-5 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-sm font-semibold hover:bg-surface-container cursor-pointer disabled:opacity-60">
            {loadingMore ? 'Loading…' : 'Load more posts'}
          </button>
        </div>
      )}

      {selected && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/60" onClick={() => setSelected(null)} />
          <div role="dialog" aria-modal="true"
            className="relative w-full max-w-4xl md:h-[min(620px,88vh)] max-h-[92vh] rounded-2xl bg-surface-container-lowest shadow-2xl overflow-hidden flex flex-col md:flex-row">
            {/* Media */}
            <div className="md:flex-[1.15] bg-black flex items-center justify-center h-[300px] md:h-auto">
              <PostThumb item={selected} fit="contain" />
            </div>

            {/* Details */}
            <div className="md:flex-1 min-w-0 min-h-0 flex flex-col">
              <div className="flex items-center gap-3 px-5 py-3.5 border-b border-outline-variant/30">
                <ChannelBrandIcon platform={platform} size={34} rounded="rounded-full" />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-bold text-on-surface truncate">{handle}</p>
                  <p className="text-xs text-on-surface-variant flex items-center gap-1.5 flex-wrap">
                    <span>{selected.kind === 'reel' ? 'Reel' : 'Post'} · {fmtDate(selected.timestamp)}</span>
                    {selected.via_app && <span className="px-1.5 py-px rounded bg-primary/10 text-primary text-[10px] font-bold">SocialSync</span>}
                    {selected.comments_enabled === false && <span className="px-1.5 py-px rounded bg-surface-container text-[10px] font-semibold">Comments off</span>}
                  </p>
                </div>
                <button type="button" onClick={() => setMenuFor(selected)} className="w-9 h-9 rounded-full hover:bg-surface-container flex items-center justify-center cursor-pointer" aria-label="More options">
                  <span className="material-symbols-outlined text-[20px]">more_horiz</span>
                </button>
                <button type="button" onClick={() => setSelected(null)} className="w-9 h-9 rounded-full hover:bg-surface-container flex items-center justify-center cursor-pointer" aria-label="Close">
                  <span className="material-symbols-outlined text-[20px]">close</span>
                </button>
              </div>

              <div className="flex-1 min-h-0 overflow-y-auto px-5 py-4 space-y-4">
                <div className="grid grid-cols-3 gap-px rounded-xl border border-outline-variant/30 bg-outline-variant/30 overflow-hidden">
                  {POST_STATS.map(([k, icon, label]) => (
                    <div key={k} className="px-2 py-3 text-center bg-surface-container-lowest">
                      <p className="flex items-center justify-center gap-1 text-[17px] font-bold text-on-surface tabular-nums">
                        <span className="material-symbols-outlined text-[16px] text-primary">{icon}</span>
                        {selected[k] != null ? fmt(selected[k]) : <span className="text-on-surface-variant/60">—</span>}
                      </p>
                      <p className="mt-0.5 text-[11px] text-on-surface-variant">{label}</p>
                    </div>
                  ))}
                </div>
                {POST_STATS.some(([k]) => selected[k] == null) && (
                  <p className="-mt-2 text-[11px] text-on-surface-variant">— = {where} doesn&apos;t share this number for this post yet.</p>
                )}

                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-on-surface-variant mb-1.5">Caption</p>
                  <p className="text-[13.5px] leading-relaxed text-on-surface whitespace-pre-line break-words">
                    {selected.caption || <i className="text-on-surface-variant">No caption</i>}
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2 px-5 py-3 border-t border-outline-variant/30 bg-surface-container-low/40">
                {selected.permalink && (
                  <a href={selected.permalink} target="_blank" rel="noreferrer"
                    className="h-10 px-4 rounded-lg bg-primary text-on-primary text-sm font-semibold hover:opacity-95 inline-flex items-center gap-1.5">
                    <span className="material-symbols-outlined text-[17px]">open_in_new</span>Open on {where}
                  </a>
                )}
                {canDelete && (
                  <button type="button" onClick={() => setConfirm(selected)}
                    className="ml-auto h-10 px-4 rounded-lg border border-rose-200 text-rose-600 hover:bg-rose-50 text-sm font-semibold inline-flex items-center gap-1.5 cursor-pointer">
                    <span className="material-symbols-outlined text-[17px]">delete</span>Delete
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {menuFor && (
        <div className="fixed inset-0 z-[105] flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/55" onClick={() => setMenuFor(null)} />
          <div role="menu" className="relative w-full max-w-[400px] rounded-2xl bg-surface-container-lowest shadow-2xl overflow-hidden divide-y divide-outline-variant/30">
            {menuItems(menuFor).map((m) => (
              <button key={m.label} type="button" role="menuitem" onClick={m.onClick} disabled={working}
                className={`w-full px-4 py-3 text-center text-[14px] cursor-pointer hover:bg-surface-container-low disabled:opacity-50 ${m.danger ? 'text-rose-600 font-bold' : 'text-on-surface'}`}>
                {m.label}
                {m.hint && <span className="block text-[11px] text-on-surface-variant font-normal">{m.hint}</span>}
              </button>
            ))}
            <button type="button" onClick={() => setMenuFor(null)} className="w-full px-4 py-3 text-center text-[14px] text-on-surface cursor-pointer hover:bg-surface-container-low">Cancel</button>
          </div>
        </div>
      )}

      {editFor && (
        <div className="fixed inset-0 z-[110] flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/45" onClick={working ? undefined : () => setEditFor(null)} />
          <div role="dialog" aria-modal="true" className="relative w-full max-w-lg rounded-2xl bg-surface-container-lowest shadow-xl p-5 space-y-3">
            <h3 className="text-base font-bold text-on-surface">Edit post</h3>
            <textarea rows={7} value={editText} onChange={(e) => setEditText(e.target.value)}
              className="w-full p-3 rounded-xl border border-outline-variant/50 text-[14px] text-on-surface focus:outline-none focus:border-primary" />
            <div className="flex justify-end gap-2">
              <button type="button" disabled={working} onClick={() => setEditFor(null)} className="h-10 px-4 rounded-lg border border-outline-variant/50 text-sm font-semibold hover:bg-surface-container cursor-pointer">Cancel</button>
              <button type="button" disabled={working} onClick={saveCaption} className="h-10 px-4 rounded-lg bg-primary text-on-primary text-sm font-semibold cursor-pointer disabled:opacity-60">
                {working ? 'Saving…' : 'Save'}
              </button>
            </div>
          </div>
        </div>
      )}

      {aboutFor && (
        <div className="fixed inset-0 z-[110] flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/45" onClick={() => setAboutFor(null)} />
          <div role="dialog" aria-modal="true" className="relative w-full max-w-sm rounded-2xl bg-surface-container-lowest shadow-xl p-5">
            <h3 className="text-base font-bold text-on-surface">About this post</h3>
            <dl className="mt-3 space-y-2 text-[13px]">
              {[
                ['Account', handle],
                ['Posted', fmtDate(aboutFor.timestamp)],
                ['Type', aboutFor.kind === 'reel' ? 'Reel' : aboutFor.media_type === 'carousel' ? 'Carousel post' : aboutFor.media_type === 'video' ? 'Video post' : 'Photo post'],
                ['Published from', aboutFor.via_app ? 'SocialSync' : `${where} app / website`],
                ...(isIgPlatform ? [['Commenting', aboutFor.comments_enabled === false ? 'Off' : 'On']] : []),
                ['Post ID', aboutFor.id],
              ].map(([k, v]) => (
                <div key={k} className="flex justify-between gap-4">
                  <dt className="text-on-surface-variant">{k}</dt>
                  <dd className="font-medium text-on-surface text-right break-all">{v}</dd>
                </div>
              ))}
            </dl>
            <div className="mt-4 flex justify-end">
              <button type="button" onClick={() => setAboutFor(null)} className="h-9 px-4 rounded-lg border border-outline-variant/50 text-sm font-semibold hover:bg-surface-container cursor-pointer">Close</button>
            </div>
          </div>
        </div>
      )}

      {confirm && (
        <div className="fixed inset-0 z-[110] flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/45" onClick={deleting ? undefined : () => { setConfirm(null); setDeleteError(''); }} />
          <div role="dialog" aria-modal="true" className="relative w-full max-w-sm rounded-2xl bg-surface-container-lowest shadow-xl p-5">
            <div className="flex gap-3">
              <div className="w-16 h-16 rounded-lg overflow-hidden bg-surface-container shrink-0"><PostThumb item={confirm} compact /></div>
              <div className="min-w-0">
                <h3 className="text-base font-bold text-on-surface">Delete this post from {where}?</h3>
                <p className="mt-1 text-[13px] text-on-surface-variant">
                  It will be removed from {handle} on {where} for everyone. This can&apos;t be undone.
                </p>
              </div>
            </div>
            {deleteError && (
              <p role="alert" className="mt-3 p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-[12.5px] leading-snug text-rose-700">{deleteError}</p>
            )}
            <div className="mt-5 flex justify-end gap-2">
              <button type="button" disabled={deleting} onClick={() => { setConfirm(null); setDeleteError(''); }} className="h-10 px-4 rounded-lg border border-outline-variant/50 text-sm font-semibold hover:bg-surface-container cursor-pointer">Cancel</button>
              <button type="button" disabled={deleting} onClick={doDelete} className="h-10 px-4 rounded-lg bg-rose-600 text-white text-sm font-semibold hover:bg-rose-700 cursor-pointer disabled:opacity-60 inline-flex items-center gap-1.5">
                {deleting && <span className="material-symbols-outlined text-[17px] animate-spin">progress_activity</span>}
                {deleting ? 'Deleting…' : 'Delete post'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function AccountDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const rawTab = params.get('tab') || 'overview';
  const tab = rawTab === 'sent' ? 'posts' : rawTab;
  const { accounts, fetchAccounts } = useSocialAccounts();
  const { showToast } = useToast();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [syncing, setSyncing] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await api.get(`/api/accounts/${id}/overview/`);
      setData(res.data);
    } catch (e) {
      setError(e?.response?.status === 404 ? 'This account is not connected to your workspace.' : 'Could not load this account.');
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => { load(); }, [load]);

  // Re-sync with Instagram/Facebook on mount only if the account hasn't been synced recently (> 5 min).
  const lastSyncedAt = data?.account?.last_synced_at;
  useEffect(() => {
    if (!data?.account) return undefined;
    const lastMs = lastSyncedAt ? new Date(lastSyncedAt).getTime() : 0;
    if (lastMs && Date.now() - lastMs < 5 * 60 * 1000) return undefined;
    let cancelled = false;
    socialService.syncAccount(id)
      .then((res) => {
        if (cancelled) return;
        if (res?.removed_posts) showToast(`${res.removed_posts} post(s) you deleted on Instagram were removed from Sent`, 'info');
        load();
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [id, Boolean(data?.account)]); // eslint-disable-line react-hooks/exhaustive-deps

  const acc = data?.account;
  const siblings = useMemo(() => accounts || [], [accounts]);
  const isIg = acc?.platform === 'instagram';
  const handle = acc ? (isIg ? `@${String(acc.username || '').replace(/^@/, '')}` : acc.display_name || acc.username) : '';
  const avatar = acc?.profile_picture_url || initialsAvatar(acc?.display_name || acc?.username || '?');

  const setTab = (t) => setParams(t === 'overview' ? {} : { tab: t }, { replace: true });

  const handleSync = async () => {
    setSyncing(true);
    try {
      const res = await socialService.syncAccount(id);
      showToast(res?.detail || 'Account refreshed from Meta', 'success');
      await Promise.all([load(), fetchAccounts?.()]);
    } catch {
      showToast('Could not refresh this account right now', 'error');
    } finally {
      setSyncing(false);
    }
  };

  const [busyId, setBusyId] = useState(null);
  const retryRow = async (row) => {
    setBusyId(row.target_id);
    try {
      const res = await schedulingService.retryScheduledPost(row.schedule_id);
      const bad = (res?.results || []).find((r) => r && r.success === false);
      showToast(bad ? (bad.error || 'Failed again — see the message on the post.') : 'Published! 🎉', bad ? 'error' : 'success');
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not retry this post.', 'error');
    } finally {
      setBusyId(null);
      load();
    }
  };
  const deleteRow = async (row) => {
    if (!window.confirm('Delete this failed post?')) return;
    setBusyId(row.target_id);
    try {
      await schedulingService.deleteScheduledPost(row.schedule_id, row.post_id);
      showToast('Deleted', 'success');
    } catch {
      showToast('Could not delete this post.', 'error');
    } finally {
      setBusyId(null);
      load();
    }
  };
  const retryAllFailed = async () => {
    const rows = (data?.failed || []).filter((r) => r.schedule_id);
    let ok = 0;
    for (const r of rows) {
      setBusyId(r.target_id);
      try {
        const res = await schedulingService.retryScheduledPost(r.schedule_id);
        if (!(res?.results || []).some((x) => x && x.success === false)) ok += 1;
      } catch {
        // keep going with the next post
      }
    }
    setBusyId(null);
    showToast(`${ok} of ${rows.length} failed posts published`, ok === rows.length ? 'success' : 'error');
    load();
  };
  const deleteAllFailed = async () => {
    const rows = (data?.failed || []).filter((r) => r.schedule_id);
    if (!rows.length || !window.confirm(`Delete all ${rows.length} failed posts?`)) return;
    for (const r of rows) {
      try { await schedulingService.deleteScheduledPost(r.schedule_id, r.post_id); } catch { /* next */ }
    }
    showToast('Failed posts deleted', 'success');
    load();
  };

  const createForAccount = () => navigate('/create-post', { state: { prefillAccountId: Number(id) } });

  if (loading && !data) {
    return (
      <div className="max-w-6xl mx-auto space-y-4 animate-pulse">
        <div className="h-32 rounded-2xl bg-surface-container" />
        <div className="grid grid-cols-4 gap-3">{[0, 1, 2, 3].map((i) => <div key={i} className="h-24 rounded-2xl bg-surface-container" />)}</div>
      </div>
    );
  }

  if (error || !acc) {
    return (
      <div className="max-w-xl mx-auto mt-16">
        <Empty
          icon="person_off"
          title={error || 'Account not found.'}
          action={<NavLink to="/social-accounts" className="inline-block mt-3 text-sm font-semibold text-primary hover:underline">Back to all accounts</NavLink>}
        />
      </div>
    );
  }

  const counts = { ...(data.counts || {}), posts: acc?.media_count || data.counts?.sent || 0 };
  const a = data.analytics || {};
  const t = a.totals || {};
  const engagementTotal = (t.likes || 0) + (t.comments || 0) + (t.shares || 0) + (t.saves || 0);
  const engRate = a.engagement_rate || (t.reach ? (engagementTotal / t.reach) * 100 : 0);
  const statusOk = ['active', 'connected'].includes(String(acc.status || '').toLowerCase());

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      {/* Breadcrumb + account switcher */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-1.5 text-sm text-on-surface-variant">
          <NavLink to="/social-accounts" className="hover:text-on-surface">Accounts</NavLink>
          <span className="material-symbols-outlined text-[16px]">chevron_right</span>
          <span className="text-on-surface font-semibold">{handle}</span>
        </div>
        {siblings.length > 1 && (
          <select
            value={id}
            onChange={(e) => navigate(`/accounts/${e.target.value}${tab !== 'overview' ? `?tab=${tab}` : ''}`)}
            className="h-9 px-3 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-sm text-on-surface cursor-pointer"
            aria-label="Switch account"
          >
            {siblings.map((s) => (
              <option key={s.id} value={s.id}>
                {s.platform === 'instagram' ? `Instagram · @${String(s.username || '').replace(/^@/, '')}` : `Facebook · ${s.display_name || s.username}`}
              </option>
            ))}
          </select>
        )}
      </div>

      {/* Profile header */}
      <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 shadow-sm">
        <div className="flex flex-col md:flex-row md:items-center gap-5">
          <div className="relative flex-shrink-0">
            <img src={avatar} alt="" referrerPolicy="no-referrer" className="w-20 h-20 rounded-full object-cover border border-outline-variant/30"
              onError={(e) => { e.currentTarget.src = initialsAvatar(acc.display_name || acc.username || '?'); }} />
            <span className="absolute bottom-0 right-0 rounded-full ring-[3px] ring-surface-container-lowest">
              <ChannelBrandIcon platform={acc.platform} size={22} rounded="rounded-full" />
            </span>
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-2xl font-bold text-on-surface truncate">{acc.display_name || handle}</h1>
              {acc.is_verified && <span className="material-symbols-outlined text-[20px] text-sky-500" title="Verified">verified</span>}
              <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${statusOk ? 'bg-emerald-500/12 text-emerald-700' : 'bg-amber-500/15 text-amber-700'}`}>
                {statusOk ? 'Connected' : (acc.status || 'Needs attention')}
              </span>
            </div>
            <p className="text-sm text-on-surface-variant mt-0.5">
              {handle} · {isIg ? 'Instagram' : 'Facebook Page'}{acc.category ? ` · ${acc.category}` : ''}
            </p>
            <div className="mt-2.5 flex items-center gap-5 text-sm">
              <span><b className="text-on-surface tabular-nums">{fmt(acc.followers_count)}</b> <span className="text-on-surface-variant">followers</span></span>
              {isIg && <span><b className="text-on-surface tabular-nums">{fmt(acc.follows_count)}</b> <span className="text-on-surface-variant">following</span></span>}
              <span><b className="text-on-surface tabular-nums">{fmt(acc.media_count || counts.sent)}</b> <span className="text-on-surface-variant">posts</span></span>
            </div>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <button type="button" onClick={handleSync} disabled={syncing}
              className="h-10 px-3.5 rounded-xl border border-outline-variant/50 text-sm font-semibold text-on-surface hover:bg-surface-container-low inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-60">
              <span className={`material-symbols-outlined text-[18px] ${syncing ? 'animate-spin' : ''}`}>{syncing ? 'progress_activity' : 'sync'}</span>
              Refresh
            </button>
            <button type="button" onClick={createForAccount}
              className="h-10 px-4 rounded-xl bg-primary text-on-primary text-sm font-semibold inline-flex items-center gap-1.5 shadow-sm hover:opacity-95 cursor-pointer">
              <span className="material-symbols-outlined text-[18px]">edit_square</span>
              Create post
            </button>
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div role="tablist" className="flex items-center gap-1 border-b border-outline-variant/30 overflow-x-auto">
        {TABS.map((tb) => {
          const active = tab === tb.id;
          const c = tb.countKey ? counts[tb.countKey] : null;
          return (
            <button key={tb.id} type="button" role="tab" aria-selected={active} onClick={() => setTab(tb.id)}
              className={`flex items-center gap-1.5 px-3.5 py-2.5 text-sm whitespace-nowrap border-b-2 -mb-px cursor-pointer transition-colors ${active ? 'border-primary text-primary font-semibold' : 'border-transparent text-on-surface-variant hover:text-on-surface'}`}>
              <span className="material-symbols-outlined text-[18px]">{tb.icon}</span>
              {tb.label}
              {c ? <span className={`px-1.5 rounded-md text-[11px] font-semibold ${active ? 'bg-primary text-on-primary' : 'bg-surface-container-high'}`}>{c}</span> : null}
            </button>
          );
        })}
      </div>

      {tab === 'overview' && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <Stat icon="group" label="Followers" value={fmt(a.followers ?? acc.followers_count)}
              hint={a.follower_growth_30d ? `${a.follower_growth_30d > 0 ? '+' : ''}${fmt(a.follower_growth_30d)} in 30 days` : 'Growth appears after a few syncs'} />
            <Stat icon="visibility" label="Total reach" value={fmt(t.reach)} hint={`${fmt(t.impressions)} impressions`} />
            <Stat icon="favorite" label="Engagement" value={fmt(engagementTotal)} hint={`${engRate.toFixed(1)}% engagement rate`} />
            <Stat icon="forum" label="Comments" value={fmt(counts.comments_total)} hint={`${counts.comments_unread || 0} waiting for a reply`} />
          </div>

          <div className="grid lg:grid-cols-3 gap-5">
            <div className="lg:col-span-2 p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="font-bold text-on-surface">Next up</h3>
                <button type="button" onClick={() => setTab('queue')} className="text-xs font-semibold text-primary hover:underline cursor-pointer">See queue</button>
              </div>
              {data.upcoming.length ? data.upcoming.slice(0, 3).map((r) => <PostRow key={r.target_id} row={r} mode="queue" />) : (
                <Empty icon="event_available" title="Nothing scheduled for this account."
                  action={<button type="button" onClick={createForAccount} className="mt-3 text-sm font-semibold text-primary hover:underline cursor-pointer">Schedule a post</button>} />
              )}
              <div className="flex items-center justify-between pt-2">
                <h3 className="font-bold text-on-surface">Recent posts</h3>
                <button type="button" onClick={() => setTab('posts')} className="text-xs font-semibold text-primary hover:underline cursor-pointer">See all posts</button>
              </div>
              {data.sent.length ? data.sent.slice(0, 3).map((r) => <PostRow key={r.target_id} row={r} mode="sent" />) : (
                <Empty icon="photo_library" title="No posts published from SocialSync yet." />
              )}
            </div>

            <div className="space-y-5">
              <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
                <h3 className="font-bold text-on-surface mb-3">Engagement breakdown</h3>
                {[['favorite', 'Likes', t.likes], ['chat_bubble', 'Comments', t.comments], ['share', 'Shares', t.shares], ['bookmark', 'Saves', t.saves]].map(([ic, l, v]) => {
                  const pct = engagementTotal ? Math.round(((v || 0) / engagementTotal) * 100) : 0;
                  return (
                    <div key={l} className="mb-2.5">
                      <div className="flex items-center justify-between text-xs">
                        <span className="flex items-center gap-1.5 text-on-surface-variant"><span className="material-symbols-outlined text-[15px]">{ic}</span>{l}</span>
                        <span className="font-semibold text-on-surface tabular-nums">{fmt(v)}</span>
                      </div>
                      <div className="mt-1 h-1.5 rounded-full bg-surface-container overflow-hidden"><div className="h-full rounded-full bg-primary" style={{ width: `${pct}%` }} /></div>
                    </div>
                  );
                })}
              </div>

              <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
                <h3 className="font-bold text-on-surface mb-3">Comment mood</h3>
                <div className="flex flex-wrap gap-1.5">
                  {Object.entries(data.comments.by_sentiment || {}).length ? Object.entries(data.comments.by_sentiment).map(([k, v]) => (
                    <span key={k} className={`px-2.5 py-1 rounded-full text-xs font-semibold capitalize ${SENTIMENT_STYLE[k] || SENTIMENT_STYLE.neutral}`}>{k} · {v}</span>
                  )) : <span className="text-xs text-on-surface-variant">No comments yet.</span>}
                </div>
              </div>

              <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35 space-y-1">
                <h3 className="font-bold text-on-surface mb-2">Go deeper</h3>
                {[
                  ['bar_chart', 'Full insights', `/account-analytics?account=${id}`],
                  ['schedule', 'Best time to post', `/account-analytics?tab=best-time&account=${id}`],
                  ['forum', 'Reply in Community', `/comments-inbox?account=${id}`],
                  ['calendar_month', 'Open calendar', `/calendar?account=${id}`],
                ].map(([ic, l, to]) => (
                  <NavLink key={l} to={to} state={{ accountId: Number(id) }} className="flex items-center justify-between px-2 py-2 rounded-lg text-sm text-on-surface hover:bg-surface-container-low">
                    <span className="flex items-center gap-2"><span className="material-symbols-outlined text-[18px] text-primary">{ic}</span>{l}</span>
                    <span className="material-symbols-outlined text-[16px] text-on-surface-variant">arrow_forward</span>
                  </NavLink>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {tab === 'queue' && (
        <div className="space-y-2.5">
          {data.failed.length > 0 && (
            <div className="p-3 rounded-xl bg-rose-500/8 border border-rose-500/25 text-sm text-rose-700 flex items-center justify-between gap-3 flex-wrap">
              <span>{data.failed.length} post{data.failed.length > 1 ? 's' : ''} failed to publish. Retry them or delete them.</span>
              <span className="flex items-center gap-2">
                <button type="button" disabled={busyId !== null} onClick={retryAllFailed}
                  className="h-8 px-3 rounded-lg bg-primary text-on-primary text-xs font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-50">
                  <span className="material-symbols-outlined text-[16px]">refresh</span> Retry all
                </button>
                <button type="button" disabled={busyId !== null} onClick={deleteAllFailed}
                  className="h-8 px-3 rounded-lg border border-rose-300 text-rose-700 text-xs font-semibold inline-flex items-center gap-1 cursor-pointer disabled:opacity-50">
                  <span className="material-symbols-outlined text-[16px]">delete_sweep</span> Delete all failed
                </button>
              </span>
            </div>
          )}
          {[...data.failed, ...data.upcoming].length ? [...data.failed, ...data.upcoming].map((r) => (
            <PostRow key={r.target_id} row={r} mode="queue" onRetry={retryRow} onDelete={deleteRow} busy={busyId === r.target_id} />
          )) : (
            <Empty icon="event_available" title="The queue for this account is empty."
              action={<button type="button" onClick={createForAccount} className="mt-3 text-sm font-semibold text-primary hover:underline cursor-pointer">Create a post</button>} />
          )}
        </div>
      )}

      {tab === 'posts' && (
        <AccountPosts accountId={id} platform={acc?.platform} handle={handle} onChanged={load} onAboutAccount={() => setTab('details')} />
      )}

      {tab === 'comments' && (
        <div className="space-y-2.5">
          <div className="flex justify-end">
            <NavLink to="/comments-inbox" state={{ accountId: Number(id) }} className="text-sm font-semibold text-primary hover:underline">Reply in Community →</NavLink>
          </div>
          {data.comments.recent.length ? data.comments.recent.map((c) => (
            <div key={c.id} className="flex gap-3 p-3 rounded-xl border border-outline-variant/30 bg-surface-container-lowest">
              <img src={c.avatar || initialsAvatar(c.author || '?')} alt="" className="w-9 h-9 rounded-full object-cover flex-shrink-0"
                onError={(e) => { e.currentTarget.src = initialsAvatar(c.author || '?'); }} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 flex-wrap text-xs">
                  <span className="font-semibold text-on-surface">{c.author}</span>
                  <span className={`px-1.5 py-0.5 rounded capitalize font-semibold ${SENTIMENT_STYLE[c.sentiment] || SENTIMENT_STYLE.neutral}`}>{c.sentiment}</span>
                  {c.status === 'unread' && <span className="w-1.5 h-1.5 rounded-full bg-primary" title="Unread" />}
                  <span className="text-on-surface-variant ml-auto">{fmtDate(c.created_at)}</span>
                </div>
                <p className="mt-1 text-sm text-on-surface">{c.text}</p>
                {c.post_title && <p className="mt-0.5 text-[11px] text-on-surface-variant truncate">on “{c.post_title}”</p>}
              </div>
            </div>
          )) : <Empty icon="forum" title="No comments on this account yet." />}
        </div>
      )}

      {tab === 'details' && (
        <div className="grid lg:grid-cols-2 gap-5">
          <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
            <h3 className="font-bold text-on-surface mb-3">Profile</h3>
            <dl className="divide-y divide-outline-variant/25 text-sm">
              {[
                ['Platform', isIg ? 'Instagram' : 'Facebook Page'],
                ['Name', acc.display_name || '—'],
                ['Username', handle],
                ['Account ID', acc.account_id],
                ['Account type', acc.account_tier ? acc.account_tier[0].toUpperCase() + acc.account_tier.slice(1) : '—'],
                ['Category', acc.category || '—'],
                ...(isIg ? [['Linked Facebook Page', acc.linked_page_name || '—']] : []),
                ['Bio', acc.biography || '—'],
              ].map(([k, v]) => (
                <div key={k} className="py-2.5 grid grid-cols-3 gap-3">
                  <dt className="text-on-surface-variant">{k}</dt>
                  <dd className="col-span-2 text-on-surface break-words whitespace-pre-line">{v}</dd>
                </div>
              ))}
            </dl>
          </div>
          <div className="space-y-5">
            <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
              <h3 className="font-bold text-on-surface mb-3">Connection</h3>
              <dl className="divide-y divide-outline-variant/25 text-sm">
                {[
                  ['Status', statusOk ? 'Connected' : acc.status],
                  ['Publishing', acc.publishing_mode === 'notification' ? 'Reminder (you post manually)' : 'Automatic'],
                  ['Time zone', acc.timezone || 'UTC'],
                  ['Token expires', acc.token_expires_at ? fmtDate(acc.token_expires_at, false) : 'No expiry'],
                  ['Last synced', fmtDate(acc.last_synced_at)],
                  ['Connected on', fmtDate(acc.created_at, false)],
                ].map(([k, v]) => (
                  <div key={k} className="py-2.5 grid grid-cols-3 gap-3">
                    <dt className="text-on-surface-variant">{k}</dt>
                    <dd className="col-span-2 text-on-surface">{v}</dd>
                  </div>
                ))}
              </dl>
            </div>
            <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/35">
              <h3 className="font-bold text-on-surface mb-3">Posting schedule</h3>
              {data.schedule_slots.length ? (
                <div className="grid grid-cols-7 gap-1.5 text-center">
                  {DAYS.map((d, i) => (
                    <div key={d}>
                      <div className="text-[11px] font-semibold text-on-surface-variant mb-1">{d}</div>
                      {data.schedule_slots.filter((s) => s.day === i).map((s) => (
                        <div key={s.time} className="mb-1 px-1 py-0.5 rounded bg-primary/10 text-primary text-[11px] font-semibold tabular-nums">{s.time}</div>
                      ))}
                    </div>
                  ))}
                </div>
              ) : <p className="text-sm text-on-surface-variant">No queue time slots yet. Posts added to the queue use the best time instead.</p>}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
