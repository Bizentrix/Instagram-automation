import React, { useEffect, useRef, useState } from 'react';
import api from '../../services/api';

// Free place search (OpenStreetMap data via Photon, Nominatim as fallback). No API key needed.
function formatPhoton(f) {
  const p = f.properties || {};
  const main = p.name || p.street || p.city || '';
  const parts = [p.city && p.city !== main ? p.city : null, p.state, p.country].filter(Boolean);
  return { id: `${p.osm_type}${p.osm_id}`, name: main, detail: parts.join(', '), label: [main, ...parts.slice(0, 2)].filter(Boolean).join(', ') };
}

// Prefer places near the user (India when the browser time zone is Indian)
function locationBias() {
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
    if (/Calcutta|Kolkata/.test(tz)) return '&lat=13.08&lon=80.27&zoom=5';
  } catch {
    /* ignore */
  }
  return '';
}

async function searchPlaces(q, signal) {
  try {
    const r = await fetch(`https://photon.komoot.io/api/?q=${encodeURIComponent(q)}&limit=7&lang=en${locationBias()}`, { signal });
    if (r.ok) {
      const j = await r.json();
      const rows = (j.features || []).map(formatPhoton).filter((x) => x.name);
      const seen = new Set();
      return rows.filter((x) => (seen.has(x.label) ? false : seen.add(x.label)));
    }
  } catch (e) {
    if (e.name === 'AbortError') throw e;
  }
  const r = await fetch(
    `https://nominatim.openstreetmap.org/search?format=json&limit=7&addressdetails=1&q=${encodeURIComponent(q)}`,
    { signal, headers: { 'Accept-Language': 'en' } }
  );
  const j = await r.json();
  return (j || []).map((x) => {
    const [name, ...rest] = String(x.display_name || '').split(',').map((s) => s.trim());
    return { id: x.place_id, name, detail: rest.slice(-3).join(', '), label: [name, ...rest.slice(-3, -1)].join(', ') };
  });
}

/**
 * Location box. With igAccountId it also searches Instagram places (real location tag via onLocationId);
 * other results are saved with the post only (never added to the caption).
 */
