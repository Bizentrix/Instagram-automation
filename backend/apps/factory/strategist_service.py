"""
Claude Autonomous Page Growth & Viral Content Strategist (Plan + Draft + Approvals Queue Only).

Reads the workspace's live SocialAccount reach/followers, AccountInsightSnapshot trends,
top/recent Post metrics, AudienceActivity best posting windows, Comment sentiment,
BrandVoiceSettings, and active ContentLesson rules, then asks Anthropic Claude (pooled
workspace keys) -> Google Gemini -> local data strategist to propose an actionable
weekly growth plan + draftable Reel concepts. Never auto-publishes.
"""
from __future__ import annotations

import json
import logging

from django.db.models import Sum

from apps.accounts.models import BrandVoiceSettings
from apps.analytics.analytics_service import build_analytics_payload
from apps.analytics.best_time_service import compute_best_times_for_account
from apps.comments.models import Comment
from apps.content.models import Post
from apps.social_accounts.models import SocialAccount
from .models import ContentLesson, ContentPipelineItem, TrendTopic
from .provider_pool import get_provider_candidates, gemini_candidates, gemini_client_for, is_quota_or_auth_error, mark_credential_issue, record_credential_usage
from .reel_generator import CLAUDE_STORYBOARD_MODELS, _extract_json_block

logger = logging.getLogger(__name__)


def collect_page_growth_context(org, account_id: int | None = None) -> dict:
    """Gather real account metrics, best-time windows, top posts, comments, and learned lessons."""
    acc_qs = (
        SocialAccount.objects.filter(organization=org, is_active=True)
        .exclude(status='disconnected')
        .order_by('-followers_count', 'id')
    )
    target_acc = acc_qs.filter(pk=account_id).first() if account_id else acc_qs.first()
    accounts_summary = [
        {
            'id': a.id,
            'platform': a.platform,
            'username': a.username,
            'followers_count': int(a.followers_count or 0),
        }
        for a in acc_qs[:8]
    ]

    analytics = build_analytics_payload(
        org,
        range_key='30d',
        account_id=target_acc.id if target_acc else None,
    )

    best_slots = []
    if target_acc:
        try:
            bt = compute_best_times_for_account(target_acc, include_platform_summary=False)
            best_slots = [
                {
                    'weekday': s.get('weekday_name'),
                    'time': s.get('time_label'),
                    'score': s.get('score'),
                }
                for s in (bt.get('top_slots') or [])[:3]
            ]
        except Exception:
            best_slots = []

    recent_posts = list(
        Post.objects.filter(organization=org)
        .order_by('-created_at')[:8]
        .values('id', 'title', 'post_type', 'status', 'created_at')
    )
    for p in recent_posts:
        if p.get('created_at'):
            p['created_at'] = p['created_at'].isoformat()[:10]

    lessons = list(
        ContentLesson.objects.filter(organization=org, is_active=True)
        .order_by('-evidence_count', '-created_at')[:6]
        .values_list('lesson_text', flat=True)
    )
    trends = list(
        TrendTopic.objects.filter(organization=org, status='new')
        .order_by('-score')[:6]
        .values('title', 'category', 'score', 'source_url')
    )
    bvs = BrandVoiceSettings.objects.filter(organization=org).first()

    from .ai_tools_service import fetch_youtube_viral_trends
    yt_trends = fetch_youtube_viral_trends(org, query='', max_results=5) if org else []
    trends = trends or yt_trends

    return {
        'target_account': {
            'id': target_acc.id,
            'platform': target_acc.platform,
            'username': target_acc.username,
            'followers_count': int(target_acc.followers_count or 0),
        } if target_acc else None,
        'all_accounts': accounts_summary,
        'kpis_30d': analytics.get('kpis') or {},
        'top_posts': (analytics.get('top_posts') or [])[:5],
        'format_breakdown': analytics.get('format_breakdown') or [],
        'best_posting_slots': best_slots,
        'recent_posts': recent_posts,
        'unread_comments': Comment.objects.filter(organization=org, status='unread').count(),
        'brand_voice': {
            'tone': getattr(bvs, 'tone', '') or 'High-retention creator storytelling & tech',
            'audience': getattr(bvs, 'target_audience', '') or 'Founders, developers, creators & tech enthusiasts',
            'cta_style': getattr(bvs, 'cta_style', '') or 'Save + Share + Comment keyword for DM resource',
        },
        'learned_lessons': lessons,
        'trending_topics': trends,
    }


