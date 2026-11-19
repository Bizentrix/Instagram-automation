import io
import json
import os
import subprocess
import tempfile
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import BrandVoiceSettings, Organization, TeamMember, UserProfile
from apps.ai_assistant.models import AIConversation
from apps.content.media_processing import resolve_ffmpeg_binary
from apps.content.models import MediaAsset

User = get_user_model()


def make_png_bytes(width=120, height=80, color=(46, 125, 250)):
    buf = io.BytesIO()
    img = Image.new('RGB', (width, height), color=color)
    img.save(buf, format='PNG')
    return buf.getvalue()


def make_synthetic_mp4_bytes(duration_seconds=2):
    ffmpeg_exe = resolve_ffmpeg_binary()
    if not ffmpeg_exe:
        raise RuntimeError('ffmpeg binary missing')
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = os.path.join(tmpdir, 'sample.mp4')
        cmd = [
            ffmpeg_exe,
            '-y',
            '-f', 'lavfi',
            '-i', f'testsrc=duration={duration_seconds}:size=320x240:rate=10',
            '-pix_fmt', 'yuv420p',
            '-c:v', 'libx264',
            '-t', str(duration_seconds),
            out_path,
        ]
        subprocess.run(cmd, capture_output=True, check=True, timeout=30)
        with open(out_path, 'rb') as fp:
            return fp.read()


