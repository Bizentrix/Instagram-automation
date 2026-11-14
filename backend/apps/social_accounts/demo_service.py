"""
Demo mode for SocialSync.

When Meta App credentials (META_APP_ID / META_APP_SECRET) are not configured,
the platform runs in Demo Mode so every feature can be tried end to end:
  * connecting multiple Instagram accounts and Facebook Pages
  * publishing / scheduling (simulated, no real Meta API call)
  * analytics generated for simulated posts

Set DEMO_MODE=False in backend/.env to disable it. Once real Meta keys are
added, demo mode turns off automatically and the real OAuth flow is used.
"""
import os
import random
import uuid

from django.conf import settings

DEMO_TOKEN = 'demo-access-token'
DEMO_SOURCE = 'demo'

DEMO_INSTAGRAM_ACCOUNTS = [
    {
        'id': 'demo_ig_1001', 'username': 'lumina.studio', 'name': 'Lumina Studio',
        'account_tier': 'business', 'followers_count': 48210, 'follows_count': 612, 'media_count': 384,
        'category': 'Creative Agency', 'biography': 'Design-led brand studio. New drops every Friday.',
        'page_id': 'demo_fb_2001', 'page_name': 'Lumina Studio',
    },
    {
        'id': 'demo_ig_1002', 'username': 'lumina.eats', 'name': 'Lumina Eats',
        'account_tier': 'creator', 'followers_count': 12940, 'follows_count': 380, 'media_count': 211,
        'category': 'Food & Beverage', 'biography': 'Recipes, reels and restaurant reviews.',
        'page_id': 'demo_fb_2002', 'page_name': 'Lumina Eats',
    },
    {
        'id': 'demo_ig_1003', 'username': 'lumina.travel', 'name': 'Lumina Travel',
        'account_tier': 'creator', 'followers_count': 7315, 'follows_count': 290, 'media_count': 142,
        'category': 'Travel', 'biography': 'Weekend escapes & travel guides.',
        'page_id': '', 'page_name': '',
    },
]

DEMO_FACEBOOK_PAGES = [
    {'id': 'demo_fb_2001', 'name': 'Lumina Studio', 'followers_count': 22870, 'category': 'Creative Agency'},
    {'id': 'demo_fb_2002', 'name': 'Lumina Eats', 'followers_count': 9450, 'category': 'Food & Beverage'},
]


def is_demo_mode() -> bool:
    """Demo mode is on when Meta is not configured, unless DEMO_MODE=False."""
    from .meta_service import is_meta_configured
    flag = str(getattr(settings, 'DEMO_MODE', os.getenv('DEMO_MODE', 'True'))).strip().lower()
    if flag in ('false', '0', 'no', 'off'):
        return False
    return not is_meta_configured()


def demo_raw_meta() -> dict:
    """Raw-meta shaped payload consumed by _build_discovered_accounts."""
    return {
        'instagram_accounts': [dict(a, connection_source=DEMO_SOURCE) for a in DEMO_INSTAGRAM_ACCOUNTS],
        'facebook_pages': [dict(p) for p in DEMO_FACEBOOK_PAGES],
    }


def is_demo_account(account) -> bool:
    return (getattr(account, 'connection_source', '') == DEMO_SOURCE
            or str(getattr(account, 'account_id', '')).startswith('demo_'))


def simulate_publish(account, post=None, post_target=None) -> tuple[str, str]:
    """Simulate a successful Meta publish and seed realistic starter analytics."""
    post_id = f"demo_{account.platform}_{uuid.uuid4().hex[:12]}"
    if post is not None:
        try:
            from apps.analytics.models import PostAnalytics, PostInsightSnapshot
            base = max(int(account.followers_count or 1000), 1000)
            reach = int(base * random.uniform(0.18, 0.5))
            is_video = (post.post_type or '').lower() in ('reel', 'video', 'story')
            m = dict(
                reach=reach,
                impressions=int(reach * random.uniform(1.3, 1.9)),
                likes=int(reach * random.uniform(0.04, 0.11)),
                comments=int(reach * random.uniform(0.004, 0.012)),
                shares=int(reach * random.uniform(0.005, 0.02)),
                saves=int(reach * random.uniform(0.01, 0.04)),
                video_views=int(reach * random.uniform(0.7, 1.2)) if is_video else 0,
                completion_rate=round(random.uniform(35, 72), 1) if is_video else 0,
            )
            PostAnalytics.objects.create(organization=account.organization, account=account, post=post, **m)
            er = round((m['likes'] + m['comments'] + m['saves'] + m['shares']) / max(reach, 1) * 100, 2)
            PostInsightSnapshot.objects.create(
                organization=account.organization, post=post, post_target=post_target,
                account=account, engagement_rate=er, **m,
            )
        except Exception as exc:
            print(f"[demo] analytics seed failed: {exc}")
    return post_id, ''

