"""Regression tests for the publishing/scheduling guardrail fixes (Dec 2026 session)."""
from datetime import timedelta
from unittest.mock import MagicMock, patch

import requests
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import Organization, TeamMember, UserProfile
from apps.content.models import Post, PostTarget
from apps.scheduling.models import ScheduledJob, ScheduledPost
from apps.scheduling.services import move_post_to_draft
from apps.scheduling.tasks import (
    _ensure_jobs_for_schedule,
    _sync_parent_statuses,
    execute_scheduled_job,
    process_due_scheduled_jobs_task,
)
from apps.social_accounts.models import MetaOAuthSession, SocialAccount
from apps.social_accounts.publish_service import MetaPublishError, _meta_request_with_retry
from apps.social_accounts.redaction import scrub_secrets


def _resp(payload, status_code=200):
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = payload
    r.text = str(payload)
    return r


class ScrubSecretsTests(TestCase):
    def test_tokens_and_secrets_are_masked(self):
        msg = ("HTTPSConnectionPool: /oauth/access_token?client_id=1&client_secret=abc123"
               "&access_token=EAAGtoken&code=xyz Bearer sk-live-1")
        out = scrub_secrets(msg)
        for secret in ('abc123', 'EAAGtoken', 'xyz', 'sk-live-1'):
            self.assertNotIn(secret, out)
        self.assertIn('client_id=1', out)

    def test_meta_publish_error_is_scrubbed(self):
        exc = MetaPublishError('failed url ...?access_token=EAAGsecret&fields=id')
        self.assertNotIn('EAAGsecret', str(exc))
        self.assertNotIn('EAAGsecret', exc.message)


@override_settings(META_PUBLISH_RETRY_DELAYS=(0, 0))
class NonIdempotentRetryTests(TestCase):
    @patch('apps.social_accounts.publish_service.time.sleep')
    @patch('apps.social_accounts.publish_service.requests.request')
    def test_feed_post_not_retried_after_read_timeout(self, mock_req, _sleep):
        mock_req.side_effect = requests.exceptions.ReadTimeout('Read timed out')
        with self.assertRaises(MetaPublishError) as ctx:
            _meta_request_with_retry('POST', 'https://graph.facebook.com/v21.0/123/feed', data={})
        self.assertEqual(mock_req.call_count, 1)
        self.assertFalse(ctx.exception.retryable)

    @patch('apps.social_accounts.publish_service.time.sleep')
    @patch('apps.social_accounts.publish_service.requests.request')
    def test_feed_post_not_retried_after_bare_502(self, mock_req, _sleep):
        mock_req.return_value = _resp({'raw': 'Bad gateway'}, status_code=502)
        with self.assertRaises(MetaPublishError) as ctx:
            _meta_request_with_retry('POST', 'https://graph.facebook.com/v21.0/123/videos', data={})
        self.assertEqual(mock_req.call_count, 1)
        self.assertFalse(ctx.exception.retryable)

    @patch('apps.social_accounts.publish_service.time.sleep')
    @patch('apps.social_accounts.publish_service.requests.request')
    def test_connect_error_on_publish_is_retried(self, mock_req, _sleep):
        mock_req.side_effect = [requests.exceptions.ConnectTimeout('connect timeout'), _resp({'id': '1_2'})]
        data = _meta_request_with_retry('POST', 'https://graph.facebook.com/v21.0/123/feed', data={})
        self.assertEqual(data['id'], '1_2')
        self.assertEqual(mock_req.call_count, 2)

    @patch('apps.social_accounts.publish_service.time.sleep')
    @patch('apps.social_accounts.publish_service.requests.request')
    def test_get_still_retried_after_read_timeout(self, mock_req, _sleep):
        mock_req.side_effect = [requests.exceptions.ReadTimeout('Read timed out'), _resp({'id': 'x'})]
        data = _meta_request_with_retry('GET', 'https://graph.facebook.com/v21.0/123', params={})
        self.assertEqual(data['id'], 'x')


