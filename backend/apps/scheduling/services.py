from datetime import datetime, timedelta, time as dt_time
import uuid
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.analytics.best_time_service import compute_best_times_for_account, is_datetime_near_peak
from apps.content.models import MediaAsset, Post, PostMedia, PostTarget
from apps.social_accounts.models import ChannelScheduleSlot, SocialAccount
from .models import ScheduledJob, ScheduledPost
from .tasks import execute_scheduled_dispatch, publish_scheduled_post_task


def resolve_tz(tz_name):
    try:
        return ZoneInfo(tz_name or 'UTC')
    except Exception:
        return ZoneInfo('UTC')


def format_local_schedule_time(dt_utc: datetime, tz_name: str = 'UTC') -> str:
    tz = resolve_tz(tz_name)
    local_dt = dt_utc.astimezone(tz)
    return local_dt.strftime('%b %d, %Y at %I:%M %p').replace(' 0', ' ')


def generate_candidate_slots(account_ids, tz_name='UTC', days_ahead=45):
    """Generate sorted future UTC datetimes matching channels' active queue slots."""
    now = timezone.now()
    tz = resolve_tz(tz_name)
    local_now = now.astimezone(tz)

    slots_qs = ChannelScheduleSlot.objects.filter(
        social_account_id__in=account_ids,
        is_active=True,
    ).order_by('day_of_week', 'time_slot')

    slots_by_day = {}
    for s in slots_qs:
        slots_by_day.setdefault(s.day_of_week, set()).add(s.time_slot)

    if not slots_by_day:
        for d in range(5):
            slots_by_day[d] = {dt_time(9, 30), dt_time(18, 30)}

    candidates = []
    seen_iso = set()
    for offset in range(days_ahead + 1):
        target_date = (local_now + timedelta(days=offset)).date()
        weekday = target_date.weekday()
        for t in sorted(slots_by_day.get(weekday, [])):
            aware_local = datetime.combine(target_date, t).replace(tzinfo=tz)
            utc_dt = aware_local.astimezone(ZoneInfo('UTC'))
            if utc_dt > now + timedelta(minutes=1):
                key = utc_dt.replace(second=0, microsecond=0).isoformat()
                if key not in seen_iso:
                    seen_iso.add(key)
                    candidates.append(utc_dt)

    return sorted(candidates)


def is_slot_occupied(slot_dt, occupied_times):
    return any(abs((slot_dt - occ).total_seconds()) < 300 for occ in occupied_times)


def resolve_queue_slot_and_shift(account_ids, dispatch_type='queue', custom_time_str=None, tz_name='UTC'):
    """
    Queue Engine:
    - 'queue': Next unoccupied recurring slot
    - 'next': First upcoming slot, shifting colliding queued items down
    - 'custom' / 'schedule': Explicit user-selected datetime
    - 'now': Immediate timestamp
    """
    now = timezone.now()
    if dispatch_type == 'now':
        return now

    if dispatch_type in ('custom', 'schedule') and custom_time_str:
        from dateutil.parser import parse
        dt = parse(str(custom_time_str))
        if timezone.is_naive(dt):
            dt = dt.replace(tzinfo=resolve_tz(tz_name)).astimezone(ZoneInfo('UTC'))
        else:
            dt = dt.astimezone(ZoneInfo('UTC'))
        return dt

    candidates = generate_candidate_slots(account_ids, tz_name=tz_name)
    if not candidates:
        return now + timedelta(hours=2)

    existing_queued = list(
        ScheduledPost.objects.filter(
            social_accounts__id__in=account_ids,
            status='queued',
            scheduled_time__gte=now - timedelta(minutes=1),
        )
        .distinct()
        .order_by('scheduled_time')
    )
    occupied_times = [s.scheduled_time for s in existing_queued]

    if dispatch_type == 'next':
        first_slot = candidates[0]
        cursor_idx = 1
        updated_occupied = [first_slot]
        for q in existing_queued:
            if abs((q.scheduled_time - first_slot).total_seconds()) < 300 or is_slot_occupied(
                q.scheduled_time, [t for t in updated_occupied if t != q.scheduled_time]
            ):
                while cursor_idx < len(candidates) and is_slot_occupied(candidates[cursor_idx], updated_occupied):
                    cursor_idx += 1
                if cursor_idx < len(candidates):
                    new_time = candidates[cursor_idx]
                    q.scheduled_time = new_time
                    q.save(update_fields=['scheduled_time', 'updated_at'])
                    q.jobs.filter(status='queued').update(scheduled_at=new_time)
                    if q.post_id:
                        Post.objects.filter(pk=q.post_id, status='scheduled').update(scheduled_at=new_time)
                        PostTarget.objects.filter(post_id=q.post_id, status='queued').update(scheduled_at=new_time)
                    updated_occupied.append(new_time)
            else:
                updated_occupied.append(q.scheduled_time)
        return first_slot

    for cand in candidates:
        if not is_slot_occupied(cand, occupied_times):
            return cand
    return candidates[-1] + timedelta(days=1)


