import React, { useEffect, useMemo, useState } from 'react';
import { NavLink, useNavigate, useParams } from 'react-router-dom';
import automationService, { formatAutomationError } from '../../services/automationService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon } from '../../config/channelsConfig';
import { initialsAvatar } from '../../config/avatar';
import { resolveMediaUrl } from '../../services/contentService';

const BTN_MAX = 20;

const DEFAULT_FLOW = {
  match: 'contains',
  once_per_user: true,
  public_reply: { enabled: true, replies: ['Great! Check your message 📩', 'Sent you a message! Check it out!', 'Done ✅ Check your DMs'] },
  opening_dm: {
    enabled: true,
    text: "Hey there! I'm so happy you're here, thanks so much for your interest 😊\n\nClick below and I'll send you the link in just a sec ✨",
    button: 'Send me the link',
  },
  follow_gate: { enabled: false, text: "Almost there! Follow us first so you don't miss the next one, then tap below 👇", button: "I'm following ✅" },
  link_dm: { text: 'Here you go! Tap below to open it 👇', url: '', button: 'Open' },
};

const TEMPLATES = [
  {
    id: 'link', icon: 'link', title: 'Send a link', hint: 'Comment LINK → get the link',
    keywords: ['link'],
    flow: {},
  },
  {
    id: 'code', icon: 'code', title: 'Share code / files', hint: 'Comment CODE → get the repo',
    keywords: ['code', 'code base'],
    flow: {
      opening_dm: { text: "Hey {first_name}! Thanks for checking this out 🙌\n\nTap below and I'll send you the code right away.", button: 'Send me the code' },
      link_dm: { text: 'Here is the full code base 👇 Star it if it helps!', button: 'Open code' },
      public_reply: { enabled: true, replies: ['Sent! Check your DMs 📩', 'Code is in your inbox 🚀'] },
    },
  },
  {
    id: 'guide', icon: 'menu_book', title: 'Free guide (follow first)', hint: 'Grow followers with a gate',
    keywords: ['guide', 'free'],
    flow: {
      opening_dm: { text: 'Hey {first_name}! Your free guide is ready 🎁\n\nTap below to get it.', button: 'Get the guide' },
      follow_gate: { enabled: true },
      link_dm: { text: 'Here is your free guide 📘 Enjoy!', button: 'Download' },
    },
  },
];

function mergeFlow(base, patch) {
  const out = { ...base };
  Object.entries(patch || {}).forEach(([k, v]) => {
    out[k] = v && typeof v === 'object' && !Array.isArray(v) && base[k] && typeof base[k] === 'object' ? { ...base[k], ...v } : v;
  });
  return out;
}

const personalise = (text, user) =>
  (text || '').replaceAll('{username}', `@${user}`).replaceAll('{first_name}', user.split(/[._]/)[0] || 'there');

/* ------------------------------------------------------------------ small UI pieces */

function Toggle({ on, onChange, label }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} onClick={() => onChange(!on)}
      className={`relative w-10 h-[22px] rounded-full transition-colors flex-shrink-0 cursor-pointer ${on ? 'bg-primary' : 'bg-outline-variant/60'}`}>
      <span className={`absolute top-[3px] w-4 h-4 rounded-full bg-white shadow transition-all ${on ? 'left-[21px]' : 'left-[3px]'}`} />
    </button>
  );
}

function Step({ n, icon, title, hint, right, children, last = false, muted = false }) {
  return (
    <div className="relative pl-12">
      {!last && <span className="absolute left-[17px] top-10 bottom-[-20px] w-0.5 bg-outline-variant/40" aria-hidden />}
      <span className={`absolute left-0 top-3 w-9 h-9 rounded-full flex items-center justify-center ${muted ? 'bg-surface-container text-on-surface-variant' : 'bg-primary text-on-primary shadow-sm'}`}>
        <span className="material-symbols-outlined text-[19px]">{icon}</span>
      </span>
      <div className={`rounded-2xl border bg-surface-container-lowest shadow-sm ${muted ? 'border-outline-variant/30' : 'border-outline-variant/40'}`}>
        <div className="px-4 pt-3.5 pb-3 flex items-start justify-between gap-3">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">Step {n}</p>
            <h3 className="text-[15px] font-bold text-on-surface">{title}</h3>
            {hint && <p className="text-xs text-on-surface-variant mt-0.5">{hint}</p>}
          </div>
          {right}
        </div>
        {children && !muted && <div className="px-4 pb-4 space-y-3">{children}</div>}
      </div>
    </div>
  );
}

