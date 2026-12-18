"""Turns a news story / link / topic into branded images saved in the Content Library."""
from __future__ import annotations

import io
import logging
import os
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils import timezone
from PIL import Image

from apps.accounts.security_utils import is_s3_storage_active
from apps.content.media_processing import process_image_file
from apps.content.models import MediaAsset, PostMedia

from . import renderer, sources
from .models import BrandKit, GeneratedSet

logger = logging.getLogger(__name__)

MAX_TAKEAWAYS = 5
DEFAULT_HASHTAGS = ['#News', '#TechNews', '#Technology', '#Innovation', '#DailyNews']


class GenerateError(Exception):
    """Message that can be shown to the user."""


# --------------------------------------------------------------------------- brand kit

def get_kit(org) -> BrandKit:
    kit, _ = BrandKit.objects.get_or_create(
        organization=org,
        defaults={'brand_name': (org.name or 'My Brand')[:40], 'hashtags': DEFAULT_HASHTAGS[:]},
    )
    return kit


def _read_storage(name: str) -> bytes | None:
    if not name:
        return None
    try:
        with default_storage.open(name, 'rb') as fh:
            return fh.read()
    except Exception:  # noqa: BLE001
        return None


def brand_from_kit(kit: BrandKit) -> renderer.Brand:
    logo = None
    if kit.logo:
        logo = renderer.load_image(_read_storage(kit.logo.name))
    return renderer.Brand(
        name=kit.brand_name or 'My Brand',
        logo=logo,
        accent=renderer.hex_to_rgb(kit.accent_color, (255, 90, 31)),
        color2=renderer.hex_to_rgb(kit.color2, (139, 195, 74)),
        color3=renderer.hex_to_rgb(kit.color3, (79, 125, 243)),
        follow_title=kit.follow_title or 'FOLLOW US',
        follow_sub_1=kit.follow_sub_1 or '',
        follow_sub_2=kit.follow_sub_2 or '',
        handle=kit.handle or '',
        website=kit.website or '',
        watermark=kit.watermark or '',
        tag_style=kit.tag_style or 'line',
    )


def kit_feeds(kit: BrandKit) -> list[str]:
    feeds = [f.strip() for f in (kit.feeds or []) if isinstance(f, str) and f.strip().startswith('http')]
    return feeds or sources.DEFAULT_FEEDS


def used_guids(org) -> set:
    return set(GeneratedSet.objects.filter(organization=org).exclude(status='failed').exclude(guid='').values_list('guid', flat=True)[:2000])


# --------------------------------------------------------------------------- storage

def _save_background(data: bytes | None) -> str:
    if not data:
        return ''
    img = renderer.load_image(data)
    if img is None:
        return ''
    img = img.convert('RGB')
    img.thumbnail((2400, 2400), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, 'JPEG', quality=95, subsampling=0)
    return default_storage.save(f'ai_images/bg/{uuid.uuid4().hex}.jpg', ContentFile(buf.getvalue()))


def _save_asset(org, user, jpeg: bytes, label: str, index: int) -> MediaAsset:
    width, height, thumb = process_image_file(jpeg)
    slug = re.sub(r'[^a-z0-9]+', '-', (label or 'ai-image').lower()).strip('-')[:40] or 'ai-image'
    key = uuid.uuid4().hex
    asset = MediaAsset(
        organization=org,
        uploaded_by=user,
        filename=f'{slug}-{index + 1}.jpg',
        file_type='image',
        mime_type='image/jpeg',
        file_size=len(jpeg),
        dimensions=f'{width}x{height}',
        width=width,
        height=height,
        tags=['#AIImage', '#Post'],
    )
    asset.file.save(f'{key}.jpg', ContentFile(jpeg), save=False)
    if thumb:
        asset.thumbnail.save(f'{key}_thumb.jpg', ContentFile(thumb), save=False)
    asset.save()
    return asset


def _drop_unused_assets(ids):
    in_use = set(PostMedia.objects.filter(media_file_id__in=ids).values_list('media_file_id', flat=True))
    for asset in MediaAsset._base_manager.filter(pk__in=[i for i in ids if i not in in_use]):
        try:
            asset.file.delete(save=False)
            if asset.thumbnail:
                asset.thumbnail.delete(save=False)
        except Exception:  # noqa: BLE001
            pass
        asset.delete()


# --------------------------------------------------------------------------- captions