def generate_open_slots_in_range(channels, schedules, start_date, end_date, tz_name):
    tz = resolve_tz(tz_name)
    now_utc = timezone.now()
    occupied_by_account = {}
    for sched in schedules:
        if sched.status not in ('queued', 'publishing'):
            continue
        for acc in sched.social_accounts.all():
            occupied_by_account.setdefault(acc.id, []).append(sched.scheduled_time)

    channel_ids = [c.id for c in channels]
    slots_qs = (
        ChannelScheduleSlot.objects.filter(
            social_account_id__in=channel_ids,
            is_active=True,
        )
        .select_related('social_account')
        .order_by('day_of_week', 'time_slot')
    )

    slots_by_acc_day = {}
    for slot in slots_qs:
        slots_by_acc_day.setdefault((slot.social_account_id, slot.day_of_week), []).append(slot)

    empty_slots = []
    days_span = max(0, min(45, (end_date - start_date).days))
    for offset in range(days_span + 1):
        target_date = start_date + timedelta(days=offset)
        weekday = target_date.weekday()
        for acc in channels:
            acc_occupied = occupied_by_account.get(acc.id, [])
            for slot in slots_by_acc_day.get((acc.id, weekday), []):
                local_dt = datetime.combine(target_date, slot.time_slot).replace(tzinfo=tz)
                utc_dt = local_dt.astimezone(ZoneInfo('UTC'))
                if utc_dt <= now_utc:
                    continue
                if is_slot_occupied(utc_dt, acc_occupied):
                    continue
                empty_slots.append({
                    'key': f'slot_{acc.id}_{slot.id}_{target_date.isoformat()}',
                    'slot_id': slot.id,
                    'account_id': acc.id,
                    'platform': acc.platform,
                    'username': acc.username,
                    'avatar': acc.profile_picture_url or '',
                    'publishing_mode': acc.publishing_mode,
                    'start': local_dt.isoformat(),
                    'utc_start': utc_dt.isoformat(),
                    'date_key': target_date.isoformat(),
                    'hour': slot.time_slot.hour,
                    'minute': slot.time_slot.minute,
                    'time_label': local_dt.strftime('%I:%M %p').lstrip('0'),
                })

    empty_slots.sort(key=lambda item: item['utc_start'])
    return empty_slots


