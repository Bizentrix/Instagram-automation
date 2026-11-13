from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import Organization, TeamMember, UserProfile
from apps.social_accounts.models import SocialAccount
from apps.notifications.models import Notification


class NotificationAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Tenant 1
        self.user1 = User.objects.create_user(
            username='user1', email='user1@example.com', password='password123'
        )
        self.org1 = Organization.objects.create(name='Agency Alpha', slug='agency-alpha')
        UserProfile.objects.create(user=self.user1, organization=self.org1)
        TeamMember.objects.create(user=self.user1, organization=self.org1, role='owner')

        self.account1 = SocialAccount.objects.create(
            organization=self.org1,
            platform='instagram',
            username='alpha_ig',
            account_id='ig_111',
            account_tier='business',
        )

        # Tenant 2
        self.user2 = User.objects.create_user(
            username='user2', email='user2@example.com', password='password123'
        )
        self.org2 = Organization.objects.create(name='Agency Beta', slug='agency-beta')
        UserProfile.objects.create(user=self.user2, organization=self.org2)
        TeamMember.objects.create(user=self.user2, organization=self.org2, role='owner')

        # Notifications for Tenant 1
        self.notif1 = Notification.objects.create(
            organization=self.org1,
            user=self.user1,
            account=self.account1,
            title='Post Published',
            description='Your reel was published successfully.',
            notification_type='success',
            category='publishing',
            is_read=False,
            action_link='/calendar',
        )
        self.notif2 = Notification.objects.create(
            organization=self.org1,
            user=self.user1,
            account=self.account1,
            title='Token Expiry Warning',
            description='Your token will expire in 2 days.',
            notification_type='warning',
            category='health',
            is_read=False,
            action_link='/social-accounts',
        )
        self.notif3 = Notification.objects.create(
            organization=self.org1,
            user=self.user1,
            account=self.account1,
            title='AI Viral Insight',
            description='Wednesday 6pm is the sweetspot.',
            notification_type='ai',
            category='ai',
            is_read=True,
            action_link='/best-time-to-post',
        )

        # Notification for Tenant 2
        self.notif_other = Notification.objects.create(
            organization=self.org2,
            user=self.user2,
            title='Tenant 2 Alert',
            description='Secret notification for tenant 2',
            notification_type='error',
            category='publishing',
            is_read=False,
        )

    def test_list_notifications_tenant_isolation(self):
        self.client.force_authenticate(user=self.user1)
        response = self.client.get('/api/notifications/')
        self.assertEqual(response.status_code, 200)
        data = response.data
        self.assertEqual(data['unread_count'], 2)  # notif1 & notif2 are unread
        results = data['results']
        ids = [item['id'] for item in results]
        self.assertIn(self.notif1.id, ids)
        self.assertIn(self.notif2.id, ids)
        self.assertIn(self.notif3.id, ids)
        self.assertNotIn(self.notif_other.id, ids)

        # Verify serializer fields
        first_item = next(i for i in results if i['id'] == self.notif1.id)
        self.assertEqual(first_item['icon'], 'check_circle')
        self.assertEqual(first_item['desc'], 'Your reel was published successfully.')
        self.assertEqual(first_item['action']['link'], '/calendar')
        self.assertIsNotNone(first_item['account_info'])
        self.assertEqual(first_item['account_info']['username'], 'alpha_ig')

    def test_filter_by_category(self):
        self.client.force_authenticate(user=self.user1)

        # Category: publishing
        res_pub = self.client.get('/api/notifications/?category=publishing')
        self.assertEqual(res_pub.status_code, 200)
        self.assertEqual(len(res_pub.data['results']), 1)
        self.assertEqual(res_pub.data['results'][0]['id'], self.notif1.id)

        # Category: health / account alerts
        res_health = self.client.get('/api/notifications/?category=health')
        self.assertEqual(res_health.status_code, 200)
        self.assertEqual(len(res_health.data['results']), 1)
        self.assertEqual(res_health.data['results'][0]['id'], self.notif2.id)

        # Category: ai
        res_ai = self.client.get('/api/notifications/?category=ai')
        self.assertEqual(res_ai.status_code, 200)
        self.assertEqual(len(res_ai.data['results']), 1)
        self.assertEqual(res_ai.data['results'][0]['id'], self.notif3.id)

    def test_filter_unread_only(self):
        self.client.force_authenticate(user=self.user1)
        res = self.client.get('/api/notifications/?unread=true')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data['results']), 2)
        ids = [i['id'] for i in res.data['results']]
        self.assertIn(self.notif1.id, ids)
        self.assertIn(self.notif2.id, ids)
        self.assertNotIn(self.notif3.id, ids)

    def test_mark_single_notification_read(self):
        self.client.force_authenticate(user=self.user1)
        res = self.client.post(f'/api/notifications/{self.notif1.id}/read/')
        self.assertEqual(res.status_code, 200)
        self.notif1.refresh_from_db()
        self.assertTrue(self.notif1.is_read)
        self.assertEqual(self.notif1.status, 'read')

    def test_mark_all_read(self):
        self.client.force_authenticate(user=self.user1)
        res = self.client.post('/api/notifications/mark-all-read/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['updated'], 2)

        self.notif1.refresh_from_db()
        self.notif2.refresh_from_db()
        self.assertTrue(self.notif1.is_read)
        self.assertTrue(self.notif2.is_read)

        # Tenant 2 unread should NOT be affected
        self.notif_other.refresh_from_db()
        self.assertFalse(self.notif_other.is_read)

    def test_delete_notification(self):
        self.client.force_authenticate(user=self.user1)
        res = self.client.delete(f'/api/notifications/{self.notif1.id}/')
        self.assertEqual(res.status_code, 204)
        self.assertFalse(Notification.objects.filter(id=self.notif1.id).exists())

    def test_clear_all_notifications(self):
        self.client.force_authenticate(user=self.user1)
        res = self.client.delete('/api/notifications/clear-all/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['deleted'], 3)
        self.assertEqual(Notification.objects.filter(organization=self.org1).count(), 0)

        # Tenant 2 notification remains untouched
        self.assertEqual(Notification.objects.filter(organization=self.org2).count(), 1)
