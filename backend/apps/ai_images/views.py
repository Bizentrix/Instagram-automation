from django.core.files.base import ContentFile
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.permissions import is_workspace_admin, resolve_user_organization
from apps.accounts.security_utils import parse_bool
from apps.content.models import MediaAsset
from apps.content.serializers import MediaAssetSerializer
from apps.social_accounts.models import SocialAccount

from . import services, sources
from .models import GeneratedSet
from .renderer import hex_to_rgb


def _abs(request, url):
    if not url:
        return ''
    return url if url.startswith('http') else request.build_absolute_uri(url)


def kit_payload(request, kit):
    return {
        'brand_name': kit.brand_name,
        'logo_url': _abs(request, kit.logo.url) if kit.logo else '',
        'handle': kit.handle,
        'website': kit.website,
        'accent_color': kit.accent_color,
        'color2': kit.color2,
        'color3': kit.color3,
        'follow_title': kit.follow_title,
        'follow_sub_1': kit.follow_sub_1,
        'follow_sub_2': kit.follow_sub_2,
        'hashtags': kit.hashtags or [],
        'feeds': kit.feeds or [],
        'default_feeds': sources.DEFAULT_FEEDS,
        'default_size': kit.default_size,
        'watermark': kit.watermark,
        'tag_style': kit.tag_style,
        'auto_colors': kit.auto_colors,
        'autopilot': {
            'enabled': kit.autopilot_enabled,
            'every_hours': kit.autopilot_every_hours,
            'mode': kit.autopilot_mode,
            'account_ids': kit.autopilot_account_ids or [],
            'require_approval': bool(getattr(kit, 'autopilot_require_approval', False)),
            'last_run': kit.autopilot_last_run.isoformat() if kit.autopilot_last_run else None,
            'last_status': kit.autopilot_last_status,
        },
        'can_edit': is_workspace_admin(request.user),
        'ai_text': sources._gemini_ready(),
    }


def set_payload(request, gset):
    raw_ids = list(gset.media_ids or [])
    assets = {a.id: a for a in MediaAsset._base_manager.filter(pk__in=raw_ids)}
    serialized_by_id = {
        mid: MediaAssetSerializer(assets[mid], context={'request': request}).data
        for mid in raw_ids if mid in assets
    }
    media = [serialized_by_id[mid] for mid in raw_ids if mid in serialized_by_id]
    slides = []
    for i, s in enumerate(gset.slides or []):
        mid = raw_ids[i] if i < len(raw_ids) else None
        asset_data = serialized_by_id.get(mid)
        slides.append({
            'index': i,
            'kind': s.get('kind'),
            'text': s.get('text', ''),
            'tag': s.get('tag', ''),
            'highlight': s.get('highlight', ''),
            'image_url': asset_data['file_url'] if asset_data else '',
            'media_id': asset_data['id'] if asset_data else None,
        })
    return {
        'id': gset.id,
        'mode': gset.mode,
        'source': gset.source,
        'size': gset.size,
        'title': gset.title,
        'source_name': gset.source_name,
        'link': gset.link,
        'caption': gset.caption,
        'slides': slides,
        'media_ids': [m['id'] for m in media],
        'post_id': gset.post_id,
        'auto': gset.auto,
        'status': gset.status,
        'error': gset.error,
        'created_at': gset.created_at.isoformat(),
    }


def _clean_color(value, current):
    value = str(value or '').strip()
    if not value:
        return current
    if not value.startswith('#'):
        value = '#' + value
    return value[:9] if hex_to_rgb(value, None) else current


