from datetime import timedelta
import uuid

from celery import shared_task
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.accounts.models import TeamMember
from apps.content.models import PostTarget
from apps.notifications.models import Notification
from apps.social_accounts.publish_service import MetaPublishError, publish_target_to_meta
from .models import PublishingHistory, ScheduledJob, ScheduledPost

# A publish (Reel upload + container polling) can legitimately take several minutes.
RUNNING_JOB_STALE_AFTER = timedelta(minutes=30)


def _resolve_notification_recipient(organization, post=None):
    if post and post.author_id:
        return post.author
    if organization:
        member = TeamMember.objects.filter(organization=organization).select_related('user').first()
        if member:
            return member.user
    return None


def _sync_parent_statuses(scheduled_post, post):
    """Aggregate child ScheduledJob / PostTarget states onto ScheduledPost and Post."""
    if scheduled_post:
        job_statuses = list(scheduled_post.jobs.values_list('status', flat=True))
        if job_statuses:
            if all(s == 'cancelled' for s in job_statuses):
                scheduled_post.status = 'cancelled'
            elif all(s in ('completed', 'reminder_sent') for s in job_statuses):
                has_auto = any(s == 'completed' for s in job_statuses)
                scheduled_post.status = 'completed' if has_auto else 'reminder_sent'
            elif any(s == 'queued' or s == 'running' for s in job_statuses):
                scheduled_post.status = 'queued' if 'running' not in job_statuses else 'publishing'
            elif any(s in ('completed', 'reminder_sent') for s in job_statuses):
                scheduled_post.status = 'completed'
            else:
                scheduled_post.status = 'failed'
            scheduled_post.save(update_fields=['status', 'updated_at'])

    if post and post.status not in ('pending_approval', 'rejected'):
        target_statuses = list(post.targets.values_list('status', flat=True))
        if target_statuses:
            if any(s == 'published' for s in target_statuses):
                if any(s in ('queued', 'publishing') for s in target_statuses):
                    post.status = 'scheduled'
                else:
                    post.status = 'published'
            elif any(s == 'reminder_sent' for s in target_statuses):
                post.status = 'published'
            elif any(s in ('queued', 'publishing') for s in target_statuses):
                post.status = 'scheduled' if 'publishing' not in target_statuses else 'publishing'
            elif all(s == 'draft' for s in target_statuses):
                post.status = 'draft'
            else:
                post.status = 'failed'
            post.save(update_fields=['status', 'updated_at'])


def _ensure_jobs_for_schedule(schedule: ScheduledPost):
    """Ensure every SocialAccount on a ScheduledPost has a matching PostTarget and ScheduledJob."""
    if not schedule or not schedule.post:
        return []

    post = schedule.post
    per_channel = schedule.per_channel_captions or {}
    jobs = []
    with transaction.atomic():
        locked_sched = ScheduledPost._base_manager.select_for_update().filter(pk=schedule.pk).first()
        if not locked_sched:
            return []
        for account in locked_sched.social_accounts.all():
            target, _ = PostTarget.objects.get_or_create(
                post=post,
                account=account,
                defaults={
                    'organization': locked_sched.organization or post.organization,
                    'custom_caption': per_channel.get(str(account.id)) or '',
                    'status': 'queued',
                    'scheduled_at': locked_sched.scheduled_time,
                    'idempotency_key': f"pt-{post.id}-{account.id}-{uuid.uuid4().hex[:10]}",
                },
            )
            if not target.idempotency_key:
                target.idempotency_key = f"pt-{post.id}-{account.id}-{uuid.uuid4().hex[:10]}"
                target.save(update_fields=['idempotency_key'])

            job = ScheduledJob.objects.filter(scheduled_post=locked_sched, account=account).first()
            if not job:
                job = ScheduledJob.objects.create(
                    organization=locked_sched.organization or post.organization,
                    post=post,
                    account=account,
                    post_target=target,
                    scheduled_post=locked_sched,
                    scheduled_at=locked_sched.scheduled_time,
                    timezone=locked_sched.timezone or 'UTC',
                    status='queued',
                    idempotency_key=target.idempotency_key,
                )
            jobs.append(job)
    return jobs


