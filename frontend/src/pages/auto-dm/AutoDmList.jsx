import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import PageHeader from '../../components/common/PageHeader';
import automationService, { formatAutomationError } from '../../services/automationService';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon } from '../../config/channelsConfig';
import { initialsAvatar } from '../../config/avatar';

const FUNNEL = [
  { key: 'comments', label: 'Comments', icon: 'chat_bubble' },
  { key: 'dms_sent', label: 'DMs sent', icon: 'send' },
  { key: 'clicked', label: 'Tapped', icon: 'touch_app' },
  { key: 'links_sent', label: 'Links sent', icon: 'link' },
  { key: 'link_opened', label: 'Opened', icon: 'open_in_new' },
];

export function GoLiveChecklist({ setup, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
  if (!setup) return null;
  const items = [
    {
      done: setup.messaging_enabled,
      title: 'Turn on messaging permission',
      body: (
        <>In your Meta app, add <b>instagram_manage_messages</b> and <b>pages_messaging</b> (Use cases → Customize).
          Then put <code>META_ENABLE_MESSAGING=True</code> in <code>backend/.env</code>, restart the backend and
          reconnect your accounts once.</>
      ),
    },
    {
      done: Boolean(setup.public_base_url),
      title: 'Give the backend a public https address',
      body: (
        <>Meta must reach your server to tell it about new comments and button taps. On your PC run{' '}
          <code>cloudflared tunnel --url http://localhost:8000</code> and put the https address it prints into{' '}
          <code>PUBLIC_BASE_URL</code> in <code>backend/.env</code>.</>
      ),
    },
    {
      done: Boolean(setup.webhook_token_set && setup.public_base_url),
      title: 'Connect the webhook in Meta',
      body: (
        <>Meta app → Webhooks. Callback URL:{' '}
          <code>{setup.webhook_url || 'https://<your-address>/api/comments/webhook/meta/'}</code>, verify token = your{' '}
          <code>META_WEBHOOK_VERIFY_TOKEN</code>. Subscribe Instagram to <b>comments, messages, messaging_postbacks</b>{' '}
          and Page to <b>feed, messages, messaging_postbacks</b>.</>
      ),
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
            {allDone ? 'Live DMs are switched on' : `Go-live checklist · ${doneCount} of ${items.length} done`}
          </span>
          <span className="block text-xs text-on-surface-variant">
            {setup.demo_only
              ? 'Your demo accounts run flows end-to-end now. Real accounts need these 3 steps once.'
              : 'Flows work on real comments once these 3 one-time steps are done.'}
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
              <div className="text-sm">
                <p className="font-semibold text-on-surface">{it.title}</p>
                <p className="text-on-surface-variant text-[13px] leading-relaxed [&_code]:px-1 [&_code]:py-0.5 [&_code]:rounded [&_code]:bg-surface-container [&_code]:text-[12px] [&_code]:break-all">{it.body}</p>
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
  const [setup, setSetup] = useState(null);
  const [loading, setLoading] = useState(true);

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

      <GoLiveChecklist setup={setup} />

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
        <div className="grid md:grid-cols-2 gap-4">
          {flows.map((f) => {
            const acc = f.account;
            const st = f.stats || {};
            return (
              <div key={f.id} className="rounded-2xl border border-outline-variant/35 bg-surface-container-lowest shadow-sm flex flex-col">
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
                      {acc ? (acc.platform === 'instagram' ? `@${acc.username.replace(/^@/, '')}` : acc.display_name || acc.username) : 'No account'} ·{' '}
                      {f.post_ids?.length ? `${f.post_ids.length} post${f.post_ids.length > 1 ? 's' : ''}` : 'Any post'}
                    </p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {(f.keywords || []).map((k) => (
                        <span key={k} className="px-2 py-0.5 rounded-md bg-primary/10 text-primary text-xs font-semibold uppercase tracking-wide">{k}</span>
                      ))}
                    </div>
                  </div>
                  <button type="button" role="switch" aria-checked={f.is_active} onClick={() => toggle(f)} title={f.is_active ? 'Live — click to pause' : 'Paused — click to turn on'}
                    className={`relative w-11 h-6 rounded-full transition-colors flex-shrink-0 cursor-pointer ${f.is_active ? 'bg-emerald-500' : 'bg-outline-variant/60'}`}>
                    <span className={`absolute top-0.5 w-5 h-5 rounded-full bg-white shadow transition-all ${f.is_active ? 'left-[22px]' : 'left-0.5'}`} />
                  </button>
                </div>
                <div className="mx-4 mb-4 grid grid-cols-5 rounded-xl bg-surface-container-low/70 divide-x divide-outline-variant/25">
                  {FUNNEL.map((s) => (
                    <div key={s.key} className="py-2.5 text-center">
                      <p className="text-base font-bold text-on-surface tabular-nums">{st[s.key] || 0}</p>
                      <p className="text-[10.5px] text-on-surface-variant">{s.label}</p>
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
        </div>
      )}
    </div>
  );
}
