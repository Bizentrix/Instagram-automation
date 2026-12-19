import hashlib
import hmac
from datetime import datetime
from dateutil.parser import parse as parse_dt
import requests
from django.conf import settings
from django.utils import timezone

from apps.content.models import PostTarget
from apps.social_accounts.meta_service import GRAPH_API_BASE, graph_base
from apps.social_accounts.models import SocialAccount


class MetaCommentGraphError(Exception):
    """Raised when Meta Graph API rejects a comment fetch/reply/DM/moderation call."""

    def __init__(self, message, code=None, subcode=None, status_code=502):
        super().__init__(message)
        self.message = str(message)
        self.code = code
        self.subcode = subcode
        self.status_code = status_code


def _extract_graph_error(resp) -> tuple[str, int | None, int | None]:
    try:
        data = resp.json()
    except Exception:
        return (resp.text or f'HTTP {resp.status_code}', None, None)

    err = data.get('error') if isinstance(data, dict) else None
    if isinstance(err, dict):
        msg = err.get('error_user_msg') or err.get('message') or f'Meta API HTTP {resp.status_code}'
        return (str(msg), err.get('code'), err.get('error_subcode'))
    return (f'Meta API HTTP {resp.status_code}', None, None)


def require_active_meta_token(account: SocialAccount) -> str:
    if not account:
        raise MetaCommentGraphError('Social account is required.', status_code=400)
    if account.status in ('expired', 'disconnected'):
        raise MetaCommentGraphError(
            f'Account @{account.username} is {account.status}. Please reconnect via Meta OAuth.',
            status_code=400,
        )
    token = account.get_access_token()
    if not token:
        raise MetaCommentGraphError(
            f'Missing access token for @{account.username}. Please reconnect.',
            status_code=400,
        )
    if account.token_expires_at and account.token_expires_at <= timezone.now():
        raise MetaCommentGraphError(
            f'Meta access token for @{account.username} has expired. Please reconnect.',
            status_code=401,
        )
    return token


def verify_meta_webhook_signature(raw_body: bytes, signature_header: str) -> bool:
    """Validate X-Hub-Signature-256 header (`sha256=<hex>`) using META_APP_SECRET."""
    secret = (getattr(settings, 'META_APP_SECRET', '') or '').strip()
    if not secret or not signature_header:
        return False
    expected = 'sha256=' + hmac.new(secret.encode('utf-8'), raw_body or b'', hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, str(signature_header).strip())


def _parse_dt_safe(raw_ts):
    if not raw_ts:
        return timezone.now()
    if isinstance(raw_ts, (int, float)):
        try:
            ts_val = float(raw_ts)
            if ts_val > 1e11:
                ts_val /= 1000.0
            return datetime.fromtimestamp(ts_val, tz=timezone.get_current_timezone())
        except (ValueError, OSError, OverflowError):
            return timezone.now()
    try:
        dt = parse_dt(str(raw_ts))
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt)
        return dt
    except Exception:
        return timezone.now()


def parse_meta_webhook_events(payload: dict) -> list[dict]:
    """
    Extract normalized comment events from Instagram or Facebook Page Meta Webhook payloads.
    """
    events = []
    if not isinstance(payload, dict):
        return events

    obj = str(payload.get('object') or '').lower()
    entries = payload.get('entry') or []
    if not isinstance(entries, list):
        return events

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry_id = str(entry.get('id') or '').strip()
        for change in entry.get('changes') or []:
            if not isinstance(change, dict):
                continue
            field = str(change.get('field') or '').lower()
            val = change.get('value') or {}
            if not isinstance(val, dict):
                continue

            if obj == 'instagram' and field in ('comments', 'live_comments'):
                comment_id = str(val.get('id') or '').strip()
                text = str(val.get('text') or '').strip()
                frm = val.get('from') or {}
                media = val.get('media') or {}
                if not comment_id or not text:
                    continue
                author_username = str(frm.get('username') or '').strip()
                author_id = str(frm.get('id') or '').strip()
                if entry_id and author_id and author_id == entry_id:
                    continue
                events.append({
                    'platform': 'instagram',
                    'account_ext_id': entry_id,
                    'platform_comment_id': comment_id,
                    'post_ext_id': str(media.get('id') or '').strip(),
                    'post_title': '',
                    'author_id': author_id,
                    'author_username': author_username or 'instagram_user',
                    'author_name': author_username or 'Instagram User',
                    'content': text,
                    'external_created_at': _parse_dt_safe(entry.get('time')),
                })
            elif obj == 'page' and field == 'feed' and str(val.get('item') or '').lower() == 'comment':
                verb = str(val.get('verb') or 'add').lower()
                if verb in ('remove', 'delete'):
                    continue
                comment_id = str(val.get('comment_id') or '').strip()
                text = str(val.get('message') or '').strip()
                frm = val.get('from') or {}
                if not comment_id or not text:
                    continue
                author_id = str(frm.get('id') or '').strip()
                author_name = str(frm.get('name') or 'Facebook User').strip()
                if entry_id and author_id and author_id == entry_id:
                    continue
                events.append({
                    'platform': 'facebook',
                    'account_ext_id': entry_id,
                    'platform_comment_id': comment_id,
                    'post_ext_id': str(val.get('post_id') or '').strip(),
                    'post_title': '',
                    'author_id': author_id,
                    'author_username': author_name,
                    'author_name': author_name,
                    'content': text,
                    'external_created_at': _parse_dt_safe(val.get('created_time') or entry.get('time')),
                })
    return events


