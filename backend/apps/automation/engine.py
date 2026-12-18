import re
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.accounts.models import BrandVoiceSettings
from apps.ai_assistant.gemini_service import (
    GeminiConfigError,
    GeminiRateLimitError,
    GeminiServiceError,
    generate_comment_reply,
)
from apps.comments.meta_comments_service import (
    MetaCommentGraphError,
    delete_comment_on_meta,
    hide_comment_on_meta,
    post_comment_reply_on_meta,
    send_private_dm_on_meta,
)
from apps.comments.models import AIReplySuggestion, Comment, CommentReply
from apps.notifications.models import Notification
from apps.social_accounts.models import SocialAccount
from .models import AutomationLog, AutomationRule

URL_SPAM_RE = re.compile(r'(https?://|www\.|t\.me/|wa\.me/|bit\.ly/|tinyurl\.com)', re.IGNORECASE)


def extract_rule_keywords(rule: AutomationRule) -> list[str]:
    """Normalize structured keywords + legacy comma/quote-separated trigger_keyword strings."""
    raw = []
    if isinstance(rule.keywords, list):
        raw.extend(rule.keywords)
    if rule.trigger_keyword:
        cleaned = rule.trigger_keyword
        for prefix in ('Comment contains:', 'Comment contains', 'contains:'):
            if cleaned.lower().startswith(prefix.lower()):
                cleaned = cleaned[len(prefix):]
        for token in re.split(r'[,\n]+', cleaned):
            token = token.strip().strip('"\' ')
            if token:
                raw.append(token)
    deduped = []
    seen = set()
    for item in raw:
        val = str(item or '').strip().lower()
        if val and val not in seen:
            seen.add(val)
            deduped.append(val)
    return deduped


def check_account_rate_limit(rule: AutomationRule, account: SocialAccount) -> tuple[bool, str]:
    """
    Enforce BOTH rule-level `rate_limit_per_hour` per account AND global
    per-account anti-spam cap (`AUTOMATION_ACCOUNT_MAX_ACTIONS_PER_HOUR`).
    Returns `(is_limited, reason)`.
    """
    window_start = timezone.now() - timedelta(hours=1)
    rule_limit = max(1, int(rule.rate_limit_per_hour or 20))

    rule_runs = AutomationLog.objects.filter(
        account=account,
        automation_rule=rule,
        status='success',
        executed_at__gte=window_start,
    ).count()
    if rule_runs >= rule_limit:
        return True, f'Rule hourly limit reached ({rule_runs}/{rule_limit} in the last hour) for @{account.username}.'

    global_cap = max(1, int(getattr(settings, 'AUTOMATION_ACCOUNT_MAX_ACTIONS_PER_HOUR', 50)))
    total_account_runs = AutomationLog.objects.filter(
        account=account,
        status='success',
        executed_at__gte=window_start,
    ).count()
    if total_account_runs >= global_cap:
        return True, f'Account anti-spam ceiling reached ({total_account_runs}/{global_cap}/hr) for @{account.username}.'

    return False, ''


def rule_matches_comment(rule: AutomationRule, comment: Comment) -> bool:
    if not rule.is_active or rule.status != 'active':
        return False
    if rule.account_id and rule.account_id != comment.social_account_id:
        return False

    text_lower = (comment.content or '').lower()
    keywords = extract_rule_keywords(rule)
    trig = (rule.trigger_type or 'keyword_match').lower()
    act = (rule.action_type or '').lower()

    if act == 'dm_flow':
        from .dm_flow import merged_flow
        from .models import DMFlowRun
        if comment.sentiment == 'spam' or not keywords:
            return False
        # Never DM people for comments made before this automation existed, and respect
        # Meta's limit: a private reply is only allowed within 7 days of the comment.
        when = comment.external_created_at or comment.created_at
        if when:
            from datetime import timedelta
            from django.utils import timezone as dj_tz
            started = rule.created_at - timedelta(minutes=2) if rule.created_at else None
            if (started and when < started) or when < dj_tz.now() - timedelta(days=7):
                return False
        posts =[str(p) for p in (rule.post_ids or []) if str(p).strip()]
        if posts and str(comment.post_id or '') not in posts:
            return False
        flow = merged_flow(rule)
        words = re.findall(r"[\w#@']+", text_lower)
        if flow.get('match') == 'exact':
            hit = text_lower.strip(' .!?') in keywords
        else:
            hit = any((kw in words) if ' ' not in kw else (kw in text_lower) for kw in keywords)
        if not hit:
            return False
        if flow.get('once_per_user', True):
            who = (comment.author_username or comment.author_name or '').strip()
            generic_names = {'instagram_user', 'instagram user', 'facebook user', 'social user'}
            if who and who.lower() not in generic_names and DMFlowRun.objects.filter(
                rule=rule, commenter_username=who, post_id=comment.post_id or '', is_test=False,
            ).exclude(stage='failed').exists():
                return False
        return True

    if trig == 'spam_link_shield' or act in ('hide_comment', 'delete_comment'):
        if comment.sentiment == 'spam' or URL_SPAM_RE.search(text_lower):
            return True
        return any(kw in text_lower for kw in keywords)

    if trig == 'negative_sentiment':
        if comment.sentiment in ('negative', 'spam'):
            return True
        return any(kw in text_lower for kw in keywords) if keywords else False

    if trig == 'ai_auto_reply':
        if comment.sentiment == 'spam':
            return False
        if keywords:
            return any(kw in text_lower for kw in keywords)
        return bool(rule.auto_reply_enabled)

    # Default keyword_match rule
    if not keywords:
        return bool(rule.auto_reply_enabled and comment.sentiment != 'spam')
    return any(kw in text_lower for kw in keywords)


