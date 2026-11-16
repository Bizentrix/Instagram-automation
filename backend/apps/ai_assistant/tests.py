import json
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import BrandVoiceSettings, Organization, TeamMember, UserProfile
from apps.ai_assistant.models import AIInsight
from apps.analytics.models import AccountInsightSnapshot, AudienceActivity, PostInsightSnapshot
from apps.comments.models import Comment
from apps.content.models import Post, PostTarget
from apps.social_accounts.models import SocialAccount

User = get_user_model()


def _fake_gemini_insights_response(tag_prefix='Initial'):
    payload = {
        'positive_momentum': [
            {
                'title': f'{tag_prefix} Short-Form Reels Surge',
                'desc': 'Reels under 30s generated 3,200 reach and strong save velocity.',
                'delta': '+28% engagement',
                'category': 'content',
                'impact': 'high',
            },
        ],
        'bottlenecks': [
            {
                'title': f'{tag_prefix} Late Evening Reach Lag',
                'desc': 'Static feed posts lagged on reach compared with peak slots.',
                'delta': '-14% reach lag',
                'category': 'timing',
                'impact': 'medium',
            },
        ],
        'recommendations': [
            {
                'title': f'{tag_prefix} Prioritize Wednesday 6 PM Reels',
                'desc': 'Publish Reels during your peak Wednesday 6:00 PM audience window.',
                'priority': 'high',
                'category': 'timing',
            },
            {
                'title': 'Turn High-Save Tips Into 4:5 Carousels',
                'desc': 'Convert top questions from inquiry comments into educational carousels.',
                'priority': 'high',
                'category': 'content',
            },
        ],
        'content_ideas': [
            {
                'id': 1,
                'title': f'{tag_prefix} 3 Workflow Shortcuts Concept',
                'format': 'Reel (9:16 • 25s)',
                'hook': '"Stop spending 2 hours scheduling posts manually..."',
                'caption_draft': 'Stop spending 2 hours scheduling posts manually. Save this 3-step workflow.',
                'expectedLift': '+32% Reach',
                'category': 'Content Strategy',
                'impact': 'high',
            },
            {
                'id': 2,
                'title': 'Behind the Analytics Audit',
                'format': 'Carousel (4:5 • 5 slides)',
                'hook': '"What 30 days of engagement data taught us"',
                'caption_draft': 'What 30 days of engagement data actually revealed — swipe for slide 4.',
                'expectedLift': '+40% Saves',
                'category': 'Content Strategy',
                'impact': 'high',
            },
            {
                'id': 3,
                'title': 'FAQ Deep Dive',
                'format': 'Reel (9:16 • 30s)',
                'hook': '"Answering your top question this week"',
                'caption_draft': 'Answering your top question from comments today.',
                'expectedLift': '+21% Engagement',
                'category': 'Timing & Cadence',
                'impact': 'medium',
            },
        ],
    }
    resp = MagicMock()
    resp.text = json.dumps(payload)
    return resp


