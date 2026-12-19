import json
import logging
import os
import subprocess
import time
import uuid

import requests
from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.notifications.models import Notification
from apps.content.models import PostTarget
from apps.scheduling.models import PublishingHistory
from .meta_service import GRAPH_API_BASE, GRAPH_API_VERSION, graph_base
from .models import SocialAccount
from .redaction import scrub_secrets

logger = logging.getLogger(__name__)

TRANSIENT_META_ERROR_CODES = {1, 2, 4, 17, 341}


class MetaPublishError(Exception):
    """Structured Meta Graph API publishing error preserving exact Meta details."""

    def __init__(self, message: str, *, retryable: bool = False, meta_error: dict | None = None):
        message = scrub_secrets(message)
        super().__init__(message)
        self.message = message
        self.retryable = retryable
        self.meta_error = meta_error or {}


def _is_public_http_url(url: str) -> bool:
    if not url:
        return False
    low = url.lower()
    if not (low.startswith('http://') or low.startswith('https://')):
        return False
    return 'localhost' not in low and '127.0.0.1' not in low


def resolve_publishable_media(post=None, media_url: str = '', format_type: str = 'feed'):
    """
    Resolve a Meta-reachable media URL and whether the asset is a video/reel.
    Returns (resolved_url, is_video).
    """
    is_video = format_type in ('reel', 'video')
    candidate = (media_url or '').strip()

    if post is not None and post.media_items.exists():
        first_item = post.media_items.select_related('media_file').first()
        if first_item and first_item.media_file:
            mf = first_item.media_file
            if mf.file_type == 'video':
                is_video = True
            if not candidate:
                candidate = mf.external_url or (mf.file.url if mf.file else '')

    if not candidate:
        return '', is_video

    if _is_public_http_url(candidate):
        return candidate, is_video

    public_base = (
        getattr(settings, 'META_PUBLIC_MEDIA_BASE_URL', '')
        or os.getenv('META_PUBLIC_MEDIA_BASE_URL', '')
    ).strip()
    if public_base:
        if candidate.startswith('http://') or candidate.startswith('https://'):
            from urllib.parse import urlparse
            candidate = urlparse(candidate).path
        return f"{public_base.rstrip('/')}/{candidate.lstrip('/')}", is_video

    return '', is_video


# ---------------------------------------------------------------- local media -> Meta (no public URL needed)

def _local_media_file(post=None):
    """(absolute_path, is_video, mime) of the post's first media file stored on this machine, else None."""
    if post is None or not post.media_items.exists():
        return None
    item = post.media_items.select_related('media_file').first()
    mf = item.media_file if item else None
    if not mf or not mf.file:
        return None
    try:
        path = mf.file.path
    except (NotImplementedError, ValueError):
        return None
    if not path or not os.path.exists(path):
        return None
    mime = mf.mime_type or ('video/mp4' if mf.file_type == 'video' else 'image/jpeg')
    return path, mf.file_type == 'video', mime


IG_MIN_RATIO, IG_MAX_RATIO = 0.8, 1.91  # Instagram feed photos: 4:5 (tall) to 1.91:1 (wide)