def serialize_calendar_event(schedule: ScheduledPost) -> dict:
    """Build FullCalendar-compatible event payload for a ScheduledPost + child ScheduledJobs."""
    first_acc = schedule.social_accounts.first()
    accounts_list = [
        {
            'id': acc.id,
            'platform': acc.platform,
            'username': acc.username,
            'avatar': acc.profile_picture_url or '',
        }
        for acc in schedule.social_accounts.all()
    ]
    post = schedule.post
    media_url = (schedule.per_channel_captions or {}).get('_media_url', '')
    if not media_url and post and post.media_items.exists():
        first_media = post.media_items.select_related('media_file').first()
        if first_media and first_media.media_file:
            mf = first_media.media_file
            media_url = mf.thumbnail.url if mf.thumbnail else (mf.file.url if mf.file else mf.external_url)

    color = (
        '#4A3FD1'
        if schedule.status == 'queued'
        else (
            '#DC2626'
            if schedule.status == 'failed'
            else ('#F59E0B' if schedule.status == 'reminder_sent' else '#22A06B')
        )
    )
    jobs_list = [
        {
            'id': j.id,
            'account_id': j.account_id,
            'status': j.status,
            'scheduled_at': j.scheduled_at.isoformat(),
            'attempts': j.attempts,
            'last_error': j.last_error,
        }
        for j in schedule.jobs.all()
    ]
    targets_list = (
        [
            {
                'id': t.id,
                'account_id': t.account_id,
                'account_username': t.account.username,
                'platform': t.account.platform,
                'status': t.status,
                'external_post_id': t.external_post_id,
                'permalink': t.permalink,
                'error_message': t.error_message,
            }
            for t in post.targets.select_related('account').all()
        ]
        if post
        else []
    )
    return {
        'id': str(schedule.id),
        'title': post.title if post else 'Untitled Post',
        'start': schedule.scheduled_time.isoformat(),
        'editable': schedule.status == 'queued',
        'extendedProps': {
            'kind': 'post',
            'schedule_id': schedule.id,
            'post_id': post.id if post else None,
            'caption': post.caption_text if post else '',
            'location': post.location if post else '',
            'first_comment': post.first_comment if post else '',
            'post_type': post.post_type if post else 'feed',
            'platform': first_acc.platform if first_acc else (post.post_type if post else 'feed'),
            'account': first_acc.username if first_acc else '',
            'account_id': first_acc.id if first_acc else None,
            'accounts': accounts_list,
            'thumbnail': media_url,
            'publishing_mode': schedule.publishing_mode,
            'dispatch_type': schedule.dispatch_type,
            'status': schedule.status,
            'timezone': schedule.timezone,
            'color': color,
            'jobs': jobs_list,
            'targets': targets_list,
        },
    }


def build_schedule_confirmation(scheduled_dt: datetime, tz_name: str, primary_account: SocialAccount | None) -> dict:
    formatted_x = format_local_schedule_time(scheduled_dt, tz_name)
    in_peak, best_info = is_datetime_near_peak(scheduled_dt, primary_account, tz_name=tz_name)
    in_peak = bool(in_peak and best_info.get('has_data'))
    peak_y = best_info.get('peak_label') or 'Insufficient engagement history yet'
    if not best_info.get('has_data'):
        message = f"Scheduled for {formatted_x} ({tz_name}). We'll show your peak audience time once there's enough engagement data."
    elif in_peak:
        message = f"Scheduled for {formatted_x} ({tz_name}) — great timing! This is inside your peak audience window ({peak_y})."
    else:
        message = f"Scheduled for {formatted_x} ({tz_name}). Tip: your peak audience time is {peak_y} — reschedule to reach more people."
    return {
        'scheduled_at': scheduled_dt.isoformat(),
        'formatted_time': formatted_x,
        'timezone': tz_name,
        'peak_audience_time': peak_y,
        'peak_window': best_info.get('peak_time_slot'),
        'is_peak_window': in_peak,
        'best_time_has_data': best_info.get('has_data', False),
        'confirmation_message': message,
    }


