from celery import shared_task
from dateutil.parser import parse as parse_dt
import requests
from django.db import transaction
from django.utils import timezone

from apps.content.models import PostTarget
from apps.social_accounts.meta_service import GRAPH_API_BASE, graph_base
from apps.social_accounts.models import SocialAccount
from .best_time_service import _compute_historical_grid, _safe_zoneinfo
from .models import AccountInsightSnapshot, AudienceActivity, PostInsightSnapshot


def _fetch_meta_audience_grid(account: SocialAccount):
    """
    Pull Meta Graph API hourly audience online insights:
    - Instagram Business: `online_followers` (period=lifetime)
    - Facebook Page: `page_fans_online` (period=day)
    Returns ({(weekday, hour): normalized_score_0_100}, sample_days) or (None, 0) when unavailable.
    """
    if account.platform not in ('instagram', 'facebook') or account.status in ('expired', 'disconnected'):
        return None, 0

    raw_token = account.get_access_token()
    if not raw_token:
        return None, 0
    if account.token_expires_at and account.token_expires_at <= timezone.now():
        return None, 0

    ext_id = account.external_id or account.account_id
    if not ext_id:
        return None, 0

    if account.platform == 'instagram':
        metric = 'online_followers'
        period = 'lifetime'
    else:
        metric = 'page_fans_online'
        period = 'day'

    url = f"{graph_base(account)}/{ext_id}/insights"
    try:
        resp = requests.get(
            url,
            params={'metric': metric, 'period': period, 'access_token': raw_token},
            timeout=15,
        )
        if resp.status_code >= 400:
            return None, 0
        payload = resp.json()
    except Exception:
        return None, 0

    if not isinstance(payload, dict) or 'error' in payload:
        return None, 0

    series = payload.get('data') or []
    if not series or not isinstance(series, list):
        return None, 0

    values_list = (series[0] or {}).get('values') or []
    if not values_list:
        return None, 0

    tz = _safe_zoneinfo(account.timezone or 'UTC')
    buckets = {}
    day_samples = 0

    for entry in values_list:
        hourly_map = entry.get('value')
        if not isinstance(hourly_map, dict) or not hourly_map:
            continue

        end_time_str = entry.get('end_time')
        if end_time_str:
            try:
                end_dt = parse_dt(str(end_time_str)).astimezone(tz)
                wd = end_dt.weekday()
            except Exception:
                wd = timezone.now().astimezone(tz).weekday()
        else:
            wd = timezone.now().astimezone(tz).weekday()

        parsed_any = False
        for hr_key, raw_count in hourly_map.items():
            try:
                hr = int(hr_key)
                count_val = float(raw_count or 0.0)
            except (TypeError, ValueError):
                continue
            if 0 <= hr <= 23 and count_val >= 0:
                buckets.setdefault((wd, hr), []).append(count_val)
                parsed_any = True

        if parsed_any:
            day_samples += 1

    if not buckets:
        return None, 0

    averaged = {k: sum(v) / len(v) for k, v in buckets.items()}
    max_val = max(averaged.values(), default=0.0)
    if max_val <= 0:
        return None, 0

    normalized = {k: round((val / max_val) * 100.0, 2) for k, val in averaged.items()}
    return normalized, day_samples


def sync_audience_activity_for_account(account: SocialAccount) -> dict:
    """
    Sync AudienceActivity rows for a single SocialAccount:
    1. Try Meta online_followers / page_fans_online insight.
    2. If unavailable, compute scores from the account's own past post engagement by weekday & hour.
    """
    if not account:
        return {'success': False, 'source': 'none', 'slots_updated': 0, 'error': 'Account not found.'}

    meta_grid, day_samples = _fetch_meta_audience_grid(account)
    if meta_grid:
        source = 'meta_online_followers'
        grid = meta_grid
        sample_size = day_samples
    else:
        hist_grid, hist_samples = _compute_historical_grid(account, tz_name=account.timezone)
        if not hist_grid:
            return {
                'success': True,
                'account_id': account.id,
                'username': account.username,
                'source': 'none',
                'slots_updated': 0,
                'sample_size': 0,
            }
        source = 'historical_posts'
        grid = hist_grid
        sample_size = hist_samples

    slots_updated = 0
    with transaction.atomic():
        for wd in range(7):
            for hr in range(24):
                score = float(grid.get((wd, hr), 0.0))
                AudienceActivity.objects.update_or_create(
                    account=account,
                    weekday=wd,
                    hour=hr,
                    defaults={
                        'organization': account.organization,
                        'score': score,
                        'source': source,
                        'sample_size': sample_size,
                    },
                )
                slots_updated += 1

    return {
        'success': True,
        'account_id': account.id,
        'username': account.username,
        'source': source,
        'slots_updated': slots_updated,
        'sample_size': sample_size,
    }