def build_caption(kit: BrandKit, mode: str, headline: str, source_name: str = '', link: str = '') -> str:
    lines = [f"📰 {headline}" + (' (Swipe For Details 👉)' if mode == 'carousel' else '')]
    if source_name:
        lines.append(f'🗞️ Source: {source_name}')
    if link:
        lines.append(f'🔗 {link}')
    tags = []
    for t in (kit.hashtags or DEFAULT_HASHTAGS):
        t = str(t).strip()
        if not t:
            continue
        t = t if t.startswith('#') else f'#{t}'
        if t.lower() not in [x.lower() for x in tags]:
            tags.append(t)
    brand_tag = '#' + re.sub(r'[^A-Za-z0-9]', '', kit.brand_name or '')
    if len(brand_tag) > 2 and brand_tag.lower() not in [x.lower() for x in tags]:
        tags.append(brand_tag)
    if tags:
        lines.append(' '.join(tags[:25]))
    return '\n\n'.join(lines)


# --------------------------------------------------------------------------- rendering

def render_slides(kit: BrandKit, size: str, slides: list[dict]) -> list[bytes]:
    brand = brand_from_kit(kit)
    if kit.auto_colors and slides:
        # every post gets its own colour: taken from its cover photo, or a bright colour picked
        # from the headline when the photo has no strong colour
        photo_accent = renderer.accent_from_photo(_read_storage(slides[0].get('bg_path') or ''))
        brand.accent = photo_accent or renderer.colour_for_text(slides[0].get('text') or '')
    out = []
    for i, s in enumerate(slides):
        if s.get('kind') == 'outro':
            img = renderer.render_outro(size, brand)
        else:
            img = renderer.render_text_slide(
                size, brand,
                text=s.get('text') or '',
                tag=s.get('tag') or '',
                background=_read_storage(s.get('bg_path') or ''),
                highlight=(s.get('highlight') or None),
                arrow_tag=s.get('kind') == 'takeaway',
                seed=i,
            )
        out.append(renderer.to_jpeg(img))
    return out


def _clean_size(size):
    return size if size in renderer.SIZES else '4:5'


