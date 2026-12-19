"""
Google Photos Picker API service for importing RAW videos and photos directly
from Google Photos (`https://photospicker.googleapis.com/v1`).
"""
from __future__ import annotations

import hashlib
import json
import hmac
import html as _html
import logging
import os
import time
import uuid
from datetime import timedelta
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.core.files import File as DjangoFile
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils import timezone

from apps.accounts.security_utils import is_s3_storage_active
from .media_processing import process_image_file, process_video_file
from .models import GooglePhotosConnection, MediaAsset

logger = logging.getLogger(__name__)

GOOGLE_AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
GOOGLE_TOKEN_URL = 'https://oauth2.googleapis.com/token'
GOOGLE_USERINFO_URL = 'https://www.googleapis.com/oauth2/v2/userinfo'
PHOTOSPICKER_BASE = 'https://photospicker.googleapis.com/v1'
PHOTOSPICKER_SCOPES = (
    'https://www.googleapis.com/auth/photospicker.mediaitems.readonly '
    'https://www.googleapis.com/auth/userinfo.email '
    'openid'
)


class GooglePhotosError(Exception):
    """User-friendly Google Photos Picker / OAuth error."""


def is_configured() -> bool:
    return bool(
        getattr(settings, 'GOOGLE_PHOTOS_CLIENT_ID', '').strip()
        and getattr(settings, 'GOOGLE_PHOTOS_CLIENT_SECRET', '').strip()
    )


def resolve_redirect_uri(request=None) -> str:
    configured = (getattr(settings, 'GOOGLE_PHOTOS_REDIRECT_URI', '') or '').strip()
    if configured:
        return configured
    if request is not None:
        return request.build_absolute_uri('/api/content/google-photos/callback/')
    base = (getattr(settings, 'PUBLIC_BASE_URL', '') or getattr(settings, 'FRONTEND_URL', '') or 'http://localhost:8000').rstrip('/')
    return f'{base}/api/content/google-photos/callback/'


def _sign_state(org_id: int, user_id: int) -> str:
    ts = str(int(time.time()))
    payload = f'{org_id}:{user_id}:{ts}'
    sig = hmac.new(settings.SECRET_KEY.encode('utf-8'), payload.encode('utf-8'), hashlib.sha256).hexdigest()[:24]
    return f'{payload}:{sig}'


def verify_state(state: str, max_age_seconds: int = 1800) -> tuple[int, int]:
    parts = (state or '').split(':')
    if len(parts) != 4:
        raise GooglePhotosError('Invalid OAuth state parameter.')
    org_s, user_s, ts_s, sig = parts
    payload = f'{org_s}:{user_s}:{ts_s}'
    expected = hmac.new(settings.SECRET_KEY.encode('utf-8'), payload.encode('utf-8'), hashlib.sha256).hexdigest()[:24]
    if not hmac.compare_digest(sig, expected):
        raise GooglePhotosError('OAuth state signature mismatch.')
    try:
        ts_val = int(ts_s)
        org_val = int(org_s)
        user_val = int(user_s)
    except ValueError as exc:
        raise GooglePhotosError('Malformed OAuth state parameter.') from exc
    if abs(int(time.time()) - ts_val) > max_age_seconds:
        raise GooglePhotosError('Google Photos sign-in session expired. Please try connecting again.')
    return org_val, user_val


def build_auth_url(org_id: int, user_id: int, request=None) -> str:
    if not is_configured():
        raise GooglePhotosError(
            'Google Photos Picker credentials (GOOGLE_PHOTOS_CLIENT_ID / GOOGLE_PHOTOS_CLIENT_SECRET) '
            'are not configured on the server yet.'
        )
    params = {
        'client_id': settings.GOOGLE_PHOTOS_CLIENT_ID.strip(),
        'redirect_uri': resolve_redirect_uri(request),
        'response_type': 'code',
        'scope': PHOTOSPICKER_SCOPES,
        'access_type': 'offline',
        'prompt': 'consent',
        'include_granted_scopes': 'true',
        'state': _sign_state(org_id, user_id),
    }
    return f'{GOOGLE_AUTH_URL}?{urlencode(params)}'


