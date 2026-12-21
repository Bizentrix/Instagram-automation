import sys
import threading

from django.conf import settings
from django.db import close_old_connections
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.models import BrandVoiceSettings
from apps.accounts.permissions import is_workspace_admin, resolve_user_organization
from apps.accounts.security_utils import parse_bool
from apps.accounts.scoping import current_scope
from apps.content.approval_service import submit_post_for_approval
from apps.content.models import MediaAsset
from apps.scheduling.services import create_post_and_dispatch

from .learning_service import run_weekly_learning_loop
from .models import (
    ContentLesson,
    ContentPipelineItem,
    CreatorAvatar,
    ProviderCredential,
    TrendTopic,
    VideoRenderJob,
    VideoSeries,
    WeeklyPerformanceSnapshot,
)
from .provider_pool import (
    add_provider_credential,
    get_pool_summary,
    refresh_credential_status,
)
from .reel_generator import AVAILABLE_VOICES, generate_60s_reel_job
from .script_service import generate_reel_script
from .serializers import (
    ContentLessonSerializer,
    ContentPipelineItemSerializer,
    CreatorAvatarSerializer,
    TrendTopicSerializer,
    VideoRenderJobSerializer,
    VideoSeriesSerializer,
    WeeklyPerformanceSnapshotSerializer,
)
from .trend_service import _is_valid_http_url, refresh_trends_for_org
from .video_pipeline import run_edit_pipeline, run_video_qc


def _run_inline() -> bool:
    return bool(getattr(settings, 'AI_IMAGE_INLINE', False) or ('test' in sys.argv))


class TrendRadarView(views.APIView):
    """GET: list scored trends. POST: fetch & score fresh trends from Google News, HN & RSS."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        status_f = (request.query_params.get('status') or 'new').strip()
        qs = TrendTopic.objects.filter(organization=org)
        if status_f != 'all':
            qs = qs.filter(status=status_f)
        return Response({'trends': TrendTopicSerializer(qs[:40], many=True).data})

    def post(self, request):
        org = resolve_user_organization(request.user)
        query = str(request.data.get('query') or '').strip()
        try:
            limit = max(3, min(int(request.data.get('limit') or 12), 25))
        except (TypeError, ValueError):
            limit = 12
        created = refresh_trends_for_org(org, query=query, limit=limit)
        qs = TrendTopic.objects.filter(organization=org, status='new')[:40]
        return Response({
            'added_count': len(created),
            'trends': TrendTopicSerializer(qs, many=True).data,
        })


class TrendTopicActionView(views.APIView):
    """POST /api/factory/trends/<pk>/<action>/ (promote | dismiss)."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk, action):
        org = resolve_user_organization(request.user)
        topic = TrendTopic.objects.filter(pk=pk, organization=org).first()
        if not topic:
            return Response({'error': 'Trend topic not found.'}, status=status.HTTP_404_NOT_FOUND)

        if action == 'dismiss':
            topic.status = 'dismissed'
            topic.save(update_fields=['status'])
            return Response({'status': 'dismissed', 'id': topic.id})

        if action == 'promote':
            if not _is_valid_http_url(topic.source_url):
                return Response({'error': 'Cannot promote a topic without a verified source link.'},
                                status=status.HTTP_400_BAD_REQUEST)
            topic.status = 'promoted'
            topic.save(update_fields=['status'])
            item = ContentPipelineItem.objects.create(
                organization=org,
                created_by=request.user,
                topic=topic,
                title=topic.title[:255],
                source_url=topic.source_url,
                target_format=(request.data.get('target_format') or 'reel'),
                status='idea',
            )
            return Response(ContentPipelineItemSerializer(item, context={'request': request}).data,
                            status=status.HTTP_201_CREATED)

        return Response({'error': 'Unknown action.'}, status=status.HTTP_400_BAD_REQUEST)


