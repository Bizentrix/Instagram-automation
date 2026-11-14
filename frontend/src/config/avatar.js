// Local initials avatar (no external image request), used when a profile picture is missing or fails to load.
export function initialsAvatar(name = '') {
  const clean = String(name || '').replace(/[@_.]/g, ' ').trim();
  const parts = clean.split(/\s+/).filter(Boolean);
  const initials = ((parts[0]?.[0] || 'S') + (parts[1]?.[0] || '')).toUpperCase();
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='96' height='96'><rect width='96' height='96' rx='20' fill='#EEF0FF'/><text x='50%' y='54%' dominant-baseline='middle' text-anchor='middle' font-family='Inter,Arial,sans-serif' font-size='38' font-weight='700' fill='#4F46E5'>${initials}</text></svg>`;
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}
