from datetime import date, datetime, timedelta

from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import Organization
from apps.comments.models import Comment
from apps.content.models import Post, PostTarget
from apps.social_accounts.models import SocialAccount
from .models import AccountInsightSnapshot, PostInsightSnapshot


def resolve_date_window(range_key='7d', start_str=None, end_str=None):
    """
    Resolve `(start_date, end_date, prev_start_date, prev_end_date, label)` for:
    - 7d (7 Days)
    - 30d (30 Days)
    - mtd (Month to Date)
    - last_month (Last Month)
    - custom (Custom start..end)
    """
    today = timezone.localdate()
    key = (range_key or '7d').strip().lower()

    if key == '30d':
        end_d = today
        start_d = today - timedelta(days=29)
        label = '30 Days'
    elif key == 'mtd':
        end_d = today
        start_d = today.replace(day=1)
        label = 'Month to Date'
    elif key == 'last_month':
        first_this_month = today.replace(day=1)
        end_d = first_this_month - timedelta(days=1)
        start_d = end_d.replace(day=1)
        label = 'Last Month'
    elif key == 'custom' and start_str and end_str:
        try:
            start_d = date.fromisoformat(str(start_str)[:10])
            end_d = date.fromisoformat(str(end_str)[:10])
            if end_d < start_d:
                start_d, end_d = end_d, start_d
            label = f'{start_d.isoformat()} to {end_d.isoformat()}'
        except ValueError:
            end_d = today
            start_d = today - timedelta(days=6)
            label = '7 Days'
    else:
        key = '7d'
        end_d = today
        start_d = today - timedelta(days=6)
        label = '7 Days'

    span_days = max(1, (end_d - start_d).days + 1)
    if key == 'last_month':
        prev_end = start_d - timedelta(days=1)
        prev_start = prev_end.replace(day=1)
    else:
        prev_end = start_d - timedelta(days=1)
        prev_start = prev_end - timedelta(days=span_days - 1)

    return start_d, end_d, prev_start, prev_end, label


def format_pct_change(current_val: float, previous_val: float) -> dict:
    cur = float(current_val or 0.0)
    prev = float(previous_val or 0.0)
    if prev == 0:
        if cur == 0:
            return {'pct': 0.0, 'delta': '0.0%', 'trend_up': True}
        return {'pct': 100.0, 'delta': '+100.0%', 'trend_up': True}

    pct = ((cur - prev) / prev) * 100.0
    sign = '+' if pct >= 0 else ''
    return {
        'pct': round(pct, 1),
        'delta': f'{sign}{pct:.1f}%',
        'trend_up': pct >= 0,
    }


def _clean_handle(account: SocialAccount) -> str:
    raw = (account.username or account.display_name or account.account_id or 'channel').strip()
    return f'@{raw.lstrip("@")}'


def _filter_accounts(org: Organization, account_id=None, platform=None):
    qs = SocialAccount.objects.filter(organization=org, is_active=True).exclude(status='disconnected')
    if isinstance(account_id, (list, tuple, set)):
        # Several selected accounts (e.g. a report): scope to exactly those.
        qs = qs.filter(pk__in=list(account_id))
    elif account_id and str(account_id).lower() != 'all':
        qs = qs.filter(pk=account_id)
    if platform and str(platform).lower() != 'all':
        qs = qs.filter(platform__iexact=platform.strip())
    return list(qs.order_by('id'))