@shared_task
def sync_audience_activity_task(account_id=None, organization_id=None):
    """
    Celery Beat task: syncs Instagram `online_followers` and Facebook `page_fans_online`
    into AudienceActivity (falling back cleanly to historical post engagement when unavailable).
    """
    qs = SocialAccount.objects.filter(is_active=True).exclude(status='disconnected').order_by('id')
    if account_id:
        qs = qs.filter(pk=account_id)
    if organization_id:
        qs = qs.filter(organization_id=organization_id)

    results = []
    for acc in qs.select_related('organization'):
        results.append(sync_audience_activity_for_account(acc))

    return {
        'accounts_processed': len(results),
        'results': results,
    }


def _safe_meta_get(url: str, params: dict) -> dict | None:
    try:
        resp = requests.get(url, params=params, timeout=15)
        if resp.status_code >= 400:
            return None
        data = resp.json()
        if isinstance(data, dict) and 'error' not in data:
            return data
    except Exception:
        return None
    return None


def _first_insights(url: str, base_params: dict, metric_sets: list[str], extra: dict | None = None) -> dict | None:
    """Try metric sets in order (newest Meta names first) and return the first answer.
    Meta rejects the whole request when one metric is unsupported, so older/newer API
    versions each get a set they accept."""
    for metrics in metric_sets:
        data = _safe_meta_get(url, {**base_params, **(extra or {}), 'metric': metrics})
        if data is not None:
            return data
    return None


def _extract_insights_metrics(payload: dict | None) -> dict:
    """Flatten Meta Graph insights `data: [{ name, values: [{ value }] }]` or total_value into {metric: int}."""
    out = {}
    if not payload or not isinstance(payload.get('data'), list):
        return out
    for item in payload['data']:
        name = item.get('name')
        if not name:
            continue
        if isinstance(item.get('total_value'), dict) and 'value' in item['total_value']:
            val = item['total_value']['value']
            if isinstance(val, (int, float)):
                out[name] = int(val)
            continue
        values = item.get('values') or []
        if values and isinstance(values[-1], dict):
            val = values[-1].get('value')
            if isinstance(val, (int, float)):
                out[name] = int(val)
    return out


def _parse_ig_demographics(account: SocialAccount, token: str) -> dict:
    ext_id = account.external_id or account.account_id
    age_gender_payload = _safe_meta_get(
        f"{graph_base(account)}/{ext_id}/insights",
        {
            'metric': 'follower_demographics',
            'period': 'lifetime',
            'metric_type': 'total_value',
            'breakdown': 'age,gender',
            'access_token': token,
        },
    )
    city_payload = _safe_meta_get(
        f"{graph_base(account)}/{ext_id}/insights",
        {
            'metric': 'follower_demographics',
            'period': 'lifetime',
            'metric_type': 'total_value',
            'breakdown': 'city',
            'access_token': token,
        },
    )

    age_gender_map = {}
    for item in (age_gender_payload or {}).get('data', []):
        breakdowns = (item.get('total_value') or {}).get('breakdowns') or []
        for bd in breakdowns:
            for row in bd.get('results') or []:
                dims = row.get('dimension_values') or []
                if len(dims) < 2:
                    continue
                age_lbl, gender_raw = str(dims[0]), str(dims[1]).upper()
                val = int(row.get('value') or 0)
                slot = age_gender_map.setdefault(age_lbl, {'age': age_lbl, 'female': 0, 'male': 0})
                if gender_raw == 'F':
                    slot['female'] += val
                elif gender_raw == 'M':
                    slot['male'] += val

    top_cities = []
    city_counts = []
    for item in (city_payload or {}).get('data', []):
        for bd in (item.get('total_value') or {}).get('breakdowns') or []:
            for row in bd.get('results') or []:
                dims = row.get('dimension_values') or []
                if not dims:
                    continue
                city_counts.append({'city': str(dims[0]), 'count': int(row.get('value') or 0)})

    total_city = sum(c['count'] for c in city_counts) or 1
    for c in sorted(city_counts, key=lambda x: -x['count'])[:5]:
        top_cities.append({
            'city': c['city'],
            'count': c['count'],
            'pct': round((c['count'] / total_city) * 100.0, 1),
        })

    return {
        'age_gender': [age_gender_map[k] for k in sorted(age_gender_map.keys())],
        'top_cities': top_cities,
    }


