import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import api from '../../services/api';
import { ADJUSTMENTS, FILTER_ORDER, filterLabel, previewStyle } from './photoFilters';

const TEXT_COLOURS = ['#ffffff', '#000000', '#facc15', '#ef4444', '#3b82f6', '#22c55e', '#ec4899', '#f97316'];
const TEXT_FONTS = [
  { id: 'strong', label: 'Strong', css: { fontFamily: 'Poppins, system-ui, sans-serif', fontWeight: 700 } },
  { id: 'classic', label: 'Classic', css: { fontFamily: 'Poppins, system-ui, sans-serif', fontWeight: 500 } },
  { id: 'serif', label: 'Serif', css: { fontFamily: 'Lora, Georgia, serif', fontWeight: 700 } },
  { id: 'modern', label: 'Modern', css: { fontFamily: 'Outfit, system-ui, sans-serif', fontWeight: 700 } },
];
const fontCss = (id) => (TEXT_FONTS.find((f) => f.id === id) || TEXT_FONTS[0]).css;
let uid = 0;
const newId = () => `i${Date.now().toString(36)}${(uid += 1)}`;

const RATIOS = [
  { id: 'original', label: 'Original' },
  { id: '1:1', label: '1:1', w: 1, h: 1 },
  { id: '4:5', label: '4:5', w: 4, h: 5 },
  { id: '16:9', label: '16:9', w: 16, h: 9 },
  { id: '9:16', label: '9:16', w: 9, h: 16 },
];
const EMPTY_EDITS = { filter: 'original', brightness: 0, contrast: 0, fade: 0, saturation: 0, temperature: 0, vignette: 0, texts: [], overlays: [] };

function Layers({ style }) {
  return style.layers.map((l, i) => (
    <div key={i} className="absolute inset-0 pointer-events-none" style={{ background: l.background, opacity: l.opacity }} />
  ));
}

/**
 * Instagram-style photo editor: Crop (shape, drag, zoom) -> Filters -> Adjustments.
 * onApply({ x, y, w, h, ratio, edits }) - x/y/w/h = visible part as fractions (0-1) of the full photo.
 */
