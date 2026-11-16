import io
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from apps.accounts.models import Organization
from apps.content.models import MediaAsset, Post, PostMedia, PostTarget
from apps.social_accounts import publish_service
from apps.social_accounts.models import SocialAccount


def _jpeg():
    buf = io.BytesIO()
    Image.new('RGB', (20, 20), (200, 50, 80)).save(buf, 'JPEG')
    return SimpleUploadedFile('flower.jpg', buf.getvalue(), content_type='image/jpeg')


class FakeResp:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def json(self):
        return self._d


@override_settings(META_PUBLIC_MEDIA_BASE_URL='', META_PUBLISH_RETRY_DELAYS=())
class LocalMediaPublishTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Org')
        self.page = SocialAccount.objects.create(
            organization=self.org, platform='facebook', account_id='555', external_id='555',
            username='Bizentrix Test', connection_source='meta_oauth')
        self.ig = SocialAccount.objects.create(
            organization=self.org, platform='instagram', account_id='999', external_id='999',
            username='bizentrix', linked_page_id='555', connection_source='meta_oauth')
        for a in (self.page, self.ig):
            if hasattr(a, 'set_access_token'):
                a.set_access_token('TOKEN')
                a.save()
        asset = MediaAsset.objects.create(organization=self.org, file=_jpeg(), filename='flower.jpg',
                                          file_type='image', mime_type='image/jpeg')
        self.post = Post.objects.create(organization=self.org, title='t', caption_text='Hello', post_type='feed')
        PostMedia.objects.create(organization=self.org, post=self.post, media_file=asset, order=0)

    def _router(self, calls):
        def fake(method, url, **kw):
            calls.append((method, url, sorted((kw.get('data') or kw.get('params') or {}).keys()), 'files' in kw))
            if url.endswith('/555/photos') and kw.get('data', {}).get('published') == 'false':
                return FakeResp({'id': 'ph1'})
            if url.endswith('/ph1'):
                return FakeResp({'images': [{'source': 'https://scontent.fbcdn.net/x.jpg', 'width': 20, 'height': 20}]})
            if url.endswith('/999/media'):
                return FakeResp({'id': 'cont1'})
            if url.endswith('/cont1'):
                return FakeResp({'status_code': 'FINISHED'})
            if url.endswith('/999/media_publish'):
                return FakeResp({'id': 'igpost1'})
            if url.endswith('/igpost1'):
                return FakeResp({'permalink': 'https://instagram.com/p/x'})
            if url.endswith('/555/photos'):
                return FakeResp({'id': 'fbph', 'post_id': '555_1'})
            return FakeResp({'id': 'ok'})
        return fake

    def test_instagram_uses_facebook_cdn_when_no_public_url(self):
        target = PostTarget.objects.create(organization=self.org, post=self.post, account=self.ig, status='queued')
        calls = []
        with mock.patch.object(publish_service.requests, 'request', side_effect=self._router(calls)), \
                mock.patch.object(publish_service.time, 'sleep'):
            res = publish_service.publish_target_to_meta(target, poll_delays=(0,), retry_delays=())
        self.assertTrue(res['success'])
        upload = [c for c in calls if c[1].endswith('/555/photos')]
        self.assertTrue(upload and upload[0][3], 'photo must be uploaded as a file to the linked Page')
        container = [c for c in calls if c[1].endswith('/999/media')]
        self.assertIn('image_url', container[0][2])

    def test_facebook_uploads_file_instead_of_dropping_the_photo(self):
        target = PostTarget.objects.create(organization=self.org, post=self.post, account=self.page, status='queued')
        calls = []
        with mock.patch.object(publish_service.requests, 'request', side_effect=self._router(calls)):
            res = publish_service.publish_target_to_meta(target, retry_delays=())
        self.assertTrue(res['success'])
        self.assertTrue(any(c[1].endswith('/555/photos') and c[3] for c in calls))
        self.assertFalse(any(c[1].endswith('/feed') for c in calls), 'must not fall back to a text-only post')


class InstagramImageFitTests(TestCase):
    def test_wide_photo_is_padded_into_instagram_range(self):
        import tempfile, os
        from apps.social_accounts.publish_service import _fit_image_for_instagram
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'wide.png')
        Image.new('RGB', (560, 286), (120, 60, 200)).save(p)   # ~1.96:1, like the flower photo
        out = _fit_image_for_instagram(p)
        with Image.open(out) as im:
            r = im.width / im.height
            self.assertTrue(0.8 <= r <= 1.91, r)
            self.assertGreaterEqual(im.width, 1080)

    def test_good_jpeg_is_left_untouched(self):
        import tempfile, os
        from apps.social_accounts.publish_service import _fit_image_for_instagram
        p = os.path.join(tempfile.mkdtemp(), 'ok.jpg')
        Image.new('RGB', (1080, 1350)).save(p, 'JPEG')
        self.assertEqual(_fit_image_for_instagram(p), p)