def generate(org, user, data: dict, gset: GeneratedSet | None = None) -> GeneratedSet:
    kit = get_kit(org)
    mode = 'single' if data.get('mode') == 'single' else 'carousel'
    source = data.get('source') if data.get('source') in ('news', 'link', 'topic') else 'news'
    size = _clean_size(data.get('size') or kit.default_size)
    w, h = renderer.SIZES[size]
    n_take = 0 if mode == 'single' else max(0, min(int(data.get('takeaways') or 1), MAX_TAKEAWAYS))
    include_outro = mode == 'carousel' and data.get('include_outro', True) not in (False, 'false', '0', 0)
    bg_style = data.get('takeaway_background') or 'ai'   # 'ai' | 'photo' | 'brand'

    # ---- story ----
    if source == 'news':
        item = data.get('news_item') or {}
        if not item.get('title'):
            pool = sources.latest_news(kit_feeds(kit), limit=10, skip_guids=used_guids(org))
            if not pool:
                raise GenerateError('No new tech news with a photo right now. Try again later, or use a link or your own topic.')
            item = pool[0]
        headline = sources.shorten(item.get('title') or '', 140)
        summary = item.get('summary') or ''
        link = item.get('link') or ''
        guid = item.get('guid') or link
        source_name = item.get('source') or ''
        cover_bytes = sources.best_image(item.get('image_url') or '', link)
        tag = source_name or 'News'
    elif source == 'link':
        try:
            item = sources.fetch_link(data.get('link') or '')
        except sources.SourceError as exc:
            raise GenerateError(str(exc))
        headline = sources.shorten(item['title'], 140)
        summary, link, guid, source_name = item['summary'], item['link'], item['guid'], item['source']
        cover_bytes = sources.best_image(item.get('image_url') or '', '')
        tag = source_name or 'News'
    else:
        topic = data.get('topic') or {}
        headline = sources.shorten(str(topic.get('headline') or '').strip(), 140)
        if not headline:
            raise GenerateError('Type a headline for your post.')
        points = [str(p).strip() for p in (topic.get('points') or []) if str(p).strip()]
        summary = ' '.join(p if p.endswith(('.', '!', '?')) else p + '.' for p in points)
        link, guid, source_name = '', '', ''
        tag = (str(topic.get('tag') or '').strip() or 'Update')[:30]
        cover_bytes = None
        media_id = topic.get('media_id')
        if media_id:
            asset = MediaAsset._base_manager.filter(pk=media_id, organization=org).first()
            if asset and asset.file_type == 'image':
                cover_bytes = _read_storage(asset.file.name)
        if cover_bytes is None and topic.get('background', 'ai') == 'ai':
            cover_bytes = sources.ai_background(topic.get('image_prompt') or headline, w, h)

    if not headline:
        raise GenerateError('That story has no headline. Pick another one.')

    # ---- takeaway text ----
    takeaways, highlights, prompts, cover_hl = [], [], [], ''
    if n_take:
        if source == 'topic' and points:
            takeaways = [sources.shorten(p, 150) for p in points[:n_take]]
            prompts = takeaways[:]
        if len(takeaways) < n_take:
            ai = sources.ai_slide_text(headline, summary, n_take - len(takeaways), kit.brand_name)
            takeaways += ai['takeaways']
            highlights = [''] * (len(takeaways) - len(ai['takeaways'])) + ai['highlights']
            prompts += ai['prompts']
            cover_hl = ai['cover_highlight']
        if not takeaways and source != 'topic':
            takeaways = [sources.shorten(summary, 150)] if len(summary) > 40 else []

    # ---- backgrounds ----
    take_bgs: list[bytes | None] = [None] * len(takeaways)
    if takeaways and bg_style == 'ai':
        def _make(i):
            return sources.ai_background(prompts[i] if i < len(prompts) and prompts[i] else takeaways[i], w, h)
        with ThreadPoolExecutor(max_workers=3) as pool:
            take_bgs = list(pool.map(_make, range(len(takeaways))))
    for i in range(len(take_bgs)):
        if take_bgs[i] is None and bg_style != 'brand':
            take_bgs[i] = renderer.blurred_variant(cover_bytes, i + 1)

    slides = [{'kind': 'cover', 'text': headline, 'tag': tag, 'highlight': cover_hl,
               'bg_path': _save_background(cover_bytes)}]
    for i, t in enumerate(takeaways):
        slides.append({'kind': 'takeaway', 'text': t, 'tag': 'Key takeaway',
                       'highlight': highlights[i] if i < len(highlights) else '',
                       'bg_path': _save_background(take_bgs[i])})
    if include_outro:
        slides.append({'kind': 'outro', 'text': '', 'tag': '', 'highlight': '', 'bg_path': ''})

    jpegs = render_slides(kit, size, slides)
    assets = [_save_asset(org, user, j, headline, i) for i, j in enumerate(jpegs)]

    fields = dict(
        mode=mode, source=source, size=size,
        title=headline[:255], source_name=source_name[:60], link=link[:1000], guid=guid[:1000],
        caption=build_caption(kit, mode, headline, source_name, link),
        slides=slides, media_ids=[a.id for a in assets], auto=bool(data.get('auto')),
        status='ready', error='',
    )
    if gset is None:
        return GeneratedSet.objects.create(organization=org, created_by=user, **fields)
    for k, v in fields.items():
        setattr(gset, k, v)
    gset.save()
    return gset


def start_generate(org, user, data: dict) -> GeneratedSet:
    """
    Make the images in the background and return at once (status 'working').
    The page asks for the set every few seconds until it is 'ready' or 'failed'. This keeps each
    web request short, so tunnels/proxies with a 100-second limit (Cloudflare) never cut it off.
    """
    from django.conf import settings
    first = (data.get('news_item') or {}).get('title') or (data.get('topic') or {}).get('headline') or data.get('link') or ''
    gset = GeneratedSet.objects.create(
        organization=org, created_by=user, status='working',
        mode='single' if data.get('mode') == 'single' else 'carousel',
        source=data.get('source') if data.get('source') in ('news', 'link', 'topic') else 'news',
        title=str(first)[:255] or 'Making your images…',
    )
    if getattr(settings, 'AI_IMAGE_INLINE', False):
        _run_job(gset.pk, org.pk, getattr(user, 'pk', None), data, inline=True)
        gset.refresh_from_db()
        return gset
    # Reclaim any orphaned 'working' jobs older than 15 minutes left behind by worker restarts
    GeneratedSet.objects.filter(
        organization=org,
        status='working',
        created_at__lt=timezone.now() - timedelta(minutes=15),
    ).update(status='failed', error='Generation timed out after a server restart. Please retry.')
    import threading
    threading.Thread(target=_run_job, args=(gset.pk, org.pk, getattr(user, 'pk', None), data), daemon=True).start()
    return gset


