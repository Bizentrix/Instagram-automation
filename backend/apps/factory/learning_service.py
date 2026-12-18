"""
Room 7 — Weekly Self-Learning Report & Lesson Memory:
- Compares published Reels/Posts (>=24h old) against the creator's OWN rolling average.
- Multipliers: Strong >= 1.5x, Average 0.8x-1.49x, Weak < 0.8x.
- Metric-to-Action map (PDF Page 8):
    * Low reach/3s -> Improve first 3-second hook (<12 words)
    * Low engagement/completion -> Trim slow middle, keep body 35-45s
    * Low saves -> Include numbered takeaways / repeatable checklist
    * Low shares -> Call out a clear persona + problem
- Promotes a lesson to ACTIVE (`is_active=True`) once >= 3 posts support it.
"""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from apps.analytics.best_time_service import compute_best_times_for_account
from apps.analytics.models import PostAnalytics, PostInsightSnapshot
from apps.content.models import PostTarget
from apps.social_accounts.models import SocialAccount

from .models import ContentLesson, WeeklyPerformanceSnapshot


def _collect_post_rows(org, account=None, days: int = 30) -> list[dict]:
    cutoff = timezone.now() - timedelta(days=days)
    age_cutoff = timezone.now() - timedelta(hours=24)

    qs = (
        PostInsightSnapshot.objects.filter(organization=org, post__status='published')
        .select_related('post', 'account', 'post_target')
        .order_by('-snapshot_at')
    )
    if account:
        qs = qs.filter(account=account)

    rows_by_post = {}
    for snap in qs:
        if snap.post_id in rows_by_post:
            continue
        pub_at = (
            (snap.post_target.published_at if snap.post_target else None)
            or snap.post.scheduled_at
            or snap.post.created_at
        )
        if pub_at and pub_at < cutoff:
            continue
        reach = max(int(snap.reach or 0), int(snap.impressions or 0))
        eng = float(snap.likes or 0) + float(snap.comments or 0) * 2.5 + float(snap.saves or 0) * 3.0 + float(snap.shares or 0) * 3.0
        rows_by_post[snap.post_id] = {
            'post_id': snap.post_id,
            'title': snap.post.title,
            'post_type': snap.post.post_type,
            'published_at': pub_at,
            'mature_24h': bool(pub_at and pub_at <= age_cutoff),
            'reach': reach,
            'likes': int(snap.likes or 0),
            'comments': int(snap.comments or 0),
            'saves': int(snap.saves or 0),
            'shares': int(snap.shares or 0),
            'engagement_score': round(eng, 1),
        }

    # Fallback to legacy PostAnalytics if PostInsightSnapshot has few entries
    legacy_qs = (
        PostAnalytics.objects.filter(organization=org)
        .select_related('post', 'account')
        .order_by('-snapshot_at')
    )
    if account:
        legacy_qs = legacy_qs.filter(account=account)
    for la in legacy_qs:
        if la.post_id in rows_by_post or not la.post:
            continue
        pub_at = la.post.scheduled_at or la.post.created_at
        if pub_at and pub_at < cutoff:
            continue
        reach = max(int(la.reach or 0), int(la.impressions or 0))
        eng = float(la.likes or 0) + float(la.comments or 0) * 2.5 + float(la.saves or 0) * 3.0 + float(la.shares or 0) * 3.0
        rows_by_post[la.post_id] = {
            'post_id': la.post_id,
            'title': la.post.title,
            'post_type': la.post.post_type,
            'published_at': pub_at,
            'mature_24h': bool(pub_at and pub_at <= age_cutoff),
            'reach': reach,
            'likes': int(la.likes or 0),
            'comments': int(la.comments or 0),
            'saves': int(la.saves or 0),
            'shares': int(la.shares or 0),
            'engagement_score': round(eng, 1),
        }

    return list(rows_by_post.values())


def _diagnose_post(row: dict, avg_reach: float, avg_saves: float, avg_shares: float, avg_eng: float) -> tuple[str, str]:
    """PDF Page 8 metric-to-action map."""
    if avg_reach > 0 and row['reach'] < avg_reach * 0.8:
        return 'hook_3s', 'Strengthen the first 3-second hook (<12 words) with sharper tension or a bold claim.'
    if avg_saves > 0 and row['saves'] < avg_saves * 0.7:
        return 'saves', 'Include concrete step-by-step takeaways so viewers bookmark/save the Reel.'
    if avg_shares > 0 and row['shares'] < avg_shares * 0.7:
        return 'shares', 'Name a specific audience role and pain point to trigger shares/DMs.'
    if avg_eng > 0 and row['engagement_score'] < avg_eng * 0.8:
        return 'watch_time', 'Trim slow middle sections — keep spoken body pacing tight around 35-45 seconds.'
    return 'general', 'Repeat this hook + pacing structure; it outperformed your baseline.'