class BrandKitView(views.APIView):
    """GET/PUT /api/ai-images/brand/  (PUT accepts multipart with `logo`)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        return Response(kit_payload(request, services.get_kit(org)))

    def put(self, request):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only an admin can change the brand kit.'}, status=403)
        org = resolve_user_organization(request.user)
        kit = services.get_kit(org)
        d = request.data
        for field, limit in (('brand_name', 40), ('handle', 60), ('website', 120), ('watermark', 60),
                             ('follow_title', 24), ('follow_sub_1', 24), ('follow_sub_2', 24)):
            if field in d:
                val = str(d.get(field) or '').strip()[:limit]
                if field == 'brand_name' and not val:
                    return Response({'error': 'Brand name cannot be empty.'}, status=400)
                if field == 'handle':
                    val = val.lstrip('@')
                setattr(kit, field, val)
        for field in ('accent_color', 'color2', 'color3'):
            if field in d:
                setattr(kit, field, _clean_color(d.get(field), getattr(kit, field)))
        if d.get('tag_style') in ('line', 'filled'):
            kit.tag_style = d['tag_style']
        if 'auto_colors' in d:
            kit.auto_colors = str(d.get('auto_colors')).lower() in ('1', 'true', 'yes', 'on')
        if d.get('default_size') in ('4:5', '1:1'):
            kit.default_size = d['default_size']
        if 'hashtags' in d:
            raw = d.getlist('hashtags') if hasattr(d, 'getlist') and len(d.getlist('hashtags')) > 1 else d.get('hashtags')
            if isinstance(raw, str):
                raw = raw.replace(',', ' ').split()
            tags = []
            for t in raw or []:
                t = str(t).strip()
                if t:
                    tags.append(t if t.startswith('#') else f'#{t}')
            kit.hashtags = tags[:25]
        if 'feeds' in d:
            raw = d.get('feeds')
            if isinstance(raw, str):
                raw = [x for x in raw.replace(',', '\n').split('\n')]
            kit.feeds = [f.strip() for f in raw or [] if str(f).strip().startswith('http')][:30]
        logo = request.FILES.get('logo')
        if logo:
            if logo.size > 5 * 1024 * 1024:
                return Response({'error': 'Logo must be smaller than 5 MB.'}, status=400)
            data = logo.read()
            from .renderer import load_image, palette_from_logo, rgb_to_hex
            logo_img = load_image(data)
            if logo_img is None:
                return Response({'error': 'That logo is not a readable image. Use PNG or JPG.'}, status=400)
            pal = palette_from_logo(logo_img)   # brand colours come from the logo automatically
            if pal:
                kit.accent_color, kit.color2, kit.color3 = (rgb_to_hex(c) for c in pal)
            ext = 'png' if (logo.name or '').lower().endswith('.png') else 'jpg'
            if kit.logo:
                kit.logo.delete(save=False)
            kit.logo.save(f'logo_{org.pk}.{ext}', ContentFile(data), save=False)
        elif str(d.get('remove_logo') or '').lower() in ('1', 'true', 'yes'):
            if kit.logo:
                kit.logo.delete(save=False)
            kit.logo = None
            kit.accent_color, kit.color2, kit.color3 = '#FF5A1F', '#8BC34A', '#4F7DF3'
        kit.save()
        return Response(kit_payload(request, kit))


class AutopilotView(views.APIView):
    """PUT settings, POST = run once now."""
    permission_classes = [permissions.IsAuthenticated]

    def put(self, request):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only an admin can change auto-post.'}, status=403)
        org = resolve_user_organization(request.user)
        kit = services.get_kit(org)
        d = request.data
        ids = [int(x) for x in (d.get('account_ids') or []) if str(x).isdigit()]
        valid = list(SocialAccount.objects.filter(organization=org, pk__in=ids, is_active=True).values_list('pk', flat=True))
        enabled = parse_bool(d.get('enabled'), default=False)
        if enabled and not valid:
            return Response({'error': 'Pick at least one account for auto-post.'}, status=400)
        try:
            hours = int(d.get('every_hours') or kit.autopilot_every_hours)
        except (TypeError, ValueError):
            hours = kit.autopilot_every_hours
        if enabled and not kit.autopilot_enabled:
            kit.autopilot_last_run = None if d.get('start_now') else kit.autopilot_last_run
        kit.autopilot_enabled = enabled
        kit.autopilot_every_hours = max(1, min(hours, 168))
        kit.autopilot_mode = 'single' if d.get('mode') == 'single' else 'carousel'
        kit.autopilot_account_ids = valid
        if 'require_approval' in d:
            kit.autopilot_require_approval = parse_bool(d.get('require_approval'), default=False)
        kit.autopilot_user = request.user
        if enabled and kit.autopilot_last_run is None and not d.get('start_now'):
            from django.utils import timezone
            kit.autopilot_last_run = timezone.now()   # first post after one interval
        kit.save()
        return Response(kit_payload(request, kit))

    def post(self, request):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only an admin can run auto-post.'}, status=403)
        org = resolve_user_organization(request.user)
        kit = services.get_kit(org)
        if not kit.autopilot_account_ids:
            return Response({'error': 'Pick accounts for auto-post first.'}, status=400)
        kit.autopilot_user = kit.autopilot_user or request.user
        kit.save(update_fields=['autopilot_user'])
        from django.conf import settings as dj_settings
        if getattr(dj_settings, 'AI_IMAGE_INLINE', False):
            result = services.run_autopilot(kit, force=True)
            code = 200 if result.get('ok') else 400
            return Response({**result, 'brand': kit_payload(request, kit)}, status=code)
        import threading

        def _job(kit_id):
            from django.db import close_old_connections
            from .models import BrandKit
            close_old_connections()
            try:
                services.run_autopilot(BrandKit.objects.select_related('organization', 'autopilot_user').get(pk=kit_id), force=True)
            finally:
                close_old_connections()
        threading.Thread(target=_job, args=(kit.pk,), daemon=True).start()
        return Response({'ok': True, 'started': True, 'brand': kit_payload(request, kit)}, status=202)


class NewsListView(views.APIView):
    """GET /api/ai-images/news/ - latest stories with photos from the brand kit feeds."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        kit = services.get_kit(org)
        used = services.used_guids(org)
        items = sources.latest_news(services.kit_feeds(kit), limit=40)
        q = (request.query_params.get('q') or '').strip().lower()
        if q:
            items = [i for i in items if q in i['title'].lower() or q in (i.get('summary') or '').lower()]
        out = [{
            'title': i['title'], 'link': i['link'], 'guid': i['guid'], 'image_url': i['image_url'],
            'source': i.get('source', ''), 'summary': (i.get('summary') or '')[:600],
            'published': i.get('published') or 0, 'used': i['guid'] in used,
        } for i in items]
        if not out:
            return Response({'items': [], 'message': 'Could not load news right now. Check the internet connection or the feed list in Brand kit.'})
        return Response({'items': out})


