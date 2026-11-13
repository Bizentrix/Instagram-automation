from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import Organization, TeamMember, UserProfile
from apps.analytics.models import AccountInsightSnapshot, AudienceActivity, PostInsightSnapshot
from apps.analytics.tasks import sync_all_insights_task, sync_audience_activity_for_account, sync_audience_activity_task
from apps.content.models import Post, PostTarget
from apps.social_accounts.models import SocialAccount


def _mock_insights_response(payload, status_code=200):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    return resp


class Step5BestTimeToPostTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='BestTime Agency', slug='besttime-agency')
        self.user = User.objects.create_user(username='bt_owner', email='bt@example.com', password='Password123!')
        UserProfile.objects.create(user=self.user, organization=self.org, role='Owner')
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')

        self.other_org = Organization.objects.create(name='Other Org BT', slug='other-org-bt')
        self.other_user = User.objects.create_user(username='bt_other', email='bto@example.com', password='Password123!')
        UserProfile.objects.create(user=self.other_user, organization=self.other_org, role='Owner')
        TeamMember.objects.create(organization=self.other_org, user=self.other_user, role='owner')

        self.ig_acc = SocialAccount.objects.create(
            organization=self.org,
            platform='instagram',
            account_id='ig_bt_001',
            external_id='ig_bt_001',
            username='@peak_ig',
            access_token='EAAG_VALID_IG',
            token_expires_at=timezone.now() + timedelta(days=30),
            timezone='UTC',
            status='active',
            is_active=True,
        )
        self.fb_acc = SocialAccount.objects.create(
            organization=self.org,
            platform='facebook',
            account_id='fb_bt_002',
            external_id='fb_bt_002',
            username='Peak FB Page',
            access_token='EAAG_VALID_FB',
            token_expires_at=timezone.now() + timedelta(days=30),
            timezone='UTC',
            status='active',
            is_active=True,
        )

    def test_celery_task_pulls_instagram_online_followers_and_facebook_page_fans_online(self):
        ig_payload = {
            'data': [{
                'name': 'online_followers',
                'period': 'lifetime',
                'values': [
                    {
                        'end_time': '2026-11-04T08:00:00+0000',  # Wednesday (weekday 2)
                        'value': {'9': 200, '18': 1000, '20': 600},
                    },
                    {
                        'end_time': '2026-11-06T08:00:00+0000',  # Friday (weekday 4)
                        'value': {'12': 850, '18': 500},
                    },
                ],
            }]
        }
        fb_payload = {
            'data': [{
                'name': 'page_fans_online',
                'period': 'day',
                'values': [
                    {
                        'end_time': '2026-11-05T08:00:00+0000',  # Thursday (weekday 3)
                        'value': {'10': 300, '14': 750},
                    },
                ],
            }]
        }

        with patch('apps.analytics.tasks.requests.get') as mock_get:
            def _dispatch(url, **kwargs):
                if 'ig_bt_001' in url:
                    return _mock_insights_response(ig_payload)
                return _mock_insights_response(fb_payload)

            mock_get.side_effect = _dispatch
            summary = sync_audience_activity_task(organization_id=self.org.id)

        self.assertEqual(summary['accounts_processed'], 2)
        self.assertEqual(AudienceActivity.objects.filter(account=self.ig_acc).count(), 7 * 24)
        self.assertEqual(AudienceActivity.objects.filter(account=self.fb_acc).count(), 7 * 24)

        peak_ig_cell = AudienceActivity.objects.get(account=self.ig_acc, weekday=2, hour=18)
        self.assertEqual(peak_ig_cell.score, 100.0)
        self.assertEqual(peak_ig_cell.source, 'meta_online_followers')

        self.client.force_authenticate(user=self.user)
        res = self.client.get(f'/api/analytics/best-time/?account={self.ig_acc.id}&tz=UTC')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data['has_data'])
        self.assertEqual(res.data['source'], 'meta_online_followers')
        self.assertEqual(len(res.data['heatmap']), 7)
        self.assertEqual(len(res.data['heatmap'][0]['hours']), 24)
        self.assertEqual(len(res.data['top_slots']), 3)
        self.assertEqual(res.data['top_slots'][0]['weekday'], 2)
        self.assertEqual(res.data['top_slots'][0]['hour'], 18)
        self.assertEqual(res.data['top_slots'][1]['weekday'], 4)
        self.assertEqual(res.data['top_slots'][1]['hour'], 12)
        self.assertEqual(res.data['best_day'], 'Wednesday')
        self.assertIn('instagram', res.data['platform_summary'])
        self.assertIn('facebook', res.data['platform_summary'])

    def test_fallback_computes_from_historical_post_engagement_when_meta_unavailable(self):
        # Historical post snapshots on Monday 10:00 UTC and Sunday 20:00 UTC
        mon_10 = datetime(2026, 11, 2, 10, 0, tzinfo=ZoneInfo('UTC'))  # Monday (0)
        sun_20 = datetime(2026, 11, 8, 20, 0, tzinfo=ZoneInfo('UTC'))  # Sunday (6)
        p1 = Post.objects.create(organization=self.org, author=self.user, title='High Hit', caption_text='A', scheduled_at=sun_20, status='published')
        p2 = Post.objects.create(organization=self.org, author=self.user, title='Mid Hit', caption_text='B', scheduled_at=mon_10, status='published')
        PostInsightSnapshot.objects.create(organization=self.org, post=p1, account=self.ig_acc, likes=400, comments=50, saves=80, shares=40)
        PostInsightSnapshot.objects.create(organization=self.org, post=p2, account=self.ig_acc, likes=100, comments=10, saves=10, shares=5)

        with patch('apps.analytics.tasks.requests.get') as mock_get:
            mock_get.return_value = _mock_insights_response({'error': {'message': 'Not enough followers', 'code': 10}}, status_code=400)
            sync_res = sync_audience_activity_for_account(self.ig_acc)

        self.assertEqual(sync_res['source'], 'historical_posts')
        self.assertEqual(sync_res['slots_updated'], 7 * 24)
        top_row = AudienceActivity.objects.get(account=self.ig_acc, weekday=6, hour=20)
        self.assertEqual(top_row.score, 100.0)
        self.assertEqual(top_row.source, 'historical_posts')

        self.client.force_authenticate(user=self.user)
        res = self.client.get(f'/api/analytics/best-time/?account={self.ig_acc.id}&tz=UTC')
        self.assertEqual(res.data['best_day'], 'Sunday')
        self.assertEqual(res.data['top_slots'][0]['hour'], 20)

    def test_best_time_auth_org_isolation_and_manual_post_sync(self):
        unauth = self.client.get('/api/analytics/best-time/')
        self.assertEqual(unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.other_user)
        cross_tenant = self.client.get(f'/api/analytics/best-time/?account={self.ig_acc.id}')
        self.assertEqual(cross_tenant.status_code, status.HTTP_404_NOT_FOUND)

        self.client.force_authenticate(user=self.user)
        with patch('apps.analytics.tasks.requests.get') as mock_get:
            mock_get.return_value = _mock_insights_response({
                'data': [{'name': 'online_followers', 'values': [{'end_time': '2026-11-06T08:00:00+0000', 'value': {'15': 500, '19': 250}}]}]
            })
            sync_post = self.client.post('/api/analytics/best-time/', {'account': self.ig_acc.id, 'tz': 'UTC'}, format='json')

        self.assertEqual(sync_post.status_code, status.HTTP_200_OK)
        self.assertEqual(sync_post.data['best_day'], 'Friday')
        self.assertEqual(sync_post.data['top_slots'][0]['hour'], 15)


class Step6AnalyticsSyncAndQueriesTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Analytics Org', slug='analytics-org')
        self.user = User.objects.create_user(username='an_owner', email='an@example.com', password='Password123!')
        UserProfile.objects.create(user=self.user, organization=self.org, role='Owner')
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')

        self.other_org = Organization.objects.create(name='Other Analytics Org', slug='other-an-org')
        self.other_user = User.objects.create_user(username='an_other', email='ano@example.com', password='Password123!')
        UserProfile.objects.create(user=self.other_user, organization=self.other_org, role='Owner')
        TeamMember.objects.create(organization=self.other_org, user=self.other_user, role='owner')

        self.ig_acc = SocialAccount.objects.create(
            organization=self.org,
            platform='instagram',
            account_id='ig_an_100',
            external_id='ig_an_100',
            username='studio_ig',
            access_token='EAAG_VALID_IG',
            token_expires_at=timezone.now() + timedelta(days=30),
            timezone='UTC',
            followers_count=12000,
            status='active',
            is_active=True,
        )
        self.fb_acc = SocialAccount.objects.create(
            organization=self.org,
            platform='facebook',
            account_id='fb_an_200',
            external_id='fb_an_200',
            username='Studio FB',
            access_token='EAAG_VALID_FB',
            token_expires_at=timezone.now() + timedelta(days=30),
            timezone='UTC',
            followers_count=8000,
            status='active',
            is_active=True,
        )

    def test_celery_sync_pulls_post_and_account_insights_into_snapshots(self):
        post_ig = Post.objects.create(
            organization=self.org,
            author=self.user,
            title='Launch Reel',
            caption_text='New launch!',
            post_type='reel',
            status='published',
            tags=['Launch'],
        )
        PostTarget.objects.create(
            organization=self.org,
            post=post_ig,
            account=self.ig_acc,
            status='published',
            external_post_id='ig_media_901',
            published_at=timezone.now() - timedelta(days=1),
        )
        post_fb = Post.objects.create(
            organization=self.org,
            author=self.user,
            title='Case Study',
            caption_text='Deep dive',
            post_type='feed',
            status='published',
            tags=['CaseStudy'],
        )
        PostTarget.objects.create(
            organization=self.org,
            post=post_fb,
            account=self.fb_acc,
            status='published',
            external_post_id='fb_post_801',
            published_at=timezone.now() - timedelta(days=1),
        )

        with patch('apps.analytics.tasks.requests.get') as mock_get:
            def _meta_mock(url, params=None, **kwargs):
                params = params or {}
                metric = params.get('metric', '')
                breakdown = params.get('breakdown', '')

                # Instagram account endpoints
                if '/ig_an_100/insights' in url:
                    if breakdown == 'age,gender':
                        return _mock_insights_response({
                            'data': [{
                                'name': 'follower_demographics',
                                'total_value': {
                                    'breakdowns': [{
                                        'results': [
                                            {'dimension_values': ['25-34', 'F'], 'value': 420},
                                            {'dimension_values': ['25-34', 'M'], 'value': 310},
                                        ]
                                    }]
                                },
                            }]
                        })
                    if breakdown == 'city':
                        return _mock_insights_response({
                            'data': [{
                                'name': 'follower_demographics',
                                'total_value': {'breakdowns': [{'results': [{'dimension_values': ['New York, NY'], 'value': 640}]}]},
                            }]
                        })
                    if 'online_followers' in metric:
                        return _mock_insights_response({'data': []})
                    return _mock_insights_response({
                        'data': [
                            {'name': 'reach', 'values': [{'value': 4500}]},
                            {'name': 'profile_views', 'values': [{'value': 320}]},
                            {'name': 'website_clicks', 'values': [{'value': 64}]},
                            {'name': 'impressions', 'values': [{'value': 5200}]},
                        ]
                    })
                if '/ig_an_100' in url:
                    return _mock_insights_response({'followers_count': 12500, 'follows_count': 240, 'media_count': 55})

                # Instagram post endpoints
                if '/ig_media_901/insights' in url:
                    return _mock_insights_response({
                        'data': [
                            {'name': 'reach', 'values': [{'value': 3000}]},
                            {'name': 'impressions', 'values': [{'value': 3600}]},
                            {'name': 'saved', 'values': [{'value': 150}]},
                            {'name': 'shares', 'values': [{'value': 75}]},
                            {'name': 'plays', 'values': [{'value': 4100}]},
                        ]
                    })
                if '/ig_media_901' in url:
                    return _mock_insights_response({'like_count': 500, 'comments_count': 45, 'permalink': 'https://instagram.com/p/abc/'})

                # Facebook account endpoints
                if '/fb_an_200/insights' in url:
                    if 'page_fans_online' in metric:
                        return _mock_insights_response({'data': []})
                    return _mock_insights_response({
                        'data': [
                            {'name': 'page_impressions', 'values': [{'value': 2100}]},
                            {'name': 'page_impressions_unique', 'values': [{'value': 1800}]},
                            {'name': 'page_views_total', 'values': [{'value': 190}]},
                        ]
                    })
                if '/fb_an_200' in url:
                    return _mock_insights_response({'followers_count': 8150, 'fan_count': 8150})

                # Facebook post endpoints
                if '/fb_post_801/insights' in url:
                    return _mock_insights_response({
                        'data': [
                            {'name': 'post_impressions', 'values': [{'value': 1400}]},
                            {'name': 'post_impressions_unique', 'values': [{'value': 1100}]},
                            {'name': 'post_video_views', 'values': [{'value': 200}]},
                        ]
                    })
                if '/fb_post_801' in url:
                    return _mock_insights_response({
                        'likes': {'summary': {'total_count': 120}},
                        'comments': {'summary': {'total_count': 18}},
                        'shares': {'count': 22},
                    })
                return _mock_insights_response({})

            mock_get.side_effect = _meta_mock
            res = sync_all_insights_task(organization_id=self.org.id)

        self.assertEqual(res['accounts_processed'], 2)
        ig_snap = AccountInsightSnapshot.objects.get(account=self.ig_acc)
        self.assertEqual(ig_snap.followers_count, 12500)
        self.assertEqual(ig_snap.profile_visits, 320)
        self.assertEqual(ig_snap.demographics['age_gender'][0]['female'], 420)
        self.assertEqual(ig_snap.demographics['top_cities'][0]['city'], 'New York, NY')

        ig_post_snap = PostInsightSnapshot.objects.get(post=post_ig, account=self.ig_acc)
        self.assertEqual(ig_post_snap.likes, 500)
        self.assertEqual(ig_post_snap.comments, 45)
        self.assertEqual(ig_post_snap.reach, 3000)
        self.assertEqual(ig_post_snap.impressions, 3600)
        self.assertEqual(ig_post_snap.saves, 150)
        self.assertEqual(ig_post_snap.shares, 75)
        self.assertEqual(ig_post_snap.video_views, 4100)

        fb_post_snap = PostInsightSnapshot.objects.get(post=post_fb, account=self.fb_acc)
        self.assertEqual(fb_post_snap.likes, 120)
        self.assertEqual(fb_post_snap.impressions, 1400)

    @patch('django.utils.timezone.localdate', return_value=date(2026, 11, 15))
    def test_analytics_filters_date_chips_channel_tag_pct_change_and_export(self, _mock_localdate):
        today = timezone.localdate()
        first_this_month = today.replace(day=1)
        last_month_day = first_this_month - timedelta(days=20)

        p_launch = Post.objects.create(organization=self.org, author=self.user, title='Launch Video', caption_text='Hi', post_type='reel', tags=['Launch'])
        p_evergreen = Post.objects.create(organization=self.org, author=self.user, title='Evergreen Tip', caption_text='Tip', post_type='feed', tags=['Evergreen'])
        p_old = Post.objects.create(organization=self.org, author=self.user, title='Last Month Post', caption_text='Old', post_type='feed', tags=['Launch'])

        # Current 7d snapshots
        PostInsightSnapshot.objects.create(
            organization=self.org, post=p_launch, account=self.ig_acc,
            likes=300, comments=30, reach=2000, impressions=2500, saves=50, shares=20, video_views=1200,
            snapshot_date=today - timedelta(days=1),
        )
        PostInsightSnapshot.objects.create(
            organization=self.org, post=p_evergreen, account=self.fb_acc,
            likes=100, comments=10, reach=800, impressions=1000, saves=10, shares=5,
            snapshot_date=today - timedelta(days=2),
        )
        # Previous 7d period snapshot (today - 10d) for % change check on likes (400 vs 200 -> +100.0%)
        PostInsightSnapshot.objects.create(
            organization=self.org, post=p_evergreen, account=self.ig_acc,
            likes=200, comments=20, reach=1500, impressions=2000, saves=25, shares=15,
            snapshot_date=today - timedelta(days=10),
        )
        # Last month snapshot
        PostInsightSnapshot.objects.create(
            organization=self.org, post=p_old, account=self.ig_acc,
            likes=777, comments=55, reach=5000, impressions=6000, saves=80, shares=30,
            snapshot_date=last_month_day,
        )

        AccountInsightSnapshot.objects.create(
            organization=self.org, account=self.ig_acc,
            followers_count=12400, followers_delta=200, profile_visits=310, impressions=5000,
            demographics={'age_gender': [{'age': '25-34', 'female': 60, 'male': 40}], 'top_cities': [{'city': 'London', 'count': 500, 'pct': 50.0}]},
            snapshot_date=today - timedelta(days=1),
        )

        self.client.force_authenticate(user=self.user)

        # 1. Summary 7d across all accounts -> likes 400 vs prev 200 (+100.0%)
        res_7d = self.client.get('/api/analytics/summary/?range=7d')
        self.assertEqual(res_7d.status_code, 200)
        cards = {c['id']: c for c in res_7d.data['summary_cards']}
        self.assertEqual(cards['likes']['value'], 400)
        self.assertEqual(cards['likes']['delta'], '+100.0%')
        self.assertEqual(cards['impressions']['value'], 3500)

        # 2. Tag filter narrows to 'Launch' only -> likes 300
        res_tag = self.client.get('/api/analytics/summary/?range=7d&tag=Launch')
        cards_tag = {c['id']: c for c in res_tag.data['summary_cards']}
        self.assertEqual(cards_tag['likes']['value'], 300)

        # 3. Channel filter narrows to fb_acc only -> likes 100
        res_fb = self.client.get(f'/api/analytics/top-posts/?range=7d&account={self.fb_acc.id}')
        self.assertEqual(res_fb.status_code, 200)
        self.assertEqual(len(res_fb.data['top_posts']), 1)
        self.assertEqual(res_fb.data['top_posts'][0]['account_handle'], '@Studio FB')

        # 4. Last Month date chip + Custom range
        res_last_month = self.client.get('/api/analytics/summary/?range=last_month')
        cards_lm = {c['id']: c for c in res_last_month.data['summary_cards']}
        self.assertEqual(cards_lm['likes']['value'], 777)

        res_custom = self.client.get(
            f"/api/analytics/accounts/?range=custom&start={(today - timedelta(days=2)).isoformat()}&end={today.isoformat()}"
        )
        self.assertEqual(res_custom.status_code, 200)
        self.assertEqual(res_custom.data['top_posts'][0]['account_handle'], '@studio_ig')
        self.assertEqual(res_custom.data['demographics_data'][0]['age'], '25-34')
        self.assertEqual(res_custom.data['top_cities'][0]['city'], 'London')

        # 5. Growth & Post Analytics endpoints
        res_growth = self.client.get('/api/analytics/growth/?range=7d')
        self.assertEqual(res_growth.status_code, 200)
        self.assertEqual(len(res_growth.data['growth_data']), 1)

        res_posts = self.client.get(f'/api/analytics/posts/?range=7d&account={self.ig_acc.id}')
        self.assertEqual(res_posts.status_code, 200)
        self.assertEqual(res_posts.data['post_totals']['likes'], 300)
        self.assertEqual(res_posts.data['leaderboard'][0]['account_handle'], '@studio_ig')

        # 6. Export CSV & XLSX honor filters
        csv_res = self.client.get('/api/analytics/export/?export_format=csv&range=7d&tag=Launch')
        self.assertEqual(csv_res.status_code, 200)
        csv_body = csv_res.content.decode('utf-8')
        self.assertIn('Launch Video', csv_body)
        self.assertNotIn('Evergreen Tip', csv_body)

        xlsx_res = self.client.get('/api/analytics/export/?export_format=xlsx&range=30d')
        self.assertEqual(xlsx_res.status_code, 200)
        self.assertIn('spreadsheetml', xlsx_res['Content-Type'])

        # 7. Tenant isolation & Auth enforcement
        self.client.force_authenticate(user=self.other_user)
        self.assertEqual(self.client.get(f'/api/analytics/summary/?account={self.ig_acc.id}').status_code, 404)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get('/api/analytics/summary/').status_code, 401)


