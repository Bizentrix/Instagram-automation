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
FILE_POSTBACK_PREFIX = 'SSFILE:'   # 'Send me the file' button in an instant DM
BUTTON_MAX = 20
TEXT_MAX = 640


def default_flow() -> dict:
    return {
        'match': 'contains',            # contains | exact
        'once_per_user': True,          # one DM per person per post
        'public_reply': {
            'enabled': True,
            'replies': [
                'Great! Check your DMs \U0001F4E9 (look in Message Requests if you don\'t see it)',
                'Sent you a message! Check your DM requests \U0001F4E9',
                'Done ✅ Check your DMs (or Message Requests)',
            ],
        },
        'opening_dm': {
            # False (default) = "Instant": the link is in the very first DM, so people who never
            # messaged you get it even while the DM waits in their Message Requests.
            # True = "Tap first" (ManyChat style): they tap a button, then get link + file.
            'enabled': False,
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
            'file_button': 'Send me the file',
            'file': None,               # {'path','name','kind','size'} uploaded via /dm-files/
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
    has_file = bool(isinstance(link.get('file'), dict) and link['file'].get('path'))
    if url and not re.match(r'^https?://\S+\.\S+', url):
        errors.append('The link must start with https://')
    if not url and not has_file:
        errors.append('Add a link or attach a file to send.')
    if not str(link.get('text') or '').strip():
        errors.append('Write the message that goes with the link.')
    for key, label in (('opening_dm', 'first DM'), ('follow_gate', 'follow message'), ('link_dm', 'link message')):
        step = flow.get(key) or {}
        if key != 'link_dm' and not step.get('enabled'):
            continue
        if key == 'link_dm' and not url:
            continue  # file only: no button needed
        if len(str(step.get('text') or '')) > TEXT_MAX:
            errors.append(f'The {label} is too long (max {TEXT_MAX} characters).')
        btn = str(step.get('button') or '').strip()
        if not btn:
            errors.append(f'The {label} needs a button label.')
        elif len(btn) > BUTTON_MAX:
            errors.append(f'The {label} button label must be {BUTTON_MAX} characters or less.')
    if len(str(link.get('file_button') or '')) > BUTTON_MAX:
        errors.append(f'The file button label must be {BUTTON_MAX} characters or less.')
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
    # A temporary tunnel address changes on every restart; a tracked link through it would
    # break later, so send the real link instead (opens are then not counted).
    if not base or getattr(settings, 'PUBLIC_BASE_URL_IS_TEMPORARY', False):
        return url
    return f'{base}/api/automation/r/{run.token}/'


# ---------------------------------------------------------------- flow steps

FILE_KINDS = {
    'pdf': 'file',
    'png': 'image', 'jpg': 'image', 'jpeg': 'image', 'webp': 'image',
    'mp4': 'video', 'mov': 'video', 'webm': 'video',
    'mp3': 'audio', 'm4a': 'audio', 'aac': 'audio', 'wav': 'audio',
}
FILE_MAX_BYTES = {'image': 8 * 1024 * 1024, 'video': 25 * 1024 * 1024,
                  'audio': 25 * 1024 * 1024, 'file': 25 * 1024 * 1024}


def public_file_url(file_info: dict) -> str:
    """Address Meta downloads the attachment from (needs the public tunnel / PUBLIC_BASE_URL)."""
    base = (getattr(settings, 'PUBLIC_BASE_URL', '') or getattr(settings, 'META_PUBLIC_MEDIA_BASE_URL', '') or '').rstrip('/')
    path = str((file_info or {}).get('path') or '').lstrip('/')
    if not base or not path:
        return ''
    media = (getattr(settings, 'MEDIA_URL', '/media/') or '/media/').strip('/')
    return f'{base}/{media}/{path}'


def _send_file(account: SocialAccount, recipient: dict, file_info: dict) -> str:
    if _is_demo(account):
        return f'demo_file_{secrets.token_hex(4)}'
    url = public_file_url(file_info)
    if not url:
        raise MetaCommentGraphError(
            'The file could not be sent: SocialSync has no public web address yet. '
            'Restart the backend so the tunnel starts (Instagram downloads the file from it).', status_code=502)
    kind = file_info.get('kind') or 'file'
    return _send_message(account, recipient, {'attachment': {'type': kind, 'payload': {'url': url}}})


def _send_link(run: DMFlowRun, flow: dict, recipient: dict) -> None:
    link = flow['link_dm']
    text = _personalise(link.get('text'), run.commenter_username)
    url = str(link.get('url') or '').strip()
    file_info = link.get('file') if isinstance(link.get('file'), dict) and link['file'].get('path') else None
    # A private reply (recipient = comment_id) may contain only ONE message until the person
    # answers; after their button tap (recipient = their id) we can send several.
    one_message_only = 'comment_id' in recipient
    if file_info and not url and one_message_only:
        _send_file(run.account, recipient, file_info)          # the file itself is the one message
    else:
        if url:
            buttons = [{
                'type': 'web_url',
                'url': tracked_url(run, url),
                'title': (link.get('button') or 'Open')[:BUTTON_MAX],
            }]
            if file_info and one_message_only:
                # Only one message is allowed before they answer: offer the file as a 2nd button
                buttons.append({'type': 'postback', 'title': (link.get('file_button') or 'Send me the file')[:BUTTON_MAX],
                                'payload': f'{FILE_POSTBACK_PREFIX}{run.id}'})
            _send_buttons(run.account, recipient, text, buttons)
        elif text:
            _send_message(run.account, recipient, {'text': text[:TEXT_MAX]})
        if file_info and not one_message_only:
            _send_file(run.account, recipient, file_info)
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
            reply_text = _personalise(random.choice(replies), run.commenter_username)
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
        gate = flow.get('follow_gate') or {}
        if gate.get('enabled'):
            # Follow gate is enabled: require follow before sending link
            text = _personalise(
                opening.get('text') if opening.get('enabled') else (
                    "Hey there! Thanks so much for your interest 😊\n\n"
                    "Tap below and I'll send you the link in just a sec ✨"
                ),
                run.commenter_username,
            )
            btn = (opening.get('button') or 'Send me the link')[:BUTTON_MAX]
            _send_buttons(account, recipient, text, [{
                'type': 'postback',
                'title': btn,
                'payload': f'{POSTBACK_PREFIX}{run.id}',
            }])
            run.stage = 'dm_sent'
        elif opening.get('enabled', True):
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
    payload = str(payload or '')
    if payload.startswith(FILE_POSTBACK_PREFIX):
        return _handle_file_postback(account, sender_id, payload)
    if not payload.startswith(POSTBACK_PREFIX):
        return None
    try:
        run_id = int(payload[len(POSTBACK_PREFIX):])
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
    if run.link_sent_at:
        # Already delivered: repeat taps (and Meta's webhook retries) must not resend it.
        run.save(update_fields=['recipient_id', 'clicked_at'])
        return run
    try:
        gate = flow.get('follow_gate') or {}
        if gate.get('enabled') and not _is_following(account, run.recipient_id):
            _send_buttons(account, recipient, _personalise(gate.get('text'), run.commenter_username),
                          [{'type': 'postback', 'title': (gate.get('button') or "I'm following")[:BUTTON_MAX],
                            'payload': f'{POSTBACK_PREFIX}{run.id}'}])
            run.stage = 'follow_gate'
        else:
            # Atomic claim: only one concurrent tap gets to send the link.
            claimed = DMFlowRun.objects.filter(pk=run.pk, link_sent_at__isnull=True).update(
                link_sent_at=timezone.now())
            if not claimed:
                run.refresh_from_db()
                return run
            try:
                _send_link(run, flow, recipient)
            except Exception:
                DMFlowRun.objects.filter(pk=run.pk).update(link_sent_at=None)
                run.link_sent_at = None
                raise
        run.error = ''
    except MetaCommentGraphError as exc:
        run.stage = 'failed'
        run.error = getattr(exc, 'message', str(exc))
    run.save()
    return run


def _handle_file_postback(account: SocialAccount, sender_id: str, payload: str) -> DMFlowRun | None:
    """They tapped 'Send me the file' in an instant DM: the chat is open now, so send the file."""
    try:
        run_id = int(payload[len(FILE_POSTBACK_PREFIX):])
    except ValueError:
        return None
    run = DMFlowRun.objects.filter(pk=run_id, account=account).select_related('rule', 'account').first()
    if not run:
        return None
    link = merged_flow(run.rule)['link_dm']
    run.recipient_id = sender_id or run.recipient_id
    if not run.clicked_at:
        run.clicked_at = timezone.now()
    if not (isinstance(link.get('file'), dict) and link['file'].get('path')):
        run.save()
        return run
    # Send the file once: repeat taps and webhook retries are ignored.
    claimed = DMFlowRun.objects.filter(pk=run.pk, file_sent_at__isnull=True).update(file_sent_at=timezone.now())
    if not claimed:
        run.save(update_fields=['recipient_id', 'clicked_at'])
        return run
    run.file_sent_at = timezone.now()
    try:
        _send_file(account, {'id': run.recipient_id}, link['file'])
        run.error = ''
    except MetaCommentGraphError as exc:
        run.error = getattr(exc, 'message', str(exc))
        run.file_sent_at = None  # let them tap again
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
    elif account.connection_source == 'meta_unified' and not account.linked_page_id:
        url = f'{graph_base(account)}/{account.external_id or account.account_id}/subscribed_apps'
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