def exchange_code_for_connection(code: str, state: str, request=None) -> GooglePhotosConnection:
    from django.contrib.auth.models import User
    from apps.accounts.models import Organization

    if not is_configured():
        raise GooglePhotosError('Google Photos Picker credentials are not configured.')

    org_id, user_id = verify_state(state)
    org = Organization.objects.get(pk=org_id)
    user = User.objects.get(pk=user_id)

    resp = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            'code': code,
            'client_id': settings.GOOGLE_PHOTOS_CLIENT_ID.strip(),
            'client_secret': settings.GOOGLE_PHOTOS_CLIENT_SECRET.strip(),
            'redirect_uri': resolve_redirect_uri(request),
            'grant_type': 'authorization_code',
        },
        timeout=20,
    )
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        data = {}
    if resp.status_code >= 400 or not data.get('access_token'):
        msg = data.get('error_description') or data.get('error') or 'Could not connect Google Photos.'
        raise GooglePhotosError(msg)

    access_token = data['access_token']
    refresh_token = data.get('refresh_token', '')
    expires_in = int(data.get('expires_in') or 3600)

    email = ''
    try:
        uinfo = requests.get(
            GOOGLE_USERINFO_URL,
            headers={'Authorization': f'Bearer {access_token}'},
            timeout=10,
        )
        if uinfo.status_code == 200:
            email = (uinfo.json() or {}).get('email', '')
    except Exception:
        pass

    conn, _ = GooglePhotosConnection.objects.get_or_create(organization=org, user=user)
    conn.set_tokens(access_token=access_token, refresh_token=refresh_token or conn.get_refresh_token())
    conn.token_expires_at = timezone.now() + timedelta(seconds=max(60, expires_in - 60))
    conn.scopes = data.get('scope') or PHOTOSPICKER_SCOPES
    conn.google_email = email or conn.google_email
    conn.status = 'connected'
    conn.save()
    return conn


def ensure_fresh_access_token(conn: GooglePhotosConnection) -> str:
    if not conn or conn.status != 'connected':
        raise GooglePhotosError('Google Photos is not connected. Click "Connect Google Photos" first.')
    now = timezone.now()
    access = conn.get_access_token()
    if access and conn.token_expires_at and conn.token_expires_at > now + timedelta(seconds=60):
        return access

    refresh = conn.get_refresh_token()
    if not refresh:
        if access:
            return access
        raise GooglePhotosError('Google Photos session expired. Please reconnect Google Photos.')

    if not is_configured():
        raise GooglePhotosError('Google Photos Picker credentials are not configured.')

    resp = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            'client_id': settings.GOOGLE_PHOTOS_CLIENT_ID.strip(),
            'client_secret': settings.GOOGLE_PHOTOS_CLIENT_SECRET.strip(),
            'refresh_token': refresh,
            'grant_type': 'refresh_token',
        },
        timeout=20,
    )
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        data = {}
    if resp.status_code >= 400 or not data.get('access_token'):
        conn.status = 'expired'
        conn.save(update_fields=['status', 'updated_at'])
        raise GooglePhotosError(data.get('error_description') or 'Google Photos token expired. Please reconnect.')

    expires_in = int(data.get('expires_in') or 3600)
    conn.set_tokens(access_token=data['access_token'])
    conn.token_expires_at = timezone.now() + timedelta(seconds=max(60, expires_in - 60))
    conn.status = 'connected'
    conn.save(update_fields=['access_token', 'token_expires_at', 'status', 'updated_at'])
    return data['access_token']


def create_picker_session(conn: GooglePhotosConnection) -> dict:
    token = ensure_fresh_access_token(conn)
    resp = requests.post(
        f'{PHOTOSPICKER_BASE}/sessions',
        headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
        json={},
        timeout=20,
    )
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        data = {}
    if resp.status_code >= 400 or not data.get('id'):
        err = (data.get('error') or {}).get('message') or 'Could not start Google Photos Picker session.'
        raise GooglePhotosError(err)
    return {
        'session_id': data['id'],
        'picker_uri': data.get('pickerUri', ''),
        'media_items_set': bool(data.get('mediaItemsSet')),
        'polling_config': data.get('pollingConfig') or {},
        'expire_time': data.get('expireTime') or '',
    }


def get_picker_session(conn: GooglePhotosConnection, session_id: str) -> dict:
    token = ensure_fresh_access_token(conn)
    resp = requests.get(
        f'{PHOTOSPICKER_BASE}/sessions/{session_id}',
        headers={'Authorization': f'Bearer {token}'},
        timeout=20,
    )
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        data = {}
    if resp.status_code >= 400:
        err = (data.get('error') or {}).get('message') or 'Could not check Google Photos Picker session.'
        raise GooglePhotosError(err)
    return {
        'session_id': data.get('id') or session_id,
        'picker_uri': data.get('pickerUri', ''),
        'media_items_set': bool(data.get('mediaItemsSet')),
        'polling_config': data.get('pollingConfig') or {},
        'expire_time': data.get('expireTime') or '',
    }