export default function CropModal({
  src, ratio: startRatio = '1:1', initialEdits = null, initialTab = 'crop', busy = false, onApply, onClose, onRemove = null,
}) {
  const [tab, setTab] = useState(initialTab || 'crop');
  const [activeId, setActiveId] = useState(null);
  const [library, setLibrary] = useState(null);
  const itemDrag = useRef(null);
  const [ratio, setRatio] = useState(RATIOS.some((r) => r.id === startRatio) ? startRatio : '1:1');
  const [nat, setNat] = useState(null);
  const [zoom, setZoom] = useState(1);
  const [off, setOff] = useState({ x: 0, y: 0 });
  const [edits, setEdits] = useState({ ...EMPTY_EDITS, ...(initialEdits || {}) });
  const drag = useRef(null);
  const areaRef = useRef(null);
  const [areaW, setAreaW] = useState(460);
  useEffect(() => {
    const el = areaRef.current;
    if (!el) return undefined;
    const update = () => setAreaW(el.clientWidth);
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const r = RATIOS.find((x) => x.id === ratio) || RATIOS[1];
  const aspect = r.id === 'original' ? (nat ? nat.w / nat.h : 1) : r.w / r.h;
  const FRAME_MAX_W = Math.max(200, Math.min(460, areaW - 24));   // fits small phones without squashing
  const FRAME_MAX_H = Math.min(460, Math.round(FRAME_MAX_W * 1.25));
  let fw = FRAME_MAX_W;
  let fh = fw / aspect;
  if (fh > FRAME_MAX_H) { fh = FRAME_MAX_H; fw = fh * aspect; }

  const base = nat ? Math.max(fw / nat.w, fh / nat.h) : 1;
  const dw = nat ? nat.w * base * zoom : fw;
  const dh = nat ? nat.h * base * zoom : fh;

  const clamp = useCallback((o, w = dw, h = dh) => ({
    x: Math.min(0, Math.max(fw - w, o.x)),
    y: Math.min(0, Math.max(fh - h, o.y)),
  }), [dw, dh, fw, fh]);

  const center = useCallback(() => {
    if (!nat) return;
    setOff({ x: (fw - dw) / 2, y: (fh - dh) / 2 });
  }, [nat, fw, fh, dw, dh]);
  useEffect(() => { center(); }, [nat, ratio, areaW]); // eslint-disable-line react-hooks/exhaustive-deps

  const changeZoom = (z) => {
    if (!nat) return;
    const cx = (fw / 2 - off.x) / dw;
    const cy = (fh / 2 - off.y) / dh;
    const ndw = nat.w * base * z;
    const ndh = nat.h * base * z;
    setZoom(z);
    setOff(clamp({ x: fw / 2 - cx * ndw, y: fh / 2 - cy * ndh }, ndw, ndh));
  };

  const onDown = (e) => {
    if (tab !== 'crop') return;
    const p = e.touches ? e.touches[0] : e;
    drag.current = { sx: p.clientX, sy: p.clientY, ox: off.x, oy: off.y };
  };
  const onMove = (e) => {
    if (!drag.current) return;
    const p = e.touches ? e.touches[0] : e;
    setOff(clamp({ x: drag.current.ox + (p.clientX - drag.current.sx), y: drag.current.oy + (p.clientY - drag.current.sy) }));
  };
  const onUp = () => { drag.current = null; };

  useEffect(() => {
    const k = (e) => { if (e.key === 'Escape' && !busy) onClose?.(); };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [onClose, busy]);

  const style = useMemo(() => previewStyle(edits), [edits]);

  // ---- text + overlay items (positions are 0-1 of the frame, which is the final photo)
  const texts = edits.texts || [];
  const overlays = edits.overlays || [];
  const updItem = (kind, id, patch) => setEdits((p) => ({ ...p, [kind]: (p[kind] || []).map((t) => (t.id === id ? { ...t, ...patch } : t)) }));
  const delItem = (kind, id) => { setEdits((p) => ({ ...p, [kind]: (p[kind] || []).filter((t) => t.id !== id) })); setActiveId(null); };
  const addText = () => {
    const t = { id: newId(), text: 'Your text', x: 0.5, y: 0.5, size: 0.08, color: '#ffffff', font: 'strong', bg: false };
    setEdits((p) => ({ ...p, texts: [...(p.texts || []), t] }));
    setActiveId(t.id);
  };
  const addOverlay = (asset) => {
    const o = { id: newId(), media_id: asset.id, url: asset.file_url || asset.thumbnail_url, x: 0.8, y: 0.15, w: 0.25, opacity: 1 };
    setEdits((p) => ({ ...p, overlays: [...(p.overlays || []), o] }));
    setActiveId(o.id);
  };
  const loadLibrary = async () => {
    try {
      const { data } = await api.get('/api/media/', { params: { file_type: 'image' } });
      setLibrary(Array.isArray(data) ? data : data?.results || []);
    } catch { setLibrary([]); }
  };
  useEffect(() => { if (tab === 'overlay' && library === null) loadLibrary(); }, [tab]); // eslint-disable-line react-hooks/exhaustive-deps
  const uploadOverlay = async (file) => {
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const { data } = await api.post('/api/media/', fd, { headers: { 'Content-Type': 'multipart/form-data' } });
      setLibrary((l) => [data, ...(l || [])]);
      addOverlay(data);
    } catch { /* shown by the list staying empty */ }
  };
  const startItemDrag = (e, kind, item) => {
    e.stopPropagation();
    setActiveId(item.id);
    const p = e.touches ? e.touches[0] : e;
    itemDrag.current = { kind, id: item.id, sx: p.clientX, sy: p.clientY, ox: item.x, oy: item.y };
  };
  const moveItem = (e) => {
    if (!itemDrag.current) return;
    const p = e.touches ? e.touches[0] : e;
    const d = itemDrag.current;
    updItem(d.kind, d.id, {
      x: Math.min(1, Math.max(0, d.ox + (p.clientX - d.sx) / fw)),
      y: Math.min(1, Math.max(0, d.oy + (p.clientY - d.sy) / fh)),
    });
  };
  const activeText = texts.find((t) => t.id === activeId);
  const activeOverlay = overlays.find((o) => o.id === activeId);
  const setAdj = (key, v) => setEdits((p) => ({ ...p, [key]: v }));

  const apply = () => {
    if (!nat) return;
    onApply?.({
      x: Math.max(0, -off.x / dw),
      y: Math.max(0, -off.y / dh),
      w: Math.min(1, fw / dw),
      h: Math.min(1, fh / dh),
      ratio: r.id === 'original' ? null : ratio,
      edits,
    });
  };

  const TABS = [
    { id: 'crop', label: 'Ratio', icon: 'crop' },
    { id: 'filters', label: 'Filter', icon: 'auto_awesome' },
    { id: 'adjust', label: 'Edit', icon: 'tune' },
    { id: 'text', label: 'Text', icon: 'title' },
    { id: 'overlay', label: 'Overlay', icon: 'add_photo_alternate' },
  ];
  const changedAdj = ADJUSTMENTS.some((a) => Number(edits[a.key]) !== 0);

  return (
    <div className="fixed inset-0 z-[110] flex items-center justify-center p-2 sm:p-4">
      <div className="absolute inset-0 bg-black/70" onClick={() => !busy && onClose?.()} />
      <div role="dialog" aria-modal="true" aria-label="Edit photo"
        className="relative w-full max-w-[920px] max-h-[96vh] overflow-hidden rounded-2xl bg-surface-container-lowest shadow-2xl flex flex-col">
        <div className="flex items-center justify-between px-4 sm:px-5 py-3 border-b border-outline-variant/30">
          <button type="button" onClick={onClose} disabled={busy} aria-label="Close"
            className="w-9 h-9 rounded-lg hover:bg-surface-container flex items-center justify-center cursor-pointer">
            <span className="material-symbols-outlined">close</span>
          </button>
          <h3 className="text-base font-bold text-on-surface">Edit photo</h3>
          <button type="button" onClick={apply} disabled={busy || !nat}
            className="h-9 px-4 rounded-lg bg-primary text-on-primary text-sm font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-60">
            <span className={`material-symbols-outlined text-[18px] ${busy ? 'animate-spin' : ''}`}>{busy ? 'progress_activity' : 'check'}</span>
            {busy ? 'Saving…' : 'Done'}
          </button>
        </div>

        <div className="flex-1 overflow-y-auto md:overflow-hidden flex flex-col md:flex-row min-h-0">
          {/* photo */}
          <div ref={areaRef} className="md:flex-1 bg-neutral-950 flex flex-col items-center justify-center p-3 sm:p-5 gap-3">
            <div
              className={`relative overflow-hidden rounded-lg bg-neutral-900 select-none touch-none ${tab === 'crop' ? 'cursor-grab active:cursor-grabbing' : ''}`}
              style={{ width: fw, height: fh }}
              onMouseDown={onDown} onMouseMove={(e) => { onMove(e); moveItem(e); }} onMouseUp={() => { onUp(); itemDrag.current = null; }} onMouseLeave={() => { onUp(); itemDrag.current = null; }}
              onTouchStart={onDown} onTouchMove={(e) => { onMove(e); moveItem(e); }} onTouchEnd={() => { onUp(); itemDrag.current = null; }}
            >
              <img src={src} alt="Photo" draggable={false}
                onLoad={(e) => setNat({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
                className="absolute max-w-none pointer-events-none"
                style={{ width: dw, height: dh, left: off.x, top: off.y, filter: style.filter }} />
              <Layers style={style} />
              {overlays.map((o) => (
                <img key={o.id} src={o.url} alt="" draggable={false}
                  onMouseDown={(e) => startItemDrag(e, 'overlays', o)} onTouchStart={(e) => startItemDrag(e, 'overlays', o)}
                  className={`absolute -translate-x-1/2 -translate-y-1/2 cursor-move ${activeId === o.id && tab === 'overlay' ? 'ring-2 ring-primary' : ''}`}
                  style={{ left: `${o.x * 100}%`, top: `${o.y * 100}%`, width: o.w * fw, opacity: o.opacity }} />
              ))}
              {texts.map((t) => (
                <div key={t.id}
                  onMouseDown={(e) => startItemDrag(e, 'texts', t)} onTouchStart={(e) => startItemDrag(e, 'texts', t)}
                  className={`absolute -translate-x-1/2 -translate-y-1/2 whitespace-pre text-center cursor-move leading-[1.2] ${activeId === t.id && tab === 'text' ? 'outline outline-2 outline-dashed outline-white/80' : ''}`}
                  style={{
                    left: `${t.x * 100}%`, top: `${t.y * 100}%`, fontSize: t.size * fw, color: t.color, ...fontCss(t.font),
                    ...(t.bg ? {
                      background: (parseInt(t.color.slice(1, 3), 16) + parseInt(t.color.slice(3, 5), 16) + parseInt(t.color.slice(5, 7), 16)) / 3 > 140 ? 'rgba(0,0,0,0.59)' : 'rgba(255,255,255,0.86)',
                      padding: `${t.size * fw * 0.25}px ${t.size * fw * 0.5}px`, borderRadius: t.size * fw * 0.35,
                    } : { textShadow: '0 1px 3px rgba(0,0,0,0.35)' }),
                  }}>
                  {t.text || ' '}
                </div>
              ))}
              {tab === 'crop' && (
                <div className="absolute inset-0 pointer-events-none">
                  <div className="absolute inset-y-0 left-1/3 w-px bg-white/45" />
                  <div className="absolute inset-y-0 left-2/3 w-px bg-white/45" />
                  <div className="absolute inset-x-0 top-1/3 h-px bg-white/45" />
                  <div className="absolute inset-x-0 top-2/3 h-px bg-white/45" />
                  <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-5 h-5">
                    <div className="absolute left-1/2 inset-y-0 w-px bg-white/80" />
                    <div className="absolute top-1/2 inset-x-0 h-px bg-white/80" />
                  </div>
                </div>
              )}
            </div>
            {tab === 'crop' && (
              <div className="w-full max-w-[460px] space-y-2.5">
                <div className="flex justify-center gap-1.5 flex-wrap">
                  {RATIOS.map((x) => (
                    <button key={x.id} type="button" onClick={() => { setRatio(x.id); setZoom(1); }}
                      className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${ratio === x.id ? 'bg-white text-neutral-900' : 'bg-white/10 text-white/80 hover:bg-white/20'}`}>
                      {x.label}
                    </button>
                  ))}
                </div>
                <div className="flex items-center gap-3 text-white/80">
                  <span className="material-symbols-outlined text-[18px]">zoom_out</span>
                  <input type="range" min="1" max="4" step="0.01" value={zoom} aria-label="Zoom"
                    onChange={(e) => changeZoom(Number(e.target.value))} className="flex-1 accent-white" />
                  <span className="material-symbols-outlined text-[18px]">zoom_in</span>
                  <button type="button" onClick={() => { setZoom(1); setTimeout(center, 0); }}
                    className="h-8 px-2.5 rounded-lg bg-white/10 hover:bg-white/20 text-[12px] font-semibold inline-flex items-center gap-1 cursor-pointer">
                    <span className="material-symbols-outlined text-[16px]">center_focus_strong</span>Centre
                  </button>
                </div>
                <p className="text-[11px] text-white/60 text-center">Drag the photo to move it. Put your subject on the cross.</p>
              </div>
            )}
          </div>

          {/* side panel */}
          <div className="md:w-[330px] border-t md:border-t-0 md:border-l border-outline-variant/30 flex flex-col min-h-0">
            <div className="grid grid-cols-5 border-b border-outline-variant/30">
              {TABS.map((t) => (
                <button key={t.id} type="button" onClick={() => setTab(t.id)}
                  className={`h-14 text-[11.5px] font-semibold flex flex-col items-center justify-center gap-0.5 cursor-pointer border-b-2 ${tab === t.id ? 'border-on-surface text-on-surface' : 'border-transparent text-on-surface-variant hover:text-on-surface'}`}>
                  <span className="material-symbols-outlined text-[19px]">{t.icon}</span>{t.label}
                </button>
              ))}
            </div>
            <div className="flex-1 overflow-y-auto p-4">
              {tab === 'crop' && (
                <div className="space-y-3 text-[12.5px] text-on-surface-variant">
                  <p><b className="text-on-surface">Shape:</b> Original keeps your photo as it is. 1:1 is square, 4:5 is the tallest feed post, 16:9 is wide, 9:16 is for Stories and Reels.</p>
                  <p>Then open <b className="text-on-surface">Filters</b> and <b className="text-on-surface">Adjustments</b> to change the look. Press <b className="text-on-surface">Done</b> when you’re happy.</p>
                </div>
              )}
              {tab === 'filters' && (
                <div className="grid grid-cols-3 gap-2.5">
                  {FILTER_ORDER.map((id) => {
                    const st = previewStyle({ filter: id });
                    const on = (edits.filter || 'original') === id;
                    return (
                      <button key={id} type="button" onClick={() => setEdits((p) => ({ ...p, filter: id }))}
                        className="text-center cursor-pointer">
                        <span className={`relative block aspect-square rounded-lg overflow-hidden border-2 ${on ? 'border-primary' : 'border-transparent'}`}>
                          <img src={src} alt="" className="w-full h-full object-cover" style={{ filter: st.filter }} />
                          <Layers style={st} />
                        </span>
                        <span className={`block mt-1 text-[11.5px] ${on ? 'font-bold text-primary' : 'text-on-surface-variant'}`}>{filterLabel(id)}</span>
                      </button>
                    );
                  })}
                </div>
              )}
              {tab === 'adjust' && (
                <div className="space-y-4">
                  {ADJUSTMENTS.map((a) => (
                    <div key={a.key}>
                      <div className="flex items-center justify-between text-[13px]">
                        <span className="font-semibold text-on-surface">{a.label}</span>
                        <span className="flex items-center gap-2">
                          <span className="tabular-nums text-on-surface-variant w-8 text-right">{edits[a.key]}</span>
                          {Number(edits[a.key]) !== 0 && (
                            <button type="button" onClick={() => setAdj(a.key, 0)} className="text-[11.5px] font-semibold text-primary cursor-pointer">Reset</button>
                          )}
                        </span>
                      </div>
                      <input type="range" min={a.min} max={a.max} step="1" value={edits[a.key]} aria-label={a.label}
                        onChange={(e) => setAdj(a.key, Number(e.target.value))} className="w-full accent-[#0B7A4B]" />
                    </div>
                  ))}
                  {changedAdj && (
                    <button type="button" onClick={() => setEdits((p) => ({ ...p, brightness: 0, contrast: 0, fade: 0, saturation: 0, temperature: 0, vignette: 0 }))}
                      className="text-[12px] font-semibold text-primary cursor-pointer">Reset all adjustments</button>
                  )}
                </div>
              )}
              {tab === 'text' && (
                <div className="space-y-3">
                  <button type="button" onClick={addText}
                    className="w-full h-10 rounded-lg bg-primary text-on-primary text-sm font-semibold inline-flex items-center justify-center gap-1.5 cursor-pointer">
                    <span className="material-symbols-outlined text-[18px]">add</span>Add text
                  </button>
                  {texts.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {texts.map((t, i) => (
                        <button key={t.id} type="button" onClick={() => setActiveId(t.id)}
                          className={`max-w-[140px] truncate px-2.5 py-1 rounded-full text-[12px] font-semibold cursor-pointer border ${activeId === t.id ? 'border-primary text-primary bg-primary/8' : 'border-outline-variant/50 text-on-surface'}`}>
                          {t.text || `Text ${i + 1}`}
                        </button>
                      ))}
                    </div>
                  )}
                  {activeText ? (
                    <div className="space-y-3 p-3 rounded-xl border border-outline-variant/40">
                      <textarea rows={2} value={activeText.text} onChange={(e) => updItem('texts', activeText.id, { text: e.target.value.slice(0, 200) })}
                        className="w-full px-2.5 py-2 rounded-lg border border-outline-variant/50 bg-white text-[13px] focus:outline-none focus:border-primary resize-y" />
                      <div className="flex flex-wrap gap-1.5">
                        {TEXT_FONTS.map((f) => (
                          <button key={f.id} type="button" onClick={() => updItem('texts', activeText.id, { font: f.id })}
                            className={`px-2.5 py-1 rounded-lg text-[12px] cursor-pointer border ${activeText.font === f.id ? 'border-primary text-primary bg-primary/8' : 'border-outline-variant/50'}`}
                            style={f.css}>{f.label}</button>
                        ))}
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {TEXT_COLOURS.map((c) => (
                          <button key={c} type="button" aria-label={`Colour ${c}`} onClick={() => updItem('texts', activeText.id, { color: c })}
                            className={`w-7 h-7 rounded-full border-2 cursor-pointer ${activeText.color === c ? 'border-primary scale-110' : 'border-outline-variant/50'}`} style={{ background: c }} />
                        ))}
                      </div>
                      <label className="block text-[12px] font-semibold text-on-surface">Size
                        <input type="range" min="0.03" max="0.25" step="0.005" value={activeText.size}
                          onChange={(e) => updItem('texts', activeText.id, { size: Number(e.target.value) })} className="w-full accent-[#0B7A4B]" />
                      </label>
                      <label className="flex items-center gap-2 text-[12.5px] cursor-pointer">
                        <input type="checkbox" checked={!!activeText.bg} onChange={(e) => updItem('texts', activeText.id, { bg: e.target.checked })} />
                        Background box behind the text
                      </label>
                      <button type="button" onClick={() => delItem('texts', activeText.id)}
                        className="text-[12px] font-semibold text-error cursor-pointer inline-flex items-center gap-1">
                        <span className="material-symbols-outlined text-[16px]">delete</span>Remove this text
                      </button>
                    </div>
                  ) : (
                    <p className="text-[12px] text-on-surface-variant">Add text, then drag it on the photo to place it.</p>
                  )}
                </div>
              )}
              {tab === 'overlay' && (
                <div className="space-y-3">
                  <p className="text-[12px] text-on-surface-variant">Put a logo, sticker or another picture on top. Drag it on the photo to place it.</p>
                  <label className="w-full h-10 rounded-lg border border-dashed border-primary/50 text-primary text-sm font-semibold inline-flex items-center justify-center gap-1.5 cursor-pointer hover:bg-primary/5">
                    <span className="material-symbols-outlined text-[18px]">upload</span>Upload a picture (PNG works best)
                    <input type="file" accept="image/*" className="hidden" onChange={(e) => { uploadOverlay(e.target.files?.[0]); e.target.value = ''; }} />
                  </label>
                  {activeOverlay && (
                    <div className="space-y-2 p-3 rounded-xl border border-outline-variant/40">
                      <label className="block text-[12px] font-semibold text-on-surface">Size
                        <input type="range" min="0.05" max="1" step="0.01" value={activeOverlay.w}
                          onChange={(e) => updItem('overlays', activeOverlay.id, { w: Number(e.target.value) })} className="w-full accent-[#0B7A4B]" />
                      </label>
                      <label className="block text-[12px] font-semibold text-on-surface">See-through
                        <input type="range" min="0.1" max="1" step="0.05" value={activeOverlay.opacity}
                          onChange={(e) => updItem('overlays', activeOverlay.id, { opacity: Number(e.target.value) })} className="w-full accent-[#0B7A4B]" />
                      </label>
                      <button type="button" onClick={() => delItem('overlays', activeOverlay.id)}
                        className="text-[12px] font-semibold text-error cursor-pointer inline-flex items-center gap-1">
                        <span className="material-symbols-outlined text-[16px]">delete</span>Remove this overlay
                      </button>
                    </div>
                  )}
                  <p className="text-[11.5px] font-semibold text-on-surface-variant uppercase tracking-wide">From your library</p>
                  {library === null ? <p className="text-[12px] text-on-surface-variant">Loading…</p> : library.length === 0 ? (
                    <p className="text-[12px] text-on-surface-variant">No pictures yet. Upload one above.</p>
                  ) : (
                    <div className="grid grid-cols-4 gap-1.5">
                      {library.slice(0, 40).map((a) => (
                        <button key={a.id} type="button" onClick={() => addOverlay(a)} title={a.filename}
                          className="aspect-square rounded-md overflow-hidden border border-outline-variant/40 hover:border-primary bg-surface-container cursor-pointer">
                          <img src={a.thumbnail_url || a.file_url} alt="" className="w-full h-full object-contain" loading="lazy" />
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
            {onRemove && (
              <div className="p-3 border-t border-outline-variant/30">
                <button type="button" onClick={onRemove} disabled={busy}
                  className="w-full h-10 rounded-lg text-sm font-semibold text-error hover:bg-error-container/30 inline-flex items-center justify-center gap-1 cursor-pointer">
                  <span className="material-symbols-outlined text-[18px]">undo</span>Remove all edits (back to original)
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