def _latest_post_snapshots_in_range(org: Organization, accounts_qs, start_d: date, end_d: date, tag: str = ''):
    """
    Fetch latest PostInsightSnapshot per `(post_id, account_id)` inside `[start_d, end_d]`,
    optionally filtered by campaign tag (`Post.tags` or `Post.location`).
    """
    account_ids = [a.id for a in accounts_qs]
    if not account_ids:
        return []

    qs = (
        PostInsightSnapshot.objects.filter(
            organization=org,
            account_id__in=account_ids,
            snapshot_date__gte=start_d,
            snapshot_date__lte=end_d,
        )
        .select_related('post', 'account', 'post_target')
        .prefetch_related('post__media_items__media_file')
        .order_by('post_id', 'account_id', '-snapshot_date', '-snapshot_at')
    )

    clean_tag = (tag or '').strip().lstrip('#').lower()
    seen = set()
    latest_rows = []
    for snap in qs:
        key = (snap.post_id, snap.account_id)
        if key in seen:
            continue
        if clean_tag and snap.post:
            post_tags = [str(t).lstrip('#').lower() for t in (snap.post.tags or [])]
            post_loc = (snap.post.location or '').lstrip('#').lower()
            if clean_tag not in post_tags and clean_tag not in post_loc:
                continue
        seen.add(key)
        latest_rows.append(snap)
    return latest_rows


_DELTA_FIELDS = ('likes', 'comments', 'reach', 'impressions', 'saves', 'shares', 'video_views')


def _period_delta_rows(org: Organization, accounts_list, start_d: date, latest_rows: list) -> list:
    """Turn lifetime snapshot values into what happened inside the period.

    Each snapshot holds a post's running total. The period's figure is the latest
    total in the window minus the post's last total before the window started
    (zero for posts published inside the window).
    """
    if not latest_rows:
        return []
    from types import SimpleNamespace
    account_ids = [a.id for a in accounts_list]
    post_ids = {s.post_id for s in latest_rows}
    baseline = {}
    for b in (PostInsightSnapshot.objects
              .filter(organization=org, account_id__in=account_ids, post_id__in=post_ids, snapshot_date__lt=start_d)
              .order_by('post_id', 'account_id', '-snapshot_date', '-snapshot_at')):
        baseline.setdefault((b.post_id, b.account_id), b)
    out = []
    for s in latest_rows:
        b = baseline.get((s.post_id, s.account_id))
        vals = {f: max(0, int(getattr(s, f) or 0) - (int(getattr(b, f) or 0) if b else 0)) for f in _DELTA_FIELDS}
        out.append(SimpleNamespace(**vals, completion_rate=s.completion_rate,
                                   post_id=s.post_id, account_id=s.account_id))
    return out


def _aggregate_post_metrics(snapshots: list[PostInsightSnapshot]) -> dict:
    likes = sum(int(s.likes or 0) for s in snapshots)
    comments = sum(int(s.comments or 0) for s in snapshots)
    reach = sum(int(s.reach or 0) for s in snapshots)
    impressions = sum(int(s.impressions or 0) for s in snapshots)
    saves = sum(int(s.saves or 0) for s in snapshots)
    shares = sum(int(s.shares or 0) for s in snapshots)
    video_views = sum(int(s.video_views or 0) for s in snapshots)

    # Engagement rate = interactions / reach, post by post with the same basis: summing
    # impressions from some posts with reach from others (Reels report no impressions)
    # mixes denominators. Impressions are used only for a post that has no reach.
    denom = 0
    engagement_actions = 0
    for s in snapshots:
        base = int(s.reach or 0) or int(s.impressions or 0)
        if base <= 0:
            continue
        denom += base
        engagement_actions += int(s.likes or 0) + int(s.comments or 0) + int(s.saves or 0) + int(s.shares or 0)
    eng_rate = round((engagement_actions / denom) * 100.0, 2) if denom > 0 else 0.0

    comp_rates = [float(s.completion_rate) for s in snapshots if (s.completion_rate or 0) > 0]
    avg_completion = round(sum(comp_rates) / len(comp_rates), 1) if comp_rates else 0.0

    return {
        'likes': likes,
        'comments': comments,
        'reach': reach,
        'impressions': impressions,
        'saves': saves,
        'shares': shares,
        'video_views': video_views,
        'engagement_rate': eng_rate,
        'completion_rate': avg_completion,
        'post_count': len(snapshots),
    }


def _collect_distinct_tags(org: Organization) -> list[str]:
    tags = set()
    for loc, tag_list in Post.objects.filter(organization=org).values_list('location', 'tags'):
        if loc and str(loc).strip():
            tags.add(str(loc).strip().lstrip('#'))
        if isinstance(tag_list, list):
            for t in tag_list:
                if t and str(t).strip():
                    tags.add(str(t).strip().lstrip('#'))
    return sorted(tags)


