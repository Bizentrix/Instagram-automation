"""
All posts on a connected Instagram account / Facebook Page (including ones posted
outside SocialSync), and deleting a post on Instagram/Facebook.

Instagram: GET /{ig-user}/media, DELETE /{ig-media-id}
  (delete needs Instagram API with Facebook Login + the instagram_manage_contents permission)
Facebook:  GET /{page}/published_posts, DELETE /{post-id} (pages_manage_posts)
"""
import json

import requests
from django.utils import timezone

from .meta_service import GRAPH_API_BASE, graph_base

PAGE_SIZE = 24

IG_FIELDS = ('id,caption,media_type,media_product_type,media_url,thumbnail_url,permalink,'
             'timestamp,like_count,comments_count,is_comment_enabled')
FB_FIELDS = ('id,message,created_time,permalink_url,full_picture,status_type,shares,'
             'attachments.limit(1){media_type},'
             'reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)')
FB_INSIGHTS = 'insights.metric(post_media_view,post_impressions_unique)'


def _insight_values(obj):
    out = {}
    for row in ((obj.get('insights') or {}).get('data') or []):
        vals = row.get('values') or []
        val = row.get('total_value', {}).get('value') if row.get('total_value') else (vals[0].get('value') if vals else None)
        if isinstance(val, (int, float)):
            out[row.get('name')] = int(val)
    return out


class MediaError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def _is_demo(account):
    from .demo_service import is_demo_account
    return is_demo_account(account) or str(account.account_id or '').startswith('demo_')


def _app_post_ids(account):
    from apps.content.models import PostTarget
    return set(
        PostTarget._base_manager.filter(account=account)
        .exclude(external_post_id='').values_list('external_post_id', flat=True)
    )


def _meta_error(account, err, action):
    where = 'Instagram' if account.platform == 'instagram' else 'Facebook'
    code = err.get('code')
    msg = err.get('error_user_msg') or err.get('message') or f'{where} returned an error.'
    if code == 190:
        account.status = 'expired'
        account.save(update_fields=['status'])
        return MediaError(f'The {where} connection has expired. Ask your admin to reconnect this account.', 401)
    if code in (10, 200, 3) or 'permission' in msg.lower():
        need = {'delete': 'instagram_manage_contents', 'update': 'instagram_manage_comments',
                'list': 'instagram_basic'}.get(action) if account.platform == 'instagram' else 'pages_manage_posts'
        return MediaError(_permission_help(account, need, msg), 403)
    if err.get('error_subcode') == 2207073:
        return MediaError('Instagram does not allow deleting this type of post (for example ads).', 400)
    return MediaError(f'{where}: {msg}', 502)


def token_info(account):
    """Ask Meta what this connection's token really is: {'type', 'scopes', 'valid'} or {}."""
    from django.conf import settings
    import os
    app_id = getattr(settings, 'META_APP_ID', '') or os.getenv('META_APP_ID', '')
    secret = getattr(settings, 'META_APP_SECRET', '') or os.getenv('META_APP_SECRET', '')
    token = account.get_access_token()
    if not (app_id and secret and token):
        return {}
    try:
        data = requests.get(f'{GRAPH_API_BASE}/debug_token',
                            params={'input_token': token, 'access_token': f'{app_id}|{secret}'}, timeout=10).json()
    except (requests.RequestException, ValueError):
        return {}
    d = (data or {}).get('data') or {}
    return {'type': d.get('type') or '', 'scopes': sorted(d.get('scopes') or []), 'valid': bool(d.get('is_valid'))}


