"""
Comment-to-DM flows (like ManyChat / "comment LINK and I'll DM you").

Flow for one person:
  1. They comment a keyword on a post            -> rule matches (engine.rule_matches_comment)
  2. We reply publicly to the comment (optional)  -> "Great! Check your message"
  3. We send a Private Reply DM with a button      -> "Send me the link"
  4. They tap the button (webhook postback)        -> optional "follow us first" gate
  5. We send the link message with an Open button  -> link click tracked via /r/<token>/
"""
import random
import re
import secrets
import logging

import requests
from django.conf import settings
from django.utils import timezone

from apps.comments.meta_comments_service import (
    MetaCommentGraphError,
    _extract_graph_error,
    _is_demo,
    post_comment_reply_on_meta,
    require_active_meta_token,
)
from apps.comments.models import Comment, CommentReply
from apps.social_accounts.meta_service import graph_base
from apps.social_accounts.models import SocialAccount
from .models import AutomationRule, DMFlowRun

logger = logging.getLogger(__name__)

POSTBACK_PREFIX = 'SSFLOW:'
BUTTON_MAX = 20
TEXT_MAX = 640


def default_flow() -> dict:
    return {
        'match': 'contains',            # contains | exact
        'once_per_user': True,          # one DM per person per post
        'public_reply': {
            'enabled': True,
            'replies': [
                'Great! Check your message \U0001F4E9',
                'Sent you a message! Check it out!',
                'Done ✅ Check your DMs',
            ],
        },
        'opening_dm': {
            'enabled': True,            # False = send the link straight away
            'text': "Hey there! I'm so happy you're here, thanks so much for your interest \U0001F60A\n\n"
                    "Click below and I'll send you the link in just a sec ✨",
            'button': 'Send me the link',
        },
        'follow_gate': {
            'enabled': False,
            'text': "Almost there! Follow us first so you don't miss the next one, then tap below \U0001F447",
            'button': "I'm following ✅",
        },
        'link_dm': {
            'text': 'Here you go! Tap below to open it \U0001F447',
            'url': '',
            'button': 'Open',
        },
    }


def merged_flow(rule: AutomationRule) -> dict:
    base = default_flow()
    data = rule.flow if isinstance(rule.flow, dict) else {}
    for key, val in data.items():
        if isinstance(val, dict) and isinstance(base.get(key), dict):
            base[key] = {**base[key], **val}
        else:
            base[key] = val
    return base


def validate_flow(flow: dict) -> list[str]:
    errors = []
    link = flow.get('link_dm') or {}
    url = str(link.get('url') or '').strip()
    if not re.match(r'^https?://\S+\.\S+', url):
        errors.append('Add the link to send (it must start with https://).')
    if not str(link.get('text') or '').strip():
        errors.append('Write the message that goes with the link.')
    for key, label in (('opening_dm', 'first DM'), ('follow_gate', 'follow message'), ('link_dm', 'link message')):
        step = flow.get(key) or {}
        if key != 'link_dm' and not step.get('enabled'):
            continue
        if len(str(step.get('text') or '')) > TEXT_MAX:
            errors.append(f'The {label} is too long (max {TEXT_MAX} characters).')
        btn = str(step.get('button') or '').strip()
        if not btn:
            errors.append(f'The {label} needs a button label.')
        elif len(btn) > BUTTON_MAX:
            errors.append(f'The {label} button label must be {BUTTON_MAX} characters or less.')
    pr = flow.get('public_reply') or {}
    if pr.get('enabled') and not [r for r in pr.get('replies') or [] if str(r).strip()]:
        errors.append('Add at least one public reply, or switch public replies off.')
    return errors


# ---------------------------------------------------------------- Meta send helpers

def _personalise(text: str, name: str) -> str:
    handle = f'@{name.lstrip("@")}' if name else ''
    first = (name or '').lstrip('@').split('.')[0].split('_')[0]
    return (text or '').replace('{username}', handle).replace('{author}', handle).replace('{first_name}', first or 'there').strip()


def _button_message(text: str, buttons: list[dict]) -> dict:
    return {
        'attachment': {
            'type': 'template',
            'payload': {'template_type': 'button', 'text': text[:TEXT_MAX], 'buttons': buttons[:3]},
        }
    }