def _serialize_top_post_row(snap: PostInsightSnapshot) -> dict:
    post = snap.post
    acc = snap.account
    denom = snap.reach if (snap.reach or 0) > 0 else (snap.impressions or 0)  # same basis as the summary
    eng_rate = snap.engagement_rate
    if not eng_rate and denom > 0:
        eng_rate = round(((snap.likes + snap.comments + snap.saves + snap.shares) / denom) * 100.0, 2)

    thumb_url = ''
    if post and post.media_items.exists():
        first_media = post.media_items.first()
        if first_media and first_media.media_file:
            mf = first_media.media_file
            thumb_url = mf.thumbnail.url if mf.thumbnail else (mf.file.url if mf.file else mf.external_url)

    display_date = (
        snap.post_target.published_at.date().isoformat()
        if snap.post_target and snap.post_target.published_at
        else snap.snapshot_date.isoformat()
    )
    return {
        'id': snap.id,
        'post_id': post.id if post else None,
        'title': post.title if post else 'Untitled Post',
        'caption': (post.caption_text[:140] if post and post.caption_text else ''),
        'platform': acc.platform,
        'account_id': acc.id,
        'account_handle': _clean_handle(acc),
        'username': acc.username,
        'post_type': post.post_type if post else 'feed',
        'location': post.location if post else '',
        'tags': post.tags if post else [],
        'date': display_date,
        'likes': int(snap.likes or 0),
        'comments': int(snap.comments or 0),
        'reach': int(snap.reach or 0),
        'impressions': int(snap.impressions or 0),
        'saves': int(snap.saves or 0),
        'shares': int(snap.shares or 0),
        'video_views': int(snap.video_views or 0),
        'engagement_rate': round(float(eng_rate or 0.0), 2),
        'rate': f"{float(eng_rate or 0.0):.1f}%",
        'thumbnail_url': thumb_url,
        'permalink': snap.post_target.permalink if snap.post_target else '',
    }