export default function LocationPicker({ value, onChange, igAccountId = null, locationId = '', onLocationId = null }) {
  const [query, setQuery] = useState(value || '');
  const [results, setResults] = useState([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [locating, setLocating] = useState(false);
  const [highlight, setHighlight] = useState(0);
  const [igNote, setIgNote] = useState('');
  const boxRef = useRef(null);
  const committedRef = useRef(value || '');
  useEffect(() => { committedRef.current = value || ''; }, [value]);

  useEffect(() => { setQuery(value || ''); }, [value]);

  useEffect(() => {
    const q = query.trim();
    if (!open || q.length < 2 || q === value) { setResults([]); return undefined; }
    const ctrl = new AbortController();
    const t = setTimeout(async () => {
      setLoading(true);
      try {
        const [osm, ig] = await Promise.all([
          searchPlaces(q, ctrl.signal).catch(() => []),
          igAccountId
            ? api.get(`/api/accounts/${igAccountId}/locations/`, { params: { q }, signal: ctrl.signal })
              .then((r) => r.data).catch(() => ({ places: [] }))
            : Promise.resolve({ places: [] }),
        ]);
        setIgNote(ig?.note || '');
        const igRows = (ig?.places || []).map((p) => ({
          id: `ig-${p.id}`, igId: p.id, name: p.name, detail: p.detail, label: p.detail ? `${p.name}, ${p.detail.split(', ').slice(-2, -1)[0] || ''}`.replace(/, $/, '') : p.name,
        }));
        setResults([...igRows, ...osm]);
        setHighlight(0);
      } catch {
        /* ignore */
      } finally {
        setLoading(false);
      }
    }, 250);
    return () => { clearTimeout(t); ctrl.abort(); };
  }, [query, open, value, igAccountId]);

  useEffect(() => {
    const close = (e) => { if (boxRef.current && !boxRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, []);

  const pick = (label, igId = '') => {
    committedRef.current = label;
    onLocationId?.(igId || '');
    onChange(label);
    setQuery(label);
    setOpen(false);
    setResults([]);
  };

  const useCurrentLocation = () => {
    if (!navigator.geolocation) return;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      async ({ coords }) => {
        try {
          const r = await fetch(`https://photon.komoot.io/reverse?lat=${coords.latitude}&lon=${coords.longitude}&lang=en`);
          const j = await r.json();
          const f = (j.features || [])[0];
          if (f) {
            const p = f.properties || {};
            pick([p.name || p.district || p.city, p.city, p.state].filter(Boolean).filter((v, i, a) => a.indexOf(v) === i).slice(0, 2).join(', '));
          }
        } catch {
          /* ignore */
        } finally {
          setLocating(false);
        }
      },
      () => setLocating(false),
      { timeout: 8000 }
    );
  };

  return (
    <div ref={boxRef} className="relative flex items-center gap-2 pt-1">
      <span className="material-symbols-outlined text-[18px] text-outline">location_on</span>
      <div className="relative flex-1">
        <input
          type="text"
          value={query}
          onFocus={() => setOpen(true)}
          onBlur={() => {
            // keep what was typed even if no suggestion was picked (a click on a suggestion still wins)
            setTimeout(() => {
              const typed = (boxRef.current?.querySelector('input')?.value || '').trim();
              if (typed && typed !== committedRef.current) {
                committedRef.current = typed;
                onChange(typed);
                onLocationId?.('');
              }
            }, 200);
          }}
          onChange={(e) => { setQuery(e.target.value); setOpen(true); if (!e.target.value) onChange(''); }}
          onKeyDown={(e) => {
            if (!results.length) return;
            if (e.key === 'ArrowDown') { e.preventDefault(); setHighlight((h) => Math.min(h + 1, results.length - 1)); }
            if (e.key === 'ArrowUp') { e.preventDefault(); setHighlight((h) => Math.max(h - 1, 0)); }
            if (e.key === 'Enter') { e.preventDefault(); pick(results[highlight].label, results[highlight].igId); }
            if (e.key === 'Escape') setOpen(false);
          }}
          placeholder="Add location — start typing a place, e.g. Chennai"
          className="w-full py-1.5 pl-2 pr-8 rounded-lg bg-surface-container-low text-sm border border-outline-variant/30 focus:outline-none focus:border-primary"
        />
        {value && (
          <button
            type="button"
            onClick={() => { onChange(''); setQuery(''); }}
            className="absolute right-1.5 top-1/2 -translate-y-1/2 text-outline hover:text-on-surface cursor-pointer"
            aria-label="Clear location"
          >
            <span className="material-symbols-outlined text-[16px]">close</span>
          </button>
        )}

        {open && (loading || results.length > 0) && (
          <div className="absolute left-0 right-0 bottom-full mb-1 z-30 rounded-xl border border-outline-variant/40 bg-surface-container-lowest shadow-lg overflow-hidden">
            {loading && results.length === 0 ? (
              <p className="px-3 py-2.5 text-xs text-on-surface-variant">Searching places…</p>
            ) : (
              results.map((r, i) => (
                <button
                  key={r.id}
                  type="button"
                  onMouseEnter={() => setHighlight(i)}
                  onClick={() => pick(r.label, r.igId)}
                  className={`w-full text-left px-3 py-2 flex items-start gap-2 cursor-pointer ${i === highlight ? 'bg-primary/8' : ''}`}
                >
                  <span className={`material-symbols-outlined text-[16px] mt-0.5 ${r.igId ? 'text-fuchsia-600' : 'text-outline'}`}>location_on</span>
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold text-on-surface truncate">
                      {r.name}
                      {r.igId && <span className="ml-1.5 px-1.5 py-px rounded bg-fuchsia-500/10 text-fuchsia-700 text-[10px] font-bold align-middle">Instagram</span>}
                    </span>
                    {r.detail && <span className="block text-[11px] text-on-surface-variant truncate">{r.detail}</span>}
                  </span>
                </button>
              ))
            )}
          </div>
        )}
      </div>
      {(locationId || (igNote && open && query.trim().length >= 2)) && (
        <span className="absolute left-7 -bottom-4 text-[10.5px] text-on-surface-variant truncate max-w-[85%]" title={igNote}>
          {locationId ? '✓ Tagged as an Instagram location' : 'Not tagged: pick a place marked “Instagram”. Instagram only tags its own places (needs Meta’s place-search approval). It is not added to the caption.'}
        </span>
      )}
      <button
        type="button"
        onClick={useCurrentLocation}
        disabled={locating}
        title="Use my current location"
        className="inline-flex items-center gap-1 h-8 px-2.5 rounded-lg border border-outline-variant/40 text-xs font-semibold text-on-surface-variant hover:text-primary hover:border-primary/40 cursor-pointer disabled:opacity-50"
      >
        <span className={`material-symbols-outlined text-[16px] ${locating ? 'animate-spin' : ''}`}>{locating ? 'progress_activity' : 'my_location'}</span>
        <span className="hidden sm:inline">Current</span>
      </button>
    </div>
  );
}