def execute_scheduled_job(
    job: ScheduledJob,
    *,
    media_url: str = '',
    backoff_base_seconds: int = 60,
    poll_delays=None,
    retry_delays=None,
) -> dict:
    """
    Execute a single ScheduledJob with idempotency protection, Meta API publishing,
    exponential retry backoff on transient errors, per-target status updates, and
    Notification creation containing exact Meta errors on failure.
    """
    if not job:
        return {'success': False, 'error': 'Job not found.'}

    if job.status in ('completed', 'cancelled', 'reminder_sent'):
        return {
            'success': job.status != 'cancelled',
            'idempotent': True,
            'job_id': job.id,
            'status': job.status,
            'account_id': job.account_id,
        }

    # Global idempotency check by idempotency_key
    prior_done = (
        ScheduledJob.objects.filter(idempotency_key=job.idempotency_key, status='completed')
        .exclude(pk=job.pk)
        .first()
    )
    if prior_done:
        job.status = 'completed'
        job.executed_at = job.executed_at or prior_done.executed_at or timezone.now()
        job.last_error = ''
        job.save(update_fields=['status', 'executed_at', 'last_error', 'updated_at'])
        return {
            'success': True,
            'idempotent': True,
            'job_id': job.id,
            'account_id': job.account_id,
        }

    now = timezone.now()
    post = job.post
    account = job.account
    schedule = job.scheduled_post
    per_channel = (schedule.per_channel_captions if schedule else {}) or {}

    if not account:
        job.status = 'failed'
        job.last_error = 'No social account attached to scheduled job.'
        job.save(update_fields=['status', 'last_error', 'updated_at'])
        return {'success': False, 'job_id': job.id, 'error': job.last_error}

    from apps.content.approval_service import check_publish_guardrails
    is_manual_now = bool(schedule and schedule.dispatch_type == 'now' and (not post or post.status != 'pending_approval'))
    allowed, block_reason, defer_dt = check_publish_guardrails(
        post,
        account,
        job.organization,
        is_manual_now=is_manual_now,
        scheduled_at=job.scheduled_at,
    )
    if not allowed:
        if defer_dt is not None:
            job.next_retry_at = defer_dt
            job.last_error = block_reason
            job.status = 'queued'
            job.save(update_fields=['status', 'next_retry_at', 'last_error', 'updated_at'])
            _sync_parent_statuses(schedule, post)
            return {
                'success': False,
                'deferred': True,
                'next_retry_at': defer_dt.isoformat(),
                'job_id': job.id,
                'account_id': account.id,
                'error': block_reason,
            }
        job.last_error = block_reason
        if post and post.status == 'pending_approval':
            job.status = 'queued'
            job.next_retry_at = now + timedelta(minutes=5)
            job.save(update_fields=['status', 'next_retry_at', 'last_error', 'updated_at'])
        else:
            job.status = 'failed'
            job.save(update_fields=['status', 'last_error', 'updated_at'])
        _sync_parent_statuses(schedule, post)
        return {
            'success': False,
            'blocked': True,
            'job_id': job.id,
            'account_id': account.id,
            'error': block_reason,
        }

    target = job.post_target
    if target is None and post:
        target, _ = PostTarget.objects.get_or_create(
            post=post,
            account=account,
            defaults={
                'organization': job.organization,
                'custom_caption': per_channel.get(str(account.id)) or '',
                'status': 'queued',
                'scheduled_at': job.scheduled_at,
                'idempotency_key': job.idempotency_key,
            },
        )
        job.post_target = target
        job.save(update_fields=['post_target'])

    # Atomically claim the job. The scheduler thread, a "Post now" request, Celery ETA tasks
    # and Beat can all reach the same job at the same moment; only the one whose UPDATE
    # matches gets to publish. A job left 'running' by a crashed process is reclaimed later.
    stale_before = timezone.now() - RUNNING_JOB_STALE_AFTER
    claimed = (
        ScheduledJob._base_manager.filter(pk=job.pk)
        .filter(Q(status__in=('queued', 'failed')) | Q(status='running', updated_at__lt=stale_before))
        .update(status='running', attempts=F('attempts') + 1, updated_at=timezone.now())
    )
    if not claimed:
        current = ScheduledJob._base_manager.filter(pk=job.pk).values_list('status', flat=True).first()
        return {
            'success': current in ('completed', 'reminder_sent'),
            'skipped': True,
            'idempotent': True,
            'job_id': job.id,
            'status': current,
            'account_id': job.account_id,
        }
    job.refresh_from_db(fields=['status', 'attempts', 'updated_at'])

    resolved_media_url = media_url or per_channel.get('_media_url', '')
    if not resolved_media_url and post and post.media_items.exists():
        first_media = post.media_items.select_related('media_file').first()
        if first_media and first_media.media_file:
            mf = first_media.media_file
            resolved_media_url = mf.external_url or (mf.file.url if mf.file else '')

    recipient = _resolve_notification_recipient(job.organization, post)

    try:
        res = publish_target_to_meta(
            target,
            media_url=resolved_media_url,
            scheduled_post=schedule,
            poll_delays=poll_delays,
            retry_delays=retry_delays,
        )
        is_reminder = bool(res.get('reminder'))
        job.status = 'reminder_sent' if is_reminder else 'completed'
        job.executed_at = timezone.now()
        job.next_retry_at = None
        job.last_error = ''
        job.save(update_fields=['status', 'executed_at', 'next_retry_at', 'last_error', 'updated_at'])

        _sync_parent_statuses(schedule, post)

        if recipient and not is_reminder and not res.get('idempotent'):
            Notification.objects.create(
                organization=job.organization,
                user=recipient,
                account=account,
                title='Post Published Successfully',
                description=f'"{post.title if post else "Post"}" published live to {account.username} ({account.platform}).',
                notification_type='success',
                category='publishing',
                action_link='/calendar',
                metadata={
                    'post_id': post.id if post else None,
                    'job_id': job.id,
                    'external_post_id': res.get('platform_post_id', ''),
                    'permalink': res.get('permalink', ''),
                },
            )
        return {**res, 'job_id': job.id}

    except Exception as exc:
        exact_error = getattr(exc, 'message', None) or str(exc)
        retryable = bool(getattr(exc, 'retryable', False))
        job.last_error = exact_error

        if retryable and job.attempts < job.max_attempts:
            delay_sec = max(1, int(backoff_base_seconds)) * (2 ** max(0, job.attempts - 1))
            job.next_retry_at = now + timedelta(seconds=delay_sec)
            job.status = 'queued'
            job.save(update_fields=['status', 'next_retry_at', 'last_error', 'updated_at'])

            if target:
                target.status = 'queued'
                target.error_message = exact_error
                target.save(update_fields=['status', 'error_message', 'updated_at'])

            _sync_parent_statuses(schedule, post)
            return {
                'success': False,
                'retrying': True,
                'next_retry_at': job.next_retry_at.isoformat(),
                'job_id': job.id,
                'account_id': account.id,
                'account_name': account.username,
                'platform': account.platform,
                'error': exact_error,
            }

        job.status = 'failed'
        job.executed_at = timezone.now()
        job.save(update_fields=['status', 'executed_at', 'last_error', 'updated_at'])

        if target:
            target.status = 'failed'
            target.error_message = exact_error
            target.save(update_fields=['status', 'error_message', 'updated_at'])

        if schedule:
            PublishingHistory.objects.create(
                organization=job.organization,
                scheduled_post=schedule,
                social_account=account,
                status='failed',
                error_message=exact_error,
            )

        _sync_parent_statuses(schedule, post)

        if recipient:
            Notification.objects.create(
                organization=job.organization,
                user=recipient,
                account=account,
                title=f'Publish Failed: {account.username}',
                description=f'"{post.title if post else "Post"}" failed on {account.platform.title()}: {exact_error}',
                notification_type='error',
                category='publishing',
                action_link='/schedule-post',
                metadata={
                    'post_id': post.id if post else None,
                    'job_id': job.id,
                    'error': exact_error,
                },
            )

        return {
            'success': False,
            'retrying': False,
            'job_id': job.id,
            'account_id': account.id,
            'account_name': account.username,
            'platform': account.platform,
            'error': exact_error,
        }