class PipelineItemListView(views.APIView):
    """GET / POST /api/factory/items/"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        qs = (
            ContentPipelineItem.objects.filter(organization=org)
            .select_related('raw_media', 'edited_media', 'linked_post', 'topic')
            .order_by('-updated_at')
        )
        status_f = (request.query_params.get('status') or '').strip()
        if status_f and status_f != 'all':
            qs = qs.filter(status=status_f)
        return Response({'items': ContentPipelineItemSerializer(qs[:100], many=True, context={'request': request}).data})

    def post(self, request):
        org = resolve_user_organization(request.user)
        d = request.data
        title = str(d.get('title') or '').strip()
        if not title:
            return Response({'error': 'Title is required.'}, status=status.HTTP_400_BAD_REQUEST)
        source_url = str(d.get('source_url') or '').strip()
        if source_url and not _is_valid_http_url(source_url):
            return Response({'error': 'Source URL must be a valid http(s):// link.'},
                            status=status.HTTP_400_BAD_REQUEST)
        fmt = (d.get('target_format') or 'reel').strip().lower()
        if fmt not in ('reel', 'feed', 'carousel'):
            fmt = 'reel'
        item = ContentPipelineItem.objects.create(
            organization=org,
            created_by=request.user,
            title=title[:255],
            source_url=source_url[:1000],
            target_format=fmt,
            caption=str(d.get('caption') or ''),
            body_script=str(d.get('body_script') or ''),
            status='idea',
            target_account_ids=[int(x) for x in (d.get('target_account_ids') or []) if str(x).isdigit()],
        )
        return Response(ContentPipelineItemSerializer(item, context={'request': request}).data,
                        status=status.HTTP_201_CREATED)


class PipelineItemDetailView(views.APIView):
    """GET / PATCH / DELETE /api/factory/items/<pk>/"""
    permission_classes = [permissions.IsAuthenticated]

    def _get(self, request, pk):
        org = resolve_user_organization(request.user)
        return ContentPipelineItem.objects.filter(pk=pk, organization=org).first()

    def get(self, request, pk):
        item = self._get(request, pk)
        if not item:
            return Response({'error': 'Pipeline item not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(ContentPipelineItemSerializer(item, context={'request': request}).data)

    def patch(self, request, pk):
        item = self._get(request, pk)
        if not item:
            return Response({'error': 'Pipeline item not found.'}, status=status.HTTP_404_NOT_FOUND)
        d = request.data
        if 'source_url' in d:
            s_url = str(d.get('source_url') or '').strip()
            if s_url and not _is_valid_http_url(s_url):
                return Response({'error': 'Source URL must be a valid http(s):// link.'},
                                status=status.HTTP_400_BAD_REQUEST)
            item.source_url = s_url[:1000]
        if 'target_format' in d:
            fmt = str(d.get('target_format') or 'reel').strip().lower()
            item.target_format = fmt if fmt in ('reel', 'feed', 'carousel') else item.target_format
        if 'status' in d:
            allowed_st = dict(ContentPipelineItem.STATUS_CHOICES)
            st = str(d.get('status') or '').strip()
            if st not in allowed_st:
                return Response({'error': 'Invalid pipeline status.'}, status=status.HTTP_400_BAD_REQUEST)
            item.status = st
        if 'background_audio_path' in d:
            bg, bg_err = _validate_background_audio_path(item.organization, d.get('background_audio_path'))
            if bg_err:
                return Response({'error': bg_err}, status=status.HTTP_400_BAD_REQUEST)
            item.background_audio_path = bg
        for field in ('title', 'body_script', 'caption'):
            if field in d:
                setattr(item, field, d[field])
        for jfield in ('hooks', 'visual_cues', 'fact_checks', 'edit_options'):
            if jfield in d:
                setattr(item, jfield, d[jfield])
        if 'target_account_ids' in d:
            raw_ids = [int(x) for x in (d.get('target_account_ids') or []) if str(x).isdigit()]
            if current_scope() is not None and set(raw_ids) - current_scope().account_ids:
                return Response({'error': 'You can only target accounts assigned to you.'}, status=status.HTTP_403_FORBIDDEN)
            item.target_account_ids = raw_ids
        if 'selected_hook_index' in d:
            item.selected_hook_index = int(d.get('selected_hook_index') or 0)
        if 'raw_media_id' in d:
            mid = d.get('raw_media_id')
            asset = MediaAsset.objects.filter(pk=mid, organization=item.organization).first() if mid else None
            item.raw_media = asset
            if asset and item.status in ('idea', 'script'):
                item.status = 'footage'
        item.save()
        return Response(ContentPipelineItemSerializer(item, context={'request': request}).data)

    def delete(self, request, pk):
        item = self._get(request, pk)
        if not item:
            return Response({'error': 'Pipeline item not found.'}, status=status.HTTP_404_NOT_FOUND)
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PipelineGenerateScriptView(views.APIView):
    """POST /api/factory/items/<pk>/generate-script/ (Room 1b)"""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        item = ContentPipelineItem.objects.select_related('topic').filter(pk=pk, organization=org).first()
        if not item:
            return Response({'error': 'Pipeline item not found.'}, status=status.HTTP_404_NOT_FOUND)
        summary = str(request.data.get('summary') or (item.topic.summary if item.topic else '') or '')
        out = generate_reel_script(
            org,
            title=item.title,
            summary=summary,
            source_url=item.source_url,
            target_format=item.target_format,
        )
        item.hooks = out['hooks']
        item.visual_cues = out['visual_cues']
        item.body_script = out['body_script']
        item.caption = out['caption']
        item.fact_checks = out['fact_checks']
        item.lessons_applied = out['lessons_applied']
        if item.status == 'idea':
            item.status = 'script'
        item.save()
        return Response(ContentPipelineItemSerializer(item, context={'request': request}).data)


def _execute_edit_job(item_id: int, user_id: int | None):
    from django.contrib.auth.models import User
    close_old_connections()
    try:
        item = ContentPipelineItem.objects.select_related('organization', 'raw_media', 'created_by').get(pk=item_id)
        user = User.objects.filter(pk=user_id).first() if user_id else None
        item.edit_job_status = 'processing'
        item.edit_job_error = ''
        item.save(update_fields=['edit_job_status', 'edit_job_error'])
        edited = run_edit_pipeline(item, user=user)
        item.edited_media = edited
        item.edit_job_status = 'completed'
        item.status = 'edited'
        item.save(update_fields=['edited_media', 'edit_job_status', 'status', 'updated_at'])
    except Exception as exc:  # noqa: BLE001
        ContentPipelineItem.objects.filter(pk=item_id).update(
            edit_job_status='failed',
            edit_job_error=str(exc)[:1000],
        )
    finally:
        close_old_connections()


class PipelineEditVideoView(views.APIView):
    """POST /api/factory/items/<pk>/edit/ (Rooms 3 & 4 FFmpeg Edit Bay + Sound Booth)"""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        item = ContentPipelineItem.objects.filter(pk=pk, organization=org).first()
        if not item:
            return Response({'error': 'Pipeline item not found.'}, status=status.HTTP_404_NOT_FOUND)
        if not item.raw_media_id:
            return Response({'error': 'Select RAW footage from Google Photos or upload a clip first.'},
                            status=status.HTTP_400_BAD_REQUEST)

        if isinstance(request.data.get('edit_options'), dict):
            item.edit_options = {**(item.edit_options or {}), **request.data['edit_options']}
        if 'background_audio_path' in request.data:
            bg, bg_err = _validate_background_audio_path(org, request.data.get('background_audio_path'))
            if bg_err:
                return Response({'error': bg_err}, status=status.HTTP_400_BAD_REQUEST)
            item.background_audio_path = bg
        item.edit_job_status = 'queued'
        item.edit_job_error = ''
        item.save(update_fields=['edit_options', 'background_audio_path', 'edit_job_status', 'edit_job_error', 'updated_at'])

        if _run_inline():
            _execute_edit_job(item.id, request.user.id)
            item.refresh_from_db()
            return Response(ContentPipelineItemSerializer(item, context={'request': request}).data)

        threading.Thread(target=_execute_edit_job, args=(item.id, request.user.id), daemon=True).start()
        return Response(ContentPipelineItemSerializer(item, context={'request': request}).data,
                        status=status.HTTP_202_ACCEPTED)


class PipelineQCView(views.APIView):
    """POST /api/factory/items/<pk>/qc/ (Room 3 Look + Listen + Transcript Audit)"""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        item = ContentPipelineItem.objects.select_related('raw_media', 'edited_media').filter(pk=pk, organization=org).first()
        if not item:
            return Response({'error': 'Pipeline item not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            qc_status, report = run_video_qc(item)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        item.qc_status = qc_status
        item.qc_report = report
        if qc_status in ('passed', 'warnings') and item.status in ('footage', 'edited'):
            item.status = 'qc_ready'
        item.save(update_fields=['qc_status', 'qc_report', 'status', 'updated_at'])
        return Response(ContentPipelineItemSerializer(item, context={'request': request}).data)


class PipelineSubmitApprovalView(views.APIView):
    """POST /api/factory/items/<pk>/submit-approval/ (Room 5 -> In-App OK Queue)"""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        item = ContentPipelineItem.objects.select_related('edited_media', 'raw_media', 'linked_post').filter(pk=pk, organization=org).first()
        if not item:
            return Response({'error': 'Pipeline item not found.'}, status=status.HTTP_404_NOT_FOUND)

        media = item.edited_media or item.raw_media
        if not media:
            return Response({'error': 'Attach raw or edited media before submitting for approval.'},
                            status=status.HTTP_400_BAD_REQUEST)

        acct_ids = request.data.get('account_ids') or item.target_account_ids or []
        if not acct_ids:
            return Response({'error': 'Select at least one destination account.'}, status=status.HTTP_400_BAD_REQUEST)

        sched_time = request.data.get('scheduled_time') or (item.scheduled_at.isoformat() if item.scheduled_at else None)
        dispatch_type = request.data.get('dispatch_type') or ('custom' if sched_time else 'queue')
        payload, code = create_post_and_dispatch(org, request.user, {
            'mode': 'schedule',
            'dispatch_type': dispatch_type,
            'scheduled_time': sched_time,
            'submit_for_approval': True,
            'post_id': item.linked_post_id,
            'title': item.title[:255],
            'caption': item.caption or item.body_script or item.title,
            'format_type': 'reel' if media.file_type == 'video' else item.target_format,
            'media_id': media.id,
            'account_ids': acct_ids,
            'timezone': request.data.get('timezone') or org.timezone or 'UTC',
        })
        if code >= 400:
            return Response(payload, status=code)

        item.linked_post_id = payload.get('post_id')
        item.target_account_ids = acct_ids
        item.status = 'pending_approval'
        if sched_time:
            from apps.content.models import Post
            lp = Post.objects.filter(pk=item.linked_post_id).first()
            if lp and lp.scheduled_at:
                item.scheduled_at = lp.scheduled_at
        item.save(update_fields=['linked_post', 'target_account_ids', 'status', 'scheduled_at', 'updated_at'])
        return Response({
            'item': ContentPipelineItemSerializer(item, context={'request': request}).data,
            'post': payload,
        })


class ContentLessonsView(views.APIView):
    """GET / POST /api/factory/lessons/ (Room 7 Lessons Memory)"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        lessons = ContentLesson.objects.filter(organization=org)
        return Response({'lessons': ContentLessonSerializer(lessons, many=True).data})

    def post(self, request):
        org = resolve_user_organization(request.user)
        txt = str(request.data.get('lesson_text') or '').strip()
        if not txt:
            return Response({'error': 'lesson_text is required.'}, status=status.HTTP_400_BAD_REQUEST)
        lesson = ContentLesson.objects.create(
            organization=org,
            lesson_text=txt,
            metric_focus=request.data.get('metric_focus') or 'general',
            evidence_count=int(request.data.get('evidence_count') or 3),
            is_active=parse_bool(request.data.get('is_active', True), default=True),
            source='manual',
        )
        return Response(ContentLessonSerializer(lesson).data, status=status.HTTP_201_CREATED)