DEMO_POST_IDEAS = [
    ('Behind the scenes of our latest shoot', 'reel'),
    ('5 tips to style your autumn wardrobe', 'carousel'),
    ('Meet the team: Friday edition', 'feed'),
    ('New collection teaser', 'reel'),
    ('Customer spotlight: real stories', 'carousel'),
    ('Weekend vibes and fresh drops', 'feed'),
    ('How it is made: from sketch to shelf', 'reel'),
    ('Our top 3 bestsellers this month', 'carousel'),
    ('Monday motivation from the studio', 'feed'),
    ('Quick recipe: 60-second iced latte', 'reel'),
    ('Before & after: the redesign', 'carousel'),
    ('Ask us anything: Q&A highlights', 'reel'),
]

DEMO_COMMENTS = [
    ('Priya Sharma', 'priya.designs', 'This is absolutely stunning 😍 love the colours!', 'positive'),
    ('Marcus Vance', 'marcus_design', 'What camera setup did you use for this? The grading is insane 🔥', 'inquiry'),
    ('Arjun Mehta', 'arjun.m', 'How much is the jacket and do you ship to India?', 'inquiry'),
    ('Sofia Lopez', 'sofi.lopez', 'Best brand on my feed, honestly ❤️', 'positive'),
    ('crypto_gains_99', 'crypto_gains_99', 'Earn $5000 daily with bitcoin, DM me t.me/fastcash', 'spam'),
    ('Daniel Kim', 'dan.kim', 'Saw this in store yesterday', 'neutral'),
    ('Aisha Khan', 'aisha.k', 'Is the GUIDE still available? Would love the link!', 'inquiry'),
    ('Leo Martin', 'leo.martin', 'Amazing work team, keep it up 👏', 'positive'),
]

# Audience peak pattern: (weekday 0=Mon, hour) -> weight
_PEAKS = {(1, 19): 1.0, (3, 19): 0.97, (2, 20): 0.93, (4, 18): 0.9, (6, 11): 0.86, (0, 13): 0.8, (5, 10): 0.78}


