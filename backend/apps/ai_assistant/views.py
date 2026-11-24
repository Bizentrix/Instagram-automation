from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.models import BrandVoiceSettings
from apps.accounts.permissions import resolve_user_organization
from apps.content.models import MediaAsset
from .gemini_service import (
    GeminiConfigError,
    GeminiRateLimitError,
    GeminiServiceError,
    collect_media_parts,
    generate_ai_captions,
    generate_comment_reply,
)
from .insights_service import (
    build_aggregated_analytics_context,
    get_cached_ai_insight,
    get_or_generate_ai_insights,
    resolve_scoped_account,
    serialize_ai_insight,
)
from .models import AIConversation


def _get_brand_voice_dict(org):
    bvs = BrandVoiceSettings.objects.filter(organization=org).first()
    if bvs:
        return {
            'brand_prompt': bvs.brand_prompt or org.brand_voice or '',
            'tone': bvs.tone,
            'target_audience': bvs.target_audience,
            'cta_style': bvs.cta_style,
            'emoji_usage': bvs.emoji_usage,
            'banned_words': bvs.banned_words or [],
            'default_hashtags': bvs.default_hashtags or [],
        }
    return {
        'brand_prompt': org.brand_voice if org else '',
        'tone': 'Viral Hook',
        'target_audience': '',
        'cta_style': '',
        'emoji_usage': 'moderate',
        'banned_words': [],
        'default_hashtags': [],
    }


def _log_ai_problem(kind, exc):
    """Append Gemini failures to backend/ai_debug.log so the real cause can be read later."""
    try:
        from pathlib import Path
        from django.conf import settings as dj_settings
        from django.utils import timezone as dj_tz
        with open(Path(dj_settings.BASE_DIR) / 'ai_debug.log', 'a', encoding='utf-8') as fh:
            fh.write(f"{dj_tz.now():%Y-%m-%d %H:%M:%S} | {kind} | {type(exc).__name__}: {exc}\n")
    except Exception:  # noqa: BLE001
        pass


def _gemini_ready():
    from django.conf import settings as _s
    import os as _os
    return bool((getattr(_s, 'GEMINI_API_KEY', '') or _os.getenv('GEMINI_API_KEY', '')).strip())