def execute_scheduled_dispatch(schedule: ScheduledPost, media_url: str = '') -> list[dict]:
    """Execute all target jobs attached to a ScheduledPost immediately."""
    if not schedule or schedule.status in ('completed', 'reminder_sent', 'cancelled'):
        return []

    schedule.status = 'publishing'
    schedule.save(update_fields=['status', 'updated_at'])

    jobs = _ensure_jobs_for_schedule(schedule)
    results = []
    for job in jobs:
        results.append(execute_scheduled_job(job, media_url=media_url))

    schedule.refresh_from_db()
    return results


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def publish_scheduled_post_task(self, scheduled_post_id):
    try:
        schedule = ScheduledPost.objects.filter(pk=scheduled_post_id).first()
        if not schedule:
            return f"Schedule {scheduled_post_id} not found."
        if schedule.status in ('completed', 'reminder_sent', 'cancelled'):
            return f"Schedule {scheduled_post_id} already finalized ({schedule.status})."
        execute_scheduled_dispatch(schedule)
        return f"Schedule {scheduled_post_id} processed ({schedule.status})."
    except Exception as exc:
        ScheduledPost.objects.filter(pk=scheduled_post_id).update(retry_count=F('retry_count') + 1)
        schedule = ScheduledPost.objects.filter(pk=scheduled_post_id).first()
        if schedule and schedule.retry_count >= 3:
            schedule.status = 'failed'
            schedule.save(update_fields=['status', 'updated_at'])
        raise self.retry(exc=exc)


@shared_task
def process_due_scheduled_jobs_task():
    """
    Celery Beat task (runs every minute): picks all due ScheduledJob rows
    where scheduled_at <= now and next_retry_at is null or due, publishes each,
    updates statuses, and records notifications on success or exact Meta failure.
    """
    now = timezone.now()

    # Backfill jobs for any legacy ScheduledPost queued without explicit ScheduledJob rows
    legacy_schedules = (
        ScheduledPost.objects.filter(status='queued', scheduled_time__lte=now)
        .prefetch_related('social_accounts')
    )
    for sched in legacy_schedules:
        if not sched.jobs.exists():
            _ensure_jobs_for_schedule(sched)

    due_jobs = list(
        ScheduledJob.objects.filter(
            status='queued',
            scheduled_at__lte=now,
        )
        .filter(Q(next_retry_at__isnull=True) | Q(next_retry_at__lte=now))
        .select_related('organization', 'post', 'account', 'post_target', 'scheduled_post')
        .order_by('scheduled_at', 'id')
    )

    summary = {'processed': 0, 'succeeded': 0, 'retrying': 0, 'failed': 0}
    for job in due_jobs:
        summary['processed'] += 1
        res = execute_scheduled_job(job)
        if res.get('success'):
            summary['succeeded'] += 1
        elif res.get('retrying'):
            summary['retrying'] += 1
        else:
            summary['failed'] += 1

    return summary