class Step7AIInsightsTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(
            name='Insights Agency',
            slug='insights-agency',
            brand_voice='Crisp, analytical creator coach',
        )
        self.other_org = Organization.objects.create(
            name='Other Agency',
            slug='other-agency',
        )
        self.user = User.objects.create_user(
            username='insights_owner',
            email='insights@example.com',
            password='Password123!',
        )
        self.other_user = User.objects.create_user(
            username='other_insights_owner',
            email='other_insights@example.com',
            password='Password123!',
        )
        UserProfile.objects.create(user=self.user, organization=self.org, role='Owner')
        UserProfile.objects.create(user=self.other_user, organization=self.other_org, role='Owner')
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')
        TeamMember.objects.create(organization=self.other_org, user=self.other_user, role='owner')

        BrandVoiceSettings.objects.create(
            organization=self.org,
            brand_prompt='Bold, tactical agency strategist.',
            tone='Educational',
            target_audience='SaaS marketing teams',
        )

        self.ig_acc = SocialAccount.objects.create(
            organization=self.org,
            platform='instagram',
            account_id='ig_ai_101',
            external_id='ig_ai_101',
            username='studio_ai',
            display_name='Studio AI',
            status='active',
            is_active=True,
            followers_count=15400,
        )
        self.fb_acc = SocialAccount.objects.create(
            organization=self.org,
            platform='facebook',
            account_id='fb_ai_202',
            external_id='fb_ai_202',
            username='Studio FB',
            display_name='Studio FB',
            status='active',
            is_active=True,
            followers_count=6200,
        )

        self.client = APIClient()
        self.other_client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.other_client.force_authenticate(user=self.other_user)

    @patch('django.utils.timezone.localdate', return_value=date(2026, 11, 15))
    def test_post_insights_sends_analytics_caches_by_account_and_range_and_refreshes(self, _mock_date):
        today = date(2026, 11, 15)
        post = Post.objects.create(
            organization=self.org,
            author=self.user,
            title='30s Hook Reel',
            caption_text='Hook breakdown',
            post_type='reel',
            status='published',
            tags=['Reels'],
        )
        target = PostTarget.objects.create(
            organization=self.org,
            post=post,
            account=self.ig_acc,
            status='published',
            external_post_id='ig_media_99',
        )
        PostInsightSnapshot.objects.create(
            organization=self.org,
            post=post,
            post_target=target,
            account=self.ig_acc,
            likes=420,
            comments=36,
            reach=3200,
            impressions=3900,
            saves=95,
            shares=40,
            video_views=2800,
            engagement_rate=15.15,
            snapshot_date=today - timedelta(days=2),
        )
        AccountInsightSnapshot.objects.create(
            organization=self.org,
            account=self.ig_acc,
            followers_count=15400,
            followers_delta=210,
            profile_visits=480,
            website_clicks=64,
            reach=9200,
            impressions=12400,
            snapshot_date=today - timedelta(days=1),
        )
        AudienceActivity.objects.create(
            organization=self.org,
            account=self.ig_acc,
            weekday=2,
            hour=18,
            score=98.0,
            source='meta_online_followers',
        )
        Comment.objects.create(
            organization=self.org,
            social_account=self.ig_acc,
            platform_comment_id='c_ai_1',
            author_name='Maya',
            content='How did you film slide 2?',
            sentiment='inquiry',
            status='unread',
        )

        # GET before any generation returns uncached empty shape with real analytics snapshot count
        get_empty = self.client.get(f'/api/ai/insights/?account={self.ig_acc.id}&range=30d')
        self.assertEqual(get_empty.status_code, status.HTTP_200_OK)
        self.assertFalse(get_empty.data['has_cached'])
        self.assertEqual(get_empty.data['posts_analyzed'], 1)

        fake_client = MagicMock()
        fake_client.models.generate_content.side_effect = [
            _fake_gemini_insights_response('Initial'),
            _fake_gemini_insights_response('Refreshed'),
            _fake_gemini_insights_response('SevenDay'),
        ]

        with patch('apps.ai_assistant.gemini_service.get_gemini_client', return_value=fake_client):
            # 1. First POST generates insights from real aggregated analytics and caches in AIInsight
            res1 = self.client.post(
                '/api/ai/insights/',
                {'account': self.ig_acc.id, 'range': '30d'},
                format='json',
            )
            self.assertEqual(res1.status_code, status.HTTP_200_OK)
            self.assertFalse(res1.data['cached'])
            self.assertEqual(res1.data['posts_analyzed'], 1)
            self.assertEqual(res1.data['account_handle'], '@studio_ai')
            self.assertEqual(res1.data['positive_momentum'][0]['title'], 'Initial Short-Form Reels Surge')
            self.assertGreaterEqual(len(res1.data['bottlenecks']), 1)
            self.assertGreaterEqual(len(res1.data['recommendations']), 1)
            self.assertEqual(len(res1.data['content_ideas']), 3)
            self.assertEqual(fake_client.models.generate_content.call_count, 1)

            # Assert real PostgreSQL context + brand voice were sent to Gemini
            _, gen_kwargs = fake_client.models.generate_content.call_args_list[0]
            prompt_sent = gen_kwargs['contents']
            self.assertIn('30s Hook Reel', prompt_sent)
            self.assertIn('@studio_ai', prompt_sent)
            self.assertIn('Wednesday', prompt_sent)
            self.assertIn('Bold, tactical agency strategist.', prompt_sent)

            self.assertEqual(AIInsight.objects.filter(organization=self.org, account=self.ig_acc).count(), 1)

            # 2. Repeat POST with same account + range hits AIInsight cache without calling Gemini
            res2 = self.client.post(
                '/api/ai/insights/',
                {'account': self.ig_acc.id, 'range': '30d'},
                format='json',
            )
            self.assertEqual(res2.status_code, status.HTTP_200_OK)
            self.assertTrue(res2.data['cached'])
            self.assertEqual(res2.data['positive_momentum'][0]['title'], 'Initial Short-Form Reels Surge')
            self.assertEqual(fake_client.models.generate_content.call_count, 1)

            # GET also hits the cached row
            get_cached = self.client.get(f'/api/ai/insights/?account={self.ig_acc.id}&range=30d')
            self.assertTrue(get_cached.data['has_cached'])
            self.assertTrue(get_cached.data['cached'])

            # 3. Refresh=True regenerates via Gemini and updates AIInsight in place
            res3 = self.client.post(
                '/api/ai/insights/',
                {'account': self.ig_acc.id, 'range': '30d', 'refresh': True},
                format='json',
            )
            self.assertEqual(res3.status_code, status.HTTP_200_OK)
            self.assertFalse(res3.data['cached'])
            self.assertEqual(res3.data['positive_momentum'][0]['title'], 'Refreshed Short-Form Reels Surge')
            self.assertEqual(fake_client.models.generate_content.call_count, 2)
            self.assertEqual(AIInsight.objects.filter(organization=self.org, account=self.ig_acc).count(), 1)

            # 4. Different date range (`7d`) maintains its own separate cache entry
            res_7d = self.client.post(
                '/api/ai/insights/',
                {'account': self.ig_acc.id, 'range': '7d'},
                format='json',
            )
            self.assertEqual(res_7d.status_code, status.HTTP_200_OK)
            self.assertFalse(res_7d.data['cached'])
            self.assertEqual(res_7d.data['positive_momentum'][0]['title'], 'SevenDay Short-Form Reels Surge')
            self.assertEqual(fake_client.models.generate_content.call_count, 3)
            self.assertEqual(AIInsight.objects.filter(organization=self.org, account=self.ig_acc).count(), 2)

    def test_ai_insights_auth_isolation_and_gemini_error_handling(self):
        # Unauthenticated rejected
        anon = APIClient()
        self.assertEqual(anon.post('/api/ai/insights/', {}, format='json').status_code, status.HTTP_401_UNAUTHORIZED)

        # Cross-tenant account rejected with 404
        res_other = self.other_client.post(
            '/api/ai/insights/',
            {'account': self.ig_acc.id, 'range': '30d'},
            format='json',
        )
        self.assertEqual(res_other.status_code, status.HTTP_404_NOT_FOUND)

        # Bad account id rejected with 400
        self.assertEqual(
            self.client.post('/api/ai/insights/', {'account': 'not-an-id'}, format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Missing GEMINI_API_KEY -> 503
        with override_settings(GEMINI_API_KEY=''):
            res_cfg = self.client.post('/api/ai/insights/', {'range': '30d'}, format='json')
            self.assertEqual(res_cfg.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
            self.assertEqual(res_cfg.data['code'], 'ai_unconfigured')

        # Gemini 429 rate limit -> 429
        rate_client = MagicMock()
        rate_client.models.generate_content.side_effect = RuntimeError('429 RESOURCE_EXHAUSTED: Quota exceeded')
        with patch('apps.ai_assistant.gemini_service.get_gemini_client', return_value=rate_client):
            res_rate = self.client.post('/api/ai/insights/', {'range': '30d', 'refresh': True}, format='json')
            self.assertEqual(res_rate.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
            self.assertEqual(res_rate.data['code'], 'rate_limited')


class CaptionFallbackTests(APITestCase):
    def setUp(self):
        from django.contrib.auth.models import User
        from apps.accounts.models import Organization, UserProfile
        self.org = Organization.objects.create(name='FallbackOrg')
        self.user = User.objects.create_user(username='fb', email='fb@x.com', password='pw12345!')
        prof, _ = UserProfile.objects.get_or_create(user=self.user)
        prof.organization = self.org
        prof.save()
        self.client.force_authenticate(self.user)

    def test_gemini_failure_still_returns_captions(self):
        from unittest import mock
        from apps.ai_assistant import views as ai_views
        from apps.ai_assistant.gemini_service import GeminiServiceError
        with mock.patch.object(ai_views, 'generate_ai_captions', side_effect=GeminiServiceError('quota exceeded')):
            r = self.client.post('/api/ai/caption/', {'topic': 'pink roses'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['ai_engine'], 'builtin')
        self.assertTrue(r.json()['variations'])
        self.assertIn('quota exceeded', r.json()['ai_note'])