def _safe_meta_get_json(url: str, params: dict) -> dict | None:
    try:
        resp = requests.get(url, params=params, timeout=15)
        if resp.status_code >= 400:
            return None
        data = resp.json()
        if isinstance(data, dict) and 'error' not in data:
            return data
    except Exception:
        return None
    return None



def _is_demo(account) -> bool:
    try:
        from apps.social_accounts.demo_service import is_demo_account
        return is_demo_account(account)
    except Exception:
        return False


_DEMO_INCOMING = [
    ('neha.creates', 'Can you send me the GUIDE please? 🙏'),
    ('rahul_v', 'What is the price of this?'),
    ('meera.styles', 'Absolutely love this look 😍'),
    ('promo_bot_77', 'Get 10k followers cheap, DM t.me/boostnow'),
    ('karthik.r', 'Is the TEMPLATE free to download?'),
]


def _demo_fetch_comments(account, limit_posts=15):
    import random, uuid
    from django.utils import timezone
    from apps.content.models import PostTarget
    target = PostTarget.objects.filter(account=account, status='published').select_related('post').order_by('-published_at').first()
    uname, text = random.choice(_DEMO_INCOMING)
    return [{
        'platform': account.platform,
        'account': account,
        'platform_comment_id': f"demo_live_{account.id}_{uuid.uuid4().hex[:10]}",
        'post_ext_id': target.external_post_id if target else '',
        'content_post': target.post if target else None,
        'post_title': (target.post.title if target and target.post else f'{account.platform.title()} Post'),
        'author_name': uname,
        'author_username': uname,
        'content': text,
        'is_hidden': False,
        'external_created_at': timezone.now(),
    }]