def _permission_help(account, need, raw_msg):
    """Explain exactly why Meta refused: which permission is missing, or the wrong connection type."""
    info = token_info(account)
    scopes = info.get('scopes') or []
    kind = (info.get('type') or '').upper()
    if info and need and need not in scopes:
        return (f'This connection does not have the "{need}" permission yet '
                f'(it has: {", ".join(scopes) or "none"}). Add "{need}" to your Meta login configuration, then go to '
                'Manage All Accounts → Connect channel and connect this account again (approve the new permission). '
                '"Reconnect" only refreshes the old permissions.')
    if info and need == 'instagram_manage_contents' and kind != 'USER':
        return ('The permission is granted, but Meta only allows deleting Instagram posts with a Facebook user login. '
                f'This account is connected with a {kind.lower().replace("_", " ") or "different"} token (Instagram unified login). '
                'Reconnect it using Facebook login ("API setup with Facebook login" in the Meta app).')
    return f'Meta refused this ({raw_msg}). Reconnect the account and try again.'


def _get(url, params):
    try:
        return requests.get(url, params=params, timeout=15).json()
    except (requests.RequestException, ValueError):
        raise MediaError("Can't reach Instagram/Facebook right now. Try again in a minute.", 502)


# Metric sets tried per post (Meta rejects the whole call if one metric doesn't fit that post).
IG_METRIC_SETS = ('views,reach,saved,shares', 'reach,saved,shares', 'views')
INSIGHTS_CACHE_SECONDS = 900
MAX_INSIGHT_IDS = 50


def _cached_insights(media_ids):
    from django.core.cache import cache
    found = cache.get_many([f'ig-insights:{i}' for i in media_ids])
    return {k.split(':', 1)[1]: v for k, v in found.items()}


def _err_text(err):
    return err.get('error_user_msg') or err.get('message') or 'Instagram returned an error.'


def _is_fatal(err):
    """Errors where trying other metrics won't help (token / permission)."""
    return err.get('code') in (10, 190, 200) or 'permission' in _err_text(err).lower()


def _batch_insights(token, ids, metrics):
    """One HTTP call to Meta for many posts (Graph API batch). Returns {id: values | error dict}."""
    batch = [{'method': 'GET', 'relative_url': f'{i}/insights?metric={metrics}'} for i in ids]
    try:
        resp = requests.post(GRAPH_API_BASE, data={'access_token': token, 'batch': json.dumps(batch)}, timeout=20).json()
    except (requests.RequestException, ValueError):
        return {i: {'_error': {'message': "Can't reach Instagram right now."}} for i in ids}
    if isinstance(resp, dict) and 'error' in resp:
        return {i: {'_error': resp['error']} for i in ids}
    out = {}
    for i, part in zip(ids, resp or []):
        try:
            body = json.loads((part or {}).get('body') or '{}')
        except ValueError:
            body = {}
        out[i] = {'_error': body['error']} if 'error' in body else _insight_values({'insights': body})
    return out


def _single_insights(base, token, ids, metrics):
    """Instagram-Login accounts can't use batch: parallel single calls."""
    from concurrent.futures import ThreadPoolExecutor

    def one(i):
        try:
            body = requests.get(f'{base}/{i}/insights', params={'metric': metrics, 'access_token': token}, timeout=10).json()
        except (requests.RequestException, ValueError):
            return {'_error': {'message': "Can't reach Instagram right now."}}
        return {'_error': body['error']} if 'error' in body else _insight_values({'insights': body})

    with ThreadPoolExecutor(max_workers=12) as pool:
        return dict(zip(ids, pool.map(one, ids)))


