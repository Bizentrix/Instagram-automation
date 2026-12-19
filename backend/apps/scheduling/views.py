from datetime import datetime, timedelta, time as dt_time
from django.utils import timezone
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.permissions import IsWorkspaceAdmin, is_workspace_admin, resolve_user_organization
from apps.analytics.best_time_service import compute_best_times_for_account
from apps.content.models import Post
from apps.social_accounts.models import ChannelScheduleSlot, SocialAccount
from apps.social_accounts.serializers import ChannelScheduleSlotSerializer, SocialAccountSerializer
from .models import ScheduledJob, ScheduledPost
from .serializers import ScheduledPostSerializer
from .services import (
    build_schedule_confirmation,
    create_post_and_dispatch,
    generate_open_slots_in_range,
    reschedule_schedule_and_jobs,
    resolve_queue_slot_and_shift,
    resolve_tz,
    serialize_calendar_event,
)
from .services import cancel_schedule_jobs, move_post_to_draft
from .tasks import execute_scheduled_dispatch


class ScheduledPostListView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        status_filter = request.query_params.get('status')
        account_id = request.query_params.get('account_id')

        schedules = (
            ScheduledPost.objects.filter(organization=org)
            .select_related('post')
            .prefetch_related('social_accounts', 'jobs', 'history', 'post__targets')
            .order_by('scheduled_time')
        )
        if status_filter:
            statuses = [s.strip() for s in status_filter.split(',') if s.strip()]
            schedules = schedules.filter(status__in=statuses)
        if account_id:
            schedules = schedules.filter(social_accounts__id=account_id).distinct()

        return Response(ScheduledPostSerializer(schedules, many=True).data)

    def post(self, request):
        org = resolve_user_organization(request.user)
        payload, code = create_post_and_dispatch(org, request.user, request.data)
        return Response(payload, status=code)