def _fallback_strategy(ctx: dict) -> dict:
    """Data-backed baseline growth plan used cleanly when Claude/Gemini API keys are absent or cooling down."""
    target = ctx.get('target_account') or {}
    handle = f"@{str(target.get('username') or 'levelupwithharsha').lstrip('@')}"
    slots = ctx.get('best_posting_slots') or []
    best_win = (
        f"{slots[0]['weekday']} at {slots[0]['time']}"
        if slots
        else "Weekdays 7:30 PM – 9:00 PM local time & Sunday 11:00 AM"
    )
    kpis = ctx.get('kpis_30d') or {}
    total_reach = int(kpis.get('total_reach') or kpis.get('reach') or 0)
    followers = int(target.get('followers_count') or 0)
    trend_titles = [t.get('title') for t in (ctx.get('trending_topics') or []) if t.get('title')]
    primary_topic = trend_titles[0] if trend_titles else f"3 AI Automation Workflows Saving Creators 10 Hours a Week"

    return {
        'engine_used': 'local_strategist',
        'account_id': target.get('id'),
        'account_handle': handle,
        'growth_score': 74 if total_reach > 0 else 65,
        'diagnosis': (
            f"Audited {handle} ({followers:,} followers, {total_reach:,} 30d reach). "
            "Short 30–50s Reels with visual pattern-interrupt hooks in the first 1.5s, save-worthy breakdowns, "
            "and comment-keyword Auto-DM triggers drive the highest organic distribution."
        ),
        'best_posting_window': f"{best_win} (aligns with peak follower online activity).",
        'tactical_decisions': [
            'Lead every Reel with a 6–8 word curiosity gap on screen in the first 1.5 seconds (zero slow intros).',
            'Alternate Dark Tech UI After Effects explainers (high saves) with Google Veo/Pixar story hooks (high shares).',
            'Enable Comment-to-DM keyword CTAs ("Comment STACK to get the tools") to boost comment velocity + reach.',
            'Route every draft into Approvals Queue — human OK required before dispatch.',
        ],
        'weekly_plan': [
            {
                'day': 'Day 1 (Mon/Tue)',
                'title': primary_topic[:90],
                'format': 'Reel (9:16 · 45s)',
                'style': 'dark_ui_avatar',
                'hook': f"Stop doing this manually — here is the faster way around {primary_topic[:36]}.",
                'topic_prompt': f"{primary_topic}: crisp 45s After Effects UI breakdown showing real workflow steps, time saved, and practical stack.",
                'caption': f"Most creators miss this simple shift around {primary_topic[:55]}.\n\nSave this breakdown and comment STACK if you want the exact setup.\n\n#AIAutomation #TechReels #CreatorGrowth #Productivity",
                'recommended_time': best_win,
                'predicted_reach': '+35–60% saves & profile visits',
            },
            {
                'day': 'Day 3 (Wed/Thu)',
                'title': 'Real Founder Journey & Behind-the-Scenes Build',
                'format': 'Reel (9:16 · 60s)',
                'style': 'cinematic_doc',
                'hook': "Why building in smaller tech hubs beats 3 hours in metro traffic.",
                'topic_prompt': "Behind-the-scenes builder story showing how lean AI teams ship faster with zero distraction, clear morning routine, and real product launch.",
                'caption': "Focus is the rarest unfair advantage right now. Tag a builder shipping quietly this week.\n\n#StartupStory #Builders #TechIndia #Reels",
                'recommended_time': best_win,
                'predicted_reach': '+40% shares among founders & devs',
            },
            {
                'day': 'Day 5 (Fri/Sat)',
                'title': '3 Hidden AI Tools You Should Link Today',
                'format': 'Reel (9:16 · 40s)',
                'style': 'dark_ui_avatar',
                'hook': "Three free AI tools doing real work while you sleep.",
                'topic_prompt': "Fast 40s UI walkthrough comparing 3 practical AI automation workflows side-by-side with benchmark metrics.",
                'caption': "Which one are you trying first — 1, 2, or 3? Drop a number below.\n\n#AITools #GrowthStrategy #SocialSync #TechTips",
                'recommended_time': best_win,
                'predicted_reach': '+50% comment velocity',
            },
        ],
    }