def get_media_insights(account, media_ids):
    """
    Views / reach / saves / shares for up to 50 posts: {'insights': {id: {...}}, 'error': ''}.
    Uses cached numbers first, then one batch call per metric set (usually just one call).
    """
    from django.core.cache import cache
    ids = [str(i) for i in media_ids if str(i).strip()][:MAX_INSIGHT_IDS]
    if account.platform != 'instagram' or _is_demo(account) or not ids:
        return {'insights': {}, 'error': ''}
    token = account.get_access_token()
    if not token:
        return {'insights': {}, 'error': 'This account has no Meta connection.'}

    result = _cached_insights(ids)
    todo = [i for i in ids if i not in result]
    use_batch = account.connection_source != 'instagram_login'
    # Start with the metric set that worked last time for this account.
    preferred = cache.get(f'ig-metrics:{account.pk}')
    sets = [preferred] + [m for m in IG_METRIC_SETS if m != preferred] if preferred else list(IG_METRIC_SETS)
    error = ''
    for metrics in sets:
        if not todo:
            break
        got = _batch_insights(token, todo, metrics) if use_batch else _single_insights(graph_base(account), token, todo, metrics)
        still, fatal = [], False
        for i in todo:
            vals = got.get(i) or {}
            err = vals.get('_error')
            if err:
                error = error or _err_text(err)
                if _is_fatal(err):
                    error, fatal = _err_text(err), True
                    if 'permission' in error.lower() or err.get('code') in (10, 200):
                        error = _permission_help(account, 'instagram_manage_insights', error)
                still.append(i)
            else:
                result[i] = vals
                cache.set(f'ig-insights:{i}', vals, INSIGHTS_CACHE_SECONDS)
                cache.set(f'ig-metrics:{account.pk}', metrics, 86400)
        if fatal:
            break
        todo = still
    if result:
        error = ''  # posts without insights simply show no numbers
    return {'insights': result, 'error': error}


def _ig_item(m, app_ids):
    ins = _insight_values(m)
    mtype = (m.get('media_type') or '').upper()
    product = (m.get('media_product_type') or '').upper()
    kind = 'reel' if product == 'REELS' else ('story' if product == 'STORY' else 'post')
    return {
        'id': m.get('id'),
        'caption': m.get('caption') or '',
        'media_type': {'VIDEO': 'video', 'CAROUSEL_ALBUM': 'carousel'}.get(mtype, 'image'),
        'kind': kind,
        'thumbnail': m.get('thumbnail_url') or m.get('media_url') or '',
        'permalink': m.get('permalink') or '',
        'timestamp': m.get('timestamp'),
        'likes': m.get('like_count'),
        'comments': m.get('comments_count'),
        'views': ins.get('views'),
        'reach': ins.get('reach'),
        'shares': ins.get('shares'),
        'saves': ins.get('saved'),
        'interactions': ins.get('total_interactions'),
        'comments_enabled': m.get('is_comment_enabled'),
        'can_edit_caption': False,
        'via_app': m.get('id') in app_ids,
    }


def _fb_item(p, app_ids):
    ins = _insight_values(p)
    att = ((p.get('attachments') or {}).get('data') or [{}])[0]
    att_type = (att.get('media_type') or '').lower()
    return {
        'id': p.get('id'),
        'caption': p.get('message') or '',
        'media_type': 'video' if att_type == 'video' else ('image' if p.get('full_picture') else 'text'),
        'kind': 'post',
        'thumbnail': p.get('full_picture') or '',
        'permalink': p.get('permalink_url') or '',
        'timestamp': p.get('created_time'),
        'likes': ((p.get('reactions') or {}).get('summary') or {}).get('total_count'),
        'comments': ((p.get('comments') or {}).get('summary') or {}).get('total_count'),
        'views': ins.get('post_media_view'),
        'reach': ins.get('post_impressions_unique'),
        'shares': (p.get('shares') or {}).get('count', 0),
        'saves': None,
        'interactions': None,
        'comments_enabled': None,
        'can_edit_caption': True,
        'via_app': p.get('id') in app_ids,
    }


def _app_posts(account, after, order='newest'):
    """Accounts without a live Meta connection (demo): list what SocialSync published."""
    from apps.content.models import PostTarget
    offset = int(after or 0)
    qs = (PostTarget._base_manager.filter(account=account, status='published')
          .select_related('post').order_by(*(('published_at', 'id') if order == 'oldest' else ('-published_at', '-id'))))
    rows = list(qs[offset:offset + PAGE_SIZE + 1])
    items = []
    for t in rows[:PAGE_SIZE]:
        media = t.post.media_items.select_related('media_file').order_by('order').first() if t.post_id else None
        mf = media.media_file if media else None
        items.append({
            'id': t.external_post_id or f'target-{t.id}',
            'caption': t.custom_caption or (t.post.caption_text if t.post_id else ''),
            'media_type': (mf.file_type if mf else 'text') or 'image',
            'kind': 'reel' if t.post_id and t.post.post_type == 'reel' else 'post',
            'thumbnail': (mf.external_url or (mf.file.url if mf.file else '')) if mf else '',
            'permalink': t.permalink or '',
            'timestamp': t.published_at.isoformat() if t.published_at else None,
            'likes': None,
            'comments': None,
            'views': None, 'reach': None, 'shares': None, 'saves': None, 'interactions': None,
            'comments_enabled': None, 'can_edit_caption': False,
            'via_app': True,
        })
    nxt = str(offset + PAGE_SIZE) if len(rows) > PAGE_SIZE else None
    return {'items': items, 'next': nxt, 'source': 'app'}