def _run_job(set_id, org_id, user_id, data, inline=False):
    from django.contrib.auth.models import User
    from django.db import close_old_connections
    from apps.accounts.models import Organization
    if not inline:
        close_old_connections()
    try:
        gset = GeneratedSet.objects.get(pk=set_id)
        org = Organization.objects.get(pk=org_id)
        user = User.objects.filter(pk=user_id).first() if user_id else None
        try:
            generate(org, user, data, gset=gset)
        except GenerateError as exc:
            gset.status, gset.error = 'failed', str(exc)[:500]
            gset.save(update_fields=['status', 'error'])
        except Exception as exc:  # noqa: BLE001
            logger.exception('AI Image job %s failed', set_id)
            gset.status, gset.error = 'failed', 'Could not make the images. Please try again.'
            gset.save(update_fields=['status', 'error'])
    finally:
        if not inline:
            close_old_connections()


def rerender(gset: GeneratedSet, user, edited: list[dict] | None = None, size: str | None = None) -> GeneratedSet:
    """Apply edited slide texts (and/or remove slides) and draw the images again."""
    kit = get_kit(gset.organization)
    slides = list(gset.slides or [])
    if edited is not None:
        new = []
        for e in edited:
            idx = e.get('index')
            if not isinstance(idx, int) or not (0 <= idx < len(slides)):
                continue
            s = dict(slides[idx])
            if s.get('kind') != 'outro':
                s['text'] = sources.shorten(str(e.get('text', s.get('text', ''))), 220) or s.get('text', '')
                s['tag'] = str(e.get('tag', s.get('tag', '')))[:40]
                s['highlight'] = str(e.get('highlight', s.get('highlight', '')))[:40]
            new.append(s)
        if not new:
            raise GenerateError('Keep at least one slide.')
        slides = new
    if size:
        gset.size = _clean_size(size)
    old_ids = list(gset.media_ids or [])
    jpegs = render_slides(kit, gset.size, slides)
    label = slides[0].get('text') or gset.title
    assets = [_save_asset(gset.organization, user, j, label, i) for i, j in enumerate(jpegs)]
    gset.slides = slides
    gset.media_ids = [a.id for a in assets]
    gset.mode = 'carousel' if len(slides) > 1 else 'single'
    if slides[0].get('kind') == 'cover' and slides[0].get('text') and slides[0]['text'] != gset.title:
        gset.title = slides[0]['text'][:255]
    gset.save()
    _drop_unused_assets(old_ids)
    return gset


def delete_set(gset: GeneratedSet):
    _drop_unused_assets(list(gset.media_ids or []))
    for s in gset.slides or []:
        if s.get('bg_path'):
            try:
                default_storage.delete(s['bg_path'])
            except Exception:  # noqa: BLE001
                pass
    gset.delete()


def make_video_from_set(gset: GeneratedSet, user, *, seconds_each: float = 4.0) -> MediaAsset:
    """Turn an AI Image set (single or carousel slides) into a real MP4 Reel video via FFmpeg."""
    import tempfile
    from django.conf import settings
    from apps.content.media_processing import process_video_file
    from apps.social_accounts.publish_service import _asset_local_path, build_photo_slideshow

    assets = list(MediaAsset._base_manager.filter(pk__in=gset.media_ids or [], organization=gset.organization))
    by_id = {a.id: a for a in assets}
    ordered = [by_id[mid] for mid in (gset.media_ids or []) if mid in by_id]
    image_paths = [_asset_local_path(a) for a in ordered if a.file_type != 'video']
    image_paths = [p for p in image_paths if p]
    if not image_paths:
        raise GenerateError('No slide images found for this set.')

    sec = float(seconds_each or 4.0)
    if len(image_paths) == 1:
        sec = max(sec, 8.0)

    with tempfile.TemporaryDirectory(prefix='ai_reel_') as tmpdir:
        out_mp4 = os.path.join(tmpdir, f'set_{gset.pk}.mp4')
        build_photo_slideshow(image_paths, out_mp4, seconds_each=sec, silent_track=True)
        with open(out_mp4, 'rb') as fp:
            mp4_bytes = fp.read()

    key = uuid.uuid4().hex
    saved_rel = default_storage.save(f'content_library/ai_reels/{key}.mp4', ContentFile(mp4_bytes))
    vmeta = process_video_file(mp4_bytes, ext='.mp4', frame_count=4)
    thumb_rel = None
    if vmeta.get('thumbnail_bytes'):
        thumb_rel = default_storage.save(f'thumbnails/{key}_thumb.jpg', ContentFile(vmeta['thumbnail_bytes']))
    frames_urls = [
        default_storage.url(default_storage.save(f'frames/{key}_{idx}.jpg', ContentFile(fb)))
        for idx, fb in enumerate(vmeta.get('frames_bytes') or [])
    ]

    storage_name = 's3' if is_s3_storage_active() else 'local'
    slug = re.sub(r'[^A-Za-z0-9_-]+', '_', (gset.title or 'ai_reel')[:36]).strip('_') or 'ai_reel'
    return MediaAsset.objects.create(
        organization=gset.organization,
        uploaded_by=user,
        file=saved_rel,
        thumbnail=thumb_rel,
        filename=f'{slug}_reel.mp4',
        file_type='video',
        mime_type='video/mp4',
        file_size=len(mp4_bytes),
        dimensions=f"{vmeta.get('width')}x{vmeta.get('height')}" if vmeta.get('width') else '',
        width=vmeta.get('width'),
        height=vmeta.get('height'),
        duration=vmeta.get('duration') or '',
        duration_seconds=vmeta.get('duration_seconds'),
        frames=frames_urls,
        storage_backend=storage_name,
        source='ai_reel',
        is_raw=False,
        tags=['#AIReel', '#Video'],
    )