def generate_claude_page_strategy(org, *, account_id: int | None = None) -> dict:
    """
    Use connected Anthropic Claude (`anthropic` pool) -> Google Gemini -> local analyst
    to audit account performance and return concrete weekly reach/viral decisions + draftable Reels.
    """
    ctx = collect_page_growth_context(org, account_id=account_id)
    target = ctx.get('target_account') or {}
    handle = f"@{str(target.get('username') or 'levelupwithharsha').lstrip('@')}"

    prompt = f"""You are Claude, an autonomous Instagram/Facebook Growth Strategist managing the creator/brand page {handle}.
Analyze the REAL account metrics, peak hours, top posts, comments, brand voice, and learned lessons below, then decide exactly what content and growth actions to execute next week for maximum reach and viral shares.

LIVE WORKSPACE DATA (JSON):
{json.dumps(ctx, default=str)[:9000]}

Return STRICT valid JSON (no markdown fences) matching this exact schema:
{{
  "growth_score": 78,
  "diagnosis": "2-sentence crisp audit grounded in the real metrics/gaps above.",
  "best_posting_window": "Exact weekday + time window from best_posting_slots or justified fallback.",
  "tactical_decisions": [
    "Decision 1: Hook / format change",
    "Decision 2: Engagement / Comment-to-DM trigger CTA",
    "Decision 3: Publishing cadence / timing rule",
    "Decision 4: Caption / hashtag / save optimization"
  ],
  "weekly_plan": [
    {{
      "day": "Day 1",
      "title": "Short clickable Reel title",
      "format": "Reel (9:16 · 45s)",
      "style": "dark_ui_avatar",
      "hook": "Exact 8-12 word spoken opening hook",
      "topic_prompt": "Rich prompt ready to feed directly into SocialSync Video Studio",
      "caption": "Ready-to-post Instagram caption with CTA and 4 hashtags",
      "recommended_time": "Tue 7:30 PM",
      "predicted_reach": "Why this boosts reach/saves"
    }}
  ]
}}
Rules:
- For `style`, choose ONLY from: `talking_avatar`, `hybrid_director`, `dark_ui_avatar`, `pixar_story`, `cinematic_doc`, `anime_studio`, `tech_modern`.
- Generate 3–4 diverse high-potential items in `weekly_plan`.
- Never claim metrics that are not in the JSON context."""

    # 1. Anthropic Claude Pool (primary strategist brain)
    import requests
    claude_cands = get_provider_candidates(org, 'anthropic')
    for cred_id, api_key, _acct in claude_cands:
        headers = {'x-api-key': api_key, 'anthropic-version': '2023-06-01', 'Content-Type': 'application/json'}
        for model_id in CLAUDE_STORYBOARD_MODELS:
            try:
                r = requests.post(
                    'https://api.anthropic.com/v1/messages',
                    headers=headers,
                    json={
                        'model': model_id,
                        'max_tokens': 2500,
                        'output_config': {'effort': 'low'},
                        'system': 'Return ONLY strict valid JSON.',
                        'messages': [{'role': 'user', 'content': prompt}],
                    },
                    timeout=55,
                )
                if r.status_code == 200:
                    blocks = (r.json() or {}).get('content') or []
                    txt = ''.join(b.get('text', '') for b in blocks if isinstance(b, dict) and b.get('type') == 'text')
                    data = _extract_json_block(txt)
                    if data and isinstance(data.get('weekly_plan'), list) and data['weekly_plan']:
                        if cred_id:
                            record_credential_usage(cred_id, units=1)
                        return _normalize_strategy_payload(data, f'claude_{model_id}', target, handle)
                else:
                    should_fo, is_inv = is_quota_or_auth_error(r.status_code, r.text[:200])
                    if should_fo and cred_id:
                        mark_credential_issue(cred_id, f'Claude HTTP {r.status_code}', is_invalid=is_inv)
                        break
            except Exception as exc:
                logger.info('Claude strategist (%s) skipped: %s', model_id, exc)

    # 2. Pooled Google Gemini fallback
    for cred_id, gtok, _ in gemini_candidates(org):
        try:
            from google.genai import types
            from apps.ai_assistant.gemini_service import FLASH_MODELS
            client = gemini_client_for(gtok)
            for mname in FLASH_MODELS:
                try:
                    resp = client.models.generate_content(
                        model=mname,
                        contents=prompt,
                        config=types.GenerateContentConfig(response_mime_type='application/json'),
                    )
                    data = _extract_json_block(getattr(resp, 'text', '') or '')
                    if data and isinstance(data.get('weekly_plan'), list) and data['weekly_plan']:
                        if cred_id:
                            record_credential_usage(cred_id, units=1)
                        return _normalize_strategy_payload(data, mname, target, handle)
                except Exception as exc:
                    err_s = str(exc)
                    should_fo, is_inv = is_quota_or_auth_error(None, err_s)
                    if should_fo and cred_id:
                        mark_credential_issue(cred_id, err_s[:220], is_invalid=is_inv)
                        break
        except Exception:
            pass

    # 3. Free AI LLM Pool (Groq Llama/Qwen -> OpenRouter `:free` -> Cloudflare Workers AI)
    from .ai_tools_service import llm_pool_json
    pool_data, pool_eng = llm_pool_json(
        org,
        prompt,
        validator=lambda d: isinstance(d.get('weekly_plan'), list) and bool(d['weekly_plan']),
    )
    if pool_data:
        return _normalize_strategy_payload(pool_data, pool_eng, target, handle)

    return _fallback_strategy(ctx)


