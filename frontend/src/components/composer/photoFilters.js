// Instagram-style filters + adjustments. Keep in sync with backend/apps/content/photo_edit.py
// so the live preview matches the photo that gets posted.

export const PRESETS = {
  original: {},
  clarendon: { contrast: 20, saturation: 35, temperature: -8 },
  gingham: { brightness: 5, contrast: -10, saturation: -10, fade: 18 },
  moon: { saturation: -100, contrast: 15, brightness: 5 },
  lark: { brightness: 10, saturation: -10, temperature: -10 },
  reyes: { brightness: 10, contrast: -15, saturation: -20, fade: 22, temperature: 10 },
  juno: { contrast: 15, saturation: 30, temperature: 12 },
  slumber: { brightness: -5, saturation: -25, fade: 12, temperature: 18 },
  crema: { contrast: -5, saturation: -15, fade: 10, temperature: 10 },
  ludwig: { contrast: 8, saturation: -10, vignette: 20 },
  aden: { brightness: 5, contrast: -10, saturation: -15, fade: 10, tint: [255, 170, 200, 0.08] },
  perpetua: { saturation: 5, tint: [80, 200, 170, 0.08], fade: 6 },
};

export const FILTER_ORDER = ['original', 'aden', 'clarendon', 'crema', 'gingham', 'juno', 'lark', 'ludwig', 'moon', 'perpetua', 'reyes', 'slumber'];

export const ADJUSTMENTS = [
  { key: 'brightness', label: 'Brightness', min: -100, max: 100 },
  { key: 'contrast', label: 'Contrast', min: -100, max: 100 },
  { key: 'fade', label: 'Fade', min: 0, max: 100 },
  { key: 'saturation', label: 'Saturation', min: -100, max: 100 },
  { key: 'temperature', label: 'Temperature', min: -100, max: 100 },
  { key: 'vignette', label: 'Vignette', min: 0, max: 100 },
];

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

export function combined(edits = {}) {
  const preset = PRESETS[edits.filter || 'original'] || {};
  const out = {};
  ADJUSTMENTS.forEach(({ key, min }) => {
    out[key] = clamp((preset[key] || 0) + (Number(edits[key]) || 0), min === 0 ? 0 : -100, 100);
  });
  out.tint = preset.tint || null;
  return out;
}

export function isNoop(edits = {}) {
  const s = combined(edits);
  return !s.tint && ADJUSTMENTS.every(({ key }) => Math.abs(s[key]) < 0.01);
}

/** CSS for the <img> plus the colour layers drawn above it (same maths as the server). */
export function previewStyle(edits = {}) {
  const s = combined(edits);
  const filter = [
    `brightness(${1 + (s.brightness / 100) * 0.5})`,
    `contrast(${1 + (s.contrast / 100) * 0.5})`,
    `saturate(${Math.max(0, 1 + s.saturation / 100)})`,
  ].join(' ');
  const layers = [];
  if (s.temperature) {
    const c = s.temperature > 0 ? '255,160,40' : '40,130,255';
    layers.push({ background: `rgb(${c})`, opacity: (Math.abs(s.temperature) / 100) * 0.18 });
  }
  if (s.tint) layers.push({ background: `rgb(${s.tint[0]},${s.tint[1]},${s.tint[2]})`, opacity: s.tint[3] });
  if (s.fade) layers.push({ background: 'rgb(235,235,235)', opacity: (s.fade / 100) * 0.3 });
  if (s.vignette) {
    layers.push({
      background: `radial-gradient(ellipse at center, rgba(0,0,0,0) 45%, rgba(0,0,0,${Math.min(1, (s.vignette / 100) * 0.75)}) 100%)`,
      opacity: 1,
    });
  }
  return { filter, layers };
}

export function filterLabel(id) {
  return id === 'original' ? 'Normal' : id.charAt(0).toUpperCase() + id.slice(1);
}