def _send_message(account: SocialAccount, recipient: dict, message: dict) -> str:
    """POST /{account}/messages. recipient = {'comment_id': ...} (private reply) or {'id': IGSID/PSID}."""
    if _is_demo(account):
        return f'demo_msg_{secrets.token_hex(5)}'
    token = require_active_meta_token(account)
    ext_id = account.external_id or account.account_id
    url = f'{graph_base(account)}/{ext_id}/messages'
    try:
        resp = requests.post(url, params={'access_token': token},
                             json={'recipient': recipient, 'message': message}, timeout=15)
    except requests.RequestException as exc:
        raise MetaCommentGraphError(f'Network error sending DM: {exc}', status_code=502) from exc
    if resp.status_code >= 400:
        msg, code, subcode = _extract_graph_error(resp)
        if code in (10, 200, 230) or 'permission' in (msg or '').lower():
            msg = (f'{msg} - reconnect this account so SocialSync can get the messaging permission '
                   f'(instagram_manage_messages / pages_messaging).')
        raise MetaCommentGraphError(msg, code=code, subcode=subcode, status_code=502)
    try:
        data = resp.json()
    except ValueError:
        data = {}
    return str(data.get('message_id') or data.get('id') or '')


def _send_buttons(account: SocialAccount, recipient: dict, text: str, buttons: list[dict]) -> str:
    """Button template first; if Meta refuses templates here, fall back to quick replies / plain link."""
    try:
        return _send_message(account, recipient, _button_message(text, buttons))
    except MetaCommentGraphError as exc:
        if 'permission' in str(getattr(exc, 'message', exc)).lower():
            raise
        btn = buttons[0]
        if btn.get('type') == 'postback':
            fallback = {'text': text[:TEXT_MAX], 'quick_replies': [
                {'content_type': 'text', 'title': btn['title'], 'payload': btn['payload']}]}
        else:
            fallback = {'text': f"{text}\n\n{btn.get('url')}"[:TEXT_MAX]}
        return _send_message(account, recipient, fallback)


def _is_following(account: SocialAccount, user_id: str) -> bool:
    """Instagram only: User Profile API exposes is_user_follow_business. Unknown -> True (never block)."""
    if account.platform != 'instagram' or _is_demo(account) or not user_id:
        return True
    try:
        token = require_active_meta_token(account)
        resp = requests.get(f'{graph_base(account)}/{user_id}',
                            params={'fields': 'is_user_follow_business', 'access_token': token}, timeout=10)
        if resp.status_code >= 400:
            return True
        return bool(resp.json().get('is_user_follow_business', True))
    except Exception:  # noqa: BLE001 - never block a lead on a lookup error
        return True


def tracked_url(run: DMFlowRun, url: str) -> str:
    base = (getattr(settings, 'PUBLIC_BASE_URL', '') or '').rstrip('/')
    if not base:
        return url
    return f'{base}/api/automation/r/{run.token}/'


# ---------------------------------------------------------------- flow steps

def _send_link(run: DMFlowRun, flow: dict, recipient: dict) -> None:
    link = flow['link_dm']
    text = _personalise(link.get('text'), run.commenter_username)
    _send_buttons(run.account, recipient, text, [{
        'type': 'web_url',
        'url': tracked_url(run, link.get('url')),
        'title': (link.get('button') or 'Open')[:BUTTON_MAX],
    }])
    run.stage = 'link_sent'
    run.link_sent_at = timezone.now()


def start_flow(rule: AutomationRule, comment: Comment, *, is_test: bool = False) -> DMFlowRun:
    """Steps 2 + 3: public reply and the first private DM."""
    flow = merged_flow(rule)
    account = comment.social_account
    run = DMFlowRun.objects.create(
        organization=comment.organization, rule=rule, account=account, comment=comment,
        commenter_username=comment.author_username or comment.author_name or '',
        post_id=comment.post_id or '', comment_text=comment.content or '',
        token=secrets.token_urlsafe(12)[:16], is_test=is_test,
    )
    try:
        pr = flow.get('public_reply') or {}
        replies = [r for r in (pr.get('replies') or []) if str(r).strip()]
        if pr.get('enabled') and replies:
            reply_text = _personalise(random.choice(replies), '')
            try:
                reply_id = post_comment_reply_on_meta(account, comment.platform_comment_id, reply_text)
                CommentReply.objects.create(
                    organization=comment.organization, comment=comment, reply_text=reply_text,
                    external_reply_id=reply_id, is_ai_generated=False, is_approved=True,
                )
                run.public_reply_text = reply_text
            except MetaCommentGraphError as exc:  # the DM still goes out
                logger.warning('DM flow public reply failed: %s', exc)

        recipient = {'comment_id': comment.platform_comment_id}
        opening = flow.get('opening_dm') or {}
        if opening.get('enabled', True):
            text = _personalise(opening.get('text'), run.commenter_username)
            _send_buttons(account, recipient, text, [{
                'type': 'postback',
                'title': (opening.get('button') or 'Send me the link')[:BUTTON_MAX],
                'payload': f'{POSTBACK_PREFIX}{run.id}',
            }])
            run.stage = 'dm_sent'
        else:
            _send_link(run, flow, recipient)
        run.dm_sent_at = timezone.now()
        comment.is_read = True
        comment.status = 'replied'
        comment.save(update_fields=['is_read', 'status', 'updated_at'])
    except MetaCommentGraphError as exc:
        run.stage = 'failed'
        run.error = exc.message if hasattr(exc, 'message') else str(exc)
        run.save()
        raise
    run.save()
    return run


