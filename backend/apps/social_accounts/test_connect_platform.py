from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import Organization, TeamMember
from apps.social_accounts.models import SocialAccount, MetaOAuthSession

META = {
    'facebook_pages': [{'id': 'p1', 'name': 'My Page', 'access_token': 'pt', 'followers_count': 10}],
    'instagram_accounts': [{'id': 'ig1', 'username': 'my_insta', 'name': 'My Insta', 'access_token': 'it'}],
}


@override_settings(META_APP_ID='app', META_APP_SECRET='secret', INSTAGRAM_APP_ID='igapp', INSTAGRAM_APP_SECRET='igsecret')
class ConnectOnlyChosenPlatformTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('owner', 'o@example.com', 'pass12345')
        self.org = Organization.objects.create(name='Org', slug='org')
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_instagram_button_uses_instagram_login(self):
        res = self.client.get('/api/accounts/connect/meta/?platform=instagram')
        self.assertEqual(res.data['auth_provider'], 'instagram_login')
        self.assertIn('instagram.com/oauth/authorize', res.data['oauth_url'])
        self.assertTrue(MetaOAuthSession.objects.filter(organization=self.org, platform='instagram').exists())

    def test_facebook_button_uses_facebook_login(self):
        res = self.client.get('/api/accounts/connect/meta/?platform=facebook')
        self.assertIn('facebook.com', res.data['oauth_url'])

    @patch('apps.social_accounts.views.fetch_meta_user_accounts', return_value=META)
    @patch('apps.social_accounts.views.exchange_code_for_token', return_value=('tok', 5184000))
    def test_facebook_callback_connects_only_pages(self, *_):
        res = self.client.get('/api/accounts/callback/meta/', {'code': 'c', 'platform': 'facebook'}, HTTP_ACCEPT='application/json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(list(SocialAccount.objects.values_list('platform', flat=True)), ['facebook'])

    @patch('apps.social_accounts.views.fetch_instagram_direct_profile', return_value={'facebook_pages': [], 'instagram_accounts': [
        {'id': 'ig9', 'username': 'auto_mation45', 'name': 'auto', 'access_token': 'x', 'connection_source': 'instagram_login'}]})
    @patch('apps.social_accounts.views.exchange_instagram_code_for_token', return_value=('igtok', 5184000))
    def test_instagram_login_callback_auto_connects_logged_in_account(self, *_):
        start = self.client.get('/api/accounts/connect/meta/?platform=instagram').data
        state = start['state']
        res = self.client.get('/api/accounts/callback/meta/', {'code': 'c#_', 'state': state, 'platform': 'instagram'}, HTTP_ACCEPT='application/json')
        self.assertEqual(res.status_code, 200, res.data)
        acc = SocialAccount.objects.get()
        self.assertEqual(acc.username, '@auto_mation45')
        self.assertEqual(acc.connection_source, 'instagram_login')


@override_settings(META_APP_ID='app', META_APP_SECRET='secret', INSTAGRAM_APP_ID='', INSTAGRAM_APP_SECRET='',
                   META_INSTAGRAM_LOGIN_CONFIG_ID='3867081213445784')
class UnifiedInstagramLoginTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('owner2', 'o2@example.com', 'pass12345')
        self.org = Organization.objects.create(name='Org2', slug='org2')
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_instagram_button_uses_unified_login_config(self):
        url = self.client.get('/api/accounts/connect/meta/?platform=instagram').data['oauth_url']
        self.assertTrue(url.startswith('https://www.facebook.com/dialog/oauth?'))
        self.assertIn('config_id=3867081213445784', url)
        self.assertNotIn('scope=', url)

    @patch('apps.social_accounts.views.fetch_meta_user_accounts', return_value=META)
    @patch('apps.social_accounts.views.fetch_unified_instagram_accounts', return_value={'facebook_pages': [], 'instagram_accounts': [
        {'id': '1784', 'username': 'auto_mation45', 'name': 'auto', 'access_token': 'suat', 'connection_source': 'meta_unified'}]})
    @patch('apps.social_accounts.views.exchange_code_for_token', return_value=('suat', 315360000))
    def test_unified_callback_connects_logged_in_instagram_only(self, *_):
        res = self.client.get('/api/accounts/callback/meta/', {'code': 'c', 'platform': 'instagram'}, HTTP_ACCEPT='application/json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(list(SocialAccount.objects.values_list('username', flat=True)), ['@auto_mation45'])
