import wave
from datetime import timedelta
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Organization, TeamMember
from apps.accounts.security_utils import parse_bool, sanitize_spreadsheet_cell, validate_public_http_url
from apps.content.approval_service import check_publish_guardrails
from apps.content.models import MediaAsset, Post
from apps.factory.reel_generator import (
    _build_karaoke_subtitle_events,
    _camera_zoompan_expr,
    _generate_dynamic_ambient_wav,
    plan_60s_reel_storyboard,
)
from apps.scheduling.services import create_post_and_dispatch
from apps.scheduling.tasks import execute_scheduled_job
from apps.social_accounts.models import SocialAccount


class SecurityAndRegressionFixTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Audit Org', slug='audit-org', require_post_approval=True)
        self.admin = User.objects.create_user('audit_admin', 'admin@audit.io', 'StrongPass#2026')
        TeamMember.objects.create(organization=self.org, user=self.admin, role='owner')
        self.member = User.objects.create_user('audit_member', 'member@audit.io', 'StrongPass#2026')
        TeamMember.objects.create(organization=self.org, user=self.member, role='editor')
        self.ig = SocialAccount.objects.create(
            organization=self.org,
            platform='instagram',
            account_id='17841499999',
            username='@audit_ig',
            status='active',
        )

    def test_parse_bool_and_spreadsheet_and_ssrf_guards(self):
        self.assertFalse(parse_bool('false'))
        self.assertFalse(parse_bool('0'))
        self.assertTrue(parse_bool('true'))
        self.assertEqual(sanitize_spreadsheet_cell('=CMD|calc'), "'=CMD|calc")
        self.assertEqual(sanitize_spreadsheet_cell('+1+1'), "'+1+1")
        self.assertEqual(sanitize_spreadsheet_cell('normal text'), 'normal text')
        with self.assertRaises(ValueError):
            validate_public_http_url('http://127.0.0.1:8000/admin')
        with self.assertRaises(ValueError):
            validate_public_http_url('http://169.254.169.254/latest/meta-data/')
        with self.assertRaises(ValueError):
            validate_public_http_url('javascript:alert(1)')
        self.assertEqual(validate_public_http_url('https://example.com/feed.xml'), 'https://example.com/feed.xml')

    def test_pending_approval_now_cannot_auto_publish_on_scheduler_sweep(self):
        asset = MediaAsset.objects.create(
            organization=self.org, uploaded_by=self.admin, filename='clip.mp4', file_type='video',
            external_url='https://cdn.example.com/clip.mp4',
        )
        payload, code = create_post_and_dispatch(self.org, self.admin, {
            'mode': 'now',
            'submit_for_approval': True,
            'title': 'Guarded Now',
            'caption': 'Test',
            'media_id': asset.id,
            'account_ids': [self.ig.id],
        })
        self.assertEqual(code, 201)
        post = Post.objects.get(pk=payload['post_id'])
        self.assertEqual(post.status, 'pending_approval')
        job = post.scheduled_jobs.first()
        res = execute_scheduled_job(job)
        self.assertFalse(res.get('success'))
        self.assertTrue(res.get('blocked') or res.get('deferred'))
        job.scheduled_post.refresh_from_db()
        self.assertEqual(job.scheduled_post.status, 'queued')

        # Admin share_now via ScheduledPostDetailView must also refuse pending_approval
        client = APIClient()
        client.force_authenticate(user=self.admin)
        s_res = client.patch(f'/api/scheduling/{job.scheduled_post_id}/', {'action': 'share_now'}, format='json')
        self.assertEqual(s_res.status_code, 400)

        # Member cannot overwrite workspace brand voice samples
        mclient = APIClient()
        mclient.force_authenticate(user=self.member)
        v_res = mclient.put('/api/factory/voice-samples/', {'sample_scripts': ['hack']}, format='json')
        self.assertEqual(v_res.status_code, 403)

    def test_quiet_hours_zero_preserved_and_autopilot_queue_mode(self):
        self.org.quiet_hours_start = 0
        self.org.quiet_hours_end = 5
        self.org.save()
        client = APIClient()
        client.force_authenticate(user=self.admin)
        res = client.get('/api/auth/safety/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['quiet_hours_start'], 0)
        self.assertEqual(res.data['quiet_hours_end'], 5)

        post = Post.objects.create(organization=self.org, title='T', caption_text='c', status='pending_approval')
        allowed, _, _ = check_publish_guardrails(post, self.ig, self.org, is_manual_now=True)
        self.assertFalse(allowed)

    def test_open_source_video_storyboard_karaoke_and_ambient_composer(self):
        board = plan_60s_reel_storyboard(self.org, 'Consistency builds empires', target_seconds=65, style='anime_studio')
        self.assertGreaterEqual(len(board['scenes']), 8)
        self.assertTrue(board.get('character_sheet'))

        cues = _build_karaoke_subtitle_events([], 'Small quiet steps change everything', 4.0)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0]['words'], ['Small', 'quiet', 'steps', 'change'])
        self.assertEqual(cues[1]['words'], ['everything'])

        expr = _camera_zoompan_expr('pan_right', 150, 30)
        self.assertIn('zoompan=', expr)

        import tempfile
        with tempfile.NamedTemporaryFile(suffix='.wav') as tf:
            _generate_dynamic_ambient_wav(4.0, tf.name)
            with wave.open(tf.name, 'rb') as wf:
                self.assertEqual(wf.getnchannels(), 2)
                self.assertGreater(wf.getnframes(), 40000)