def _clean_audio(raw) -> dict:
    """Song chosen in the composer (Instagram Audio API): keep only known fields."""
    if not isinstance(raw, dict) or not str(raw.get('id') or '').strip():
        return {}
    out = {'id': str(raw['id']).strip()[:64]}
    for key in ('title', 'artist', 'cover'):
        if raw.get(key):
            out[key] = str(raw[key])[:500]
    try:
        out['duration_ms'] = int(raw.get('duration_ms') or 0)
    except (TypeError, ValueError):
        out['duration_ms'] = 0
    if raw.get('kind') == 'own' and str(raw.get('file') or '').startswith('audio/') and '..' not in str(raw.get('file')):
        # your own audio file: which part to use (start + length), mixed into the Reel when posting
        out['kind'] = 'own'
        out['file'] = str(raw['file'])[:300]
        out['preview_url'] = str(raw.get('preview_url') or '')[:500]
        if raw.get('source') == 'instagram':   # an Instagram song with the part you chose
            out['source'] = 'instagram'
        try:
            out['start_ms'] = max(0, int(raw.get('start_ms') or 0))
            out['clip_ms'] = min(90000, max(3000, int(raw.get('clip_ms') or 15000)))
        except (TypeError, ValueError):
            out['start_ms'], out['clip_ms'] = 0, 15000
    elif raw.get('clip_ms'):
        # Instagram song: how long the Reel (and so the song) plays - 15, 30, 60 or 90 s
        try:
            out['clip_ms'] = min(90000, max(5000, int(raw.get('clip_ms'))))
        except (TypeError, ValueError):
            pass
    return out


def _clean_usernames(raw) -> list:
    out = []
    for u in raw if isinstance(raw, (list, tuple)) else []:
        name = str(u or '').strip().lstrip('@').lower()
        if name and len(name) <= 30 and all(c.isalnum() or c in '._' for c in name) and name not in out:
            out.append(name)
    return out


def _clean_user_tags(raw) -> list:
    """People tagged on photos: [{username, x, y, media_index}] with x/y between 0 and 1."""
    out = []
    for t in raw if isinstance(raw, (list, tuple)) else []:
        if not isinstance(t, dict):
            continue
        names = _clean_usernames([t.get('username')])
        if not names:
            continue
        try:
            x = min(max(float(t.get('x', 0.5)), 0.0), 1.0)
            y = min(max(float(t.get('y', 0.5)), 0.0), 1.0)
            idx = max(int(t.get('media_index') or 0), 0)
        except (TypeError, ValueError):
            continue
        out.append({'username': names[0], 'x': round(x, 4), 'y': round(y, 4), 'media_index': idx})
    return out[:40]


def _attach_media_to_post(post: Post, org, media_ids=None, media_id=None):
    ids = []
    if isinstance(media_ids, (list, tuple)):
        ids.extend([int(m) for m in media_ids if str(m).isdigit()])
    if media_id and str(media_id).isdigit() and int(media_id) not in ids:
        ids.insert(0, int(media_id))

    if not ids:
        return ''

    PostMedia.objects.filter(post=post).delete()
    first_url = ''
    assets = {a.id: a for a in MediaAsset.objects.filter(organization=org, pk__in=ids)}
    for idx, aid in enumerate(ids):
        asset = assets.get(aid)
        if not asset:
            continue
        PostMedia.objects.create(organization=org, post=post, media_file=asset, order=idx)
        if not first_url:
            first_url = asset.external_url or (asset.file.url if asset.file else '')
    return first_url


def normalize_dispatch_mode(raw_mode: str | None, raw_dispatch: str | None, scheduled_time_str: str | None):
    mode_tok = (raw_mode or '').strip().lower()
    disp_tok = (raw_dispatch or '').strip().lower()
    # mode='schedule' is generic: honour a specific dispatch_type (queue / next / custom) when provided
    if mode_tok == 'schedule' and disp_tok in ('queue', 'next', 'custom'):
        token = disp_tok
    else:
        token = mode_tok or disp_tok
    if token in ('draft', 'save_draft', 'save-draft'):
        return 'draft', 'draft'
    if token in ('now', 'publish_now', 'publish-now', 'publish'):
        return 'now', 'now'
    if token == 'next':
        return 'schedule', 'next'
    if token == 'queue':
        return 'schedule', 'queue'
    if token in ('custom', 'schedule'):
        return 'schedule', 'custom'
    if scheduled_time_str:
        return 'schedule', 'custom'
    return 'schedule', 'queue'


