from datetime import datetime
from zoneinfo import ZoneInfo

from django.utils import timezone as dj_tz

from apps.content.models import PostTarget
from apps.social_accounts.models import SocialAccount
from .models import AudienceActivity, PostAnalytics, PostInsightSnapshot

WEEKDAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
WEEKDAY_SHORT = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']


def _safe_zoneinfo(tz_name):
    try:
        return ZoneInfo(tz_name or 'UTC')
    except Exception:
        return ZoneInfo('UTC')


def shift_weekly_grid(grid: dict, from_tz: str, to_tz: str) -> dict:
    """Re-key a {(weekday, hour): score} grid from one timezone to another (this week's offsets)."""
    from datetime import datetime, timedelta
    src, dst = _safe_zoneinfo(from_tz), _safe_zoneinfo(to_tz)
    if str(src) == str(dst) or not grid:
        return dict(grid)
    today = dj_tz.now().astimezone(src).date()
    monday = today - timedelta(days=today.weekday())
    out = {}
    for (wd, hr), val in grid.items():
        local = datetime(monday.year, monday.month, monday.day, int(hr), tzinfo=src) + timedelta(days=int(wd))
        moved = local.astimezone(dst)
        key = (moved.weekday(), moved.hour)
        out[key] = max(out.get(key, 0.0), val)
    return out


def format_hour_12h(hour24: int) -> str:
    h = int(hour24) % 24
    if h == 0:
        return '12:00 AM'
    if h < 12:
        return f'{h}:00 AM'
    if h == 12:
        return '12:00 PM'
    return f'{h - 12}:00 PM'


def _compute_historical_grid(account, tz_name='UTC'):
    """
    Fallback when Meta online_followers / AudienceActivity isn't populated yet:
    Aggregate the account's own past post engagement by (weekday, hour).
    Returns dict {(weekday, hour): score_0_to_100}, sample_count.
    """
    tz = _safe_zoneinfo(tz_name or account.timezone or 'UTC')
    buckets = {}

    snapshots = (
        PostInsightSnapshot.objects.filter(account=account)
        .select_related('post', 'post_target')
        .order_by('-snapshot_date', '-snapshot_at')
    )
    seen_posts = set()
    sample_count = 0
    for snap in snapshots:
        if snap.post_id in seen_posts:
            continue
        seen_posts.add(snap.post_id)
        ref_dt = (
            (snap.post_target.published_at if snap.post_target and snap.post_target.published_at else None)
            or (snap.post.scheduled_at if snap.post else None)
            or (snap.post.created_at if snap.post else None)
            or snap.snapshot_at
        )
        local_dt = ref_dt.astimezone(tz) if ref_dt else dj_tz.now().astimezone(tz)
        engagement_score = (
            float(snap.likes or 0) * 1.0
            + float(snap.comments or 0) * 2.5
            + float(snap.saves or 0) * 3.0
            + float(snap.shares or 0) * 3.0
            + (float(snap.engagement_rate or 0) * 20.0)
        )
        if engagement_score <= 0 and snap.reach:
            engagement_score = float(snap.reach) * 0.02
        key = (local_dt.weekday(), local_dt.hour)
        buckets.setdefault(key, []).append(max(engagement_score, 1.0))
        sample_count += 1

    if not buckets:
        legacy_snaps = (
            PostAnalytics.objects.filter(account=account)
            .select_related('post')
            .order_by('-snapshot_at')
        )
        for snap in legacy_snaps:
            if snap.post_id in seen_posts:
                continue
            seen_posts.add(snap.post_id)
            ref_dt = (snap.post.scheduled_at if snap.post else None) or snap.snapshot_at
            local_dt = ref_dt.astimezone(tz)
            score = float(snap.likes + snap.comments * 2 + snap.saves * 3 + snap.shares * 3)
            key = (local_dt.weekday(), local_dt.hour)
            buckets.setdefault(key, []).append(max(score, 1.0))
            sample_count += 1

    if not buckets:
        targets = PostTarget.objects.filter(account=account, status='published').select_related('post')
        for tgt in targets:
            ref_dt = tgt.published_at or tgt.scheduled_at or tgt.created_at
            local_dt = ref_dt.astimezone(tz)
            key = (local_dt.weekday(), local_dt.hour)
            buckets.setdefault(key, []).append(1.0)
            sample_count += 1

    if not buckets:
        return {}, 0

    averaged = {k: sum(vals) / len(vals) for k, vals in buckets.items()}
    max_val = max(averaged.values()) or 1.0
    normalized = {k: round((v / max_val) * 100.0, 2) for k, v in averaged.items()}
    return normalized, sample_count


def _build_platform_summary(organization, tz_name='UTC'):
    """Summarize top observed peak windows per platform across connected org accounts."""
    summary = {}
    for plat in ('instagram', 'facebook'):
        acc = (
            SocialAccount.objects.filter(organization=organization, platform=plat, is_active=True)
            .exclude(status='disconnected')
            .order_by('-followers_count', '-created_at')
            .first()
        )
        if not acc:
            summary[plat] = {
                'connected': False,
                'has_data': False,
                'account_username': None,
                'peak_window': None,
                'source': 'none',
            }
            continue
        info = compute_best_times_for_account(acc, tz_name=tz_name or acc.timezone, include_platform_summary=False)
        summary[plat] = {
            'connected': True,
            'has_data': info['has_data'],
            'account_id': acc.id,
            'account_username': acc.username,
            'peak_window': info['peak_label'] if info['has_data'] else None,
            'top_slots': info['top_slots'],
            'source': info['source'],
        }
    return summary