def _fit_image_for_instagram(path: str) -> str:
    """
    Instagram's API rejects feed photos outside 4:5..1.91:1 (the app crops, the API refuses) and very
    small images. Return a path to a JPEG that fits: padded with a blurred copy of itself, >=1080 px wide.
    """
    try:
        from PIL import Image, ImageFilter
        with Image.open(path) as im:
            im = im.convert('RGB')
            w, h = im.size
            ratio = w / h if h else 1
            if IG_MIN_RATIO <= ratio <= IG_MAX_RATIO and w >= 640 and path.lower().endswith(('.jpg', '.jpeg')):
                return path
            target_ratio = min(max(ratio, IG_MIN_RATIO + 0.01), IG_MAX_RATIO - 0.02)  # margin for rounding
            if ratio > target_ratio:      # too wide -> add height
                cw, ch = w, round(w / target_ratio)
            else:                         # too tall -> add width
                cw, ch = round(h * target_ratio), h
            scale = max(1.0, 1080 / cw)
            cw, ch = round(cw * scale), round(ch * scale)
            fw, fh = round(w * scale), round(h * scale)
            fg = im.resize((fw, fh), Image.LANCZOS)
            bg = im.resize((cw, ch), Image.LANCZOS).filter(ImageFilter.GaussianBlur(radius=max(cw, ch) // 30))
            bg.paste(fg, ((cw - fw) // 2, (ch - fh) // 2))
            out = os.path.splitext(path)[0] + '_ig.jpg'
            bg.save(out, 'JPEG', quality=92)
            return out
    except Exception:  # noqa: BLE001 - fall back to the original file
        return path


def _page_tokens_for(account: SocialAccount) -> list[tuple[str, str]]:
    """Candidate (page_id, page_token) pairs that can host an unpublished upload for this account."""
    out = []
    if account.platform == 'facebook':
        tok = account.get_access_token()
        if tok:
            out.append((account.external_id or account.account_id, tok))
        return out
    page_id = (account.linked_page_id or '').strip()
    if not page_id:
        return out
    page_acc = (
        SocialAccount.objects.filter(organization=account.organization, platform='facebook', is_active=True)
        .filter(models.Q(external_id=page_id) | models.Q(account_id=page_id))
        .first()
    )
    if page_acc and page_acc.get_access_token():
        out.append((page_id, page_acc.get_access_token()))
    own = account.get_access_token()
    if own and account.connection_source != 'instagram_login':
        out.append((page_id, own))  # Facebook-login Instagram tokens are usually the Page token
    return out


def _host_on_facebook_cdn(account: SocialAccount, path: str, is_video: bool, mime: str,
                          retry_delays=None, wait_seconds: int = 120) -> str:
    """
    Upload the file as an UNPUBLISHED photo/video on the linked Facebook Page and return Facebook's
    public CDN URL for it. Instagram can then download it, so no tunnel / public server is needed.
    """
    errors = []
    for page_id, page_token in _page_tokens_for(account):
        try:
            with open(path, 'rb') as fh:
                if is_video:
                    resp = _meta_request_with_retry(
                        'POST', f"{GRAPH_API_BASE}/{page_id}/videos",
                        data={'published': 'false', 'access_token': page_token},
                        files={'source': (os.path.basename(path), fh, mime)},
                        retry_delays=retry_delays, timeout=180, idempotent=True,  # unpublished upload
                    )
                else:
                    resp = _meta_request_with_retry(
                        'POST', f"{GRAPH_API_BASE}/{page_id}/photos",
                        data={'published': 'false', 'temporary': 'true', 'access_token': page_token},
                        files={'source': (os.path.basename(path), fh, mime)},
                        retry_delays=retry_delays, timeout=90, idempotent=True,  # unpublished upload
                    )
            media_id = resp.get('id')
            if not media_id:
                errors.append('Facebook did not return an upload id.')
                continue
            field = 'source' if is_video else 'images'
            deadline = time.time() + wait_seconds
            while True:
                info = _meta_request_with_retry(
                    'GET', f"{GRAPH_API_BASE}/{media_id}",
                    params={'fields': field, 'access_token': page_token},
                    retry_delays=retry_delays, timeout=20,
                )
                if is_video and info.get('source'):
                    return info['source']
                if not is_video and info.get('images'):
                    best = max(info['images'], key=lambda im: im.get('width', 0) * im.get('height', 0))
                    return best.get('source', '')
                if time.time() > deadline:
                    errors.append('Facebook is still processing the video. Try again in a minute.')
                    break
                time.sleep(5)
        except MetaPublishError as exc:
            errors.append(exc.message)
        except OSError as exc:
            errors.append(str(exc))
    if errors:
        raise MetaPublishError(f"Could not prepare the media for Instagram: {errors[-1]}", retryable=True)
    raise MetaPublishError(
        f"Photos for @{account.username.lstrip('@')} need a public web address (Instagram downloads them from the internet). "
        "Fix once: run  winget install --id Cloudflare.cloudflared  then restart the backend - SocialSync starts the "
        "tunnel by itself. (Or link this Instagram account to a Facebook Page.) Videos/Reels already work without this.",
        retryable=False,
    )


# ---------------------------------------------------------------- several photos / song (carousel, Reel slideshow)

IG_CAROUSEL_MAX = 10
SLIDESHOW_SINGLE_SECONDS = 15   # one photo + song -> 15 s Reel (like the Instagram app)
SLIDESHOW_SECONDS_PER_PHOTO = 3  # several photos + song -> 3 s each


def _post_media_assets(post) -> list:
    """All media of the post in order (MediaAsset objects)."""
    if post is None:
        return []
    return [pm.media_file for pm in post.media_items.select_related('media_file').order_by('order', 'id') if pm.media_file]


def _asset_local_path(mf):
    try:
        path = mf.file.path if mf.file else ''
        if path and os.path.exists(path):
            return path
    except (NotImplementedError, ValueError):
        pass
    if mf and mf.file and getattr(mf.file, 'name', ''):
        try:
            import hashlib
            import tempfile
            from django.core.files.storage import default_storage
            ext = os.path.splitext(mf.file.name)[1] or ('.mp4' if mf.file_type == 'video' else '.jpg')
            key = hashlib.sha256(mf.file.name.encode('utf-8')).hexdigest()[:16]
            tmp_dir = os.path.join(tempfile.gettempdir(), 'socialsync_media_cache')
            os.makedirs(tmp_dir, exist_ok=True)
            cached = os.path.join(tmp_dir, f'{key}{ext}')
            if os.path.exists(cached) and os.path.getsize(cached) > 0:
                return cached
            with default_storage.open(mf.file.name, 'rb') as src, open(cached, 'wb') as out:
                while True:
                    chunk = src.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            return cached if os.path.exists(cached) else ''
        except Exception:
            return ''
    return ''


def _public_base():
    return (getattr(settings, 'META_PUBLIC_MEDIA_BASE_URL', '') or os.getenv('META_PUBLIC_MEDIA_BASE_URL', '')).strip()


def _public_url_for_asset(account: SocialAccount, mf, retry_delays=None) -> str:
    """A web address Instagram can download this photo/video from (fitted to Instagram's photo shape)."""
    if mf.external_url and _is_public_http_url(mf.external_url):
        return mf.external_url
    path = _asset_local_path(mf)
    is_video = mf.file_type == 'video'
    if not path:
        raise MetaPublishError(f"The file {mf.filename} is missing on this computer.", retryable=False)
    if not is_video:
        path = _fit_image_for_instagram(path)
    base = _public_base()
    if base:
        rel = os.path.relpath(path, settings.MEDIA_ROOT).replace(os.sep, '/')
        if not rel.startswith('..'):
            return f"{base.rstrip('/')}/{settings.MEDIA_URL.strip('/')}/{rel}"
    mime = mf.mime_type or ('video/mp4' if is_video else 'image/jpeg')
    return _host_on_facebook_cdn(account, path, is_video, 'image/jpeg' if not is_video else mime, retry_delays=retry_delays)


def _wait_for_container(account, token, container_id, is_video, poll_delays=None, retry_delays=None):
    delays = poll_delays
    if delays is None:
        delays = getattr(settings, 'META_CONTAINER_POLL_DELAYS', None) or (
            (3, 5, 5) + (5,) * 40 if is_video else (2, 3, 5, 5, 5, 5))
    last = ''
    for wait_sec in list(delays) + [0]:
        info = _meta_request_with_retry('GET', f"{graph_base(account)}/{container_id}",
                                        params={'fields': 'status_code,status', 'access_token': token},
                                        retry_delays=retry_delays, timeout=15)
        code = (info.get('status_code') or '').upper()
        last = code or str(info.get('status') or '')
        if code in ('FINISHED', 'PUBLISHED'):
            return
        if code in ('ERROR', 'EXPIRED'):
            raise MetaPublishError(f"Instagram could not process the media ({code}): {info.get('status') or 'error'}",
                                   retryable=False)
        if wait_sec:
            time.sleep(wait_sec)
    raise MetaPublishError(f"Instagram is still processing the media (last status: {last or 'IN_PROGRESS'}).",
                           retryable=True)


def _publish_instagram_carousel(account, token, caption, assets, post_target, poll_delays=None, retry_delays=None):
    """Instagram carousel: one container per photo/video, then a CAROUSEL container, then publish."""
    ig_user_id = account.external_id or account.account_id
    container_url = f"{graph_base(account)}/{ig_user_id}/media"
    children = []
    post = post_target.post if post_target is not None else None
    for idx, mf in enumerate(assets[:IG_CAROUSEL_MAX]):
        url = _public_url_for_asset(account, mf, retry_delays=retry_delays)
        is_video = mf.file_type == 'video'
        data = {'is_carousel_item': 'true', 'access_token': token}
        data.update({'media_type': 'VIDEO', 'video_url': url} if is_video else {'image_url': url})
        if not is_video:
            data.update(instagram_extras(post, 'carousel_child', idx))
        resp = _meta_request_with_retry('POST', container_url, data=data, retry_delays=retry_delays, timeout=25)
        if not resp.get('id'):
            raise MetaPublishError("Instagram did not accept one of the carousel photos.", retryable=True)
        children.append((resp['id'], is_video))
    for child_id, is_video in children:
        _wait_for_container(account, token, child_id, is_video, poll_delays, retry_delays)
    parent = _meta_request_with_retry('POST', container_url, data={
        'media_type': 'CAROUSEL', 'children': ','.join(c for c, _ in children),
        'caption': caption, 'access_token': token, **instagram_extras(post, 'carousel_parent'),
    }, retry_delays=retry_delays, timeout=25)
    parent_id = parent.get('id')
    if not parent_id:
        raise MetaPublishError("Instagram did not return a carousel container ID.", retryable=True)
    if post_target is not None:
        post_target.container_id = parent_id
        post_target.save(update_fields=['container_id', 'updated_at'])
    _wait_for_container(account, token, parent_id, any(v for _, v in children), poll_delays, retry_delays)
    pub = _meta_request_with_retry('POST', f"{graph_base(account)}/{ig_user_id}/media_publish",
                                   data={'creation_id': parent_id, 'access_token': token},
                                   retry_delays=retry_delays, timeout=20)
    if not pub.get('id'):
        raise MetaPublishError("Instagram media_publish did not return a post ID.", retryable=True)
    return pub['id'], _instagram_permalink(account, pub['id'], token)


def slideshow_frame_size(image_path) -> tuple:
    """Video size that keeps the photo's own shape (so the Reel looks like the photo, no blurred bars).
    Width 1080; the shape is kept between 9:16 (tall) and 1.91:1 (wide)."""
    try:
        from PIL import Image, ImageOps
        with Image.open(image_path) as im:
            w, h = ImageOps.exif_transpose(im).size
        ratio = w / h if h else 9 / 16
    except Exception:  # noqa: BLE001
        ratio = 9 / 16
    ratio = min(1.91, max(9 / 16, ratio))
    height = int(round(1080 / ratio / 2)) * 2
    return 1080, height


def build_photo_slideshow(image_paths, out_path, seconds_each=None, audio_path=None, audio_start=0.0,
                          silent_track=True) -> str:
    """
    Turn photos into an MP4 with the first photo's own shape (other photos are centred on a blurred
    copy of themselves if their shape differs) with a silent audio track, so Instagram can publish it
    as a Reel and add the chosen song. A single photo fills the whole frame, unchanged.
    """
    from apps.content.media_processing import resolve_ffmpeg_binary
    ffmpeg = resolve_ffmpeg_binary()
    if not ffmpeg:
        raise MetaPublishError("Making a Reel from photos needs ffmpeg (pip install imageio-ffmpeg).", retryable=False)
    n = len(image_paths)
    each = seconds_each or (SLIDESHOW_SINGLE_SECONDS if n == 1 else SLIDESHOW_SECONDS_PER_PHOTO)
    cmd = [ffmpeg, '-y', '-hide_banner', '-loglevel', 'error']
    for p in image_paths:
        cmd += ['-loop', '1', '-t', str(each), '-i', p]
    if audio_path:   # your own audio: the chosen part plays under the photos
        cmd += ['-ss', f'{max(0.0, audio_start):.2f}', '-t', str(each * n), '-i', audio_path]
    elif silent_track:
        cmd += ['-f', 'lavfi', '-t', str(each * n), '-i', 'anullsrc=r=44100:cl=stereo']
    fw, fh = slideshow_frame_size(image_paths[0])
    parts = []
    for i in range(n):
        parts.append(
            f"[{i}:v]split[a{i}][b{i}];"
            f"[a{i}]scale={fw}:{fh}:force_original_aspect_ratio=increase,crop={fw}:{fh},boxblur=30:5[bg{i}];"
            f"[b{i}]scale={fw}:{fh}:force_original_aspect_ratio=decrease:flags=lanczos[fg{i}];"
            f"[bg{i}][fg{i}]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p[v{i}]"
        )
    graph = ';'.join(parts) + ';' + ''.join(f'[v{i}]' for i in range(n)) + f'concat=n={n}:v=1:a=0[out]'
    has_audio = bool(audio_path) or silent_track
    cmd += ['-filter_complex', graph, '-map', '[out]'] + (['-map', f'{n}:a'] if has_audio else [])
    cmd += ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-tune', 'stillimage']
    cmd += (['-c:a', 'aac', '-b:a', '128k' if audio_path else '64k', '-shortest'] if has_audio else ['-an'])
    cmd += ['-movflags', '+faststart', out_path]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0 or not os.path.exists(out_path):
        raise MetaPublishError(f"Could not make the Reel from the photos: {(proc.stderr or '').strip()[-300:]}",
                               retryable=False)
    return out_path


def own_audio_of(post) -> dict | None:
    """The post's own audio file (uploaded by the user, with the chosen part), or None."""
    audio = getattr(post, 'audio', None) or {}
    if audio.get('kind') != 'own' or not audio.get('file'):
        return None
    from django.core.files.storage import default_storage
    try:
        path = default_storage.path(audio['file'])
        if path and os.path.exists(path):
            return {**audio, 'path': path, '_cleanup': False}
    except (NotImplementedError, ValueError, AttributeError):
        pass
    try:
        if not default_storage.exists(audio['file']):
            return None
        import tempfile
        ext = os.path.splitext(audio['file'])[1] or '.mp3'
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
        with default_storage.open(audio['file'], 'rb') as src:
            while True:
                chunk = src.read(256 * 1024)
                if not chunk:
                    break
                tmp.write(chunk)
        tmp.close()
        return {**audio, 'path': tmp.name, '_cleanup': True}
    except Exception:  # noqa: BLE001
        return None


def _video_with_own_audio(video_path, own, out_path) -> str:
    """Replace a video's sound with the chosen part of the user's audio file."""
    from apps.content.media_processing import resolve_ffmpeg_binary
    ffmpeg = resolve_ffmpeg_binary()
    if not ffmpeg:
        raise MetaPublishError("Adding your audio needs ffmpeg (pip install imageio-ffmpeg).", retryable=False)
    start = (own.get('start_ms') or 0) / 1000
    clip = (own.get('clip_ms') or 15000) / 1000
    cmd = [ffmpeg, '-y', '-hide_banner', '-loglevel', 'error', '-i', video_path,
           '-ss', f'{start:.2f}', '-t', f'{clip:.2f}', '-i', own['path'],
           '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '128k',
           '-shortest', '-movflags', '+faststart', out_path]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0 or not os.path.exists(out_path):
        raise MetaPublishError(f"Could not add your audio to the video: {(proc.stderr or '').strip()[-300:]}", retryable=False)
    return out_path


def _reel_video_for_post(post, assets) -> str:
    """Local MP4 for a post with a song: its video, or a slideshow made from its photos.
    With the user's own audio file, the chosen part of it becomes the Reel's sound."""
    own = own_audio_of(post)
    out_dir = os.path.join(settings.MEDIA_ROOT, 'reels')
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"post_{post.pk}_{uuid.uuid4().hex[:8]}.mp4")
    try:
        videos = [a for a in assets if a.file_type == 'video' and _asset_local_path(a)]
        if videos:
            return _video_with_own_audio(_asset_local_path(videos[0]), own, out) if own else _asset_local_path(videos[0])
        photos = [_asset_local_path(a) for a in assets if a.file_type != 'video']
        photos = [p for p in photos if p][:IG_CAROUSEL_MAX]
        if not photos:
            raise MetaPublishError("Add a photo or video to post with a song.", retryable=False)
        if own:
            clip = (own.get('clip_ms') or 15000) / 1000
            return build_photo_slideshow(photos, out, seconds_each=max(1.5, clip / len(photos)),
                                         audio_path=own['path'], audio_start=(own.get('start_ms') or 0) / 1000)
        # Instagram song: the video has no sound of its own, so Instagram's song is the only sound
        song_len = ((getattr(post, 'audio', None) or {}).get('clip_ms') or 0) / 1000
        if song_len:   # chosen length: the Reel lasts that long
            return build_photo_slideshow(photos, out, seconds_each=max(1.5, song_len / len(photos)), silent_track=False)
        return build_photo_slideshow(photos, out, silent_track=False)
    finally:
        if own and own.get('_cleanup') and own.get('path') and os.path.exists(own['path']):
            try:
                os.remove(own['path'])
            except OSError:
                pass


def instagram_extras(post, kind: str, media_index: int = 0) -> dict:
    """
    Tagged people / collaborators / location for an Instagram container.
    kind: 'image' (single photo), 'reel', 'carousel_child', 'carousel_parent'.
    """
    if post is None:
        return {}
    out = {}
    tags = getattr(post, 'user_tags', None) or []
    if kind in ('image', 'carousel_child'):
        mine = [{'username': t['username'], 'x': t.get('x', 0.5), 'y': t.get('y', 0.5)}
                for t in tags if int(t.get('media_index') or 0) == media_index]
        if mine:
            out['user_tags'] = json.dumps(mine)
    elif kind == 'reel' and tags:
        names = []
        for t in tags:
            if t['username'] not in names:
                names.append(t['username'])
        out['user_tags'] = json.dumps([{'username': n} for n in names])
    if kind in ('image', 'reel', 'carousel_parent'):
        if getattr(post, 'location_id', ''):
            out['location_id'] = post.location_id
        collabs = getattr(post, 'collaborators', None) or []
        if collabs:
            out['collaborators'] = json.dumps(collabs[:3])
    return out


def _audio_configuration(post) -> dict:
    audio = getattr(post, 'audio', None) or {}
    if audio.get('kind') == 'own':
        return {'own': True}   # our own file is mixed into the video; nothing to send to Meta
    if not audio.get('id'):
        return {}
    return {'audio_id': str(audio['id']), 'audio_volume': 100, 'video_volume': 30}


def _publish_facebook_multi_photo(account, token, caption, assets, retry_delays=None):
    """Facebook Page post with several photos: upload each unpublished, then one post with all of them."""
    page_id = account.external_id or account.account_id
    ids = []
    for mf in assets:
        if mf.file_type == 'video':
            continue  # Facebook multi-photo posts take photos only
        path = _asset_local_path(mf)
        if path:
            with open(path, 'rb') as fh:
                resp = _meta_request_with_retry(
                    'POST', f"{GRAPH_API_BASE}/{page_id}/photos",
                    data={'published': 'false', 'access_token': token},
                    files={'source': (os.path.basename(path), fh, mf.mime_type or 'image/jpeg')},
                    retry_delays=retry_delays, timeout=90, idempotent=True)
        elif mf.external_url:
            resp = _meta_request_with_retry('POST', f"{GRAPH_API_BASE}/{page_id}/photos",
                                            data={'published': 'false', 'url': mf.external_url, 'access_token': token},
                                            retry_delays=retry_delays, timeout=60, idempotent=True)
        else:
            continue
        if resp.get('id'):
            ids.append(resp['id'])
    if not ids:
        raise MetaPublishError("None of the photos could be uploaded to Facebook.", retryable=True)
    data = {'message': caption, 'access_token': token}
    for i, fbid in enumerate(ids):
        data[f'attached_media[{i}]'] = json.dumps({'media_fbid': fbid})
    resp = _meta_request_with_retry('POST', f"{GRAPH_API_BASE}/{page_id}/feed", data=data,
                                    retry_delays=retry_delays, timeout=30)
    post_id = resp.get('id')
    return post_id, f"https://www.facebook.com/{post_id}"


def _extract_meta_error(payload: dict, http_status: int | None = None) -> tuple[str, bool, dict]:
    err = payload.get('error') if isinstance(payload, dict) else None
    if isinstance(err, dict):
        code = err.get('code')
        subcode = err.get('error_subcode')
        msg = err.get('error_user_msg') or err.get('message') or 'Meta Graph API rejected request.'
        code_tag = f"(#{code}" + (f"/{subcode}" if subcode else '') + ")" if code is not None else ''
        formatted = f"Meta Error {code_tag}: {msg}".strip()
        retryable = bool(
            err.get('is_transient')
            or code in TRANSIENT_META_ERROR_CODES
            or (http_status is not None and (http_status == 429 or http_status >= 500))
        )
        return formatted, retryable, err

    msg = f"Meta Graph API HTTP {http_status}" if http_status else "Meta Graph API unknown error"
    retryable = bool(http_status is not None and (http_status == 429 or http_status >= 500))
    return msg, retryable, {}


# POST endpoints that create something visible: retrying them after the request
# may already have reached Meta (read timeout, 5xx) creates duplicate posts.
_NON_IDEMPOTENT_SUFFIXES = ('/feed', '/photos', '/videos', '/media_publish', '/comments', '/replies')


def _is_non_idempotent(method: str, url: str) -> bool:
    if (method or '').upper() != 'POST':
        return False
    path = (url or '').split('?', 1)[0].rstrip('/')
    return path.endswith(_NON_IDEMPOTENT_SUFFIXES)


def _request_never_reached_meta(exc) -> bool:
    """True only for failures that happen before the request body was sent."""
    if isinstance(exc, requests.exceptions.ReadTimeout):
        return False
    return isinstance(exc, (requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError)) \
        and 'Read timed out' not in str(exc)


def _meta_request_with_retry(method: str, url: str, *, retry_delays=None, timeout: int = 20,
                             idempotent: bool | None = None, **kwargs) -> dict:
    """
    Execute an HTTP call against Meta Graph API with exponential backoff on
    network failures, HTTP 429, 5xx, or Meta transient error codes.

    Non-idempotent publish POSTs (/feed, /photos, /videos, /media_publish,
    /comments) are retried only when Meta definitely did not act on them:
    connection failures before sending, or an explicit rate-limit rejection.
    """
    delays = retry_delays
    if delays is None:
        delays = getattr(settings, 'META_PUBLISH_RETRY_DELAYS', (1, 2, 4))
    if idempotent is None:
        idempotent = not _is_non_idempotent(method, url)

    max_tries = len(delays) + 1
    last_exc = None

    for attempt in range(max_tries):
        try:
            resp = requests.request(method, url, timeout=timeout, **kwargs)
            try:
                data = resp.json()
            except ValueError:
                data = {'raw': getattr(resp, 'text', '')}

            has_meta_error = isinstance(data, dict) and 'error' in data
            if resp.status_code >= 400 or has_meta_error:
                formatted, retryable, meta_err = _extract_meta_error(data, resp.status_code)
                if retryable and not idempotent:
                    # A structured Meta error (rate limit, is_transient, code 1/2...) is an explicit
                    # rejection and safe to repeat. A bare 5xx from a gateway may still have created the post.
                    if not (resp.status_code == 429 or (isinstance(meta_err, dict) and meta_err)):
                        raise MetaPublishError(
                            f"{formatted} (Meta may have published this already, check the page before retrying.)",
                            retryable=False, meta_error=meta_err)
                if retryable and attempt < len(delays):
                    time.sleep(delays[attempt])
                    continue
                raise MetaPublishError(formatted, retryable=retryable, meta_error=meta_err)

            return data if isinstance(data, dict) else {}

        except requests.RequestException as exc:
            last_exc = exc
            if not idempotent and not _request_never_reached_meta(exc):
                raise MetaPublishError(
                    "Meta did not answer in time, so the post may already be live. "
                    "Check the page before posting again.",
                    retryable=False,
                ) from exc
            if attempt < len(delays):
                time.sleep(delays[attempt])
                continue
            raise MetaPublishError(f"Network error contacting Meta Graph API: {exc}", retryable=True) from exc

    raise MetaPublishError(f"Meta Graph API request failed: {last_exc}", retryable=True)


def _upload_resumable_video(upload_uri: str, token: str, path: str, timeout: int = 600) -> None:
    """Send the video bytes straight to Instagram (resumable upload) - no public URL needed."""
    size = os.path.getsize(path)
    with open(path, 'rb') as fh:
        try:
            resp = requests.post(
                upload_uri,
                headers={'Authorization': f'OAuth {token}', 'offset': '0', 'file_size': str(size)},
                data=fh,
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise MetaPublishError(f"Network error uploading the video to Instagram: {exc}", retryable=True) from exc
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400 or (isinstance(data, dict) and (data.get('error') or data.get('debug_info'))):
        msg = ''
        if isinstance(data, dict):
            err = data.get('error') or data.get('debug_info') or {}
            msg = err.get('message') if isinstance(err, dict) else str(err)
        raise MetaPublishError(f"Instagram rejected the video upload: {msg or resp.status_code}", retryable=resp.status_code >= 500)


def _publish_instagram(account: SocialAccount, token: str, caption: str, media_url: str,
                       format_type: str, post_target: PostTarget | None,
                       poll_delays=None, retry_delays=None, local_file=None, audio=None,
                       extras=None) -> tuple[str, str]:
    ig_user_id = account.external_id or account.account_id
    is_video_post = format_type in ('reel', 'video') or (format_type == 'story' and local_file and local_file[1])
    resumable_path = None
    if not media_url and local_file and local_file[1]:
        resumable_path = local_file[0]   # video on this PC -> resumable upload, no public URL needed
    if not media_url and not resumable_path:
        raise MetaPublishError(
            "Instagram publishing requires a publicly reachable media URL "
            "(attach an https:// asset or configure META_PUBLIC_MEDIA_BASE_URL).",
            retryable=False,
        )

    container_url = f"{graph_base(account)}/{ig_user_id}/media"
    if resumable_path:
        payload = {
            'media_type': 'STORIES' if format_type == 'story' else 'REELS',
            'upload_type': 'resumable',
            'access_token': token,
        }
        if format_type != 'story':
            payload.update({'caption': caption, 'share_to_feed': 'true'})
            if audio:
                payload['audio_configuration'] = json.dumps(audio)
            payload.update(extras or {})
    elif format_type == 'reel' or format_type == 'video':
        payload = {
            'media_type': 'REELS',
            'video_url': media_url,
            'caption': caption,
            'share_to_feed': 'true',
            'access_token': token,
        }
        if audio:
            payload['audio_configuration'] = json.dumps(audio)
        payload.update(extras or {})
    elif format_type == 'story':
        key = 'video_url' if any(media_url.lower().endswith(ext) for ext in ('.mp4', '.mov', '.webm')) else 'image_url'
        payload = {
            'media_type': 'STORIES',
            key: media_url,
            'access_token': token,
        }
    else:
        payload = {
            'image_url': media_url,
            'caption': caption,
            'access_token': token,
        }
        payload.update(extras or {})

    # Step 1: Create Container (or reuse an already-finished container after a worker restart)
    container_id = ''
    finished = False
    existing_cid = getattr(post_target, 'container_id', '') if post_target is not None else ''
    if existing_cid:
        try:
            probe = _meta_request_with_retry(
                'GET',
                f"{graph_base(account)}/{existing_cid}",
                params={'fields': 'status_code,status', 'access_token': token},
                retry_delays=(0,),
                timeout=15,
            )
            probe_status = (probe.get('status_code') or '').upper()
        except Exception:  # noqa: BLE001
            probe_status = ''
        if probe_status == 'PUBLISHED':
            # An earlier attempt already went live; publishing a new container would duplicate it.
            raise MetaPublishError(
                "This post looks already published on Instagram (its container was used). "
                "Check the profile before posting again.",
                retryable=False,
            )
        if probe_status == 'FINISHED':
            container_id = existing_cid
            finished = True

    if not container_id:
        c_resp = _meta_request_with_retry('POST', container_url, data=payload, retry_delays=retry_delays, timeout=25)
        container_id = c_resp.get('id')
        if not container_id:
            raise MetaPublishError("Instagram did not return a media container ID.", retryable=True)

        if post_target is not None:
            post_target.container_id = container_id
            post_target.save(update_fields=['container_id', 'updated_at'])

        if resumable_path:
            upload_uri = c_resp.get('uri') or f"https://rupload.facebook.com/ig-api-upload/{GRAPH_API_VERSION}/{container_id}"
            _upload_resumable_video(upload_uri, token, resumable_path)

    # Step 2: Poll container status until FINISHED (videos take longer to process)
    effective_poll_delays = poll_delays
    if effective_poll_delays is None:
        effective_poll_delays = getattr(settings, 'META_CONTAINER_POLL_DELAYS', None) or (
            (3, 5, 5) + (5,) * 40 if is_video_post else (2, 3, 5, 5, 5, 5)
        )

    status_url = f"{graph_base(account)}/{container_id}"
    last_status = ''
    for wait_sec in ([] if finished else effective_poll_delays):
        s_resp = _meta_request_with_retry(
            'GET',
            status_url,
            params={'fields': 'status_code,status', 'access_token': token},
            retry_delays=retry_delays,
            timeout=15,
        )
        status_code = (s_resp.get('status_code') or '').upper()
        last_status = status_code or str(s_resp.get('status') or '')
        if status_code in ('FINISHED', 'PUBLISHED'):
            finished = True
            break
        if status_code in ('ERROR', 'EXPIRED'):
            raise MetaPublishError(
                f"Instagram media container failed ({status_code}): {s_resp.get('status') or 'Processing error'}",
                retryable=False,
            )
        if wait_sec:
            time.sleep(wait_sec)

    if not finished:
        # Final status check before giving up on container readiness
        s_resp = _meta_request_with_retry(
            'GET',
            status_url,
            params={'fields': 'status_code,status', 'access_token': token},
            retry_delays=retry_delays,
            timeout=15,
        )
        status_code = (s_resp.get('status_code') or '').upper()
        if status_code in ('FINISHED', 'PUBLISHED'):
            finished = True
        elif status_code in ('ERROR', 'EXPIRED'):
            raise MetaPublishError(
                f"Instagram media container failed ({status_code}): {s_resp.get('status') or 'Processing error'}",
                retryable=False,
            )

    if not finished:
        raise MetaPublishError(
            f"Instagram container {container_id} still processing (last status: {last_status or 'IN_PROGRESS'}).",
            retryable=True,
        )

    # Step 3: Publish Container
    pub_url = f"{graph_base(account)}/{ig_user_id}/media_publish"
    pub_resp = _meta_request_with_retry(
        'POST',
        pub_url,
        data={'creation_id': container_id, 'access_token': token},
        retry_delays=retry_delays,
        timeout=20,
    )
    post_id = pub_resp.get('id')
    if not post_id:
        raise MetaPublishError("Instagram media_publish did not return a post ID.", retryable=True)

    return post_id, _instagram_permalink(account, post_id, token)


def _instagram_permalink(account, media_id, token):
    """Ask Instagram for the real post link (the media ID is not the URL code)."""
    try:
        resp = requests.get(
            f"{graph_base(account)}/{media_id}",
            params={'fields': 'permalink', 'access_token': token},
            timeout=15,
        )
        link = (resp.json() or {}).get('permalink') if resp.ok else ''
        if link:
            return link
    except Exception:  # noqa: BLE001 - the post is live; a missing link is not fatal
        pass
    username = (getattr(account, 'username', '') or '').lstrip('@')
    return f"https://www.instagram.com/{username}/" if username else 'https://www.instagram.com/'


def _publish_facebook(account: SocialAccount, token: str, caption: str, media_url: str,
                      format_type: str, is_video: bool, retry_delays=None, local_file=None) -> tuple[str, str]:
    page_id = account.external_id or account.account_id
    if not media_url and local_file:
        path, file_is_video, mime = local_file
        with open(path, 'rb') as fh:
            if file_is_video:
                resp = _meta_request_with_retry(
                    'POST', f"{GRAPH_API_BASE}/{page_id}/videos",
                    data={'description': caption, 'access_token': token},
                    files={'source': (os.path.basename(path), fh, mime)},
                    retry_delays=retry_delays, timeout=180,
                )
                post_id = resp.get('id')
                return post_id, f"https://www.facebook.com/{page_id}/videos/{post_id}/"
            resp = _meta_request_with_retry(
                'POST', f"{GRAPH_API_BASE}/{page_id}/photos",
                data={'message': caption, 'access_token': token},
                files={'source': (os.path.basename(path), fh, mime)},
                retry_delays=retry_delays, timeout=90,
            )
        post_id = resp.get('post_id') or resp.get('id')
        return post_id, f"https://www.facebook.com/{page_id}/posts/{post_id}"
    if (is_video or format_type in ('reel', 'video')) and media_url:
        endpoint = f"{GRAPH_API_BASE}/{page_id}/videos"
        payload = {
            'file_url': media_url,
            'description': caption,
            'access_token': token,
        }
        resp = _meta_request_with_retry('POST', endpoint, data=payload, retry_delays=retry_delays, timeout=25)
        post_id = resp.get('id')
        permalink = f"https://www.facebook.com/{page_id}/videos/{post_id}/"
        return post_id, permalink

    if media_url:
        endpoint = f"{GRAPH_API_BASE}/{page_id}/photos"
        payload = {
            'url': media_url,
            'message': caption,
            'access_token': token,
        }
        resp = _meta_request_with_retry('POST', endpoint, data=payload, retry_delays=retry_delays, timeout=20)
        post_id = resp.get('post_id') or resp.get('id')
        permalink = f"https://www.facebook.com/{page_id}/posts/{post_id}"
        return post_id, permalink

    if not caption.strip():
        raise MetaPublishError("Facebook Page post requires either a caption message or media.", retryable=False)

    endpoint = f"{GRAPH_API_BASE}/{page_id}/feed"
    resp = _meta_request_with_retry(
        'POST',
        endpoint,
        data={'message': caption, 'access_token': token},
        retry_delays=retry_delays,
        timeout=20,
    )
    post_id = resp.get('id')
    permalink = f"https://www.facebook.com/{page_id}/posts/{post_id}"
    return post_id, permalink


def _publish_target_impl(
    post_target: PostTarget,
    *,
    media_url: str = '',
    scheduled_post=None,
    poll_delays=None,
    retry_delays=None,
) -> dict:
    """
    Publish a single PostTarget with idempotency guarantees, per-target status updates,
    Instagram container creation + polling + publish (with REELS support), and Facebook
    Page photo/video/feed endpoints.
    """
    account = post_target.account
    post = post_target.post
    caption = (post_target.custom_caption or (post.caption_text if post else '') or '').strip()
    # Location is tagged only through its place ID (location_id); it is never added to the caption.
    format_type = post.post_type if post else 'feed'

    # Idempotency check: same target or sibling sharing idempotency_key already published
    if post_target.status == 'published' and post_target.external_post_id:
        return {
            'success': True,
            'idempotent': True,
            'account_id': account.id,
            'account_name': account.username,
            'platform': account.platform,
            'platform_post_id': post_target.external_post_id,
            'permalink': post_target.permalink,
            'publishing_mode': account.publishing_mode,
        }

    if post_target.idempotency_key:
        existing_done = (
            PostTarget.objects.filter(
                idempotency_key=post_target.idempotency_key,
                status='published',
            )
            .exclude(external_post_id='')
            .first()
        )
        if existing_done:
            post_target.status = 'published'
            post_target.external_post_id = existing_done.external_post_id
            post_target.container_id = existing_done.container_id
            post_target.permalink = existing_done.permalink
            post_target.published_at = existing_done.published_at
            post_target.error_message = ''
            post_target.save()
            return {
                'success': True,
                'idempotent': True,
                'account_id': account.id,
                'account_name': account.username,
                'platform': account.platform,
                'platform_post_id': existing_done.external_post_id,
                'permalink': existing_done.permalink,
                'publishing_mode': account.publishing_mode,
            }

    # Notification / non-Meta reminder channels
    if account.publishing_mode == 'notification' or account.platform not in ('instagram', 'facebook'):
        reminder_id = f"reminder_{account.platform}_{uuid.uuid4().hex[:10]}"
        post_target.status = 'reminder_sent'
        post_target.external_post_id = reminder_id
        post_target.published_at = timezone.now()
        post_target.error_message = ''
        post_target.save()

        owner_user = post.author if post and post.author else None
        if owner_user:
            Notification.objects.create(
                organization=post_target.organization,
                user=owner_user,
                account=account,
                title=f"Reminder: Publish to {account.platform.title()} ({account.username})",
                description=f'"{post.title if post else "Post"}" is ready for manual publishing: {caption[:140]}',
                notification_type='warning',
                category='publishing',
                action_link='/schedule-post',
                metadata={'post_id': post.id if post else None, 'target_id': post_target.id},
            )
        if scheduled_post:
            PublishingHistory.objects.create(
                organization=post_target.organization,
                scheduled_post=scheduled_post,
                social_account=account,
                platform_post_id=reminder_id,
                status='success',
            )
        return {
            'success': True,
            'reminder': True,
            'account_id': account.id,
            'account_name': account.username,
            'platform': account.platform,
            'platform_post_id': reminder_id,
            'permalink': '',
            'publishing_mode': 'notification',
        }

    # Verify OAuth Token validity
    raw_token = account.get_access_token()
    if not raw_token:
        raise MetaPublishError(
            f"Missing Meta OAuth access token for {account.username}. Please reconnect the account.",
            retryable=False,
        )
    if account.status in ('expired', 'disconnected'):
        raise MetaPublishError(
            f"Account {account.username} is {account.status}. Reconnect via Meta OAuth to publish.",
            retryable=False,
        )
    if account.token_expires_at and account.token_expires_at <= timezone.now():
        account.status = 'expired'
        account.save(update_fields=['status'])
        raise MetaPublishError(
            f"OAuth access token for {account.username} expired. Reconnect via Meta OAuth.",
            retryable=False,
        )

    post_target.status = 'publishing'
    post_target.error_message = ''
    post_target.save(update_fields=['status', 'error_message', 'updated_at'])

    from .demo_service import is_demo_account, simulate_publish
    assets = _post_media_assets(post) if not is_demo_account(account) else []
    audio_cfg = _audio_configuration(post) if post else {}
    photo_assets = [a for a in assets if a.file_type != 'video']
    if audio_cfg and len(assets) > 1 and format_type != 'reel':
        audio_cfg = {}  # several photos as a carousel: Meta's API can't attach a song to a carousel
    if audio_cfg and format_type == 'feed' and assets and not any(a.file_type == 'video' for a in assets):
        audio_cfg = {}  # "Photo only" chosen: post the photo itself (Meta can't put a song on a photo post)
    special = (not is_demo_account(account)) and (
        (account.platform == 'instagram' and audio_cfg and format_type != 'story')
        or (account.platform == 'instagram' and len(assets) > 1 and format_type not in ('story', 'reel'))
        or (account.platform == 'facebook' and len(photo_assets) > 1)
    )

    resolved_url, is_video = resolve_publishable_media(post=post, media_url=media_url, format_type=format_type)
    effective_format = 'video' if (is_video and format_type == 'feed') else format_type

    local_file = None if resolved_url else _local_media_file(post)
    if special:
        pass  # carousel / multi-photo / Reel-with-song prepare their own media below
    elif (resolved_url and not is_demo_account(account) and account.platform == 'instagram'
            and not is_video and effective_format not in ('reel', 'video')):
        # Public address available (tunnel): still fit the photo into Instagram's 4:5..1.91:1 range
        local_img = _local_media_file(post)
        if local_img and not local_img[1]:
            fitted = _fit_image_for_instagram(local_img[0])
            if fitted != local_img[0] and '/' in resolved_url:
                resolved_url = f"{resolved_url.rsplit('/', 1)[0]}/{os.path.basename(fitted)}"
    if (not special and not is_demo_account(account) and account.platform == 'instagram'
            and not resolved_url and local_file and not local_file[1]):
        # Photo on this PC and no public URL: host it on Facebook's CDN via the linked Page.
        # (Videos don't need this - they are sent straight to Instagram with a resumable upload.)
        ig_path = _fit_image_for_instagram(local_file[0])
        resolved_url = _host_on_facebook_cdn(account, ig_path, False, 'image/jpeg', retry_delays=retry_delays)

    if is_demo_account(account):
        post_id, permalink = simulate_publish(account, post, post_target)
    elif account.platform == 'instagram' and audio_cfg and format_type != 'story':
        # Song chosen: publish a Reel (the video, or a slideshow of the photos) with the song attached
        reel_path = _reel_video_for_post(post, assets)
        song_cfg = None if audio_cfg.get('own') else audio_cfg
        reel_url = _public_url_for_file(reel_path) if song_cfg else ''
        try:
            # Meta documents the song (audio_configuration) with video_url, so send a web address when we have one
            post_id, permalink = _publish_instagram(
                account, raw_token, caption, reel_url, 'reel', post_target,
                poll_delays=poll_delays, retry_delays=retry_delays,
                local_file=None if reel_url else (reel_path, True, 'video/mp4'), audio=song_cfg,
                extras=instagram_extras(post, 'reel'),
            )
        except MetaPublishError as exc:
            if not reel_url or 'download' not in str(exc).lower() and 'fetch' not in str(exc).lower():
                raise
            post_id, permalink = _publish_instagram(   # address not reachable: send the file itself
                account, raw_token, caption, '', 'reel', post_target,
                poll_delays=poll_delays, retry_delays=retry_delays,
                local_file=(reel_path, True, 'video/mp4'), audio=song_cfg,
                extras=instagram_extras(post, 'reel'),
            )
        _check_song_attached(account, raw_token, post_id, post_target, audio_cfg, reel_url)
    elif account.platform == 'instagram' and len(assets) > 1 and format_type not in ('story', 'reel'):
        post_id, permalink = _publish_instagram_carousel(
            account, raw_token, caption, assets, post_target, poll_delays=poll_delays, retry_delays=retry_delays)
    elif account.platform == 'facebook' and len(photo_assets) > 1:
        post_id, permalink = _publish_facebook_multi_photo(account, raw_token, caption, photo_assets, retry_delays)
    elif account.platform == 'instagram':
        post_id, permalink = _publish_instagram(
            account,
            raw_token,
            caption,
            resolved_url,
            effective_format if effective_format != 'video' else 'reel',
            post_target,
            poll_delays=poll_delays,
            retry_delays=retry_delays,
            local_file=local_file,
            extras=instagram_extras(
                post, 'reel' if (is_video or effective_format in ('reel', 'video')) else 'image')
            if effective_format != 'story' else {},
        )
    else:
        post_id, permalink = _publish_facebook(
            account,
            raw_token,
            caption,
            resolved_url,
            # a song makes the Instagram post a Reel; Facebook just gets the photo
            effective_format if is_video else 'feed',
            is_video=is_video,
            retry_delays=retry_delays,
            local_file=local_file,
        )

    post_target.status = 'published'
    post_target.external_post_id = post_id or ''
    post_target.permalink = permalink
    post_target.published_at = timezone.now()
    post_target.error_message = ''
    post_target.save()

    first_comment_id = _post_first_comment(account, raw_token, post, post_id)

    if scheduled_post:
        PublishingHistory.objects.create(
            organization=post_target.organization,
            scheduled_post=scheduled_post,
            social_account=account,
            platform_post_id=post_id or '',
            status='success',
        )

    account.last_synced_at = timezone.now()
    account.save(update_fields=['last_synced_at'])

    return {
        'success': True,
        'account_id': account.id,
        'account_name': account.username,
        'platform': account.platform,
        'platform_post_id': post_id,
        'permalink': permalink,
        'publishing_mode': 'automatic',
        'first_comment_id': first_comment_id,
    }


def _post_first_comment(account: SocialAccount, token: str, post, platform_post_id: str) -> str:
    """Post the post's "first comment" under the freshly published post. Never fails the publish:
    a problem only creates a notification."""
    text = (getattr(post, 'first_comment', '') or '').strip() if post else ''
    if not text or not platform_post_id:
        return ''
    from .demo_service import is_demo_account
    try:
        if is_demo_account(account):
            return f"demo_comment_{uuid.uuid4().hex[:10]}"
        if account.platform == 'facebook':
            tokens = _page_tokens_for(account) or [(None, token)]
            comment_token = tokens[0][1]
        else:
            comment_token = token
        res = _meta_request_with_retry(
            'POST', f"{graph_base(account)}/{platform_post_id}/comments",
            data={'message': text[:2200], 'access_token': comment_token},
            retry_delays=[2, 5],
        )
        return str(res.get('id') or '')
    except Exception as exc:  # noqa: BLE001
        logger.warning('First comment failed for %s: %s', account.username, exc)
        owner = post.author if post and post.author else None
        if owner:
            Notification.objects.create(
                organization=account.organization, user=owner, account=account,
                title=f'First comment not posted on {account.username}',
                description=f'The post is live, but the first comment could not be added: {getattr(exc, "message", exc)}',
                notification_type='warning', category='publishing', action_link='/schedule-post',
                metadata={'post_id': post.id},
            )
        return ''


def _public_url_for_file(path) -> str:
    """Web address of a file under MEDIA_ROOT when a public address (tunnel) is set, else ''."""
    base = _public_base()
    if not base or not path:
        return ''
    try:
        rel = os.path.relpath(path, settings.MEDIA_ROOT).replace(os.sep, '/')
    except ValueError:
        return ''
    if rel.startswith('..'):
        return ''
    return f"{base.rstrip('/')}/{settings.MEDIA_URL.strip('/')}/{rel}"


def _check_song_attached(account, token, media_id, post_target, audio_cfg, reel_url) -> None:
    """After publishing a Reel with a song, ask Instagram which audio it used and note it in
    backend/publish_debug.log (MUSIC = the song is on the Reel, ORIGINAL_SOUND = it was not added)."""
    try:
        info = {}
        if media_id and account.connection_source != 'instagram_login':
            info = requests.get(f"{graph_base(account)}/{media_id}",
                                params={'fields': 'media_audio_type,media_product_type', 'access_token': token},
                                timeout=15).json()
        from pathlib import Path
        sent = 'own audio file' if audio_cfg.get('own') else f"song audio_id={audio_cfg.get('audio_id')}"
        line = (f"{timezone.now():%Y-%m-%d %H:%M:%S} | SONG CHECK @{account.username} | post "
                f"{getattr(post_target, 'post_id', '')} | sent {sent} via {'video_url' if reel_url else 'file upload'} | "
                f"instagram says audio={info.get('media_audio_type') or info.get('error', {}).get('message', '?') if isinstance(info, dict) else '?'}\n")
        with open(Path(settings.BASE_DIR) / 'publish_debug.log', 'a', encoding='utf-8') as fh:
            fh.write(line)
        result = info.get('media_audio_type') if isinstance(info, dict) else None
        post = getattr(post_target, 'post', None)
        if result and post is not None and not audio_cfg.get('own'):
            # remembered so Create Post can warn when Instagram does not add songs for this account
            post.audio = {**(post.audio or {}), 'ig_audio_result': str(result)[:40]}
            post.save(update_fields=['audio'])
    except Exception:  # noqa: BLE001 - checking must never break publishing
        pass


def last_song_result(account) -> str:
    """What Instagram did with the last Instagram song we sent for this account:
    'MUSIC' (song added), 'ORIGINAL_SOUND' (song not added) or '' (not tried yet)."""
    try:
        from apps.content.models import PostTarget
        pt = (PostTarget.objects.filter(account=account, post__audio__has_key='ig_audio_result')
              .select_related('post').order_by('-id').first())
        return (pt.post.audio or {}).get('ig_audio_result', '') if pt else ''
    except Exception:  # noqa: BLE001
        return ''


def _log_publish_problem(post_target, exc) -> None:
    """Append publish failures to backend/publish_debug.log (readable without a database tool)."""
    try:
        from pathlib import Path
        acc = post_target.account
        line = (f"{timezone.now():%Y-%m-%d %H:%M:%S} | {acc.platform} @{acc.username} (id {acc.id}) | "
                f"post {post_target.post_id} | {type(exc).__name__}: {getattr(exc, 'message', exc)} | "
                f"meta={getattr(exc, 'meta_error', {})}\n")
        log_path = Path(settings.BASE_DIR) / 'publish_debug.log'
        with open(log_path, 'a', encoding='utf-8') as fh:
            fh.write(line)
    except Exception:  # noqa: BLE001 - logging must never break publishing
        pass


def publish_target_to_meta(post_target: PostTarget, **kwargs) -> dict:
    try:
        return _publish_target_impl(post_target, **kwargs)
    except Exception as exc:
        _log_publish_problem(post_target, exc)
        raise



def publish_to_meta(
    account: SocialAccount,
    caption: str,
    media_url: str = '',
    format_type: str = 'feed',
    scheduled_post=None,
    post_target: PostTarget | None = None,
    poll_delays=None,
    retry_delays=None,
) -> dict:
    """
    Compatibility wrapper ensuring a PostTarget exists and catching MetaPublishError
    into structured dictionary output + PublishingHistory failure logs.
    """
    if post_target is None and scheduled_post and scheduled_post.post:
        post_target, _ = PostTarget.objects.get_or_create(
            post=scheduled_post.post,
            account=account,
            defaults={
                'organization': account.organization,
                'custom_caption': caption,
                'status': 'queued',
                'scheduled_at': scheduled_post.scheduled_time,
                'idempotency_key': f"pt-{scheduled_post.post_id}-{account.id}-{uuid.uuid4().hex[:10]}",
            },
        )

    try:
        if post_target is not None:
            return publish_target_to_meta(
                post_target,
                media_url=media_url,
                scheduled_post=scheduled_post,
                poll_delays=poll_delays,
                retry_delays=retry_delays,
            )

        # Direct publish without persisted PostTarget
        raw_token = account.get_access_token()
        if not raw_token:
            raise MetaPublishError(f"Missing OAuth token for {account.username}.", retryable=False)
        resolved_url, is_video = resolve_publishable_media(media_url=media_url, format_type=format_type)
        if account.platform == 'instagram':
            post_id, permalink = _publish_instagram(
                account, raw_token, caption, resolved_url, format_type, None,
                poll_delays=poll_delays, retry_delays=retry_delays,
            )
        else:
            post_id, permalink = _publish_facebook(
                account, raw_token, caption, resolved_url, format_type, is_video=is_video,
                retry_delays=retry_delays,
            )
        return {
            'success': True,
            'account_id': account.id,
            'account_name': account.username,
            'platform': account.platform,
            'platform_post_id': post_id,
            'permalink': permalink,
            'publishing_mode': 'automatic',
        }
    except Exception as exc:
        error_msg = getattr(exc, 'message', None) or str(exc)
        if post_target is not None:
            post_target.status = 'failed'
            post_target.error_message = error_msg
            post_target.save(update_fields=['status', 'error_message', 'updated_at'])
        if scheduled_post:
            PublishingHistory.objects.create(
                organization=account.organization,
                scheduled_post=scheduled_post,
                social_account=account,
                status='failed',
                error_message=error_msg,
            )
        return {
            'success': False,
            'retryable': bool(getattr(exc, 'retryable', False)),
            'account_id': account.id,
            'account_name': account.username,
            'platform': account.platform,
            'error': error_msg,
            'publishing_mode': account.publishing_mode,
        }