def seed_demo_history(account, user=None, days=60):
    """Create 30 days of realistic posts, insights, audience activity and comments for a demo account."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.content.models import Post, PostTarget
    from apps.analytics.models import (
        PostInsightSnapshot, AccountInsightSnapshot, AudienceActivity, PostAnalytics,
    )
    from apps.comments.models import Comment

    if PostTarget.objects.filter(account=account, external_post_id__startswith='demo_hist_').exists():
        return  # already seeded

    org = account.organization
    rnd = random.Random(f"{account.account_id}")
    now = timezone.now()
    base = max(int(account.followers_count or 2000), 1000)
    created_posts = []

    for i, (title, ptype) in enumerate(DEMO_POST_IDEAS):
        day_offset = int((i + 0.5) * days / len(DEMO_POST_IDEAS)) + 1
        published = (now - timedelta(days=day_offset)).replace(hour=rnd.choice([10, 13, 18, 19, 20]), minute=0, second=0, microsecond=0)
        post = Post.objects.create(
            organization=org, author=user, title=title,
            caption_text=f"{title} ✨ Tell us what you think in the comments!",
            post_type=ptype, status='published', tags=['#lumina', f"#{ptype}"],
        )
        Post.objects.filter(pk=post.pk).update(created_at=published, scheduled_at=published)
        target = PostTarget.objects.create(
            organization=org, post=post, account=account, status='published',
            external_post_id=f"demo_hist_{account.id}_{i}", published_at=published, scheduled_at=published,
            idempotency_key=f"demo-hist-{account.id}-{i}-{uuid.uuid4().hex[:6]}",
        )
        boost = 1.6 if ptype == 'reel' else (1.25 if ptype == 'carousel' else 1.0)
        reach = int(base * rnd.uniform(0.15, 0.45) * boost)
        likes = int(reach * rnd.uniform(0.04, 0.1))
        comments = int(reach * rnd.uniform(0.004, 0.012))
        saves = int(reach * rnd.uniform(0.01, 0.04))
        shares = int(reach * rnd.uniform(0.005, 0.02))
        er = round((likes + comments + saves + shares) / max(reach, 1) * 100, 2)
        metrics = dict(
            likes=likes, comments=comments, reach=reach, impressions=int(reach * rnd.uniform(1.3, 1.8)),
            saves=saves, shares=shares, video_views=int(reach * 1.1) if ptype == 'reel' else 0,
            completion_rate=round(rnd.uniform(38, 70), 1) if ptype == 'reel' else 0,
        )
        PostInsightSnapshot.objects.create(
            organization=org, post=post, post_target=target, account=account,
            engagement_rate=er, snapshot_date=published.date(), **metrics,
        )
        PostAnalytics.objects.create(organization=org, account=account, post=post, **metrics)
        created_posts.append(post)

    followers = int(base * 0.9)
    for d in range(days, -1, -1):
        delta = rnd.randint(int(base * 0.0005), int(base * 0.004) + 2)
        followers += delta
        AccountInsightSnapshot.objects.create(
            organization=org, account=account, followers_count=followers, followers_delta=delta,
            profile_visits=rnd.randint(int(base * 0.01), int(base * 0.03) + 5),
            website_clicks=rnd.randint(5, 60), reach=rnd.randint(int(base * 0.08), int(base * 0.25) + 10),
            impressions=rnd.randint(int(base * 0.15), int(base * 0.45) + 20),
            engagement_rate=round(rnd.uniform(2.4, 6.2), 2),
            demographics={
                'age_gender': [
                    {'range': '18-24', 'female': 22, 'male': 14}, {'range': '25-34', 'female': 26, 'male': 18},
                    {'range': '35-44', 'female': 9, 'male': 6}, {'range': '45+', 'female': 3, 'male': 2},
                ],
                'top_cities': [{'name': 'Chennai', 'pct': 24}, {'name': 'Bengaluru', 'pct': 19}, {'name': 'Mumbai', 'pct': 15}],
            },
            snapshot_date=(now - timedelta(days=d)).date(),
        )
    if followers:
        type(account).objects.filter(pk=account.pk).update(followers_count=followers)

    for wd in range(7):
        for hr in range(24):
            score = 0.08 + (0.25 if 9 <= hr <= 22 else 0) + (0.2 if 17 <= hr <= 21 else 0)
            for (pw, ph), w in _PEAKS.items():
                if pw == wd and abs(ph - hr) <= 1:
                    score = max(score, w - 0.12 * abs(ph - hr))
            AudienceActivity.objects.update_or_create(
                account=account, weekday=wd, hour=hr,
                defaults={'organization': org, 'score': round(max(min(score + rnd.uniform(-0.03, 0.03), 1.0), 0.02) * 100, 1),
                          'source': 'meta_online_followers', 'sample_size': base},
            )

    for j, (name, uname, text, senti) in enumerate(DEMO_COMMENTS):
        p = created_posts[j % min(4, len(created_posts))] if created_posts else None
        Comment.objects.get_or_create(
            platform_comment_id=f"demo_c_{account.id}_{j}",
            defaults=dict(
                organization=org, social_account=account, content_post=p,
                post_id=str(p.id) if p else '', post_title=p.title if p else '',
                author_name=name, author_username=uname, content=text, sentiment=senti,
                status='unread', is_read=False,
                external_created_at=now - timedelta(hours=j * 5 + 1),
            ),
        )
