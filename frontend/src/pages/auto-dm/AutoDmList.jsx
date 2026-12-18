import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import PageHeader from '../../components/common/PageHeader';
import automationService, { formatAutomationError } from '../../services/automationService';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon } from '../../config/channelsConfig';
import { initialsAvatar } from '../../config/avatar';
import { resolveMediaUrl } from '../../services/contentService';

const FUNNEL = [
  { key: 'comments', label: 'Comments', icon: 'chat_bubble' },
  { key: 'dms_sent', label: 'DMs sent', icon: 'send' },
  { key: 'clicked', label: 'Tapped', icon: 'touch_app' },
  { key: 'links_sent', label: 'Links sent', icon: 'link' },
  { key: 'link_opened', label: 'Opened', icon: 'open_in_new' },
];

export function GoLiveChecklist({ setup, defaultOpen = false, onRetry }) {
  const [open, setOpen] = useState(defaultOpen);
  if (!setup) return null;
  const permErr = /permission|\(#10\)|\(#200\)|\(#3\)/i.test(setup.last_error || '')
    || setup.messaging_permission_granted === false;
  const hookFail = setup.webhook_state === 'failed';
  const tempPublic = Boolean(setup.public_address_temporary);
  const items = [
    {
      done: Boolean(setup.public_base_url) && !tempPublic,
      title: 'Public address for Instagram',
      body: setup.public_base_url
        ? (tempPublic
          ? <>Temporary tunnel active: <code>{setup.public_base_url}</code> (changes on restart — set <code>PUBLIC_BASE_URL</code> to your permanent domain for production).</>
          : <>Automatic ✓ <code>{setup.public_base_url}</code></>)
        : <>Starts by itself when the backend starts (needs internet). If this stays empty, restart the backend.</>,
    },
    {
      done: setup.webhook_state === 'registered',
      title: 'Meta sends new comments & button taps here',
      body: setup.webhook_state === 'registered'
        ? <>Connected automatically ✓ Comments arrive instantly and “Send me the link” taps work.</>
        : hookFail
          ? <>Meta refused: <i>{Object.values(setup.webhook_results || {}).filter((m) => m !== 'ok')[0] || 'unknown error'}</i>.
              {' '}Until this works, comments are still checked every 5 minutes, but button taps can’t be received —
              switch <b>Button first</b> off in your flow so the link goes in the first DM.</>
          : <>Connecting automatically… comments are checked every 5 minutes meanwhile.</>,
      action: hookFail || setup.webhook_state === 'not_started' ? 'Try again' : null,
    },
    {
      done: Boolean(setup.dm_ok) && !permErr,
      title: 'Meta allows SocialSync to send DMs',
      body: permErr
        ? (setup.messaging_permission_granted === false && !setup.last_error
          ? <>Connected Instagram account is missing <b>instagram_manage_messages</b> permission. Enable messaging in your Meta app and reconnect the account once.</>
          : <>Meta blocked a DM: <i>{setup.last_error}</i>. In the Meta app add <b>instagram_manage_messages</b>, then reconnect the account once.</>)
        : setup.dm_ok
          ? <>Real DMs are being delivered ✓</>
          : <>{setup.last_error ? <>Last DM failed: <i>{setup.last_error}</i>. </> : 'Confirmed after the first real DM goes out. '} While your Meta app is in <b>Development</b> mode, only people added as
            testers/roles on the app get DMs — switch the app to <b>Live</b> (after Meta’s app review) to DM everyone.</>,
    },
  ];
  const doneCount = items.filter((i) => i.done).length;
  const allDone = doneCount === items.length;
  return (
    <div className={`rounded-2xl border ${allDone ? 'border-emerald-500/30 bg-emerald-500/5' : 'border-amber-500/35 bg-amber-500/5'}`}>
      <button type="button" onClick={() => setOpen((v) => !v)} className="w-full flex items-center gap-3 px-4 py-3 text-left cursor-pointer">
        <span className={`material-symbols-outlined text-[22px] ${allDone ? 'text-emerald-600' : 'text-amber-600'}`}>
          {allDone ? 'verified' : 'rocket_launch'}
        </span>
        <span className="flex-1 min-w-0">
          <span className="block text-sm font-semibold text-on-surface">
            {allDone ? 'Live DMs are switched on' : `Live DM status · ${doneCount} of ${items.length} ready`}
          </span>
          <span className="block text-xs text-on-surface-variant">
            {setup.demo_only
              ? 'Demo accounts run flows end-to-end now. Connect a real account to go live.'
              : 'SocialSync sets this up by itself — open to see what is left.'}
          </span>
        </span>
        <span className="material-symbols-outlined text-on-surface-variant">{open ? 'expand_less' : 'expand_more'}</span>
      </button>
      {open && (
        <ol className="px-4 pb-4 space-y-3">
          {items.map((it, i) => (
            <li key={it.title} className="flex gap-3">
              <span className={`mt-0.5 w-6 h-6 rounded-full flex-shrink-0 flex items-center justify-center text-xs font-bold ${it.done ? 'bg-emerald-500 text-white' : 'bg-surface-container-high text-on-surface-variant'}`}>
                {it.done ? <span className="material-symbols-outlined text-[15px]">check</span> : i + 1}
              </span>
              <div className="text-sm min-w-0">
                <p className="font-semibold text-on-surface">{it.title}</p>
                <p className="text-on-surface-variant text-[13px] leading-relaxed [&_code]:px-1 [&_code]:py-0.5 [&_code]:rounded [&_code]:bg-surface-container [&_code]:text-[12px] [&_code]:break-all">{it.body}</p>
                {it.action && onRetry && (
                  <button type="button" onClick={onRetry} className="mt-1.5 text-xs font-semibold text-primary hover:underline cursor-pointer">{it.action}</button>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

export default function AutoDmList() {
  const navigate = useNavigate();
  const { showToast } = useToast();
  const [flows, setFlows] = useState([]);
  const [livePosts, setLivePosts] = useState({});

  // fresh thumbnails for flows limited to specific posts (Instagram image links expire)
  useEffect(() => {
    const accIds = Array.from(new Set(flows.filter((f) => f.post_ids?.length && f.account?.id).map((f) => f.account.id)));
    if (!accIds.length) return undefined;
    let cancelled = false;
    Promise.all(accIds.map((id) => automationService.getDmFlowPosts(id).then((d) => d.results || []).catch(() => [])))
      .then((lists) => {
        if (cancelled) return;
        const map = {};
        lists.flat().forEach((p) => { if (p?.id) map[p.id] = p; });
        setLivePosts(map);
      });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flows.map((f) => `${f.id}:${(f.post_ids || []).join(',')}`).join('|')]);
  const [setup, setSetup] = useState(null);
  const [loading, setLoading] = useState(true);
  const retryTimerRef = useRef(null);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (retryTimerRef.current) clearTimeout(retryTimerRef.current);
    };
  }, []);

  const load = useCallback(async () => {
    try {
      const [f, s] = await Promise.all([automationService.getDmFlows(), automationService.getDmFlowSetup()]);
      setFlows(f.results || []);
      setSetup(s);
    } catch (e) {
      showToast(formatAutomationError(e, 'Could not load your DM flows'), 'error');
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  useEffect(() => { load(); }, [load]);

  // keep the counts fresh while the page is open (quietly, every 20 s)
  useEffect(() => {
    const t = setInterval(async () => {
      try {
        const f = await automationService.getDmFlows();
        setFlows(f.results || []);
      } catch {
        /* keep the last numbers */
      }
    }, 20000);
    return () => clearInterval(t);
  }, []);

  const toggle = async (flow) => {
    setFlows((prev) => prev.map((f) => (f.id === flow.id ? { ...f, is_active: !f.is_active } : f)));
    try {
      await automationService.updateDmFlow(flow.id, { is_active: !flow.is_active });
      showToast(flow.is_active ? 'Flow paused' : 'Flow is live', 'success');
    } catch (e) {
      showToast(formatAutomationError(e), 'error');
      load();
    }
  };

  const remove = async (flow) => {
    if (!window.confirm(`Delete "${flow.name}"? People who comment will no longer get the DM.`)) return;
    try {
      await automationService.deleteDmFlow(flow.id);
      setFlows((prev) => prev.filter((f) => f.id !== flow.id));
      showToast('Flow deleted', 'success');
    } catch (e) {
      showToast(formatAutomationError(e), 'error');
    }
  };

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      <PageHeader
        title={<>Auto DM</>}
        subtitle={<>When someone comments a keyword, reply to them and send the link in their DMs automatically.</>}
        actions={
          <button type="button" onClick={() => navigate('/auto-dm/new')}
            className="h-10 px-4 rounded-xl bg-primary text-on-primary text-sm font-semibold inline-flex items-center gap-1.5 shadow-sm hover:opacity-95 cursor-pointer">
            <span className="material-symbols-outlined text-[19px]">add</span>
            New flow
          </button>
        }
      />

      <GoLiveChecklist setup={setup} onRetry={async () => {
        try {
          await automationService.getDmFlowSetup({ retry: 1 });
          showToast('Connecting to Meta… this takes about 20 seconds', 'info');
          if (retryTimerRef.current) clearTimeout(retryTimerRef.current);
          retryTimerRef.current = setTimeout(() => { if (mountedRef.current) load(); }, 20000);
        } catch (e) { showToast(formatAutomationError(e), 'error'); }
      }} />

      {loading ? (
        <div className="grid md:grid-cols-2 gap-4">{[0, 1].map((i) => <div key={i} className="h-48 rounded-2xl bg-surface-container animate-pulse" />)}</div>
      ) : flows.length === 0 ? (
        <div className="rounded-2xl border border-outline-variant/35 bg-surface-container-lowest p-8 md:p-10">
          <div className="max-w-3xl mx-auto text-center">
            <span className="w-14 h-14 mx-auto rounded-2xl bg-primary/10 text-primary flex items-center justify-center">
              <span className="material-symbols-outlined text-[30px]">quickreply</span>
            </span>
            <h2 className="mt-4 text-xl font-bold text-on-surface">Turn comments into DMs</h2>
            <p className="mt-1.5 text-sm text-on-surface-variant">Ask people to comment a word like <b>LINK</b>. SocialSync replies to their comment and sends the link to their inbox — even while you sleep.</p>
            <div className="mt-6 grid sm:grid-cols-3 gap-3 text-left">
              {[
                ['chat_bubble', 'They comment', '“Link” on your post or Reel'],
                ['reply', 'You reply', '“Great! Check your message 📩”'],
                ['send', 'They get the link', 'A DM with an Open button'],
              ].map(([ic, t, d], i) => (
                <div key={t} className="p-4 rounded-xl bg-surface-container-low/70">
                  <div className="flex items-center gap-2 text-primary">
                    <span className="text-xs font-bold">{i + 1}</span>
                    <span className="material-symbols-outlined text-[19px]">{ic}</span>
                  </div>
                  <p className="mt-1.5 text-sm font-semibold text-on-surface">{t}</p>
                  <p className="text-xs text-on-surface-variant">{d}</p>
                </div>
              ))}
            </div>
            <button type="button" onClick={() => navigate('/auto-dm/new')}
              className="mt-6 h-11 px-5 rounded-xl bg-primary text-on-primary text-sm font-semibold inline-flex items-center gap-1.5 shadow-sm cursor-pointer">
              <span className="material-symbols-outlined text-[19px]">add</span>
              Create your first flow
            </button>
          </div>
        </div>
      ) : (
        <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
          {flows.map((f) => {
            const acc = f.account;
            const st = f.stats || {};
            return (
              <div key={f.id} className="min-w-0 rounded-2xl border border-outline-variant/35 bg-surface-container-lowest shadow-sm flex flex-col">
                <div className="p-4 flex items-start gap-3">
                  {acc && (
                    <span className="relative flex-shrink-0">
                      <img src={acc.profile_picture_url || initialsAvatar(acc.display_name || acc.username)} alt="" referrerPolicy="no-referrer" className="w-10 h-10 rounded-full object-cover" />
                      <span className="absolute -bottom-0.5 -right-0.5 rounded-full ring-2 ring-surface-container-lowest"><ChannelBrandIcon platform={acc.platform} size={14} rounded="rounded-full" /></span>
                    </span>
                  )}
                  <div className="min-w-0 flex-1">
                    <button type="button" onClick={() => navigate(`/auto-dm/${f.id}`)} className="text-[15px] font-bold text-on-surface hover:text-primary truncate block text-left cursor-pointer">{f.name}</button>
                    <p className="text-xs text-on-surface-variant truncate">
                      {acc ? (acc.platform === 'instagram' ? `@${acc.username.replace(/^@/, '')}` : acc.display_name || acc.username) : 'All accounts'} ·{' '}
                      {f.post_ids?.length ? `Only on ${f.post_ids.length} post${f.post_ids.length > 1 ? 's' : ''}` : 'Any post'}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                      {(f.keywords || []).map((k) => (
                        <span key={k} className="px-2 py-0.5 rounded-md bg-primary/10 text-primary text-xs font-semibold uppercase tracking-wide">{k}</span>
                      ))}
                      {f.flow?.follow_gate?.enabled && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-blue-500/10 text-blue-600 dark:text-blue-400 text-xs font-semibold" title="Only sends link if commenter follows you">
                          <span className="material-symbols-outlined text-[13px]">person_add</span>
                          Followers Only
                        </span>
                      )}
                    </div>
                  </div>
                  <button type="button" role="switch" aria-checked={f.is_active} onClick={() => toggle(f)} title={f.is_active ? 'Live — click to pause' : 'Paused — click to turn on'}
                    className={`relative w-11 h-6 rounded-full transition-colors flex-shrink-0 cursor-pointer ${f.is_active ? 'bg-emerald-500' : 'bg-outline-variant/60'}`}>
                    <span className={`absolute top-0.5 w-5 h-5 rounded-full bg-white shadow transition-all ${f.is_active ? 'left-[22px]' : 'left-0.5'}`} />
                  </button>
                </div>
                {f.post_ids?.length > 0 && (
                  <div className="mx-4 mb-3 flex flex-wrap gap-2">
                    {(f.posts?.length ? f.posts : f.post_ids.map((id) => ({ id }))).slice(0, 3).map((p) => {
                      const fresh = livePosts[p.id] || {};
                      const image = fresh.image || p.image;
                      const link = fresh.permalink || p.permalink;
                      const Tag = link ? 'a' : 'div';
                      return (
                        <Tag key={p.id} {...(link ? { href: link, target: '_blank', rel: 'noreferrer' } : {})}
                          title={link ? 'Open this post on Instagram' : undefined}
                          className="flex items-center gap-2 p-1.5 pr-3 rounded-xl border border-outline-variant/35 bg-surface-container-low/60 hover:border-primary/50 min-w-0 flex-1 basis-[220px]">
                          <span className="w-11 h-11 rounded-lg overflow-hidden bg-surface-container flex-shrink-0">
                            {image ? <img src={resolveMediaUrl(image)} alt="" referrerPolicy="no-referrer" className="w-full h-full object-cover" />
                              : <span className="w-full h-full flex items-center justify-center material-symbols-outlined text-[18px] text-on-surface-variant">image</span>}
                          </span>
                          <span className="min-w-0">
                            <span className="block text-[10.5px] font-semibold uppercase tracking-wide text-primary">Works on this post</span>
                            <span className="block text-[12.5px] text-on-surface truncate">{fresh.caption || p.caption || 'Post'}</span>
                          </span>
                        </Tag>
                      );
                    })}
                    {f.post_ids.length > 3 && <span className="self-center text-xs text-on-surface-variant">+{f.post_ids.length - 3} more</span>}
                  </div>
                )}
                <div className="mx-4 mb-4 grid grid-cols-5 rounded-xl bg-surface-container-low/70 divide-x divide-outline-variant/25">
                  {FUNNEL.map((s) => (
                    <div key={s.key} className="py-2.5 px-0.5 text-center min-w-0">
                      <p className="text-sm sm:text-base font-bold text-on-surface tabular-nums">{st[s.key] || 0}</p>
                      <p className="text-[9.5px] sm:text-[10.5px] text-on-surface-variant leading-tight">{s.label}</p>
                    </div>
                  ))}
                </div>
                <div className="mt-auto px-4 py-2.5 border-t border-outline-variant/25 flex items-center justify-between">
                  <span className={`inline-flex items-center gap-1.5 text-xs font-semibold ${f.is_active ? 'text-emerald-700' : 'text-on-surface-variant'}`}>
                    <span className={`w-1.5 h-1.5 rounded-full ${f.is_active ? 'bg-emerald-500' : 'bg-outline-variant'}`} />
                    {f.is_active ? 'Live' : 'Paused'}
                    {st.failed ? <span className="text-rose-600 ml-2">{st.failed} failed</span> : null}
                  </span>
                  <span className="flex items-center gap-1">
                    <button type="button" onClick={() => navigate(`/auto-dm/${f.id}`)} className="h-8 px-3 rounded-lg text-sm font-semibold text-primary hover:bg-primary/8 cursor-pointer">Edit</button>
                    <button type="button" onClick={() => remove(f)} title="Delete flow" className="w-8 h-8 rounded-lg text-on-surface-variant hover:text-rose-600 hover:bg-rose-500/8 flex items-center justify-center cursor-pointer">
                      <span className="material-symbols-outlined text-[18px]">delete</span>
                    </button>
                  </span>
                </div>
              </div>
            );
          })}
          {/* fills the row so there is no empty gap, and starts a new flow */}
          <button type="button" onClick={() => navigate('/auto-dm/new')}
            className="min-h-[220px] rounded-2xl border-2 border-dashed border-outline-variant/50 hover:border-primary/60 hover:bg-primary/5 flex flex-col items-center justify-center gap-2 text-center p-6 transition-colors cursor-pointer group">
            <span className="w-11 h-11 rounded-full bg-surface-container group-hover:bg-primary/15 flex items-center justify-center">
              <span className="material-symbols-outlined text-[24px] text-on-surface-variant group-hover:text-primary">add</span>
            </span>
            <span className="text-[15px] font-bold text-on-surface">Create another flow</span>
            <span className="text-[12px] text-on-surface-variant max-w-[220px]">A new keyword, a different post or another account</span>
          </button>
        </div>
      )}
    </div>
  );
}