class GenerateView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        org = resolve_user_organization(request.user)
        gset = services.start_generate(org, request.user, dict(request.data))
        if gset.status == 'failed':
            err = gset.error
            gset.delete()
            return Response({'error': err}, status=400)
        code = status.HTTP_201_CREATED if gset.status == 'ready' else status.HTTP_202_ACCEPTED
        return Response(set_payload(request, gset), status=code)


class SetListView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        qs = GeneratedSet.objects.filter(organization=org, status='ready')[:30]
        return Response([set_payload(request, g) for g in qs])


class SetDetailView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def _get(self, request, pk):
        org = resolve_user_organization(request.user)
        return GeneratedSet.objects.filter(organization=org, pk=pk).first()

    def get(self, request, pk):
        gset = self._get(request, pk)
        if not gset:
            return Response({'error': 'Not found.'}, status=404)
        return Response(set_payload(request, gset))

    def patch(self, request, pk):
        """Edit slide texts / remove slides / change size / caption, then redraw."""
        gset = self._get(request, pk)
        if not gset:
            return Response({'error': 'Not found.'}, status=404)
        if 'caption' in request.data and 'slides' not in request.data and 'size' not in request.data:
            gset.caption = str(request.data.get('caption') or '')[:2200]
            gset.save(update_fields=['caption'])
            return Response(set_payload(request, gset))
        if 'caption' in request.data:
            gset.caption = str(request.data.get('caption') or '')[:2200]
        try:
            services.rerender(gset, request.user, request.data.get('slides'), request.data.get('size'))
        except services.GenerateError as exc:
            return Response({'error': str(exc)}, status=400)
        return Response(set_payload(request, gset))

    def delete(self, request, pk):
        gset = self._get(request, pk)
        if not gset:
            return Response({'error': 'Not found.'}, status=404)
        services.delete_set(gset)
        return Response(status=204)


class MarkPostedView(views.APIView):
    """POST /api/ai-images/sets/<pk>/posted/ {post_id} - remember which post used this set."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        gset = GeneratedSet.objects.filter(organization=org, pk=pk).first()
        if not gset:
            return Response({'error': 'Not found.'}, status=404)
        pid = request.data.get('post_id')
        gset.post_id = int(pid) if str(pid or '').isdigit() else None
        gset.save(update_fields=['post_id'])
        return Response(set_payload(request, gset))


class MakeVideoView(views.APIView):
    """POST /api/ai-images/sets/<pk>/make-video/ -> renders an MP4 Reel video from the AI slides."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        gset = GeneratedSet.objects.filter(organization=org, pk=pk).first()
        if not gset:
            return Response({'error': 'Not found.'}, status=404)
        try:
            sec = float(request.data.get('seconds_each') or 4.0)
        except (TypeError, ValueError):
            sec = 4.0
        try:
            asset = services.make_video_from_set(gset, request.user, seconds_each=max(2.0, min(sec, 10.0)))
        except Exception as exc:  # noqa: BLE001
            return Response({'error': str(exc)}, status=400)
        return Response({'asset': MediaAssetSerializer(asset, context={'request': request}).data}, status=201)