OLDEST_CACHE_SECONDS = 600
OLDEST_MAX_ITEMS = 5000


def _oldest_cache_key(account):
    return f'acct_media_all:{account.pk}'


def forget_all_media(account):
    from django.core.cache import cache
    cache.delete(_oldest_cache_key(account))


def _list_oldest_first(account, after=None):
    """
    Meta only lists posts newest-first, so for "oldest first" we read every page once
    (cached 10 minutes), reverse it and hand out pages of PAGE_SIZE.
    """
    from django.core.cache import cache
    key = _oldest_cache_key(account)
    offset = int(after) if str(after or '').isdigit() else 0
    everything = cache.get(key) if offset else None
    if everything is None:
        everything, cursor, pages = [], None, 0
        while True:
            page = list_account_media(account, after=cursor, page_size=100)
            everything.extend(page.get('items') or [])
            cursor = page.get('next')
            pages += 1
            if not cursor or len(everything) >= OLDEST_MAX_ITEMS or pages > 60:
                break
        everything.reverse()
        cache.set(key, everything, OLDEST_CACHE_SECONDS)
    chunk = everything[offset:offset + PAGE_SIZE]
    if chunk:
        cached = _cached_insights([m['id'] for m in chunk])
        for m in chunk:
            names = {'views': 'views', 'reach': 'reach', 'shares': 'shares', 'saved': 'saves', 'total_interactions': 'interactions'}
            for k, v in (cached.get(m['id']) or {}).items():
                if k in names and m.get(names[k]) is None:
                    m[names[k]] = v
    nxt = str(offset + PAGE_SIZE) if offset + PAGE_SIZE < len(everything) else None
    return {'items': chunk, 'next': nxt, 'source': 'meta', 'insights_error': '', 'total_loaded': len(everything)}


def list_account_media(account, after=None, order='newest', page_size=None):
    if account.platform not in ('instagram', 'facebook') or _is_demo(account):
        return _app_posts(account, after, order)
    if order == 'oldest':
        return _list_oldest_first(account, after)
    token = account.get_access_token()
    if not token:
        raise MediaError('This account has no Meta connection. Ask your admin to reconnect it.', 401)
    app_ids = _app_post_ids(account)

    if account.platform == 'instagram':
        owner = 'me' if account.connection_source == 'instagram_login' else account.account_id
        params = {'fields': IG_FIELDS, 'limit': page_size or PAGE_SIZE, 'access_token': token}
        if after:
            params['after'] = after
        data = _get(f'{graph_base(account)}/{owner}/media', params)
        if 'error' in data:
            raise _meta_error(account, data['error'], 'list')
        raw = data.get('data') or []
        # Views/reach/saves/shares load separately (get_media_insights) so the posts show at once;
        # numbers already cached are included right away.
        cached = _cached_insights([m.get('id') for m in raw])
        for m in raw:
            vals = cached.get(m.get('id'))
            if vals:
                m['insights'] = {'data': [{'name': k, 'values': [{'value': v}]} for k, v in vals.items()]}
        insights_error = ''
        items = [_ig_item(m, app_ids) for m in raw]
    else:
        params = {'fields': f'{FB_FIELDS},{FB_INSIGHTS}', 'limit': page_size or PAGE_SIZE, 'access_token': token}
        if after:
            params['after'] = after
        data = None
        for edge in ('published_posts', 'posts'):
            for fields in (params['fields'], FB_FIELDS):
                data = _get(f'{GRAPH_API_BASE}/{account.account_id}/{edge}', {**params, 'fields': fields})
                if 'error' not in data or data['error'].get('code') == 190:
                    break
            if 'error' not in data or data['error'].get('code') == 190:
                break
        if 'error' in data:
            raise _meta_error(account, data['error'], 'list')
        items = [_fb_item(p, app_ids) for p in data.get('data') or []]
        insights_error = ''

    paging = data.get('paging') or {}
    nxt = (paging.get('cursors') or {}).get('after') if paging.get('next') else None
    return {'items': items, 'next': nxt, 'source': 'meta', 'insights_error': insights_error}


