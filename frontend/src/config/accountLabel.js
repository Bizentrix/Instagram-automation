/** Display name for a connected channel: "@handle" for Instagram, the Page name for Facebook. */
export function accountLabel(acc) {
  if (!acc) return '';
  const raw = String(acc.username || acc.display_name || acc.name || '').trim();
  if (acc.platform === 'instagram') return `@${raw.replace(/^@+/, '')}`;
  return String(acc.display_name || acc.name || raw).replace(/^@+/, '');
}

/** All channels a scheduled post goes to (calendar event extendedProps). */
export function scheduledAccounts(props = {}) {
  const fromAccounts = Array.isArray(props.accounts) ? props.accounts : [];
  if (fromAccounts.length) return fromAccounts;
  const fromTargets = Array.isArray(props.targets) ? props.targets : [];
  if (fromTargets.length) {
    return fromTargets.map((t) => ({ id: t.account_id, platform: t.platform, username: t.account_username, avatar: '' }));
  }
  return props.account ? [{ id: props.account_id, platform: props.platform, username: props.account, avatar: '' }] : [];
}
