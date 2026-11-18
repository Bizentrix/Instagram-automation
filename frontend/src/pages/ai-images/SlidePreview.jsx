import React, { useEffect, useRef, useState } from 'react';

/** Instagram-style swipe preview of the generated images (arrows, dots, swipe on touch). */
export default function SlidePreview({ slides, size }) {
  const [idx, setIdx] = useState(0);
  const touch = useRef(null);
  const total = slides.length;
  useEffect(() => { setIdx(0); }, [slides]);
  const go = (d) => setIdx((i) => Math.min(total - 1, Math.max(0, i + d)));
  const cur = slides[Math.min(idx, total - 1)];

  return (
    <div className="mx-auto w-full max-w-[400px] select-none">
      <div
        className="relative rounded-xl overflow-hidden bg-black shadow-md"
        style={{ aspectRatio: size === '1:1' ? '1 / 1' : '4 / 5' }}
        onTouchStart={(e) => { touch.current = e.touches[0].clientX; }}
        onTouchEnd={(e) => {
          if (touch.current == null) return;
          const dx = e.changedTouches[0].clientX - touch.current;
          if (Math.abs(dx) > 40) go(dx < 0 ? 1 : -1);
          touch.current = null;
        }}
      >
        {cur?.image_url && <img src={cur.image_url} alt={`Slide ${idx + 1}`} className="w-full h-full object-cover" draggable={false} />}
        {total > 1 && (
          <>
            <span className="absolute top-2.5 right-2.5 px-2 py-0.5 rounded-full bg-black/60 text-white text-[11px] font-semibold">{idx + 1}/{total}</span>
            {idx > 0 && (
              <button type="button" onClick={() => go(-1)} aria-label="Previous image"
                className="absolute left-2 top-1/2 -translate-y-1/2 w-8 h-8 rounded-full bg-white/85 text-neutral-800 flex items-center justify-center shadow cursor-pointer">
                <span className="material-symbols-outlined text-[20px]">chevron_left</span>
              </button>
            )}
            {idx < total - 1 && (
              <button type="button" onClick={() => go(1)} aria-label="Next image"
                className="absolute right-2 top-1/2 -translate-y-1/2 w-8 h-8 rounded-full bg-white/85 text-neutral-800 flex items-center justify-center shadow cursor-pointer">
                <span className="material-symbols-outlined text-[20px]">chevron_right</span>
              </button>
            )}
          </>
        )}
      </div>
      {total > 1 && (
        <div className="mt-2 flex items-center justify-center gap-1.5">
          {slides.map((s, i) => (
            <button key={s.index ?? i} type="button" onClick={() => setIdx(i)} aria-label={`Show image ${i + 1}`}
              className={`h-1.5 rounded-full transition-all cursor-pointer ${i === idx ? 'w-4 bg-primary' : 'w-1.5 bg-outline-variant'}`} />
          ))}
        </div>
      )}
      {total > 1 && (
        <div className="mt-2 flex gap-1.5 overflow-x-auto pb-1 justify-center">
          {slides.map((s, i) => (
            <button key={`t${s.index ?? i}`} type="button" onClick={() => setIdx(i)}
              className={`shrink-0 w-12 rounded-md overflow-hidden border-2 cursor-pointer ${i === idx ? 'border-primary' : 'border-transparent opacity-70'}`}
              style={{ aspectRatio: size === '1:1' ? '1 / 1' : '4 / 5' }}>
              {s.image_url && <img src={s.image_url} alt="" className="w-full h-full object-cover" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