function TextArea({ value, onChange, rows = 4, placeholder, max = 640 }) {
  const ref = React.useRef(null);
  const insert = (token) => {
    const el = ref.current;
    const start = el ? el.selectionStart : value.length;
    const end = el ? el.selectionEnd : value.length;
    const next = value.slice(0, start) + token + value.slice(end);
    onChange(next);
    requestAnimationFrame(() => { if (el) { el.focus(); el.selectionStart = el.selectionEnd = start + token.length; } });
  };
  return (
    <div className="rounded-xl border border-outline-variant/50 focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/15 bg-surface-container-lowest">
      <textarea ref={ref} value={value} onChange={(e) => onChange(e.target.value.slice(0, max))} rows={rows} placeholder={placeholder}
        className="w-full px-3 py-2.5 text-sm bg-transparent text-on-surface resize-y outline-none rounded-t-xl" />
      <div className="flex items-center gap-1.5 px-2.5 py-1.5 border-t border-outline-variant/25 text-[11px] text-on-surface-variant">
        <span>Insert:</span>
        {['{first_name}', '{username}'].map((t) => (
          <button key={t} type="button" onClick={() => insert(t)} className="px-1.5 py-0.5 rounded bg-surface-container hover:bg-primary/10 hover:text-primary font-mono cursor-pointer">{t}</button>
        ))}
        {['😊', '✨', '👇', '📩', '🎁'].map((e) => (
          <button key={e} type="button" onClick={() => insert(e)} className="w-6 h-6 rounded hover:bg-surface-container cursor-pointer">{e}</button>
        ))}
        <span className="ml-auto tabular-nums">{value.length}/{max}</span>
      </div>
    </div>
  );
}

function ButtonLabel({ value, onChange, label = 'Button text' }) {
  return (
    <label className="block">
      <span className="text-xs font-semibold text-on-surface-variant">{label}</span>
      <div className="mt-1 flex items-center rounded-xl border border-outline-variant/50 focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/15">
        <span className="material-symbols-outlined text-[18px] text-on-surface-variant pl-3">smart_button</span>
        <input value={value} onChange={(e) => onChange(e.target.value.slice(0, BTN_MAX))} className="flex-1 h-10 px-2 text-sm bg-transparent outline-none text-on-surface" />
        <span className={`pr-3 text-[11px] tabular-nums ${value.length >= BTN_MAX ? 'text-amber-600' : 'text-on-surface-variant'}`}>{value.length}/{BTN_MAX}</span>
      </div>
    </label>
  );
}

/* ------------------------------------------------------------------ phone preview */

function DmBubble({ text, button }) {
  return (
    <div className="max-w-[78%] rounded-[18px] bg-[#262626] text-[13px] leading-snug text-white overflow-hidden">
      <p className="px-3.5 pt-3 pb-2.5 whitespace-pre-line">{text}</p>
      {button && <div className="mx-2 mb-2 rounded-xl bg-[#363636] py-2 text-center text-[13px] font-semibold">{button}</div>}
    </div>
  );
}