class Step3MediaAndAICaptionTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_media.cleanup)

        self.org1 = Organization.objects.create(
            name='Alpha Media Org',
            slug='alpha-media-org',
            brand_voice='Sharp & actionable',
        )
        self.org2 = Organization.objects.create(
            name='Beta Other Org',
            slug='beta-other-org',
        )

        self.user1 = User.objects.create_user(
            username='creator1',
            email='creator1@example.com',
            password='Password123!',
        )
        UserProfile.objects.create(user=self.user1, organization=self.org1, role='Owner')
        TeamMember.objects.create(organization=self.org1, user=self.user1, role='owner')

        self.user2 = User.objects.create_user(
            username='creator2',
            email='creator2@example.com',
            password='Password123!',
        )
        UserProfile.objects.create(user=self.user2, organization=self.org2, role='Owner')
        TeamMember.objects.create(organization=self.org2, user=self.user2, role='owner')

        self.client1 = APIClient()
        self.client1.force_authenticate(user=self.user1)

        self.client2 = APIClient()
        self.client2.force_authenticate(user=self.user2)

    def test_unauthenticated_media_endpoints_rejected(self):
        anon = APIClient()
        res = anon.get('/api/media/')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_image_upload_creates_thumbnail_and_dimensions(self):
        with override_settings(MEDIA_ROOT=self.temp_media.name):
            img_file = SimpleUploadedFile('hero_banner.png', make_png_bytes(120, 80), content_type='image/png')
            res = self.client1.post('/api/media/', {'file': img_file}, format='multipart')

            self.assertEqual(res.status_code, status.HTTP_201_CREATED)
            self.assertEqual(res.data['file_type'], 'image')
            self.assertEqual(res.data['width'], 120)
            self.assertEqual(res.data['height'], 80)
            self.assertEqual(res.data['dimensions'], '120x80')
            self.assertTrue(res.data['file_url'].startswith('/media/'))
            self.assertTrue(res.data['thumbnail_url'].startswith('/media/'))

            asset = MediaAsset.objects.get(id=res.data['id'])
            self.assertEqual(asset.organization, self.org1)
            self.assertTrue(os.path.exists(asset.thumbnail.path))
            with Image.open(asset.thumbnail.path) as thumb:
                self.assertEqual(thumb.format, 'JPEG')

    def test_upload_rejects_invalid_type_and_oversized_image(self):
        with override_settings(MEDIA_ROOT=self.temp_media.name):
            bad_file = SimpleUploadedFile('payload.txt', b'not an image', content_type='text/plain')
            res = self.client1.post('/api/media/', {'file': bad_file}, format='multipart')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('error', res.data)

        with override_settings(MEDIA_ROOT=self.temp_media.name, MEDIA_MAX_IMAGE_BYTES=50):
            oversized = SimpleUploadedFile('big.png', make_png_bytes(100, 100), content_type='image/png')
            res = self.client1.post('/api/media/', {'file': oversized}, format='multipart')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('maximum size', res.data['error'].lower())

    def test_video_upload_extracts_ffmpeg_frames_and_thumbnail(self):
        mp4_bytes = make_synthetic_mp4_bytes(duration_seconds=2)
        with override_settings(MEDIA_ROOT=self.temp_media.name):
            vid_file = SimpleUploadedFile('product_reel.mp4', mp4_bytes, content_type='video/mp4')
            res = self.client1.post('/api/media/', {'file': vid_file}, format='multipart')

            self.assertEqual(res.status_code, status.HTTP_201_CREATED)
            self.assertEqual(res.data['file_type'], 'video')
            self.assertEqual(res.data['dimensions'], '320x240')
            self.assertTrue(res.data['thumbnail_url'].startswith('/media/'))

            frame_urls = res.data['frame_urls']
            self.assertGreaterEqual(len(frame_urls), 3)
            self.assertLessEqual(len(frame_urls), 5)

            for furl in frame_urls:
                rel = furl[len('/media/'):]
                frame_path = os.path.join(self.temp_media.name, rel.replace('/', os.sep))
                self.assertTrue(os.path.exists(frame_path), f"Missing extracted frame: {frame_path}")
                with Image.open(frame_path) as frame_img:
                    self.assertEqual(frame_img.format, 'JPEG')

    def test_ai_caption_sends_image_video_frames_and_brand_voice_to_gemini(self):
        BrandVoiceSettings.objects.create(
            organization=self.org1,
            brand_prompt='Bold futuristic tech storyteller.',
            tone='Viral Hook',
            target_audience='SaaS Founders & Creators',
            cta_style='Ask readers to comment WORKFLOW',
            emoji_usage='minimal',
            banned_words=['synergy', 'guru'],
            default_hashtags=['#SocialSync', '#BuildInPublic'],
        )

        with override_settings(MEDIA_ROOT=self.temp_media.name):
            img_res = self.client1.post(
                '/api/media/',
                {'file': SimpleUploadedFile('shot.png', make_png_bytes(160, 120), content_type='image/png')},
                format='multipart',
            )
            self.assertEqual(img_res.status_code, status.HTTP_201_CREATED)

            vid_res = self.client1.post(
                '/api/media/',
                {'file': SimpleUploadedFile('reel.mp4', make_synthetic_mp4_bytes(2), content_type='video/mp4')},
                format='multipart',
            )
            self.assertEqual(vid_res.status_code, status.HTTP_201_CREATED)

            fake_response = MagicMock()
            fake_response.text = json.dumps({
                'variations': [
                    {
                        'tone': 'Educational',
                        'viral_score': 93,
                        'caption': 'Stop guessing your workflow timing. Comment WORKFLOW below.',
                        'hashtags': ['#SocialSync', '#BuildInPublic', '#CreatorOps', '#ReelsStrategy'],
                    },
                    {
                        'tone': 'Educational',
                        'viral_score': 89,
                        'caption': 'Here is how we cut production time in half with automated frames.',
                        'hashtags': ['#ContentWorkflow', '#SocialSync'],
                    },
                ]
            })
            fake_client = MagicMock()
            fake_client.models.generate_content.return_value = fake_response

            with patch('apps.ai_assistant.gemini_service.get_gemini_client', return_value=fake_client):
                ai_img = self.client1.post('/api/ai/caption/', {
                    'media_id': img_res.data['id'],
                    'tone': 'Educational',
                    'platform': 'Instagram Feed',
                }, format='json')

                self.assertEqual(ai_img.status_code, status.HTTP_200_OK)
                self.assertEqual(ai_img.data['viral_score'], 93)
                self.assertEqual(ai_img.data['media_frames_analyzed'], 1)
                self.assertTrue(ai_img.data['brand_voice_applied'])
                self.assertEqual(len(ai_img.data['variations']), 2)
                self.assertIn('#SocialSync', ai_img.data['hashtags'])

                _, kwargs = fake_client.models.generate_content.call_args
                contents = kwargs['contents']
                self.assertIn('Bold futuristic tech storyteller.', contents[0])
                self.assertIn('SaaS Founders & Creators', contents[0])
                self.assertIn('synergy, guru', contents[0])
                self.assertEqual(len(contents), 2)

                fake_client.models.generate_content.reset_mock()

                ai_vid = self.client1.post('/api/ai/caption/', {
                    'media_id': vid_res.data['id'],
                    'tone': 'Viral Hook',
                    'platform': 'Instagram Reel',
                }, format='json')

                self.assertEqual(ai_vid.status_code, status.HTTP_200_OK)
                self.assertGreaterEqual(ai_vid.data['media_frames_analyzed'], 3)
                self.assertLessEqual(ai_vid.data['media_frames_analyzed'], 5)
                _, vid_kwargs = fake_client.models.generate_content.call_args
                self.assertEqual(len(vid_kwargs['contents']), 1 + ai_vid.data['media_frames_analyzed'])
                self.assertEqual(AIConversation.objects.filter(organization=self.org1).count(), 2)

    def test_ai_caption_handles_missing_key_and_rate_limit_gracefully(self):
        with override_settings(GEMINI_API_KEY=''):
            res = self.client1.post('/api/ai/caption/', {
                'topic': 'Product launch announcement',
                'tone': 'Minimalist',
            }, format='json')
            self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
            self.assertEqual(res.data['code'], 'ai_unconfigured')

        rate_client = MagicMock()
        rate_client.models.generate_content.side_effect = RuntimeError('429 RESOURCE_EXHAUSTED: Quota exceeded')
        with patch('apps.ai_assistant.gemini_service.get_gemini_client', return_value=rate_client):
            res = self.client1.post('/api/ai/caption/', {
                'topic': 'Product launch announcement',
                'tone': 'Viral Hook',
            }, format='json')
            # Gemini out of quota -> built-in AI still returns captions (no error for the user)
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(res.data['ai_engine'], 'builtin')
            self.assertTrue(res.data['variations'])
            self.assertIn('Gemini is unavailable', res.data['ai_note'])

    def test_media_and_ai_endpoint_organization_isolation(self):
        with override_settings(MEDIA_ROOT=self.temp_media.name):
            upload_res = self.client1.post(
                '/api/media/',
                {'file': SimpleUploadedFile('org1_only.png', make_png_bytes(), content_type='image/png')},
                format='multipart',
            )
            self.assertEqual(upload_res.status_code, status.HTTP_201_CREATED)
            asset_id = upload_res.data['id']

            self.assertEqual(len(self.client2.get('/api/media/').data), 0)
            self.assertEqual(self.client2.get(f'/api/media/{asset_id}/').status_code, status.HTTP_404_NOT_FOUND)
            self.assertEqual(self.client2.delete(f'/api/media/{asset_id}/').status_code, status.HTTP_404_NOT_FOUND)
            self.assertEqual(
                self.client2.post('/api/ai/caption/', {'media_id': asset_id}, format='json').status_code,
                status.HTTP_404_NOT_FOUND,
            )

            del_res = self.client1.delete(f'/api/media/{asset_id}/')
            self.assertEqual(del_res.status_code, status.HTTP_204_NO_CONTENT)
            self.assertFalse(MediaAsset.objects.filter(id=asset_id).exists())