class ScheduledPostDetailView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, pk):
        org = resolve_user_organization(request.user)
        schedule = ScheduledPost.objects.filter(pk=pk, organization=org).first()
        if not schedule:
            return Response({'error': 'Scheduled item not found.'}, status=status.HTTP_404_NOT_FOUND)

        action = request.data.get('action')
        if action == 'share_now':
            if schedule.post and schedule.post.status in ('pending_approval', 'rejected'):
                return Response({'error': 'Approve this post first before sharing now.'}, status=status.HTTP_400_BAD_REQUEST)
            if getattr(org, 'publishing_paused', False):
                return Response({'error': 'Workspace publishing is paused.'}, status=status.HTTP_400_BAD_REQUEST)
            results = execute_scheduled_dispatch(schedule, manual_now=True)
            schedule.refresh_from_db()
            data = ScheduledPostSerializer(schedule).data
            data['results'] = results
            return Response(data, status=status.HTTP_200_OK)

        if action == 'move_to_draft':
            post = schedule.post
            post_id = post.id if post else None
            move_post_to_draft(post, schedule)
            return Response(
                {'success': True, 'moved_to_draft': True, 'post_id': post_id},
                status=status.HTTP_200_OK,
            )

        sched_str = request.data.get('scheduled_time') or request.data.get('scheduled_at')
        if sched_str:
            tz_hint = request.data.get('timezone') or schedule.timezone
            try:
                dt = reschedule_schedule_and_jobs(schedule, sched_str, tz_name=tz_hint)
            except Exception:
                return Response({'error': 'Invalid scheduled_time format.'}, status=status.HTTP_400_BAD_REQUEST)
            primary_acc = schedule.social_accounts.first()
            schedule.refresh_from_db()
            data = ScheduledPostSerializer(schedule).data
            data['confirmation'] = build_schedule_confirmation(dt, schedule.timezone, primary_acc)
            return Response(data, status=status.HTTP_200_OK)

        if 'status' in request.data:
            if not is_workspace_admin(request.user):
                return Response({'error': 'Only workspace admins can change a schedule status.'},
                                status=status.HTTP_403_FORBIDDEN)
            new_st = str(request.data['status'] or '').strip()
            # Publishing outcomes (completed, publishing, ...) are set by the publisher, not by hand.
            if new_st not in ('queued', 'cancelled'):
                return Response({'error': 'Status can only be set to queued or cancelled.'},
                                status=status.HTTP_400_BAD_REQUEST)
            if new_st == 'cancelled':
                cancel_schedule_jobs(schedule)
            schedule.status = new_st
            schedule.save(update_fields=['status', 'updated_at'])

        if schedule.post:
            from apps.content.approval_service import invalidate_approval_if_changed
            invalidate_approval_if_changed(schedule.post, actor=request.user)

        return Response(ScheduledPostSerializer(schedule).data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        org = resolve_user_organization(request.user)
        schedule = ScheduledPost.objects.filter(pk=pk, organization=org).first()
        if not schedule:
            return Response({'error': 'Scheduled item not found.'}, status=status.HTTP_404_NOT_FOUND)
        post = schedule.post
        ScheduledJob.objects.filter(scheduled_post=schedule).delete()
        schedule.delete()
        if post and not post.schedules.filter(status__in=('queued', 'publishing')).exists() and post.status == 'scheduled':
            post.status = 'draft'
            post.scheduled_at = None
            post.save(update_fields=['status', 'scheduled_at', 'updated_at'])
            post.targets.filter(status='queued').update(status='draft', scheduled_at=None)
        return Response({'success': True, 'detail': 'Removed from queue.'}, status=status.HTTP_200_OK)


def _apply_recommended_slots_for_goal(account, goal_count):
    count = max(1, min(21, int(goal_count)))
    if account.organization and not account.organization.weekly_posting_goal:
        account.organization.weekly_posting_goal = count
        account.organization.save(update_fields=['weekly_posting_goal', 'updated_at'])

    ChannelScheduleSlot.objects.filter(social_account=account).delete()

    recommended_patterns = {
        1: [(2, dt_time(9, 30))],
        2: [(1, dt_time(9, 30)), (4, dt_time(12, 30))],
        3: [(0, dt_time(9, 30)), (2, dt_time(12, 30)), (4, dt_time(9, 30))],
        4: [(0, dt_time(9, 30)), (2, dt_time(12, 30)), (4, dt_time(9, 30)), (6, dt_time(18, 30))],
        5: [(d, dt_time(9, 30)) for d in range(5)],
    }

    if count in recommended_patterns:
        pairs = recommended_patterns[count]
    else:
        time_waves = [dt_time(9, 30), dt_time(14, 0), dt_time(18, 30)]
        day_order = [0, 2, 4, 1, 3, 5, 6]
        pairs = []
        for wave_time in time_waves:
            for d in day_order:
                if len(pairs) >= count:
                    break
                pairs.append((d, wave_time))
            if len(pairs) >= count:
                break

    created = []
    for day_idx, slot_t in pairs:
        obj, _ = ChannelScheduleSlot.objects.get_or_create(
            social_account=account,
            day_of_week=day_idx,
            time_slot=slot_t,
            defaults={'is_active': True},
        )
        created.append(obj)
    return created


class ChannelScheduleSlotView(views.APIView):
    """Per-channel Weekly Posting Schedule Slots + next queue slot + peak window."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, account_id):
        org = resolve_user_organization(request.user)
        account = SocialAccount.objects.filter(pk=account_id, organization=org).first()
        if not account:
            return Response({'error': 'Social account not found.'}, status=status.HTTP_404_NOT_FOUND)
        slots = account.schedule_slots.all().order_by('day_of_week', 'time_slot')
        next_slot = resolve_queue_slot_and_shift([account.id], dispatch_type='queue', tz_name=account.timezone)
        best_info = compute_best_times_for_account(account, tz_name=account.timezone)
        return Response({
            'account_id': account.id,
            'username': account.username,
            'platform': account.platform,
            'timezone': account.timezone,
            'next_available_slot': next_slot.isoformat(),
            'peak_audience_time': best_info.get('peak_label'),
            'slots': ChannelScheduleSlotSerializer(slots, many=True).data,
        })

    def post(self, request, account_id):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only a workspace admin can modify schedule slots.'}, status=status.HTTP_403_FORBIDDEN)
        org = resolve_user_organization(request.user)
        account = SocialAccount.objects.filter(pk=account_id, organization=org).first()
        if not account:
            return Response({'error': 'Social account not found.'}, status=status.HTTP_404_NOT_FOUND)

        goal_count = request.data.get('goal_count') or request.data.get('recommended_goal')
        if goal_count is not None:
            try:
                parsed_goal = int(goal_count)
            except (TypeError, ValueError):
                return Response({'error': 'Invalid goal_count value.'}, status=status.HTTP_400_BAD_REQUEST)
            _apply_recommended_slots_for_goal(account, parsed_goal)
            slots = account.schedule_slots.all().order_by('day_of_week', 'time_slot')
            next_slot = resolve_queue_slot_and_shift([account.id], dispatch_type='queue', tz_name=account.timezone)
            return Response({
                'success': True,
                'goal_count': max(1, min(21, parsed_goal)),
                'next_available_slot': next_slot.isoformat(),
                'slots': ChannelScheduleSlotSerializer(slots, many=True).data,
            }, status=status.HTTP_201_CREATED)

        raw_time = (request.data.get('time_slot') or '09:30').strip()
        try:
            hh, mm = [int(x) for x in raw_time.split(':')[:2]]
            slot_time = dt_time(hh, mm)
        except Exception:
            return Response({'error': 'Invalid time_slot format. Expected HH:MM (24h).'}, status=status.HTTP_400_BAD_REQUEST)

        days = request.data.get('days_of_week')
        if days is None:
            single_day = request.data.get('day_of_week', 0)
            days = [int(single_day)]

        for d in days:
            day_int = int(d)
            if 0 <= day_int <= 6:
                ChannelScheduleSlot.objects.get_or_create(
                    social_account=account,
                    day_of_week=day_int,
                    time_slot=slot_time,
                    defaults={'is_active': True},
                )

        slots = account.schedule_slots.all().order_by('day_of_week', 'time_slot')
        next_slot = resolve_queue_slot_and_shift([account.id], dispatch_type='queue', tz_name=account.timezone)
        return Response({
            'success': True,
            'next_available_slot': next_slot.isoformat(),
            'slots': ChannelScheduleSlotSerializer(slots, many=True).data,
        }, status=status.HTTP_201_CREATED)

    def patch(self, request, account_id):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only a workspace admin can modify schedule slots.'}, status=status.HTTP_403_FORBIDDEN)
        org = resolve_user_organization(request.user)
        account = SocialAccount.objects.filter(pk=account_id, organization=org).first()
        if not account:
            return Response({'error': 'Social account not found.'}, status=status.HTTP_404_NOT_FOUND)

        if 'timezone' in request.data and request.data['timezone']:
            from zoneinfo import ZoneInfo
            tz_val = str(request.data['timezone']).strip()
            try:
                ZoneInfo(tz_val)
            except Exception:
                return Response({'error': 'Invalid IANA timezone name.'}, status=status.HTTP_400_BAD_REQUEST)
            account.timezone = tz_val
            account.save(update_fields=['timezone'])

        slot_id = request.data.get('slot_id')
        if slot_id:
            slot = ChannelScheduleSlot.objects.filter(pk=slot_id, social_account=account).first()
            if slot:
                slot.is_active = bool(request.data.get('is_active', not slot.is_active))
                slot.save(update_fields=['is_active'])

        slots = account.schedule_slots.all().order_by('day_of_week', 'time_slot')
        next_slot = resolve_queue_slot_and_shift([account.id], dispatch_type='queue', tz_name=account.timezone)
        return Response({
            'success': True,
            'timezone': account.timezone,
            'next_available_slot': next_slot.isoformat(),
            'slots': ChannelScheduleSlotSerializer(slots, many=True).data,
        })

    def delete(self, request, account_id):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only a workspace admin can delete schedule slots.'}, status=status.HTTP_403_FORBIDDEN)
        org = resolve_user_organization(request.user)
        account = SocialAccount.objects.filter(pk=account_id, organization=org).first()
        if not account:
            return Response({'error': 'Social account not found.'}, status=status.HTTP_404_NOT_FOUND)
        slot_id = request.query_params.get('slot_id') or request.data.get('slot_id')
        if not slot_id:
            return Response({'error': 'slot_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        ChannelScheduleSlot.objects.filter(pk=slot_id, social_account=account).delete()
        slots = account.schedule_slots.all().order_by('day_of_week', 'time_slot')
        next_slot = resolve_queue_slot_and_shift([account.id], dispatch_type='queue', tz_name=account.timezone)
        return Response({
            'success': True,
            'next_available_slot': next_slot.isoformat(),
            'slots': ChannelScheduleSlotSerializer(slots, many=True).data,
        })


class CalendarFeedView(views.APIView):
    """Org-scoped calendar feed serving both `/api/posts/calendar/` and `/api/scheduling/calendar/`."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from dateutil.parser import parse

        org = resolve_user_organization(request.user)
        account_id = request.query_params.get('account_id')
        status_filter = (request.query_params.get('status') or '').strip().lower()
        tag_filter = (request.query_params.get('tag') or '').strip().lower()
        tz_name = (request.query_params.get('tz') or '').strip()
        include_slots = request.query_params.get('include_slots') == '1'

        schedules_qs = (
            ScheduledPost.objects.filter(organization=org)
            .select_related('post')
            .prefetch_related('social_accounts', 'jobs', 'post__targets__account', 'post__media_items__media_file')
            .order_by('scheduled_time')
        )
        if account_id:
            schedules_qs = schedules_qs.filter(social_accounts__id=account_id).distinct()
        if status_filter and status_filter != 'all':
            if status_filter in ('queued', 'scheduled'):
                schedules_qs = schedules_qs.filter(status__in=['queued', 'publishing'])
            elif status_filter in ('published', 'sent'):
                schedules_qs = schedules_qs.filter(status__in=['completed', 'reminder_sent'])
            elif status_filter == 'reminders':
                schedules_qs = schedules_qs.filter(status='reminder_sent')
            else:
                schedules_qs = schedules_qs.filter(status=status_filter)
        if tag_filter:
            schedules_qs = schedules_qs.filter(post__location__icontains=tag_filter)

        all_schedules = list(schedules_qs)
        events = [serialize_calendar_event(s) for s in all_schedules]

        if not include_slots:
            return Response(events)

        channels_qs = (
            SocialAccount.objects.filter(organization=org, is_active=True)
            .exclude(status='disconnected')
            .order_by('-created_at')
        )
        channels = list(channels_qs.filter(pk=account_id)) if account_id else list(channels_qs)

        effective_tz = tz_name or (channels[0].timezone if channels and channels[0].timezone else 'UTC')
        tz = resolve_tz(effective_tz)
        local_today = timezone.now().astimezone(tz).date()

        start_param = request.query_params.get('start')
        end_param = request.query_params.get('end')
        try:
            start_date = parse(start_param).date() if start_param else (local_today - timedelta(days=(local_today.weekday() + 1) % 7))
            end_date = parse(end_param).date() if end_param else (start_date + timedelta(days=6))
        except Exception:
            start_date = local_today - timedelta(days=(local_today.weekday() + 1) % 7)
            end_date = start_date + timedelta(days=6)

        all_queued_for_occupancy = list(
            ScheduledPost.objects.filter(organization=org, status__in=['queued', 'publishing'])
            .prefetch_related('social_accounts')
        )
        empty_slots = (
            []
            if status_filter in ('published', 'sent', 'draft', 'reminders')
            else generate_open_slots_in_range(channels, all_queued_for_occupancy, start_date, end_date, effective_tz)
        )

        drafts_qs = Post.objects.filter(organization=org, status='draft').order_by('-created_at')
        if tag_filter:
            drafts_qs = drafts_qs.filter(location__icontains=tag_filter)
        no_date_posts = [
            {
                'id': p.id,
                'title': p.title,
                'caption_text': p.caption_text,
                'post_type': p.post_type,
                'location': p.location or '',
                'created_at': p.created_at.isoformat(),
            }
            for p in drafts_qs[:30]
        ]

        distinct_tags = sorted(
            {
                t.strip()
                for t in Post.objects.filter(organization=org).exclude(location='').values_list('location', flat=True)
                if t and t.strip()
            }
        )

        return Response({
            'events': events,
            'empty_slots': empty_slots,
            'no_date_posts': no_date_posts,
            'tags': distinct_tags,
            'channels': SocialAccountSerializer(channels_qs, many=True).data,
            'timezone': effective_tz,
        })