def list_picked_media_items(conn: GooglePhotosConnection, session_id: str) -> list[dict]:
    token = ensure_fresh_access_token(conn)
    items = []
    page_token = ''
    while True:
        params = {'sessionId': session_id, 'pageSize': 50}
        if page_token:
            params['pageToken'] = page_token
        resp = requests.get(
            f'{PHOTOSPICKER_BASE}/mediaItems',
            headers={'Authorization': f'Bearer {token}'},
            params=params,
            timeout=20,
        )
        try:
            data = resp.json() if resp.content else {}
        except ValueError:
            data = {}
        if resp.status_code >= 400:
            err = (data.get('error') or {}).get('message') or 'Could not fetch selected Google Photos items.'
            raise GooglePhotosError(err)
        for raw in data.get('mediaItems') or []:
            mf = raw.get('mediaFile') or {}
            items.append({
                'id': raw.get('id', ''),
                'type': raw.get('type', ''),
                'create_time': raw.get('createTime', ''),
                'mime_type': mf.get('mimeType', ''),
                'filename': mf.get('filename', ''),
                'base_url': mf.get('baseUrl', ''),
                'media_file_metadata': mf.get('mediaFileMetadata') or {},
            })
        page_token = data.get('nextPageToken') or ''
        if not page_token:
            break
    return items


def delete_picker_session(conn: GooglePhotosConnection, session_id: str) -> None:
    try:
        token = ensure_fresh_access_token(conn)
        requests.delete(
            f'{PHOTOSPICKER_BASE}/sessions/{session_id}',
            headers={'Authorization': f'Bearer {token}'},
            timeout=10,
        )
    except Exception:
        pass