def compute_best_times_for_account(account, tz_name=None, include_platform_summary=True):
    """
    Compute 24x7 AudienceActivity scores and Top 3 peak slots for an account.
    Reads synced AudienceActivity rows first; falls back to the account's own
    historical post engagement grouped by weekday and hour.
    """
    if not account:
        return {
            'has_data': False,
            'source': 'none',
            'timezone': tz_name or 'UTC',
            'sample_size': 0,
            'confidence_score': None,
            'uplift_pct': None,
            'heatmap': [],
            'top_slots': [],
            'best_day': None,
            'peak_time_slot': None,
            'secondary_sweetspot': None,
            'peak_label': 'No connected channel selected',
            'platform_summary': {},
        }

    effective_tz = tz_name or account.timezone or 'UTC'
    activity_rows = list(AudienceActivity.objects.filter(account=account))
    grid = {}
    source = 'none'
    sample_size = 0

    if activity_rows:
        source = activity_rows[0].source or 'meta_online_followers'
        sample_size = max((int(r.sample_size or 0) for r in activity_rows), default=len(activity_rows))
        raw_max = max((r.score for r in activity_rows), default=0.0)
        for row in activity_rows:
            val = float(row.score or 0.0)
            if raw_max > 100.0:
                val = (val / raw_max) * 100.0
            grid[(row.weekday, row.hour)] = round(val, 2)
        # Stored rows are in the account's timezone; show them in the requested one.
        grid = shift_weekly_grid(grid, account.timezone or 'UTC', effective_tz)
    else:
        grid, sample_size = _compute_historical_grid(account, tz_name=effective_tz)
        if sample_size > 0:
            source = 'historical_posts'

    has_data = bool(grid) and any(v > 0 for v in grid.values())

    heatmap = []
    ranked_cells = []
    non_zero_scores = []
    for wd in range(7):
        hours_list = []
        for hr in range(24):
            val = round(float(grid.get((wd, hr), 0.0)), 2)
            hours_list.append({
                'weekday': wd,
                'hour': hr,
                'score': val,
                'label': format_hour_12h(hr),
            })
            if val > 0:
                non_zero_scores.append(val)
                ranked_cells.append({
                    'weekday': wd,
                    'weekday_name': WEEKDAY_NAMES[wd],
                    'weekday_short': WEEKDAY_SHORT[wd],
                    'hour': hr,
                    'time_24h': f'{hr:02d}:00',
                    'time_label': format_hour_12h(hr),
                    'score': val,
                })
        heatmap.append({
            'weekday': wd,
            'day': WEEKDAY_NAMES[wd],
            'short_day': WEEKDAY_SHORT[wd],
            'hours': hours_list,
        })

    ranked_cells.sort(key=lambda c: (-c['score'], c['weekday'], c['hour']))
    top_slots = ranked_cells[:3]

    uplift_pct = None
    confidence_score = None
    if has_data and non_zero_scores and top_slots:
        avg_score = sum(non_zero_scores) / len(non_zero_scores)
        if avg_score > 0:
            uplift_pct = round(((top_slots[0]['score'] - avg_score) / avg_score) * 100.0, 1)
        coverage = len(non_zero_scores)
        conf_val = min(99.0, 45.0 + min(30.0, sample_size * 2.5) + min(24.0, coverage * 0.25))
        confidence_score = f"{conf_val:.1f}%"

    platform_summary = (
        _build_platform_summary(account.organization, tz_name=effective_tz)
        if include_platform_summary and account.organization_id
        else {}
    )

    if top_slots:
        primary = top_slots[0]
        end_hr = (primary['hour'] + 1) % 24
        peak_window = f"{primary['time_label']} – {format_hour_12h(end_hr)}"
        peak_label = f"{primary['weekday_name']} at {primary['time_label']}"
        secondary_label = (
            f"{top_slots[1]['weekday_name']}, {top_slots[1]['time_label']}"
            if len(top_slots) >= 2
            else None
        )
        return {
            'has_data': has_data,
            'source': source,
            'account_id': account.id,
            'username': account.username,
            'platform': account.platform,
            'timezone': effective_tz,
            'sample_size': sample_size,
            'confidence_score': confidence_score,
            'uplift_pct': uplift_pct,
            'heatmap': heatmap,
            'top_slots': top_slots,
            'best_day': primary['weekday_name'],
            'peak_time_slot': peak_window,
            'secondary_sweetspot': secondary_label,
            'peak_label': peak_label,
            'platform_summary': platform_summary,
        }

    return {
        'has_data': False,
        'source': 'none',
        'account_id': account.id,
        'username': account.username,
        'platform': account.platform,
        'timezone': effective_tz,
        'sample_size': 0,
        'confidence_score': None,
        'uplift_pct': None,
        'heatmap': heatmap,
        'top_slots': [],
        'best_day': None,
        'peak_time_slot': None,
        'secondary_sweetspot': None,
        'peak_label': 'Not enough engagement history yet (sync insights to unlock peak times)',
        'platform_summary': platform_summary,
    }


def is_datetime_near_peak(dt: datetime, account, tz_name=None):
    """Check whether `dt` falls within +-1 hour of any top 3 peak slot for `account`."""
    best_info = compute_best_times_for_account(account, tz_name=tz_name, include_platform_summary=False)
    if not best_info['top_slots']:
        return True, best_info
    tz = _safe_zoneinfo(best_info['timezone'])
    local_dt = dt.astimezone(tz)
    wd = local_dt.weekday()
    hr = local_dt.hour
    in_peak = any(
        slot['weekday'] == wd and abs(slot['hour'] - hr) <= 1
        for slot in best_info['top_slots']
    )
    return in_peak, best_info
