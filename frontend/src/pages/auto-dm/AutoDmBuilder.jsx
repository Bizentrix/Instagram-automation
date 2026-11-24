import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { NavLink, useNavigate, useParams } from 'react-router-dom';
import automationService, { formatAutomationError } from '../../services/automationService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { ChannelBrandIcon } from '../../config/channelsConfig';
import { initialsAvatar } from '../../config/avatar';
import contentService, { normalizeMediaAsset, resolveMediaUrl } from '../../services/contentService';

const BTN_MAX = 20;

const DEFAULT_FLOW = {
  match: 'contains',
  once_per_user: true,
  public_reply: { enabled: true, replies: ["Great! Check your DMs 📩 (look in Message Requests if you don't see it)", 'Sent you a message! Check your DM requests 📩', 'Done ✅ Check your DMs (or Message Requests)'] },
  opening_dm: {
    enabled: false, // "Instant": link in the first DM — works for people who never messaged you
    text: "Hey there! I'm so happy you're here, thanks so much for your interest 😊\n\nClick below and I'll send you the link in just a sec ✨",
    button: 'Send me the link',
  },
  follow_gate: { enabled: false, text: "Almost there! Follow us first so you don't miss the next one, then tap below 👇", button: "I'm following ✅" },
  link_dm: { text: 'Hey {first_name}! Thanks for your comment 😊 Here you go 👇', url: '', button: 'Open', file_button: 'Send me the file', file: null },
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
    id: 'file', icon: 'attach_file', title: 'Send a file (PDF, photo…)', hint: 'Comment PDF → get the file',
    keywords: ['pdf'],
    flow: {
      opening_dm: { text: "Hey {first_name}! Thanks for your interest 😊\n\nTap below and I'll send you the file.", button: 'Send me the file' },
      link_dm: { text: 'Here is your file 📎 Enjoy!', button: 'Open' },
      public_reply: { enabled: true, replies: ['Sent! Check your DMs 📩', 'File is in your inbox 📎'] },
    },
  },
  {
    id: 'guide', icon: 'menu_book', title: 'Free guide (follow first)', hint: 'Grow followers with a gate',
    keywords: ['guide', 'free'],
    flow: {
      opening_dm: { enabled: true, text: 'Hey {first_name}! Your free guide is ready 🎁\n\nTap below to get it.', button: 'Get the guide' },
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

function timeAgo(iso) {
  if (!iso) return '';
  const sec = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (sec < 60) return `${sec}s ago`;
  if (sec < 3600) return `${Math.round(sec / 60)} min ago`;
  if (sec < 86400) return `${Math.round(sec / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

function LiveActivity({ flowId, keyword, accountName, isActive }) {
  const [data, setData] = useState(null);
  const [checking, setChecking] = useState(false);
  const load = useCallback(async (check = false) => {
    try {
      if (check) setChecking(true);
      const d = check ? await automationService.checkDmFlowNow(flowId) : await automationService.getDmFlowActivity(flowId);
      setData(d);
    } catch {
      /* keep the last result */
    } finally {
      setChecking(false);
    }
  }, [flowId]);
  useEffect(() => {
    load(false);
    const t = setInterval(() => load(false), 15000);
    return () => clearInterval(t);
  }, [load]);

  const check = data?.checks?.[0];
  const items = data?.items || [];
  const STATE = {
    sent: ['bg-emerald-500', 'text-emerald-700'],
    failed: ['bg-rose-500', 'text-rose-600'],
    skipped: ['bg-outline-variant', 'text-on-surface-variant'],
  };
  return (
    <div className="rounded-2xl border border-outline-variant/40 bg-surface-container-lowest p-4 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-bold text-on-surface flex items-center gap-1.5">
          <span className={`w-2 h-2 rounded-full ${isActive ? 'bg-emerald-500 animate-pulse' : 'bg-outline-variant'}`} />
          Live activity
        </p>
        <button type="button" onClick={() => load(true)} disabled={checking || !isActive}
          className="h-8 px-3 rounded-lg border border-outline-variant/50 text-xs font-semibold hover:bg-surface-container disabled:opacity-50 cursor-pointer inline-flex items-center gap-1">
          <span className={`material-symbols-outlined text-[16px] ${checking ? 'animate-spin' : ''}`}>refresh</span>
          {checking ? 'Checking…' : 'Check now'}
        </button>
      </div>
      <p className="text-[11.5px] text-on-surface-variant">
        {!isActive ? 'The flow is paused — turn it Live to start answering comments.'
          : check ? (check.ok ? `SocialSync checks new comments every 30 seconds · last check ${timeAgo(check.at)}.` : '')
            : 'SocialSync checks new comments every 30 seconds.'}
      </p>
      {check && !check.ok && check.error && (
        <p className="flex gap-1.5 text-[11.5px] text-rose-700 bg-rose-500/8 rounded-lg p-2">
          <span className="material-symbols-outlined text-[16px]">error</span>{check.error}
        </p>
      )}
      {data?.own_comment && (
        <p className="flex gap-1.5 text-[11.5px] text-amber-900 bg-amber-500/12 rounded-lg p-2 leading-snug">
          <span className="material-symbols-outlined text-[16px]">info</span>
          <span>You commented “{data.own_comment.text}” from <b>@{String(data.own_comment.account || accountName || '').replace(/^@/, '')}</b> itself. Instagram never lets an account DM itself — comment from a <b>different</b> Instagram account to test.</span>
        </p>
      )}
      {items.length === 0 ? (
        <div className="rounded-xl bg-surface-container-low p-3 text-[12px] text-on-surface-variant space-y-1.5">
          <p className="font-semibold text-on-surface">No comments yet. To test:</p>
          <p>1. Open the post on Instagram from <b>another</b> account (a friend’s or a second account).</p>
          <p>2. Comment <b className="uppercase">{keyword || 'link'}</b>.</p>
          <p>3. Wait up to 30 seconds — the DM arrives in Messages (or Message requests).</p>
        </div>
      ) : (
        <ul className="space-y-2.5 max-h-80 overflow-y-auto pr-1">
          {items.map((it) => {
            const [dot, tone] = STATE[it.state] || STATE.skipped;
            return (
              <li key={it.id} className="flex items-start gap-2 text-xs">
                <span className={`mt-1 w-2 h-2 rounded-full flex-shrink-0 ${dot}`} />
                <span className="min-w-0 flex-1">
                  <span className="font-semibold text-on-surface">@{String(it.username || '').replace(/^@/, '')}</span>
                  <span className="text-on-surface-variant"> · “{it.text}” · {timeAgo(it.at)}</span>
                  <span className={`block ${tone}`}>{it.message}</span>
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function Q({ n, title, hint, children }) {
  return (
    <div className="rounded-2xl border border-outline-variant/40 bg-surface-container-lowest shadow-sm p-4 space-y-3">
      <div className="flex items-start gap-3">
        <span className="w-7 h-7 rounded-full bg-primary text-on-primary text-sm font-bold flex items-center justify-center flex-shrink-0">{n}</span>
        <div>
          <h3 className="text-[15px] font-bold text-on-surface leading-tight">{title}</h3>
          {hint && <p className="text-xs text-on-surface-variant mt-0.5">{hint}</p>}
        </div>
      </div>
      <div className="space-y-2.5">{children}</div>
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

const KIND_ICON = { file: 'picture_as_pdf', image: 'image', video: 'movie', audio: 'music_note' };
const fmtSize = (b) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round((b || 0) / 1024))} KB`);

const dmFileUrl = (file) => (file?.path ? resolveMediaUrl(`/media/${String(file.path).replace(/^\/+/, '')}`) : '');
const DM_ACCEPT = '.pdf,.jpg,.jpeg,.png,.webp,.mp4,.mov,.webm,.mp3,.m4a,.aac,.wav';

function LibraryPicker({ onPick, onClose }) {
  const [items, setItems] = useState(null);
  useEffect(() => {
    contentService.getMediaFiles('image')
      .then((d) => setItems((d.results || d || []).map(normalizeMediaAsset).filter((m) => m && m.fileType === 'image')))
      .catch(() => setItems([]));
  }, []);
  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-black/50" onClick={onClose} />
      <div role="dialog" aria-modal="true" className="relative w-full max-w-2xl max-h-[85vh] rounded-2xl bg-surface-container-lowest shadow-2xl flex flex-col overflow-hidden">
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-outline-variant/30">
          <h3 className="text-base font-bold text-on-surface flex items-center gap-2"><span className="material-symbols-outlined text-primary text-[20px]">photo_library</span>Pick an image from your library</h3>
          <button type="button" onClick={onClose} aria-label="Close" className="w-8 h-8 rounded-lg hover:bg-surface-container flex items-center justify-center cursor-pointer"><span className="material-symbols-outlined text-[20px]">close</span></button>
        </div>
        <div className="flex-1 overflow-y-auto p-4">
          {items === null ? (
            <p className="text-sm text-on-surface-variant text-center p-6">Loading…</p>
          ) : items.length === 0 ? (
            <p className="text-sm text-on-surface-variant text-center p-6">No images in your Content Library yet.</p>
          ) : (
            <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
              {items.map((m) => (
                <button key={m.id} type="button" onClick={() => onPick(m)} title={m.filename}
                  className="aspect-square rounded-lg overflow-hidden bg-surface-container hover:ring-[3px] hover:ring-primary cursor-pointer">
                  <img src={m.thumbnailUrl || m.fileUrl} alt="" className="w-full h-full object-cover" />
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function FileAttach({ file, onChange }) {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(0);
  const [drag, setDrag] = useState(false);
  const [libOpen, setLibOpen] = useState(false);
  const inputRef = React.useRef(null);
  const upload = async (f) => {
    if (!f) return;
    setBusy(1);
    try {
      const info = await automationService.uploadDmFile(f, (e) => e.total && setBusy(Math.max(1, Math.round((e.loaded / e.total) * 100))));
      onChange(info);
      showToast(info?.kind === 'image' ? 'Image added — it will be sent in the DM' : 'File attached', 'success');
    } catch (e) {
      showToast(formatAutomationError(e, 'Could not upload this file'), 'error');
    } finally {
      setBusy(0);
    }
  };
  const pickFromLibrary = async (m) => {
    setLibOpen(false);
    setBusy(1);
    try {
      const blob = await fetch(m.fileUrl).then((r) => { if (!r.ok) throw new Error('download'); return r.blob(); });
      const name = m.filename && /\.(jpe?g|png|webp)$/i.test(m.filename) ? m.filename : `image.${(blob.type.split('/')[1] || 'jpg').replace('jpeg', 'jpg')}`;
      await upload(new File([blob], name, { type: blob.type || 'image/jpeg' }));
    } catch {
      setBusy(0);
      showToast('Could not use that image. Try uploading it instead.', 'error');
    }
  };
  const input = <input ref={inputRef} type="file" hidden accept={DM_ACCEPT} onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ''; }} />;
  const picker = libOpen && <LibraryPicker onPick={pickFromLibrary} onClose={() => setLibOpen(false)} />;

  if (file?.path) {
    const url = dmFileUrl(file);
    return (
      <div className="flex items-center gap-3 p-2.5 rounded-xl border border-outline-variant/50 bg-surface-container-low">
        {file.kind === 'image' ? (
          <a href={url} target="_blank" rel="noreferrer" className="w-20 h-20 rounded-lg overflow-hidden bg-surface-container flex-shrink-0">
            <img src={url} alt="" className="w-full h-full object-cover" />
          </a>
        ) : file.kind === 'video' ? (
          <video src={url} muted className="w-20 h-20 rounded-lg object-cover bg-black flex-shrink-0" />
        ) : (
          <span className="w-12 h-12 rounded-lg bg-primary/10 text-primary flex items-center justify-center flex-shrink-0">
            <span className="material-symbols-outlined text-[24px]">{KIND_ICON[file.kind] || 'attach_file'}</span>
          </span>
        )}
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold text-on-surface truncate">{file.name}</span>
          <span className="block text-[11.5px] text-on-surface-variant capitalize">{file.kind === 'file' ? 'PDF' : file.kind} · {fmtSize(file.size)}</span>
          <span className="block text-[11.5px] text-emerald-700 mt-0.5">✓ This {file.kind === 'file' ? 'PDF' : file.kind} is sent in the DM</span>
        </span>
        <span className="flex flex-col items-end gap-1">
          <button type="button" onClick={() => inputRef.current?.click()} className="text-xs font-semibold text-primary hover:underline cursor-pointer">Replace</button>
          <button type="button" onClick={() => setLibOpen(true)} className="text-xs font-semibold text-primary hover:underline cursor-pointer">From library</button>
        </span>
        <button type="button" aria-label="Remove file" onClick={() => onChange(null)} className="w-8 h-8 rounded-lg text-on-surface-variant hover:text-rose-600 hover:bg-rose-500/8 flex items-center justify-center cursor-pointer">
          <span className="material-symbols-outlined text-[18px]">delete</span>
        </button>
        {input}{picker}
      </div>
    );
  }
  return (
    <div className="grid sm:grid-cols-[1fr_auto] gap-2">
      <div
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files?.[0]); }}
        onClick={() => !busy && inputRef.current?.click()}
        className={`flex items-center gap-3 p-3 rounded-xl border-2 border-dashed cursor-pointer transition-colors ${drag ? 'border-primary bg-primary/6' : 'border-outline-variant/50 hover:border-primary/60'}`}>
        <span className="material-symbols-outlined text-[24px] text-primary">{busy ? 'progress_activity' : 'add_photo_alternate'}</span>
        <span className="text-sm">
          <span className="block font-semibold text-on-surface">{busy ? `Uploading… ${busy}%` : 'Upload an image or file'}</span>
          <span className="block text-[11.5px] text-on-surface-variant">Drop or click · JPG/PNG photo (8 MB), PDF, MP4 video or audio (25 MB)</span>
        </span>
      </div>
      <button type="button" disabled={!!busy} onClick={() => setLibOpen(true)}
        className="flex items-center justify-center gap-2 px-4 py-3 rounded-xl border border-outline-variant/50 text-sm font-semibold text-on-surface hover:bg-surface-container cursor-pointer disabled:opacity-50">
        <span className="material-symbols-outlined text-[20px] text-primary">photo_library</span>From library
      </button>
      {input}{picker}
    </div>
  );
}

function DmFile({ file }) {
  if (file.kind === 'image') {
    return (
      <img src={dmFileUrl(file)} alt="" className="max-w-[70%] max-h-56 rounded-[18px] object-cover border border-white/10" />
    );
  }
  return (
    <div className="flex items-center gap-2 rounded-[18px] bg-[#262626] px-3 py-2.5 max-w-[78%]">
      <span className="material-symbols-outlined text-[22px] text-white/80">{KIND_ICON[file.kind] || 'attach_file'}</span>
      <span className="min-w-0"><span className="block text-[12.5px] font-semibold truncate">{file.name}</span><span className="block text-[10.5px] text-white/55">{fmtSize(file.size)}</span></span>
    </div>
  );
}

/* ------------------------------------------------------------------ phone preview */

function DmBubble({ text, button, button2 }) {
  return (
    <div className="max-w-[78%] rounded-[18px] bg-[#262626] text-[13px] leading-snug text-white overflow-hidden">
      <p className="px-3.5 pt-3 pb-2.5 whitespace-pre-line">{text}</p>
      {button && <div className="mx-2 mb-2 rounded-xl bg-[#363636] py-2 text-center text-[13px] font-semibold">{button}</div>}
      {button2 && <div className="mx-2 mb-2 rounded-xl bg-[#363636] py-2 text-center text-[13px] font-semibold">{button2}</div>}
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
                {(flow.link_dm.url || !flow.link_dm.file?.path || flow.opening_dm.enabled) && (
                  <div className="flex items-end gap-1.5"><img src={avatar} alt="" className="w-5 h-5 rounded-full object-cover" />
                    <DmBubble text={personalise(flow.link_dm.text, user)} button={flow.link_dm.url ? flow.link_dm.button : null}
                      button2={!flow.opening_dm.enabled && flow.link_dm.url && flow.link_dm.file?.path ? (flow.link_dm.file_button || 'Send me the file') : null} />
                  </div>
                )}
                {!flow.opening_dm.enabled && flow.link_dm.url && flow.link_dm.file?.path && (
                  <div className="flex justify-end"><span className="rounded-[18px] bg-[#6f5ff2] px-3.5 py-2">{flow.link_dm.file_button || 'Send me the file'}</span></div>
                )}
                {flow.link_dm.file?.path && (
                  <div className="flex items-end gap-1.5"><img src={avatar} alt="" className="w-5 h-5 rounded-full object-cover" /><DmFile file={flow.link_dm.file} /></div>
                )}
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
  const [postScope, setPostScope] = useState('specific');
  const [savedPosts, setSavedPosts] = useState([]);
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
  const [setup, setSetup] = useState(null);

  useEffect(() => { automationService.getDmFlowSetup().then(setSetup).catch(() => setSetup(null)); }, []);
  const tapsWork = !setup || setup.demo_only || setup.button_taps_supported;

  const channelAccounts = useMemo(
    () => Array.from(new Map((accounts || []).filter((a) => ['instagram', 'facebook'].includes(a.platform)).map((a) => [a.id, a])).values()),
    [accounts]
  );
  const allAccounts = accountId === 'all';
  const account = allAccounts ? channelAccounts[0] || null : channelAccounts.find((a) => a.id === accountId) || null;
  const [showAdvanced, setShowAdvanced] = useState(false);

  useEffect(() => {
    if (isNew && !accountId && channelAccounts.length) {
      setAccountId((channelAccounts.find((a) => a.platform === 'instagram') || channelAccounts[0]).id);
    }
  }, [isNew, accountId, channelAccounts]);

  useEffect(() => {
    if (isNew) return;
    (async () => {
      try {
        const d = await automationService.getDmFlow(id);
        setName(d.name);
        setAccountId(d.account?.id || 'all');
        setKeywords(d.keywords || []);
        setPostIds(d.post_ids || []);
        setSavedPosts(d.posts || []);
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
    if (!accountId || accountId === 'all' || postScope !== 'specific') return;
    setPostsLoading(true);
    automationService.getDmFlowPosts(accountId)
      .then((d) => setPosts(d.results || []))
      .catch(() => setPosts([]))
      .finally(() => setPostsLoading(false));
  }, [accountId, postScope]);

  // latest posts + the saved ones that are older than the latest 24
  const pickerPosts = useMemo(() => {
    const ids = new Set(posts.map((p) => p.id));
    return [...savedPosts.filter((p) => p.id && !ids.has(p.id) && p.image), ...posts];
  }, [posts, savedPosts]);

  const setStep = (key, patch) => setFlow((f) => ({ ...f, [key]: { ...f[key], ...patch } }));

  const applyTemplate = (t) => {
    setTemplate(t.id);
    setKeywords(t.keywords);
    setFlow((f) => mergeFlow(mergeFlow(DEFAULT_FLOW, { link_dm: { url: f.link_dm.url, file: f.link_dm.file } }), t.flow));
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
    if (postScope === 'specific' && accountId !== 'all' && !postIds.length) list.push('Pick the post this flow is for (step 2)');
    const hasFile = Boolean(flow.link_dm.file?.path);
    if (flow.link_dm.url && !/^https?:\/\/\S+\.\S+/.test(flow.link_dm.url)) list.push('The link must start with https://');
    else if (!flow.link_dm.url && !hasFile) list.push('Add a link or attach a file');
    return list;
  }, [accountId, keywords, postScope, postIds, flow.link_dm.url, flow.link_dm.file]);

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
      post_ids: postScope === 'specific' && !allAccounts ? postIds : [],
      post_previews: postScope === 'specific' && !allAccounts
        ? postIds.map((pid) => pickerPosts.find((p) => p.id === pid)).filter(Boolean)
          .map(({ id: pid, image, caption, permalink, type, timestamp }) => ({ id: pid, image, caption, permalink, type, timestamp }))
        : [],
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
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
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
        {/* ---------------- Quick setup */}
        <div className="space-y-4">
          {/* Quick 3-Step Setup Banner */}
          <div className="p-3.5 rounded-2xl bg-gradient-to-r from-primary/10 via-primary/5 to-transparent border border-primary/20 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <span className="w-8 h-8 rounded-xl bg-primary text-on-primary flex items-center justify-center font-bold text-xs shadow-sm">
                <span className="material-symbols-outlined text-[18px]">bolt</span>
              </span>
              <div>
                <p className="text-xs font-bold text-on-surface">3-Step Quick Setup</p>
                <p className="text-[11px] text-on-surface-variant">1. Choose channel &bull; 2. Pick trigger word &bull; 3. Add link or manual</p>
              </div>
            </div>
            <div className="flex items-center gap-1 text-[11px] font-semibold text-primary bg-primary/10 px-2.5 py-1 rounded-full">
              <span className="material-symbols-outlined text-[14px]">verified</span>
              {allAccounts ? 'Active across all channels' : `Active on ${account?.username || 'selected account'}`}
            </div>
          </div>

          <Q n={1} title="Which account?" hint="Choose which connected channels this automation should monitor for comments.">
            <div className="space-y-2.5">
              {channelAccounts.length > 1 && (
                <button
                  type="button"
                  onClick={() => { setAccountId('all'); setPostIds([]); setPostScope('any'); }}
                  className={`w-full flex items-center justify-between p-3 rounded-xl border text-left transition-all cursor-pointer ${
                    allAccounts
                      ? 'border-primary bg-primary/8 ring-2 ring-primary/20 shadow-sm'
                      : 'border-outline-variant/40 bg-surface-container-lowest hover:border-outline-variant'
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <div className="w-9 h-9 rounded-xl bg-primary/10 text-primary flex items-center justify-center">
                      <span className="material-symbols-outlined text-[20px]">public</span>
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-bold text-on-surface">All Connected Channels ({channelAccounts.length})</span>
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-primary/20 text-primary uppercase tracking-wide">Recommended</span>
                      </div>
                      <p className="text-[11.5px] text-on-surface-variant">
                        Replies automatically when someone comments on posts across all your connected accounts
                      </p>
                    </div>
                  </div>
                  <span className={`w-5 h-5 rounded-full border flex items-center justify-center ${allAccounts ? 'border-primary bg-primary text-on-primary' : 'border-outline-variant'}`}>
                    {allAccounts && <span className="material-symbols-outlined text-[14px]">check</span>}
                  </span>
                </button>
              )}

              <div>
                <p className="text-xs font-semibold text-on-surface-variant mb-1.5">Or choose a single account:</p>
                <div className="flex flex-wrap gap-2">
                  {channelAccounts.map((a) => {
                    const sel = !allAccounts && a.id === accountId;
                    return (
                      <button
                        key={a.id}
                        type="button"
                        onClick={() => { setPostScope('specific'); setAccountId(a.id); setPostIds([]); setSavedPosts([]); }}
                        className={`flex items-center gap-2 pl-1.5 pr-3 py-1.5 rounded-full border text-sm transition-all cursor-pointer ${
                          sel
                            ? 'border-primary bg-primary/10 font-bold text-primary ring-2 ring-primary/25 shadow-sm'
                            : 'border-outline-variant/45 bg-surface-container-lowest text-on-surface hover:border-outline-variant'
                        }`}
                      >
                        <span className="relative">
                          <img src={a.profile_picture_url || initialsAvatar(a.display_name || a.username)} alt="" referrerPolicy="no-referrer" className="w-7 h-7 rounded-full object-cover" />
                          <span className="absolute -bottom-0.5 -right-0.5 rounded-full ring-2 ring-surface-container-lowest"><ChannelBrandIcon platform={a.platform} size={12} rounded="rounded-full" /></span>
                        </span>
                        <span>{a.platform === 'instagram' ? `@${a.username.replace(/^@/, '')}` : a.display_name || a.username}</span>
                        {sel && <span className="material-symbols-outlined text-[16px] text-primary">check_circle</span>}
                      </button>
                    );
                  })}
                  {channelAccounts.length === 0 && (
                    <NavLink to="/social-accounts" className="text-sm font-semibold text-primary hover:underline">Connect an Instagram account first →</NavLink>
                  )}
                </div>
              </div>
            </div>
          </Q>

          <Q n={2} title="Which post?" hint="Pick which posts the automation will watch for comments.">
            {allAccounts ? (
              <div className="flex items-center gap-3 p-3.5 rounded-xl bg-primary/6 border border-primary/20">
                <span className="material-symbols-outlined text-primary text-[22px]">auto_awesome</span>
                <div className="text-xs text-on-surface leading-relaxed">
                  <span className="font-bold block text-sm text-on-surface">Active on every post & reel</span>
                  When <b>All accounts</b> is selected, SocialSync automatically monitors every existing and future post across all your channels.
                </div>
              </div>
            ) : (
              <>
                <div className="grid grid-cols-2 gap-2">
                  {[['specific', 'grid_view', 'Specific post', 'Only the posts you pick'], ['any', 'public', 'Any post or Reel', 'Every post, including future ones']].map(([v, ic, t, d]) => (
                    <button key={v} type="button" onClick={() => setPostScope(v)}
                      className={`flex items-center gap-2.5 p-3 rounded-xl border text-left cursor-pointer ${postScope === v ? 'border-primary bg-primary/6 ring-2 ring-primary/15' : 'border-outline-variant/40 hover:border-outline-variant'}`}>
                      <span className="material-symbols-outlined text-[20px] text-primary">{ic}</span>
                      <span><span className="block text-sm font-semibold text-on-surface">{t}</span><span className="block text-[11px] text-on-surface-variant">{d}</span></span>
                    </button>
                  ))}
                </div>
                {postScope === 'specific' && (
                  <div className="space-y-2">
                    {postIds.length > 0 && (
                      <div className="flex flex-wrap gap-2">
                        {postIds.map((pid) => {
                          const p = pickerPosts.find((x) => x.id === pid) || { id: pid };
                          return (
                            <div key={pid} className="flex items-center gap-2 pl-1 pr-2 py-1 rounded-xl border border-primary/40 bg-primary/5 max-w-full">
                              <span className="w-10 h-10 rounded-lg overflow-hidden bg-surface-container flex-shrink-0">
                                {p.image ? <img src={resolveMediaUrl(p.image)} alt="" referrerPolicy="no-referrer" className="w-full h-full object-cover" /> : <span className="w-full h-full flex items-center justify-center material-symbols-outlined text-[18px] text-on-surface-variant">image</span>}
                              </span>
                              <span className="min-w-0">
                                <span className="block text-[12.5px] font-semibold text-on-surface truncate max-w-[220px]">{p.caption || 'Selected post'}</span>
                                <span className="block text-[11px] text-on-surface-variant">{p.timestamp ? new Date(p.timestamp).toLocaleDateString() : 'Flow works on this post'}</span>
                              </span>
                              <button type="button" aria-label="Remove post" onClick={() => setPostIds((prev) => prev.filter((x) => x !== pid))}
                                className="w-6 h-6 rounded-md hover:bg-primary/15 flex items-center justify-center cursor-pointer">
                                <span className="material-symbols-outlined text-[15px] text-on-surface-variant">close</span>
                              </button>
                            </div>
                          );
                        })}
                      </div>
                    )}
                    {postsLoading ? (
                      <div className="grid grid-cols-4 sm:grid-cols-6 gap-1.5">{Array.from({ length: 6 }).map((_, i) => <div key={i} className="aspect-square rounded-lg bg-surface-container animate-pulse" />)}</div>
                    ) : pickerPosts.length === 0 ? (
                      <p className="text-xs text-on-surface-variant p-3 rounded-lg bg-surface-container-low">No posts found for this account yet.</p>
                    ) : (
                      <>
                        <p className="text-[11.5px] text-on-surface-variant">{postIds.length ? 'Tap another post to add it, or tap a selected one to remove it.' : 'Tap the post to use:'}</p>
                        <div className="grid grid-cols-4 sm:grid-cols-6 gap-1.5 max-h-64 overflow-y-auto pr-1">
                          {pickerPosts.map((p) => {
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
                      </>
                    )}
                  </div>
                )}
              </>
            )}
          </Q>

          <Q n={3} title="Which word should people comment?" hint="Type a word and press Enter. Capital letters don't matter: Link, LINK and link all work.">
            <div className="space-y-2.5">
              <div className="flex flex-wrap items-center gap-1.5 min-h-11 px-2 py-1.5 rounded-xl border border-outline-variant/50 focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/15 bg-surface-container-lowest">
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
                  placeholder={keywords.length ? 'Add another…' : 'e.g. link'}
                  className="flex-1 min-w-[120px] h-8 px-1 text-sm bg-transparent outline-none text-on-surface" />
              </div>

              {/* Quick Add Suggestions */}
              <div className="flex items-center gap-1.5 flex-wrap pt-0.5">
                <span className="text-[11.5px] font-semibold text-on-surface-variant">Click to add:</span>
                {['link', 'send', 'pdf', 'guide', 'info', 'details'].map((kw) => {
                  const has = keywords.includes(kw);
                  return (
                    <button
                      key={kw}
                      type="button"
                      disabled={has}
                      onClick={() => addKeyword(kw)}
                      className={`text-xs px-2.5 py-1 rounded-lg border transition-all cursor-pointer ${
                        has
                          ? 'border-transparent bg-surface-container text-on-surface-variant/40 cursor-not-allowed'
                          : 'border-outline-variant/50 bg-surface-container-lowest text-on-surface hover:border-primary hover:text-primary font-medium'
                      }`}
                    >
                      + {kw}
                    </button>
                  );
                })}
              </div>
            </div>
          </Q>

          <Q n={4} title="What should they get?" hint="A link, an image (or PDF/video), or both. Add just an image or file to send the document directly.">
            <div className="space-y-2.5">
              <div className={`flex items-center rounded-xl border focus-within:ring-2 focus-within:ring-primary/15 bg-surface-container-lowest ${flow.link_dm.url && !/^https?:\/\/\S+\.\S+/.test(flow.link_dm.url) ? 'border-rose-400' : 'border-outline-variant/50 focus-within:border-primary'}`}>
                <span className="material-symbols-outlined text-[18px] text-on-surface-variant pl-3">link</span>
                <input value={flow.link_dm.url} onChange={(e) => setStep('link_dm', { url: e.target.value.trim() })} placeholder="Paste your link, e.g. https://your-site.com/offer"
                  className="flex-1 h-11 px-2 text-sm bg-transparent outline-none text-on-surface" />
              </div>
              <FileAttach file={flow.link_dm.file} onChange={(f) => setStep('link_dm', { file: f })} />

              {/* Client User Manual PDF Shortcut */}
              {!flow.link_dm.file && (
                <div className="flex items-center gap-2 pt-1">
                  <span className="text-[11.5px] text-on-surface-variant">Quick document shortcut:</span>
                  <button
                    type="button"
                    onClick={() => {
                      setStep('link_dm', {
                        file: {
                          kind: 'file',
                          name: 'SocialSync_Client_User_Manual.pdf',
                          path: 'dm_files/c858c2fda0dd/SocialSync_Client_User_Manual.pdf',
                          size: 44178,
                        }
                      });
                      showToast('Attached SocialSync Client User Manual PDF', 'success');
                    }}
                    className="text-xs font-semibold px-2.5 py-1 rounded-lg bg-primary/10 text-primary border border-primary/25 hover:bg-primary/15 transition-all cursor-pointer inline-flex items-center gap-1"
                  >
                    <span className="material-symbols-outlined text-[15px]">picture_as_pdf</span>
                    Attach Client User Manual (PDF)
                  </button>
                </div>
              )}
            </div>
          </Q>

          {/* Friendly How-To-Test helper card */}
          <div className="p-4 rounded-2xl border border-primary/25 bg-primary/5 space-y-2">
            <div className="flex items-center gap-2 text-sm font-bold text-on-surface">
              <span className="material-symbols-outlined text-[20px] text-primary">lightbulb</span>
              How to test your Auto DM in 3 simple steps:
            </div>
            <ol className="text-xs text-on-surface-variant space-y-1.5 pl-6 list-decimal leading-relaxed">
              <li>From another Instagram account, comment your keyword (e.g. <span className="font-mono font-bold text-primary">{keywords[0] || 'link'}</span>) on your post.</li>
              <li>Open Instagram DMs (check <b>Message Requests</b> if you haven't messaged this account before).</li>
              <li><b>Important Meta Rule:</b> Instagram allows 1 private DM reply per comment. To test again, simply write a <b>new comment</b>!</li>
            </ol>
          </div>

          {/* Follower Gate: Send link only if they follow */}
          <div className="p-4 rounded-2xl border border-primary/30 bg-primary/5 space-y-3">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <span className="w-9 h-9 rounded-xl bg-primary/15 text-primary flex items-center justify-center">
                  <span className="material-symbols-outlined text-[22px]">person_add</span>
                </span>
                <div>
                  <div className="flex items-center gap-2">
                    <p className="text-sm font-bold text-on-surface">Send link only if they follow you</p>
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-primary/20 text-primary uppercase tracking-wide">Follower Gate</span>
                  </div>
                  <p className="text-[11.5px] text-on-surface-variant">Non-followers will be asked to follow your account first before receiving the link.</p>
                </div>
              </div>
              <Toggle
                on={flow.follow_gate.enabled}
                onChange={(v) => {
                  setStep('follow_gate', { enabled: v });
                  if (v) setStep('opening_dm', { enabled: true });
                }}
                label="Require follow"
              />
            </div>

            {flow.follow_gate.enabled && (
              <div className="pt-2.5 border-t border-primary/20 space-y-2">
                <p className="text-xs font-semibold text-on-surface">Message sent to non-followers:</p>
                <TextArea
                  value={flow.follow_gate.text}
                  onChange={(v) => setStep('follow_gate', { text: v })}
                  rows={2}
                  placeholder="Almost there! Follow us first so you don't miss the next one, then tap below 👇"
                />
                <ButtonLabel
                  value={flow.follow_gate.button}
                  onChange={(v) => setStep('follow_gate', { button: v })}
                  label="Verification button text"
                />
              </div>
            )}
          </div>


          {/* ---------------- Advanced (optional) */}
          <div className="rounded-2xl border border-outline-variant/40 bg-surface-container-lowest">
            <button type="button" onClick={() => setShowAdvanced((v) => !v)} className="w-full flex items-center gap-2 px-4 py-3 text-left cursor-pointer">
              <span className="material-symbols-outlined text-[20px] text-on-surface-variant">tune</span>
              <span className="flex-1">
                <span className="block text-sm font-semibold text-on-surface">Customize messages (optional)</span>
                <span className="block text-[11.5px] text-on-surface-variant">How the DM arrives, public reply, DM text, button names…</span>
              </span>
              <span className="material-symbols-outlined text-on-surface-variant">{showAdvanced ? 'expand_less' : 'expand_more'}</span>
            </button>
            {showAdvanced && (
              <div className="px-4 pb-4 space-y-5 border-t border-outline-variant/25 pt-4">
                <section className="space-y-2">
                  <p className="text-sm font-semibold text-on-surface">How should the DM arrive?</p>
            <div className="grid sm:grid-cols-2 gap-2.5">
              {[
                [false, 'bolt', 'Instantly', 'Recommended', 'The link is in the very first DM — even people who never messaged you get it without tapping anything.'],
                [true, 'touch_app', 'After a button tap', 'ManyChat style', 'First DM has a “Send me the link” button. Lets you add a “follow us first” step.'],
              ].map(([val, icon, title, badge, desc]) => (
                <button key={title} type="button" onClick={() => setStep('opening_dm', { enabled: val })}
                  className={`text-left p-3 rounded-xl border cursor-pointer transition-all ${flow.opening_dm.enabled === val ? 'border-primary bg-primary/6 ring-2 ring-primary/15' : 'border-outline-variant/40 hover:border-primary/50'}`}>
                  <span className="flex items-center gap-2">
                    <span className="material-symbols-outlined text-[20px] text-primary">{icon}</span>
                    <span className="text-sm font-bold text-on-surface">{title}</span>
                    <span className="ml-auto text-[10.5px] font-semibold px-1.5 py-0.5 rounded-full bg-surface-container text-on-surface-variant">{badge}</span>
                  </span>
                  <span className="block mt-1 text-[12px] text-on-surface-variant leading-snug">{desc}</span>
                </button>
              ))}
            </div>
            {!flow.opening_dm.enabled && flow.link_dm.url && flow.link_dm.file?.path && (
              <p className="text-[11.5px] text-on-surface-variant">The first DM gets two buttons: <b>{flow.link_dm.button || 'Open'}</b> and <b>{flow.link_dm.file_button || 'Send me the file'}</b> (Instagram allows only one message until they answer).</p>
            )}
            {flow.opening_dm.enabled && !tapsWork && (
              <p className="flex gap-1.5 text-[11.5px] text-amber-800 bg-amber-500/10 rounded-lg p-2">
                <span className="material-symbols-outlined text-[16px]">warning</span>
                Meta isn't sending button taps to SocialSync yet — choose “Instantly” for now.
              </p>
            )}
                </section>
                <section className="space-y-2">
                  <div className="flex items-center justify-between">
                    <p className="text-sm font-semibold text-on-surface">Public reply under their comment</p>
                    <Toggle on={flow.public_reply.enabled} onChange={(v) => setStep('public_reply', { enabled: v })} label="Reply publicly" />
                  </div>
                  {flow.public_reply.enabled && (
                    <>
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
                      <p className="text-[11.5px] text-on-surface-variant">One is picked at random each time. Tip: mention “Message Requests” so new people know where to look.</p>
                    </>
                  )}
                </section>

                {flow.opening_dm.enabled && (
                  <section className="space-y-2">
                    <p className="text-sm font-semibold text-on-surface">First DM (with the button)</p>
                    <TextArea value={flow.opening_dm.text} onChange={(v) => setStep('opening_dm', { text: v })} />
                    <ButtonLabel value={flow.opening_dm.button} onChange={(v) => setStep('opening_dm', { button: v })} />
                    {(isIg || allAccounts) && (
                      <div className="pt-1 space-y-2">
                        <div className="flex items-center justify-between">
                          <p className="text-sm font-semibold text-on-surface">Ask them to follow first</p>
                          <Toggle on={flow.follow_gate.enabled} onChange={(v) => setStep('follow_gate', { enabled: v })} label="Follow gate" />
                        </div>
                        {flow.follow_gate.enabled && (
                          <>
                            <TextArea value={flow.follow_gate.text} onChange={(v) => setStep('follow_gate', { text: v })} rows={3} />
                            <ButtonLabel value={flow.follow_gate.button} onChange={(v) => setStep('follow_gate', { button: v })} />
                          </>
                        )}
                      </div>
                    )}
                  </section>
                )}

                <section className="space-y-2">
                  <p className="text-sm font-semibold text-on-surface">{flow.opening_dm.enabled ? 'Message with the link / file' : 'The DM text'}</p>
                  <TextArea value={flow.link_dm.text} onChange={(v) => setStep('link_dm', { text: v })} rows={3} />
                  {flow.link_dm.url && <ButtonLabel value={flow.link_dm.button} onChange={(v) => setStep('link_dm', { button: v })} label="Link button text" />}
                  {!flow.opening_dm.enabled && flow.link_dm.url && flow.link_dm.file?.path && (
                    <ButtonLabel value={flow.link_dm.file_button || ''} onChange={(v) => setStep('link_dm', { file_button: v })} label="File button text" />
                  )}
                </section>

                <section className="space-y-2">
                  <p className="text-sm font-semibold text-on-surface">Matching</p>
                  <div className="flex items-center gap-1 p-1 rounded-lg bg-surface-container w-fit text-xs">
                    {[['contains', 'Comment contains the word'], ['exact', 'Comment is exactly the word']].map(([v, l]) => (
                      <button key={v} type="button" onClick={() => setFlow((f) => ({ ...f, match: v }))}
                        className={`px-2.5 py-1 rounded-md font-semibold cursor-pointer ${flow.match === v ? 'bg-surface-container-lowest text-on-surface shadow-sm' : 'text-on-surface-variant'}`}>{l}</button>
                    ))}
                  </div>
                  <label className="flex items-center gap-2.5 text-sm text-on-surface cursor-pointer">
                    <input type="checkbox" checked={flow.once_per_user} onChange={(e) => setFlow((f) => ({ ...f, once_per_user: e.target.checked }))} className="w-4 h-4 accent-[var(--color-primary,#0B7A4B)]" />
                    Send only once per person per post
                  </label>
                </section>

              </div>
            )}
          </div>
        </div>

        {/* ---------------- Preview + test */}
        <div className="lg:sticky lg:top-4 self-start space-y-4">
          {!isNew && <LiveActivity flowId={id} keyword={keywords[0]} accountName={account?.username} isActive={isActive} />}
          <PhonePreview account={account} keywords={keywords} flow={flow} tab={previewTab} setTab={setPreviewTab} />

          <div className="rounded-2xl border border-outline-variant/40 bg-surface-container-lowest p-4 space-y-2.5">
            <p className="text-sm font-bold text-on-surface flex items-center gap-1.5"><span className="material-symbols-outlined text-[18px] text-primary">science</span>Try a comment</p>
            <p className="text-[11.5px] text-on-surface-variant -mt-1">Checks if a comment matches your word. No DM is sent.</p>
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