def sync_post_insights_for_account(account: SocialAccount) -> dict:
    """
    Pull live Meta Graph post insights (likes, comments, reach, impressions, saves, shares, video views)
    for published PostTargets belonging to `account` and store into PostInsightSnapshot.
    """
    if not account or account.platform not in ('instagram', 'facebook') or account.status in ('expired', 'disconnected'):
        return {'account_id': account.id if account else None, 'posts_synced': 0, 'skipped': True}

    token = account.get_access_token()
    if not token or (account.token_expires_at and account.token_expires_at <= timezone.now()):
        return {'account_id': account.id, 'posts_synced': 0, 'skipped': True, 'reason': 'missing_or_expired_token'}

    targets = list(
        PostTarget.objects.filter(account=account, status='published')
        .exclude(external_post_id='')
        .select_related('post', 'organization')
        .order_by('-published_at')[:50]
    )

    today = timezone.localdate()
    synced = 0

    for tgt in targets:
        ext_id = tgt.external_post_id
        likes = comments = reach = impressions = saves = shares = video_views = 0

        if account.platform == 'instagram':
            base = _safe_meta_get(
                f"{graph_base(account)}/{ext_id}",
                {'fields': 'like_count,comments_count,media_type,permalink', 'access_token': token},
            )
            if base:
                likes = int(base.get('like_count') or 0)
                comments = int(base.get('comments_count') or 0)
                if base.get('permalink') and not tgt.permalink:
                    tgt.permalink = base['permalink']
                    tgt.save(update_fields=['permalink'])

            # Since Apr 2025 Instagram reports "views" (impressions / plays / video_views were removed).
            ins = _first_insights(
                f"{graph_base(account)}/{ext_id}/insights", {'access_token': token},
                ['reach,saved,shares,views', 'reach,saved,shares', 'reach,impressions,saved,shares,plays', 'reach'],
            )
            metrics = _extract_insights_metrics(ins)
            reach = metrics.get('reach', 0)
            views = metrics.get('views', metrics.get('impressions', metrics.get('plays', 0)))
            impressions = views or reach
            saves = metrics.get('saved', 0)
            shares = metrics.get('shares', 0)
            is_video = str((base or {}).get('media_type', '')).upper() == 'VIDEO'
            video_views = metrics.get('plays') or metrics.get('video_views') or (views if is_video else 0)
        else:
            base = _safe_meta_get(
                f"{graph_base(account)}/{ext_id}",
                {'fields': 'likes.summary(true),comments.summary(true),shares', 'access_token': token},
            )
            if base:
                likes = int(((base.get('likes') or {}).get('summary') or {}).get('total_count') or 0)
                comments = int(((base.get('comments') or {}).get('summary') or {}).get('total_count') or 0)
                shares = int((base.get('shares') or {}).get('count') or 0)

            # Facebook replaced post_impressions* with "media view" metrics on Nov 15, 2025.
            ins = _first_insights(
                f"{graph_base(account)}/{ext_id}/insights", {'access_token': token},
                ['post_media_view,post_total_media_view_unique,post_video_views',
                 'post_media_view,post_total_media_view_unique',
                 'post_impressions,post_impressions_unique,post_video_views'],
            )
            metrics = _extract_insights_metrics(ins)
            impressions = metrics.get('post_media_view', metrics.get('post_impressions', 0))
            reach = metrics.get('post_total_media_view_unique', metrics.get('post_impressions_unique', impressions))
            video_views = metrics.get('post_video_views', 0)

        if base is None and ins is None:
            continue

        denom = impressions if impressions > 0 else reach
        eng_rate = round(((likes + comments + saves + shares) / denom) * 100.0, 2) if denom > 0 else 0.0

        PostInsightSnapshot.objects.update_or_create(
            post=tgt.post,
            account=account,
            snapshot_date=today,
            defaults={
                'organization': tgt.organization or account.organization,
                'post_target': tgt,
                'likes': likes,
                'comments': comments,
                'reach': reach,
                'impressions': impressions,
                'saves': saves,
                'shares': shares,
                'video_views': video_views,
                'engagement_rate': eng_rate,
            },
        )
        synced += 1

    return {'account_id': account.id, 'posts_synced': synced}