def _aggregate_account_analytics(org: Organization, accounts_list: list[SocialAccount], start_d: date, end_d: date, prev_start: date, prev_end: date):
    if not accounts_list:
        return {
            'kpis': {
                'combined_followers': 0,
                'net_new_followers': 0,
                'followers_change_pct': '0.0%',
                'profile_visits': 0,
                'profile_visits_growth': '0.0%',
                'website_clicks': 0,
                'inbound_inquiries': 0,
                'inbound_growth': '0.0%',
                'blended_ctr': '0.0%',
                'blended_ctr_growth': '0.0%',
            },
            'growth_data': [],
            'demographics_data': [],
            'top_cities': [],
        }

    account_ids = [a.id for a in accounts_list]
    snaps = list(
        AccountInsightSnapshot.objects.filter(
            organization=org,
            account_id__in=account_ids,
            snapshot_date__gte=start_d,
            snapshot_date__lte=end_d,
        ).order_by('snapshot_date', 'snapshot_at')
    )
    prev_snaps = list(
        AccountInsightSnapshot.objects.filter(
            organization=org,
            account_id__in=account_ids,
            snapshot_date__gte=prev_start,
            snapshot_date__lte=prev_end,
        ).order_by('snapshot_date', 'snapshot_at')
    )

    # Latest snapshot per account in current period & previous period
    latest_curr = {}
    for s in snaps:
        latest_curr[s.account_id] = s
    latest_prev = {}
    for s in prev_snaps:
        latest_prev[s.account_id] = s

    combined_followers = sum(
        (latest_curr[a.id].followers_count if a.id in latest_curr else int(a.followers_count or 0))
        for a in accounts_list
    )
    prev_followers = sum(
        latest_prev[a.id].followers_count
        for a in accounts_list
        if a.id in latest_prev
    )
    # Current followers for only the accounts that also have a previous-period snapshot,
    # so growth comparisons are like-for-like (newly connected accounts don't inflate growth).
    curr_for_matched = sum(
        (latest_curr[a.id].followers_count if a.id in latest_curr else int(a.followers_count or 0))
        for a in accounts_list
        if a.id in latest_prev
    )
    net_new_followers = sum(int(s.followers_delta or 0) for s in snaps)
    if net_new_followers == 0 and latest_prev:
        net_new_followers = curr_for_matched - prev_followers

    curr_profile_visits = sum(int(s.profile_visits or 0) for s in snaps)
    prev_profile_visits = sum(int(s.profile_visits or 0) for s in prev_snaps)
    curr_clicks = sum(int(s.website_clicks or 0) for s in snaps)
    curr_impressions = sum(int(s.impressions or 0) for s in snaps)
    prev_clicks = sum(int(s.website_clicks or 0) for s in prev_snaps)
    prev_impressions = sum(int(s.impressions or 0) for s in prev_snaps)

    curr_ctr = round((curr_clicks / curr_impressions) * 100.0, 2) if curr_impressions > 0 else 0.0
    prev_ctr = round((prev_clicks / prev_impressions) * 100.0, 2) if prev_impressions > 0 else 0.0

    # Real inbound comment inquiries (questions / lead comments) in range
    start_dt = timezone.make_aware(datetime.combine(start_d, datetime.min.time()))
    end_dt = timezone.make_aware(datetime.combine(end_d, datetime.max.time()))
    prev_start_dt = timezone.make_aware(datetime.combine(prev_start, datetime.min.time()))
    prev_end_dt = timezone.make_aware(datetime.combine(prev_end, datetime.max.time()))

    inquiries_qs = Comment.objects.filter(
        organization=org,
        social_account_id__in=account_ids,
        sentiment='inquiry',
    )
    curr_inquiries = inquiries_qs.filter(created_at__gte=start_dt, created_at__lte=end_dt).count()
    prev_inquiries = inquiries_qs.filter(created_at__gte=prev_start_dt, created_at__lte=prev_end_dt).count()

    # Daily audience growth curve across snapshots
    by_date = {}
    for s in snaps:
        dkey = s.snapshot_date.isoformat()
        by_date.setdefault(dkey, {})[s.account_id] = s

    growth_data = []
    for dkey in sorted(by_date.keys()):
        day_snaps = by_date[dkey].values()
        total_fol = sum(int(item.followers_count or 0) for item in day_snaps)
        total_delta = sum(int(item.followers_delta or 0) for item in day_snaps)
        total_visits = sum(int(item.profile_visits or 0) for item in day_snaps)
        dt_obj = date.fromisoformat(dkey)
        growth_data.append({
            'date': dkey,
            'month': dt_obj.strftime('%b %d'),
            'label': dt_obj.strftime('%b %d'),
            'followers': total_fol,
            'followers_delta': total_delta,
            'profile_visits': total_visits,
        })

    # Demographics aggregation from latest snapshots carrying demographics JSON
    age_buckets = {}
    city_buckets = {}
    for snap in latest_curr.values():
        demo = snap.demographics if isinstance(snap.demographics, dict) else {}
        for item in demo.get('age_gender') or []:
            age = item.get('age')
            if not age:
                continue
            b = age_buckets.setdefault(age, {'age': age, 'female': 0.0, 'male': 0.0, 'count': 0})
            b['female'] += float(item.get('female') or 0)
            b['male'] += float(item.get('male') or 0)
            b['count'] += 1
        for city_item in demo.get('top_cities') or []:
            city = city_item.get('city')
            if not city:
                continue
            c = city_buckets.setdefault(city, {'city': city, 'count': 0})
            c['count'] += int(city_item.get('count') or 0)

    demographics_data = [
        {
            'age': v['age'],
            'female': round(v['female'] / max(1, v['count']), 1),
            'male': round(v['male'] / max(1, v['count']), 1),
        }
        for v in sorted(age_buckets.values(), key=lambda x: x['age'])
    ]

    total_city_pop = sum(c['count'] for c in city_buckets.values()) or 1
    top_cities = [
        {
            'city': c['city'],
            'count': c['count'],
            'pct': round((c['count'] / total_city_pop) * 100.0, 1),
        }
        for c in sorted(city_buckets.values(), key=lambda x: -x['count'])[:5]
    ]

    return {
        'kpis': {
            'combined_followers': combined_followers,
            'net_new_followers': net_new_followers,
            'followers_change_pct': format_pct_change(curr_for_matched, prev_followers)['delta'],
            'profile_visits': curr_profile_visits,
            'profile_visits_growth': format_pct_change(curr_profile_visits, prev_profile_visits)['delta'],
            'website_clicks': curr_clicks,
            'inbound_inquiries': curr_inquiries,
            'inbound_growth': format_pct_change(curr_inquiries, prev_inquiries)['delta'],
            'blended_ctr': f"{curr_ctr:.2f}%",
            'blended_ctr_growth': format_pct_change(curr_ctr, prev_ctr)['delta'],
        },
        'growth_data': growth_data,
        'demographics_data': demographics_data,
        'top_cities': top_cities,
    }


