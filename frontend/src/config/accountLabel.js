/** Display name for a connected channel: "@handle" for Instagram, the Page name for Facebook. */
export function accountLabel(acc) {
  if (!acc) return '';
  const raw = String(acc.username || acc.display_name || acc.name || '').trim();
  if (acc.platform === 'instagram') return `@${raw.replace(/^@+/, '')}`;
  return String(acc.display_name || acc.name || raw).replace(/^@+/, '');
}
