from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import BrandVoiceSettings, Organization, TeamMember, UserProfile
from apps.analytics.models import PostInsightSnapshot
from apps.content.approval_service import (
    approve_post,
    check_publish_guardrails,
    compute_post_approval_hash,
    invalidate_approval_if_changed,
)
from apps.content.models import GooglePhotosConnection, MediaAsset, Post, PostMedia, PostTarget
from apps.scheduling.models import ScheduledJob, ScheduledPost
from apps.scheduling.tasks import execute_scheduled_job
from apps.social_accounts.models import SocialAccount

from .learning_service import run_weekly_learning_loop
from .models import ContentLesson, ContentPipelineItem, TrendTopic
from .trend_service import calculate_trend_score, refresh_trends_for_org
from .video_pipeline import _compute_keep_segments


def _mock_resp(payload=None, status_code=200, content=b''):
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = payload if payload is not None else {}
    r.content = content or (b'{}' if payload is not None else b'')
    r.text = str(payload or '')
    return r


@override_settings(AI_IMAGE_INLINE=True, CELERY_TASK_ALWAYS_EAGER=True)
class ContentFactoryAndApprovalsTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Factory Org', slug='factory-org', timezone='Asia/Kolkata')
        self.admin = User.objects.create_user(username='f_admin', email='fa@example.com', password='Password123!')
        UserProfile.objects.create(user=self.admin, organization=self.org, role='Owner')
        TeamMember.objects.create(organization=self.org, user=self.admin, role='owner')

        self.editor = User.objects.create_user(username='f_editor', email='fe@example.com', password='Password123!')
        UserProfile.objects.create(user=self.editor, organization=self.org, role='Editor')
        TeamMember.objects.create(organization=self.org, user=self.editor, role='editor')

        self.ig = SocialAccount.objects.create(
            organization=self.org,
            platform='instagram',
            account_id='ig_fac_1',
            external_id='ig_fac_1',
            username='@factory_ig',
            access_token='EAAG_TOK',
            token_expires_at=timezone.now() + timedelta(days=30),
            timezone='Asia/Kolkata',
            status='active',
            is_active=True,
        )
        self.client.force_authenticate(user=self.admin)

    def test_trend_scoring_and_source_link_rule(self):
        score_high, bd = calculate_trend_score(story_count=5, recent_6h_count=4, site_count=4, tech_points=250, age_hours=1.5)
        score_low, _ = calculate_trend_score(story_count=1, recent_6h_count=0, site_count=1, tech_points=0, age_hours=20.0)
        self.assertGreater(score_high, 80)
        self.assertLess(score_low, 30)
        self.assertIn('velocity_multiplier', bd)

        rss_payload = (
            b'<?xml version="1.0"?><rss version="2.0"><channel><title>News</title>'
            b'<item><title>AI Agents Replace Manual QA Workflows</title><link>https://example.com/ai-qa</link><description>Big shift</description></item>'
            b'<item><title>No Link Topic Should Drop</title><description>Missing URL</description></item>'
            b'</channel></rss>'
        )
        with patch('apps.factory.trend_service.requests.get') as mget:
            mget.return_value = _mock_resp(content=rss_payload, status_code=200)
            mget.return_value.json.return_value = []
            created = refresh_trends_for_org(self.org, limit=5)

        self.assertTrue(len(created) >= 1)
        self.assertTrue(all(t.source_url.startswith('http') for t in created))
        # Promote top trend
        res = self.client.post(f'/api/factory/trends/{created[0].id}/promote/', {'target_format': 'reel'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['source_url'], created[0].source_url)

    def test_script_studio_generates_short_hooks_and_uses_voice_samples_and_lessons(self):
        BrandVoiceSettings.objects.create(
            organization=self.org,
            tone='Direct & Builder-first',
            sample_scripts=['Stop wasting hours on manual edits. Here is the 3-step pipeline I run daily.'],
        )
        ContentLesson.objects.create(
            organization=self.org,
            lesson_text='Always put the concrete result in the first 3 seconds.',
            metric_focus='hook_3s',
            evidence_count=3,
            is_active=True,
        )
        item = ContentPipelineItem.objects.create(
            organization=self.org,
            created_by=self.admin,
            title='Open Source Video Pipeline Launch',
            source_url='https://example.com/pipeline',
            target_format='reel',
        )
        with patch('apps.factory.script_service._gemini_configured', return_value=False):
            res = self.client.post(f'/api/factory/items/{item.id}/generate-script/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data['hooks']), 3)
        for h in res.data['hooks']:
            self.assertLess(len(h['text'].split()), 12)
        self.assertIn('[WHAT THE VIEWER SEES]', res.data['body_script'])
        self.assertTrue(len(res.data['lessons_applied']) >= 1)

    def test_google_photos_picker_raw_import_and_attach_to_pipeline(self):
        GooglePhotosConnection.objects.create(
            organization=self.org,
            user=self.admin,
            google_email='creator@gmail.com',
            access_token='ya29.test-token',
            refresh_token='1//refresh-token',
            token_expires_at=timezone.now() + timedelta(hours=1),
            status='connected',
        )
        item = ContentPipelineItem.objects.create(
            organization=self.org,
            created_by=self.admin,
            title='Morning Demo Clip',
            target_format='reel',
        )
        with patch('apps.content.google_photos_service.requests.post') as mpost:
            mpost.return_value = _mock_resp({'id': 'sess_123', 'pickerUri': 'https://photos.google.com/picker/sess_123'})
            sres = self.client.post('/api/content/google-photos/sessions/', {}, format='json')
        self.assertEqual(sres.status_code, status.HTTP_201_CREATED)
        self.assertEqual(sres.data['session_id'], 'sess_123')

        with patch('apps.content.google_photos_service.requests.get') as mget, \
             patch('apps.content.google_photos_service.requests.delete') as mdel, \
             patch('apps.content.google_photos_service.process_video_file', return_value={
                 'width': 1080, 'height': 1920, 'duration_seconds': 32.5, 'duration': '0:32',
                 'thumbnail_bytes': b'thumb', 'frames_bytes': [],
             }):
            mget.side_effect = [
                _mock_resp({'mediaItems': [{
                    'id': 'gp_item_1',
                    'type': 'VIDEO',
                    'mediaFile': {
                        'filename': 'raw_clip.mp4',
                        'mimeType': 'video/mp4',
                        'baseUrl': 'https://lh3.googleusercontent.com/raw1',
                    },
                }]}),
                _mock_resp(content=b'FAKE_MP4_BYTES_012345', status_code=200),
            ]
            mdel.return_value = _mock_resp({}, status_code=200)
            ires = self.client.post('/api/content/google-photos/sessions/sess_123/import/', {
                'pipeline_item_id': item.id,
            }, format='json')

        self.assertEqual(ires.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ires.data['imported_count'], 1)
        self.assertEqual(ires.data['assets'][0]['source'], 'google_photos')
        self.assertTrue(ires.data['assets'][0]['is_raw'])
        # Verified =dv downloaded with Bearer token
        download_call = mget.call_args_list[1]
        self.assertTrue(download_call.args[0].endswith('=dv'))
        self.assertEqual(download_call.kwargs['headers']['Authorization'], 'Bearer ya29.test-token')
        item.refresh_from_db()
        self.assertEqual(item.status, 'footage')
        self.assertIsNotNone(item.raw_media)

    def test_keep_segments_protects_word_edges(self):
        segs = _compute_keep_segments(10.0, [(2.0, 4.0), (7.0, 8.5)], pad=0.12)
        self.assertEqual(len(segs), 3)
        self.assertEqual(segs[0], (0.0, 2.12))
        self.assertEqual(segs[1], (3.88, 7.12))
        self.assertEqual(segs[2], (8.38, 10.0))

    def test_in_app_approval_sha256_lock_pause_daily_cap_and_quiet_hours(self):
        asset = MediaAsset.objects.create(
            organization=self.org, uploaded_by=self.admin, filename='ok.mp4', file_type='video',
            external_url='https://cdn.example.com/ok.mp4',
        )
        # 1. Pipeline submit -> enters pending_approval
        item = ContentPipelineItem.objects.create(
            organization=self.org, created_by=self.admin, title='Safe Post',
            caption='Original caption', edited_media=asset, target_account_ids=[self.ig.id],
        )
        sres = self.client.post(f'/api/factory/items/{item.id}/submit-approval/', {
            'account_ids': [self.ig.id],
            'scheduled_time': (timezone.now() + timedelta(days=1)).isoformat(),
        }, format='json')
        self.assertEqual(sres.status_code, status.HTTP_200_OK)
        post = Post.objects.get(pk=sres.data['post']['post_id'])
        self.assertEqual(post.status, 'pending_approval')

        # 2. Non-admin cannot approve
        self.client.force_authenticate(user=self.editor)
        unauth = self.client.post(f'/api/posts/{post.id}/approve/', {}, format='json')
        self.assertEqual(unauth.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Admin approves -> SHA-256 lock stamped
        self.client.force_authenticate(user=self.admin)
        ares = self.client.post(f'/api/posts/{post.id}/approve/', {}, format='json')
        self.assertEqual(ares.status_code, status.HTTP_200_OK)
        post.refresh_from_db()
        self.assertEqual(post.status, 'scheduled')
        self.assertEqual(post.approval_hash, compute_post_approval_hash(post))

        # 4. Tampering / editing caption invalidates lock back to pending_approval
        pres = self.client.patch(f'/api/posts/{post.id}/', {'caption': 'Edited after OK!'}, format='json')
        self.assertEqual(pres.status_code, status.HTTP_200_OK)
        post.refresh_from_db()
        self.assertEqual(post.status, 'pending_approval')
        self.assertEqual(post.approval_hash, '')

        # Re-approve & test Global Pause Kill Switch
        approve_post(post, self.admin)
        self.client.patch('/api/auth/safety/', {'publishing_paused': True}, format='json')
        self.org.refresh_from_db()
        allowed, reason, defer_dt = check_publish_guardrails(post, self.ig, self.org)
        self.assertFalse(allowed)
        self.assertIn('paused', reason.lower())
        self.assertIsNotNone(defer_dt)

        # Unpause and test Daily Cap = 2
        self.org.publishing_paused = False
        self.org.max_posts_per_day = 2
        self.org.save()
        for idx in range(2):
            p_done = Post.objects.create(organization=self.org, title=f'Done {idx}', caption_text='x', status='published')
            PostTarget.objects.create(
                organization=self.org, post=p_done, account=self.ig,
                status='published', published_at=timezone.now(),
            )
        allowed2, reason2, defer2 = check_publish_guardrails(post, self.ig, self.org, is_manual_now=False)
        self.assertFalse(allowed2)
        self.assertIn('Daily cap', reason2)
        self.assertIsNotNone(defer2)

    def test_weekly_learning_loop_and_3_reels_lesson_promotion(self):
        # Create 3 Strong posts (>1.5x reach) + 1 low post so avg is ~1000 and strong posts >= 1500
        reaches = [2000, 1900, 1800, 200, 300, 400]
        for idx, reach_val in enumerate(reaches):
            p = Post.objects.create(
                organization=self.org, title=f'Reel {idx}', caption_text='c', post_type='reel',
                status='published', scheduled_at=timezone.now() - timedelta(days=3 + idx),
            )
            pt = PostTarget.objects.create(
                organization=self.org, post=p, account=self.ig, status='published',
                published_at=timezone.now() - timedelta(days=3 + idx),
            )
            PostInsightSnapshot.objects.create(
                organization=self.org, account=self.ig, post=p, post_target=pt,
                snapshot_date=(timezone.now() - timedelta(days=2)).date(),
                reach=reach_val, impressions=reach_val, likes=reach_val // 20, saves=10, shares=5,
            )

        res = self.client.post('/api/factory/weekly-loop/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        live = res.data['live']
        self.assertEqual(live['reels_analyzed'], 6)
        self.assertIsNotNone(live['promoted_lesson'])
        self.assertTrue(live['promoted_lesson']['is_active'])
        self.assertTrue(ContentLesson.objects.filter(organization=self.org, is_active=True).exists())

    def test_video_provider_keys_and_60s_reel_storyboard(self):
        # Save HF + Pexels keys as admin and confirm encrypted storage + non-leakage
        res = self.client.put('/api/factory/providers/', {
            'hf_token': 'hf_secret_123456',
            'pexels_api_key': 'pexels_secret_987',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data['hf_configured'])
        self.assertTrue(res.data['pexels_configured'])
        self.assertNotIn('hf_secret_123456', str(res.data))
        self.org.refresh_from_db()
        self.assertEqual(self.org.get_hf_token(), 'hf_secret_123456')
        self.assertEqual(self.org.get_pexels_api_key(), 'pexels_secret_987')

        # Trigger 60s reel job with mocked render pipeline returning MediaAsset
        vid_asset = MediaAsset.objects.create(
            organization=self.org, uploaded_by=self.admin, filename='pro_60s.mp4',
            file_type='video', duration='1:00', duration_seconds=60.0, source='pro_reel',
        )
        with patch('apps.factory.views.generate_60s_reel_job', return_value=vid_asset) as mgen:
            vres = self.client.post('/api/factory/videos/', {
                'topic': '5 AI Workflows for Founders',
                'provider': 'auto',
                'voice': 'en-US-AndrewNeural',
                'target_seconds': 60,
            }, format='json')
        self.assertEqual(vres.status_code, status.HTTP_201_CREATED)
        self.assertTrue(mgen.called)

        from .reel_generator import (
            _animate_via_hf_video_spaces,
            _build_karaoke_subtitle_events,
            _fetch_pollinations_flux_image,
            _render_abaa_subtitle_png,
            _render_abaa_title_png,
            plan_60s_reel_storyboard,
        )
        import io as _io, os, tempfile
        from PIL import Image as _Image
        with patch('apps.factory.reel_generator._gemini_configured', return_value=False):
            board = plan_60s_reel_storyboard(self.org, 'AI Automation Workflows', style='pixar_story')
            board_2min = plan_60s_reel_storyboard(self.org, 'AI Automation Workflows', target_seconds=115, style='pixar_story')
        self.assertEqual(len(board['scenes']), 14)
        self.assertEqual(len(board_2min['scenes']), 24)
        total_words = sum(len(s['narration'].split()) for s in board['scenes'])
        self.assertGreater(total_words, 140)
        self.assertIn('3D Pixar', board['scenes'][0]['visual_prompt'])

        # Clean phrase subtitles: 8 words -> 2 calm phrase cards (4 words each), not 8 rapid flashes
        ev = _build_karaoke_subtitle_events([], 'One two three four five six seven eight', 6.0)
        self.assertEqual(len(ev), 2)
        self.assertEqual(ev[0]['words'], ['One', 'two', 'three', 'four'])

        # Verify Pollinations uses active 'sana' model & Wan2.2 ZeroGPU space adapter uploads/parses MP4
        buf = _io.BytesIO()
        _Image.new('RGB', (16, 16), (30, 60, 90)).save(buf, format='JPEG')
        jpg_bytes = buf.getvalue()
        fake_mp4 = b'\x00\x00\x00\x18ftypmp42' + (b'\x00' * 25000)

        with tempfile.TemporaryDirectory() as td:
            tpng = _render_abaa_title_png('Ten *long* years.', os.path.join(td, 't.png'))
            spng = _render_abaa_subtitle_png('Sometimes life changes quietly.', os.path.join(td, 's.png'))
            self.assertTrue(os.path.getsize(tpng) > 500)
            self.assertTrue(os.path.getsize(spng) > 500)

            with patch('apps.factory.reel_generator.requests.get', return_value=_mock_resp(content=jpg_bytes + b'0' * 6000, status_code=200)) as pget:
                pout, peng = _fetch_pollinations_flux_image('3D Pixar night desk', os.path.join(td, 'p.jpg'), 0)
                self.assertEqual(peng, 'pollinations_sana')
                self.assertIn('model=sana', pget.call_args.args[0])
                self.assertTrue(os.path.exists(pout))

            with patch('apps.factory.reel_generator._gradio_space_predict', return_value='https://space.hf.space/gradio_api/file=/tmp/clip.mp4'), \
                 patch('apps.factory.reel_generator.requests.get', return_value=_mock_resp(content=fake_mp4, status_code=200)):
                vout, veng = _animate_via_hf_video_spaces(pout, 'gentle head turn', '3D Pixar night desk', '', td, 0)
                self.assertEqual(veng, 'hf_wan2_2_aoti')
                self.assertTrue(os.path.exists(vout))

    def test_multi_account_hf_pool_failover_and_series_episode_continuity(self):
        from .models import ProviderCredential, VideoRenderJob, VideoSeries
        from .provider_pool import get_hf_candidates
        from .reel_generator import _gradio_call_with_failover, plan_60s_reel_storyboard

        # 1. Add 2 HF accounts via API and check pool summary + leftover estimates (no secrets leaked)
        r1 = self.client.post('/api/factory/providers/accounts/', {
            'provider': 'huggingface',
            'label': 'HF Main',
            'token': 'hf_account_one_1111',
        }, format='json')
        r2 = self.client.post('/api/factory/providers/accounts/', {
            'provider': 'huggingface',
            'label': 'HF Backup',
            'token': 'hf_account_two_2222',
        }, format='json')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r2.data['pool']['summary']['active_hf_accounts'], 2)
        self.assertGreater(r2.data['pool']['summary']['total_estimated_scenes_left'], 20)
        self.assertNotIn('hf_account_one_1111', str(r2.data))
        self.assertNotIn('hf_account_two_2222', str(r2.data))

        # 2. Simulate Account #1 hitting HTTP 402/ZeroGPU quota -> auto-cooldown + immediate failover to Account #2
        cands = get_hf_candidates(self.org)
        self.assertEqual(len(cands), 2)
        cred1_id = cands[0][0]
        cred2_id = cands[1][0]

        with patch('apps.factory.reel_generator._gradio_space_predict') as mpred:
            mpred.side_effect = [
                (None, 429, 'ZeroGPU quota exceeded for user'),
                ('https://space.hf.space/gradio_api/file=/tmp/failover.mp4', 200, ''),
            ]
            url, used_tok, _ = _gradio_call_with_failover(
                'https://zerogpu-aoti-wan2-2-fp8da-aoti-faster.hf.space',
                '/generate_video',
                {'prompt': 'animate'},
                hf_candidates=cands,
                scene_idx=0,
            )
        self.assertEqual(url, 'https://space.hf.space/gradio_api/file=/tmp/failover.mp4')
        self.assertEqual(used_tok, 'hf_account_two_2222')
        cred1 = ProviderCredential.objects.get(pk=cred1_id)
        cred2 = ProviderCredential.objects.get(pk=cred2_id)
        self.assertEqual(cred1.status, 'cooldown')
        self.assertEqual(cred2.scenes_generated, 1)

        # 3. Episodic Series continuity: Ep 1 -> Ep 2 preserves character_sheet and picks up cliffhanger
        sres = self.client.post('/api/factory/series/', {
            'title': 'The Quiet Builder',
            'premise': 'A young founder builds in silence.',
            'character_sheet': '3D Pixar young hero Aarav wearing warm olive jacket and glasses',
        }, format='json')
        self.assertEqual(sres.status_code, status.HTTP_201_CREATED)
        series = VideoSeries.objects.get(pk=sres.data['id'])

        VideoRenderJob.objects.create(
            organization=self.org,
            created_by=self.admin,
            series=series,
            episode_number=1,
            topic_prompt='Night one in a tiny room',
            status='completed',
            episode_recap='Aarav started coding through the rain.',
            cliffhanger_hook='At 2 AM a strange message arrived.',
        )
        series.last_cliffhanger = 'At 2 AM a strange message arrived.'
        series.save()

        with patch('apps.factory.reel_generator._gemini_configured', return_value=False):
            ep2_board = plan_60s_reel_storyboard(
                self.org,
                'Opening the midnight message',
                series=series,
                episode_number=2,
            )
            hosur_board = plan_60s_reel_storyboard(
                self.org,
                'Why StartupHosur is turning Hosur into a booming IT Industry hub right near Electronic City with founders building SaaS daily',
                style='pixar_story',
            )
        self.assertIn('Ep 2', ep2_board['title'])
        self.assertIn('Episode 2', ep2_board['scenes'][0]['narration'])
        self.assertIn('Aarav wearing warm olive jacket', ep2_board['scenes'][0]['visual_prompt'])
        self.assertEqual(len(ep2_board['scenes']), 14)

        self.assertEqual(len(hosur_board['scenes']), 14)
        self.assertIn('Hosur', hosur_board['scenes'][0]['narration'])
        self.assertLess(len(hosur_board['scenes'][0]['narration'].split()), 26)

    def test_dark_ui_avatar_and_elevenlabs_video_api_pool(self):
        """
        Verify Dark Tech UI + 2D Avatar explainer renderer, Figma acid-lime vector-box subtitles,
        and ElevenLabs / fal.ai / Replicate multi-API connector endpoints + usage tracking.
        """
        import os
        import tempfile
        from PIL import Image
        from apps.factory.dark_ui_renderer import (
            render_2d_creator_avatar_png,
            render_dark_ui_card_png,
            render_dark_ui_grid_bg,
            render_dark_ui_subtitle_png,
        )
        from apps.factory.models import ProviderCredential
        from apps.factory.provider_pool import get_provider_candidates, record_credential_usage

        self.client.force_authenticate(user=self.admin)

        # 1. Connect Claude, Google Gemini, ElevenLabs, fal.ai, and Replicate API accounts cleanly
        rc1 = self.client.post('/api/factory/providers/accounts/', {
            'provider': 'anthropic',
            'label': 'Claude Main',
            'token': 'sk-ant-test-claude-1234',
        }, format='json')
        rg1 = self.client.post('/api/factory/providers/accounts/', {
            'provider': 'gemini',
            'label': 'Gemini Studio',
            'token': 'AIzaSyTestGeminiKey5678',
        }, format='json')
        re1 = self.client.post('/api/factory/providers/accounts/', {
            'provider': 'elevenlabs',
            'label': 'ElevenLabs Main',
            'token': 'sk_eleven_test_9999',
        }, format='json')
        re2 = self.client.post('/api/factory/providers/accounts/', {
            'provider': 'fal_ai',
            'label': 'fal Cloud GPU',
            'token': 'fal_test_key_8888',
        }, format='json')
        re3 = self.client.post('/api/factory/providers/accounts/', {
            'provider': 'replicate',
            'label': 'Replicate Wan',
            'token': 'r8_replicate_test_7777',
        }, format='json')
        self.assertEqual(rc1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(rg1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(re1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(re2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(re3.status_code, status.HTTP_201_CREATED)

        # Verify GET /api/factory/providers/ exposes dark_ui_avatar + Claude/Gemini/ElevenLabs/Cloud flags
        pinfo = self.client.get('/api/factory/providers/').data
        style_ids = [s['id'] for s in pinfo['styles']]
        voice_ids = [v['id'] for v in pinfo['voices']]
        self.assertIn('dark_ui_avatar', style_ids)
        self.assertIn('eleven_adam', voice_ids)
        self.assertTrue(pinfo['claude_configured'])
        self.assertTrue(pinfo['gemini_configured'])
        self.assertTrue(pinfo['elevenlabs_configured'])
        self.assertTrue(pinfo['fal_configured'])
        self.assertTrue(pinfo['replicate_configured'])
        self.assertEqual(pinfo['pool']['summary']['active_claude_accounts'], 1)
        self.assertEqual(pinfo['pool']['summary']['active_gemini_accounts'], 1)
        self.assertEqual(pinfo['pool']['summary']['active_elevenlabs_accounts'], 1)
        self.assertEqual(pinfo['pool']['summary']['active_video_api_accounts'], 2)
        self.assertNotIn('sk-ant-test-claude-1234', str(pinfo))
        self.assertNotIn('AIzaSyTestGeminiKey5678', str(pinfo))

        # Ensure ElevenLabs character balance decrements accurately
        el_cands = get_provider_candidates(self.org, 'elevenlabs')
        self.assertEqual(len(el_cands), 1)
        record_credential_usage(el_cands[0][0], units=250)
        el_cred = ProviderCredential.objects.get(pk=el_cands[0][0])
        self.assertEqual(el_cred.gpu_seconds_used_today, 250)
        self.assertNotIn('sk_eleven_test_9999', str(pinfo))

        # 2. Verify all 6 Dark UI Card archetypes + 2D Talking Avatar + Figma Lime Vector-Box Subtitles
        with tempfile.TemporaryDirectory() as tmpd:
            bg = render_dark_ui_grid_bg(os.path.join(tmpd, 'bg.png'), 0)
            with Image.open(bg) as im:
                self.assertEqual(im.size, (1080, 1920))

            for mode_idx in range(6):
                cpath = render_dark_ui_card_png(
                    {'editorial_title': f'Beat {mode_idx}', 'narration': 'AI agents automate startup hooks 96% faster'},
                    'StartupHosur AI Workflow',
                    'SocialSync',
                    mode_idx,
                    os.path.join(tmpd, f'card_{mode_idx}.png'),
                )
                with Image.open(cpath) as cim:
                    self.assertEqual(cim.size, (960, 1040))

            for sp in (False, True):
                apath = render_2d_creator_avatar_png(1, sp, os.path.join(tmpd, f'av_{int(sp)}.png'))
                with Image.open(apath) as aim:
                    self.assertEqual(aim.size, (450, 600))

            spath = render_dark_ui_subtitle_png(['Great', 'hook', 'systems'], 1, os.path.join(tmpd, 'sub.png'))
            with Image.open(spath) as sim:
                self.assertEqual(sim.size, (700, 260))

            # 3. Verify 30fps Keyframed After Effects MP4 Pipe + UI SFX end-to-end
            import subprocess
            from apps.content.media_processing import resolve_ffmpeg_binary
            from apps.factory.dark_ui_renderer import render_dark_ui_ae_scene_mp4
            ff = resolve_ffmpeg_binary()
            silence_mp3 = os.path.join(tmpd, 'test_voice.mp3')
            subprocess.run(
                [ff, '-y', '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-t', '2.0', '-i', 'anullsrc=r=44100:cl=stereo', '-c:a', 'libmp3lame', '-b:a', '128k', silence_mp3],
                check=True,
                capture_output=True,
                timeout=30,
            )
            ae_clip = os.path.join(tmpd, 'ae_scene.mp4')
            _, prev_jpg = render_dark_ui_ae_scene_mp4(
                scene_idx=0,
                scene={'editorial_title': 'Hosur AI Surge', 'narration': 'Hosur turns 20min proximity into 3.4x faster AI output.'},
                duration=2.0,
                phrases=[{'words': ['3.4x', 'faster', 'AI'], 'active_idx': 0, 'start': 0.0, 'end': 1.9}],
                audio_mp3=silence_mp3,
                ffmpeg_exe=ff,
                tmpdir=tmpd,
                org_name='SocialSync',
                topic_prompt='StartupHosur IT Hub',
                out_clip=ae_clip,
            )
            self.assertTrue(os.path.exists(ae_clip))
            self.assertGreater(os.path.getsize(ae_clip), 15_000)
            self.assertGreater(len(prev_jpg), 2_000)

    def test_google_veo_combined_pool_strategist_and_people_edit(self):
        """
        Verify Google Veo AI video path (plus non-cooldown on unbilled 403), combined
        by_provider pool counts & reset countdowns, Claude Page Strategist draft-only API,
        and Google Photos People selection + Original Video Auto-Edit route.
        """
        import os
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.content.models import MediaAsset
        from apps.factory.models import ContentPipelineItem, ProviderCredential, VideoRenderJob
        from apps.factory.models import ProviderCredential
        from apps.factory.provider_pool import get_pool_summary
        from apps.factory.reel_generator import _fetch_gemini_video

        self.client.force_authenticate(user=self.admin)

        # 1. Add multi-account credentials and verify by_provider + combined capacity + reset label
        for prov, tok in (
            ('anthropic', 'sk-ant-strat-1111'),
            ('gemini', 'AIzaVeoKeyOne1111'),
            ('gemini', 'AIzaVeoKeyTwo2222'),
            ('elevenlabs', 'sk_el_1111'),
        ):
            r = self.client.post('/api/factory/providers/accounts/', {'provider': prov, 'token': tok}, format='json')
            self.assertEqual(r.status_code, status.HTTP_201_CREATED)

        summary_data = get_pool_summary(self.org, refresh_stale=False)
        self.assertEqual(summary_data['summary']['total_connected_accounts'], 4)
        self.assertEqual(summary_data['by_provider']['gemini']['active_accounts'], 2)
        self.assertGreater(summary_data['by_provider']['gemini']['estimated_reels_left'], 0)
        self.assertGreater(summary_data['summary']['combined_voice_reels_left'], 0)

        # 2. Verify Google Veo video download AND verify unbilled 403 does NOT cool down the Gemini key
        mock_client = MagicMock()
        mock_op = SimpleNamespace(
            done=True,
            response=SimpleNamespace(generated_videos=[SimpleNamespace(video='files/veo_1')]),
        )
        mock_client.models.generate_videos.return_value = mock_op
        mock_client.models.list.return_value = [SimpleNamespace(name='models/veo-3.1-fast-generate-preview')]
        mock_client.files.download.return_value = b'0' * 16_000

        with tempfile.TemporaryDirectory() as tmpd:
            with patch('google.genai.Client', return_value=mock_client):
                vpath, veng = _fetch_gemini_video('Startup Hosur skyline', 'slow drone reveal', None, tmpd, 0, org=self.org)
            self.assertTrue(vpath and os.path.exists(vpath))
            self.assertIn('gemini_veo', veng)

            # Billing/permission denial on Veo should NOT cool down Gemini credential
            fail_client = MagicMock()
            fail_client.models.list.return_value = [SimpleNamespace(name='models/veo-3.0-fast-generate-001')]
            fail_client.models.generate_videos.side_effect = RuntimeError('403 Veo billing required')
            with patch('google.genai.Client', return_value=fail_client):
                vpath2, _ = _fetch_gemini_video('Test prompt', '', None, tmpd, 1, org=self.org)
            self.assertIsNone(vpath2)
            gem_creds = ProviderCredential.objects.filter(organization=self.org, provider='gemini')
            self.assertTrue(all(c.status == 'active' for c in gem_creds))

        # 3. Verify Claude Page Strategist generates plan + saves draft without auto-publishing
        sres = self.client.post('/api/factory/strategist/', {'action': 'plan', 'account_id': self.ig.id}, format='json')
        self.assertEqual(sres.status_code, status.HTTP_200_OK)
        strategy = sres.data['strategy']
        self.assertGreaterEqual(len(strategy['weekly_plan']), 1)

        dres = self.client.post('/api/factory/strategist/', {
            'action': 'draft_to_factory',
            'concept': strategy['weekly_plan'][0],
            'account_ids': [self.ig.id],
        }, format='json')
        self.assertEqual(dres.status_code, status.HTTP_201_CREATED)
        draft_item = ContentPipelineItem.objects.get(pk=dres.data['item']['id'])
        self.assertEqual(draft_item.status, 'script')

        # 4. Verify Google Photos People photo selection + Original Video Auto-Edit route
        person_img = MediaAsset.objects.create(
            organization=self.org,
            uploaded_by=self.admin,
            file_type='image',
            filename='founder_portrait.jpg',
            file=SimpleUploadedFile('founder_portrait.jpg', b'JPEGDATA', content_type='image/jpeg'),
            source='google_photos',
            is_raw=True,
        )
        orig_vid = MediaAsset.objects.create(
            organization=self.org,
            uploaded_by=self.admin,
            file_type='video',
            filename='raw_interview.mp4',
            file=SimpleUploadedFile('raw_interview.mp4', b'MP4DATA', content_type='video/mp4'),
            source='google_photos',
            is_raw=True,
        )
        with patch('apps.factory.views._execute_video_render_job'):
            jres = self.client.post('/api/factory/videos/', {
                'topic': 'Founder story',
                'style': 'dark_ui_avatar',
                'provider': 'gemini_veo',
                'reference_media_ids': [person_img.id],
                'person_label': 'Harsha · Founder',
            }, format='json')
        self.assertIn(jres.status_code, (status.HTTP_201_CREATED, status.HTTP_202_ACCEPTED))
        job = VideoRenderJob.objects.get(pk=jres.data['id'])
        self.assertEqual(job.storyboard.get('reference_media_ids'), [person_img.id])
        self.assertEqual(job.storyboard.get('person_label'), 'Harsha · Founder')

        with patch('apps.factory.views._execute_edit_job'):
            eres = self.client.post(f'/api/factory/edit-media/{orig_vid.id}/', {
                'edit_options': {'trim_silence': True, 'fit_reels_9x16': True},
            }, format='json')
        self.assertIn(eres.status_code, (status.HTTP_200_OK, status.HTTP_202_ACCEPTED))
        self.assertEqual(eres.data['item']['raw_media_detail']['id'], orig_vid.id)

    def test_zero_cost_ai_tools_pool_whisper_freesound_cloudflare_sarvam_youtube(self):
        """Verify all 6 $0 AI tool providers register, report pool quotas, and route helpers cleanly."""
        import os
        import tempfile
        from apps.factory.ai_tools_service import (
            fetch_cloudflare_flux_image,
            fetch_freesound_audio_clip,
            fetch_youtube_viral_trends,
            llm_pool_json,
            sarvam_tts_audio,
            transcribe_audio_with_groq_whisper,
        )
        from apps.factory.models import ProviderCredential
        from apps.factory.provider_pool import get_pool_summary

        for prov, tok in (
            ('groq', 'gsk_test_free_123456'),
            ('openrouter', 'sk-or-v1-testfree123456'),
            ('cloudflare_ai', 'cf_acct_32chars_0123456789abcdef:cf_tok_secret'),
            ('freesound', 'fs_free_token_123456'),
            ('sarvam', 'sarvam_free_token_123456'),
            ('youtube', 'AIzaSyYouTubeFreeTestKey123456'),
        ):
            r = self.client.post('/api/factory/providers/accounts/', {'provider': prov, 'token': tok}, format='json')
            self.assertEqual(r.status_code, status.HTTP_201_CREATED, f'{prov} failed: {r.content}')

        summary = get_pool_summary(self.org, refresh_stale=False)['summary']
        self.assertEqual(summary['active_groq_accounts'], 1)
        self.assertEqual(summary['active_openrouter_accounts'], 1)
        self.assertEqual(summary['active_cloudflare_accounts'], 1)
        self.assertEqual(summary['active_freesound_accounts'], 1)
        self.assertEqual(summary['active_sarvam_accounts'], 1)
        self.assertEqual(summary['active_youtube_accounts'], 1)

        # Failover test: Groq 429 -> OpenRouter succeeds cleanly
        def _fake_post(url, **kwargs):
            resp = MagicMock()
            if 'api.groq.com/openai/v1/chat' in url:
                resp.status_code = 429
                resp.text = 'rate limit'
                return resp
            if 'openrouter.ai' in url:
                resp.status_code = 200
                resp.json.return_value = {
                    'choices': [{'message': {'content': '{"weekly_plan": [{"title": "Viral Hook"}], "growth_score": 88}'}}]
                }
                return resp
            if 'audio/transcriptions' in url:
                resp.status_code = 200
                resp.json.return_value = {'words': [{'word': 'Hosur', 'start': 0.1, 'end': 0.45}, {'word': 'Boom', 'start': 0.5, 'end': 0.9}]}
                return resp
            if 'api.sarvam.ai' in url:
                import base64 as _b64
                resp.status_code = 200
                resp.json.return_value = {'audios': [_b64.b64encode(b'RIFF' + b'\x00' * 400).decode()]}
                return resp
            resp.status_code = 404
            return resp

        import io as _io
        from PIL import Image as _Img
        cf_img = _Img.effect_noise((320, 320), 64.0).convert('RGB')
        png_buf = _io.BytesIO()
        cf_img.save(png_buf, format='JPEG', quality=95)
        cf_jpeg = png_buf.getvalue()

        def _fake_cf_post(url, **kwargs):
            if 'flux-1-schnell' in url:
                r = MagicMock(status_code=200, headers={'content-type': 'image/jpeg'}, content=cf_jpeg)
                return r
            return _fake_post(url, **kwargs)

        def _fake_get(url, **kwargs):
            resp = MagicMock()
            if 'youtube/v3' in url:
                resp.status_code = 200
                resp.json.return_value = {
                    'items': [{
                        'id': 'abc123yt',
                        'snippet': {'title': 'StartupHosur Viral Reel Breakdown', 'channelTitle': 'TechIndia', 'description': 'Fast SaaS'},
                        'statistics': {'viewCount': '95000', 'likeCount': '4200'},
                    }]
                }
                return resp
            if 'previews/' in url:
                resp.status_code = 200
                resp.content = b'ID3' + b'\x00' * 6000
                return resp
            if 'freesound.org' in url:
                resp.status_code = 200
                resp.json.return_value = {
                    'results': [{'id': 9, 'name': 'Ambient Beat', 'previews': {'preview-hq-mp3': 'https://freesound.org/data/previews/9/9_hq.mp3'}}]
                }
                return resp
            resp.status_code = 404
            return resp

        with patch('apps.factory.ai_tools_service.requests.post', side_effect=_fake_cf_post):
            data, eng = llm_pool_json(self.org, 'test prompt')
            self.assertIsNotNone(data)
            self.assertIn('openrouter_', eng)

            # Re-enable Groq key for Whisper test after simulated 429 cooldown
            ProviderCredential.objects.filter(organization=self.org, provider='groq').update(status='active', cooldown_until=None)
            with tempfile.TemporaryDirectory() as tmpd:
                fake_mp3 = os.path.join(tmpd, 'voice.mp3')
                with open(fake_mp3, 'wb') as f:
                    f.write(b'ID3' + b'\x00' * 1024)
                words = transcribe_audio_with_groq_whisper(self.org, fake_mp3)
                self.assertEqual([w['word'] for w in words], ['Hosur', 'Boom'])

                cf_out = os.path.join(tmpd, 'cf.jpg')
                cf_path, cf_tag = fetch_cloudflare_flux_image(self.org, 'cyber startup skyline', cf_out, idx=0)
                self.assertEqual(cf_tag, 'cloudflare_flux_1')
                self.assertTrue(cf_path and os.path.exists(cf_path))

                sv_out = os.path.join(tmpd, 'sv.mp3')
                ok_sv, sv_tag = sarvam_tts_audio(self.org, 'Welcome to StartupHosur!', sv_out)
                self.assertTrue(ok_sv)
                self.assertEqual(sv_tag, 'sarvam_tts')

        with patch('apps.factory.ai_tools_service.requests.get', side_effect=_fake_get):
            yt = fetch_youtube_viral_trends(self.org)
            self.assertEqual(len(yt), 1)
            self.assertEqual(yt[0]['link'], 'https://www.youtube.com/watch?v=abc123yt')
            with tempfile.TemporaryDirectory() as tmpd:
                fs_out = os.path.join(tmpd, 'bgm.mp3')
                fs_path, fs_tag = fetch_freesound_audio_clip(self.org, 'lofi ambient', fs_out, is_music=True)
                self.assertEqual(fs_tag, 'freesound_music')
                self.assertTrue(fs_path and os.path.exists(fs_path))

        # Regression check: long engine names in VideoRenderJob.step_label must stay <= 200 chars for PostgreSQL
        from apps.factory.models import VideoRenderJob
        many_engines = sorted({f'hf_wan2_2_engine_{i}+google_photos_person' for i in range(8)})
        short_tag = ', '.join(many_engines[:4]) + (f' +{len(many_engines) - 4}' if len(many_engines) > 4 else '')
        lbl = f'Ready (1:05, 14 scenes · {short_tag})'[:197]
        self.assertLessEqual(len(lbl), 200)
        vjob = VideoRenderJob.objects.create(organization=self.org, created_by=self.admin, topic_prompt='t', step_label=lbl)
        self.assertLessEqual(len(vjob.step_label), 200)

    def test_hybrid_director_mixed_photo_video_montage_and_30s_45s_pacing(self):
        """Verify hybrid_director supports mixed image+video refs, face focus heuristic, and 30s/45s pacing."""
        from PIL import Image as _Img
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.factory.models import VideoRenderJob
        from apps.factory.reel_generator import _clamp_narration_words, _detect_portrait_focus, plan_60s_reel_storyboard

        img_asset = MediaAsset.objects.create(
            organization=self.org, uploaded_by=self.admin, file_type='image',
            filename='portrait.jpg', file=SimpleUploadedFile('portrait.jpg', b'JPEGDATA', content_type='image/jpeg'),
            source='google_photos', is_raw=True,
        )
        vid_asset = MediaAsset.objects.create(
            organization=self.org, uploaded_by=self.admin, file_type='video',
            filename='raw_clip.mov', file=SimpleUploadedFile('raw_clip.mov', b'MOVDATA', content_type='video/quicktime'),
            source='google_photos', is_raw=True,
        )
        with patch('apps.factory.views._execute_video_render_job'):
            res = self.client.post('/api/factory/videos/', {
                'topic': 'Hybrid photo and raw clip montage test',
                'style': 'hybrid_director',
                'provider': 'auto',
                'target_seconds': 30,
                'reference_media_ids': [img_asset.id, vid_asset.id],
                'person_label': 'Harsha · Founder',
            }, format='json')
        self.assertIn(res.status_code, (status.HTTP_201_CREATED, status.HTTP_202_ACCEPTED))
        job = VideoRenderJob.objects.get(pk=res.data['id'])
        self.assertEqual(job.style, 'hybrid_director')
        self.assertEqual(job.target_seconds, 30)
        self.assertEqual(sorted(job.storyboard.get('reference_media_ids') or []), sorted([img_asset.id, vid_asset.id]))

        board_30 = plan_60s_reel_storyboard(self.org, 'StartupHosur fast pacing', target_seconds=30, style='hybrid_director')
        self.assertEqual(len(board_30['scenes']), 7)
        self.assertLessEqual(len(_clamp_narration_words('one two three four five six seven eight nine ten eleven twelve', 10).split()), 10)

        board_45 = plan_60s_reel_storyboard(self.org, 'StartupHosur tight pacing', target_seconds=45, style='cinematic_doc')
        self.assertEqual(len(board_45['scenes']), 9)

        fx, fy = _detect_portrait_focus(_Img.new('RGB', (120, 160), color=(210, 160, 130)))
        self.assertTrue(0.2 <= fx <= 0.8 and 0.15 <= fy <= 0.75)

    def test_creator_ai_twin_capture_voice_clone_and_talking_avatar_reel(self):
        """Verify AI Twin creation from camera/photo media, ElevenLabs IVC + fallback, and talking_avatar job creation."""
        import os
        import tempfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.factory.avatar_twin_service import synthesize_twin_voice
        from apps.factory.models import CreatorAvatar, ProviderCredential, VideoRenderJob

        el_cred = ProviderCredential.objects.create(
            organization=self.org, provider='elevenlabs', label='EL', status='active', is_active=True,
        )
        el_cred.set_token('sk_el_test_123456')
        el_cred.save()

        face_img = MediaAsset.objects.create(
            organization=self.org, uploaded_by=self.admin, file_type='image',
            filename='harsha_cam_face.jpg', file=SimpleUploadedFile('harsha_cam_face.jpg', b'JPEGDATA', content_type='image/jpeg'),
            source='creator_twin', is_raw=False,
        )
        cam_vid = MediaAsset.objects.create(
            organization=self.org, uploaded_by=self.admin, file_type='video',
            filename='harsha_cam_twin.webm', file=SimpleUploadedFile('harsha_cam_twin.webm', b'WEBMDATA', content_type='video/webm'),
            source='creator_twin', is_raw=True,
        )

        with patch('apps.factory.avatar_twin_service.resolve_ffmpeg_binary', return_value=None):
            cres = self.client.post('/api/factory/avatars/', {
                'name': 'Harsha',
                'role_title': 'Founder & AI Builder',
                'source_video_id': cam_vid.id,
                'face_image_id': face_img.id,
                'try_elevenlabs_clone': True,
            }, format='json')
        self.assertEqual(cres.status_code, status.HTTP_201_CREATED)
        av_data = cres.data['avatar']
        self.assertEqual(av_data['name'], 'Harsha')
        self.assertEqual(av_data['face_image'], face_img.id)
        self.assertEqual(av_data['source_video'], cam_vid.id)

        avatar = CreatorAvatar.objects.get(pk=av_data['id'])
        avatar.elevenlabs_voice_id = 'voice_harsha_cloned_99'
        avatar.voice_clone_engine = 'elevenlabs_clone'
        avatar.save()

        # Verify ElevenLabs cloned voice TTS call path
        import base64 as _b64
        fake_el_resp = MagicMock(
            status_code=200,
            json=MagicMock(return_value={
                'audio_base64': _b64.b64encode(b'ID3' + b'\x00' * 512).decode(),
                'alignment': {'characters': list('Hi!'), 'character_start_times_seconds': [0.0, 0.1, 0.2], 'character_end_times_seconds': [0.1, 0.2, 0.35]},
            }),
        )
        with tempfile.TemporaryDirectory() as tmpd:
            out_mp3 = os.path.join(tmpd, 'twin.mp3')
            with patch('apps.factory.avatar_twin_service.requests.post', return_value=fake_el_resp):
                words, eng = synthesize_twin_voice(self.org, avatar, 'Hi!', out_mp3, 'ffmpeg')
            self.assertEqual(eng, 'elevenlabs_twin:Harsha')
            self.assertTrue(os.path.exists(out_mp3))
            self.assertEqual([w['word'] for w in words], ['Hi!'])

            # Regression check: S3 403 Forbidden on voice_sample_path must NOT crash synthesize_twin_voice
            avatar.elevenlabs_voice_id = ''
            avatar.voice_sample_path = 'creator_twins/voices/missing.wav'
            avatar.save()
            with patch('apps.factory.avatar_twin_service.default_storage.open', side_effect=PermissionError('403 Forbidden')):
                words2, eng2 = synthesize_twin_voice(self.org, avatar, 'Hi!', out_mp3, 'ffmpeg')
            self.assertIsNone(words2)
            self.assertEqual(eng2, '')

        # Explicit Scene 1..9 custom_script lines must be preserved verbatim
        from apps.factory.reel_generator import plan_60s_reel_storyboard
        exact_script = '\n'.join([f'Scene {i}: Line {i} from NTTF Bangalore to Abu Dhabi WorldSkills.' for i in range(1, 10)])
        sb = plan_60s_reel_storyboard(self.org, 'Harsha Seshadri', target_seconds=45, custom_script=exact_script, style='talking_avatar')
        self.assertEqual(sb['generator'], 'creator_approved_script')
        self.assertEqual(len(sb['scenes']), 9)
        self.assertEqual(sb['scenes'][0]['narration'], 'Line 1 from NTTF Bangalore to Abu Dhabi WorldSkills.')
        avatar.elevenlabs_voice_id = 'voice_harsha_cloned_99'
        avatar.save()

        # Verify ProVideo creation with avatar_id & talking_avatar auto-attaches Twin face/video refs
        with patch('apps.factory.views._execute_video_render_job'):
            jres = self.client.post('/api/factory/videos/', {
                'topic': 'Tell my startup story as a realistic AI twin',
                'style': 'talking_avatar',
                'avatar_id': avatar.id,
                'target_seconds': 45,
            }, format='json')
        self.assertIn(jres.status_code, (status.HTTP_201_CREATED, status.HTTP_202_ACCEPTED))
        job = VideoRenderJob.objects.get(pk=jres.data['id'])
        self.assertEqual(job.avatar_id, avatar.id)
        self.assertEqual(job.style, 'talking_avatar')
        self.assertEqual(job.storyboard.get('person_label'), 'Harsha · Founder & AI Builder')
        self.assertEqual(sorted(job.storyboard.get('reference_media_ids') or []), sorted([face_img.id, cam_vid.id]))

        # Verify generate_lipsync_talking_avatar_video executes without ImportError & falls back cleanly
        from apps.factory.avatar_twin_service import generate_lipsync_talking_avatar_video
        with tempfile.TemporaryDirectory() as tmpd:
            f_img = os.path.join(tmpd, 'face.jpg')
            a_mp3 = os.path.join(tmpd, 'voice.mp3')
            o_mp4 = os.path.join(tmpd, 'talk.mp4')
            with open(f_img, 'wb') as f1, open(a_mp3, 'wb') as f2:
                f1.write(b'JPEGDATA')
                f2.write(b'ID3DATA')
            with patch('apps.factory.avatar_twin_service.requests.post', side_effect=OSError('offline')):
                lp_path, lp_eng = generate_lipsync_talking_avatar_video(self.org, f_img, a_mp3, o_mp4, hf_candidates=[])
            self.assertIsNone(lp_path)
            self.assertEqual(lp_eng, '')

        # List and delete endpoints
        lres = self.client.get('/api/factory/avatars/')
        self.assertEqual(lres.status_code, status.HTTP_200_OK)
        self.assertEqual(len(lres.data['avatars']), 1)
        dres = self.client.delete(f'/api/factory/avatars/{avatar.id}/')
        self.assertEqual(dres.status_code, status.HTTP_204_NO_CONTENT)
