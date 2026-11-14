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