def fetch_comments_from_meta(account: SocialAccount, limit_posts: int = 15) -> list[dict]:
    """
    Poll comments from published PostTargets and recent Graph media/feed objects for `account`.
    """
    if _is_demo(account):
        return _demo_fetch_comments(account, limit_posts)
    token = require_active_meta_token(account)
    ext_account_id = account.external_id or account.account_id
    if not ext_account_id:
        return []

    targets = (
        PostTarget.objects.filter(account=account, status='published')
        .exclude(external_post_id='')
        .select_related('post')
        .order_by('-published_at')[:limit_posts]
    )

    post_candidates = []
    seen_post_ids = set()
    for t in targets:
        pid = str(t.external_post_id).strip()
        if pid and pid not in seen_post_ids:
            seen_post_ids.add(pid)
            post_candidates.append({
                'ext_post_id': pid,
                'content_post': t.post,
                'post_title': t.post.title if t.post else '',
            })

    # Fallback: discover recent media/posts directly on Graph if fewer local targets
    if len(post_candidates) < 5:
        edge = 'media' if account.platform == 'instagram' else 'feed'
        fields = 'id,caption' if account.platform == 'instagram' else 'id,message'
        listing = _safe_meta_get_json(
            f'{graph_base(account)}/{ext_account_id}/{edge}',
            {'fields': fields, 'limit': 10, 'access_token': token},
        )
        for item in (listing or {}).get('data') or []:
            pid = str(item.get('id') or '').strip()
            if pid and pid not in seen_post_ids:
                seen_post_ids.add(pid)
                raw_title = (item.get('caption') or item.get('message') or 'Published Post').strip()
                post_candidates.append({
                    'ext_post_id': pid,
                    'content_post': None,
                    'post_title': raw_title[:120],
                })

    collected = []
    for cand in post_candidates:
        pid = cand['ext_post_id']
        fields = (
            'id,text,username,timestamp,from,hidden'
            if account.platform == 'instagram'
            else 'id,message,from,created_time,is_hidden'
        )
        res = _safe_meta_get_json(
            f'{graph_base(account)}/{pid}/comments',
            {'fields': fields, 'limit': 50, 'access_token': token},
        )
        for row in (res or {}).get('data') or []:
            cid = str(row.get('id') or '').strip()
            text = str(row.get('text') if account.platform == 'instagram' else row.get('message') or '').strip()
            if not cid or not text:
                continue
            frm = row.get('from') or {}
            author_id = str(frm.get('id') or '').strip()
            if author_id and author_id == ext_account_id:
                continue
            if account.platform == 'instagram':
                author_username = str(
                    row.get('username') or frm.get('username') or frm.get('name') or 'instagram_user'
                ).strip()
                author_name = author_username
                ts_raw = row.get('timestamp')
                is_hidden = bool(row.get('hidden', False))
            else:
                author_name = str(frm.get('name') or 'Facebook User').strip()
                author_username = author_name
                ts_raw = row.get('created_time')
                is_hidden = bool(row.get('is_hidden', False))

            collected.append({
                'platform': account.platform,
                'account': account,
                'platform_comment_id': cid,
                'post_ext_id': pid,
                'content_post': cand['content_post'],
                'post_title': cand['post_title'] or f'{account.platform.title()} Post',
                'author_name': author_name,
                'author_username': author_username,
                'content': text,
                'is_hidden': is_hidden,
                'external_created_at': _parse_dt_safe(ts_raw),
            })
    return collected


def post_comment_reply_on_meta(account: SocialAccount, platform_comment_id: str, reply_text: str) -> str:
    """Post a public reply to an Instagram or Facebook comment via Meta Graph API."""
    if _is_demo(account):
        import uuid
        return f"demo_reply_{uuid.uuid4().hex[:10]}"
    token = require_active_meta_token(account)
    if not platform_comment_id:
        raise MetaCommentGraphError('Comment does not have an external Meta platform_comment_id.', status_code=400)

    edge = 'replies' if account.platform == 'instagram' else 'comments'
    url = f'{graph_base(account)}/{platform_comment_id}/{edge}'
    try:
        resp = requests.post(url, data={'message': reply_text, 'access_token': token}, timeout=15)
    except requests.RequestException as exc:
        raise MetaCommentGraphError(f'Network error contacting Meta Graph API: {exc}', status_code=502) from exc

    if resp.status_code >= 400:
        msg, code, subcode = _extract_graph_error(resp)
        raise MetaCommentGraphError(msg, code=code, subcode=subcode, status_code=502)

    try:
        data = resp.json()
    except Exception:
        data = {}
    return str(data.get('id') or '')


def send_private_dm_on_meta(account: SocialAccount, platform_comment_id: str, dm_text: str) -> str:
    """Send a Private Reply DM triggered by a Meta comment via Graph API."""
    if _is_demo(account):
        import uuid
        return f"demo_dm_{uuid.uuid4().hex[:10]}"
    token = require_active_meta_token(account)
    ext_account_id = account.external_id or account.account_id
    if not ext_account_id or not platform_comment_id:
        raise MetaCommentGraphError('Missing account external ID or comment ID for Meta DM.', status_code=400)

    url = f'{graph_base(account)}/{ext_account_id}/messages'
    try:
        resp = requests.post(
            url,
            params={'access_token': token},
            json={
                'recipient': {'comment_id': platform_comment_id},
                'message': {'text': dm_text},
            },
            timeout=15,
        )
    except requests.RequestException as exc:
        raise MetaCommentGraphError(f'Network error sending Meta DM: {exc}', status_code=502) from exc

    if resp.status_code >= 400:
        msg, code, subcode = _extract_graph_error(resp)
        raise MetaCommentGraphError(msg, code=code, subcode=subcode, status_code=502)

    try:
        data = resp.json()
    except Exception:
        data = {}
    return str(data.get('message_id') or data.get('id') or '')


