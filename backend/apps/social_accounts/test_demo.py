from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import Organization, TeamMember
from apps.analytics.models import AudienceActivity, PostInsightSnapshot
from apps.comments.models import Comment
from apps.social_accounts.models import SocialAccount


@override_settings(DEMO_MODE='True', AI_LOCAL_FALLBACK=True, META_APP_ID='', META_APP_SECRET='', GEMINI_API_KEY='')
class DemoModeEndToEndTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('demo_owner', 'demo@example.com', 'pass12345')
        self.org = Organization.objects.create(name='Demo Org', slug='demo-org')
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def _connect(self, platform, answers):
        sid = self.client.post('/api/social/connect/start/', {'platform': platform, 'answers': answers}, format='json').data['session_id']
        avail = self.client.get(f'/api/social/connect/available/?session={sid}&platform={platform}').data
        self.assertEqual(avail['mode'], 'demo')
        res = self.client.post('/api/social/connect/confirm/', {'session_id': sid, 'selected_accounts': avail['accounts']}, format='json')
        self.assertEqual(res.status_code, 201)
        return res.data['connected_accounts']

    def test_connect_multiple_ig_and_fb_publish_schedule_and_automation(self):
        ig = self._connect('instagram', {'account_type': 'business', 'is_linked_to_page': True})
        fb = self._connect('facebook', {'account_type': 'page'})
        self.assertEqual(len(ig), 3)
        self.assertEqual(len(fb), 2)
        acc = SocialAccount.objects.filter(organization=self.org, platform='instagram').first()
        self.assertTrue(PostInsightSnapshot.objects.filter(account=acc).exists())
        self.assertEqual(AudienceActivity.objects.filter(account=acc).count(), 168)
        self.assertTrue(Comment.objects.filter(social_account=acc).exists())

        # AI caption works without a Gemini key
        cap = self.client.post('/api/ai/caption/', {'topic': 'Autumn jacket launch', 'tone': 'Viral Hook'}, format='json')
        self.assertEqual(cap.status_code, 200)
        self.assertTrue(cap.data['caption'])
        self.assertTrue(cap.data['hashtags'])

        # Publish now is simulated successfully
        pub = self.client.post('/api/social/publish/', {'caption': 'Hello demo', 'account_ids': [acc.id], 'mode': 'now'}, format='json')
        self.assertIn(pub.status_code, (200, 201), pub.data)

        # Schedule returns a peak-time confirmation
        sched = self.client.post('/api/scheduling/', {
            'mode': 'schedule', 'dispatch_type': 'queue', 'caption': 'Queued demo', 'account_ids': [acc.id], 'timezone': 'UTC',
        }, format='json')
        self.assertIn(sched.status_code, (200, 201), sched.data)
        self.assertIn('peak audience', sched.data['confirmation']['confirmation_message'].lower())

        # Comment sync pulls a new demo comment and runs automation without Meta API
        sync = self.client.post('/api/comments/sync/', {}, format='json')
        self.assertEqual(sync.status_code, 200)
        self.assertGreaterEqual(sync.data['new_comments'], 1)