def create_post_and_dispatch(org, user, data: dict) -> tuple[dict, int]:
    """
    Unified post creation & scheduling service supporting:
    - mode='draft': Save draft to PostgreSQL
    - mode='now': Create Post + PostTarget + ScheduledJob and publish immediately
    - mode='schedule' (with dispatch_type 'queue' | 'next' | 'custom'):
      Create Post + PostTarget + ScheduledPost + ScheduledJob and return peak time confirmation
    """
    from apps.accounts.permissions import is_workspace_admin
    from apps.accounts.security_utils import parse_bool
    # Approval bypass is an admin-only privilege; members' requests always go through the gate.
    is_admin = bool(user and getattr(user, 'is_authenticated', False) and is_workspace_admin(user))
    admin_bypass = is_admin and parse_bool(data.get('bypass_approval'))

    raw_mode = data.get('mode')
    raw_dispatch = data.get('dispatch_type')
    scheduled_time_str = data.get('scheduled_time') or data.get('scheduled_at')
    mode, dispatch_type = normalize_dispatch_mode(raw_mode, raw_dispatch, scheduled_time_str)

    if mode == 'now' and getattr(org, 'publishing_paused', False):
        return {'error': 'Workspace publishing is paused (Global Pause Switch is active). Save as draft or resume publishing first.'}, 400

    post_id = data.get('post_id')
    caption = (data.get('caption') or data.get('caption_text') or '').strip()
    title = (data.get('title') or '').strip() or (caption.split('\n')[0][:60] if caption else 'SocialSync Post')
    format_type = (data.get('format_type') or data.get('post_type') or 'feed').strip().lower()
    if format_type not in dict(Post.POST_TYPE_CHOICES):
        format_type = 'reel' if format_type in ('video', 'reels') else 'feed'
    location = (data.get('location') or '').strip()
    first_comment = (data.get('first_comment') or '').strip()[:2200]
    audio = _clean_audio(data.get('audio'))
    user_tags = _clean_user_tags(data.get('user_tags'))
    collaborators = _clean_usernames(data.get('collaborators'))[:3]
    location_id = str(data.get('location_id') or '').strip()[:64]
    if location_id and not location_id.isdigit():
        location_id = ''
    media_id = data.get('media_id') or data.get('media_asset_id')
    media_ids = data.get('media_ids')
    several_media = isinstance(media_ids, (list, tuple)) and len(media_ids) > 1
    if audio and format_type != 'story' and not (several_media and format_type != 'reel'):
        # Instagram only allows a song on Reels: a single photo/video with a song becomes a Reel.
        # Several photos stay a swipeable carousel unless "Reel" was chosen (then a slideshow Reel with the song).
        format_type = 'reel'
    explicit_media_url = (data.get('media_url') or '').strip()
    per_channel_captions = dict(data.get('per_channel_captions') or {})

    account_ids = data.get('account_ids') or data.get('target_account_ids') or []
    target_accounts = []
    if account_ids:
        clean_ids = [int(aid) for aid in account_ids if str(aid).isdigit()]
        by_id = {
            acc.id: acc
            for acc in SocialAccount.objects.filter(
                pk__in=clean_ids,
                organization=org,
                is_active=True,
            ).exclude(status='disconnected')
        }
        from apps.accounts.scoping import current_scope
        if current_scope() is not None and set(clean_ids) - current_scope().account_ids:
            return {'error': 'You can only post to the accounts your admin assigned to you.'}, 403
        seen_acc = set()
        for aid in clean_ids:
            if aid in by_id and aid not in seen_acc:
                target_accounts.append(by_id[aid])
                seen_acc.add(aid)
        if not target_accounts and mode != 'draft':
            return {'error': 'Selected social accounts were not found or are disconnected.'}, 400
    elif mode != 'draft':
        return {'error': 'Please select at least one connected social channel.'}, 400

    with transaction.atomic():
        post = Post.objects.filter(pk=post_id, organization=org).first() if post_id else None
        if post:
            post.title = title or post.title
            if 'caption' in data:
                post.caption_text = str(data.get('caption') or '').strip()
            elif 'caption_text' in data:
                post.caption_text = str(data.get('caption_text') or '').strip()
            elif caption:
                post.caption_text = caption
            post.post_type = format_type
            post.location = location or post.location
            if 'first_comment' in data:
                post.first_comment = first_comment
            if 'audio' in data:
                post.audio = audio
            if 'user_tags' in data:
                post.user_tags = user_tags
            if 'collaborators' in data:
                post.collaborators = collaborators
            if 'location_id' in data:
                post.location_id = location_id
            post.status = 'draft' if mode == 'draft' else ('publishing' if mode == 'now' else 'scheduled')
            post.save()
        else:
            post = Post.objects.create(
                organization=org,
                author=user if user and user.is_authenticated else None,
                title=title,
                caption_text=caption,
                post_type=format_type,
                status='draft' if mode == 'draft' else ('publishing' if mode == 'now' else 'scheduled'),
                location=location,
                first_comment=first_comment,
                audio=audio,
                user_tags=user_tags,
                collaborators=collaborators,
                location_id=location_id,
                tags=data.get('tags') if isinstance(data.get('tags'), list) else [],
            )

        if post_id and post:
            # Reopened draft: accounts that were unticked are no longer part of it.
            PostTarget.objects.filter(post=post, status='draft').exclude(
                account__in=target_accounts).delete()
        attached_media_url = _attach_media_to_post(post, org, media_ids=media_ids, media_id=media_id)
        resolved_media_url = explicit_media_url or attached_media_url
        if resolved_media_url and '_media_url' not in per_channel_captions:
            per_channel_captions['_media_url'] = resolved_media_url

        if mode == 'draft':
            for acc in target_accounts:
                PostTarget.objects.update_or_create(
                    post=post,
                    account=acc,
                    defaults={
                        'organization': org,
                        'custom_caption': per_channel_captions.get(str(acc.id)) or '',
                        'status': 'draft',
                    },
                )
            return {
                'id': post.id,
                'post_id': post.id,
                'mode': 'draft',
                'status': post.status,
                'title': post.title,
                'caption_text': post.caption_text,
                'post_type': post.post_type,
                'location': post.location,
                'media_url': resolved_media_url,
                'created_at': post.created_at.isoformat(),
            }, 201

        primary_acc = target_accounts[0]
        primary_tz = (data.get('timezone') or primary_acc.timezone or 'UTC').strip()

        if dispatch_type == 'custom' and not scheduled_time_str:
            # Returning does not undo the work above: roll it back so no half-made post is left behind.
            transaction.set_rollback(True)
            return {'error': 'scheduled_time is required when mode is schedule.'}, 400

        try:
            scheduled_dt = resolve_queue_slot_and_shift(
                [a.id for a in target_accounts],
                dispatch_type=dispatch_type if mode != 'now' else 'now',
                custom_time_str=scheduled_time_str,
                tz_name=primary_tz,
            )
        except Exception:
            transaction.set_rollback(True)
            return {'error': 'Invalid scheduled_time format. Send ISO-8601 datetime.'}, 400

        post.scheduled_at = scheduled_dt
        post.timezone = primary_tz
        post.save(update_fields=['scheduled_at', 'timezone', 'updated_at'])

        has_auto = any(acc.publishing_mode == 'automatic' for acc in target_accounts)
        overall_mode = 'automatic' if has_auto else 'notification'

        needs_approval_early = parse_bool(data.get('submit_for_approval')) or (
            mode == 'schedule'
            and getattr(org, 'require_post_approval', False)
            and not admin_bypass
        )
        if post_id and mode != 'draft':
            # Cancel any previous queued schedules/jobs for this post so editing never double-publishes
            ScheduledPost.objects.filter(post=post, status='queued').update(status='cancelled')
            ScheduledJob.objects.filter(post=post, status='queued').update(status='cancelled')

        schedule = ScheduledPost.objects.create(
            organization=org,
            post=post,
            scheduled_time=scheduled_dt,
            timezone=primary_tz,
            status='queued' if (mode != 'now' or needs_approval_early) else 'publishing',
            publishing_mode=overall_mode,
            dispatch_type=dispatch_type if mode != 'now' else 'now',
            per_channel_captions=per_channel_captions,
        )
        schedule.social_accounts.set(target_accounts)

        base_idem = (data.get('idempotency_key') or '').strip()
        created_jobs = []
        for acc in target_accounts:
            idem_key = f"{base_idem}:{acc.id}" if base_idem else f"job-{post.id}-{acc.id}-{uuid.uuid4().hex[:10]}"
            target, _ = PostTarget.objects.update_or_create(
                post=post,
                account=acc,
                defaults={
                    'organization': org,
                    'custom_caption': per_channel_captions.get(str(acc.id)) or '',
                    'status': 'queued' if (mode != 'now' or needs_approval_early) else 'publishing',
                    'scheduled_at': scheduled_dt,
                    'idempotency_key': idem_key,
                    'error_message': '',
                },
            )
            job = ScheduledJob.objects.create(
                organization=org,
                post=post,
                account=acc,
                post_target=target,
                scheduled_post=schedule,
                scheduled_at=scheduled_dt,
                timezone=primary_tz,
                status='queued',
                idempotency_key=idem_key,
            )
            created_jobs.append(job)

    from apps.content.approval_service import compute_post_approval_hash, submit_post_for_approval
    needs_approval = parse_bool(data.get('submit_for_approval')) or (
        mode == 'schedule'
        and getattr(org, 'require_post_approval', False)
        and not admin_bypass
    )
    if mode != 'draft':
        if needs_approval:
            submit_post_for_approval(post, actor=user, notify_admins=True)
        elif mode == 'schedule':
            # Stamp approval hash when scheduled without explicit gate (or admin bypass) so edits can still be detected.
            # Only a workspace admin may self-approve (stamp the approval lock).
            if is_admin and (parse_bool(data.get('auto_approve_hash')) or getattr(org, 'require_post_approval', False)):
                post.approval_hash = compute_post_approval_hash(post)
                post.approved_by = user if user and getattr(user, 'is_authenticated', False) else None
                post.approved_at = timezone.now()
                post.save(update_fields=['approval_hash', 'approved_by', 'approved_at', 'updated_at'])

    results = []
    if mode == 'now' and not needs_approval:
        results = execute_scheduled_dispatch(schedule, media_url=resolved_media_url)
        schedule.refresh_from_db()
        post.refresh_from_db()
    elif mode != 'now' and not needs_approval and not getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False):
        try:
            task = publish_scheduled_post_task.apply_async((schedule.id,), eta=scheduled_dt)
            schedule.celery_task_id = task.id
            schedule.save(update_fields=['celery_task_id', 'updated_at'])
        except Exception:
            pass

    confirmation = build_schedule_confirmation(scheduled_dt, primary_tz, primary_acc)

    from .serializers import ScheduledPostSerializer
    payload = ScheduledPostSerializer(schedule).data
    payload.update({
        'mode': mode,
        'post_id': post.id,
        'post_status': post.status,
        'pending_approval': post.status == 'pending_approval',
        'schedule_id': schedule.id,
        'confirmation': confirmation,
        'scheduled_job_ids': [j.id for j in created_jobs],
    })
    if mode == 'now' and not needs_approval:
        payload['results'] = results
        any_ok = any(r.get('success') for r in results)
        payload['success'] = any_ok
        if not any_ok and results:
            payload['error'] = results[0].get('error') or 'Publishing failed.'
            return payload, 400

    return payload, 201