def build_analytics_payload(org: Organization, *, range_key='7d', start_str=None, end_str=None, account_id=None, platform=None, tag=''):
    """Compute filtered Summary cards (% change), Audience Growth, Top Posts, Post Analytics, and Account Analytics."""
    start_d, end_d, prev_start, prev_end, range_label = resolve_date_window(range_key, start_str, end_str)
    accounts_list = _filter_accounts(org, account_id=account_id, platform=platform)

    curr_snaps = _latest_post_snapshots_in_range(org, accounts_list, start_d, end_d, tag=tag)
    prev_snaps = _latest_post_snapshots_in_range(org, accounts_list, prev_start, prev_end, tag=tag)

    # Period totals are differences between snapshots, not sums of lifetime values.
    curr_agg = _aggregate_post_metrics(_period_delta_rows(org, accounts_list, start_d, curr_snaps))
    prev_agg = _aggregate_post_metrics(_period_delta_rows(org, accounts_list, prev_start, prev_snaps))

    likes_delta = format_pct_change(curr_agg['likes'], prev_agg['likes'])
    comments_delta = format_pct_change(curr_agg['comments'], prev_agg['comments'])
    impressions_delta = format_pct_change(curr_agg['impressions'], prev_agg['impressions'])
    reach_delta = format_pct_change(curr_agg['reach'], prev_agg['reach'])
    saves_delta = format_pct_change(curr_agg['saves'], prev_agg['saves'])
    shares_delta = format_pct_change(curr_agg['shares'], prev_agg['shares'])
    views_delta = format_pct_change(curr_agg['video_views'], prev_agg['video_views'])
    eng_delta = format_pct_change(curr_agg['engagement_rate'], prev_agg['engagement_rate'])

    summary_cards = [
        {
            'id': 'likes',
            'label': 'Likes',
            'value': curr_agg['likes'],
            'previous': prev_agg['likes'],
            **likes_delta,
        },
        {
            'id': 'comments',
            'label': 'Comments',
            'value': curr_agg['comments'],
            'previous': prev_agg['comments'],
            **comments_delta,
        },
        {
            'id': 'impressions',
            'label': 'Impressions',
            'value': curr_agg['impressions'],
            'previous': prev_agg['impressions'],
            **impressions_delta,
        },
        {
            'id': 'engagement_rate',
            'label': 'Engagement Rate',
            'value': curr_agg['engagement_rate'],
            'display_value': f"{curr_agg['engagement_rate']:.2f}%",
            'previous': prev_agg['engagement_rate'],
            **eng_delta,
        },
    ]

    # Top posts ranked by reach & total interactions
    serialized_posts = [_serialize_top_post_row(s) for s in curr_snaps]
    serialized_posts.sort(
        key=lambda p: (-(p['likes'] + p['comments'] + p['saves'] + p['shares']), -p['reach'], -p['impressions'])
    )

    # Also build daily timeline across snapshots in [start_d, end_d] (deduplicated per post/account/day)
    raw_daily_snaps = PostInsightSnapshot.objects.filter(
        organization=org,
        account_id__in=[a.id for a in accounts_list],
        snapshot_date__gte=start_d,
        snapshot_date__lte=end_d,
    ).select_related('post').order_by('snapshot_date', 'id')
    clean_tag = (tag or '').strip().lstrip('#').lower()

    dedup_daily = {}
    for s in raw_daily_snaps:
        dedup_daily[(s.post_id, s.account_id, s.snapshot_date)] = s

    daily_map = {}
    for s in dedup_daily.values():
        if clean_tag and s.post:
            p_tags = [str(t).lstrip('#').lower() for t in (s.post.tags or [])]
            p_loc = (s.post.location or '').lstrip('#').lower()
            if clean_tag not in p_tags and clean_tag not in p_loc:
                continue
        dkey = s.snapshot_date.isoformat()
        bucket = daily_map.setdefault(
            dkey,
            {'date': dkey, 'label': s.snapshot_date.strftime('%b %d'), 'reach': 0, 'impressions': 0, 'likes': 0, 'saves': 0, 'comments': 0, 'shares': 0, 'video_views': 0},
        )
        bucket['reach'] += int(s.reach or 0)
        bucket['impressions'] += int(s.impressions or 0)
        bucket['likes'] += int(s.likes or 0)
        bucket['saves'] += int(s.saves or 0)
        bucket['comments'] += int(s.comments or 0)
        bucket['shares'] += int(s.shares or 0)
        bucket['video_views'] += int(s.video_views or 0)

    timeline_data = [daily_map[k] for k in sorted(daily_map.keys())]

    # Content type breakdown (feed vs reel vs story)
    by_type = {}
    for p in serialized_posts:
        pt = p['post_type'] or 'feed'
        b = by_type.setdefault(pt, {'format': pt.title(), 'posts': 0, 'reach': 0, 'likes': 0, 'saves': 0, 'eng_sum': 0.0})
        b['posts'] += 1
        b['reach'] += p['reach']
        b['likes'] += p['likes']
        b['saves'] += p['saves']
        b['eng_sum'] += p['engagement_rate']

    format_breakdown = [
        {
            'format': v['format'],
            'posts': v['posts'],
            'reach': v['reach'],
            'likes': v['likes'],
            'saves': v['saves'],
            'avg_engagement': round(v['eng_sum'] / max(1, v['posts']), 2),
        }
        for v in by_type.values()
    ]

    account_section = _aggregate_account_analytics(org, accounts_list, start_d, end_d, prev_start, prev_end)

    return {
        'filters': {
            'range': range_key,
            'range_label': range_label,
            'start_date': start_d.isoformat(),
            'end_date': end_d.isoformat(),
            'prev_start_date': prev_start.isoformat(),
            'prev_end_date': prev_end.isoformat(),
            'account': (','.join(str(a) for a in account_id) if isinstance(account_id, (list, tuple, set))
                        else (str(account_id) if account_id else 'all')),
            'platform': str(platform) if platform else 'all',
            'tag': tag or '',
        },
        'available_tags': _collect_distinct_tags(org),
        'connected_accounts_count': len(accounts_list),
        'summary_cards': summary_cards,
        'post_totals': {
            **curr_agg,
            'reach_delta': reach_delta['delta'],
            'impressions_delta': impressions_delta['delta'],
            'saves_delta': saves_delta['delta'],
            'shares_delta': shares_delta['delta'],
            'video_views_delta': views_delta['delta'],
            'likes_delta': likes_delta['delta'],
            'comments_delta': comments_delta['delta'],
            'engagement_delta': eng_delta['delta'],
            'impressions_per_reach': round(curr_agg['impressions'] / curr_agg['reach'], 2) if curr_agg['reach'] > 0 else 0.0,
        },
        'timeline_data': timeline_data,
        'format_breakdown': format_breakdown,
        'top_posts': serialized_posts[:10],
        'leaderboard': serialized_posts,
        **account_section,
    }