# --------------------------------------------------------------------------- auto-post

def autopilot_due(kit: BrandKit, now=None) -> bool:
    if not kit.autopilot_enabled or not kit.autopilot_account_ids:
        return False
    now = now or timezone.now()
    every = max(1, int(kit.autopilot_every_hours or 4))
    return kit.autopilot_last_run is None or now - kit.autopilot_last_run >= timedelta(hours=every)


def run_autopilot(kit: BrandKit, force: bool = False) -> dict:
    """Make one news post and publish it to the chosen accounts."""
    from apps.scheduling.services import create_post_and_dispatch

    from django.db.models import Q
    if not force and not autopilot_due(kit):
        return {'skipped': True}
    org = kit.organization
    if getattr(org, 'publishing_paused', False):
        return {'skipped': True, 'reason': 'Workspace publishing is paused (Global Pause Switch is active).'}

    now = timezone.now()
    if not force:
        every = max(1, int(kit.autopilot_every_hours or 4))
        cutoff = now - timedelta(hours=every)
        claimed = (
            BrandKit.objects.filter(pk=kit.pk, autopilot_enabled=True)
            .filter(Q(autopilot_last_run__isnull=True) | Q(autopilot_last_run__lte=cutoff))
            .update(autopilot_last_run=now)
        )
        if not claimed:
            return {'skipped': True}
    else:
        BrandKit.objects.filter(pk=kit.pk).update(autopilot_last_run=now)

    user = kit.autopilot_user
    kit.autopilot_last_run = now
    require_ok = bool(getattr(kit, 'autopilot_require_approval', False) or getattr(org, 'require_post_approval', False))
    try:
        gset = generate(org, user, {'mode': kit.autopilot_mode, 'source': 'news', 'takeaways': 1,
                                    'include_outro': True, 'size': kit.default_size, 'auto': True})
        dispatch_payload = {
            'mode': 'schedule' if require_ok else 'now',
            'dispatch_type': 'queue' if require_ok else 'now',
            'submit_for_approval': require_ok,
            'title': gset.title[:60],
            'caption': gset.caption,
            'media_id': gset.media_ids[0],
            'media_ids': gset.media_ids if len(gset.media_ids) > 1 else None,
            'account_ids': list(kit.autopilot_account_ids),
            'format_type': 'feed',
            'timezone': org.timezone or 'UTC',
        }
        payload, code = create_post_and_dispatch(org, user, dispatch_payload)
        if code >= 400:
            raise GenerateError(payload.get('error') or 'Posting failed.')
        gset.post_id = payload.get('post_id') or payload.get('id')
        gset.save(update_fields=['post_id'])
        kit.autopilot_last_status = (
            f'Queued for Approval "{gset.title[:110]}"' if require_ok else f'Posted "{gset.title[:120]}"'
        )
        result = {'ok': True, 'set_id': gset.id, 'title': gset.title, 'pending_approval': require_ok}
    except Exception as exc:  # noqa: BLE001
        logger.warning('AI Image auto-post failed for org %s: %s', org.pk, exc)
        kit.autopilot_last_status = f'Failed: {str(exc)[:250]}'
        result = {'ok': False, 'error': str(exc)}
        _notify(org, 'AI Image auto-post failed', str(exc)[:300])
    kit.save(update_fields=['autopilot_last_run', 'autopilot_last_status'])
    return result


def _notify(org, title, text):
    try:
        from apps.accounts.models import TeamMember
        from apps.notifications.models import Notification
        for tm in TeamMember.objects.filter(organization=org, role='owner').select_related('user'):
            Notification.objects.create(organization=org, user=tm.user, title=title, description=text,
                                        notification_type='warning', category='automation', action_link='/ai-images')
    except Exception:  # noqa: BLE001 - never break the auto-post loop
        logger.exception('Could not send AI Image notification')
