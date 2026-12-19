import logging

from django.db import IntegrityError, transaction

from apps.accounts.models import BrandVoiceSettings
from apps.accounts.scoping import unscoped
from apps.ai_assistant.gemini_service import (
    GeminiConfigError,
    GeminiRateLimitError,
    GeminiServiceError,
    classify_comment_sentiment,
    generate_comment_reply,
)
from apps.automation.engine import evaluate_automation_rules_for_comment
from apps.content.models import PostTarget
from .meta_comments_service import MetaCommentGraphError, fetch_comments_from_meta
from .models import AIReplySuggestion, Comment

logger = logging.getLogger(__name__)


def get_org_brand_voice_dict(org) -> dict:
    bvs = BrandVoiceSettings.objects.filter(organization=org).first()
    if bvs:
        return {
            'brand_prompt': bvs.brand_prompt or org.brand_voice or '',
            'tone': bvs.tone,
            'target_audience': bvs.target_audience,
            'cta_style': bvs.cta_style,
            'emoji_usage': bvs.emoji_usage,
            'banned_words': bvs.banned_words or [],
        }
    return {
        'brand_prompt': org.brand_voice if org else '',
        'tone': 'Brand Voice',
        'target_audience': '',
        'cta_style': '',
        'emoji_usage': 'moderate',
        'banned_words': [],
    }


def classify_sentiment_safely(comment_text: str) -> str:
    """Classify sentiment via Gemini without aborting webhook/poll ingestion if AI is unconfigured/throttled."""
    try:
        return classify_comment_sentiment(comment_text)
    except (GeminiConfigError, GeminiRateLimitError, GeminiServiceError) as exc:
        logger.warning('Gemini sentiment fallback to neutral for comment ingestion: %s', exc)
        return 'neutral'


def ingest_incoming_comment(account, event: dict, *, generate_pending_draft: bool = False) -> tuple[Comment, bool, list]:
    """
    Create or retrieve a `Comment` by `platform_comment_id`, tag sentiment via Gemini,
    evaluate AutomationRules (keyword reply/DM, spam/link shield, rate limits),
    and optionally generate a pending `AIReplySuggestion` for unread non-spam comments.
    Returns `(comment, created, automation_logs)`.
    """
    cid = str(event.get('platform_comment_id') or '').strip()
    if not cid:
        raise ValueError('platform_comment_id is required.')

    existing = Comment.objects.filter(social_account=account, platform_comment_id=cid).first()
    if existing:
        return existing, False, []
    # Guard against global unique constraint if another org already ingested this Meta comment ID
    global_existing = Comment._base_manager.filter(platform_comment_id=cid).first()
    if global_existing:
        return global_existing, False, []

    content_post = event.get('content_post')
    post_title = (event.get('post_title') or '').strip()
    post_ext_id = str(event.get('post_ext_id') or '').strip()
    if not content_post and post_ext_id:
        pt = (
            PostTarget.objects.filter(account=account, external_post_id=post_ext_id)
            .select_related('post')
            .first()
        )
        if pt and pt.post:
            content_post = pt.post
            if not post_title:
                post_title = pt.post.title
    if not post_title:
        post_title = f"{account.platform.title()} Post"

    text = str(event.get('content') or '').strip()
    sentiment = classify_sentiment_safely(text)
    is_hidden = bool(event.get('is_hidden', False))

    try:
        with transaction.atomic():
            comment = _create_comment_row(account, event, cid, content_post, post_ext_id, post_title, text, sentiment, is_hidden)
    except IntegrityError:
        # Webhook, poller and scheduled sync can ingest the same Meta comment at once:
        # the loser just returns the row the winner created.
        winner = Comment._base_manager.filter(platform_comment_id=cid).first()
        if winner:
            return winner, False, []
        raise

    # Workspace automation is system work: evaluate org-wide ("All channels") rules too,
    # even when the sync was triggered by a member with a restricted account scope.
    with unscoped():
        logs = evaluate_automation_rules_for_comment(comment)
    comment.refresh_from_db()
    return _after_ingest(account, comment, logs, generate_pending_draft)


def _create_comment_row(account, event, cid, content_post, post_ext_id, post_title, text, sentiment, is_hidden):
    return Comment.objects.create(
        organization=account.organization,
        social_account=account,
        content_post=content_post,
        platform_comment_id=cid,
        post_id=post_ext_id,
        post_title=post_title[:255],
        author_name=str(event.get('author_name') or event.get('author_username') or 'Social User')[:255],
        author_username=str(event.get('author_username') or event.get('author_name') or '')[:255],
        author_avatar=str(event.get('author_avatar') or '')[:500],
        content=text,
        sentiment=sentiment,
        status='hidden' if is_hidden else 'unread',
        is_hidden=is_hidden,
        external_created_at=event.get('external_created_at'),
    )


def _after_ingest(account, comment, logs, generate_pending_draft):
    if generate_pending_draft and comment.status == 'unread' and comment.sentiment != 'spam':
        try:
            bvs = get_org_brand_voice_dict(account.organization)
            suggested = generate_comment_reply(
                comment_text=comment.content,
                brand_voice=bvs.get('brand_prompt', ''),
                brand_voice_settings=bvs,
                post_title=comment.post_title,
                author_name=comment.author_name,
                sentiment=comment.sentiment,
            )
            AIReplySuggestion.objects.create(
                organization=account.organization,
                comment=comment,
                account=account,
                suggested_text=suggested,
                tone_used=bvs.get('tone', 'Brand Voice'),
                status='pending',
            )
        except (GeminiConfigError, GeminiRateLimitError, GeminiServiceError) as exc:
            logger.warning('Skipping auto-draft for comment %s: %s', comment.id, exc)

    return comment, True, logs


def sync_comments_for_account(account, *, generate_pending_draft: bool = False) -> dict:
    if not account or account.platform not in ('instagram', 'facebook') or account.status in ('expired', 'disconnected'):
        return {'account_id': account.id if account else None, 'new_comments': 0, 'automation_runs': 0, 'skipped': True}

    try:
        events = fetch_comments_from_meta(account)
    except MetaCommentGraphError as exc:
        return {
            'account_id': account.id,
            'new_comments': 0,
            'automation_runs': 0,
            'skipped': True,
            'error': exc.message,
        }

    new_count = 0
    auto_runs = 0
    for ev in events:
        _, created, logs = ingest_incoming_comment(
            account,
            ev,
            generate_pending_draft=generate_pending_draft,
        )
        if created:
            new_count += 1
        auto_runs += len(logs)

    return {
        'account_id': account.id,
        'username': account.username,
        'new_comments': new_count,
        'automation_runs': auto_runs,
    }