def _mark_deleted_locally(account, media_id):
    from apps.content.models import PostTarget
    where = 'Instagram' if account.platform == 'instagram' else 'Facebook'
    q = PostTarget._base_manager.filter(account=account)
    if str(media_id).startswith('target-'):
        q = q.filter(pk=str(media_id)[7:])
    else:
        q = q.filter(external_post_id=media_id)
    return q.update(status='cancelled', error_message=f'Deleted from {where} via SocialSync',
                    updated_at=timezone.now())


def delete_account_media(account, media_id):
    forget_all_media(account)
    media_id = str(media_id or '').strip()
    if not media_id or '/' in media_id or '?' in media_id:
        raise MediaError('Invalid post id.', 400)
    if account.platform not in ('instagram', 'facebook') or _is_demo(account):
        if not _mark_deleted_locally(account, media_id):
            raise MediaError('Post not found.', 404)
        return {'deleted': True, 'flows': _cleanup_flows(account, media_id)}

    token = account.get_access_token()
    if not token:
        raise MediaError('This account has no Meta connection. Ask your admin to reconnect it.', 401)
    if account.platform == 'instagram':
        if account.connection_source == 'instagram_login':
            raise MediaError(
                'Instagram only allows deleting posts for accounts connected with Facebook Login. '
                'Reconnect this account using "Continue with Facebook".', 400)
        url = f'{GRAPH_API_BASE}/{media_id}'
    else:
        url = f'{GRAPH_API_BASE}/{media_id}'
    try:
        data = requests.delete(url, params={'access_token': token}, timeout=15).json()
    except (requests.RequestException, ValueError):
        raise MediaError("Can't reach Instagram/Facebook right now. Try again in a minute.", 502)
    if isinstance(data, dict) and 'error' in data:
        raise _meta_error(account, data['error'], 'delete')
    if not (data is True or (isinstance(data, dict) and data.get('success'))):
        raise MediaError('Meta did not confirm the delete. Refresh and check the post.', 502)
    _mark_deleted_locally(account, media_id)
    return {'deleted': True, 'flows': _cleanup_flows(account, media_id)}


def _cleanup_flows(account, media_id):
    """Auto DM flows that used this post: remove the post (delete the flow if it was its only post)."""
    try:
        from apps.automation.cleanup import remove_deleted_post_from_flows
        return remove_deleted_post_from_flows(account, media_id)
    except Exception:  # noqa: BLE001 - the post is already deleted; never fail the request here
        return {'deleted': 0, 'updated': 0}


