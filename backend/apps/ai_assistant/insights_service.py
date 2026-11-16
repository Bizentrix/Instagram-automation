from datetime import datetime

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from apps.analytics.analytics_service import build_analytics_payload, resolve_date_window
from apps.analytics.best_time_service import compute_best_times_for_account
from apps.comments.models import Comment
from apps.social_accounts.models import SocialAccount
from .gemini_service import generate_analytics_insights
from .models import AIConversation, AIInsight


def resolve_scoped_account(org, raw_account):
    """Validate optional `account` param inside `org`. Returns SocialAccount or None ('all')."""
    if raw_account in (None, '', 'all', 'ALL'):
        return None
    try:
        acc_id = int(raw_account)
    except (TypeError, ValueError):
        raise ValueError('Invalid account identifier.')
    account = (
        SocialAccount.objects.filter(pk=acc_id, organization=org)
        .exclude(status='disconnected')
        .first()
    )
    if not account:
        raise LookupError('Social account not found for this organization.')
    return account


def _user_timezone(org, account):
    """The time zone the user schedules in (saved with their posts), so the AI's
    'best time' matches the peak time shown when scheduling."""
    try:
        from apps.content.models import Post
        tz = (Post.objects.filter(organization=org).exclude(timezone__in=('', 'UTC'))
              .order_by('-id').values_list('timezone', flat=True).first())
        if tz:
            return tz
    except Exception:  # noqa: BLE001
        pass
    return getattr(account, 'timezone', None) or 'UTC'


def _extract_best_time_context(org, account_obj=None):
    target_account = account_obj
    if target_account is None:
        target_account = (
            SocialAccount.objects.filter(organization=org, is_active=True)
            .exclude(status='disconnected')
            .order_by('-followers_count', 'id')
            .first()
        )
    if not target_account:
        return []
    info = compute_best_times_for_account(
        target_account, tz_name=_user_timezone(org, target_account), include_platform_summary=False,
    )
    slots = info.get('top_slots') or []
    return [
        {
            'weekday': s.get('weekday_name'),
            'time_label': s.get('time_label'),
            'score': s.get('score'),
            'account': target_account.username,
        }
        for s in slots[:3]
    ]


def build_aggregated_analytics_context(org, *, account_obj=None, range_key='30d', start_str=None, end_str=None):
    """Aggregate PostgreSQL analytics snapshots, comments, and best times for Gemini analysis."""
    start_d, end_d, _, _, range_label = resolve_date_window(range_key, start_str, end_str)
    payload = build_analytics_payload(
        org,
        range_key=range_key,
        start_str=start_str,
        end_str=end_str,
        account_id=account_obj.id if account_obj else None,
    )

    start_dt = timezone.make_aware(datetime.combine(start_d, datetime.min.time()))
    end_dt = timezone.make_aware(datetime.combine(end_d, datetime.max.time()))

    comment_qs = Comment.objects.filter(
        organization=org,
        created_at__gte=start_dt,
        created_at__lte=end_dt,
    )
    if account_obj is not None:
        comment_qs = comment_qs.filter(social_account=account_obj)

    sentiment_counts = {
        row['sentiment']: row['total']
        for row in comment_qs.values('sentiment').annotate(total=Count('id'))
    }
    unread_comments = comment_qs.filter(status='unread').count()

    best_slots = _extract_best_time_context(org, account_obj=account_obj)
    top_posts_trimmed = [
        {
            'title': p.get('title'),
            'account_handle': p.get('account_handle'),
            'platform': p.get('platform'),
            'post_type': p.get('post_type'),
            'likes': p.get('likes'),
            'comments': p.get('comments'),
            'reach': p.get('reach'),
            'impressions': p.get('impressions'),
            'saves': p.get('saves'),
            'shares': p.get('shares'),
            'engagement_rate': p.get('engagement_rate'),
        }
        for p in (payload.get('top_posts') or [])[:5]
    ]

    account_handle = (
        f"@{account_obj.username.lstrip('@')}"
        if account_obj and account_obj.username
        else (account_obj.display_name if account_obj else 'All Connected Channels')
    )

    analytics_context = {
        'scope': {
            'account_id': account_obj.id if account_obj else None,
            'account_handle': account_handle,
            'platform': account_obj.platform if account_obj else 'all',
            'connected_accounts_count': payload.get('connected_accounts_count', 0),
            'range_label': range_label,
            'start_date': start_d.isoformat(),
            'end_date': end_d.isoformat(),
        },
        'summary_cards': payload.get('summary_cards') or [],
        'post_totals': payload.get('post_totals') or {},
        'format_breakdown': payload.get('format_breakdown') or [],
        'top_posts': top_posts_trimmed,
        'account_kpis': payload.get('kpis') or {},
        'demographics': {
            'age_gender': (payload.get('demographics_data') or [])[:4],
            'top_cities': (payload.get('top_cities') or [])[:3],
        },
        'best_time_slots': best_slots,
        'comments_summary': {
            'total': sum(sentiment_counts.values()),
            'unread': unread_comments,
            'by_sentiment': sentiment_counts,
        },
    }

    post_totals = payload.get('post_totals') or {}
    kpis = payload.get('kpis') or {}
    analytics_snapshot = {
        'posts_analyzed': int(post_totals.get('post_count') or 0),
        'connected_accounts_count': int(payload.get('connected_accounts_count') or 0),
        'impressions': int(post_totals.get('impressions') or 0),
        'reach': int(post_totals.get('reach') or 0),
        'engagement_rate': float(post_totals.get('engagement_rate') or 0.0),
        'combined_followers': int(kpis.get('combined_followers') or 0),
        'comments_total': sum(sentiment_counts.values()),
        'top_best_slot': (
            f"{best_slots[0]['weekday']} {best_slots[0]['time_label']}"
            if best_slots
            else ''
        ),
    }

    return start_d, end_d, range_label, analytics_context, analytics_snapshot