class AICaptionView(views.APIView):
    """
    POST /api/ai/caption/ -> sends attached MediaAsset (image or video frames)
    and BrandVoiceSettings to Gemini and returns caption, hashtags, and viral score.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        org = resolve_user_organization(request.user)
        topic = (request.data.get('topic') or request.data.get('prompt') or '').strip()
        tone = (request.data.get('tone') or 'Viral Hook').strip()
        platform = (request.data.get('platform') or 'Instagram Reel').strip()
        media_id = request.data.get('media_id')
        media_url = (request.data.get('media_url') or '').strip()
        direct_file = request.FILES.get('image') or request.FILES.get('file') if hasattr(request, 'FILES') else None

        media_asset = None
        if media_id:
            media_asset = MediaAsset.objects.filter(pk=media_id, organization=org).first()
            if not media_asset:
                return Response({'error': 'Media asset not found for this organization.'}, status=status.HTTP_404_NOT_FOUND)

        media_parts = collect_media_parts(
            media_asset=media_asset,
            media_url=media_url,
            direct_file=direct_file,
        ) or []
        bvs_dict = _get_brand_voice_dict(org)

        if not topic and media_asset is not None:
            # Use the uploaded file name as context so captions relate to the media
            topic = str(getattr(media_asset, 'filename', '') or '').rsplit('.', 1)[0].replace('_', ' ').replace('-', ' ').strip()
            # Ignore camera/download style names (OIP, IMG 2034, download, screenshot...) that say nothing about the content
            import re as _re
            words = [w for w in _re.findall(r'[A-Za-z]{3,}', topic)
                     if w.lower() not in {'oip', 'img', 'dsc', 'dcim', 'pxl', 'image', 'images', 'photo', 'pic', 'download',
                                          'screenshot', 'whatsapp', 'copy', 'final', 'edit', 'video', 'vid', 'mov', 'untitled',
                                          'file', 'jpeg', 'jpg', 'png', 'webp', 'mp4', 'snapchat', 'insta', 'reel', 'reels',
                                          'post', 'posts', 'test', 'sample', 'new', 'media', 'upload', 'story', 'clip',
                                          'instagram', 'facebook', 'camera', 'pexels', 'unsplash', 'stock', 'temp'}]
            topic = ' '.join(words) if words else ''

        if not topic and not media_parts:
            return Response(
                {'error': 'Please provide a topic/prompt or attach a media file for Gemini analysis.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        seed = request.data.get('seed') or request.data.get('iteration')
        gemini_failed = ''
        try:
            variations = generate_ai_captions(
                topic=topic,
                tone=tone,
                platform=platform,
                brand_voice=bvs_dict['brand_prompt'],
                brand_voice_settings=bvs_dict,
                media_parts=media_parts,
                media_kind=(getattr(media_asset, 'file_type', '') or '') if media_asset else '',
                seed=seed,
            )
        except GeminiConfigError as exc:
            return Response(
                {'error': str(exc), 'code': 'ai_unconfigured'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as exc:  # noqa: BLE001 - rate limit, quota, model change, network, bad response...
            # Gemini is busy / out of free quota / changed a model: never leave the person without captions.
            _log_ai_problem('caption', exc)
            from .local_ai import local_captions
            variations = local_captions(
                topic=topic, tone=tone, platform=platform, brand_voice_settings=bvs_dict,
                media_kind=(getattr(media_asset, 'file_type', '') or '') if media_asset else '',
                seed=seed,
            )
            if isinstance(variations, dict):
                variations = variations.get('captions') or variations.get('variations') or []
            gemini_failed = str(exc) or type(exc).__name__

        primary = variations[0]
        AIConversation.objects.create(
            organization=org,
            user=request.user,
            prompt=f"[{tone} | {platform}] {topic or (media_asset.filename if media_asset else 'Media')}",
            response=primary['caption'],
            model_used='gemini-2.5-flash',
        )

        return Response({
            'caption': primary['caption'],
            'hashtags': primary.get('hashtags', []),
            'viral_score': primary.get('viral_score', 88),
            'engagement_score': primary.get('viral_score', 88),
            'variations': variations,
            'media_frames_analyzed': len(media_parts),
            'ai_engine': 'gemini' if (_gemini_ready() and not gemini_failed) else 'builtin',
            'image_understood': bool(media_parts) and _gemini_ready() and not gemini_failed,
            'ai_note': (f'Gemini is unavailable right now, so the built-in AI wrote these. ({gemini_failed[:160]})'
                        if gemini_failed else ''),
            'brand_voice_applied': bool(bvs_dict.get('brand_prompt')),
        }, status=status.HTTP_200_OK)


class AIReplyView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        org = resolve_user_organization(request.user)
        comment_text = (request.data.get('comment') or request.data.get('comment_text') or '').strip()
        if not comment_text:
            return Response({'error': 'Comment text is required.'}, status=status.HTTP_400_BAD_REQUEST)
        bvs_dict = _get_brand_voice_dict(org)
        try:
            reply = generate_comment_reply(comment_text=comment_text, brand_voice=bvs_dict['brand_prompt'])
        except GeminiRateLimitError as exc:
            return Response({'error': str(exc), 'code': 'rate_limited'}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        except GeminiConfigError as exc:
            return Response({'error': str(exc), 'code': 'ai_unconfigured'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except GeminiServiceError as exc:
            return Response({'error': str(exc), 'code': 'ai_error'}, status=status.HTTP_502_BAD_GATEWAY)

        return Response({'reply': reply, 'suggested_reply': reply})


def _parse_bool(val) -> bool:
    if isinstance(val, bool):
        return val
    return str(val or '').strip().lower() in ('1', 'true', 'yes', 'on')


def _pull_fresh_post_stats(org, account_obj=None):
    """Before a fresh AI analysis, fetch the latest likes/reach for published posts
    so posts shared in the last hour are counted (the background job runs hourly)."""
    try:
        from apps.analytics.tasks import sync_post_insights_for_account
        from apps.social_accounts.models import SocialAccount
        accounts = [account_obj] if account_obj else list(
            SocialAccount.objects.filter(organization=org, platform__in=('instagram', 'facebook'))
            .exclude(status__in=('expired', 'disconnected'))[:10]
        )
        for acc in accounts:
            sync_post_insights_for_account(acc)
    except Exception as exc:  # noqa: BLE001 - stale stats are better than no analysis
        _log_ai_problem('insights-refresh', exc)


def _extract_insight_params(request, org):
    src = request.data if request.method == 'POST' and request.data else request.query_params
    qp = request.query_params
    raw_account = src.get('account') if 'account' in src else src.get('account_id')
    if raw_account is None:
        raw_account = qp.get('account') or qp.get('account_id')

    account_obj = resolve_scoped_account(org, raw_account)
    range_key = (src.get('range') or qp.get('range') or '30d').strip()
    start_str = src.get('start') or src.get('date_range_start') or qp.get('start') or qp.get('date_range_start')
    end_str = src.get('end') or src.get('date_range_end') or qp.get('end') or qp.get('date_range_end')
    force_refresh = _parse_bool(src.get('refresh') if 'refresh' in src else src.get('force_refresh')) or _parse_bool(qp.get('refresh'))
    return account_obj, range_key, start_str, end_str, force_refresh


class AIInsightsView(views.APIView):
    """
    GET  /api/ai/insights/ -> returns cached AIInsight for `(organization, account, date_range)` if present.
    POST /api/ai/insights/ -> checks AIInsight cache (unless `refresh: true`), aggregates real PostgreSQL
                              analytics snapshots, sends them to Gemini, saves in AIInsight, and returns structured JSON.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        try:
            account_obj, range_key, start_str, end_str, _ = _extract_insight_params(request, org)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except LookupError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_404_NOT_FOUND)

        start_d, end_d, range_label, _, analytics_snapshot = build_aggregated_analytics_context(
            org,
            account_obj=account_obj,
            range_key=range_key,
            start_str=start_str,
            end_str=end_str,
        )
        cached_row = get_cached_ai_insight(org, account_obj, start_d, end_d)
        if cached_row is not None:
            return Response(
                serialize_ai_insight(
                    cached_row,
                    range_key=range_key,
                    range_label=range_label,
                    cached=True,
                    analytics_snapshot=analytics_snapshot,
                ),
                status=status.HTTP_200_OK,
            )

        return Response({
            'status': 'Pending',
            'has_cached': False,
            'cached': False,
            'account_id': account_obj.id if account_obj else None,
            'account_handle': (
                f"@{account_obj.username.lstrip('@')}"
                if account_obj and account_obj.username
                else 'All Connected Channels'
            ),
            'platform': account_obj.platform if account_obj else 'all',
            'range': range_key,
            'range_label': range_label,
            'date_range_start': start_d.isoformat(),
            'date_range_end': end_d.isoformat(),
            'posts_analyzed': analytics_snapshot.get('posts_analyzed', 0),
            'positive_momentum': [],
            'bottlenecks': [],
            'needs_improvement': [],
            'recommendations': [],
            'content_ideas': [],
            'analytics_snapshot': analytics_snapshot,
        }, status=status.HTTP_200_OK)

    def post(self, request):
        org = resolve_user_organization(request.user)
        try:
            account_obj, range_key, start_str, end_str, force_refresh = _extract_insight_params(request, org)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except LookupError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_404_NOT_FOUND)

        bvs_dict = _get_brand_voice_dict(org)
        if force_refresh:
            _pull_fresh_post_stats(org, account_obj)
        try:
            payload = get_or_generate_ai_insights(
                org,
                request.user,
                account_obj=account_obj,
                range_key=range_key,
                start_str=start_str,
                end_str=end_str,
                force_refresh=force_refresh,
                brand_voice_settings=bvs_dict,
            )
        except GeminiRateLimitError as exc:
            return Response(
                {'error': str(exc), 'code': 'rate_limited', 'retry_after': 30},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        except GeminiConfigError as exc:
            return Response(
                {'error': str(exc), 'code': 'ai_unconfigured'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except GeminiServiceError as exc:
            return Response(
                {'error': str(exc), 'code': 'ai_error'},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(payload, status=status.HTTP_200_OK)


class TopHashtagsView(views.APIView):
    """
    GET /api/ai/hashtags/?account_ids=1,2
    Most frequently used hashtags for the selected accounts: counted from posts published through
    SocialSync and, for connected Instagram accounts, from the account's latest Instagram captions.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        import re
        from collections import Counter
        import requests as _rq
        from apps.content.models import Post
        from apps.social_accounts.models import SocialAccount
        from apps.social_accounts.meta_service import graph_base
        from apps.social_accounts.demo_service import is_demo_account

        org = resolve_user_organization(request.user)
        raw_ids = [x for x in str(request.query_params.get('account_ids') or '').split(',') if x.strip().isdigit()]
        accounts = SocialAccount.objects.filter(organization=org, is_active=True)
        if raw_ids:
            accounts = accounts.filter(id__in=raw_ids)

        tag_re = re.compile(r'#([A-Za-z0-9_À-ɏऀ-෿]{2,40})')
        counts = Counter()
        display = {}

        def add_text(text, weight=1):
            for t in set(tag_re.findall(text or '')):
                key = t.lower()
                counts[key] += weight
                display.setdefault(key, t)

        posts = Post.objects.filter(organization=org)
        if raw_ids:
            posts = posts.filter(targets__account_id__in=raw_ids).distinct()
        for caption, tags in posts.order_by('-created_at').values_list('caption_text', 'tags')[:300]:
            add_text(caption)
            for t in (tags or []):
                add_text(t if str(t).startswith('#') else f'#{t}')

        sources = {'socialsync_posts': posts.count(), 'instagram_captions': 0}
        for acc in accounts.filter(platform='instagram')[:5]:
            if is_demo_account(acc):
                continue
            token = acc.get_access_token() if hasattr(acc, 'get_access_token') else ''
            ig_id = acc.external_id or acc.account_id
            if not token or not ig_id:
                continue
            try:
                data = _rq.get(
                    f"{graph_base(acc)}/{ig_id}/media",
                    params={'fields': 'caption', 'limit': 50, 'access_token': token},
                    timeout=8,
                ).json()
                for row in data.get('data') or []:
                    add_text(row.get('caption'))
                    sources['instagram_captions'] += 1
            except Exception:
                continue

        top = [
            {'tag': f"#{display[k]}", 'count': c}
            for k, c in counts.most_common(15)
        ]
        return Response({'hashtags': top, 'sources': sources}, status=status.HTTP_200_OK)