def update_account_media(account, media_id, comments_enabled=None, caption=None):
    """Turn commenting on/off (Instagram) or edit the text of a Facebook Page post."""
    media_id = str(media_id or '').strip()
    if not media_id or '/' in media_id or '?' in media_id:
        raise MediaError('Invalid post id.', 400)
    if _is_demo(account) or account.platform not in ('instagram', 'facebook'):
        raise MediaError('This account is not connected to Meta.', 400)
    token = account.get_access_token()
    if not token:
        raise MediaError('This account has no Meta connection. Ask your admin to reconnect it.', 401)

    if caption is not None:
        if account.platform == 'instagram':
            raise MediaError("Instagram doesn't let apps edit a caption after posting. Use \"Edit on Instagram\".", 400)
        params = {'message': str(caption)[:63206], 'access_token': token}
        url = f'{GRAPH_API_BASE}/{media_id}'
    elif comments_enabled is not None:
        if account.platform != 'instagram':
            raise MediaError('Turning comments on/off is only available for Instagram posts.', 400)
        params = {'comment_enabled': 'true' if comments_enabled else 'false', 'access_token': token}
        url = f'{graph_base(account)}/{media_id}'
    else:
        raise MediaError('Nothing to change.', 400)

    try:
        data = requests.post(url, params=params, timeout=15).json()
    except (requests.RequestException, ValueError):
        raise MediaError("Can't reach Instagram/Facebook right now. Try again in a minute.", 502)
    if isinstance(data, dict) and 'error' in data:
        raise _meta_error(account, data['error'], 'update')
    if not (data is True or (isinstance(data, dict) and (data.get('success') or data.get('id')))):
        raise MediaError('Meta did not confirm the change. Refresh and check the post.', 502)
    return {'updated': True}


DEMO_SONGS = [
    {'id': 'demo_song_1', 'title': 'Golden Hour', 'artist': 'Demo Artist', 'duration_ms': 154000, 'cover': '', 'preview_url': ''},
    {'id': 'demo_song_2', 'title': 'Morning Coffee', 'artist': 'Lo-fi Demo', 'duration_ms': 132000, 'cover': '', 'preview_url': ''},
    {'id': 'demo_song_3', 'title': 'Weekend Vibes', 'artist': 'Demo Band', 'duration_ms': 171000, 'cover': '', 'preview_url': ''},
]


def search_instagram_audio(account, query='', audio_type='music'):
    """Licensed songs (or original sounds) Instagram lets apps attach to Reels. Empty query = trending."""
    if account.platform != 'instagram':
        raise MediaError('Songs are available for Instagram accounts only.', 400)
    if _is_demo(account):
        q = (query or '').lower()
        return [s for s in DEMO_SONGS if not q or q in s['title'].lower() or q in s['artist'].lower()]
    if account.connection_source == 'instagram_login':
        raise MediaError('Songs need the account connected with Facebook login (Instagram-only login is not supported by Meta).', 400)
    token = account.get_access_token()
    if not token:
        raise MediaError('This account has no Meta connection. Ask your admin to reconnect it.', 401)
    params = {'audio_type': 'original_sound' if audio_type == 'original_sound' else 'music',
              'user_id': account.external_id or account.account_id, 'access_token': token}
    if query:
        params['search_query'] = query[:100]
    data = _get(f'{GRAPH_API_BASE}/ig_audio', params)
    if 'error' in data:
        raise _meta_error(account, data['error'], 'audio')
    out = []
    for a in data.get('audio') or data.get('data') or []:
        out.append({
            'id': str(a.get('audio_id') or a.get('id') or ''),
            'title': a.get('title') or 'Untitled',
            'artist': a.get('display_artist') or a.get('ig_username') or '',
            'duration_ms': int(a.get('duration_in_ms') or 0),
            'cover': a.get('cover_artwork_thumbnail_uri') or a.get('cover_artwork_thumbnail_url') or a.get('profile_picture_url') or '',
            'preview_url': a.get('download_url') or '',
        })
    return [a for a in out if a['id']]


BROWSE_QUERIES = ('', 'tamil', 'hindi', 'english', 'telugu', 'malayalam', 'kannada', 'punjabi',
                  'love', 'party', 'devotional', 'instrumental')


def cached_audio_search(account, query='', audio_type='music'):
    """search_instagram_audio with a 30-minute cache (Meta's list doesn't change minute to minute)."""
    from django.core.cache import cache
    key = f'ig-audio:{account.pk}:{audio_type}:{(query or "").strip().lower()[:100]}'
    hit = cache.get(key)
    if hit is not None:
        return hit
    songs = search_instagram_audio(account, query, audio_type)
    cache.set(key, songs, 1800)
    return songs