from rest_framework.test import APITestCase  # noqa: E402


class MediaDeleteCleanupTests(APITestCase):
    def test_delete_removes_file_and_blocks_scheduled(self):
        import shutil, tempfile
        from django.core.files.base import ContentFile
        from django.test import override_settings
        from django.contrib.auth import get_user_model
        from apps.accounts.models import Organization, UserProfile
        from apps.content.models import MediaAsset, Post, PostMedia
        tmp = tempfile.mkdtemp()
        try:
            with override_settings(MEDIA_ROOT=tmp):
                org = Organization.objects.create(name='O')
                user = get_user_model().objects.create_user(username='m', email='m@x.com', password='pw12345!')
                prof, _ = UserProfile.objects.get_or_create(user=user, defaults={'organization': org})
                prof.organization = org
                prof.save()
                self.client.force_authenticate(user)
                a = MediaAsset(organization=org, filename='a.jpg')
                a.file.save('a.jpg', ContentFile(b'x'), save=True)
                path = a.file.path
                b = MediaAsset(organization=org, filename='b.jpg')
                b.file.save('b.jpg', ContentFile(b'y'), save=True)
                post = Post.objects.create(organization=org, title='t', caption_text='c', status='scheduled')
                PostMedia.objects.create(organization=org, post=post, media_file=b)
                self.assertEqual(self.client.delete(f'/api/media/{a.id}/').status_code, 204)
                import os
                self.assertFalse(os.path.exists(path))
                r = self.client.delete(f'/api/media/{b.id}/')
                self.assertEqual(r.status_code, 409)
                self.assertIn('scheduled', r.json()['error'])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class MediaCropTests(__import__('django.test', fromlist=['TestCase']).TestCase):
    def test_crop_makes_centered_copy(self):
        import io
        import tempfile
        from django.contrib.auth.models import User
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from PIL import Image
        from rest_framework.test import APIClient
        from apps.accounts.models import Organization, TeamMember, UserProfile
        with override_settings(MEDIA_ROOT=tempfile.mkdtemp()):
            org = Organization.objects.create(name='C', slug='c-crop')
            u = User.objects.create_user('cropper', password='Crop#Pass2026')
            UserProfile.objects.create(user=u, organization=org)
            TeamMember.objects.create(organization=org, user=u, role='owner')
            c = APIClient(); c.force_authenticate(u)
            img = Image.new('RGB', (1200, 800), (0, 0, 0))
            img.paste((255, 0, 0), (700, 300, 900, 500))   # red "apple" right of centre
            buf = io.BytesIO(); img.save(buf, 'JPEG')
            up = c.post('/api/media/', {'file': SimpleUploadedFile('apple.jpg', buf.getvalue(), content_type='image/jpeg')}, format='multipart')
            self.assertEqual(up.status_code, 201, up.data)
            # square crop centred on the red square: 800x800 starting at x=400
            res = c.post(f"/api/media/{up.data['id']}/crop/", {'x': 400 / 1200, 'y': 0, 'w': 800 / 1200, 'h': 1}, format='json')
            self.assertEqual(res.status_code, 201, res.data)
            self.assertEqual((res.data['width'], res.data['height']), (800, 800))
            self.assertIn('#Cropped', res.data['tags'])
            bad = c.post(f"/api/media/{up.data['id']}/crop/", {'x': 0.99, 'y': 0.99, 'w': 0.01, 'h': 0.01}, format='json')
            self.assertEqual(bad.status_code, 400)


class PhotoEditTests(__import__('django.test', fromlist=['TestCase']).TestCase):
    def test_filters_and_adjustments(self):
        from PIL import Image
        from apps.content.photo_edit import apply_edits, combined_settings, is_noop
        img = Image.new('RGB', (200, 200), (120, 120, 120))
        self.assertTrue(is_noop({'filter': 'original'}))
        moon = apply_edits(Image.new('RGB', (50, 50), (200, 40, 40)), {'filter': 'moon'})
        r, g, b = moon.getpixel((25, 25))
        self.assertLess(max(r, g, b) - min(r, g, b), 6)                 # black & white
        brighter = apply_edits(img, {'brightness': 60}).getpixel((100, 100))
        self.assertGreater(brighter[0], 120)
        warm = apply_edits(img, {'temperature': 80}).getpixel((100, 100))
        self.assertGreater(warm[0], warm[2])                              # warmer = more red than blue
        vig = apply_edits(img, {'vignette': 100})
        self.assertLess(vig.getpixel((2, 2))[0], vig.getpixel((100, 100))[0])   # darker corners
        self.assertEqual(combined_settings({'filter': 'clarendon', 'contrast': 90})['contrast'], 100)