def _format_rule_text(template: str, comment: Comment) -> str:
    handle = f'@{comment.author_username.lstrip("@")}' if comment.author_username else comment.author_name
    text = (template or '').strip()
    return text.replace('{author}', handle).replace('{username}', handle)


def _get_org_brand_voice(org) -> dict:
    bvs = BrandVoiceSettings.objects.filter(organization=org).first()
    if bvs:
        return {
            'brand_prompt': bvs.brand_prompt or org.brand_voice or '',
            'tone': bvs.tone,
            'cta_style': bvs.cta_style,
            'emoji_usage': bvs.emoji_usage,
            'banned_words': bvs.banned_words or [],
        }
    return {'brand_prompt': org.brand_voice if org else '', 'tone': 'Brand Voice'}


def execute_rule_on_comment(rule: AutomationRule, comment: Comment) -> AutomationLog | None:
    """
    Execute a matching AutomationRule against `comment` with idempotency,
    per-account rate limiting, Meta Graph calls, and AutomationLog audit trail.
    """
    account = comment.social_account
    if AutomationLog.objects.filter(automation_rule=rule, comment=comment, status='success').exists():
        return None

    exec_lock_key = f'ss_auto_exec:{rule.pk}:{comment.pk}'
    if not cache.add(exec_lock_key, '1', 90):
        return None

    try:
        return _execute_rule_locked(rule, comment, account)
    finally:
        cache.delete(exec_lock_key)


