import hashlib
import json
from datetime import datetime, time as dt_time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone


def _safe_tz(tz_name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo((tz_name or 'UTC').strip() or 'UTC')
    except Exception:
        return ZoneInfo('UTC')


def compute_post_approval_hash(post, account_ids=None) -> str:
    """
    Deterministic SHA-256 fingerprint of a post's publishable content.
    If caption, media, audio, or target channels change after OK, the hash
    changes and the approval gate invalidates automatically.
    """
    if account_ids is None:
        acct_ids = sorted(post.targets.values_list('account_id', flat=True))
    else:
        acct_ids = sorted(int(a) for a in account_ids if str(a).isdigit())

    media_sig = [
        [
            pm.media_file_id,
            getattr(pm.media_file, 'filename', ''),
            int(getattr(pm.media_file, 'file_size', 0) or 0),
        ]
        for pm in post.media_items.select_related('media_file').order_by('order', 'id')
        if pm.media_file_id
    ]

    per_channel = {}
    try:
        latest_sched = post.schedules.order_by('-created_at').first()
        if latest_sched and isinstance(latest_sched.per_channel_captions, dict):
            per_channel = {str(k): v for k, v in latest_sched.per_channel_captions.items() if str(k) != '_media_url'}
    except Exception:
        per_channel = {}

    payload = {
        'title': post.title or '',
        'caption_text': post.caption_text or '',
        'post_type': post.post_type or 'feed',
        'location': post.location or '',
        'first_comment': post.first_comment or '',
        'audio': post.audio or {},
        'user_tags': getattr(post, 'user_tags', []) or [],
        'collaborators': getattr(post, 'collaborators', []) or [],
        'per_channel_captions': per_channel,
        'media': media_sig,
        'account_ids': acct_ids,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def notify_workspace_admins(org, title: str, description: str, *, action_link: str = '/approvals', notification_type: str = 'warning', metadata: dict | None = None):
    from apps.accounts.models import TeamMember
    from apps.notifications.models import Notification

    admins = list(
        TeamMember.objects.filter(organization=org, role='owner')
        .select_related('user')
    )
    if not admins:
        return
    for tm in admins:
        Notification.objects.create(
            organization=org,
            user=tm.user,
            title=title[:255],
            description=description,
            notification_type=notification_type,
            category='publishing',
            action_link=action_link,
            metadata=metadata or {},
        )


def submit_post_for_approval(post, actor=None, *, notify_admins: bool = True):
    """Put a post into pending_approval state and clear any stale approval lock."""
    post.status = 'pending_approval'
    post.approval_hash = ''
    post.approved_by = None
    post.approved_at = None
    post.rejection_reason = ''
    post.submitted_for_approval_at = timezone.now()
    post.save(update_fields=[
        'status',
        'approval_hash',
        'approved_by',
        'approved_at',
        'rejection_reason',
        'submitted_for_approval_at',
        'updated_at',
    ])
    if notify_admins and post.organization_id:
        who = getattr(actor, 'username', None) or 'Team'
        notify_workspace_admins(
            post.organization,
            title=f'Approval needed: {post.title[:80]}',
            description=f'{who} submitted "{post.title}" for your in-app OK before publishing.',
            action_link='/approvals',
            notification_type='warning',
            metadata={'post_id': post.id},
        )
    return post


def invalidate_approval_if_changed(post, actor=None) -> bool:
    """
    Re-check SHA-256 content hash. Returns True if an existing approval lock
    was invalidated because content/media/targets changed.
    """
    if not post.approval_hash:
        return False
    current_hash = compute_post_approval_hash(post)
    if current_hash == post.approval_hash:
        return False
    submit_post_for_approval(post, actor=actor, notify_admins=True)
    return True


def approve_post(post, approver, *, dispatch_now: bool = False) -> dict:
    """Lock post with SHA-256 mark and move it to scheduled/draft (or publish now)."""
    now = timezone.now()
    post.approval_hash = compute_post_approval_hash(post)
    post.approved_by = approver if getattr(approver, 'is_authenticated', False) else None
    post.approved_at = now
    post.rejection_reason = ''

    # A fresh approval is the go-ahead to try failed channels again.
    from apps.scheduling.tasks import requeue_failed_for_post
    requeue_failed_for_post(post)

    has_schedule = post.scheduled_at is not None or post.schedules.filter(status='queued').exists()
    post.status = 'publishing' if dispatch_now else ('scheduled' if has_schedule else 'draft')
    post.save(update_fields=[
        'approval_hash',
        'approved_by',
        'approved_at',
        'rejection_reason',
        'status',
        'updated_at',
    ])

    # Sync associated pipeline item if linked
    try:
        for item in post.pipeline_items.all():
            item.status = 'scheduled' if has_schedule else 'approved'
            item.save(update_fields=['status', 'updated_at'])
    except Exception:
        pass

    results = []
    if dispatch_now:
        from apps.scheduling.tasks import execute_scheduled_dispatch
        schedule = post.schedules.filter(status__in=('queued', 'publishing')).order_by('-scheduled_time').first()
        if not schedule and post.targets.exists():
            from apps.scheduling.models import ScheduledPost
            schedule = ScheduledPost.objects.create(
                organization=post.organization,
                post=post,
                scheduled_time=now,
                timezone=post.timezone or 'UTC',
                status='queued',
                publishing_mode='automatic',
                dispatch_type='now',
            )
            schedule.social_accounts.set([t.account for t in post.targets.select_related('account').all() if t.account])
        if schedule:
            results = execute_scheduled_dispatch(schedule, manual_now=True)
        else:
            post.status = 'scheduled' if has_schedule else 'draft'
            post.save(update_fields=['status', 'updated_at'])
    elif post.author_id and post.organization_id and post.author_id != getattr(approver, 'id', None):
        from apps.notifications.models import Notification
        Notification.objects.create(
            organization=post.organization,
            user=post.author,
            title=f'Post Approved: {post.title[:80]}',
            description=f'"{post.title}" received your admin OK and is locked for publishing.',
            notification_type='success',
            category='publishing',
            action_link='/calendar',
            metadata={'post_id': post.id},
        )

    post.refresh_from_db()
    return {'post': post, 'results': results}


def reject_post(post, reviewer, reason: str = ''):
    """Send post back with rejection notes and clear approval lock."""
    post.status = 'rejected'
    post.approval_hash = ''
    post.approved_by = None
    post.approved_at = None
    post.rejection_reason = (reason or 'Needs revisions before publishing.').strip()[:1000]
    post.save(update_fields=[
        'status',
        'approval_hash',
        'approved_by',
        'approved_at',
        'rejection_reason',
        'updated_at',
    ])
    try:
        for item in post.pipeline_items.all():
            item.status = 'edited'
            item.save(update_fields=['status', 'updated_at'])
    except Exception:
        pass

    if post.author_id and post.organization_id:
        from apps.notifications.models import Notification
        Notification.objects.create(
            organization=post.organization,
            user=post.author,
            title=f'Changes Requested: {post.title[:80]}',
            description=post.rejection_reason,
            notification_type='warning',
            category='publishing',
            action_link='/approvals',
            metadata={'post_id': post.id},
        )
    return post


def _in_quiet_hours(hour: int, start_hour: int, end_hour: int) -> bool:
    if start_hour == end_hour:
        return False
    if start_hour > end_hour:
        # e.g. 23 -> 7 wraps midnight
        return hour >= start_hour or hour < end_hour
    return start_hour <= hour < end_hour


def _next_daytime_utc(now_utc: datetime, tz: ZoneInfo, end_hour: int) -> datetime:
    local_now = now_utc.astimezone(tz)
    target_date = local_now.date()
    if local_now.hour >= end_hour:
        target_date = target_date + timedelta(days=1)
    target_local = datetime.combine(target_date, dt_time(end_hour % 24, 15), tzinfo=tz)
    if target_local <= local_now:
        target_local = target_local + timedelta(days=1)
    return target_local.astimezone(ZoneInfo('UTC'))


def check_publish_guardrails(post, account, organization, *, is_manual_now: bool = False, scheduled_at=None) -> tuple[bool, str, datetime | None]:
    """
    Enforce Room 5 & 6 safety gates before sending to Meta:
      1. Global Pause kill switch (`publishing_paused`)
      2. In-app approval & SHA-256 tamper lock (`pending_approval` / `rejected` / `require_post_approval`)
      3. Daily post cap per social account (`max_posts_per_day`)
      4. Missed-slot quiet hours guard (never fire overnight if delayed >2h)
    Returns (allowed, reason, defer_until_utc).
    """
    now = timezone.now()

    if organization and getattr(organization, 'publishing_paused', False):
        defer = now + timedelta(minutes=15)
        return False, 'Workspace publishing is paused by admin (Global Pause Switch).', defer

    if post is not None:
        if post.status == 'rejected':
            return False, 'Post was rejected in review and cannot publish.', None

        has_pipeline = False
        try:
            has_pipeline = post.pipeline_items.exists()
        except Exception:
            has_pipeline = False

        require_gate = bool(
            (organization and getattr(organization, 'require_post_approval', False))
            or post.status == 'pending_approval'
            or has_pipeline
        )
        # Never bypass an explicit pending_approval state or approval lock even for dispatch_type='now'.
        if post.status == 'pending_approval':
            return False, 'Waiting for in-app admin OK approval.', now + timedelta(minutes=5)
        # Content Factory (pipeline) posts always need a valid approval lock, even on manual share-now.
        if require_gate and (not is_manual_now or has_pipeline or bool(post.approval_hash) or getattr(organization, 'require_post_approval', False)):
            expected_hash = compute_post_approval_hash(post)
            if not post.approval_hash or post.approval_hash != expected_hash:
                invalidate_approval_if_changed(post)
                return False, 'Post was edited after approval (or not locked). Needs in-app OK again.', None

    if account and organization and not is_manual_now:
        tz = _safe_tz(getattr(account, 'timezone', None) or getattr(organization, 'timezone', 'UTC'))
        local_now = now.astimezone(tz)

        # Quiet hours check ONLY when a slot was missed by > 2 hours (never fail immediate tests)
        raw_qstart = getattr(organization, 'quiet_hours_start', None)
        raw_qend = getattr(organization, 'quiet_hours_end', None)
        q_start = int(raw_qstart) if raw_qstart is not None else 23
        q_end = int(raw_qend) if raw_qend is not None else 7
        if scheduled_at and (now - scheduled_at) > timedelta(hours=2):
            if _in_quiet_hours(local_now.hour, q_start, q_end):
                next_dt = _next_daytime_utc(now, tz, q_end)
                return (
                    False,
                    f'Missed slot during quiet hours ({q_start:02d}:00-{q_end:02d}:00); moved to next daytime slot.',
                    next_dt,
                )

        # Daily per-account cap
        raw_max = getattr(organization, 'max_posts_per_day', None)
        max_per_day = int(raw_max) if raw_max is not None else 2
        if max_per_day > 0:
            from apps.content.models import PostTarget
            day_start_local = datetime.combine(local_now.date(), dt_time(0, 0), tzinfo=tz)
            day_start_utc = day_start_local.astimezone(ZoneInfo('UTC'))
            published_today = PostTarget.objects.filter(
                account=account,
                status='published',
                published_at__gte=day_start_utc,
            ).count()
            if published_today >= max_per_day:
                tomorrow_dt = (day_start_local + timedelta(days=1, hours=max(8, q_end))).astimezone(ZoneInfo('UTC'))
                return (
                    False,
                    f'Daily cap of {max_per_day} posts/day reached for {account.username}; deferred to tomorrow.',
                    tomorrow_dt,
                )

    return True, '', None