def spelling_variants(query: str) -> list[str]:
    """
    Other ways people spell the same song name, so 'vennilavey' also finds 'Vennilave'.
    Covers Tamil/Hindi transliteration habits (ee/i, oo/u, zh/l, th/t, double letters, extra y/e/a at the end).
    """
    import re as _re
    q = _re.sub(r'[^\w\s]', ' ', (query or '').lower()).strip()
    q = _re.sub(r'\s+', ' ', q)
    if not q:
        return []
    out = []
    filler = {'song', 'songs', 'music', 'audio', 'video', 'lyrics', 'lyric', 'bgm', 'full', 'movie', 'film',
              'the', 'this', 'that', 'a', 'an', 'of', 'from', 'by', 'and', 'new', 'hd', 'official', 'remix'}

    def add(v):
        v = _re.sub(r'\s+', ' ', v).strip()
        if v and len(v) >= 3 and v != q and v not in out and v not in filler:
            out.append(v)

    core = ' '.join(w for w in q.split() if w not in filler)
    if core and core != q:          # "vennilavey song" -> "vennilavey"
        add(core)
        q = core

    add(_re.sub(r'(\w{3,})[ye]\b', r'\1', q))          # vennilavey -> vennilav / vennilave
    add(_re.sub(r'(\w{3,})y\b', r'\1', q))             # vennilavey -> vennilave
    add(_re.sub(r'(.)\1+', r'\1', q))                   # vennilave -> venilave
    for a, b in (('ee', 'i'), ('oo', 'u'), ('zh', 'l'), ('th', 't'), ('aa', 'a'), ('w', 'v'), ('v', 'w'), ('ph', 'f')):
        if a in q:
            add(q.replace(a, b))
    words = [w for w in q.split() if len(w) >= 3 and w not in filler]
    if len(words) > 1:
        add(' '.join(words[:2]))
        for w in sorted(words, key=len, reverse=True)[:2]:
            add(w)
    if len(q.replace(' ', '')) >= 7:
        add(q[: max(5, int(len(q) * 0.75))])           # first part of a long single word
    return out[:6]


def smart_audio_search(account, query: str, audio_type: str = 'music') -> dict:
    """
    Search Instagram's song library like the app does: exact name first, then spelling variants,
    plus matching 'original audio' clips (songs people uploaded), best matches at the top.
    Returns {'songs': [...], 'searched_as': [...], 'note': str}.
    """
    import difflib
    from concurrent.futures import ThreadPoolExecutor
    q = (query or '').strip()
    first = cached_audio_search(account, q, audio_type)
    found = {s['id']: dict(s, kind='original' if audio_type == 'original_sound' else 'song') for s in first}
    searched = [q]
    if len(found) < 12 and q:
        tries = [(v, audio_type) for v in spelling_variants(q)]
        if audio_type == 'music':
            tries.append((q, 'original_sound'))

        def run(t):
            try:
                return t, cached_audio_search(account, t[0], t[1])
            except MediaError:
                return t, []
        with ThreadPoolExecutor(max_workers=5) as pool:
            for (term, kind), songs in pool.map(run, tries):
                if songs and term not in searched:
                    searched.append(term)
                for song in songs:
                    found.setdefault(song['id'], dict(song, kind='original' if kind == 'original_sound' else 'song'))

    terms = [t.lower() for t in dict.fromkeys([q, *spelling_variants(q)]) if t]

    def score(song):
        title = (song.get('title') or '').lower()
        artist = (song.get('artist') or '').lower()
        best = 0.0
        for t in terms:
            best = max(best,
                       difflib.SequenceMatcher(None, t, title).ratio(),
                       difflib.SequenceMatcher(None, t, artist).ratio() * 0.9,
                       1.0 if t in title else 0.0,
                       0.85 if t in artist else 0.0)
        # licensed songs first: they work on every Reel, original audio may not be allowed everywhere
        return best + (0.3 if song.get('kind') == 'song' else 0)

    songs = sorted(found.values(), key=score, reverse=True) if q else list(found.values())
    note = ''
    if q and not first and songs:
        note = f'No exact match for "{q}". Showing the closest songs.'
    return {'songs': songs, 'searched_as': searched, 'note': note}