def reschedule_schedule_and_jobs(schedule: ScheduledPost, scheduled_time_str: str, tz_name: str | None = None):
    """Update ScheduledPost, Post, PostTarget, and all queued ScheduledJob records cleanly."""
    from dateutil.parser import parse

    tz_hint = tz_name or schedule.timezone or 'UTC'
    dt = parse(str(scheduled_time_str))
    if timezone.is_naive(dt):
        dt = dt.replace(tzinfo=resolve_tz(tz_hint)).astimezone(ZoneInfo('UTC'))
    else:
        dt = dt.astimezone(ZoneInfo('UTC'))

    schedule.scheduled_time = dt
    if tz_name:
        schedule.timezone = tz_name.strip()
    schedule.save(update_fields=['scheduled_time', 'timezone', 'updated_at'])

    if schedule.post:
        schedule.post.scheduled_at = dt
        if tz_name:
            schedule.post.timezone = tz_name.strip()
        schedule.post.save(update_fields=['scheduled_at', 'timezone', 'updated_at'])
        schedule.post.targets.filter(status__in=['queued', 'draft']).update(scheduled_at=dt)

    ScheduledJob.objects.filter(
        scheduled_post=schedule,
        status__in=['queued', 'failed'],
    ).update(
        scheduled_at=dt,
        timezone=schedule.timezone,
        status='queued',
        next_retry_at=None,
    )
    return dt



