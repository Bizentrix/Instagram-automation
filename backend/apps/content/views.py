import os
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.db.models import Q
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.permissions import is_workspace_admin, resolve_user_organization
from apps.accounts.security_utils import parse_bool, storage_file_to_temp_path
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
        max_allowed = int(getattr(settings, 'MEDIA_MAX_VIDEO_BYTES', 100 * 1024 * 1024))
        if len(file_bytes) > max_allowed:
            return Response({'error': 'Uploaded media exceeds server size limit.'}, status=status.HTTP_400_BAD_REQUEST)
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
        _delete_media_blobs(item)
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)



def _delete_media_blobs(item):
    """Delete MediaAsset file, thumbnail, and extracted frame blobs from disk/S3 cleanly."""
    from django.core.files.storage import default_storage
    from urllib.parse import urlparse
    for ffield in (item.file, item.thumbnail):
        if ffield and ffield.name:
            try:
                ffield.delete(save=False)
            except Exception:
                pass
    for furl in (item.frames or []):
        if isinstance(furl, str) and furl:
            rel = urlparse(furl).path.lstrip('/')
            if rel.startswith('media/'):
                rel = rel[len('media/'):]
            if rel.startswith('frames/'):
                try:
                    default_storage.delete(rel)
                except Exception:
                    pass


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
        _delete_media_blobs(item)
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MediaAssetCropView(views.APIView):
    """
    POST /api/media/<id>/crop/ {x, y, w, h, edits?}
    x/y/w/h = the visible part (0-1 of the image) from the photo editor; edits = {filter, brightness,
    contrast, saturation, fade, temperature, vignette}. Makes a new edited copy in the Content Library
    and returns it; the original is kept.
    """
    permission_classes = [permissions.IsAuthenticated]
    MAX_SIDE = 2160

    def post(self, request, pk):
        import io
        from PIL import Image, ImageOps
        org = resolve_user_organization(request.user)
        item = MediaAsset.objects.filter(id=pk, organization=org).first()
        if not item:
            return Response({'error': 'Media asset not found.'}, status=status.HTTP_404_NOT_FOUND)
        if item.file_type != 'image' or not item.file:
            return Response({'error': 'Only photos can be cropped.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            x, y, w, h = (float(request.data.get(k, d)) for k, d in (('x', 0), ('y', 0), ('w', 1), ('h', 1)))
        except (TypeError, ValueError):
            return Response({'error': 'Send x, y, w and h between 0 and 1.'}, status=status.HTTP_400_BAD_REQUEST)
        edits = request.data.get('edits') if isinstance(request.data.get('edits'), dict) else {}
        if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1.0001 and 0 < h <= 1.0001):
            return Response({'error': 'The crop area is outside the photo.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            with item.file.open('rb') as fh:
                img = Image.open(io.BytesIO(fh.read()))
                img = ImageOps.exif_transpose(img).convert('RGB')
        except Exception:  # noqa: BLE001
            return Response({'error': 'Could not open this photo.'}, status=status.HTTP_400_BAD_REQUEST)
        W, H = img.size
        left, top = round(x * W), round(y * H)
        right, bottom = min(W, round((x + w) * W)), min(H, round((y + h) * H))
        if right - left < 50 or bottom - top < 50:
            return Response({'error': 'The crop area is too small.'}, status=status.HTTP_400_BAD_REQUEST)
        out = img.crop((left, top, right, bottom))
        if max(out.size) > self.MAX_SIDE:
            out.thumbnail((self.MAX_SIDE, self.MAX_SIDE), Image.LANCZOS)
        if edits:
            from .photo_edit import apply_edits, draw_overlays, draw_texts
            out = apply_edits(out, edits)

            def _load(media_id):
                asset = MediaAsset.objects.filter(id=media_id, organization=org, file_type='image').first() if str(media_id).isdigit() else None
                if not asset or not asset.file:
                    return None
                try:
                    with asset.file.open('rb') as f:
                        return Image.open(io.BytesIO(f.read()))
                except Exception:  # noqa: BLE001
                    return None
            out = draw_overlays(out, edits.get('overlays') or [], _load)
            out = draw_texts(out, edits.get('texts') or [])
        buf = io.BytesIO()
        out.save(buf, 'JPEG', quality=95, subsampling=0, optimize=True)
        data = buf.getvalue()
        width, height, thumb = process_image_file(data)
        key = uuid.uuid4().hex
        base = os.path.splitext(item.filename or 'photo')[0][:80]
        suffix = 'edit' if edits else 'crop'
        crop = MediaAsset(
            organization=org, uploaded_by=request.user, filename=f'{base}-{suffix}.jpg', file_type='image',
            mime_type='image/jpeg', file_size=len(data), dimensions=f'{width}x{height}', width=width, height=height,
            storage_backend=getattr(settings, 'MEDIA_STORAGE_BACKEND', 'local'),
            tags=list(dict.fromkeys([*(item.tags or []), '#Edited' if edits else '#Cropped'])),
        )
        crop.file.save(f'{key}.jpg', ContentFile(data), save=False)
        if thumb:
            crop.thumbnail.save(f'{key}_thumb.jpg', ContentFile(thumb), save=False)
        crop.save()
        return Response(MediaAssetSerializer(crop).data, status=status.HTTP_201_CREATED)


AUDIO_EXT = {'.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.aac': 'audio/aac', '.wav': 'audio/wav', '.ogg': 'audio/ogg'}


def audio_duration_ms(path: str) -> int:
    """Length of an audio file using ffmpeg (0 if unknown)."""
    import re
    import subprocess
    from .media_processing import resolve_ffmpeg_binary
    ffmpeg = resolve_ffmpeg_binary()
    if not ffmpeg:
        return 0
    try:
        proc = subprocess.run([ffmpeg, '-hide_banner', '-i', path], capture_output=True, text=True, timeout=30)
        m = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', proc.stderr or '')
        if m:
            h, mi, se = int(m.group(1)), int(m.group(2)), float(m.group(3))
            return int((h * 3600 + mi * 60 + se) * 1000)
    except Exception:  # noqa: BLE001
        pass
    return 0


class AudioUploadView(views.APIView):
    """POST /api/media/audio/ (file) - your own music or voice-over for a Reel (trimmed when posting)."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from django.core.files.storage import default_storage
        f = request.FILES.get('file')
        if not f:
            return Response({'error': 'Choose an audio file.'}, status=status.HTTP_400_BAD_REQUEST)
        ext = os.path.splitext(f.name or '')[1].lower()
        if ext not in AUDIO_EXT:
            return Response({'error': 'Use an MP3, M4A, AAC, WAV or OGG file.'}, status=status.HTTP_400_BAD_REQUEST)
        if f.size > 25 * 1024 * 1024:
            return Response({'error': 'Audio files must be smaller than 25 MB.'}, status=status.HTTP_400_BAD_REQUEST)
        key = uuid.uuid4().hex
        name = default_storage.save(f'audio/{key}{ext}', f)
        with storage_file_to_temp_path(name, suffix=ext) as local_audio_path:
            dur = audio_duration_ms(local_audio_path) if local_audio_path else 0
        title = os.path.splitext(os.path.basename(f.name))[0][:120] or 'My audio'
        return Response({
            'id': f'own_{key}', 'kind': 'own', 'title': title, 'artist': 'Your audio',
            'file': name, 'preview_url': default_storage.url(name), 'duration_ms': dur, 'cover': '',
        }, status=status.HTTP_201_CREATED)


INSTAGRAM_AUDIO_HOSTS = ('.fbcdn.net', '.cdninstagram.com', '.facebook.com', '.fbsbx.com', '.instagram.com')


class InstagramSongPartView(views.APIView):
    """POST /api/media/audio/instagram/ {url, title, artist, cover, audio_id}
    Keep a copy of an Instagram song so its exact part (from - to) can be chosen and mixed into the Reel
    (Meta's API can't set where a song starts)."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        import requests
        from urllib.parse import urlparse
        from django.core.files.storage import default_storage
        url = str(request.data.get('url') or '').strip()
        host = (urlparse(url).hostname or '').lower()
        if urlparse(url).scheme != 'https' or not any(host == h.lstrip('.') or host.endswith(h) for h in INSTAGRAM_AUDIO_HOSTS):
            return Response({'error': 'This song has no audio Instagram lets us play.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            resp = requests.get(url, stream=True, timeout=30, allow_redirects=False)
            if resp.status_code != 200:
                return Response({'error': 'Instagram did not send the song. Try again or use another song.'},
                                status=status.HTTP_502_BAD_GATEWAY)
            data, limit = bytearray(), 25 * 1024 * 1024
            for chunk in resp.iter_content(64 * 1024):
                data.extend(chunk)
                if len(data) > limit:
                    return Response({'error': 'This song file is too big.'}, status=status.HTTP_400_BAD_REQUEST)
        except requests.RequestException:
            return Response({'error': 'Could not download the song from Instagram. Check the internet and try again.'},
                            status=status.HTTP_502_BAD_GATEWAY)
        ctype = (resp.headers.get('Content-Type') or '').lower()
        ext = '.mp3' if 'mpeg' in ctype or url.lower().split('?')[0].endswith('.mp3') else '.m4a'
        key = uuid.uuid4().hex
        name = default_storage.save(f'audio/{key}{ext}', ContentFile(bytes(data)))
        with storage_file_to_temp_path(name, suffix=ext) as local_audio_path:
            dur = audio_duration_ms(local_audio_path) if local_audio_path else 0
        if not dur:
            default_storage.delete(name)
            return Response({'error': 'Instagram sent something that is not a playable song.'},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response({
            'id': f'own_{key}', 'kind': 'own', 'source': 'instagram',
            'ig_audio_id': str(request.data.get('audio_id') or '')[:64],
            'title': str(request.data.get('title') or 'Song')[:120], 'artist': str(request.data.get('artist') or '')[:120],
            'cover': str(request.data.get('cover') or '')[:500],
            'file': name, 'preview_url': default_storage.url(name), 'duration_ms': dur,
        }, status=status.HTTP_201_CREATED)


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
            return Response({'error': 'Post not found.'}, status=status.HTTP_404_NOT_FOUND)

        if schedule is None:
            schedule = post.schedules.order_by('-scheduled_time').first()

        action = request.data.get('action')
        if action == 'share_now' and schedule:
            if post.status in ('pending_approval', 'rejected'):
                return Response({'error': 'Approve this post first before sharing now.'}, status=status.HTTP_400_BAD_REQUEST)
            if getattr(org, 'publishing_paused', False):
                return Response({'error': 'Workspace publishing is paused.'}, status=status.HTTP_400_BAD_REQUEST)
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
        if 'caption' in request.data:
            post.caption_text = str(request.data.get('caption') or '').strip()
        elif 'caption_text' in request.data:
            post.caption_text = str(request.data.get('caption_text') or '').strip()
        if 'location' in request.data:
            post.location = (request.data.get('location') or '').strip()
        if 'first_comment' in request.data:
            post.first_comment = (request.data.get('first_comment') or '').strip()[:2200]
        post.save()

        from .approval_service import invalidate_approval_if_changed
        invalidate_approval_if_changed(post, actor=request.user)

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


class PostApprovalQueueView(views.APIView):
    """GET /api/posts/approvals/ - list posts awaiting review, rejected, or locked-approved."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        status_filter = (request.query_params.get('status') or 'pending_approval').strip()
        qs = (
            Post.objects.filter(organization=org)
            .prefetch_related('media_items__media_file', 'targets__account', 'approved_by')
            .order_by('-submitted_for_approval_at', '-updated_at')
        )
        if status_filter == 'all':
            qs = qs.filter(status__in=('pending_approval', 'rejected', 'scheduled', 'published'))
        else:
            qs = qs.filter(status=status_filter)

        pending_count = Post.objects.filter(organization=org, status='pending_approval').count()
        raw_max = getattr(org, 'max_posts_per_day', None)
        raw_qs = getattr(org, 'quiet_hours_start', None)
        raw_qe = getattr(org, 'quiet_hours_end', None)
        return Response({
            'posts': PostSerializer(qs[:60], many=True).data,
            'pending_count': pending_count,
            'safety': {
                'publishing_paused': bool(getattr(org, 'publishing_paused', False)),
                'require_post_approval': bool(getattr(org, 'require_post_approval', False)),
                'max_posts_per_day': int(raw_max) if raw_max is not None else 2,
                'quiet_hours_start': int(raw_qs) if raw_qs is not None else 23,
                'quiet_hours_end': int(raw_qe) if raw_qe is not None else 7,
            },
            'can_approve': is_workspace_admin(request.user),
        })


class PostSubmitApprovalView(views.APIView):
    """POST /api/posts/<pk>/submit-approval/"""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        from .approval_service import submit_post_for_approval
        org = resolve_user_organization(request.user)
        post = Post.objects.filter(pk=pk, organization=org).first()
        if not post:
            return Response({'error': 'Post not found.'}, status=status.HTTP_404_NOT_FOUND)
        submit_post_for_approval(post, actor=request.user, notify_admins=True)
        return Response(PostSerializer(post).data)


class PostApproveView(views.APIView):
    """POST /api/posts/<pk>/approve/ - workspace admin gives explicit in-app OK + SHA-256 lock."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only a workspace admin can approve posts.'}, status=status.HTTP_403_FORBIDDEN)
        from .approval_service import approve_post
        org = resolve_user_organization(request.user)
        post = Post.objects.filter(pk=pk, organization=org).first()
        if not post:
            return Response({'error': 'Post not found.'}, status=status.HTTP_404_NOT_FOUND)
        dispatch_now = parse_bool(request.data.get('dispatch_now'), default=False)
        if dispatch_now and getattr(org, 'publishing_paused', False):
            return Response({'error': 'Workspace publishing is paused. Unpause before dispatching now.'},
                            status=status.HTTP_400_BAD_REQUEST)
        res = approve_post(post, request.user, dispatch_now=dispatch_now)
        return Response({**PostSerializer(res['post']).data, 'results': res['results']})


class PostRejectView(views.APIView):
    """POST /api/posts/<pk>/reject/ - workspace admin sends post back with reason."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only a workspace admin can reject posts.'}, status=status.HTTP_403_FORBIDDEN)
        from .approval_service import reject_post
        org = resolve_user_organization(request.user)
        post = Post.objects.filter(pk=pk, organization=org).first()
        if not post:
            return Response({'error': 'Post not found.'}, status=status.HTTP_404_NOT_FOUND)
        reason = str(request.data.get('reason') or '').strip()
        reject_post(post, request.user, reason=reason)
        return Response(PostSerializer(post).data)
