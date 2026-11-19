import React, { useEffect, useMemo, useRef, useState } from 'react';

const fmt = (ms) => {
  const s = Math.max(0, Math.round(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

const POINTS = 1200;      // waveform detail for the whole song
const WINDOW_W = 240;     // width of the selection box (px), like Instagram
const BAR_STEP = 7;       // px from one bar to the next

/** Real waveform of the whole song (Web Audio); a gentle pattern if the file can't be read. */
function useWaveform(src) {
  const [peaks, setPeaks] = useState(null);
  useEffect(() => {
    let off = false;
    setPeaks(null);
    if (!src) return undefined;
    (async () => {
      try {
        const buf = await (await fetch(src)).arrayBuffer();
        const Ctx = window.AudioContext || window.webkitAudioContext;
        const ctx = new Ctx();
        const audio = await ctx.decodeAudioData(buf);
        const data = audio.getChannelData(0);
        const step = Math.max(1, Math.floor(data.length / POINTS));
        const out = [];
        for (let i = 0; i < POINTS; i += 1) {
          let sum = 0; let n = 0;
          for (let j = i * step; j < Math.min(data.length, (i + 1) * step); j += 32) { sum += Math.abs(data[j]); n += 1; }
          out.push(n ? sum / n : 0);
        }
        const top = Math.max(...out, 0.0001);
        if (!off) setPeaks(out.map((v) => 0.12 + 0.88 * Math.min(1, v / top)));
        ctx.close?.();
      } catch {
        if (!off) setPeaks(Array.from({ length: POINTS }, (_, i) => 0.3 + 0.5 * Math.abs(Math.sin(i * 0.37) * Math.cos(i * 0.11))));
      }
    })();
    return () => { off = true; };
  }, [src]);
  return peaks;
}

/**
 * Instagram-style audio trim: the box stays in the middle and the song slides under it.
 * Tap the circle for 15 / 30 / 60 / 90 s, drag the song (or tap the line above) to pick the part,
 * press play to hear exactly that part.
 */
export default function AudioTrimmer({ src, durationMs, startMs = 0, clipMs = 15000, onChange, maxClipMs = 90000 }) {
  const audioRef = useRef(null);
  const boxRef = useRef(null);
  const lineRef = useRef(null);
  const drag = useRef(null);
  const [playing, setPlaying] = useState(false);
  const [now, setNow] = useState(0);
  const [realDur, setRealDur] = useState(durationMs || 0);
  const [boxW, setBoxW] = useState(600);
  const dur = realDur || durationMs || 0;
  const peaks = useWaveform(src);

  const clip = Math.min(clipMs, dur || clipMs, maxClipMs);
  const start = Math.min(Math.max(0, startMs), Math.max(0, dur - clip));
  const choices = useMemo(() => [15000, 30000, 60000, 90000].filter((c) => !dur || c <= Math.max(dur, 15000)), [dur]);

  useEffect(() => {
    const el = boxRef.current;
    if (!el) return undefined;
    const ro = new ResizeObserver(() => setBoxW(el.clientWidth || 600));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const set = (s, c = clip) => onChange?.({ start_ms: Math.round(Math.min(Math.max(0, s), Math.max(0, dur - c))), clip_ms: c });

  const stop = () => { audioRef.current?.pause(); setPlaying(false); };
  const play = () => {
    const el = audioRef.current;
    if (!el) return;
    el.currentTime = start / 1000;
    el.play().then(() => setPlaying(true)).catch(() => setPlaying(false));
  };
  useEffect(() => () => audioRef.current?.pause(), []);
  useEffect(() => { if (playing) play(); }, [start, clip]); // eslint-disable-line react-hooks/exhaustive-deps

  const onTime = (e) => {
    const t = e.currentTarget.currentTime * 1000;
    setNow(t);
    if (t >= start + clip) e.currentTarget.currentTime = start / 1000;   // loop the chosen part
  };

  // ---- geometry: the box is fixed in the middle, the song strip moves
  const pxPerMs = WINDOW_W / Math.max(clip, 1);
  const songW = Math.max(WINDOW_W, dur * pxPerMs);
  const windowLeft = (boxW - WINDOW_W) / 2;
  const offset = windowLeft - start * pxPerMs;
  const nBars = Math.max(8, Math.floor(songW / BAR_STEP));
  const bars = useMemo(() => {
    const src2 = peaks || Array.from({ length: POINTS }, () => 0.35);
    return Array.from({ length: nBars }, (_, i) => src2[Math.min(src2.length - 1, Math.floor((i / nBars) * src2.length))]);
  }, [peaks, nBars]);
  const playedMs = playing ? Math.min(clip, Math.max(0, now - start)) : 0;

  // two loudest moments of the song = suggested parts (the pink dots on the line)
  const highlights = useMemo(() => {
    if (!peaks || !dur) return [];
    const win = Math.max(1, Math.round((clip / dur) * POINTS));
    const scores = peaks.map((_, i) => peaks.slice(i, i + win).reduce((a, b) => a + b, 0));
    const picks = [];
    [...scores.keys()].sort((a, b) => scores[b] - scores[a]).forEach((i) => {
      if (picks.length < 2 && picks.every((p) => Math.abs(p - i) > win)) picks.push(i);
    });
    return picks.map((i) => (i / POINTS) * dur);
  }, [peaks, dur, clip]);

  const pointerX = (e) => (e.touches ? e.touches[0].clientX : e.clientX);
  const onDown = (e) => { if (dur) drag.current = { x: pointerX(e), start }; };
  const onMove = (e) => {
    if (!drag.current) return;
    set(drag.current.start - (pointerX(e) - drag.current.x) / pxPerMs);
  };
  const onUp = () => { drag.current = null; };
  const onLine = (e) => {
    if (!dur || !lineRef.current) return;
    const r = lineRef.current.getBoundingClientRect();
    set(((pointerX(e) - r.left) / r.width) * dur - clip / 2);
  };
  const nextLength = () => {
    const i = choices.indexOf(clip);
    set(start, choices[(i + 1) % choices.length] || 15000);
  };

  return (
    <div className="space-y-3 select-none">
      <audio ref={audioRef} src={src} preload="auto" className="hidden" onTimeUpdate={onTime} onEnded={() => setPlaying(false)}
        onLoadedMetadata={(e) => { if (Number.isFinite(e.currentTarget.duration)) setRealDur(Math.round(e.currentTarget.duration * 1000)); }} />

      {/* length circle · whole-song line · play */}
      <div className="flex items-center gap-3">
        <button type="button" onClick={nextLength} title="Change length (15 / 30 / 60 / 90 s)"
          className="w-11 h-11 flex-shrink-0 rounded-full border-2 border-on-surface/80 text-on-surface text-[14px] font-semibold tabular-nums hover:bg-surface-container cursor-pointer">
          {Math.round(clip / 1000)}
        </button>
        <div ref={lineRef} onClick={onLine} title="Tap to jump to that part of the song"
          className="relative flex-1 h-6 cursor-pointer">
          <span className="absolute left-0 right-0 top-1/2 -translate-y-1/2 h-[3px] rounded-full bg-outline-variant/70" />
          {highlights.map((h) => (
            <button key={h} type="button" title={`Suggested part at ${fmt(h)}`}
              onClick={(e) => { e.stopPropagation(); set(h); }}
              className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-2.5 h-2.5 rounded-full bg-pink-500 hover:scale-125 transition-transform cursor-pointer"
              style={{ left: `${dur ? (h / dur) * 100 : 0}%` }} />
          ))}
          <span className="absolute top-1/2 -translate-y-1/2 h-[7px] rounded-full bg-on-surface shadow"
            style={{ left: `${dur ? (start / dur) * 100 : 0}%`, width: `max(10px, ${dur ? (clip / dur) * 100 : 100}%)` }} />
        </div>
        <button type="button" onClick={playing ? stop : play} aria-label={playing ? 'Stop' : 'Play this part'}
          className="w-11 h-11 flex-shrink-0 rounded-full bg-on-surface text-surface-container-lowest flex items-center justify-center shadow cursor-pointer">
          <span className="material-symbols-outlined text-[24px]" style={{ fontVariationSettings: "'FILL' 1" }}>{playing ? 'stop' : 'play_arrow'}</span>
        </button>
      </div>

      {/* the song slides under the fixed box */}
      <div ref={boxRef}
        className="relative h-[76px] overflow-hidden cursor-grab active:cursor-grabbing touch-none"
        onMouseDown={onDown} onMouseMove={onMove} onMouseUp={onUp} onMouseLeave={onUp}
        onTouchStart={onDown} onTouchMove={onMove} onTouchEnd={onUp}>
        {/* box */}
        <div className="absolute top-1 bottom-1 rounded-2xl p-[4px] pointer-events-none"
          style={{ left: windowLeft, width: WINDOW_W, background: 'linear-gradient(90deg,#facc15,#f97316,#ec4899,#a855f7,#6366f1)' }}>
          <div className="w-full h-full rounded-xl bg-white" />
        </div>
        {/* bars */}
        <div className="absolute inset-y-0 pointer-events-none" style={{ left: offset, width: songW }}>
          {bars.map((p, i) => {
            const x = i * BAR_STEP + 2;
            const t = x / pxPerMs;
            const inside = t >= start && t <= start + clip;
            const played = inside && t <= start + playedMs;
            return (
              <span key={i} className="absolute top-1/2 -translate-y-1/2 w-[3px] rounded-full"
                style={{
                  left: x, height: `${Math.round(10 + p * 46)}px`,
                  background: played ? 'linear-gradient(180deg,#f97316,#ec4899,#a855f7)' : inside ? '#c9c9d1' : 'rgb(var(--c-outline-variant))',
                }} />
            );
          })}
        </div>
        {/* playhead */}
        {playing && (
          <span className="absolute top-3 bottom-3 w-[3px] rounded-full pointer-events-none"
            style={{ left: windowLeft + 4 + (playedMs / clip) * (WINDOW_W - 8), background: 'linear-gradient(180deg,#f97316,#a855f7)' }} />
        )}
      </div>

      <div className="flex items-center justify-between text-[11.5px] text-on-surface-variant">
        <span>Drag the song left or right · tap the circle to change length</span>
        <span className="tabular-nums font-semibold text-on-surface">{fmt(start)} – {fmt(start + clip)} <span className="font-normal text-on-surface-variant">of {fmt(dur)}</span></span>
      </div>
    </div>
  );
}