def _execute_rule_locked(rule: AutomationRule, comment: Comment, account) -> AutomationLog | None:
    if AutomationLog.objects.filter(automation_rule=rule, comment=comment, status='success').exists():
        return None

    is_limited, limit_reason = check_account_rate_limit(rule, account)
    if is_limited:
        return AutomationLog.objects.create(
            organization=comment.organization,
            automation_rule=rule,
            account=account,
            comment=comment,
            action_taken='rate_limit_blocked',
            status='rate_limited',
            details=limit_reason,
        )

    act = (rule.action_type or 'auto_reply_dm').lower()
    details_parts = []
    try:
        if act == 'hide_comment':
            hide_comment_on_meta(account, comment.platform_comment_id)
            comment.is_hidden = True
            comment.status = 'hidden'
            comment.save(update_fields=['is_hidden', 'status', 'updated_at'])
            details_parts.append('Hidden comment via Meta Graph API')

        elif act == 'delete_comment':
            delete_comment_on_meta(account, comment.platform_comment_id)
            comment.is_hidden = True
            comment.status = 'deleted'
            comment.save(update_fields=['is_hidden', 'status', 'updated_at'])
            details_parts.append('Deleted comment via Meta Graph API')

        elif act == 'dm_flow':
            from .dm_flow import start_flow
            run = start_flow(rule, comment)
            details_parts.append(f'Comment-to-DM flow: {run.get_stage_display()} for @{run.commenter_username}')

        elif act == 'auto_dm':
            dm_text = _format_rule_text(rule.action_payload, comment)
            if not dm_text:
                raise ValueError('AutomationRule action_payload is empty for auto_dm.')
            dm_id = send_private_dm_on_meta(account, comment.platform_comment_id, dm_text)
            comment.is_read = True
            comment.save(update_fields=['is_read', 'status', 'updated_at'])
            details_parts.append(f'Sent private DM ({dm_id or "ok"}) via Meta Graph API')

        elif act == 'auto_reply_dm':
            dm_text = _format_rule_text(rule.action_payload, comment)
            if not dm_text:
                raise ValueError('AutomationRule action_payload is empty for auto_reply_dm.')
            dm_sent_key = f'ss_auto_dm_sent:{rule.pk}:{comment.pk}'
            dm_id = cache.get(dm_sent_key) or ''
            if not dm_id:
                dm_id = send_private_dm_on_meta(account, comment.platform_comment_id, dm_text) or 'sent'
                cache.set(dm_sent_key, dm_id, 7 * 86400)
            public_note = f'Sent you a DM with the details, @{comment.author_username or comment.author_name}!'
            reply_id = post_comment_reply_on_meta(account, comment.platform_comment_id, public_note)
            CommentReply.objects.create(
                organization=comment.organization,
                comment=comment,
                reply_text=public_note,
                external_reply_id=reply_id,
                is_ai_generated=False,
                is_approved=True,
            )
            comment.is_read = True
            comment.status = 'replied'
            comment.save(update_fields=['is_read', 'status', 'updated_at'])
            details_parts.append(f'Sent DM ({dm_id or "ok"}) and public reply ({reply_id or "ok"})')

        elif act == 'ai_auto_reply' or (rule.auto_reply_enabled and act == 'auto_reply' and not (rule.action_payload or '').strip()):
            bvs_dict = _get_org_brand_voice(comment.organization)
            ai_text = generate_comment_reply(
                comment_text=comment.content,
                brand_voice=bvs_dict.get('brand_prompt', ''),
                brand_voice_settings=bvs_dict,
                post_title=comment.post_title,
                author_name=comment.author_name,
                sentiment=comment.sentiment,
            )
            reply_id = post_comment_reply_on_meta(account, comment.platform_comment_id, ai_text)
            CommentReply.objects.create(
                organization=comment.organization,
                comment=comment,
                reply_text=ai_text,
                external_reply_id=reply_id,
                is_ai_generated=True,
                is_approved=True,
            )
            AIReplySuggestion.objects.create(
                organization=comment.organization,
                comment=comment,
                account=account,
                suggested_text=ai_text,
                tone_used=bvs_dict.get('tone', 'Brand Voice'),
                status='sent',
                sent_at=timezone.now(),
            )
            comment.is_read = True
            comment.status = 'replied'
            comment.save(update_fields=['is_read', 'status', 'updated_at'])
            details_parts.append(f'Auto-replied via Gemini AI ({reply_id or "ok"})')

        elif act == 'flag_review':
            from .cleanup import _notify_admins
            _notify_admins(
                comment.organization,
                f'Escalated comment from @{comment.author_username or comment.author_name}',
                (comment.content or '')[:240],
                account=account,
                action_link='/comments-inbox',
            )
            details_parts.append('Created escalation Notification for moderator review')

        else:
            # auto_reply (explicit template)
            reply_text = _format_rule_text(rule.action_payload, comment)
            if not reply_text and rule.auto_reply_enabled:
                bvs_dict = _get_org_brand_voice(comment.organization)
                reply_text = generate_comment_reply(
                    comment_text=comment.content,
                    brand_voice=bvs_dict.get('brand_prompt', ''),
                    brand_voice_settings=bvs_dict,
                    post_title=comment.post_title,
                    author_name=comment.author_name,
                    sentiment=comment.sentiment,
                )
            if not reply_text:
                raise ValueError('AutomationRule action_payload is empty for auto_reply.')
            reply_id = post_comment_reply_on_meta(account, comment.platform_comment_id, reply_text)
            CommentReply.objects.create(
                organization=comment.organization,
                comment=comment,
                reply_text=reply_text,
                external_reply_id=reply_id,
                is_ai_generated=bool(rule.auto_reply_enabled),
                is_approved=True,
            )
            comment.is_read = True
            comment.status = 'replied'
            comment.save(update_fields=['is_read', 'status', 'updated_at'])
            details_parts.append(f'Replied publicly ({reply_id or "ok"}) via Meta Graph API')

        with transaction.atomic():
            AutomationRule.objects.filter(pk=rule.pk).update(execution_count=F('execution_count') + 1)
            log = AutomationLog.objects.create(
                organization=comment.organization,
                automation_rule=rule,
                account=account,
                comment=comment,
                action_taken=act,
                status='success',
                details='; '.join(details_parts),
            )
        return log

    except (MetaCommentGraphError, GeminiConfigError, GeminiRateLimitError, GeminiServiceError, ValueError) as exc:
        return AutomationLog.objects.create(
            organization=comment.organization,
            automation_rule=rule,
            account=account,
            comment=comment,
            action_taken=act,
            status='failed',
            details=str(exc),
        )


def evaluate_automation_rules_for_comment(comment: Comment) -> list[AutomationLog]:
    """
    Evaluate active AutomationRules matching `comment` in deterministic priority order:
    moderation shields (`hide_comment`/`delete_comment`) run before reply/DM actions.
    """
    rules = list(
        AutomationRule.objects.filter(
            organization=comment.organization,
            is_active=True,
            status='active',
        )
        .filter(Q(account=comment.social_account) | Q(account__isnull=True))
        .order_by('id')
    )

    moderation_rules = [
        r for r in rules
        if (r.trigger_type or '').lower() == 'spam_link_shield'
        or (r.action_type or '').lower() in ('hide_comment', 'delete_comment')
    ]
    engagement_rules = [r for r in rules if r not in moderation_rules]

    logs = []
    for rule in moderation_rules + engagement_rules:
        comment.refresh_from_db()
        if comment.status in ('hidden', 'deleted'):
            break
        if rule_matches_comment(rule, comment):
            log = execute_rule_on_comment(rule, comment)
            if log:
                logs.append(log)
                if log.status == 'success' and rule in moderation_rules:
                    break
    return logs