UNPUBLISHED_TARGET_STATUSES = ('queued', 'failed', 'draft')
CANCELLABLE_JOB_STATUSES = ('queued', 'failed')


def move_post_to_draft(post, schedule=None, *, delete_schedule: bool = True):
    """Pull a post back to draft without touching what already went live.

    Only unpublished targets go back to draft and only queued/failed jobs are
    cancelled; published targets and completed jobs keep their history.
    """
    if post:
        post.targets.filter(status__in=UNPUBLISHED_TARGET_STATUSES).update(
            status='draft', scheduled_at=None, container_id='')
        still_live = post.targets.filter(status__in=('published', 'reminder_sent')).exists()
        post.status = 'published' if still_live else 'draft'
        post.scheduled_at = None
        post.save(update_fields=['status', 'scheduled_at', 'updated_at'])
        jobs = ScheduledJob.objects.filter(post=post)
    else:
        jobs = ScheduledJob.objects.none()
    if schedule is not None:
        jobs = ScheduledJob.objects.filter(scheduled_post=schedule) if not post else jobs
    jobs.filter(status__in=CANCELLABLE_JOB_STATUSES).update(status='cancelled')
    if schedule is not None and delete_schedule:
        if schedule.jobs.filter(status__in=('completed', 'reminder_sent', 'running')).exists():
            # Keep the record of what was published; just stop it from publishing more.
            schedule.status = 'cancelled' if not schedule.jobs.filter(
                status__in=('completed', 'reminder_sent')).exists() else 'completed'
            schedule.save(update_fields=['status', 'updated_at'])
        else:
            schedule.delete()


def cancel_schedule_jobs(schedule):
    """Cancel a schedule's pending jobs and pull its unpublished targets out of the queue."""
    ScheduledJob.objects.filter(scheduled_post=schedule, status__in=CANCELLABLE_JOB_STATUSES).update(
        status='cancelled', next_retry_at=None)
    if schedule.post_id:
        account_ids = list(schedule.social_accounts.values_list('id', flat=True))
        PostTarget.objects.filter(post_id=schedule.post_id, account_id__in=account_ids,
                                  status='queued').update(status='cancelled', container_id='')