function PhonePreview({ account, keywords, flow, tab, setTab }) {
  const user = 'alex.jordan';
  const handle = account ? (account.platform === 'instagram' ? account.username.replace(/^@/, '') : account.display_name || account.username) : 'yourbrand';
  const avatar = account?.profile_picture_url || initialsAvatar(handle);
  const kw = keywords[0] ? keywords[0][0].toUpperCase() + keywords[0].slice(1) : 'Link';
  const pr = flow.public_reply;
  return (
    <div>
      <div className="flex items-center justify-center gap-1 mb-3 p-1 rounded-xl bg-surface-container w-fit mx-auto">
        {[['comment', 'Comment'], ['dm', 'Messages']].map(([id, l]) => (
          <button key={id} type="button" onClick={() => setTab(id)}
            className={`px-4 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${tab === id ? 'bg-surface-container-lowest text-on-surface shadow-sm' : 'text-on-surface-variant'}`}>{l}</button>
        ))}
      </div>
      <div className="mx-auto w-[300px] rounded-[38px] bg-black p-2.5 shadow-xl ring-1 ring-black/10">
        <div className="rounded-[30px] bg-black h-[560px] overflow-hidden flex flex-col text-white">
          <div className="h-6 flex items-center justify-center"><span className="w-20 h-4 rounded-full bg-[#111]" /></div>
          {tab === 'dm' ? (
            <>
              <div className="flex items-center gap-2.5 px-3 py-2 border-b border-white/10">
                <span className="material-symbols-outlined text-[20px]">arrow_back</span>
                <img src={avatar} alt="" referrerPolicy="no-referrer" className="w-7 h-7 rounded-full object-cover" />
                <div className="leading-tight">
                  <p className="text-[13px] font-semibold">{handle}</p>
                  <p className="text-[10.5px] text-white/60">Business chat</p>
                </div>
              </div>
              <div className="flex-1 overflow-y-auto px-3 py-3 space-y-2.5 text-[13px]">
                <p className="text-center text-[10.5px] text-white/50 px-4"><span className="text-[#8c9eff]">{handle}</span> messaged you about a comment you made on their post.</p>
                {flow.opening_dm.enabled ? (
                  <>
                    <div className="flex items-end gap-1.5"><img src={avatar} alt="" className="w-5 h-5 rounded-full object-cover" /><DmBubble text={personalise(flow.opening_dm.text, user)} button={flow.opening_dm.button} /></div>
                    <div className="flex justify-end"><span className="rounded-[18px] bg-[#6f5ff2] px-3.5 py-2">{flow.opening_dm.button}</span></div>
                  </>
                ) : null}
                {flow.follow_gate.enabled && (
                  <>
                    <div className="flex items-end gap-1.5"><img src={avatar} alt="" className="w-5 h-5 rounded-full object-cover" /><DmBubble text={personalise(flow.follow_gate.text, user)} button={flow.follow_gate.button} /></div>
                    <p className="text-center text-[10px] text-white/45">only if they don't follow you yet</p>
                  </>
                )}
                <div className="flex items-end gap-1.5"><img src={avatar} alt="" className="w-5 h-5 rounded-full object-cover" /><DmBubble text={personalise(flow.link_dm.text, user)} button={flow.link_dm.button} /></div>
              </div>
            </>
          ) : (
            <>
              <div className="px-3 py-2 text-center border-b border-white/10">
                <span className="block w-9 h-1 rounded-full bg-white/30 mx-auto mb-1.5" />
                <p className="text-[13px] font-semibold">Comments</p>
              </div>
              <div className="flex-1 overflow-y-auto px-3 py-3 space-y-4 text-[13px]">
                <div className="flex gap-2.5">
                  <img src={initialsAvatar('Alex Jordan')} alt="" className="w-8 h-8 rounded-full" />
                  <div>
                    <p className="text-[12px]"><b>{user}</b> <span className="text-white/50">1s</span></p>
                    <p>{kw}</p>
                    <p className="text-[11px] text-white/50 mt-0.5">Reply</p>
                  </div>
                </div>
                {pr.enabled && (pr.replies || []).filter(Boolean).length > 0 && (
                  <div className="flex gap-2.5 pl-10">
                    <img src={avatar} alt="" referrerPolicy="no-referrer" className="w-6 h-6 rounded-full object-cover" />
                    <div>
                      <p className="text-[12px]"><b>{handle}</b> <span className="text-white/50">· Author</span></p>
                      <p><span className="text-[#8c9eff]">@{user}</span> {personalise(pr.replies.find(Boolean), user)}</p>
                    </div>
                  </div>
                )}
                <div className="rounded-xl bg-white/5 p-2.5 text-[11px] text-white/60 flex gap-2">
                  <span className="material-symbols-outlined text-[16px]">info</span>
                  {pr.enabled ? 'We pick one of your replies at random each time.' : 'Public reply is off — they only get the DM.'}
                </div>
              </div>
            </>
          )}
          <div className="m-2.5 h-10 rounded-full bg-[#1c1c1c] flex items-center px-3 text-[12px] text-white/40">Message…</div>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ page */

export default function AutoDmBuilder() {
  const { id } = useParams();
  const isNew = !id || id === 'new';
  const navigate = useNavigate();
  const { showToast } = useToast();
  const { accounts } = useSocialAccounts();

  const [name, setName] = useState('');
  const [accountId, setAccountId] = useState(null);
  const [keywords, setKeywords] = useState(['link']);
  const [kwInput, setKwInput] = useState('');
  const [postIds, setPostIds] = useState([]);
  const [postScope, setPostScope] = useState('any');
  const [flow, setFlow] = useState(DEFAULT_FLOW);
  const [isActive, setIsActive] = useState(true);
  const [posts, setPosts] = useState([]);
  const [postsLoading, setPostsLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(!isNew);
  const [previewTab, setPreviewTab] = useState('dm');
  const [runs, setRuns] = useState([]);
  const [testText, setTestText] = useState('');
  const [testResult, setTestResult] = useState(null);
  const [testing, setTesting] = useState(false);
  const [template, setTemplate] = useState('link');

  const channelAccounts = useMemo(
    () => Array.from(new Map((accounts || []).filter((a) => ['instagram', 'facebook'].includes(a.platform)).map((a) => [a.id, a])).values()),
    [accounts]
  );
  const account = channelAccounts.find((a) => a.id === accountId) || null;

  useEffect(() => {
    if (isNew && !accountId && channelAccounts.length) setAccountId(channelAccounts[0].id);
  }, [isNew, accountId, channelAccounts]);

  useEffect(() => {
    if (isNew) return;
    (async () => {
      try {
        const d = await automationService.getDmFlow(id);
        setName(d.name);
        setAccountId(d.account?.id || null);
        setKeywords(d.keywords || []);
        setPostIds(d.post_ids || []);
        setPostScope(d.post_ids?.length ? 'specific' : 'any');
        setFlow(mergeFlow(DEFAULT_FLOW, d.flow));
        setIsActive(d.is_active);
        setRuns(d.runs || []);
      } catch (e) {
        showToast(formatAutomationError(e, 'Flow not found'), 'error');
        navigate('/auto-dm');
      } finally {
        setLoading(false);
      }
    })();
  }, [id, isNew, navigate, showToast]);

  useEffect(() => {
    if (!accountId || postScope !== 'specific') return;
    setPostsLoading(true);
    automationService.getDmFlowPosts(accountId)
      .then((d) => setPosts(d.results || []))
      .catch(() => setPosts([]))
      .finally(() => setPostsLoading(false));
  }, [accountId, postScope]);

  const setStep = (key, patch) => setFlow((f) => ({ ...f, [key]: { ...f[key], ...patch } }));

  const applyTemplate = (t) => {
    setTemplate(t.id);
    setKeywords(t.keywords);
    setFlow((f) => mergeFlow(mergeFlow(DEFAULT_FLOW, { link_dm: { url: f.link_dm.url } }), t.flow));
    if (!name) setName(t.title);
  };

  const addKeyword = (raw) => {
    const parts = String(raw || '').split(',').map((k) => k.trim().toLowerCase()).filter(Boolean);
    if (!parts.length) return;
    setKeywords((prev) => Array.from(new Set([...prev, ...parts])).slice(0, 20));
    setKwInput('');
  };

  const problems = useMemo(() => {
    const list = [];
    if (!accountId) list.push('Choose an account');
    if (!keywords.length) list.push('Add a keyword');
    if (postScope === 'specific' && !postIds.length) list.push('Pick at least one post');
    if (!/^https?:\/\/\S+\.\S+/.test(flow.link_dm.url || '')) list.push('Add the link (https://…)');
    return list;
  }, [accountId, keywords, postScope, postIds, flow.link_dm.url]);

  const save = async () => {
    if (problems.length) {
      showToast(problems[0], 'error');
      return;
    }
    setSaving(true);
    const payload = {
      name: name.trim() || `Comment "${keywords[0]}" → DM`,
      account_id: accountId,
      keywords,
      post_ids: postScope === 'specific' ? postIds : [],
      flow,
      is_active: isActive,
    };
    try {
      if (isNew) {
        const created = await automationService.createDmFlow(payload);
        showToast(isActive ? 'Flow is live 🎉 Comment the keyword to try it.' : 'Flow saved (paused)', 'success');
        navigate(`/auto-dm/${created.id}`, { replace: true });
      } else {
        await automationService.updateDmFlow(id, payload);
        showToast('Changes saved', 'success');
      }
    } catch (e) {
      showToast(formatAutomationError(e, 'Could not save this flow'), 'error');
    } finally {
      setSaving(false);
    }
  };

  const runTest = async () => {
    if (isNew) {
      showToast('Save the flow first, then test it', 'info');
      return;
    }
    setTesting(true);
    try {
      const r = await automationService.testDmFlow(id, { comment: testText || keywords[0] || 'link' });
      setTestResult(r);
      if (r.sent) {
        const d = await automationService.getDmFlow(id);
        setRuns(d.runs || []);
      }
    } catch (e) {
      showToast(formatAutomationError(e), 'error');
    } finally {
      setTesting(false);
    }
  };

  if (loading) return <div className="max-w-6xl mx-auto h-96 rounded-2xl bg-surface-container animate-pulse" />;

  const isIg = account?.platform === 'instagram';

  return (
    <div className="max-w-6xl mx-auto pb-24">
      {/* Header */}
      <div className="flex items-center gap-1.5 text-sm text-on-surface-variant mb-3">
        <NavLink to="/auto-dm" className="hover:text-on-surface">Auto DM</NavLink>
        <span className="material-symbols-outlined text-[16px]">chevron_right</span>
        <span className="text-on-surface font-semibold">{isNew ? 'New flow' : name}</span>
      </div>
      <div className="flex flex-col md:flex-row md:items-center gap-3 mb-5">
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name this flow, e.g. Free code giveaway"
          className="flex-1 h-12 px-4 rounded-xl border border-outline-variant/40 bg-surface-container-lowest text-lg font-bold text-on-surface outline-none focus:border-primary" />
        <div className="flex items-center gap-2.5">
          <span className="flex items-center gap-2 h-12 px-3.5 rounded-xl border border-outline-variant/40 bg-surface-container-lowest text-sm font-semibold text-on-surface">
            <Toggle on={isActive} onChange={setIsActive} label="Live" /> {isActive ? 'Live' : 'Paused'}
          </span>
          <button type="button" onClick={save} disabled={saving}
            className="h-12 px-5 rounded-xl bg-primary text-on-primary text-sm font-semibold inline-flex items-center gap-1.5 shadow-sm hover:opacity-95 disabled:opacity-60 cursor-pointer">
            <span className={`material-symbols-outlined text-[19px] ${saving ? 'animate-spin' : ''}`}>{saving ? 'progress_activity' : isNew ? 'rocket_launch' : 'save'}</span>
            {isNew ? (isActive ? 'Save & go live' : 'Save') : 'Save changes'}
          </button>
        </div>
      </div>

      {isNew && (
        <div className="mb-5">
          <p className="text-xs font-semibold text-on-surface-variant mb-2">Start from a template</p>
          <div className="grid sm:grid-cols-3 gap-2.5">
            {TEMPLATES.map((t) => (
              <button key={t.id} type="button" onClick={() => applyTemplate(t)}
                className={`flex items-center gap-3 p-3 rounded-xl border text-left transition-all cursor-pointer ${template === t.id ? 'border-primary bg-primary/6 ring-2 ring-primary/15' : 'border-outline-variant/40 bg-surface-container-lowest hover:border-primary/50'}`}>
                <span className="w-9 h-9 rounded-lg bg-primary/10 text-primary flex items-center justify-center"><span className="material-symbols-outlined text-[20px]">{t.icon}</span></span>
                <span>
                  <span className="block text-sm font-semibold text-on-surface">{t.title}</span>
                  <span className="block text-[11.5px] text-on-surface-variant">{t.hint}</span>
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="grid lg:grid-cols-[1fr_340px] gap-6 items-start">
        {/* ---------------- Steps */}
        <div className="space-y-5">
          <Step n={1} icon="chat_bubble" title="When someone comments…" hint="Pick the account, the words to listen for, and which posts.">
            <div className="flex flex-wrap gap-2">
              {channelAccounts.map((a) => {
                const sel = a.id === accountId;
                return (
                  <button key={a.id} type="button" onClick={() => { setAccountId(a.id); setPostIds([]); }}
                    className={`flex items-center gap-2 pl-1 pr-3 py-1 rounded-full border text-sm cursor-pointer ${sel ? 'border-primary bg-primary/8 font-semibold text-on-surface' : 'border-outline-variant/45 text-on-surface-variant hover:border-outline-variant'}`}>
                    <span className="relative">
                      <img src={a.profile_picture_url || initialsAvatar(a.display_name || a.username)} alt="" referrerPolicy="no-referrer" className="w-7 h-7 rounded-full object-cover" />
                      <span className="absolute -bottom-0.5 -right-0.5 rounded-full ring-2 ring-surface-container-lowest"><ChannelBrandIcon platform={a.platform} size={12} rounded="rounded-full" /></span>
                    </span>
                    {a.platform === 'instagram' ? `@${a.username.replace(/^@/, '')}` : a.display_name || a.username}
                  </button>
                );
              })}
            </div>

            <div>
              <span className="text-xs font-semibold text-on-surface-variant">Keywords</span>
              <div className="mt-1 flex flex-wrap items-center gap-1.5 min-h-11 px-2 py-1.5 rounded-xl border border-outline-variant/50 focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/15">
                {keywords.map((k) => (
                  <span key={k} className="inline-flex items-center gap-1 pl-2.5 pr-1 py-1 rounded-lg bg-primary/10 text-primary text-sm font-semibold">
                    {k}
                    <button type="button" aria-label={`Remove ${k}`} onClick={() => setKeywords((p) => p.filter((x) => x !== k))} className="w-5 h-5 rounded hover:bg-primary/15 flex items-center justify-center cursor-pointer">
                      <span className="material-symbols-outlined text-[14px]">close</span>
                    </button>
                  </span>
                ))}
                <input value={kwInput} onChange={(e) => setKwInput(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); addKeyword(kwInput); } else if (e.key === 'Backspace' && !kwInput) setKeywords((p) => p.slice(0, -1)); }}
                  onBlur={() => addKeyword(kwInput)}
                  placeholder={keywords.length ? 'Add another…' : 'Type a word and press Enter, e.g. link'}
                  className="flex-1 min-w-[140px] h-8 px-1 text-sm bg-transparent outline-none text-on-surface" />
              </div>
              <div className="mt-2 flex items-center gap-1 p-1 rounded-lg bg-surface-container w-fit text-xs">
                {[['contains', 'Comment contains the word'], ['exact', 'Comment is exactly the word']].map(([v, l]) => (
                  <button key={v} type="button" onClick={() => setFlow((f) => ({ ...f, match: v }))}
                    className={`px-2.5 py-1 rounded-md font-semibold cursor-pointer ${flow.match === v ? 'bg-surface-container-lowest text-on-surface shadow-sm' : 'text-on-surface-variant'}`}>{l}</button>
                ))}
              </div>
              <p className="mt-1.5 text-[11.5px] text-on-surface-variant">Not case-sensitive: “Link”, “LINK” and “link pls” all match.</p>
            </div>

            <div>
              <span className="text-xs font-semibold text-on-surface-variant">On which posts?</span>
              <div className="mt-1 grid grid-cols-2 gap-2">
                {[['any', 'public', 'Any post or Reel', 'Including future posts'], ['specific', 'grid_view', 'Specific posts', 'Choose from your feed']].map(([v, ic, t, d]) => (
                  <button key={v} type="button" onClick={() => setPostScope(v)}
                    className={`flex items-center gap-2.5 p-3 rounded-xl border text-left cursor-pointer ${postScope === v ? 'border-primary bg-primary/6' : 'border-outline-variant/40 hover:border-outline-variant'}`}>
                    <span className="material-symbols-outlined text-[20px] text-primary">{ic}</span>
                    <span><span className="block text-sm font-semibold text-on-surface">{t}</span><span className="block text-[11px] text-on-surface-variant">{d}</span></span>
                  </button>
                ))}
              </div>
              {postScope === 'specific' && (
                <div className="mt-2.5">
                  {postsLoading ? (
                    <div className="grid grid-cols-4 sm:grid-cols-6 gap-1.5">{Array.from({ length: 6 }).map((_, i) => <div key={i} className="aspect-square rounded-lg bg-surface-container animate-pulse" />)}</div>
                  ) : posts.length === 0 ? (
                    <p className="text-xs text-on-surface-variant p-3 rounded-lg bg-surface-container-low">No posts found for this account yet.</p>
                  ) : (
                    <div className="grid grid-cols-4 sm:grid-cols-6 gap-1.5 max-h-64 overflow-y-auto pr-1">
                      {posts.map((p) => {
                        const sel = postIds.includes(p.id);
                        return (
                          <button key={p.id} type="button" title={p.caption}
                            onClick={() => setPostIds((prev) => (sel ? prev.filter((x) => x !== p.id) : [...prev, p.id]))}
                            className={`relative aspect-square rounded-lg overflow-hidden bg-surface-container cursor-pointer ${sel ? 'ring-[3px] ring-primary' : 'hover:opacity-90'}`}>
                            {p.image ? <img src={resolveMediaUrl(p.image)} alt="" referrerPolicy="no-referrer" className="w-full h-full object-cover" />
                              : <span className="w-full h-full flex items-center justify-center p-1 text-[9px] text-on-surface-variant leading-tight">{p.caption || 'Post'}</span>}
                            {(p.type === 'video' || p.type === 'reel') && <span className="absolute top-1 right-1 material-symbols-outlined text-white text-[16px] drop-shadow">movie</span>}
                            {sel && <span className="absolute top-1 left-1 w-5 h-5 rounded-full bg-primary text-on-primary flex items-center justify-center"><span className="material-symbols-outlined text-[14px]">check</span></span>}
                          </button>
                        );
                      })}
                    </div>
                  )}
                  {postIds.length > 0 && <p className="mt-1.5 text-xs text-primary font-semibold">{postIds.length} selected</p>}
                </div>
              )}
            </div>
          </Step>

          <Step n={2} icon="reply" title="Reply to their comment" hint="A public reply shows others it works — and gets you more comments."
            muted={!flow.public_reply.enabled}
            right={<Toggle on={flow.public_reply.enabled} onChange={(v) => setStep('public_reply', { enabled: v })} label="Reply publicly" />}>
            {(flow.public_reply.replies || []).map((r, i) => (
              <div key={i} className="flex items-center gap-2">
                <input value={r} onChange={(e) => setStep('public_reply', { replies: flow.public_reply.replies.map((x, j) => (j === i ? e.target.value.slice(0, 300) : x)) })}
                  className="flex-1 h-10 px-3 rounded-xl border border-outline-variant/50 text-sm bg-transparent outline-none focus:border-primary text-on-surface" />
                <button type="button" aria-label="Remove reply" disabled={flow.public_reply.replies.length <= 1}
                  onClick={() => setStep('public_reply', { replies: flow.public_reply.replies.filter((_, j) => j !== i) })}
                  className="w-9 h-9 rounded-lg text-on-surface-variant hover:text-rose-600 hover:bg-rose-500/8 disabled:opacity-30 flex items-center justify-center cursor-pointer">
                  <span className="material-symbols-outlined text-[18px]">delete</span>
                </button>
              </div>
            ))}
            {flow.public_reply.replies.length < 6 && (
              <button type="button" onClick={() => setStep('public_reply', { replies: [...flow.public_reply.replies, ''] })} className="text-sm font-semibold text-primary hover:underline cursor-pointer">+ Add another reply</button>
            )}
            <p className="text-[11.5px] text-on-surface-variant">We rotate these at random so your replies don't look like spam.</p>
          </Step>

          <Step n={3} icon="send" title="Send them a DM" hint="Arrives in their inbox as a reply to their comment."
            right={<span className="flex items-center gap-2 text-xs text-on-surface-variant">Button first <Toggle on={flow.opening_dm.enabled} onChange={(v) => setStep('opening_dm', { enabled: v })} label="Ask to tap a button first" /></span>}>
            {flow.opening_dm.enabled ? (
              <>
                <TextArea value={flow.opening_dm.text} onChange={(v) => setStep('opening_dm', { text: v })} />
                <ButtonLabel value={flow.opening_dm.button} onChange={(v) => setStep('opening_dm', { button: v })} />
                <p className="flex gap-1.5 text-[11.5px] text-emerald-700 bg-emerald-500/8 rounded-lg p-2">
                  <span className="material-symbols-outlined text-[16px]">tips_and_updates</span>
                  Recommended. Their tap opens the chat, so the link is always delivered — even to people who don't follow you.
                </p>
              </>
            ) : (
              <p className="text-xs text-on-surface-variant p-3 rounded-lg bg-surface-container-low">The link message below is sent straight away as the first DM.</p>
            )}
          </Step>

          {isIg && flow.opening_dm.enabled && (
            <Step n={4} icon="person_add" title="Ask them to follow first" hint="Optional — only people who don't follow you see this." muted={!flow.follow_gate.enabled}
              right={<Toggle on={flow.follow_gate.enabled} onChange={(v) => setStep('follow_gate', { enabled: v })} label="Follow gate" />}>
              <TextArea value={flow.follow_gate.text} onChange={(v) => setStep('follow_gate', { text: v })} rows={3} />
              <ButtonLabel value={flow.follow_gate.button} onChange={(v) => setStep('follow_gate', { button: v })} />
            </Step>
          )}

          <Step n={isIg && flow.opening_dm.enabled ? 5 : 4} icon="link" title="Send the link" hint="The final message, with a button that opens your link." last>
            <label className="block">
              <span className="text-xs font-semibold text-on-surface-variant">Link to send</span>
              <div className={`mt-1 flex items-center rounded-xl border focus-within:ring-2 focus-within:ring-primary/15 ${flow.link_dm.url && !/^https?:\/\/\S+\.\S+/.test(flow.link_dm.url) ? 'border-rose-400' : 'border-outline-variant/50 focus-within:border-primary'}`}>
                <span className="material-symbols-outlined text-[18px] text-on-surface-variant pl-3">link</span>
                <input value={flow.link_dm.url} onChange={(e) => setStep('link_dm', { url: e.target.value.trim() })} placeholder="https://your-site.com/free-guide"
                  className="flex-1 h-11 px-2 text-sm bg-transparent outline-none text-on-surface" />
              </div>
            </label>
            <TextArea value={flow.link_dm.text} onChange={(v) => setStep('link_dm', { text: v })} rows={3} />
            <ButtonLabel value={flow.link_dm.button} onChange={(v) => setStep('link_dm', { button: v })} />
          </Step>

          <label className="flex items-center gap-2.5 pl-12 text-sm text-on-surface cursor-pointer">
            <input type="checkbox" checked={flow.once_per_user} onChange={(e) => setFlow((f) => ({ ...f, once_per_user: e.target.checked }))} className="w-4 h-4 accent-[var(--color-primary,#4f46e5)]" />
            Send only once per person per post (stops repeat DMs if they comment again)
          </label>
        </div>

        {/* ---------------- Preview + test */}
        <div className="lg:sticky lg:top-4 self-start space-y-4">
          <PhonePreview account={account} keywords={keywords} flow={flow} tab={previewTab} setTab={setPreviewTab} />

          <div className="rounded-2xl border border-outline-variant/40 bg-surface-container-lowest p-4 space-y-2.5">
            <p className="text-sm font-bold text-on-surface flex items-center gap-1.5"><span className="material-symbols-outlined text-[18px] text-primary">science</span>Test this flow</p>
            <div className="flex gap-2">
              <input value={testText} onChange={(e) => setTestText(e.target.value)} placeholder={`Try a comment, e.g. ${keywords[0] || 'link'}`}
                onKeyDown={(e) => e.key === 'Enter' && runTest()}
                className="flex-1 min-w-0 h-9 px-3 rounded-lg border border-outline-variant/50 text-sm bg-transparent outline-none focus:border-primary text-on-surface" />
              <button type="button" onClick={runTest} disabled={testing}
                className="h-9 px-3 rounded-lg bg-on-surface text-surface text-sm font-semibold disabled:opacity-60 cursor-pointer">{testing ? '…' : 'Test'}</button>
            </div>
            {isNew && <p className="text-[11.5px] text-on-surface-variant">Save the flow first to test it.</p>}
            {testResult && (
              <div className={`rounded-lg p-2.5 text-xs ${testResult.matched ? 'bg-emerald-500/8 text-emerald-800' : 'bg-amber-500/10 text-amber-800'}`}>
                <p className="font-semibold">{testResult.matched ? '✓ This comment triggers the flow' : '✗ No match'}</p>
                <p className="mt-0.5">{testResult.note}</p>
              </div>
            )}
          </div>

          {!isNew && (
            <div className="rounded-2xl border border-outline-variant/40 bg-surface-container-lowest p-4">
              <p className="text-sm font-bold text-on-surface mb-2">Recent activity</p>
              {runs.length === 0 ? (
                <p className="text-xs text-on-surface-variant">Nobody has triggered this flow yet.</p>
              ) : (
                <ul className="space-y-2 max-h-72 overflow-y-auto">
                  {runs.slice(0, 20).map((r) => (
                    <li key={r.id} className="flex items-start gap-2 text-xs">
                      <span className={`mt-1 w-2 h-2 rounded-full flex-shrink-0 ${r.stage === 'failed' ? 'bg-rose-500' : ['link_sent', 'link_opened'].includes(r.stage) ? 'bg-emerald-500' : 'bg-amber-500'}`} />
                      <span className="min-w-0 flex-1">
                        <span className="font-semibold text-on-surface">@{r.username}</span>
                        <span className="text-on-surface-variant"> · “{r.comment}”</span>
                        <span className="block text-on-surface-variant">{r.stage_label}{r.is_test ? ' (test)' : ''} · {new Date(r.created_at).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}</span>
                        {r.error && <span className="block text-rose-600">{r.error}</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>

      {problems.length > 0 && (
        <div className="fixed bottom-4 left-1/2 -translate-x-1/2 lg:left-[calc(50%+150px)] z-40 flex items-center gap-2 px-4 py-2.5 rounded-full bg-on-surface text-surface text-sm shadow-lg">
          <span className="material-symbols-outlined text-[18px] text-amber-400">checklist</span>
          To go live: {problems.join(' · ')}
        </div>
      )}
    </div>
  );
}