@override_settings(META_PUBLISH_RETRY_DELAYS=(), META_CONTAINER_POLL_DELAYS=(0, 0))
class SchedulingGuardrailTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='G Org', slug='g-org')
        self.user = User.objects.create_user(username='g_owner', password='Password123!')
        UserProfile.objects.create(user=self.user, organization=self.org, role='Owner')
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')
        self.fb = SocialAccount.objects.create(
            organization=self.org, platform='facebook', account_id='fb_1', external_id='fb_1',
            username='Page', access_token='EAAG_TOKEN', status='active', is_active=True,
            token_expires_at=timezone.now() + timedelta(days=30))
        self.fb2 = SocialAccount.objects.create(
            organization=self.org, platform='facebook', account_id='fb_2', external_id='fb_2',
            username='Page2', access_token='EAAG_TOKEN2', status='active', is_active=True,
            token_expires_at=timezone.now() + timedelta(days=30))

    def _post_job(self, key='k1', account=None):
        account = account or self.fb
        post = Post.objects.create(organization=self.org, author=self.user, title='T', caption_text='hello',
                                   status='scheduled', scheduled_at=timezone.now() - timedelta(minutes=1))
        sched = ScheduledPost.objects.create(organization=self.org, post=post, status='queued',
                                             scheduled_time=timezone.now() - timedelta(minutes=1))
        sched.social_accounts.add(account)
        target = PostTarget.objects.create(organization=self.org, post=post, account=account,
                                           status='queued', idempotency_key=key)
        job = ScheduledJob.objects.create(organization=self.org, post=post, account=account, post_target=target,
                                          scheduled_post=sched, idempotency_key=key, max_attempts=3,
                                          scheduled_at=timezone.now() - timedelta(minutes=1))
        return post, sched, target, job

    def test_retry_delay_measured_after_publish(self):
        _, _, _, job = self._post_job()
        with patch('apps.scheduling.tasks.publish_target_to_meta',
                   side_effect=MetaPublishError('temporary', retryable=True)):
            res = execute_scheduled_job(job, backoff_base_seconds=60)
        self.assertTrue(res['retrying'])
        job.refresh_from_db()
        self.assertGreater(job.next_retry_at, timezone.now() + timedelta(seconds=50))

    def test_sweep_survives_a_crashing_job(self):
        _, _, _, bad = self._post_job('bad')
        _, _, _, good = self._post_job('good', account=self.fb2)
        real = execute_scheduled_job

        def flaky(job, **kw):
            if job.pk == bad.pk:
                raise RuntimeError('boom')
            return real(job, **kw)

        with patch('apps.scheduling.tasks.execute_scheduled_job', side_effect=flaky), \
                patch('apps.scheduling.tasks.publish_target_to_meta', return_value={'success': True}):
            summary = process_due_scheduled_jobs_task()
        self.assertEqual(summary['processed'], 2)
        self.assertEqual(summary['failed'], 1)
        self.assertEqual(summary['succeeded'], 1)
        bad.refresh_from_db()
        self.assertEqual(bad.status, 'failed')

    def test_new_schedule_does_not_collide_on_idempotency_key(self):
        post, _, target, _ = self._post_job('shared-key')
        sched2 = ScheduledPost.objects.create(organization=self.org, post=post, status='queued',
                                              scheduled_time=timezone.now())
        sched2.social_accounts.add(self.fb)
        jobs = _ensure_jobs_for_schedule(sched2)
        self.assertEqual(len(jobs), 1)
        self.assertNotEqual(jobs[0].idempotency_key, 'shared-key')

    def test_partial_failure_is_not_completed(self):
        post, sched, _, job = self._post_job('p1')
        sched.social_accounts.add(self.fb2)
        t2 = PostTarget.objects.create(organization=self.org, post=post, account=self.fb2,
                                       status='failed', idempotency_key='p2')
        ScheduledJob.objects.create(organization=self.org, post=post, account=self.fb2, post_target=t2,
                                    scheduled_post=sched, idempotency_key='p2', status='failed',
                                    scheduled_at=timezone.now())
        job.status = 'completed'
        job.save()
        _sync_parent_statuses(sched, post)
        sched.refresh_from_db()
        self.assertEqual(sched.status, 'failed')

    def test_move_to_draft_keeps_published_targets(self):
        post, sched, target, job = self._post_job('m1')
        target.status = 'published'
        target.external_post_id = '1_2'
        target.save()
        job.status = 'completed'
        job.save()
        move_post_to_draft(post, sched)
        target.refresh_from_db()
        job.refresh_from_db()
        self.assertEqual(target.status, 'published')
        self.assertEqual(job.status, 'completed')


class MetaOAuthSingleUseTests(TestCase):
    def test_callback_session_cannot_be_replayed(self):
        org = Organization.objects.create(name='O', slug='o-oauth')
        MetaOAuthSession.objects.create(session_id='abc123', organization=org, platform='instagram')
        from apps.social_accounts.views import MetaCallbackView
        view = MetaCallbackView()
        req = MagicMock()
        req.user = MagicMock(is_authenticated=False)
        first = view._resolve_org_from_callback(req, 'abc123:instagram:ig_direct')
        self.assertEqual(first[0], org)
        second = view._resolve_org_from_callback(req, 'abc123:instagram:ig_direct')
        self.assertIsNone(second[0])
        self.assertIn('already used', second[4])
