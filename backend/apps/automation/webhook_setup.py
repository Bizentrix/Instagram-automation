"""
Point Meta's webhooks at SocialSync automatically.

The free tunnel gets a new address on every restart, so each time the address changes we
re-register the callback with Meta's App Subscriptions API (POST /{app-id}/subscriptions, app token).
Result is written to backend/webhook_status.txt and kept in STATUS for the Auto DM setup panel.
"""
import json
import logging
import threading
import time
from pathlib import Path

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

WEBHOOK_PATH = '/api/comments/webhook/meta/'
OBJECTS = {
    'instagram': 'comments,messages,messaging_postbacks',
    'page': 'feed,messages,messaging_postbacks',
}
STATUS = {'state': 'not_started', 'callback_url': '', 'results': {}, 'checked_at': None}


def _graph_base():
    from apps.social_accounts.meta_service import GRAPH_API_BASE
    return GRAPH_API_BASE


def _write_status():
    try:
        (Path(settings.BASE_DIR) / 'webhook_status.txt').write_text(json.dumps(STATUS, indent=2, default=str), encoding='utf-8')
    except OSError:
        pass


def register(base_url: str, attempts: int = 4) -> dict:
    app_id = (getattr(settings, 'META_APP_ID', '') or '').strip()
    secret = (getattr(settings, 'META_APP_SECRET', '') or '').strip()
    token = (getattr(settings, 'META_WEBHOOK_VERIFY_TOKEN', '') or '').strip()
    callback = base_url.rstrip('/') + WEBHOOK_PATH
    STATUS.update(callback_url=callback, results={}, checked_at=time.time())
    if not (app_id and secret and token):
        STATUS['state'] = 'not_configured'
        _write_status()
        return STATUS
    for obj, fields in OBJECTS.items():
        msg = ''
        for i in range(attempts):
            time.sleep(4 + i * 4)  # give the new tunnel address time to resolve; Meta calls it right away
            try:
                resp = requests.post(f'{_graph_base()}/{app_id}/subscriptions', data={
                    'object': obj, 'callback_url': callback, 'fields': fields,
                    'verify_token': token, 'include_values': 'true',
                    'access_token': f'{app_id}|{secret}',
                }, timeout=30)
                data = resp.json() if resp.content else {}
            except (requests.RequestException, ValueError) as exc:
                msg = str(exc)
                continue
            if resp.ok and data.get('success'):
                msg = 'ok'
                break
            msg = ((data.get('error') or {}).get('message') or resp.text or '')[:300]
        STATUS['results'][obj] = msg
    ok = [o for o, m in STATUS['results'].items() if m == 'ok']
    STATUS['state'] = 'registered' if ok else 'failed'
    _write_status()
    logger.warning('Meta webhook registration %s: %s', STATUS['state'], STATUS['results'])
    if ok:
        _subscribe_accounts()
    return STATUS


def _subscribe_accounts():
    """Ask Meta to deliver each connected account's comments + DM events to this app."""
    try:
        from apps.social_accounts.models import SocialAccount
        from .dm_flow import subscribe_account_webhooks
        subs = {}
        accounts = (SocialAccount.objects.filter(is_active=True, platform__in=('instagram', 'facebook'))
                    .exclude(status__in=('disconnected', 'expired')))
        for acc in accounts:
            if not acc.get_access_token():
                continue  # old record without a login: nothing to subscribe
            ok, msg = subscribe_account_webhooks(acc)
            subs[acc.username or str(acc.id)] = 'ok' if ok else msg[:200]
        STATUS['accounts'] = subs
        _write_status()
    except Exception as exc:  # noqa: BLE001
        STATUS['accounts'] = {'error': str(exc)[:200]}
        _write_status()


def register_in_background(base_url: str) -> None:
    threading.Thread(target=register, args=(base_url,), name='meta-webhook-register', daemon=True).start()