def sync_account_insights_for_account(account: SocialAccount) -> dict:
    """
    Pull live Meta Graph account insights (followers, profile visits, website clicks,
    reach, demographics) into AccountInsightSnapshot.
    """
    if not account or account.platform not in ('instagram', 'facebook') or account.status in ('expired', 'disconnected'):
        return {'account_id': account.id if account else None, 'synced': False}

    token = account.get_access_token()
    if not token or (account.token_expires_at and account.token_expires_at <= timezone.now()):
        return {'account_id': account.id, 'synced': False, 'reason': 'missing_or_expired_token'}

    ext_id = account.external_id or account.account_id
    today = timezone.localdate()

    followers_count = int(account.followers_count or 0)
    follows_count = int(account.follows_count or 0)
    media_count = int(account.media_count or 0)
    profile_visits = 0
    website_clicks = 0
    reach = 0
    impressions = 0
    demographics = {}

    if account.platform == 'instagram':
        prof = _safe_meta_get(
            f"{graph_base(account)}/{ext_id}",
            {'fields': 'followers_count,follows_count,media_count', 'access_token': token},
        )
        if prof:
            followers_count = int(prof.get('followers_count') or followers_count)
            follows_count = int(prof.get('follows_count') or follows_count)
            media_count = int(prof.get('media_count') or media_count)

        url = f"{graph_base(account)}/{ext_id}/insights"
        reach_ins = _first_insights(url, {'access_token': token, 'period': 'day'}, ['reach'])
        # profile_views / website_clicks / views need metric_type=total_value on current API versions
        totals_ins = _first_insights(
            url, {'access_token': token, 'period': 'day', 'metric_type': 'total_value'},
            ['views,profile_views,website_clicks', 'profile_views,website_clicks', 'profile_views'],
        )
        metrics = {**_extract_insights_metrics(reach_ins), **_extract_insights_metrics(totals_ins)}
        reach = metrics.get('reach', 0)
        impressions = metrics.get('views', reach)
        profile_visits = metrics.get('profile_views', 0)
        website_clicks = metrics.get('website_clicks', 0)
        demographics = _parse_ig_demographics(account, token)
    else:
        prof = _safe_meta_get(
            f"{graph_base(account)}/{ext_id}",
            {'fields': 'followers_count,fan_count', 'access_token': token},
        )
        if prof:
            followers_count = int(prof.get('followers_count') or prof.get('fan_count') or followers_count)

        ins = _first_insights(
            f"{graph_base(account)}/{ext_id}/insights", {'access_token': token, 'period': 'day'},
            ['page_media_view,page_total_media_view_unique,page_views_total',
             'page_media_view,page_views_total', 'page_views_total',
             'page_impressions,page_views_total,page_impressions_unique'],
        )
        metrics = _extract_insights_metrics(ins)
        impressions = metrics.get('page_media_view', metrics.get('page_impressions', 0))
        reach = metrics.get('page_total_media_view_unique', metrics.get('page_impressions_unique', impressions))
        profile_visits = metrics.get('page_views_total', 0)

    prev_snap = (
        AccountInsightSnapshot.objects.filter(account=account, snapshot_date__lt=today)
        .order_by('-snapshot_date', '-snapshot_at')
        .first()
    )
    followers_delta = (followers_count - prev_snap.followers_count) if prev_snap else 0

    recent_rates = list(
        PostInsightSnapshot.objects.filter(account=account)
        .order_by('-snapshot_date')[:20]
        .values_list('engagement_rate', flat=True)
    )
    blended_eng = round(sum(recent_rates) / len(recent_rates), 2) if recent_rates else 0.0

    account.followers_count = followers_count
    account.follows_count = follows_count
    account.media_count = media_count
    account.save(update_fields=['followers_count', 'follows_count', 'media_count', 'last_synced_at'])

    AccountInsightSnapshot.objects.update_or_create(
        account=account,
        snapshot_date=today,
        defaults={
            'organization': account.organization,
            'followers_count': followers_count,
            'followers_delta': followers_delta,
            'profile_visits': profile_visits,
            'website_clicks': website_clicks,
            'reach': reach,
            'impressions': impressions,
            'engagement_rate': blended_eng,
            'demographics': demographics,
        },
    )
    return {
        'account_id': account.id,
        'synced': True,
        'followers_count': followers_count,
        'profile_visits': profile_visits,
    }


@shared_task
def sync_all_insights_task(account_id=None, organization_id=None):
    """
    Periodic Celery task: pulls Meta Account insights, Post insights, and AudienceActivity
    into PostgreSQL snapshot tables.
    """
    qs = SocialAccount.objects.filter(is_active=True).exclude(status='disconnected').order_by('id')
    if account_id:
        qs = qs.filter(pk=account_id)
    if organization_id:
        qs = qs.filter(organization_id=organization_id)

    account_results = []
    for acc in qs.select_related('organization'):
        acc_res = sync_account_insights_for_account(acc)
        post_res = sync_post_insights_for_account(acc)
        aud_res = sync_audience_activity_for_account(acc)
        account_results.append({
            'account_id': acc.id,
            'username': acc.username,
            'account_insights': acc_res,
            'post_insights': post_res,
            'audience_activity': {'source': aud_res.get('source'), 'slots_updated': aud_res.get('slots_updated')},
        })

    return {
        'accounts_processed': len(account_results),
        'results': account_results,
    }