def serialize_ai_insight(
    insight: AIInsight,
    *,
    range_key: str = '30d',
    range_label: str = '',
    cached: bool = False,
    analytics_snapshot: dict | None = None,
) -> dict:
    acc = insight.account
    account_handle = (
        f"@{acc.username.lstrip('@')}"
        if acc and acc.username
        else (acc.display_name if acc else 'All Connected Channels')
    )
    bottlenecks = insight.bottlenecks or []
    return {
        'id': insight.id,
        'status': 'Active',
        'has_cached': True,
        'cached': cached,
        'account_id': insight.account_id,
        'account_handle': account_handle,
        'platform': acc.platform if acc else 'all',
        'range': range_key,
        'range_label': range_label or f"{insight.date_range_start.isoformat()} to {insight.date_range_end.isoformat()}",
        'date_range_start': insight.date_range_start.isoformat(),
        'date_range_end': insight.date_range_end.isoformat(),
        'posts_analyzed': insight.posts_analyzed,
        'model_used': insight.model_used,
        'generated_at': insight.updated_at.isoformat() if insight.updated_at else '',
        'positive_momentum': insight.positive_momentum or [],
        'bottlenecks': bottlenecks,
        'needs_improvement': bottlenecks,
        'recommendations': insight.recommendations or [],
        'content_ideas': insight.content_ideas or [],
        'analytics_snapshot': analytics_snapshot or {},
    }


def get_cached_ai_insight(org, account_obj, start_d, end_d):
    return (
        AIInsight.objects.filter(
            organization=org,
            account=account_obj,
            date_range_start=start_d,
            date_range_end=end_d,
        )
        .select_related('account')
        .order_by('-updated_at', '-id')
        .first()
    )


def get_or_generate_ai_insights(
    org,
    user,
    *,
    account_obj=None,
    range_key='30d',
    start_str=None,
    end_str=None,
    force_refresh=False,
    brand_voice_settings=None,
):
    """
    Return cached AIInsight by `(organization, account, date_range_start, date_range_end)`
    when available and `force_refresh` is False; otherwise send aggregated analytics
    to Gemini, save into AIInsight, and return structured JSON.
    """
    start_d, end_d, range_label, analytics_context, analytics_snapshot = build_aggregated_analytics_context(
        org,
        account_obj=account_obj,
        range_key=range_key,
        start_str=start_str,
        end_str=end_str,
    )

    if not force_refresh:
        cached_row = get_cached_ai_insight(org, account_obj, start_d, end_d)
        if cached_row is not None:
            return serialize_ai_insight(
                cached_row,
                range_key=range_key,
                range_label=range_label,
                cached=True,
                analytics_snapshot=analytics_snapshot,
            )

    generated = generate_analytics_insights(
        analytics_context,
        brand_voice_settings=brand_voice_settings,
    )

    posts_count = analytics_snapshot.get('posts_analyzed', 0)

    with transaction.atomic():
        insight = get_cached_ai_insight(org, account_obj, start_d, end_d)
        if insight is None:
            insight = AIInsight.objects.create(
                organization=org,
                account=account_obj,
                date_range_start=start_d,
                date_range_end=end_d,
                positive_momentum=generated['positive_momentum'],
                bottlenecks=generated['bottlenecks'],
                recommendations=generated['recommendations'],
                content_ideas=generated['content_ideas'],
                posts_analyzed=posts_count,
                model_used=generated.get('model_used', 'gemini-2.5-flash'),
            )
        else:
            insight.positive_momentum = generated['positive_momentum']
            insight.bottlenecks = generated['bottlenecks']
            insight.recommendations = generated['recommendations']
            insight.content_ideas = generated['content_ideas']
            insight.posts_analyzed = posts_count
            insight.model_used = generated.get('model_used', 'gemini-2.5-flash')
            insight.save()

        AIConversation.objects.create(
            organization=org,
            user=user,
            prompt=f"[AI Insights | {analytics_context['scope']['account_handle']} | {start_d}..{end_d}]",
            response=(generated['recommendations'][0]['title'] if generated['recommendations'] else 'Insights generated'),
            model_used=insight.model_used,
        )

    return serialize_ai_insight(
        insight,
        range_key=range_key,
        range_label=range_label,
        cached=False,
        analytics_snapshot=analytics_snapshot,
    )

