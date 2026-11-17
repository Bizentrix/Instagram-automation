"""Regression tests for authentication, team permissions, timezone and first-comment fixes."""
import re

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import Organization, TeamMember, UserProfile


def _register(client, email='owner@example.com', password='Sunflower#Field92', **extra):
    return client.post('/api/auth/register/', {
        'fullName': 'Owner One', 'email': email, 'password': password, 'orgName': 'Acme', **extra,
    }, format='json')


@override_settings(ALLOW_PUBLIC_SIGNUP=True)
class AuthSecurityTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_wrong_password_never_resets_the_account_password(self):
        _register(self.client)
        for guess in ('password', 'admin123', 'SocialSync@2026', 'password123'):
            res = self.client.post('/api/auth/login/', {'email': 'owner@example.com', 'password': guess}, format='json')
            self.assertEqual(res.status_code, 401, guess)
        user = User.objects.get(email='owner@example.com')
        self.assertTrue(user.check_password('Sunflower#Field92'))

    def test_signup_rejects_duplicate_email_case_insensitive(self):
        self.assertEqual(_register(self.client).status_code, 201)
        res = _register(self.client, email='OWNER@example.com')
        self.assertEqual(res.status_code, 400)
        self.assertIn('email', res.data)

    def test_signup_rejects_weak_password(self):
        res = _register(self.client, password='password')
        self.assertEqual(res.status_code, 400)
        self.assertIn('password', res.data)

    def test_signup_stores_browser_timezone_on_workspace(self):
        res = _register(self.client, timezone='Asia/Kolkata')
        self.assertEqual(res.status_code, 201)
        org = Organization.objects.get(members__user__email='owner@example.com')
        self.assertEqual(org.timezone, 'Asia/Kolkata')

    def test_login_with_correct_password(self):
        _register(self.client)
        res = self.client.post('/api/auth/login/', {'email': 'Owner@Example.com', 'password': 'Sunflower#Field92'}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertIn('access', res.data)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', FRONTEND_URL='https://app.example.com', ALLOW_PUBLIC_SIGNUP=True)
class PasswordResetTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        _register(self.client)

    def _link_from_mail(self):
        self.assertEqual(len(mail.outbox), 1)
        m = re.search(r'uid=([^&\s]+)&token=([^\s]+)', mail.outbox[0].body)
        self.assertIsNotNone(m)
        self.assertIn('https://app.example.com/reset-password', mail.outbox[0].body)
        return m.group(1), m.group(2)

    def test_reset_flow_sets_new_password(self):
        res = self.client.post('/api/auth/password-reset/', {'email': 'owner@example.com'}, format='json')
        self.assertEqual(res.status_code, 200)
        uid, token = self._link_from_mail()
        res = self.client.post('/api/auth/password-reset/confirm/', {'uid': uid, 'token': token, 'new_password': 'Blue#Harbor2031'}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(User.objects.get(email='owner@example.com').check_password('Blue#Harbor2031'))
        # link is single-use
        res = self.client.post('/api/auth/password-reset/confirm/', {'uid': uid, 'token': token, 'new_password': 'Other#Harbor2032'}, format='json')
        self.assertEqual(res.status_code, 400)

    def test_unknown_email_gives_same_answer_and_sends_nothing(self):
        res = self.client.post('/api/auth/password-reset/', {'email': 'nobody@example.com'}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_bad_token_rejected(self):
        res = self.client.post('/api/auth/password-reset/confirm/', {'uid': 'MQ', 'token': 'bad', 'new_password': 'Blue#Harbor2031'}, format='json')
        self.assertEqual(res.status_code, 400)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', ALLOW_PUBLIC_SIGNUP=True)
class TeamPermissionTests(TestCase):
    def setUp(self):
        self.owner_client = APIClient()
        res = _register(self.owner_client)
        self.owner_client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        self.org = Organization.objects.get(members__user__email='owner@example.com')

    def test_owner_invite_sends_set_password_email_and_invitee_can_log_in(self):
        res = self.owner_client.post('/api/auth/team/', {'email': 'editor@example.com', 'name': 'Ed', 'role': 'editor'}, format='json')
        self.assertIn(res.status_code, (200, 201))
        self.assertTrue(res.data['invite_sent'])
        body = mail.outbox[-1].body
        uid, token = re.search(r'uid=([^&\s]+)&token=([^\s]+)', body).groups()
        anon = APIClient()
        self.assertEqual(anon.post('/api/auth/password-reset/confirm/', {'uid': uid, 'token': token, 'new_password': 'Green#Valley2040'}, format='json').status_code, 200)
        login = anon.post('/api/auth/login/', {'email': 'editor@example.com', 'password': 'Green#Valley2040'}, format='json')
        self.assertEqual(login.status_code, 200)

    def test_non_owner_cannot_invite_or_remove_members(self):
        editor = User.objects.create_user('ed', 'ed@example.com', 'Green#Valley2040')
        UserProfile.objects.create(user=editor, organization=self.org)
        TeamMember.objects.create(organization=self.org, user=editor, role='editor')
        c = APIClient()
        tok = c.post('/api/auth/login/', {'email': 'ed@example.com', 'password': 'Green#Valley2040'}, format='json').data['access']
        c.credentials(HTTP_AUTHORIZATION=f'Bearer {tok}')
        self.assertEqual(c.post('/api/auth/team/', {'email': 'x@example.com', 'role': 'owner'}, format='json').status_code, 403)
        owner_member = TeamMember.objects.get(organization=self.org, role='owner')
        self.assertEqual(c.delete(f'/api/auth/team/?id={owner_member.id}').status_code, 403)

    def test_cannot_pull_member_of_another_workspace(self):
        other = APIClient()
        _register(other, email='other@example.com')
        res = self.owner_client.post('/api/auth/team/', {'email': 'other@example.com', 'role': 'editor'}, format='json')
        self.assertEqual(res.status_code, 400)


@override_settings(ALLOW_PUBLIC_SIGNUP=True)
class FirstCommentAndTimezoneTests(TestCase):
    def setUp(self):
        from apps.social_accounts.models import SocialAccount
        self.client = APIClient()
        res = _register(self.client, timezone='Asia/Kolkata')
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        self.org = Organization.objects.get(members__user__email='owner@example.com')
        self.acc = SocialAccount.objects.create(
            organization=self.org, platform='instagram', account_id='demo_ig_test', username='@demo.test',
            connection_source='demo', status='active', is_active=True,
        )

    def test_new_account_inherits_workspace_timezone(self):
        self.assertEqual(self.acc.timezone, 'Asia/Kolkata')

    def test_first_comment_saved_and_posted_after_publish(self):
        from apps.content.models import Post
        from apps.social_accounts.publish_service import _post_first_comment
        res = self.client.post('/api/posts/', {
            'mode': 'draft', 'caption': 'Hello', 'first_comment': '#coffee #morning', 'account_ids': [self.acc.id],
        }, format='json')
        self.assertIn(res.status_code, (200, 201), res.data)
        post = Post.objects.get(pk=res.data['post_id'])
        self.assertEqual(post.first_comment, '#coffee #morning')
        self.assertTrue(_post_first_comment(self.acc, '', post, 'demo_media_1').startswith('demo_comment_'))
        post.first_comment = ''
        self.assertEqual(_post_first_comment(self.acc, '', post, 'demo_media_1'), '')


class SignupDisabledTests(TestCase):
    def test_public_signup_is_off_by_default(self):
        res = _register(APIClient())
        self.assertEqual(res.status_code, 403)
        self.assertFalse(User.objects.filter(email='owner@example.com').exists())
