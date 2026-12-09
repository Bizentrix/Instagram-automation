"""Regression tests for the critical security / data-loss fixes (Nov 2026 review)."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Organization, TeamMember
from apps.notifications.models import Notification
from apps.social_accounts.models import SocialAccount


def _org_with_owner(slug):
    org = Organization.objects.create(name=slug.title(), slug=slug)
    user = User.objects.create_user(username=f'{slug}-owner', email=f'{slug}@example.com', password='Str0ng-pass!23')
    TeamMember.objects.create(organization=org, user=user, role='owner')
    return org, user


class NotificationLockdownTests(TestCase):
    def setUp(self):
        self.org_a, self.user_a = _org_with_owner('alpha')
        self.org_b, self.user_b = _org_with_owner('beta')
        self.secret = Notification.objects.create(
            organization=self.org_b, user=self.user_b, title='Secret', description='tenant b only')
        self.client = APIClient()

    def test_anonymous_cannot_list_notifications(self):
        res = self.client.get('/api/notifications/')
        self.assertIn(res.status_code, (401, 403))

    def test_post_cannot_target_another_tenant(self):
        self.client.force_authenticate(self.user_a)
        res = self.client.post('/api/notifications/', {
            'title': 'Phish', 'description': 'click', 'user': self.user_b.id,
            'organization': self.org_b.id, 'action_link': 'https://evil.example',
        }, format='json')
        self.assertEqual(res.status_code, 201)
        n = Notification.objects.get(pk=res.data['id'])
        self.assertEqual(n.user_id, self.user_a.id)
        self.assertEqual(n.organization_id, self.org_a.id)

    def test_post_rejects_foreign_account(self):
        acc_b = SocialAccount.objects.create(organization=self.org_b, platform='instagram',
                                             username='@b', account_id='b1')
        self.client.force_authenticate(self.user_a)
        res = self.client.post('/api/notifications/', {'title': 'x', 'description': 'y', 'account': acc_b.id},
                               format='json')
        self.assertEqual(res.status_code, 400)

    def test_patch_string_false_marks_unread(self):
        n = Notification.objects.create(organization=self.org_a, user=self.user_a, title='t',
                                        description='d', is_read=True)
        self.client.force_authenticate(self.user_a)
        self.client.patch(f'/api/notifications/{n.id}/', {'is_read': 'false'}, format='multipart')
        n.refresh_from_db()
        self.assertFalse(n.is_read)


@override_settings(FRONTEND_URL='')
class PasswordResetLinkTests(TestCase):
    def setUp(self):
        self.org, self.user = _org_with_owner('gamma')

    def test_untrusted_origin_is_not_used_in_link(self):
        from apps.accounts.views import _frontend_url
        req = mock.Mock(headers={'Origin': 'https://evil.example'}, scheme='https')
        req.get_host.return_value = 'app.example.com'
        self.assertEqual(_frontend_url(req), 'https://app.example.com')

    def test_trusted_origin_is_used(self):
        from apps.accounts.views import _frontend_url
        req = mock.Mock(headers={'Origin': 'https://localhost:5173'}, scheme='https')
        self.assertEqual(_frontend_url(req), 'https://localhost:5173')

    def test_deactivated_user_cannot_use_old_link(self):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = default_token_generator.make_token(self.user)
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        res = APIClient().post('/api/auth/password-reset/confirm/',
                               {'uid': uid, 'token': token, 'new_password': 'An0ther-Str0ng!pw'}, format='json')
        self.assertEqual(res.status_code, 400)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)


class LogoutRevokesRefreshTokenTests(TestCase):
    def test_refresh_token_is_dead_after_logout(self):
        _org, user = _org_with_owner('delta')
        client = APIClient()
        login = client.post('/api/auth/login/', {'email': user.username, 'password': 'Str0ng-pass!23'},
                            format='json')
        self.assertEqual(login.status_code, 200, login.data)
        refresh = login.data.get('refresh') or (login.data.get('tokens') or {}).get('refresh')
        self.assertTrue(refresh)
        client.post('/api/auth/logout/', {'refresh': refresh}, format='json')
        res = client.post('/api/auth/token/refresh/', {'refresh': refresh}, format='json')
        self.assertEqual(res.status_code, 401)


class CrossOrgTokenTests(TestCase):
    def test_lookup_without_credentials_never_borrows_another_org(self):
        from apps.social_accounts.meta_service import lookup_instagram_profile_live
        org_a, _ = _org_with_owner('epsilon')
        acc = SocialAccount(organization=org_a, platform='instagram', username='@a', account_id='a1',
                            connection_source='meta_oauth', is_active=True)
        acc.access_token = 'TOKEN-OF-ORG-A'
        acc.save()
        with mock.patch('apps.social_accounts.meta_service.requests.get') as get:
            with self.assertRaises(ValueError):
                lookup_instagram_profile_live('someone')
            get.assert_not_called()

    def test_confirm_ignores_client_supplied_token(self):
        org, user = _org_with_owner('zeta')
        client = APIClient()
        client.force_authenticate(user)
        with mock.patch('apps.social_accounts.views.is_demo_mode', return_value=False), \
                mock.patch('apps.social_accounts.views.get_live_meta_context', return_value=(None, None)):
            res = client.post('/api/social/connect/confirm/', {'selected_accounts': [{
                'id': '999', 'platform': 'instagram', 'username': 'victim', 'access_token': 'STOLEN',
            }]}, format='json')
        self.assertIn(res.status_code, (200, 201), getattr(res, 'data', None))
        acc = SocialAccount.objects.get(organization=org, account_id='999')
        self.assertNotEqual(acc.get_access_token(), 'STOLEN')


class FlagReviewTests(TestCase):
    def test_flag_review_notifies_owner_without_crashing(self):
        from apps.automation.models import AutomationRule
        from apps.automation.engine import execute_rule_on_comment as run
        from apps.comments.models import Comment
        org, owner = _org_with_owner('eta')
        acc = SocialAccount.objects.create(organization=org, platform='instagram', username='@eta', account_id='e1')
        comment = Comment.objects.create(organization=org, social_account=acc, platform_comment_id='c-1',
                                         author_username='fan', content='refund now!', post_id='p1')
        rule = AutomationRule.objects.create(organization=org, account=acc, name='esc', action_type='flag_review', trigger_keyword='refund',
                                             keywords=['refund'], is_active=True)
        run(rule, comment)
        self.assertTrue(Notification.objects.filter(user=owner, action_link='/comments-inbox').exists())


class MissingPostCheckTests(TestCase):
    def setUp(self):
        org, _ = _org_with_owner('theta')
        self.acc = SocialAccount(organization=org, platform='instagram', username='@t', account_id='t1',
                                 connection_source='meta_oauth')
        self.acc.access_token = 'tok'
        self.acc.save()
        self.msg = ("Unsupported get request. Object with ID '123' does not exist, cannot be loaded due to "
                    "missing permissions, or does not support this operation")

    def test_permission_problem_is_not_treated_as_deleted(self):
        from apps.automation.cleanup import confirm_post_deleted
        bad = mock.Mock()
        bad.json.return_value = {'error': {'code': 190, 'message': 'token expired'}}
        with mock.patch('requests.get', return_value=bad):
            self.assertFalse(confirm_post_deleted(self.acc, self.msg))

    def test_deleted_post_with_working_login_is_confirmed(self):
        from apps.automation.cleanup import confirm_post_deleted
        ok = mock.Mock()
        ok.json.return_value = {'id': 't1'}
        with mock.patch('requests.get', return_value=ok):
            self.assertTrue(confirm_post_deleted(self.acc, self.msg))


class JobClaimTests(TestCase):
    def _job(self, status='queued', updated_ago=None):
        from apps.content.models import Post
        from apps.scheduling.models import ScheduledJob
        org, _ = _org_with_owner(f'iota{ScheduledJob.objects.count()}')
        acc = SocialAccount.objects.create(organization=org, platform='instagram', username='@i',
                                           account_id=f'i{ScheduledJob.objects.count()}')
        post = Post.objects.create(organization=org, title='p', caption_text='c')
        job = ScheduledJob.objects.create(organization=org, post=post, account=acc, status=status,
                                          scheduled_at=timezone.now(), idempotency_key=f'k-{acc.id}')
        if updated_ago:
            ScheduledJob._base_manager.filter(pk=job.pk).update(updated_at=timezone.now() - updated_ago)
            job.refresh_from_db()
        return job

    def test_running_job_is_not_published_twice(self):
        from apps.scheduling.tasks import execute_scheduled_job
        job = self._job(status='running')
        with mock.patch('apps.scheduling.tasks.publish_target_to_meta') as pub:
            res = execute_scheduled_job(job)
        pub.assert_not_called()
        self.assertTrue(res.get('skipped'))

    def test_stale_running_job_is_reclaimed(self):
        from apps.scheduling.tasks import execute_scheduled_job
        job = self._job(status='running', updated_ago=timedelta(hours=2))
        with mock.patch('apps.scheduling.tasks.publish_target_to_meta', return_value={'success': True}) as pub:
            execute_scheduled_job(job)
        pub.assert_called_once()


class CreatePostRollbackTests(TestCase):
    def test_bad_schedule_time_leaves_no_post(self):
        from apps.content.models import Post
        from apps.scheduling.services import create_post_and_dispatch
        org, user = _org_with_owner('kappa')
        acc = SocialAccount.objects.create(organization=org, platform='instagram', username='@k', account_id='k1',
                                           status='active', is_active=True)
        before = Post.objects.count()
        body, code = create_post_and_dispatch(org, user, {
            'mode': 'schedule', 'dispatch_type': 'custom', 'scheduled_time': 'not-a-date',
            'caption': 'hello', 'account_ids': [acc.id],
        })
        self.assertEqual(code, 400, body)
        self.assertEqual(Post.objects.count(), before)


class AuditEnhancementRegressionTests(TestCase):
    def test_auto_tunnel_skips_when_production_domain_configured(self):
        from apps.scheduling import auto_tunnel
        with override_settings(DEBUG=True, FRONTEND_URL='https://socialsync.bizentrix.com', PUBLIC_BASE_URL='', META_PUBLIC_MEDIA_BASE_URL=''):
            self.assertTrue(auto_tunnel._has_production_domain())
            self.assertFalse(auto_tunnel._enabled())
        with override_settings(DEBUG=True, FRONTEND_URL='http://localhost:5173', META_REDIRECT_URI='http://localhost:5173/social-accounts', PUBLIC_BASE_URL='', META_PUBLIC_MEDIA_BASE_URL=''):
            self.assertFalse(auto_tunnel._has_production_domain())
            self.assertTrue(auto_tunnel._enabled())

    def test_profile_organization_id_falls_back_to_membership(self):
        from apps.accounts.serializers import UserSerializer
        org, user = _org_with_owner('lambda')
        data = UserSerializer(user).data
        self.assertEqual(data['organization_id'], org.id)
        self.assertEqual(data['organization'], org.name)

    def test_home_summary_counts_only_dm_flow_rules(self):
        from apps.automation.models import AutomationRule
        org, user = _org_with_owner('mu')
        AutomationRule.objects.create(
            organization=org, name='Comment Filter', trigger_keyword='hi',
            action_type='auto_reply', action_payload='hi', is_active=True,
        )
        AutomationRule.objects.create(
            organization=org, name='Real DM Flow', trigger_keyword='guide',
            action_type='dm_flow', action_payload='dm', is_active=True,
        )
        client = APIClient()
        client.force_authenticate(user)
        res = client.get('/api/social/home-summary/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['automation_rules_count'], 1)

    def test_local_sentiment_and_analytics_inquiries(self):
        from apps.ai_assistant.local_ai import local_sentiment
        from apps.analytics.analytics_service import _aggregate_account_analytics
        from apps.comments.models import Comment
        self.assertEqual(local_sentiment('Congratulations ya 🎉👏👏'), 'positive')
        self.assertEqual(local_sentiment('all the best ☺️☺️'), 'positive')
        self.assertEqual(local_sentiment('What is the price?'), 'inquiry')

        org, _ = _org_with_owner('nu')
        acc = SocialAccount.objects.create(organization=org, platform='instagram', username='@nu', account_id='nu1')
        Comment.objects.create(organization=org, social_account=acc, platform_comment_id='c1', content='Congrats 🎉', sentiment='positive')
        Comment.objects.create(organization=org, social_account=acc, platform_comment_id='c2', content='Price please?', sentiment='inquiry')
        today = timezone.now().date()
        res = _aggregate_account_analytics(org, [acc], today - timedelta(days=7), today, today - timedelta(days=14), today - timedelta(days=8))
        self.assertEqual(res['kpis']['inbound_inquiries'], 1)

    @override_settings(META_APP_ID='12345', META_APP_SECRET='sec', META_INSTAGRAM_LOGIN_CONFIG_ID='', META_REDIRECT_URI='https://socialsync.bizentrix.com/social-accounts')
    def test_meta_oauth_url_has_no_duplicate_query_params(self):
        from urllib.parse import parse_qs, urlparse
        from apps.social_accounts.meta_service import get_meta_oauth_url
        info = get_meta_oauth_url(platform='facebook', user_id=1, org_id=1)
        qs = parse_qs(urlparse(info['oauth_url']).query)
        for key in ('client_id', 'redirect_uri', 'response_type', 'state'):
            self.assertEqual(len(qs[key]), 1, f'Duplicate param {key}: {qs[key]}')

    def test_dm_flow_setup_works_with_real_instagram_account_and_scopes(self):
        from apps.social_accounts.models import OAuthCredential
        org, user = _org_with_owner('xi')
        acc = SocialAccount.objects.create(
            organization=org, platform='instagram', username='@real_ig',
            account_id='17841400001', connection_source='meta_oauth',
            access_token='real_live_token_123', is_active=True, status='active',
        )
        OAuthCredential.objects.create(
            organization=org, social_account=acc, access_token='real_live_token_123',
            scopes=['instagram_basic', 'instagram_content_publish'],
        )
        client = APIClient()
        client.force_authenticate(user)
        res = client.get('/api/automation/dm-flows/setup/')
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data['messaging_permission_granted'])

    def test_instagram_publish_reuses_finished_container_id(self):
        from apps.content.models import Post, PostTarget
        from apps.social_accounts.publish_service import _publish_instagram
        org, _ = _org_with_owner('omicron')
        acc = SocialAccount.objects.create(
            organization=org, platform='instagram', username='@ig_reuse',
            account_id='17841400002', connection_source='meta_oauth',
            access_token='real_live_token_456', is_active=True, status='active',
        )
        post = Post.objects.create(organization=org, title='Reel', caption_text='Test', post_type='reel')
        target = PostTarget.objects.create(
            organization=org, post=post, account=acc, status='publishing', container_id='18137928571827796',
        )
        with mock.patch('apps.social_accounts.publish_service._meta_request_with_retry') as req, \
                mock.patch('apps.social_accounts.publish_service.requests.get') as rget:
            req.side_effect = [
                {'id': '18137928571827796', 'status_code': 'FINISHED'},
                {'id': '17999999999'},
            ]
            rget.return_value.status_code = 200
            rget.return_value.json.return_value = {'permalink': 'https://www.instagram.com/reel/xyz/'}
            pid, link = _publish_instagram(
                acc, 'real_live_token_456', 'Test', 'https://example.com/v.mp4', 'reel', target,
            )
        self.assertEqual(pid, '17999999999')
        self.assertEqual(link, 'https://www.instagram.com/reel/xyz/')
        # Did not POST a duplicate container; called GET on existing container, then POST media_publish
        self.assertEqual(req.call_count, 2)
        self.assertEqual(req.call_args_list[0].args[0], 'GET')
        self.assertEqual(req.call_args_list[1].args[0], 'POST')
        self.assertIn('/media_publish', req.call_args_list[1].args[1])
