"""
Room 1 — Trend Radar service:
- Pulls Google News RSS (customizable keywords / India & Global), Hacker News Top Stories, and BrandKit feeds.
- Enforces strict rule: "No source link, no topic."
- Scores each cluster deterministically out of 100:
    * 38 pts: Story volume
    * 32 pts: Velocity / speed multiplier (e.g. 1.3x - 2.5x recent spike)
    * 20 pts: Site diversity (unique domains)
    * 10 pts: Tech / builder signal (HN score & comments)
- Deduplicates against the last 15 topics / pipeline items in the organization.
"""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone as dt_tz
from urllib.parse import quote_plus, urlparse

import requests
from django.utils import timezone

from apps.ai_images import sources as rss_sources
from apps.ai_images.models import BrandKit

from .models import ContentPipelineItem, TrendTopic

logger = logging.getLogger(__name__)

GOOGLE_NEWS_DEFAULT_FEEDS = [
    ('https://news.google.com/rss/search?q=AI+automation+OR+ChatGPT+OR+Gemini&hl=en-IN&gl=IN&ceid=IN:en', 'ai'),
    ('https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-IN&gl=IN&ceid=IN:en', 'india'),
    ('https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-IN&gl=IN&ceid=IN:en', 'business'),
]

STOPWORDS = {
    'the', 'and', 'for', 'with', 'that', 'this', 'from', 'into', 'over', 'after',
    'what', 'why', 'how', 'new', 'now', 'your', 'about', 'more', 'will', 'has',
    'have', 'are', 'was', 'were', 'its', 'than', 'just', 'here', 'could', 'says',
}


def _normalize_tokens(title: str) -> set[str]:
    words = re.findall(r'[a-z0-9]{3,}', (title or '').lower())
    return {w for w in words if w not in STOPWORDS}


def _domain(url: str) -> str:
    try:
        return (urlparse(url).hostname or '').lower().replace('www.', '')
    except Exception:
        return ''


def _is_valid_http_url(url: str) -> bool:
    try:
        p = urlparse((url or '').strip())
        return p.scheme in ('http', 'https') and bool(p.netloc)
    except Exception:
        return False


def _recent_org_titles_and_urls(org) -> tuple[list[set[str]], set[str]]:
    recent_topics = list(
        TrendTopic.objects.filter(organization=org)
        .order_by('-created_at')
        .values_list('title', 'source_url')[:15]
    )
    recent_items = list(
        ContentPipelineItem.objects.filter(organization=org)
        .order_by('-created_at')
        .values_list('title', 'source_url')[:15]
    )
    token_sets = []
    urls = set()
    for t, u in recent_topics + recent_items:
        if t:
            toks = _normalize_tokens(t)
            if toks:
                token_sets.append(toks)
        if u:
            urls.add(u.strip().lower())
    return token_sets, urls


def _is_duplicate_topic(title: str, url: str, existing_tokens: list[set[str]], existing_urls: set[str]) -> bool:
    if url.strip().lower() in existing_urls:
        return True
    cand = _normalize_tokens(title)
    if not cand:
        return False
    for prev in existing_tokens:
        overlap = len(cand & prev)
        if overlap >= 3 and overlap / max(1, min(len(cand), len(prev))) >= 0.6:
            return True
    return False


def calculate_trend_score(
    *,
    story_count: int,
    recent_6h_count: int,
    site_count: int,
    tech_points: int = 0,
    age_hours: float = 12.0,
) -> tuple[int, dict]:
    """
    PDF Page 2 deterministic 100-pt rubric:
      - 38 pts: Story volume
      - 32 pts: Speed / velocity multiplier (up to 2.5x)
      - 20 pts: Site diversity
      - 10 pts: Tech reader signal (HN score / tech authority)
    """
    vol_score = min(38, round((min(story_count, 5) / 5.0) * 38))

    # Velocity multiplier: recent 6h bursts or very fresh (<4h) multi-story clusters score higher
    if story_count > 1 and recent_6h_count > 0:
        multiplier = round(min(2.5, 1.0 + (recent_6h_count / max(1, story_count)) * 1.5), 2)
    elif age_hours <= 4.0:
        multiplier = 1.6
    elif age_hours <= 12.0:
        multiplier = 1.3
    else:
        multiplier = 1.0
    vel_score = min(32, round(((multiplier - 1.0) / 1.5) * 32) + (8 if age_hours <= 12 else 3))
    vel_score = min(32, vel_score)

    site_score = min(20, round((min(site_count, 4) / 4.0) * 20))
    tech_score = min(10, round((min(tech_points, 250) / 250.0) * 10)) if tech_points > 0 else (4 if site_count >= 2 else 2)

    total = max(1, min(100, int(vol_score + vel_score + site_score + tech_score)))
    return total, {
        'story_volume': vol_score,
        'velocity': vel_score,
        'velocity_multiplier': f'{multiplier:.1f}x',
        'site_diversity': site_score,
        'tech_signal': tech_score,
    }


def _fetch_hacker_news(limit: int = 20) -> list[dict]:
    items = []
    try:
        r = requests.get('https://hacker-news.firebaseio.com/v0/topstories.json', timeout=8)
        if r.status_code != 200:
            return []
        ids = (r.json() or [])[:limit]

        def _get_item(sid):
            try:
                ir = requests.get(f'https://hacker-news.firebaseio.com/v0/item/{sid}.json', timeout=6)
                if ir.status_code != 200:
                    return None
                d = ir.json() or {}
                url = d.get('url') or f'https://news.ycombinator.com/item?id={sid}'
                if not d.get('title') or not _is_valid_http_url(url):
                    return None
                return {
                    'title': d['title'].strip(),
                    'link': url,
                    'summary': f"Hacker News ({d.get('score', 0)} points, {d.get('descendants', 0)} comments).",
                    'source': 'Hacker News',
                    'category': 'tech',
                    'published': float(d.get('time') or 0),
                    'tech_points': int(d.get('score') or 0) + int(d.get('descendants') or 0),
                }
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=6) as pool:
            for it in pool.map(_get_item, ids):
                if it:
                    items.append(it)
    except Exception as exc:
        logger.info('HN fetch skipped: %s', exc)
    return items