class ContentLessonDetailView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, pk):
        org = resolve_user_organization(request.user)
        lesson = ContentLesson.objects.filter(pk=pk, organization=org).first()
        if not lesson:
            return Response({'error': 'Lesson not found.'}, status=status.HTTP_404_NOT_FOUND)
        if 'is_active' in request.data:
            lesson.is_active = parse_bool(request.data['is_active'], default=lesson.is_active)
        if 'lesson_text' in request.data and str(request.data['lesson_text']).strip():
            lesson.lesson_text = str(request.data['lesson_text']).strip()
        lesson.save()
        return Response(ContentLessonSerializer(lesson).data)

    def delete(self, request, pk):
        org = resolve_user_organization(request.user)
        lesson = ContentLesson.objects.filter(pk=pk, organization=org).first()
        if not lesson:
            return Response({'error': 'Lesson not found.'}, status=status.HTTP_404_NOT_FOUND)
        lesson.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class WeeklyLearningLoopView(views.APIView):
    """GET: live preview + saved snapshots. POST: compute & save Weekly Report + extract 1 lesson."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        live = run_weekly_learning_loop(org, persist=False)
        snapshots = WeeklyPerformanceSnapshot.objects.filter(organization=org)[:8]
        return Response({
            'live': live,
            'snapshots': WeeklyPerformanceSnapshotSerializer(snapshots, many=True).data,
            'lessons': ContentLessonSerializer(ContentLesson.objects.filter(organization=org), many=True).data,
        })

    def post(self, request):
        org = resolve_user_organization(request.user)
        live = run_weekly_learning_loop(org, persist=True)
        snapshots = WeeklyPerformanceSnapshot.objects.filter(organization=org)[:8]
        return Response({
            'live': live,
            'snapshots': WeeklyPerformanceSnapshotSerializer(snapshots, many=True).data,
            'lessons': ContentLessonSerializer(ContentLesson.objects.filter(organization=org), many=True).data,
        })


class VoiceSampleScriptsView(views.APIView):
    """GET/PUT /api/factory/voice-samples/ - store 2-3 user scripts for Room 1b voice cloning."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        voice, _ = BrandVoiceSettings.objects.get_or_create(organization=org)
        return Response({
            'sample_scripts': voice.sample_scripts or [],
            'tone': voice.tone,
            'target_audience': voice.target_audience,
            'cta_style': voice.cta_style,
            'can_edit': is_workspace_admin(request.user),
        })

    def put(self, request):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only a workspace admin can change workspace voice samples.'},
                            status=status.HTTP_403_FORBIDDEN)
        org = resolve_user_organization(request.user)
        voice, _ = BrandVoiceSettings.objects.get_or_create(organization=org)
        scripts = [str(s).strip() for s in (request.data.get('sample_scripts') or []) if str(s).strip()][:5]
        voice.sample_scripts = scripts
        if 'tone' in request.data and str(request.data['tone']).strip():
            voice.tone = str(request.data['tone']).strip()[:100]
        if 'target_audience' in request.data:
            voice.target_audience = str(request.data.get('target_audience') or '').strip()[:255]
        if 'cta_style' in request.data:
            voice.cta_style = str(request.data.get('cta_style') or '').strip()[:150]
        voice.save()
        return Response({
            'sample_scripts': voice.sample_scripts,
            'tone': voice.tone,
            'target_audience': voice.target_audience,
            'cta_style': voice.cta_style,
        })


