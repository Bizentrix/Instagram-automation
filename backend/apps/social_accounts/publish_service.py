import logging
import os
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

logger = logging.getLogger(__name__)

TRANSIENT_META_ERROR_CODES = {1, 2, 4, 17, 341}


class MetaPublishError(Exception):
    """Structured Meta Graph API publishing error preserving exact Meta details."""

    def __init__(self, message: str, *, retryable: bool = False, meta_error: dict | None = None):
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
                        retry_delays=retry_delays, timeout=180,
                    )
                else:
                    resp = _meta_request_with_retry(
                        'POST', f"{GRAPH_API_BASE}/{page_id}/photos",
                        data={'published': 'false', 'temporary': 'true', 'access_token': page_token},
                        files={'source': (os.path.basename(path), fh, mime)},
                        retry_delays=retry_delays, timeout=90,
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


def _meta_request_with_retry(method: str, url: str, *, retry_delays=None, timeout: int = 20, **kwargs) -> dict:
    """
    Execute an HTTP call against Meta Graph API with exponential backoff on
    network failures, HTTP 429, 5xx, or Meta transient error codes.
    """
    delays = retry_delays
    if delays is None:
        delays = getattr(settings, 'META_PUBLISH_RETRY_DELAYS', (1, 2, 4))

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
                if retryable and attempt < len(delays):
                    time.sleep(delays[attempt])
                    continue
                raise MetaPublishError(formatted, retryable=retryable, meta_error=meta_err)

            return data if isinstance(data, dict) else {}

        except requests.RequestException as exc:
            last_exc = exc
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
                       poll_delays=None, retry_delays=None, local_file=None) -> tuple[str, str]:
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
    elif format_type == 'reel' or format_type == 'video':
        payload = {
            'media_type': 'REELS',
            'video_url': media_url,
            'caption': caption,
            'share_to_feed': 'true',
            'access_token': token,
        }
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
    finished = False
    last_status = ''
    for wait_sec in effective_poll_delays:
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
    loc = (getattr(post, 'location', '') or '').strip() if post else ''
    if loc and loc.lower() not in caption.lower():
        # Instagram/Facebook APIs need a Facebook place ID to tag a location; show it in the caption instead
        caption = f"{caption}\n\n\U0001F4CD {loc}".strip()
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

    resolved_url, is_video = resolve_publishable_media(post=post, media_url=media_url, format_type=format_type)
    effective_format = 'video' if (is_video and format_type == 'feed') else format_type

    from .demo_service import is_demo_account, simulate_publish
    local_file = None if resolved_url else _local_media_file(post)
    if (resolved_url and not is_demo_account(account) and account.platform == 'instagram'
            and not is_video and effective_format not in ('reel', 'video')):
        # Public address available (tunnel): still fit the photo into Instagram's 4:5..1.91:1 range
        local_img = _local_media_file(post)
        if local_img and not local_img[1]:
            fitted = _fit_image_for_instagram(local_img[0])
            if fitted != local_img[0] and '/' in resolved_url:
                resolved_url = f"{resolved_url.rsplit('/', 1)[0]}/{os.path.basename(fitted)}"
    if (not is_demo_account(account) and account.platform == 'instagram'
            and not resolved_url and local_file and not local_file[1]):
        # Photo on this PC and no public URL: host it on Facebook's CDN via the linked Page.
        # (Videos don't need this - they are sent straight to Instagram with a resumable upload.)
        ig_path = _fit_image_for_instagram(local_file[0])
        resolved_url = _host_on_facebook_cdn(account, ig_path, False, 'image/jpeg', retry_delays=retry_delays)

    if is_demo_account(account):
        post_id, permalink = simulate_publish(account, post, post_target)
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
        )
    else:
        post_id, permalink = _publish_facebook(
            account,
            raw_token,
            caption,
            resolved_url,
            effective_format,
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
