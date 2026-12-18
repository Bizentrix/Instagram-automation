"""
Fast comment checker for Comment-to-DM flows.

Meta only sends comment webhooks to apps that are Live with Advanced Access, so on most setups the DM
would wait for the 5-minute comment sync (or never come). This job runs every ~30 s and reads the
comments of just the posts that active flows watch, then hands new ones to the normal pipeline
(ingest_incoming_comment -> automation rules -> DM). Duplicates are ignored by comment id, so it
works side by side with webhooks.

It also remembers, per account, when it last checked, what went wrong and the last comment made
by the account itself (Instagram never lets an account DM itself - the #1 reason "testing" fails).
"""
import logging

from django.core.cache import cache
from django.db import IntegrityError
from django.utils import timezone

from apps.social_accounts.models import SocialAccount

logger = logging.getLogger(__name__)

POLL_KEY = 'dmflow-poll:{}'
OWN_KEY = 'dmflow-own:{}'
RECENT_MEDIA_KEY = 'dmflow-media:{}'


def poll_status(account_id):
    return cache.get(POLL_KEY.format(account_id)) or {}


def last_own_comment(account_id):
    return cache.get(OWN_KEY.format(account_id))


def _active_flows(rule_ids=None):
    from .models import AutomationRule
    qs = AutomationRule.objects.filter(action_type='dm_flow', is_active=True, status='active')
    if rule_ids:
        qs = qs.filter(pk__in=rule_ids)
    return list(qs.select_related('account', 'organization'))


def _accounts_for(rule):
    if rule.account_id:
        return [rule.account]
    return list(SocialAccount.objects.filter(
        organization=rule.organization, is_active=True, platform__in=('instagram', 'facebook'),
    ).exclude(status__in=('disconnected', 'expired')))


def _recent_media(account, token, base, ext):
    hit = cache.get(RECENT_MEDIA_KEY.format(account.pk))
    if hit is not None:
        return hit
    from apps.comments.meta_comments_service import _safe_meta_get_json
    edge = 'media' if account.platform == 'instagram' else 'posts'
    data = _safe_meta_get_json(f'{base}/{ext}/{edge}', {'fields': 'id', 'limit': 6, 'access_token': token}) or {}
    ids = [str(m['id']) for m in data.get('data') or [] if m.get('id')]
    cache.set(RECENT_MEDIA_KEY.format(account.pk), ids, 300)
    return ids


def _read_comments(account, token, base, post_id):
    import requests
    fields = ('id,text,username,timestamp,from' if account.platform == 'instagram'
              else 'id,message,from,created_time')
    resp = requests.get(f'{base}/{post_id}/comments',
                        params={'fields': fields, 'limit': 30, 'access_token': token}, timeout=15)
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if 'error' in data:
        err = data['error'] or {}
        raise RuntimeError(err.get('message') or 'Instagram did not return the comments.')
    return data.get('data') or []


def _event(account, post_id, row):
    from apps.comments.meta_comments_service import _parse_dt_safe
    frm = row.get('from') or {}
    if account.platform == 'instagram':
        username = str(row.get('username') or frm.get('username') or 'instagram_user')
        text, ts = row.get('text'), row.get('timestamp')
    else:
        username = str(frm.get('name') or 'Facebook User')
        text, ts = row.get('message'), row.get('created_time')
    return {
        'platform': account.platform,
        'platform_comment_id': str(row.get('id') or ''),
        'post_ext_id': post_id,
        'post_title': '',
        'author_id': str(frm.get('id') or ''),
        'author_username': username,
        'author_name': username,
        'content': str(text or '').strip(),
        'external_created_at': _parse_dt_safe(ts),
    }


def poll_account(account, post_ids, include_recent):
    """Read comments of these posts (plus the latest ones when a flow watches 'any post')."""
    from apps.comments.meta_comments_service import MetaCommentGraphError, _is_demo, require_active_meta_token
    from apps.comments.models import Comment
    from apps.comments.sync_service import ingest_incoming_comment
    from apps.social_accounts.meta_service import graph_base

    status = {'at': timezone.now().isoformat(), 'ok': True, 'error': '', 'posts': 0, 'new': 0,
              'seen': 0, 'recent': []}
    if _is_demo(account):
        status['error'] = 'demo account (not checked)'
        _write_status_file(account, status)
        return status
    try:
        token = require_active_meta_token(account)
    except MetaCommentGraphError as exc:
        status.update(ok=False, error=exc.message)
        cache.set(POLL_KEY.format(account.pk), status, 86400)
        _write_status_file(account, status)
        return status
    base = graph_base(account)
    ext = str(account.external_id or account.account_id or '')
    posts = list(dict.fromkeys(str(p) for p in post_ids if str(p).strip()))
    if include_recent:
        posts += [p for p in _recent_media(account, token, base, ext) if p not in posts]
    status['posts'] = len(posts)
    for pid in posts[:15]:
        try:
            rows = _read_comments(account, token, base, pid)
        except Exception as exc:  # noqa: BLE001 - one bad post must not stop the rest
            from .cleanup import confirm_post_deleted, remove_deleted_post_from_flows
            if pid in post_ids and confirm_post_deleted(account, str(exc)):
                # the post was deleted on Instagram/Facebook: remove it from its flows
                res = remove_deleted_post_from_flows(account, pid)
                status.setdefault('removed_posts', []).append({'post': pid, **res})
                continue
            status.update(ok=False, error=str(exc)[:300])
            continue
        for row in rows:
            ev = _event(account, pid, row)
            if not ev['platform_comment_id'] or not ev['content']:
                continue
            status['seen'] += 1
            if len(status['recent']) < 15:
                status['recent'].append({'post': pid, 'user': ev['author_username'], 'text': ev['content'][:60]})
            if ev['author_id'] and ev['author_id'] == ext or (
                    account.platform == 'instagram' and account.username
                    and ev['author_username'].lower() == account.username.lstrip('@').lower()):
                own = last_own_comment(account.pk)
                if not own or own.get('id') != ev['platform_comment_id']:
                    when = ev['external_created_at']
                    cache.set(OWN_KEY.format(account.pk), {
                        'id': ev['platform_comment_id'], 'text': ev['content'][:120], 'post_id': pid,
                        'at': when.isoformat() if when else status['at'],
                    }, 7 * 86400)
                continue
            if Comment.objects.filter(platform_comment_id=ev['platform_comment_id']).exists():
                continue
            try:
                _, created, logs = ingest_incoming_comment(account, ev)
                logger.warning('Auto DM checker: new comment by @%s on %s -> %d automation action(s)',
                               ev['author_username'], pid, len(logs))
            except IntegrityError:
                continue  # the webhook saved it at the same moment
            except Exception:  # noqa: BLE001
                logger.exception('DM flow poll: could not process comment %s', ev['platform_comment_id'])
                continue
            if created:
                status['new'] += 1
    if status['error']:
        logger.warning('Auto DM checker for @%s: %s', account.username, status['error'])
    cache.set(POLL_KEY.format(account.pk), status, 86400)
    _write_status_file(account, status)
    return status