def run_weekly_learning_loop(org, account=None, *, persist: bool = True) -> dict:
    rows = _collect_post_rows(org, account=account, days=45)
    mature = [r for r in rows if r['mature_24h']] or rows

    if not mature:
        return {
            'reels_analyzed': 0,
            'baseline_avg_reach': 0.0,
            'baseline_avg_engagement': 0.0,
            'best_time_recommendation': None,
            'posts': [],
            'diagnostic_summary': [],
            'promoted_lesson': None,
            'message': 'Publish at least 1 post/Reel and sync insights to generate your personal baseline.',
        }

    n = len(mature)
    avg_reach = sum(r['reach'] for r in mature) / n
    avg_eng = sum(r['engagement_score'] for r in mature) / n
    avg_saves = sum(r['saves'] for r in mature) / n
    avg_shares = sum(r['shares'] for r in mature) / n

    focus_buckets: dict[str, dict] = {}
    scored_posts = []
    for r in rows:
        basis = avg_reach if avg_reach > 0 else max(avg_eng, 1.0)
        val = r['reach'] if avg_reach > 0 else r['engagement_score']
        mult = round(val / max(basis, 1.0), 2)
        verdict = 'Strong' if mult >= 1.5 else ('Needs Work' if mult < 0.8 else 'Baseline')
        focus, action = _diagnose_post(r, avg_reach, avg_saves, avg_shares, avg_eng)
        scored_posts.append({
            **r,
            'published_at': r['published_at'].isoformat() if r['published_at'] else None,
            'multiplier': mult,
            'verdict': verdict,
            'metric_focus': focus,
            'action_tip': action,
        })
        if verdict != 'Strong' or focus == 'general':
            b = focus_buckets.setdefault(focus, {'count': 0, 'mults': [], 'post_ids': [], 'tip': action})
            b['count'] += 1
            b['mults'].append(mult)
            b['post_ids'].append(r['post_id'])

    scored_posts.sort(key=lambda x: x['multiplier'], reverse=True)

    # Identify top candidate lesson; promote automatically if >= 3 supporting posts
    strong_posts = [p for p in scored_posts if p['verdict'] == 'Strong']
    top_lesson_text = ''
    promoted_lesson = None
    best_focus = None
    if len(strong_posts) >= 3:
        best_focus = ('general', {
            'count': len(strong_posts),
            'mults': [p['multiplier'] for p in strong_posts],
            'post_ids': [p['post_id'] for p in strong_posts],
            'tip': (
                f"What worked across {len(strong_posts)} Strong posts ({round(sum(p['multiplier'] for p in strong_posts) / len(strong_posts), 1)}x avg): "
                "Keep <12-word tension hooks, visual cuts every beat, and concrete takeaways."
            ),
        })
    elif focus_buckets:
        best_focus = max(focus_buckets.items(), key=lambda kv: kv[1]['count'])

    if best_focus and persist:
        focus_key, b = best_focus
        avg_m = round(sum(b['mults']) / max(1, len(b['mults'])), 2)
        top_lesson_text = b['tip']
        lesson, created = ContentLesson.objects.get_or_create(
            organization=org,
            metric_focus=focus_key,
            source='weekly_loop',
            defaults={
                'lesson_text': top_lesson_text,
                'evidence_count': b['count'],
                'multiplier_avg': avg_m,
                'supporting_post_ids': b['post_ids'],
                'is_active': b['count'] >= 3,
            },
        )
        if not created:
            lesson.lesson_text = top_lesson_text
            lesson.evidence_count = max(lesson.evidence_count, b['count'])
            lesson.multiplier_avg = avg_m
            lesson.supporting_post_ids = b['post_ids']
            if lesson.evidence_count >= 3:
                lesson.is_active = True
            lesson.save()
        promoted_lesson = {
            'id': lesson.id,
            'lesson_text': lesson.lesson_text,
            'metric_focus': lesson.metric_focus,
            'evidence_count': lesson.evidence_count,
            'is_active': lesson.is_active,
            'threshold_met': lesson.evidence_count >= 3,
        }

    # Best-time slot info
    best_slot = None
    target_acc = account or SocialAccount.objects.filter(organization=org, is_active=True).exclude(status='disconnected').order_by('-followers_count').first()
    if target_acc:
        bt = compute_best_times_for_account(target_acc, include_platform_summary=False)
        top = (bt.get('top_slots') or [None])[0]
        if top:
            best_slot = {
                'account': target_acc.username,
                'weekday': top.get('weekday_name'),
                'time': top.get('time_label'),
                'uplift_pct': bt.get('uplift_pct'),
            }

    payload = {
        'reels_analyzed': n,
        'baseline_avg_reach': round(avg_reach, 1),
        'baseline_avg_engagement': round(avg_eng, 1),
        'best_time_recommendation': best_slot,
        'posts': scored_posts[:25],
        'promoted_lesson': promoted_lesson,
        'top_lesson': top_lesson_text,
    }

    if persist:
        today = timezone.localdate()
        WeeklyPerformanceSnapshot.objects.create(
            organization=org,
            account=account,
            period_start=today - timedelta(days=7),
            period_end=today,
            baseline_avg_reach=round(avg_reach, 1),
            baseline_avg_engagement=round(avg_eng, 1),
            reels_analyzed=n,
            report_payload=payload,
            top_lesson=top_lesson_text,
        )

    return payload
