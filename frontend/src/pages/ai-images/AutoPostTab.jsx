import React, { useEffect, useRef, useState } from 'react';
import { useToast } from '../../context/ToastContext';
import aiImageService from '../../services/aiImageService';
import { AccountPicker, timeAgo } from './parts';

const HOURS = [1, 2, 3, 4, 6, 8, 12, 24];

export default function AutoPostTab({ brand, accounts, onSaved, onOpenBrand }) {
  const { showToast } = useToast();
  const [enabled, setEnabled] = useState(false);
  const [hours, setHours] = useState(4);
  const [mode, setMode] = useState('carousel');
  const [ids, setIds] = useState([]);
  const [requireApproval, setRequireApproval] = useState(false);
  const [startNow, setStartNow] = useState(false);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  useEffect(() => {
    const a = brand?.autopilot;
    if (!a) return;
    setEnabled(!!a.enabled);
    setHours(a.every_hours || 4);
    setMode(a.mode || 'carousel');
    setIds(a.account_ids || []);
    setRequireApproval(!!a.require_approval);
  }, [brand]);

  if (!brand) return <p className="text-sm text-on-surface-variant">Loading…</p>;
  const canEdit = !!brand.can_edit;
  const a = brand.autopilot || {};

  const save = async (nextEnabled = enabled) => {
    if (nextEnabled && ids.length === 0) { showToast('Pick at least one account.', 'error'); return; }
    setSaving(true);
    try {
      const data = await aiImageService.saveAutopilot({ enabled: nextEnabled, every_hours: hours, mode, account_ids: ids, require_approval: requireApproval, start_now: startNow });
      onSaved(data);
      showToast(nextEnabled ? `Auto-post is on: a news ${mode === 'single' ? 'image' : 'carousel'} every ${hours} h.` : 'Auto-post is off.', 'success');
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not save.', 'error');
    } finally {
      setSaving(false);
    }
  };

  const runNow = async () => {
    if (ids.length === 0) { showToast('Pick at least one account and save first.', 'error'); return; }
    setRunning(true);
    try {
      const data = await aiImageService.runAutopilotNow();
      if (data.brand) onSaved(data.brand);
      if (data.started) {
        showToast('Making and posting a news post now. The result shows here in about a minute.', 'info');
        const before = data.brand?.autopilot?.last_run;
        const beforeStatus = data.brand?.autopilot?.last_status;
        for (let i = 0; i < 60; i += 1) {
          await new Promise((ok) => setTimeout(ok, 4000));
          if (!mountedRef.current) return;
          try {
            const b = await aiImageService.getBrand();
            if (!mountedRef.current) return;
            if ((b.autopilot?.last_run && b.autopilot.last_run !== before) || (b.autopilot?.last_status && b.autopilot.last_status !== beforeStatus)) {
              onSaved(b);
              const st = b.autopilot.last_status || '';
              showToast(st || 'Done.', st.startsWith('Failed') ? 'error' : 'success');
              break;
            }
          } catch {
            // tolerate transient poll failure
          }
        }
      } else if (data.skipped) {
        showToast(data.reason || 'Auto-post was skipped.', 'info');
      } else {
        showToast(`Posted: ${data.title}`, 'success');
      }
    } catch (e) {
      const d = e?.response?.data;
      if (d?.brand) onSaved(d.brand);
      showToast(d?.error || 'Auto-post failed.', 'error');
    } finally {
      setRunning(false);
    }
  };

  const nextAt = a.enabled && a.last_run ? new Date(new Date(a.last_run).getTime() + (a.every_hours || 4) * 3600000) : null;

  return (
    <div className="max-w-3xl space-y-4">
      <div className="p-4 rounded-2xl border border-primary/20 bg-gradient-to-br from-primary/8 to-transparent flex items-start gap-3">
        <span className="material-symbols-outlined text-primary text-[26px]">autorenew</span>
        <div className="text-[13px] text-on-surface space-y-1">
          <p className="font-bold">Post tech news automatically</p>
          <p className="text-on-surface-variant">Every few hours we pick the newest story you haven’t used, draw it with your <button type="button" onClick={onOpenBrand} className="text-primary font-semibold hover:underline cursor-pointer">brand kit</button> and post it to the accounts you choose. You’ll get a notification if a post fails.</p>
        </div>
      </div>

      {!canEdit && <p className="p-3 rounded-xl bg-surface-container text-[12.5px] text-on-surface-variant">Only an admin can change auto-post.</p>}

      <div className="bg-surface-container-lowest p-4 sm:p-5 rounded-2xl border border-outline-variant/30 shadow-xs space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-[15px] font-bold text-on-surface">Auto-post is {a.enabled ? <span className="text-emerald-700">on</span> : <span className="text-on-surface-variant">off</span>}</p>
            <p className="text-[12px] text-on-surface-variant">
              {a.last_run ? `Last run ${timeAgo(a.last_run)}` : 'Not run yet'}
              {nextAt ? ` · next around ${nextAt.toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' })}` : ''}
            </p>
          </div>
          <button type="button" role="switch" aria-checked={enabled} disabled={!canEdit || saving}
            onClick={() => { const v = !enabled; setEnabled(v); save(v); }}
            className={`relative w-12 h-7 rounded-full transition-colors cursor-pointer disabled:opacity-50 ${enabled ? 'bg-emerald-500' : 'bg-outline-variant'}`}>
            <span className={`absolute top-0.5 w-6 h-6 rounded-full bg-white shadow transition-all ${enabled ? 'left-[22px]' : 'left-0.5'}`} />
          </button>
        </div>
        {a.last_status && (
          <p className={`text-[12px] px-3 py-2 rounded-lg ${a.last_status.startsWith('Failed') ? 'bg-error-container/40 text-error' : 'bg-emerald-500/10 text-emerald-800'}`}>{a.last_status}</p>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="block">
            <span className="text-[12.5px] font-semibold text-on-surface">How often</span>
            <select disabled={!canEdit} value={hours} onChange={(e) => setHours(Number(e.target.value))}
              className="mt-1 w-full h-9 px-2.5 rounded-lg border border-outline-variant/50 bg-white text-[13px]">
              {HOURS.map((h) => <option key={h} value={h}>Every {h} hour{h === 1 ? '' : 's'}{h === 24 ? ' (once a day)' : ''}</option>)}
            </select>
          </label>
          <label className="block">
            <span className="text-[12.5px] font-semibold text-on-surface">Post type</span>
            <select disabled={!canEdit} value={mode} onChange={(e) => setMode(e.target.value)}
              className="mt-1 w-full h-9 px-2.5 rounded-lg border border-outline-variant/50 bg-white text-[13px]">
              <option value="carousel">Carousel (cover + key point + follow us)</option>
              <option value="single">Single image</option>
            </select>
          </label>
        </div>
        <div className="space-y-1.5">
          <span className="text-[12.5px] font-semibold text-on-surface">Post to</span>
          <AccountPicker accounts={accounts} selected={ids} onChange={canEdit ? setIds : () => {}} />
        </div>
        <label className="flex items-center gap-2 text-[12.5px] text-on-surface cursor-pointer">
          <input type="checkbox" checked={requireApproval} onChange={(e) => setRequireApproval(e.target.checked)} disabled={!canEdit} />
          Require in-app approval (send to Approvals Queue instead of posting automatically)
        </label>
        {!a.enabled && (
          <label className="flex items-center gap-2 text-[12.5px] text-on-surface cursor-pointer">
            <input type="checkbox" checked={startNow} onChange={(e) => setStartNow(e.target.checked)} disabled={!canEdit} />
            Make the first post right away (otherwise after the first interval)
          </label>
        )}
        {canEdit && (
          <div className="flex flex-wrap gap-2 pt-1">
            <button type="button" onClick={() => save(enabled)} disabled={saving}
              className="h-10 px-4 rounded-lg bg-primary text-on-primary text-[13px] font-bold cursor-pointer disabled:opacity-50">{saving ? 'Saving…' : 'Save settings'}</button>
            <button type="button" onClick={runNow} disabled={running || ids.length === 0}
              className="h-10 px-4 rounded-lg border border-outline-variant/50 text-[13px] font-bold inline-flex items-center gap-1.5 hover:bg-surface-container cursor-pointer disabled:opacity-50">
              <span className={`material-symbols-outlined text-[17px] ${running ? 'animate-spin' : ''}`}>{running ? 'progress_activity' : 'play_arrow'}</span>
              {running ? 'Posting…' : 'Post one now'}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