def hide_comment_on_meta(account: SocialAccount, platform_comment_id: str) -> bool:
    """Hide a comment on Instagram (`hide=true`) or Facebook (`is_hidden=true`) via Graph API."""
    if _is_demo(account):
        return True
    token = require_active_meta_token(account)
    if not platform_comment_id:
        raise MetaCommentGraphError('Comment does not have a Meta platform_comment_id.', status_code=400)

    url = f'{graph_base(account)}/{platform_comment_id}'
    payload = {'hide': 'true', 'access_token': token} if account.platform == 'instagram' else {'is_hidden': 'true', 'access_token': token}
    try:
        resp = requests.post(url, data=payload, timeout=15)
    except requests.RequestException as exc:
        raise MetaCommentGraphError(f'Network error hiding comment on Meta: {exc}', status_code=502) from exc

    if resp.status_code >= 400:
        msg, code, subcode = _extract_graph_error(resp)
        raise MetaCommentGraphError(msg, code=code, subcode=subcode, status_code=502)
    return True


def delete_comment_on_meta(account: SocialAccount, platform_comment_id: str) -> bool:
    """Delete a comment on Instagram or Facebook via Graph API."""
    if _is_demo(account):
        return True
    token = require_active_meta_token(account)
    if not platform_comment_id:
        raise MetaCommentGraphError('Comment does not have a Meta platform_comment_id.', status_code=400)

    url = f'{graph_base(account)}/{platform_comment_id}'
    try:
        resp = requests.delete(url, params={'access_token': token}, timeout=15)
    except requests.RequestException as exc:
        raise MetaCommentGraphError(f'Network error deleting comment on Meta: {exc}', status_code=502) from exc

    if resp.status_code >= 400:
        msg, code, subcode = _extract_graph_error(resp)
        raise MetaCommentGraphError(msg, code=code, subcode=subcode, status_code=502)
    return True



def get_post_preview(account, post_id: str, *, cleanup: bool = False, use_cache: bool = True) -> dict:
    """Picture, caption and link of the post a comment is on (cached 6 h; Instagram image links expire).

    A post Meta confirms deleted comes back as ``{'missing': True}``. Its comments and Auto DM
    flows are removed only when ``cleanup=True`` (an explicit POST), never on a plain read.
    """
    from django.core.cache import cache
    pid = str(post_id or '').strip()
    if not pid or not account:
        return {}
    key = f'post-preview:{account.pk}:{pid}'
    hit = cache.get(key) if use_cache else None
    if hit is not None:
        return hit
    preview = {}
    if not _is_demo(account):
        try:
            token = require_active_meta_token(account)
        except MetaCommentGraphError:
            token = ''
        if token:
            if account.platform == 'instagram':
                fields = 'id,caption,media_type,media_url,thumbnail_url,permalink,timestamp'
            else:
                fields = 'id,message,full_picture,permalink_url,created_time'
            try:
                data = requests.get(f'{graph_base(account)}/{pid}', params={'fields': fields, 'access_token': token},
                                    timeout=15).json()
            except Exception:  # noqa: BLE001
                data = {}
            if not isinstance(data, dict):
                data = {}
            err = data.get('error') or {}
            if err:
                from apps.automation.cleanup import confirm_post_deleted, remove_deleted_post_from_flows
                if confirm_post_deleted(account, err.get('message', '')):
                    # The post was deleted: tell the inbox to hide it. Its comments and flows
                    # are dropped only on an explicit cleanup request.
                    if cleanup:
                        remove_deleted_post_from_flows(account, pid)
                    missing = {'id': pid, 'missing': True}
                    cache.set(key, missing, 600)
                    return missing
            if data.get('id'):
                preview = {
                    'id': pid,
                    'caption': (data.get('caption') or data.get('message') or '')[:300],
                    'image': data.get('thumbnail_url') or data.get('media_url') or data.get('full_picture') or '',
                    'permalink': data.get('permalink') or data.get('permalink_url') or '',
                    'type': (data.get('media_type') or '').lower(),
                    'timestamp': data.get('timestamp') or data.get('created_time') or '',
                }
    cache.set(key, preview, 6 * 3600 if preview else 600)
    return preview