def handle_postback(account: SocialAccount, sender_id: str, payload: str) -> DMFlowRun | None:
    """Step 4/5: the person tapped a button in our DM."""
    if not str(payload or '').startswith(POSTBACK_PREFIX):
        return None
    try:
        run_id = int(str(payload)[len(POSTBACK_PREFIX):])
    except ValueError:
        return None
    run = DMFlowRun.objects.filter(pk=run_id, account=account).select_related('rule', 'account').first()
    if not run:
        return None
    flow = merged_flow(run.rule)
    run.recipient_id = sender_id or run.recipient_id
    if not run.clicked_at:
        run.clicked_at = timezone.now()
    recipient = {'id': run.recipient_id}
    try:
        gate = flow.get('follow_gate') or {}
        if gate.get('enabled') and not _is_following(account, run.recipient_id):
            _send_buttons(account, recipient, _personalise(gate.get('text'), run.commenter_username),
                          [{'type': 'postback', 'title': (gate.get('button') or "I'm following")[:BUTTON_MAX],
                            'payload': f'{POSTBACK_PREFIX}{run.id}'}])
            run.stage = 'follow_gate'
        else:
            _send_link(run, flow, recipient)
        run.error = ''
    except MetaCommentGraphError as exc:
        run.stage = 'failed'
        run.error = getattr(exc, 'message', str(exc))
    run.save()
    return run


def parse_messaging_events(payload: dict) -> list[dict]:
    """Postbacks (button taps) and quick-reply payloads from Instagram / Messenger webhooks."""
    out = []
    if not isinstance(payload, dict):
        return out
    obj = str(payload.get('object') or '').lower()
    for entry in payload.get('entry') or []:
        if not isinstance(entry, dict):
            continue
        entry_id = str(entry.get('id') or '')
        for ev in entry.get('messaging') or []:
            if not isinstance(ev, dict):
                continue
            pb = ev.get('postback') or {}
            qr = (ev.get('message') or {}).get('quick_reply') or {}
            data = pb.get('payload') or qr.get('payload')
            if not data:
                continue
            out.append({
                'platform': 'instagram' if obj == 'instagram' else 'facebook',
                'account_ext_id': entry_id or str((ev.get('recipient') or {}).get('id') or ''),
                'sender_id': str((ev.get('sender') or {}).get('id') or ''),
                'payload': str(data),
            })
    return out


def subscribe_account_webhooks(account: SocialAccount) -> tuple[bool, str]:
    """Ask Meta to send this account's comments + DM button taps to our webhook."""
    if _is_demo(account):
        return True, 'Demo account: webhooks simulated.'
    try:
        token = require_active_meta_token(account)
    except MetaCommentGraphError as exc:
        return False, getattr(exc, 'message', str(exc))
    if account.platform == 'facebook':
        url = f'{graph_base(account)}/{account.external_id or account.account_id}/subscribed_apps'
        fields = 'feed,messages,messaging_postbacks'
    elif account.connection_source == 'instagram_login':
        url = f'{graph_base(account)}/me/subscribed_apps'
        fields = 'comments,messages,messaging_postbacks'
    else:
        if not account.linked_page_id:
            return False, 'No linked Facebook Page found for this Instagram account.'
        url = f'{graph_base(account)}/{account.linked_page_id}/subscribed_apps'
        fields = 'feed,messages,messaging_postbacks'
    try:
        resp = requests.post(url, params={'subscribed_fields': fields, 'access_token': token}, timeout=15)
    except requests.RequestException as exc:
        return False, str(exc)
    if resp.status_code >= 400:
        msg, _, _ = _extract_graph_error(resp)
        return False, msg
    return True, 'Subscribed.'


def flow_stats(rule: AutomationRule) -> dict:
    runs = DMFlowRun.objects.filter(rule=rule, is_test=False)
    total = runs.count()
    return {
        'comments': total,
        'dms_sent': runs.exclude(dm_sent_at__isnull=True).count(),
        'clicked': runs.exclude(clicked_at__isnull=True).count(),
        'links_sent': runs.exclude(link_sent_at__isnull=True).count(),
        'link_opened': runs.exclude(link_opened_at__isnull=True).count(),
        'failed': runs.filter(stage='failed').count(),
    }