_STATUS_FILE_LOCK = __import__('threading').Lock()


def _write_status_file(account, status):
    """backend/dm_poll_status.txt - what the checker saw last (for troubleshooting; no tokens)."""
    import json
    from pathlib import Path
    from django.conf import settings
    path = Path(settings.BASE_DIR) / 'dm_poll_status.txt'
    with _STATUS_FILE_LOCK:
        try:
            data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        except (ValueError, OSError):
            data = {}
        data['_last_run'] = timezone.now().isoformat()
        if account is not None:
            data[f'@{account.username}#{account.pk}'] = status
        else:
            data['_note'] = status.get('note', '')
        try:
            tmp_path = path.with_suffix('.tmp')
            tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
            tmp_path.replace(path)
        except OSError:
            pass


def poll_dm_flow_comments(rule_ids=None):
    """Scheduler job: check the posts every active Comment-to-DM flow watches."""
    plan = {}  # account_id -> [account, set(post_ids), include_recent]
    for rule in _active_flows(rule_ids):
        for acc in _accounts_for(rule):
            if not acc or acc.platform not in ('instagram', 'facebook'):
                continue
            entry = plan.setdefault(acc.pk, [acc, set(), False])
            if rule.post_ids:
                entry[1].update(str(p) for p in rule.post_ids)
            else:
                entry[2] = True
    results = {}
    if not plan:
        _write_status_file(None, {'at': timezone.now().isoformat(), 'note': 'no active Auto DM flows'})
    for acc_id, (acc, post_ids, include_recent) in plan.items():
        try:
            results[acc_id] = poll_account(acc, post_ids, include_recent)
        except Exception as exc:  # noqa: BLE001
            logger.exception('DM flow poll failed for account %s', acc_id)
            results[acc_id] = {'ok': False, 'error': str(exc)[:300]}
            _write_status_file(acc, {'at': timezone.now().isoformat(), 'ok': False, 'error': f'crash: {exc}'[:300]})
    try:
        _write_flow_report(rule_ids)
    except Exception:  # noqa: BLE001 - troubleshooting only
        logger.exception('Auto DM checker: could not write flow report')
    return results


def _write_flow_report(rule_ids=None):
    """Add 'what happened to each comment' per flow to dm_poll_status.txt (same text as Live activity)."""
    import json
    from datetime import timedelta
    from pathlib import Path
    from django.conf import settings
    from apps.comments.models import Comment
    from .dm_flow import merged_flow
    from .engine import extract_rule_keywords
    from .models import DMFlowRun
    from .views import _explain_comment
    path = Path(settings.BASE_DIR) / 'dm_poll_status.txt'
    try:
        data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    except (ValueError, OSError):
        data = {}
    flows = {}
    for rule in _active_flows(rule_ids):
        accs = [a.id for a in _accounts_for(rule) if a]
        qs = Comment.objects.filter(social_account_id__in=accs,
                                    created_at__gte=(rule.created_at or timezone.now()) - timedelta(days=1))
        if rule.post_ids:
            qs = qs.filter(post_id__in=[str(p) for p in rule.post_ids])
        comments = list(qs.order_by('-created_at')[:10])
        runs = {r.comment_id: r for r in DMFlowRun.objects.filter(rule=rule, comment__in=comments, is_test=False)}
        flow, kws = merged_flow(rule), extract_rule_keywords(rule)
        items = []
        for c in comments:
            state, msg = _explain_comment(rule, c, runs.get(c.id), kws, flow)
            r = runs.get(c.id)
            items.append({'user': c.author_username, 'text': c.content[:60], 'post': c.post_id,
                          'commented_at': str(c.external_created_at or c.created_at), 'state': state, 'why': msg,
                          'raw_error': (r.error[:300] if r and r.error else ''),
                          'public_reply': bool(r and r.public_reply_text)})
        flows[f'{rule.id}: {rule.name}'] = {'keywords': kws, 'post_ids': rule.post_ids, 'created': str(rule.created_at),
                                             'comments': items}
    data['flows'] = flows
    try:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
    except OSError:
        pass