def browse_instagram_audio(account):
    """
    Meta's Audio API has no "list every song" call - only trending + search by name. To show a big library
    we run trending plus popular language/mood searches together and merge them (duplicates removed).
    """
    from concurrent.futures import ThreadPoolExecutor
    first_error = None
    seen, merged = set(), []

    def run(q):
        try:
            return cached_audio_search(account, q), None
        except MediaError as exc:
            return [], exc

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(run, BROWSE_QUERIES))
    for songs, err in results:
        if err and first_error is None:
            first_error = err
        for song in songs:
            if song['id'] not in seen:
                seen.add(song['id'])
                merged.append(song)
    if not merged and first_error:
        raise first_error
    return merged


LOCATION_SEARCH_UNAVAILABLE = (
    'Instagram location search needs Meta approval (the "Page Public Metadata Access" feature in App Review). '
    'Until then the location is added to the caption as text.'
)


def search_instagram_locations(account, query):
    """
    Places Instagram can tag (their Facebook Page IDs) for the location_id field.
    Returns (places, note). When Meta has not approved place search for the app, places=[] and note explains.
    """
    from django.core.cache import cache
    q = (query or '').strip()
    if len(q) < 2:
        return [], ''
    if account.platform != 'instagram' or _is_demo(account):
        return [], ''
    if cache.get(f'ig-loc-unavailable:{account.pk}'):
        return [], LOCATION_SEARCH_UNAVAILABLE
    token = account.get_access_token()
    if not token:
        return [], ''
    data = _get(f'{GRAPH_API_BASE}/pages/search', {
        'q': q[:80], 'fields': 'id,name,location{city,country,street}', 'limit': 8, 'access_token': token,
    })
    if 'error' in data:
        cache.set(f'ig-loc-unavailable:{account.pk}', True, 3600)
        return [], LOCATION_SEARCH_UNAVAILABLE
    places = []
    for p in data.get('data') or []:
        loc = p.get('location') or {}
        detail = ', '.join(x for x in (loc.get('street'), loc.get('city'), loc.get('country')) if x)
        if p.get('id') and p.get('name') and loc:
            places.append({'id': str(p['id']), 'name': p['name'], 'detail': detail})
    return places, ''


def lookup_instagram_user(account, username):
    """
    Look up an Instagram username for the collaborator picker (Business Discovery).
    Returns {'username', 'name', 'avatar', 'followers', 'found': True} for professional accounts,
    or {'username', 'found': False, 'note'} when Meta can't show it (personal/private account or a typo).
    """
    import re
    from django.core.cache import cache
    name = (username or '').strip().lstrip('@').lower()
    if not re.fullmatch(r'[a-z0-9._]{1,30}', name):
        return None
    if account.platform != 'instagram' or _is_demo(account):
        return {'username': name, 'found': False, 'note': ''}
    key = f'ig-user-lookup:{account.pk}:{name}'
    cached = cache.get(key)
    if cached:
        return cached
    token = account.get_access_token()
    if not token:
        return {'username': name, 'found': False, 'note': ''}
    owner = 'me' if account.connection_source == 'instagram_login' else account.account_id
    data = _get(f'{graph_base(account)}/{owner}', {
        'fields': f'business_discovery.username({name}){{username,name,profile_picture_url,followers_count}}',
        'access_token': token,
    })
    bd = (data or {}).get('business_discovery') if 'error' not in (data or {}) else None
    if bd and bd.get('username'):
        result = {
            'username': bd['username'], 'name': bd.get('name') or '',
            'avatar': bd.get('profile_picture_url') or '', 'followers': bd.get('followers_count'),
            'found': True,
        }
    else:
        result = {
            'username': name, 'found': False,
            'note': "Instagram can only preview business/creator accounts. Personal accounts can still be invited "
                    "- check the spelling.",
        }
    cache.set(key, result, 3600)
    return result
