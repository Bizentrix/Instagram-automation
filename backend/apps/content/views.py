import os
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.db.models import Q
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.permissions import resolve_user_organization
from .media_processing import (
    process_image_file,
    process_video_file,
    save_extracted_frames,
    validate_uploaded_media,
)
from .models import MediaAsset, Post
from .serializers import MediaAssetSerializer, PostSerializer


class MediaAssetListView(views.APIView):
    """GET/POST/DELETE /api/media/ scoped to authenticated user's organization."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        qs = MediaAsset.objects.filter(organization=org).order_by('-created_at')
        file_type = request.query_params.get('file_type')
        q = (request.query_params.get('q') or '').strip()
        if file_type and file_type != 'all':
            qs = qs.filter(file_type=file_type)
        if q:
            qs = qs.filter(Q(filename__icontains=q))
        return Response(MediaAssetSerializer(qs, many=True).data)

    def post(self, request):
        org = resolve_user_organization(request.user)
        uploaded = request.FILES.get('file')
        try:
            file_type, mime_type, clean_ext = validate_uploaded_media(uploaded)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        file_bytes = uploaded.read()
        asset_uuid = uuid.uuid4().hex
        width = None
        height = None
        dimensions = ''
        duration = ''
        duration_seconds = None
        thumb_bytes = None
        frame_urls = []

        if file_type == 'image':
            try:
                width, height, thumb_bytes = process_image_file(file_bytes)
                dimensions = f"{width}x{height}"
            except Exception:
                return Response(
                    {'error': 'Uploaded file is not a valid readable image.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            try:
                vid_meta = process_video_file(file_bytes, ext=clean_ext, frame_count=4)
                width = vid_meta['width']
                height = vid_meta['height']
                dimensions = vid_meta['dimensions']
                duration_seconds = vid_meta['duration_seconds']
                duration = vid_meta['duration']
                thumb_bytes = vid_meta['thumbnail_bytes']
                frame_urls = save_extracted_frames(asset_uuid, vid_meta['frames_bytes'])
            except Exception as exc:
                return Response(
                    {'error': f'Could not process uploaded video: {exc}'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        storage_backend = getattr(settings, 'MEDIA_STORAGE_BACKEND', 'local')
        raw_tags = request.data.get('tags')
        if isinstance(raw_tags, list):
            tags = [str(t).strip() for t in raw_tags if str(t).strip()]
        else:
            if file_type == 'video':
                # Same rule as the Content Library tabs: vertical and up to 3 minutes = Reel, else Video
                is_reel = bool(width and height and height > width and (not duration_seconds or duration_seconds <= 180))
                tags = ['#Uploaded', '#Reel' if is_reel else '#Video']
            else:
                tags = ['#Uploaded', '#Post']

        asset = MediaAsset(
            organization=org,
            uploaded_by=request.user,
            filename=os.path.basename(uploaded.name or f"media_{asset_uuid}{clean_ext}"),
            file_type=file_type,
            mime_type=mime_type,
            file_size=len(file_bytes),
            dimensions=dimensions,
            width=width,
            height=height,
            duration=duration,
            duration_seconds=duration_seconds,
            frames=frame_urls,
            storage_backend=storage_backend,
            tags=tags,
        )
        asset.file.save(f"{asset_uuid}{clean_ext}", ContentFile(file_bytes), save=False)
        if thumb_bytes:
            asset.thumbnail.save(f"{asset_uuid}_thumb.jpg", ContentFile(thumb_bytes), save=False)
        asset.save()

        return Response(MediaAssetSerializer(asset).data, status=status.HTTP_201_CREATED)

    def delete(self, request):
        org = resolve_user_organization(request.user)
        media_id = request.query_params.get('id') or request.data.get('id')
        if not media_id:
            return Response({'error': 'Media id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        item = MediaAsset.objects.filter(id=media_id, organization=org).first()
        if not item:
            return Response({'error': 'Media asset not found.'}, status=status.HTTP_404_NOT_FOUND)
        in_use = _media_in_use_message(item)
        if in_use:
            return Response({'error': in_use}, status=status.HTTP_409_CONFLICT)
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)



def _media_in_use_message(item):
    """A file used by a post that is still waiting to go out must not be deleted (the post would fail)."""
    waiting = item.postmedia_set.filter(post__status__in=('scheduled', 'publishing')).select_related('post').first() \
        if hasattr(item, 'postmedia_set') else None
    if waiting:
        when = waiting.post.scheduled_at.strftime('%b %d, %H:%M') if waiting.post.scheduled_at else 'soon'
        return f'This file is used by a post scheduled for {when}. Delete or reschedule that post first.'
    return ''


# Compatibility alias for existing URL/view imports
MediaFileListView = MediaAssetListView


class MediaAssetDetailView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        org = resolve_user_organization(request.user)
        item = MediaAsset.objects.filter(id=pk, organization=org).first()
        if not item:
            return Response({'error': 'Media asset not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(MediaAssetSerializer(item).data)

    def delete(self, request, pk):
        org = resolve_user_organization(request.user)
        item = MediaAsset.objects.filter(id=pk, organization=org).first()
        if not item:
            return Response({'error': 'Media asset not found.'}, status=status.HTTP_404_NOT_FOUND)
        in_use = _media_in_use_message(item)
        if in_use:
            return Response({'error': in_use}, status=status.HTTP_409_CONFLICT)
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PostListView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        qs = (
            Post.objects.filter(organization=org)
            .prefetch_related('media_items__media_file', 'targets__account')
            .order_by('-created_at')
        )
        post_status = request.query_params.get('status')
        if post_status and post_status != 'all':
            qs = qs.filter(status=post_status)
        return Response(PostSerializer(qs, many=True).data)

    def post(self, request):
        from apps.scheduling.services import create_post_and_dispatch

        org = resolve_user_organization(request.user)
        payload, code = create_post_and_dispatch(org, request.user, request.data)
        return Response(payload, status=code)

    def delete(self, request):
        org = resolve_user_organization(request.user)
        post_id = request.query_params.get('id') or request.data.get('id')
        if not post_id:
            return Response({'error': 'Post id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        post = Post.objects.filter(id=post_id, organization=org).first()
        if not post:
            return Response({'error': 'Post not found.'}, status=status.HTTP_404_NOT_FOUND)
        post.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PostDetailView(views.APIView):
    """GET/PATCH/DELETE /api/posts/<pk>/ including drag-drop reschedule -> updates ScheduledJob."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        org = resolve_user_organization(request.user)
        post = Post.objects.filter(pk=pk, organization=org).first()
        if not post:
            return Response({'error': 'Post not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(PostSerializer(post).data)

    def patch(self, request, pk):
        from apps.scheduling.models import ScheduledJob, ScheduledPost
        from apps.scheduling.services import build_schedule_confirmation, reschedule_schedule_and_jobs
        from apps.scheduling.tasks import execute_scheduled_dispatch

        org = resolve_user_organization(request.user)
        schedule_id = request.data.get('schedule_id')
        post = Post.objects.filter(pk=pk, organization=org).first()
        schedule = None
        if schedule_id:
            schedule = ScheduledPost.objects.filter(pk=schedule_id, organization=org).first()
            if schedule and not post:
                post = schedule.post
        if not post:
            schedule = ScheduledPost.objects.filter(pk=pk, organization=org).first()
            if schedule:
                post = schedule.post
        if not post:
            return Response({'error': 'Post not found.'}, status=status.HTTP_404_NOT_FOUND)

        if schedule is None:
            schedule = post.schedules.order_by('-scheduled_time').first()

        action = request.data.get('action')
        if action == 'share_now' and schedule:
            results = execute_scheduled_dispatch(schedule)
            post.refresh_from_db()
            return Response({**PostSerializer(post).data, 'results': results})

        if action == 'move_to_draft':
            post.status = 'draft'
            post.scheduled_at = None
            post.save(update_fields=['status', 'scheduled_at', 'updated_at'])
            post.targets.update(status='draft', scheduled_at=None)
            ScheduledJob.objects.filter(post=post).update(status='cancelled')
            if schedule:
                schedule.delete()
            return Response({'success': True, 'moved_to_draft': True, 'post_id': post.id})

        if 'title' in request.data and str(request.data['title']).strip():
            post.title = str(request.data['title']).strip()
        if 'caption' in request.data or 'caption_text' in request.data:
            post.caption_text = (request.data.get('caption') or request.data.get('caption_text') or '').strip()
        if 'location' in request.data:
            post.location = (request.data.get('location') or '').strip()
        if 'first_comment' in request.data:
            post.first_comment = (request.data.get('first_comment') or '').strip()[:2200]
        post.save()

        sched_str = request.data.get('scheduled_at') or request.data.get('scheduled_time')
        tz_hint = (request.data.get('timezone') or post.timezone or 'UTC').strip()
        confirmation = None
        if sched_str:
            try:
                if schedule:
                    dt = reschedule_schedule_and_jobs(schedule, sched_str, tz_name=tz_hint)
                    primary_acc = schedule.social_accounts.first()
                else:
                    from dateutil.parser import parse
                    from zoneinfo import ZoneInfo
                    from apps.scheduling.services import resolve_tz
                    dt = parse(str(sched_str))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=resolve_tz(tz_hint)).astimezone(ZoneInfo('UTC'))
                    else:
                        dt = dt.astimezone(ZoneInfo('UTC'))
                    post.scheduled_at = dt
                    post.timezone = tz_hint
                    post.save(update_fields=['scheduled_at', 'timezone', 'updated_at'])
                    post.targets.filter(status__in=['queued', 'draft']).update(scheduled_at=dt)
                    ScheduledJob.objects.filter(post=post, status__in=['queued', 'failed']).update(
                        scheduled_at=dt,
                        timezone=tz_hint,
                        status='queued',
                        next_retry_at=None,
                    )
                    first_target = post.targets.select_related('account').first()
                    primary_acc = first_target.account if first_target else None
                confirmation = build_schedule_confirmation(dt, tz_hint, primary_acc)
            except Exception:
                return Response({'error': 'Invalid scheduled_at datetime.'}, status=status.HTTP_400_BAD_REQUEST)

        post.refresh_from_db()
        resp = PostSerializer(post).data
        resp['scheduled_job_ids'] = list(post.scheduled_jobs.values_list('id', flat=True))
        if confirmation:
            resp['confirmation'] = confirmation
        return Response(resp)

    def delete(self, request, pk):
        org = resolve_user_organization(request.user)
        post = Post.objects.filter(pk=pk, organization=org).first()
        if not post:
            return Response({'error': 'Post not found.'}, status=status.HTTP_404_NOT_FOUND)
        post.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