@override_settings(META_PUBLIC_MEDIA_BASE_URL='', META_PUBLISH_RETRY_DELAYS=(), META_CONTAINER_POLL_DELAYS=(0,))
class InstagramResumableVideoTests(TestCase):
    """Instagram account WITHOUT a Facebook Page (Continue with Instagram) posting a Reel from this PC."""

    def setUp(self):
        self.org = Organization.objects.create(name='Org2')
        self.ig = SocialAccount.objects.create(
            organization=self.org, platform='instagram', account_id='777', external_id='777',
            username='auto_mation45', linked_page_id='', connection_source='meta_oauth')
        self.ig.set_access_token('TOKEN')
        self.ig.save()
        video = SimpleUploadedFile('clip.mp4', b'\x00\x00\x00\x18ftypmp42' + b'0' * 2000, content_type='video/mp4')
        asset = MediaAsset.objects.create(organization=self.org, file=video, filename='clip.mp4',
                                          file_type='video', mime_type='video/mp4')
        self.post = Post.objects.create(organization=self.org, title='t', caption_text='Reel!', post_type='reel')
        PostMedia.objects.create(organization=self.org, post=self.post, media_file=asset, order=0)

    def test_reel_uploads_bytes_directly_without_public_url(self):
        calls, uploads = [], []

        def fake_request(method, url, **kw):
            calls.append((method, url, dict(kw.get('data') or kw.get('params') or {})))
            if url.endswith('/777/media'):
                return FakeResp({'id': 'cont9', 'uri': 'https://rupload.facebook.com/ig-api-upload/v25.0/cont9'})
            if url.endswith('/cont9'):
                return FakeResp({'status_code': 'FINISHED'})
            if url.endswith('/777/media_publish'):
                return FakeResp({'id': 'reel1'})
            return FakeResp({})

        def fake_post(url, headers=None, data=None, timeout=None):
            uploads.append((url, headers, len(data.read())))
            return FakeResp({'success': True})

        target = PostTarget.objects.create(organization=self.org, post=self.post, account=self.ig, status='queued')
        with mock.patch.object(publish_service.requests, 'request', side_effect=fake_request), \
                mock.patch.object(publish_service.requests, 'post', side_effect=fake_post), \
                mock.patch.object(publish_service.time, 'sleep'):
            res = publish_service.publish_target_to_meta(target, retry_delays=())
        self.assertTrue(res['success'])
        container = [c for c in calls if c[1].endswith('/777/media')][0][2]
        self.assertEqual(container.get('upload_type'), 'resumable')
        self.assertEqual(container.get('media_type'), 'REELS')
        self.assertNotIn('video_url', container)
        self.assertEqual(uploads[0][0], 'https://rupload.facebook.com/ig-api-upload/v25.0/cont9')
        self.assertEqual(uploads[0][1]['Authorization'], 'OAuth TOKEN')
        self.assertGreater(uploads[0][2], 0)

    def test_photo_without_page_gives_clear_message(self):
        img = MediaAsset.objects.create(organization=self.org, file=_jpeg(), filename='p.jpg',
                                        file_type='image', mime_type='image/jpeg')
        post = Post.objects.create(organization=self.org, title='p', caption_text='Photo', post_type='feed')
        PostMedia.objects.create(organization=self.org, post=post, media_file=img, order=0)
        target = PostTarget.objects.create(organization=self.org, post=post, account=self.ig, status='queued')
        with self.assertRaises(publish_service.MetaPublishError) as ctx:
            publish_service.publish_target_to_meta(target, retry_delays=())
        self.assertIn('Videos/Reels already work', ctx.exception.message)


class ReconcileDeletedPostsTests(TestCase):
    def test_post_deleted_on_instagram_leaves_sent(self):
        from apps.social_accounts.meta_service import reconcile_deleted_posts
        from apps.social_accounts import meta_service
        org = Organization.objects.create(name='Org3')
        ig = SocialAccount.objects.create(organization=org, platform='instagram', account_id='888',
                                          external_id='888', username='auto_mation45', connection_source='meta_oauth')
        ig.set_access_token('TOKEN'); ig.save()
        post = Post.objects.create(organization=org, title='t', caption_text='x', post_type='feed')
        kept = PostTarget.objects.create(organization=org, post=post, account=ig, status='published', external_post_id='alive')
        post2 = Post.objects.create(organization=org, title='t2', caption_text='y', post_type='feed')
        gone = PostTarget.objects.create(organization=org, post=post2, account=ig, status='published', external_post_id='gone')

        def fake_get(url, params=None, timeout=None):
            class R:
                def json(self_inner):
                    if url.endswith('/gone'):
                        return {'error': {'code': 100, 'error_subcode': 33,
                                          'message': "Object with ID 'gone' does not exist"}}
                    return {'id': 'alive'}
            return R()

        with mock.patch.object(meta_service.requests, 'get', side_effect=fake_get):
            self.assertEqual(reconcile_deleted_posts(ig), 1)
        kept.refresh_from_db(); gone.refresh_from_db()
        self.assertEqual(kept.status, 'published')
        self.assertEqual(gone.status, 'cancelled')
        self.assertIn('Deleted on Instagram', gone.error_message)