def _fetch_rss_category(url: str, category: str) -> list[dict]:
    try:
        # Feed URLs can come from a workspace's BrandKit: fetch them SSRF-safely
        # (public hosts only, every redirect re-checked, size capped).
        resp = rss_sources._safe_get(url, timeout=10, max_bytes=5 * 1024 * 1024)
        if resp.status_code != 200 or not resp.content:
            return []
        feed_title, parsed = rss_sources.parse_feed(resp.content, url)
        out = []
        for it in parsed[:15]:
            link = (it.get('link') or '').strip()
            if not it.get('title') or not _is_valid_http_url(link):
                continue
            out.append({
                'title': it['title'].strip(),
                'link': link,
                'summary': (it.get('summary') or '')[:600],
                'source': it.get('source') or feed_title or _domain(link),
                'category': category,
                'published': float(it.get('published') or 0),
                'tech_points': 0,
            })
        return out
    except Exception:
        return []


def refresh_trends_for_org(org, *, query: str = '', limit: int = 12) -> list[TrendTopic]:
    """Fetch, cluster, score, dedup, and persist fresh TrendTopic items for `org`."""
    kit = BrandKit.objects.filter(organization=org).first()
    feed_specs = list(GOOGLE_NEWS_DEFAULT_FEEDS)
    if query.strip():
        q = quote_plus(query.strip())
        feed_specs.insert(0, (f'https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en', 'custom'))
    if kit and kit.feeds:
        for u in kit.feeds[:5]:
            if _is_valid_http_url(u):
                feed_specs.append((u, 'tech'))
    else:
        for u in rss_sources.DEFAULT_FEEDS[:4]:
            feed_specs.append((u, 'tech'))

    raw_items: list[dict] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(_fetch_rss_category, u, cat) for u, cat in feed_specs]
        futures.append(pool.submit(_fetch_hacker_news, 18))
        from .ai_tools_service import fetch_youtube_viral_trends
        futures.append(pool.submit(fetch_youtube_viral_trends, org, query=query, max_results=8))
        for fut in futures:
            try:
                raw_items.extend(fut.result() or [])
            except Exception:
                pass

    # Cluster similar stories to measure site diversity + story velocity
    now_ts = timezone.now().timestamp()
    clusters: list[dict] = []
    for item in raw_items:
        if not _is_valid_http_url(item.get('link', '')):
            continue  # Hard rule: no source link, no topic
        toks = _normalize_tokens(item['title'])
        dom = _domain(item['link'])
        placed = False
        for c in clusters:
            overlap = len(toks & c['tokens'])
            if overlap >= 3 and overlap / max(1, min(len(toks), len(c['tokens']))) >= 0.45:
                c['items'].append(item)
                if dom:
                    c['sites'].add(dom)
                c['tech_points'] = max(c['tech_points'], int(item.get('tech_points') or 0))
                if item.get('published', 0) > (now_ts - 6 * 3600):
                    c['recent_6h'] += 1
                placed = True
                break
        if not placed:
            pub = float(item.get('published') or 0)
            clusters.append({
                'lead': item,
                'tokens': toks,
                'items': [item],
                'sites': {dom} if dom else set(),
                'tech_points': int(item.get('tech_points') or 0),
                'recent_6h': 1 if (pub > now_ts - 6 * 3600) else 0,
            })

    existing_tokens, existing_urls = _recent_org_titles_and_urls(org)
    scored: list[tuple[int, dict, dict]] = []
    for c in clusters:
        lead = c['lead']
        if _is_duplicate_topic(lead['title'], lead['link'], existing_tokens, existing_urls):
            continue
        pub_ts = float(lead.get('published') or now_ts)
        age_h = max(0.2, (now_ts - pub_ts) / 3600.0) if pub_ts else 12.0
        score, breakdown = calculate_trend_score(
            story_count=len(c['items']),
            recent_6h_count=c['recent_6h'],
            site_count=max(1, len(c['sites'])),
            tech_points=c['tech_points'],
            age_hours=age_h,
        )
        scored.append((score, breakdown, c))

    scored.sort(key=lambda x: x[0], reverse=True)
    created: list[TrendTopic] = []
    for score, breakdown, c in scored[:limit]:
        lead = c['lead']
        pub_ts = float(lead.get('published') or 0)
        pub_dt = datetime.fromtimestamp(pub_ts, tz=dt_tz.utc) if pub_ts > 0 else None
        topic = TrendTopic.objects.create(
            organization=org,
            title=lead['title'][:300],
            summary=(lead.get('summary') or '')[:1500],
            source_url=lead['link'][:1000],
            source_name=(lead.get('source') or _domain(lead['link']))[:120],
            category=lead.get('category') or 'tech',
            score=score,
            score_breakdown=breakdown,
            story_count=len(c['items']),
            site_count=max(1, len(c['sites'])),
            tech_points=c['tech_points'],
            status='new',
            published_at=pub_dt,
        )
        created.append(topic)
        existing_tokens.append(c['tokens'])
        existing_urls.add(lead['link'].strip().lower())

    return created