class VideoProvidersView(views.APIView):
    """GET/PUT /api/factory/providers/ - check/configure Hugging Face & Pexels keys + voices."""
    permission_classes = [permissions.IsAuthenticated]

    def _payload(self, org, user, *, check_remote: bool = False):
        pool_data = get_pool_summary(org, refresh_stale=check_remote)
        hf_active = bool(org.get_hf_token()) or any(
            a.get('provider') == 'huggingface' and a.get('is_active') and a.get('status') != 'invalid'
            for a in pool_data['accounts']
        )
        px_active = bool(org.get_pexels_api_key()) or any(
            a.get('provider') == 'pexels' and a.get('is_active') and a.get('status') != 'invalid'
            for a in pool_data['accounts']
        )
        el_active = any(
            a.get('provider') == 'elevenlabs' and a.get('is_active') and a.get('status') == 'active'
            for a in pool_data['accounts']
        )
        claude_active = any(
            a.get('provider') == 'anthropic' and a.get('is_active') and a.get('status') == 'active'
            for a in pool_data['accounts']
        )
        gemini_active = any(
            a.get('provider') == 'gemini' and a.get('is_active') and a.get('status') == 'active'
            for a in pool_data['accounts']
        )
        fal_active = any(
            a.get('provider') == 'fal_ai' and a.get('is_active') and a.get('status') == 'active'
            for a in pool_data['accounts']
        )
        rep_active = any(
            a.get('provider') == 'replicate' and a.get('is_active') and a.get('status') == 'active'
            for a in pool_data['accounts']
        )
        return {
            'hf_configured': hf_active,
            'pexels_configured': px_active,
            'claude_configured': claude_active,
            'gemini_configured': gemini_active,
            'elevenlabs_configured': el_active,
            'fal_configured': fal_active,
            'replicate_configured': rep_active,
            'can_edit': is_workspace_admin(user),
            'pool': pool_data,
            'voices': AVAILABLE_VOICES,
            'providers': [
                {'id': 'auto', 'label': 'Auto Best Stack (Gemini Veo + ElevenLabs + fal.ai + Replicate + Wan 2.2 + Pexels HD)'},
                {'id': 'gemini_veo', 'label': 'Google Gemini Veo AI Video + Imagen (Uses Connected Gemini Keys)'},
                {'id': 'fal_ai', 'label': 'fal.ai Cloud GPU Video (Wan 2.2 / Kling / LTX-Video API)'},
                {'id': 'replicate', 'label': 'Replicate AI Video (Wan 2.2 Fast / Minimax Hailuo API)'},
                {'id': 'pollinations_flux', 'label': 'Credit-Saver AI Video + Keyframes (Pollinations Sana + ZeroGPU Video Fleet)'},
                {'id': 'ai_horde', 'label': 'AI Horde Community GPUs + Multi-Model Video Animation'},
                {'id': 'wikimedia', 'label': 'Wikimedia Commons Open CC Video + Motion (Zero Credits)'},
                {'id': 'huggingface', 'label': 'Hugging Face Multi-Account Video Fleet (Wan 2.2 / Hunyuan 1.5 / CogVideoX / LTX)'},
                {'id': 'pexels', 'label': 'Pexels & Pixabay HD Vertical Stock B-Roll'},
                {'id': 'motion_ai', 'label': 'Cinema Gradient + Voice + Clean Subtitles (Instant)'},
            ],
            'styles': [
                {'id': 'talking_avatar', 'label': '★ Realistic Talking Twin Avatar (Camera Face + Voice Lip-Sync)'},
                {'id': 'hybrid_director', 'label': '★ Hybrid Montage Director (Your Photos + Raw Clips + Dark UI)'},
                {'id': 'dark_ui_avatar', 'label': 'Dark Tech UI + 2D Avatar Explainer (IG Viral Style)'},
                {'id': 'pixar_story', 'label': '3D Pixar Storytelling (Sample-Abaa)'},
                {'id': 'cinematic_doc', 'label': '35mm IMAX Cinematic Documentary'},
                {'id': 'anime_studio', 'label': 'Makoto Shinkai / Ghibli Anime Cinema'},
                {'id': 'tech_modern', 'label': 'Futuristic Tech & AI Documentary'},
            ],
        }

    def get(self, request):
        org = resolve_user_organization(request.user)
        check_remote = parse_bool(request.query_params.get('refresh'), default=False)
        return Response(self._payload(org, request.user, check_remote=check_remote))

    def put(self, request):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only a workspace admin can save provider keys.'},
                            status=status.HTTP_403_FORBIDDEN)
        org = resolve_user_organization(request.user)
        d = request.data
        updated = []
        if 'hf_token' in d:
            tok = (d.get('hf_token') or '').strip()
            if tok:
                add_provider_credential(org, provider='huggingface', raw_token=tok, label=str(d.get('hf_label') or '').strip())
            org.set_hf_token(tok)
            updated.append('hf_token')
        if 'pexels_api_key' in d:
            pkey = (d.get('pexels_api_key') or '').strip()
            if pkey:
                add_provider_credential(org, provider='pexels', raw_token=pkey, label=str(d.get('pexels_label') or '').strip())
            org.set_pexels_api_key(pkey)
            updated.append('pexels_api_key')
        if updated:
            org.save(update_fields=updated + ['updated_at'])
        return Response(self._payload(org, request.user))