def _normalize_strategy_payload(raw: dict, engine_used: str, target: dict, handle: str) -> dict:
    plan = []
    valid_styles = {'talking_avatar', 'hybrid_director', 'dark_ui_avatar', 'pixar_story', 'cinematic_doc', 'anime_studio', 'tech_modern'}
    for idx, it in enumerate(raw.get('weekly_plan') or [], start=1):
        if not isinstance(it, dict):
            continue
        style = str(it.get('style') or 'dark_ui_avatar').strip()
        if style not in valid_styles:
            style = 'dark_ui_avatar'
        title = str(it.get('title') or f'Viral Concept #{idx}').strip()[:180]
        topic_p = str(it.get('topic_prompt') or it.get('hook') or title).strip()[:450]
        plan.append({
            'day': str(it.get('day') or f'Day {idx}').strip()[:32],
            'title': title,
            'format': str(it.get('format') or 'Reel (9:16 · 45s)').strip()[:48],
            'style': style,
            'hook': str(it.get('hook') or title).strip()[:220],
            'topic_prompt': topic_p,
            'caption': str(it.get('caption') or f'{title}\n\n#Reels #Growth').strip()[:1000],
            'recommended_time': str(it.get('recommended_time') or 'Peak evening window').strip()[:80],
            'predicted_reach': str(it.get('predicted_reach') or 'High save/share potential').strip()[:140],
        })
    from .ai_tools_service import fetch_youtube_viral_trends, llm_pool_json
    yt_trends = fetch_youtube_viral_trends(org, query='', max_results=5) if org else []
    trends = trends or yt_trends

    return {
        'engine_used': engine_used,
        'account_id': target.get('id'),
        'account_handle': handle,
        'growth_score': max(1, min(100, int(raw.get('growth_score') or 75))),
        'diagnosis': str(raw.get('diagnosis') or '').strip()[:600],
        'best_posting_window': str(raw.get('best_posting_window') or '').strip()[:160],
        'tactical_decisions': [str(x).strip() for x in (raw.get('tactical_decisions') or []) if str(x).strip()][:6],
        'weekly_plan': plan,
    }


def create_draft_pipeline_from_concept(org, user, concept: dict, account_ids: list[int] | None = None) -> ContentPipelineItem:
    """Save a Claude Strategist concept cleanly into the Content Pipeline as a draft (never auto-publishes)."""
    title = str(concept.get('title') or 'Claude Strategy Draft')[:255]
    hook = str(concept.get('hook') or title).strip()
    topic_p = str(concept.get('topic_prompt') or hook).strip()
    caption = str(concept.get('caption') or '').strip()
    style = str(concept.get('style') or 'dark_ui_avatar').strip()
    return ContentPipelineItem.objects.create(
        organization=org,
        created_by=user,
        title=title,
        target_format='reel',
        status='script',
        hooks=[hook, f"Wait until you see: {title[:60]}"],
        selected_hook_index=0,
        body_script=topic_p,
        caption=caption,
        visual_cues=[{'style': style, 'recommended_time': concept.get('recommended_time') or ''}],
        target_account_ids=[int(x) for x in (account_ids or []) if str(x).isdigit()],
    )