def import_picked_items(conn: GooglePhotosConnection, org, user, session_id: str, item_ids: list[str] | None = None) -> list[MediaAsset]:
    token = ensure_fresh_access_token(conn)
    picked = list_picked_media_items(conn, session_id)
    if item_ids:
        wanted = set(str(x) for x in item_ids)
        picked = [it for it in picked if it['id'] in wanted]

    if not picked:
        raise GooglePhotosError('No selected photos or videos were found in this Google Photos session.')

    storage_name = 's3' if is_s3_storage_active() else 'local'
    max_vid_bytes = int(getattr(settings, 'MEDIA_MAX_VIDEO_BYTES', 250 * 1024 * 1024))
    max_img_bytes = int(getattr(settings, 'MEDIA_MAX_IMAGE_BYTES', 25 * 1024 * 1024))
    imported = []

    for item in picked:
        base_url = item.get('base_url') or ''
        if not base_url:
            continue
        mime = (item.get('mime_type') or '').lower()
        is_video = (item.get('type') == 'VIDEO') or mime.startswith('video/')
        download_url = f'{base_url}=dv' if is_video else f'{base_url}=d'
        max_bytes = max(max_vid_bytes, 250 * 1024 * 1024) if is_video else max_img_bytes

        import tempfile
        orig_name = os.path.basename(item.get('filename') or '') or (f'gphotos_{uuid.uuid4().hex[:8]}.mp4' if is_video else f'gphotos_{uuid.uuid4().hex[:8]}.jpg')
        ext = os.path.splitext(orig_name)[1].lower()
        if is_video and ext not in ('.mp4', '.mov', '.webm', '.m4v'):
            ext = '.mp4'
            orig_name = f'{os.path.splitext(orig_name)[0]}.mp4'
        elif not is_video and ext not in ('.jpg', '.jpeg', '.png', '.webp', '.gif'):
            ext = '.jpg'
            orig_name = f'{os.path.splitext(orig_name)[0]}.jpg'

        tmp_dl = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
        tmp_dl_path = tmp_dl.name
        byte_count = 0
        resp = None
        try:
            resp = requests.get(
                download_url,
                headers={'Authorization': f'Bearer {token}'},
                stream=True,
                timeout=180,
            )
            if resp.status_code >= 400:
                raise GooglePhotosError(
                    f'Could not download "{item.get("filename") or item["id"]}" from Google Photos '
                    f'(HTTP {resp.status_code}). If it is a large video, Google may still be preparing it — try again in a few seconds.'
                )
            chunks = resp.iter_content(chunk_size=512 * 1024)
            wrote_from_iter = False
            for chunk in chunks:
                if not chunk or not isinstance(chunk, (bytes, bytearray)):
                    continue
                wrote_from_iter = True
                byte_count += len(chunk)
                if byte_count > max_bytes:
                    raise GooglePhotosError(
                        f'"{orig_name}" exceeds maximum allowed download size ({max_bytes // (1024 * 1024)} MB).'
                    )
                tmp_dl.write(chunk)
            if not wrote_from_iter and isinstance(getattr(resp, 'content', None), (bytes, bytearray)) and resp.content:
                raw_fallback = resp.content
                byte_count = len(raw_fallback)
                if byte_count > max_bytes:
                    raise GooglePhotosError(
                        f'"{orig_name}" exceeds maximum allowed download size ({max_bytes // (1024 * 1024)} MB).'
                    )
                tmp_dl.write(raw_fallback)
            tmp_dl.close()
            if byte_count <= 0:
                raise GooglePhotosError(
                    f'Could not download "{item.get("filename") or item["id"]}" from Google Photos (empty file).'
                )

            key = uuid.uuid4().hex
            with open(tmp_dl_path, 'rb') as fp:
                saved_rel = default_storage.save(f'content_library/raw/{key}{ext}', DjangoFile(fp))

            width = height = None
            duration = ''
            duration_sec = None
            frames_urls = []
            thumb_rel = None

            try:
                with open(tmp_dl_path, 'rb') as fp:
                    raw_bytes = fp.read() if byte_count <= 150 * 1024 * 1024 else b''
                if raw_bytes:
                    if is_video:
                        vmeta = process_video_file(raw_bytes, ext=ext, frame_count=4)
                        width = vmeta.get('width')
                        height = vmeta.get('height')
                        duration_sec = vmeta.get('duration_seconds')
                        duration = vmeta.get('duration') or ''
                        t_bytes = vmeta.get('thumbnail_bytes')
                        if t_bytes:
                            thumb_rel = default_storage.save(f'thumbnails/{key}_thumb.jpg', ContentFile(t_bytes))
                        for idx, fb in enumerate(vmeta.get('frames_bytes') or []):
                            fp_rel = default_storage.save(f'frames/{key}_{idx}.jpg', ContentFile(fb))
                            frames_urls.append(default_storage.url(fp_rel))
                    else:
                        width, height, t_bytes = process_image_file(raw_bytes)
                        if t_bytes:
                            thumb_rel = default_storage.save(f'thumbnails/{key}_thumb.jpg', ContentFile(t_bytes))
            except Exception as exc:
                logger.warning('Metadata extraction skipped for Google Photos item %s: %s', orig_name, exc)

            asset = MediaAsset.objects.create(
                organization=org,
                uploaded_by=user,
                file=saved_rel,
                thumbnail=thumb_rel,
                filename=orig_name[:255],
                file_type='video' if is_video else 'image',
                mime_type=mime or ('video/mp4' if is_video else 'image/jpeg'),
                file_size=byte_count,
                dimensions=f'{width}x{height}' if (width and height) else '',
                width=width,
                height=height,
                duration=duration,
                duration_seconds=duration_sec,
                frames=frames_urls,
                storage_backend=storage_name,
                source='google_photos',
                is_raw=True,
                tags=['#GooglePhotos', '#RAW'],
            )
            imported.append(asset)
        finally:
            if resp is not None:
                try:
                    resp.close()
                except Exception:
                    pass
            try:
                tmp_dl.close()
            except Exception:
                pass
            if os.path.exists(tmp_dl_path):
                try:
                    os.remove(tmp_dl_path)
                except OSError:
                    pass

    delete_picker_session(conn, session_id)
    return imported


def callback_html_response(ok: bool, message: str = '', email: str = '') -> str:
    safe_msg = _html.escape(message or '')
    safe_email = _html.escape(email or '')
    status_js = 'true' if ok else 'false'
    redirect_to = '/factory?google_photos=connected' if ok else '/factory?google_photos=error'
    msg_payload = json.dumps({'type': 'socialsync:google-photos-oauth', 'ok': bool(ok), 'error': '' if ok else (message or '')[:200]})
    msg_payload = msg_payload.replace('<', '\\u003c')
    frontend_origin = (getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/')
    target_origin = json.dumps(frontend_origin or '*')
    return f"""<!doctype html>
<html>
<head><meta charset="utf-8"><title>Google Photos Connection</title></head>
<body style="font-family:system-ui,sans-serif;padding:32px;text-align:center;background:#f8fafc;color:#0f172a;">
  <h2>{'Google Photos Connected' if ok else 'Google Photos Connection Failed'}</h2>
  <p>{safe_email or safe_msg}</p>
  <p style="color:#64748b;font-size:13px;">You can close this window and return to SocialSync.</p>
  <script>
    try {{
      if (window.opener) {{
        // No email/PII in the message: the opener re-reads status from the API itself.
        window.opener.postMessage({msg_payload}, {target_origin});
        setTimeout(function() {{ window.close(); }}, 400);
      }} else {{
        window.location.replace('{redirect_to}');
      }}
    }} catch (e) {{}}
  </script>
</body>
</html>"""
