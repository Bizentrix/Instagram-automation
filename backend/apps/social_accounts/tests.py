from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Organization, TeamMember, UserProfile
from apps.notifications.models import Notification
from apps.social_accounts.meta_service import generate_state
from apps.social_accounts.models import OAuthCredential, SocialAccount
from apps.social_accounts.tasks import check_and_refresh_tokens_task


def _mock_json_response(payload, status_code=200):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    return resp


@override_settings(META_APP_ID='test_meta_app_id', META_APP_SECRET='test_meta_secret')
class Step2MetaConnectAndLifecycleTests(APITestCase):
    def setUp(self):
        self.org_a = Organization.objects.create(name='Org Alpha', slug='org-alpha')
        self.user_a = User.objects.create_user(
            username='alpha_owner',
            email='alpha@example.com',
            password='Password@2026',
        )
        UserProfile.objects.create(user=self.user_a, organization=self.org_a, role='Owner')
        TeamMember.objects.create(organization=self.org_a, user=self.user_a, role='owner')

        self.org_b = Organization.objects.create(name='Org Beta', slug='org-beta')
        self.user_b = User.objects.create_user(
            username='beta_owner',
            email='beta@example.com',
            password='Password@2026',
        )
        UserProfile.objects.create(user=self.user_b, organization=self.org_b, role='Owner')
        TeamMember.objects.create(organization=self.org_b, user=self.user_b, role='owner')

    def test_connect_meta_requires_auth_and_returns_oauth_url(self):
        unauth = self.client.get('/api/accounts/connect/meta/')
        self.assertEqual(unauth.status_code, 401)

        self.client.force_authenticate(user=self.user_a)
        res = self.client.get('/api/accounts/connect/meta/?platform=all')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['is_configured'])
        self.assertIn('facebook.com/', res.data['oauth_url'])
        self.assertIn('test_meta_app_id', res.data['oauth_url'])
        self.assertTrue(res.data['state'])

    @patch('apps.social_accounts.meta_service.requests.get')
    def test_callback_meta_saves_multiple_pages_and_instagram_accounts_per_org(self, mock_get):
        def fake_meta_get(url, params=None, timeout=10):
            if url.endswith('/oauth/access_token') and 'code' in (params or {}):
                return _mock_json_response({'access_token': 'short_lived_tok_123', 'expires_in': 3600})
            if url.endswith('/oauth/access_token') and (params or {}).get('grant_type') == 'fb_exchange_token':
                return _mock_json_response({'access_token': 'long_lived_tok_999', 'expires_in': 5184000})
            if url.endswith('/me/accounts'):
                return _mock_json_response({
                    'data': [
                        {
                            'id': 'page_101',
                            'name': 'Brand Studio One',
                            'access_token': 'page_tok_101',
                            'category': 'Marketing Agency',
                            'followers_count': 4500,
                            'picture': {'data': {'url': 'https://cdn.example.com/p1.jpg'}},
                            'instagram_business_account': {
                                'id': 'ig_201',
                                'username': 'brandstudio.one',
                                'name': 'Brand Studio One IG',
                                'followers_count': 8900,
                                'follows_count': 120,
                                'media_count': 64,
                                'profile_picture_url': 'https://cdn.example.com/ig1.jpg',
                            },
                        },
                        {
                            'id': 'page_102',
                            'name': 'Brand Studio Two',
                            'access_token': 'page_tok_102',
                            'category': 'Software',
                            'followers_count': 1200,
                            'picture': {'data': {'url': 'https://cdn.example.com/p2.jpg'}},
                            'instagram_business_account': {
                                'id': 'ig_202',
                                'username': 'brandstudio.two',
                                'name': 'Brand Studio Two IG',
                                'followers_count': 3100,
                                'follows_count': 55,
                                'media_count': 19,
                                'profile_picture_url': 'https://cdn.example.com/ig2.jpg',
                            },
                        },
                    ]
                })
            return _mock_json_response({'data': []})

        mock_get.side_effect = fake_meta_get

        state = generate_state(platform='all', user_id=self.user_a.id, org_id=self.org_a.id)
        res = self.client.get(
            f'/api/accounts/callback/meta/?code=valid_code_abc&state={state}',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['connected_count'], 4)
        self.assertEqual(res.data['facebook_pages_count'], 2)
        self.assertEqual(res.data['instagram_accounts_count'], 2)

        org_accounts = SocialAccount.objects.filter(organization=self.org_a)
        self.assertEqual(org_accounts.count(), 4)
        ig1 = org_accounts.get(external_id='ig_201')
        self.assertTrue(ig1.access_token.startswith('enc::'))
        self.assertEqual(ig1.get_access_token(), 'page_tok_101')
        self.assertEqual(ig1.status, 'active')
        self.assertIsNotNone(ig1.token_expires_at)

        # Ensure Org B cannot list Org A's accounts and tokens aren't exposed in JSON
        self.client.force_authenticate(user=self.user_b)
        list_b = self.client.get('/api/accounts/')
        self.assertEqual(list_b.status_code, 200)
        self.assertEqual(len(list_b.data), 0)

        self.client.force_authenticate(user=self.user_a)
        list_a = self.client.get('/api/accounts/')
        self.assertEqual(list_a.status_code, 200)
        self.assertEqual(len(list_a.data), 4)
        for row in list_a.data:
            self.assertNotIn('access_token', row)

    @patch('apps.social_accounts.meta_service.requests.get')
    def test_disconnect_and_reconnect_and_expiry_warnings(self, mock_get):
        acc = SocialAccount.objects.create(
            organization=self.org_a,
            platform='instagram',
            external_id='ig_900',
            username='@expiring_brand',
            token_expires_at=timezone.now() + timedelta(days=3),
            status='active',
        )
        acc.set_access_token('old_valid_token')
        acc.save()
        OAuthCredential.objects.create(
            organization=self.org_a,
            social_account=acc,
            access_token=acc.access_token,
            expires_at=acc.token_expires_at,
        )

        self.client.force_authenticate(user=self.user_a)

        # 1. List shows real expiring soon warning
        listed = self.client.get('/api/accounts/')
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.data[0]['status'], 'Expiring Soon')
        self.assertTrue(listed.data[0]['is_token_expiring_soon'])
        self.assertIn('expires in', listed.data[0]['token_warning'].lower())

        # 2. Reconnect success updates token & clears warning
        mock_get.return_value = _mock_json_response({
            'access_token': 'refreshed_token_555',
            'expires_in': 5184000,
        })
        reconn_ok = self.client.post(f'/api/accounts/{acc.id}/reconnect/')
        self.assertEqual(reconn_ok.status_code, 200)
        acc.refresh_from_db()
        self.assertEqual(acc.get_access_token(), 'refreshed_token_555')
        self.assertEqual(acc.status, 'active')

        # 3. Reconnect failure marks status='expired' and creates Notification
        mock_get.return_value = _mock_json_response(
            {'error': {'message': 'Error validating access token: Session has expired.'}},
            status_code=400,
        )
        reconn_fail = self.client.post(f'/api/accounts/{acc.id}/reconnect/')
        self.assertEqual(reconn_fail.status_code, 400)
        self.assertTrue(reconn_fail.data['requires_reauth'])
        acc.refresh_from_db()
        self.assertEqual(acc.status, 'expired')
        self.assertTrue(Notification.objects.filter(organization=self.org_a, account=acc).exists())

        # 4. Org B cannot disconnect Org A's account; Org A can
        self.client.force_authenticate(user=self.user_b)
        cross_disc = self.client.post(f'/api/accounts/{acc.id}/disconnect/')
        self.assertEqual(cross_disc.status_code, 404)

        self.client.force_authenticate(user=self.user_a)
        disc_ok = self.client.post(f'/api/accounts/{acc.id}/disconnect/')
        self.assertEqual(disc_ok.status_code, 200)
        acc.refresh_from_db()
        self.assertEqual(acc.status, 'disconnected')
        self.assertFalse(acc.is_active)
        self.assertEqual(acc.access_token, '')

    @patch('apps.social_accounts.meta_service.requests.get')
    def test_celery_beat_token_refresh_task(self, mock_get):
        ok_acc = SocialAccount.objects.create(
            organization=self.org_a,
            platform='facebook',
            external_id='fb_1',
            username='Good Page',
            token_expires_at=timezone.now() + timedelta(days=4),
            status='active',
        )
        ok_acc.set_access_token('good_token')
        ok_acc.save()

        bad_acc = SocialAccount.objects.create(
            organization=self.org_a,
            platform='instagram',
            external_id='ig_2',
            username='@bad_token_ig',
            token_expires_at=timezone.now() + timedelta(days=2),
            status='active',
        )
        bad_acc.set_access_token('revoked_token')
        bad_acc.save()

        def side_effect(url, params=None, timeout=12):
            tok = (params or {}).get('fb_exchange_token')
            if tok == 'good_token':
                return _mock_json_response({'access_token': 'fresh_good_token', 'expires_in': 5184000})
            return _mock_json_response({'error': {'message': 'Token has been revoked'}}, status_code=400)

        mock_get.side_effect = side_effect

        summary = check_and_refresh_tokens_task()
        self.assertIn('1 refreshed, 1 marked expired', summary)

        ok_acc.refresh_from_db()
        bad_acc.refresh_from_db()
        self.assertEqual(ok_acc.status, 'active')
        self.assertEqual(ok_acc.get_access_token(), 'fresh_good_token')
        self.assertEqual(bad_acc.status, 'expired')
        self.assertTrue(
            Notification.objects.filter(organization=self.org_a, account=bad_acc, category='accounts').exists()
        )