class ProviderAccountsView(views.APIView):
    """GET / POST /api/factory/providers/accounts/ -> list or connect multiple HF/Pexels accounts with credit & quota info."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        # Live re-checks call every provider with the stored keys: admins only.
        refresh = parse_bool(request.query_params.get('refresh'), default=False) and is_workspace_admin(request.user)
        return Response(get_pool_summary(org, refresh_stale=refresh))

    def post(self, request):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only a workspace admin can connect provider accounts.'},
                            status=status.HTTP_403_FORBIDDEN)
        org = resolve_user_organization(request.user)
        provider = (request.data.get('provider') or 'huggingface').strip().lower()
        from .provider_pool import PROVIDER_VERIFIER_URLS
        if provider not in PROVIDER_VERIFIER_URLS:
            return Response({'error': 'Unsupported provider type.'}, status=status.HTTP_400_BAD_REQUEST)
        token = str(request.data.get('token') or request.data.get('api_key') or '').strip()
        label = str(request.data.get('label') or '').strip()
        if not token:
            return Response({'error': 'Paste a valid token or API key.'}, status=status.HTTP_400_BAD_REQUEST)
        cred, created = add_provider_credential(org, provider=provider, raw_token=token, label=label, verify=True)
        pool = get_pool_summary(org, refresh_stale=False)
        return Response(
            {
                'created': created,
                'account_id': cred.id,
                'status': cred.status,
                'account_username': cred.account_username,
                'plan_tier': cred.plan_tier,
                'last_error': cred.last_error,
                'pool': pool,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ProviderAccountDetailView(views.APIView):
    """PATCH / DELETE /api/factory/providers/accounts/<pk>/ -> toggle, reactivate, rename, or remove an account."""
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, pk):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only a workspace admin can modify provider accounts.'},
                            status=status.HTTP_403_FORBIDDEN)
        org = resolve_user_organization(request.user)
        cred = ProviderCredential.objects.filter(pk=pk, organization=org).first()
        if not cred:
            return Response({'error': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        if 'is_active' in request.data:
            cred.is_active = parse_bool(request.data['is_active'], default=True)
        if 'label' in request.data and str(request.data['label']).strip():
            cred.label = str(request.data['label']).strip()[:120]
        if parse_bool(request.data.get('reset_cooldown'), default=False):
            cred.status = 'active'
            cred.cooldown_until = None
            cred.last_error = ''
        cred.save()
        return Response({'pool': get_pool_summary(org, refresh_stale=False)})

    def delete(self, request, pk):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only a workspace admin can remove provider accounts.'},
                            status=status.HTTP_403_FORBIDDEN)
        org = resolve_user_organization(request.user)
        cred = ProviderCredential.objects.filter(pk=pk, organization=org).first()
        if not cred:
            return Response({'error': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        deleted_raw = cred.get_token()
        provider = cred.provider
        cred.delete()
        # Update legacy org field if deleted token matched legacy token
        if provider == 'huggingface' and deleted_raw and org.get_hf_token() == deleted_raw:
            next_c = ProviderCredential.objects.filter(organization=org, provider='huggingface', is_active=True).first()
            org.set_hf_token(next_c.get_token() if next_c else '')
            org.save(update_fields=['hf_token', 'updated_at'])
        elif provider == 'pexels' and deleted_raw and org.get_pexels_api_key() == deleted_raw:
            next_p = ProviderCredential.objects.filter(organization=org, provider='pexels', is_active=True).first()
            org.set_pexels_api_key(next_p.get_token() if next_p else '')
            org.save(update_fields=['pexels_api_key', 'updated_at'])
        return Response({'pool': get_pool_summary(org, refresh_stale=False)})


class ProviderAccountRefreshView(views.APIView):
    """POST /api/factory/providers/accounts/<pk>/refresh/ -> live check HF account credits & plan."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only workspace admins can refresh provider accounts.'},
                            status=status.HTTP_403_FORBIDDEN)
        org = resolve_user_organization(request.user)
        if pk == 0:
            for c in ProviderCredential.objects.filter(organization=org):
                refresh_credential_status(c, save=True)
        else:
            cred = ProviderCredential.objects.filter(pk=pk, organization=org).first()
            if not cred:
                return Response({'error': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
            refresh_credential_status(cred, save=True)
        return Response({'pool': get_pool_summary(org, refresh_stale=False)})


class VideoSeriesListCreateView(views.APIView):
    """GET / POST /api/factory/series/ -> manage episodic Reel series with character & plot continuity."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        series_qs = VideoSeries.objects.filter(organization=org).prefetch_related('episodes')
        return Response({'series': VideoSeriesSerializer(series_qs, many=True).data})

    def post(self, request):
        org = resolve_user_organization(request.user)
        title = str(request.data.get('title') or '').strip()
        if not title:
            return Response({'error': 'Series title is required.'}, status=status.HTTP_400_BAD_REQUEST)
        series = VideoSeries.objects.create(
            organization=org,
            created_by=request.user,
            title=title[:200],
            premise=str(request.data.get('premise') or '').strip()[:1000],
            style=(request.data.get('style') or 'pixar_story').strip()[:32],
            character_sheet=str(request.data.get('character_sheet') or '').strip()[:1000],
        )
        return Response(VideoSeriesSerializer(series).data, status=status.HTTP_201_CREATED)


class VideoSeriesDetailView(views.APIView):
    """GET / PATCH / DELETE /api/factory/series/<pk>/"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        org = resolve_user_organization(request.user)
        series = VideoSeries.objects.filter(pk=pk, organization=org).first()
        if not series:
            return Response({'error': 'Series not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(VideoSeriesSerializer(series).data)

    def patch(self, request, pk):
        org = resolve_user_organization(request.user)
        series = VideoSeries.objects.filter(pk=pk, organization=org).first()
        if not series:
            return Response({'error': 'Series not found.'}, status=status.HTTP_404_NOT_FOUND)
        for fld in ('title', 'premise', 'style', 'character_sheet', 'last_cliffhanger'):
            if fld in request.data:
                setattr(series, fld, str(request.data[fld] or '').strip())
        series.save()
        return Response(VideoSeriesSerializer(series).data)

    def delete(self, request, pk):
        org = resolve_user_organization(request.user)
        series = VideoSeries.objects.filter(pk=pk, organization=org).first()
        if not series:
            return Response({'error': 'Series not found.'}, status=status.HTTP_404_NOT_FOUND)
        series.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


_AUDIO_KEY_RE = None


def _validate_background_audio_path(org, raw) -> tuple[str, str]:
    """Return (clean_path, error). Only this workspace's files are allowed:
    content_library/ files must be one of its MediaAssets; audio/ files must be an
    unguessable upload key (audio/<32 hex>.<ext>) as issued by the audio upload API."""
    import re
    global _AUDIO_KEY_RE
    bg = str(raw or '').strip()
    if not bg:
        return '', ''
    if '..' in bg or '\\' in bg or bg.startswith('/'):
        return '', 'Invalid background audio path.'
    if bg.startswith('content_library/'):
        if not MediaAsset.objects.filter(organization=org, file=bg).exists():
            return '', 'That audio file is not in your workspace library.'
        return bg[:500], ''
    if bg.startswith('audio/'):
        _AUDIO_KEY_RE = _AUDIO_KEY_RE or re.compile(r'^audio/[0-9a-f]{32}(?:_[A-Za-z0-9]{7})?\.(mp3|m4a|aac|wav|ogg)$')
        if not _AUDIO_KEY_RE.match(bg):
            return '', 'Invalid background audio path.'
        return bg[:500], ''
    return '', 'Invalid background audio path.'


ACTIVE_RENDER_STATUSES = ('queued', 'scripting', 'voicing', 'rendering_scenes', 'assembling')
RENDER_HEARTBEAT_SECONDS = 60
# A render whose heartbeat stopped this long ago belongs to a process that died.
RENDER_STALE_AFTER_MINUTES = 10


def _render_heartbeat(job_id: int, stop: threading.Event):
    """Touch updated_at while a render runs, so the stale-render reaper only reaps dead ones."""
    from django.utils import timezone
    while not stop.wait(RENDER_HEARTBEAT_SECONDS):
        try:
            VideoRenderJob.objects.filter(pk=job_id, status__in=ACTIVE_RENDER_STATUSES).update(
                updated_at=timezone.now())
        except Exception:  # noqa: BLE001
            pass
        finally:
            close_old_connections()


def _execute_video_render_job(job_id: int):
    close_old_connections()
    stop = threading.Event()
    beat = threading.Thread(target=_render_heartbeat, args=(job_id, stop), daemon=True)
    beat.start()
    try:
        job = VideoRenderJob.objects.select_related('organization', 'created_by', 'pipeline_item').get(pk=job_id)
        generate_60s_reel_job(job)
    except Exception as exc:  # noqa: BLE001
        VideoRenderJob.objects.filter(pk=job_id).update(
            status='failed',
            error=str(exc)[:1000],
            step_label='Render failed',
        )
    finally:
        stop.set()
        close_old_connections()


class ProVideoListCreateView(views.APIView):
    """GET / POST /api/factory/videos/ -> list or launch a 60s narrated + captioned Reel render."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from datetime import timedelta
        from django.utils import timezone
        org = resolve_user_organization(request.user)
        VideoRenderJob.objects.filter(
            organization=org,
            status__in=ACTIVE_RENDER_STATUSES,
            updated_at__lt=timezone.now() - timedelta(minutes=RENDER_STALE_AFTER_MINUTES),
        ).update(status='failed', error='Render interrupted by server restart. Please retry.', step_label='Render interrupted')
        jobs = VideoRenderJob.objects.filter(organization=org).select_related('output_media')[:20]
        return Response({'jobs': VideoRenderJobSerializer(jobs, many=True, context={'request': request}).data})

    def post(self, request):
        org = resolve_user_organization(request.user)
        d = request.data
        topic = str(d.get('topic') or d.get('topic_prompt') or '').strip()
        pipeline_item = None
        pid = d.get('pipeline_item_id')
        if pid:
            pipeline_item = ContentPipelineItem.objects.filter(pk=pid, organization=org).first()
            if pipeline_item and not topic:
                topic = pipeline_item.title
        if not topic:
            return Response({'error': 'Enter a topic or prompt for your 60-second Reel.'},
                            status=status.HTTP_400_BAD_REQUEST)

        from datetime import timedelta
        from django.utils import timezone
        max_renders = int(getattr(settings, 'FACTORY_MAX_CONCURRENT_RENDERS', 2) or 2)
        running = VideoRenderJob.objects.filter(
            organization=org,
            status__in=ACTIVE_RENDER_STATUSES,
            updated_at__gte=timezone.now() - timedelta(minutes=RENDER_STALE_AFTER_MINUTES),
        ).count()
        if running >= max_renders:
            return Response({'error': f'{running} Reel(s) are already rendering. Wait for one to finish '
                                      f'(limit {max_renders} at a time per workspace).'},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)

        provider = (d.get('provider') or 'auto').strip()
        if provider not in ('auto', 'gemini_veo', 'fal_ai', 'replicate', 'huggingface', 'pollinations_flux', 'ai_horde', 'wikimedia', 'pexels', 'motion_ai'):
            provider = 'auto'
        style = (d.get('style') or 'pixar_story').strip()
        if style not in ('talking_avatar', 'hybrid_director', 'pixar_story', 'cinematic_doc', 'anime_studio', 'tech_modern', 'dark_ui_avatar'):
            style = 'pixar_story'
        voice = (d.get('voice') or 'en-US-AndrewNeural').strip()
        try:
            target_sec = max(30, min(int(d.get('target_seconds') or 65), 120))
        except (TypeError, ValueError):
            target_sec = 65

        series = None
        ep_num = None
        series_id = d.get('series_id')
        new_series_title = str(d.get('create_series_title') or '').strip()
        if series_id:
            series = VideoSeries.objects.filter(pk=series_id, organization=org).first()
        elif new_series_title:
            series = VideoSeries.objects.create(
                organization=org,
                created_by=request.user,
                title=new_series_title[:200],
                premise=str(d.get('series_premise') or topic)[:1000],
                style=style,
                character_sheet=str(d.get('series_character_sheet') or '').strip()[:1000],
            )
        if series:
            last_ep = series.episodes.order_by('-episode_number').first()
            ep_num = (last_ep.episode_number + 1) if (last_ep and last_ep.episode_number) else (series.episodes.count() + 1)

        avatar = None
        raw_avatar_id = d.get('avatar_id')
        if raw_avatar_id and str(raw_avatar_id).isdigit():
            avatar = CreatorAvatar.objects.filter(pk=int(raw_avatar_id), organization=org).first()
        elif style == 'talking_avatar':
            avatar = CreatorAvatar.objects.filter(organization=org).order_by('-created_at').first()

        raw_refs = [int(x) for x in (d.get('reference_media_ids') or []) if str(x).isdigit()][:10]
        if avatar:
            for extra_id in (avatar.face_image_id, avatar.source_video_id):
                if extra_id and extra_id not in raw_refs:
                    raw_refs.append(extra_id)
        valid_refs = list(MediaAsset.objects.filter(organization=org, pk__in=raw_refs, file_type__in=('image', 'video')).values_list('id', flat=True)) if raw_refs else []
        person_label = str(d.get('person_label') or '').strip()[:120]
        if avatar and not person_label:
            person_label = f"{avatar.name} · {avatar.role_title}"[:120] if avatar.role_title else avatar.name[:120]

        job = VideoRenderJob.objects.create(
            organization=org,
            created_by=request.user,
            pipeline_item=pipeline_item,
            series=series,
            avatar=avatar,
            episode_number=ep_num,
            topic_prompt=topic[:500],
            provider=provider,
            style=style,
            voice=voice[:64],
            target_seconds=target_sec,
            storyboard={'reference_media_ids': valid_refs, 'person_label': person_label} if (valid_refs or person_label) else {},
            status='queued',
            progress_pct=5,
            step_label=(
                f'Queued Episode {ep_num} ({series.title[:40]})...'
                if series
                else 'Queued multi-scene AI Reel render...'
            ),
        )
        if _run_inline():
            _execute_video_render_job(job.id)
            job.refresh_from_db()
            return Response(VideoRenderJobSerializer(job, context={'request': request}).data, status=status.HTTP_201_CREATED)

        threading.Thread(target=_execute_video_render_job, args=(job.id,), daemon=True).start()
        return Response(VideoRenderJobSerializer(job, context={'request': request}).data, status=status.HTTP_202_ACCEPTED)


class ProVideoDetailView(views.APIView):
    """GET /api/factory/videos/<pk>/ -> poll progress & final MP4."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        org = resolve_user_organization(request.user)
        job = VideoRenderJob.objects.filter(pk=pk, organization=org).select_related('output_media').first()
        if not job:
            return Response({'error': 'Render job not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(VideoRenderJobSerializer(job, context={'request': request}).data)


class ClaudeStrategistView(views.APIView):
    """GET / POST /api/factory/strategist/ -> Claude Page Strategist (plan + draft only; never auto-publishes)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from .strategist_service import collect_page_growth_context
        org = resolve_user_organization(request.user)
        raw_acc = request.query_params.get('account_id')
        acc_id = int(raw_acc) if raw_acc and str(raw_acc).isdigit() else None
        ctx = collect_page_growth_context(org, account_id=acc_id)
        return Response({'context': ctx})

    def post(self, request):
        from .strategist_service import create_draft_pipeline_from_concept, generate_claude_page_strategy
        org = resolve_user_organization(request.user)
        action = (request.data.get('action') or 'plan').strip().lower()
        if action == 'draft_to_factory':
            concept = request.data.get('concept') or {}
            acc_ids = request.data.get('account_ids') or []
            if current_scope() is not None and acc_ids:
                invalid_ids = set(int(x) for x in acc_ids if str(x).isdigit()) - current_scope().account_ids
                if invalid_ids:
                    return Response({'error': 'You can only draft for accounts assigned to you.'}, status=status.HTTP_403_FORBIDDEN)
            item = create_draft_pipeline_from_concept(org, request.user, concept, account_ids=acc_ids)
            return Response({'drafted': True, 'item': ContentPipelineItemSerializer(item, context={'request': request}).data}, status=status.HTTP_201_CREATED)

        raw_acc = request.data.get('account_id')
        acc_id = int(raw_acc) if raw_acc and str(raw_acc).isdigit() else None
        strategy = generate_claude_page_strategy(org, account_id=acc_id)
        return Response({'strategy': strategy})


class MediaAutoEditView(views.APIView):
    """POST /api/factory/edit-media/<int:media_id>/ -> Auto-edit any Google Photos or uploaded original video into 9:16 Reels draft."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, media_id):
        org = resolve_user_organization(request.user)
        asset = MediaAsset.objects.filter(pk=media_id, organization=org).first()
        if not asset:
            return Response({'error': 'Media asset not found in your workspace.'}, status=status.HTTP_404_NOT_FOUND)
        if asset.file_type != 'video':
            return Response({'error': 'Select an original video clip to auto-edit.'}, status=status.HTTP_400_BAD_REQUEST)

        opts = request.data.get('edit_options') if isinstance(request.data.get('edit_options'), dict) else {}
        item, _ = ContentPipelineItem.objects.get_or_create(
            organization=org,
            raw_media=asset,
            defaults={
                'created_by': request.user,
                'title': (asset.filename or f'Original Video #{asset.id}')[:255],
                'target_format': 'reel',
                'status': 'footage',
                'edit_options': {
                    'trim_silence': opts.get('trim_silence', True),
                    'noise_clean': opts.get('noise_clean', True),
                    'normalize_audio': opts.get('normalize_audio', True),
                    'fit_reels_9x16': opts.get('fit_reels_9x16', True),
                    'auto_captions': opts.get('auto_captions', True),
                    'use_freesound_music': opts.get('use_freesound_music', True),
                },
            },
        )
        if opts:
            item.edit_options = {**(item.edit_options or {}), **opts}
        item.edit_job_status = 'queued'
        item.edit_job_error = ''
        item.save(update_fields=['edit_options', 'edit_job_status', 'edit_job_error', 'updated_at'])

        if _run_inline():
            _execute_edit_job(item.id, request.user.id)
            item.refresh_from_db()
            return Response({'item': ContentPipelineItemSerializer(item, context={'request': request}).data})

        threading.Thread(target=_execute_edit_job, args=(item.id, request.user.id), daemon=True).start()
        return Response({'item': ContentPipelineItemSerializer(item, context={'request': request}).data}, status=status.HTTP_202_ACCEPTED)


class CreatorAvatarListCreateView(views.APIView):
    """GET/POST /api/factory/avatars/ -> List or build a realistic Face+Voice AI Twin from recorded video/photo."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        qs = CreatorAvatar.objects.filter(organization=org).select_related('source_video', 'face_image')[:25]
        return Response({'avatars': CreatorAvatarSerializer(qs, many=True, context={'request': request}).data})

    def post(self, request):
        from .avatar_twin_service import build_creator_avatar_from_media
        org = resolve_user_organization(request.user)
        name = str(request.data.get('name') or '').strip()[:120]
        role_title = str(request.data.get('role_title') or '').strip()[:120]
        if not name:
            return Response({'error': 'Enter a person name for this AI Twin (e.g. Harsha).'}, status=status.HTTP_400_BAD_REQUEST)

        sv_id = request.data.get('source_video_id')
        fi_id = request.data.get('face_image_id')
        src_vid = MediaAsset.objects.filter(pk=int(sv_id), organization=org, file_type='video').first() if (sv_id and str(sv_id).isdigit()) else None
        face_img = MediaAsset.objects.filter(pk=int(fi_id), organization=org, file_type='image').first() if (fi_id and str(fi_id).isdigit()) else None
        if not src_vid and not face_img:
            return Response(
                {'error': 'Record or select a camera video (or face portrait) to create this Digital Twin.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try_el = parse_bool(request.data.get('try_elevenlabs_clone', True), default=True)
        avatar = build_creator_avatar_from_media(
            org,
            request.user,
            name=name,
            role_title=role_title,
            source_video=src_vid,
            face_image=face_img,
            try_elevenlabs_clone=try_el,
        )
        return Response(
            {'avatar': CreatorAvatarSerializer(avatar, context={'request': request}).data},
            status=status.HTTP_201_CREATED,
        )


class CreatorAvatarDetailView(views.APIView):
    """DELETE /api/factory/avatars/<pk>/ -> Delete a saved Creator AI Twin."""
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, pk):
        org = resolve_user_organization(request.user)
        av = CreatorAvatar.objects.filter(pk=pk, organization=org).first()
        if not av:
            return Response({'error': 'Avatar twin not found.'}, status=status.HTTP_404_NOT_FOUND)
        av.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
