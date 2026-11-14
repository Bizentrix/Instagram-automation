from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import Organization, TeamMember, UserProfile
from apps.analytics.best_time_service import compute_best_times_for_account
from apps.analytics.models import AudienceActivity, PostInsightSnapshot
from apps.content.models import MediaAsset, Post, PostTarget
from apps.notifications.models import Notification
from apps.scheduling.models import PublishingHistory, ScheduledJob, ScheduledPost
from apps.scheduling.tasks import execute_scheduled_job, process_due_scheduled_jobs_task
from apps.social_accounts.models import SocialAccount
from apps.social_accounts.publish_service import publish_target_to_meta


def _mock_http_response(payload, status_code=200):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.text = str(payload)
    return resp


@override_settings(
    META_PUBLISH_RETRY_DELAYS=(),
    META_CONTAINER_POLL_DELAYS=(0, 0),
    CELERY_TASK_ALWAYS_EAGER=True,
)
class Step4SchedulingAndPublishingTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Schedule Agency', slug='schedule-agency')
        self.user = User.objects.create_user(username='sched_owner', email='s@example.com', password='Password123!')
        UserProfile.objects.create(user=self.user, organization=self.org, role='Owner')
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')

        self.other_org = Organization.objects.create(name='Other Tenant', slug='other-tenant')
        self.other_user = User.objects.create_user(username='other_owner', email='o@example.com', password='Password123!')
        UserProfile.objects.create(user=self.other_user, organization=self.other_org, role='Owner')
        TeamMember.objects.create(organization=self.other_org, user=self.other_user, role='owner')

        self.ig_account = SocialAccount.objects.create(
            organization=self.org,
            platform='instagram',
            account_id='ig_178414001',
            external_id='ig_178414001',
            username='@brand_ig',
            access_token='EAAG_VALID_IG_TOKEN',
            token_expires_at=timezone.now() + timedelta(days=30),
            timezone='Asia/Kolkata',
            status='active',
            is_active=True,
        )
        self.fb_account = SocialAccount.objects.create(
            organization=self.org,
            platform='facebook',
            account_id='fb_99220011',
            external_id='fb_99220011',
            username='Brand Page FB',
            access_token='EAAG_VALID_FB_PAGE_TOKEN',
            token_expires_at=timezone.now() + timedelta(days=30),
            timezone='Asia/Kolkata',
            status='active',
            is_active=True,
        )
        self.asset_img = MediaAsset.objects.create(
            organization=self.org,
            uploaded_by=self.user,
            filename='launch_photo.jpg',
            file_type='image',
            external_url='https://cdn.example.com/launch_photo.jpg',
        )
        self.asset_vid = MediaAsset.objects.create(
            organization=self.org,
            uploaded_by=self.user,
            filename='launch_reel.mp4',
            file_type='video',
            external_url='https://cdn.example.com/launch_reel.mp4',
        )
        self.client.force_authenticate(user=self.user)

    def test_posts_api_modes_draft_schedule_with_peak_confirmation_and_publish_now(self):
        # Seed AudienceActivity so Peak Audience Time Y is deterministic (Wednesday at 6:00 PM)
        AudienceActivity.objects.create(
            organization=self.org,
            account=self.ig_account,
            weekday=2,  # Wednesday
            hour=18,    # 6 PM
            score=98.5,
            source='meta_online_followers',
        )

        # 1. Mode: save draft
        draft_res = self.client.post('/api/posts/', {
            'mode': 'draft',
            'title': 'Draft Campaign',
            'caption': 'Draft copy only',
            'media_id': self.asset_img.id,
            'account_ids': [self.ig_account.id],
        }, format='json')
        self.assertEqual(draft_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(draft_res.data['status'], 'draft')
        self.assertEqual(ScheduledJob.objects.filter(post_id=draft_res.data['id']).count(), 0)

        # 2. Mode: schedule
        future_iso = (timezone.now() + timedelta(days=2)).replace(second=0, microsecond=0).isoformat()
        sched_res = self.client.post('/api/posts/', {
            'mode': 'schedule',
            'title': 'Scheduled Launch',
            'caption': 'Going live soon!',
            'media_id': self.asset_img.id,
            'account_ids': [self.ig_account.id, self.fb_account.id],
            'scheduled_time': future_iso,
            'timezone': 'Asia/Kolkata',
        }, format='json')
        self.assertEqual(sched_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ScheduledJob.objects.filter(post_id=sched_res.data['post_id']).count(), 2)
        self.assertEqual(PostTarget.objects.filter(post_id=sched_res.data['post_id']).count(), 2)
        confirm = sched_res.data['confirmation']
        self.assertIn('Scheduled for', confirm['confirmation_message'])
        self.assertIn('Asia/Kolkata', confirm['confirmation_message'])
        self.assertIn('peak audience time is Wednesday at 6:00 PM', confirm['confirmation_message'])

        # 3. Mode: publish now (mocking Meta Graph API)
        with patch('apps.social_accounts.publish_service.requests.request') as mock_req:
            mock_req.side_effect = [
                _mock_http_response({'id': 'ig_cont_001'}),            # IG create container
                _mock_http_response({'status_code': 'FINISHED'}),       # IG status poll
                _mock_http_response({'id': 'ig_media_pub_001'}),        # IG media_publish
                _mock_http_response({'post_id': 'fb_post_001'}),        # FB photos
            ]
            now_res = self.client.post('/api/posts/', {
                'mode': 'now',
                'title': 'Immediate Release',
                'caption': 'Live everywhere now!',
                'media_id': self.asset_img.id,
                'account_ids': [self.ig_account.id, self.fb_account.id],
            }, format='json')

        self.assertEqual(now_res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(now_res.data['success'])
        post_obj = Post.objects.get(pk=now_res.data['post_id'])
        self.assertEqual(post_obj.status, 'published')
        ig_tgt = PostTarget.objects.get(post=post_obj, account=self.ig_account)
        fb_tgt = PostTarget.objects.get(post=post_obj, account=self.fb_account)
        self.assertEqual(ig_tgt.external_post_id, 'ig_media_pub_001')
        self.assertEqual(ig_tgt.container_id, 'ig_cont_001')
        self.assertEqual(fb_tgt.external_post_id, 'fb_post_001')
        self.assertEqual(Notification.objects.filter(organization=self.org, notification_type='success').count(), 2)

    def test_instagram_reels_container_polling_and_idempotency(self):
        post = Post.objects.create(
            organization=self.org,
            author=self.user,
            title='Reel Drop',
            caption_text='Check out our Reel!',
            post_type='reel',
            status='scheduled',
        )
        target = PostTarget.objects.create(
            organization=self.org,
            post=post,
            account=self.ig_account,
            status='queued',
            idempotency_key='idem-reel-unique-1',
        )

        with patch('apps.social_accounts.publish_service.requests.request') as mock_req:
            mock_req.side_effect = [
                _mock_http_response({'id': 'reel_cont_777'}),
                _mock_http_response({'status_code': 'IN_PROGRESS'}),
                _mock_http_response({'status_code': 'FINISHED'}),
                _mock_http_response({'id': 'ig_reel_888'}),
            ]
            res1 = publish_target_to_meta(
                target,
                media_url='https://cdn.example.com/launch_reel.mp4',
                poll_delays=(0, 0, 0),
                retry_delays=(),
            )
            self.assertTrue(res1['success'])
            self.assertEqual(res1['platform_post_id'], 'ig_reel_888')

            create_call = mock_req.call_args_list[0]
            self.assertEqual(create_call.kwargs['data']['media_type'], 'REELS')
            self.assertEqual(create_call.kwargs['data']['video_url'], 'https://cdn.example.com/launch_reel.mp4')

            # Second call with same target/idempotency_key must NOT call Meta again
            mock_req.reset_mock()
            res2 = publish_target_to_meta(target, media_url='https://cdn.example.com/launch_reel.mp4')
            self.assertTrue(res2['idempotent'])
            mock_req.assert_not_called()

    def test_facebook_video_publishing_and_exponential_retry_then_meta_error_notification(self):
        post = Post.objects.create(
            organization=self.org,
            author=self.user,
            title='FB Video',
            caption_text='Video caption',
            post_type='reel',
            status='scheduled',
            scheduled_at=timezone.now() - timedelta(minutes=1),
        )
        schedule = ScheduledPost.objects.create(
            organization=self.org,
            post=post,
            scheduled_time=timezone.now() - timedelta(minutes=1),
            status='queued',
        )
        schedule.social_accounts.add(self.fb_account)
        target = PostTarget.objects.create(
            organization=self.org,
            post=post,
            account=self.fb_account,
            status='queued',
            idempotency_key='idem-fb-vid-1',
        )
        job = ScheduledJob.objects.create(
            organization=self.org,
            post=post,
            account=self.fb_account,
            post_target=target,
            scheduled_post=schedule,
            scheduled_at=timezone.now() - timedelta(minutes=1),
            max_attempts=2,
            idempotency_key='idem-fb-vid-1',
        )

        # Attempt 1: Transient HTTP 500 error -> queued for retry with exponential backoff
        with patch('apps.social_accounts.publish_service.requests.request') as mock_req:
            mock_req.return_value = _mock_http_response(
                {'error': {'message': 'Temporarily unavailable', 'code': 2, 'is_transient': True}},
                status_code=500,
            )
            r1 = execute_scheduled_job(job, media_url='https://cdn.example.com/launch_reel.mp4', backoff_base_seconds=60)

        self.assertFalse(r1['success'])
        self.assertTrue(r1['retrying'])
        job.refresh_from_db()
        target.refresh_from_db()
        self.assertEqual(job.status, 'queued')
        self.assertEqual(job.attempts, 1)
        self.assertIsNotNone(job.next_retry_at)
        self.assertEqual(target.status, 'queued')
        self.assertIn('Temporarily unavailable', target.error_message)
        self.assertEqual(Notification.objects.filter(notification_type='error').count(), 0)

        # Attempt 2: Permanent Meta error on second attempt (max_attempts=2) -> failed + exact error Notification
        job.next_retry_at = timezone.now() - timedelta(seconds=1)
        job.save(update_fields=['next_retry_at'])
        with patch('apps.social_accounts.publish_service.requests.request') as mock_req:
            mock_req.return_value = _mock_http_response(
                {'error': {'message': 'Error validating access token: Session has expired', 'code': 190}},
                status_code=400,
            )
            r2 = execute_scheduled_job(job, media_url='https://cdn.example.com/launch_reel.mp4')

        self.assertFalse(r2['success'])
        self.assertFalse(r2['retrying'])
        job.refresh_from_db()
        target.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertEqual(target.status, 'failed')
        self.assertIn('Error validating access token', target.error_message)
        err_notif = Notification.objects.filter(organization=self.org, notification_type='error').latest('created_at')
        self.assertIn('Error validating access token', err_notif.description)
        self.assertEqual(PublishingHistory.objects.filter(scheduled_post=schedule, status='failed').count(), 1)

    def test_celery_beat_minute_picker_and_calendar_drag_drop_patch(self):
        due_dt = timezone.now() - timedelta(minutes=2)
        future_dt = timezone.now() + timedelta(days=3)

        due_res = self.client.post('/api/posts/', {
            'mode': 'schedule',
            'title': 'Due Job Post',
            'caption': 'Go live immediately on beat',
            'media_id': self.asset_img.id,
            'account_ids': [self.fb_account.id],
            'scheduled_time': due_dt.isoformat(),
        }, format='json')
        self.assertEqual(due_res.status_code, 201)

        future_res = self.client.post('/api/posts/', {
            'mode': 'schedule',
            'title': 'Future Calendar Post',
            'caption': 'Drag me on calendar',
            'media_id': self.asset_img.id,
            'account_ids': [self.fb_account.id],
            'scheduled_time': future_dt.isoformat(),
        }, format='json')
        self.assertEqual(future_res.status_code, 201)

        # Beat runs: only the due job should be published
        with patch('apps.social_accounts.publish_service.requests.request') as mock_req:
            mock_req.return_value = _mock_http_response({'id': 'fb_due_post_1'})
            beat_summary = process_due_scheduled_jobs_task()

        self.assertEqual(beat_summary['processed'], 1)
        self.assertEqual(beat_summary['succeeded'], 1)
        self.assertEqual(ScheduledJob.objects.get(post_id=due_res.data['post_id']).status, 'completed')
        self.assertEqual(ScheduledJob.objects.get(post_id=future_res.data['post_id']).status, 'queued')

        # Calendar endpoint returns org-scoped events for FullCalendar
        cal_res = self.client.get('/api/posts/calendar/?include_slots=1')
        self.assertEqual(cal_res.status_code, 200)
        self.assertEqual(len(cal_res.data['events']), 2)

        # Other organization must NOT see org1's calendar events
        other_client = self.client_class()
        other_client.force_authenticate(user=self.other_user)
        self.assertEqual(len(other_client.get('/api/posts/calendar/?include_slots=1').data['events']), 0)

        # Drag-drop PATCH /api/posts/<post_id>/ reschedules Post + ScheduledPost + ScheduledJob
        moved_dt = (timezone.now() + timedelta(days=5)).replace(second=0, microsecond=0)
        patch_res = self.client.patch(f"/api/posts/{future_res.data['post_id']}/", {
            'schedule_id': future_res.data['schedule_id'],
            'scheduled_at': moved_dt.isoformat(),
            'timezone': 'Asia/Kolkata',
        }, format='json')
        self.assertEqual(patch_res.status_code, 200)
        updated_job = ScheduledJob.objects.get(post_id=future_res.data['post_id'])
        updated_post = Post.objects.get(pk=future_res.data['post_id'])
        self.assertEqual(updated_job.scheduled_at.replace(microsecond=0), moved_dt)
        self.assertEqual(updated_post.scheduled_at.replace(microsecond=0), moved_dt)

    def test_peak_audience_fallback_from_past_post_engagement(self):
        # No AudienceActivity rows -> falls back to PostInsightSnapshot grouped by weekday & hour
        tue_2pm_utc = datetime(2026, 11, 3, 14, 0, tzinfo=ZoneInfo('UTC'))  # Tuesday (weekday=1), 14:00 UTC
        old_post = Post.objects.create(
            organization=self.org,
            author=self.user,
            title='Top Performing Carousel',
            caption_text='Historical hit',
            status='published',
            scheduled_at=tue_2pm_utc,
        )
        PostInsightSnapshot.objects.create(
            organization=self.org,
            post=old_post,
            account=self.fb_account,
            likes=240,
            comments=45,
            saves=60,
            shares=20,
            reach=5400,
        )
        best = compute_best_times_for_account(self.fb_account, tz_name='UTC')
        self.assertTrue(best['has_data'])
        self.assertEqual(best['source'], 'historical_posts')
        self.assertEqual(best['best_day'], 'Tuesday')
        self.assertIn('2:00 PM', best['peak_label'])

        api_res = self.client.get(f'/api/analytics/best-time/?account={self.fb_account.id}&tz=UTC')
        self.assertEqual(api_res.status_code, 200)
        self.assertEqual(api_res.data['best_day'], 'Tuesday')



class LocalSchedulerTests(TestCase):
    def test_not_started_during_tests_or_management_commands(self):
        from apps.scheduling import local_scheduler
        import sys
        old = sys.argv
        try:
            sys.argv = ['manage.py', 'test']
            self.assertFalse(local_scheduler.should_start())
            sys.argv = ['manage.py', 'migrate']
            self.assertFalse(local_scheduler.should_start())
        finally:
            sys.argv = old

    def test_publish_job_runs_due_posts(self):
        from apps.scheduling.local_scheduler import JOBS, _resolve
        fn = _resolve(dict((n, p) for n, _, p in JOBS)['publish due posts'])
        result = fn()
        self.assertIn('processed', result)
