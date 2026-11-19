"""Several photos in one post (carousel / Facebook multi-photo) and Reels with an Instagram song."""
import io
import json
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import Organization, TeamMember, UserProfile
from apps.content.models import MediaAsset, Post, PostMedia, PostTarget
from apps.social_accounts import publish_service
from apps.social_accounts.models import SocialAccount


def _jpeg(name, color):
    buf = io.BytesIO()
    Image.new('RGB', (1080, 1080), color).save(buf, 'JPEG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/jpeg')


class FakeResp:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def json(self):
        return self._d


@override_settings(META_PUBLIC_MEDIA_BASE_URL='https://tunnel.example.com', META_PUBLISH_RETRY_DELAYS=())
class CarouselAndSongPublishTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Org')
        self.ig = SocialAccount.objects.create(organization=self.org, platform='instagram', account_id='999',
                                               external_id='999', username='brand', connection_source='meta_unified')
        self.fb = SocialAccount.objects.create(organization=self.org, platform='facebook', account_id='555',
                                               external_id='555', username='Page', connection_source='meta_oauth')
        for a in (self.ig, self.fb):
            a.set_access_token('TOKEN')
            a.save()
        self.post = Post.objects.create(organization=self.org, title='t', caption_text='Hello', post_type='feed')
        for i, color in enumerate(['red', 'green', 'blue']):
            asset = MediaAsset.objects.create(organization=self.org, file=_jpeg(f'p{i}.jpg', color),
                                              filename=f'p{i}.jpg', file_type='image', mime_type='image/jpeg')
            PostMedia.objects.create(organization=self.org, post=self.post, media_file=asset, order=i)

    def _router(self, calls):
        counter = {'n': 0}

        def fake(method, url, **kw):
            data = kw.get('data') or kw.get('params') or {}
            calls.append((method, url, dict(data), 'files' in kw))
            if url.endswith('/999/media'):
                counter['n'] += 1
                return FakeResp({'id': f'c{counter["n"]}', 'uri': 'https://rupload.example/x'})
            if '/c' in url.rsplit('/', 1)[-1] or url.rsplit('/', 1)[-1].startswith('c'):
                return FakeResp({'status_code': 'FINISHED'})
            if url.endswith('/999/media_publish'):
                return FakeResp({'id': 'igpost'})
            if url.endswith('/igpost'):
                return FakeResp({'permalink': 'https://instagram.com/p/abc'})
            if url.endswith('/555/photos'):
                return FakeResp({'id': f'fb{len(calls)}'})
            if url.endswith('/555/feed'):
                return FakeResp({'id': '555_77'})
            return FakeResp({'id': 'ok'})
        return fake

    def _publish(self, account, calls, extra_patches=()):
        target = PostTarget.objects.create(organization=self.org, post=self.post, account=account, status='queued')
        with mock.patch.object(publish_service.requests, 'request', side_effect=self._router(calls)), \
                mock.patch.object(publish_service.requests, 'post', return_value=FakeResp({'success': True})), \
                mock.patch.object(publish_service.requests, 'get', return_value=type('R', (), {'ok': True, 'json': lambda self: {'permalink': 'https://instagram.com/p/abc'}})()), \
                mock.patch.object(publish_service.time, 'sleep'):
            for p in extra_patches:
                p.start()
            try:
                return publish_service.publish_target_to_meta(target, poll_delays=(0,), retry_delays=())
            finally:
                for p in extra_patches:
                    p.stop()

    def test_instagram_carousel_with_three_photos(self):
        calls = []
        res = self._publish(self.ig, calls)
        self.assertTrue(res['success'], res)
        containers = [c for c in calls if c[1].endswith('/999/media')]
        self.assertEqual(len(containers), 4)  # 3 children + 1 carousel
        for child in containers[:3]:
            self.assertEqual(child[2]['is_carousel_item'], 'true')
            self.assertTrue(child[2]['image_url'].startswith('https://tunnel.example.com/'))
        self.assertEqual(containers[3][2]['media_type'], 'CAROUSEL')
        self.assertEqual(containers[3][2]['children'], 'c1,c2,c3')
        self.assertEqual(containers[3][2]['caption'], 'Hello')
        self.assertEqual(res['permalink'], 'https://instagram.com/p/abc')

    def test_facebook_multi_photo_post(self):
        calls = []
        res = self._publish(self.fb, calls)
        self.assertTrue(res['success'], res)
        uploads = [c for c in calls if c[1].endswith('/555/photos')]
        self.assertEqual(len(uploads), 3)
        self.assertTrue(all(c[2]['published'] == 'false' and c[3] for c in uploads))
        feed = [c for c in calls if c[1].endswith('/555/feed')][0]
        attached = [json.loads(v) for k, v in feed[2].items() if k.startswith('attached_media')]
        self.assertEqual(len(attached), 3)
        self.assertEqual(res['platform_post_id'], '555_77')

    def test_song_turns_photos_into_reel_with_audio(self):
        self.post.audio = {'id': '587784541076604', 'title': 'Birthday Wish', 'artist': 'Shuba'}
        self.post.post_type = 'reel'
        self.post.save()
        calls, built = [], []

        def fake_slideshow(paths, out, seconds_each=None, **kw):
            built.append(len(paths))
            open(out, 'wb').write(b'mp4')
            return out

        res = self._publish(self.ig, calls, [mock.patch.object(publish_service, 'build_photo_slideshow', side_effect=fake_slideshow)])
        self.assertTrue(res['success'], res)
        self.assertEqual(built, [3])
        container = [c for c in calls if c[1].endswith('/999/media')][0][2]
        self.assertEqual(container['media_type'], 'REELS')
        if publish_service._public_base():   # public address set: Meta gets the Reel as video_url
            self.assertIn('/reels/', container['video_url'])
        else:
            self.assertEqual(container['upload_type'], 'resumable')
        self.assertEqual(json.loads(container['audio_configuration'])['audio_id'], '587784541076604')

    def test_song_with_several_photos_as_post_stays_carousel(self):
        self.post.audio = {'id': '587784541076604'}
        self.post.post_type = 'feed'
        self.post.save()
        calls = []
        res = self._publish(self.ig, calls)
        self.assertTrue(res['success'], res)
        containers = [c[2] for c in calls if c[1].endswith('/999/media')]
        self.assertEqual(len(containers), 4)
        self.assertEqual(containers[3]['media_type'], 'CAROUSEL')
        self.assertFalse(any('audio_configuration' in c for c in containers))

    def test_song_on_facebook_posts_photos_only(self):
        self.post.audio = {'id': '5877'}
        self.post.post_type = 'reel'
        self.post.save()
        calls = []
        res = self._publish(self.fb, calls)
        self.assertTrue(res['success'], res)
        self.assertFalse([c for c in calls if '/videos' in c[1]])
        self.assertTrue([c for c in calls if c[1].endswith('/555/feed')])


class AudioSearchAndComposerTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Biz', slug='biz')
        self.user = User.objects.create_user('boss', password='Admin#Garden2026')
        UserProfile.objects.create(user=self.user, organization=self.org)
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')
        self.ig = SocialAccount.objects.create(organization=self.org, platform='instagram', account_id='1784',
                                               external_id='1784', username='brand', status='active',
                                               is_active=True, connection_source='meta_unified')
        self.ig.set_access_token('TOK')
        self.ig.save()
        self.api = APIClient()
        tok = self.api.post('/api/auth/login/', {'email': 'boss', 'password': 'Admin#Garden2026'}, format='json').data['access']
        self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {tok}')

    def test_browse_merges_trending_and_language_searches(self):
        from django.core.cache import cache
        cache.clear()

        def fake_get(url, params=None, **kw):
            q = (params or {}).get('search_query', 'trending')
            return FakeResp({'audio': [{'audio_id': f'id-{q}', 'title': f'Song {q}', 'display_artist': 'A'},
                                       {'audio_id': 'shared', 'title': 'Hit', 'display_artist': 'B'}]})
        with mock.patch('apps.social_accounts.media_service.requests.get', side_effect=fake_get) as mget:
            res = self.api.get(f'/api/accounts/{self.ig.id}/audio/?browse=1')
            self.assertEqual(res.status_code, 200, res.data)
            ids = [x['id'] for x in res.data['songs']]
            self.assertIn('id-trending', ids)
            self.assertIn('id-tamil', ids)
            self.assertEqual(ids.count('shared'), 1)
            calls = mget.call_count
            self.api.get(f'/api/accounts/{self.ig.id}/audio/?browse=1')  # cached: no new Meta calls
            self.assertEqual(mget.call_count, calls)

    def test_search_songs(self):
        from django.core.cache import cache
        cache.clear()
        reply = FakeResp({'audio': [{'audio_id': '587', 'title': 'Birthday Wish', 'display_artist': 'Shuba',
                                     'duration_in_ms': 153760, 'download_url': 'https://cdn/x.mp3',
                                     'cover_artwork_thumbnail_uri': 'https://cdn/c.jpg'}]})
        with mock.patch('apps.social_accounts.media_service.requests.get', return_value=reply) as mget:
            res = self.api.get(f'/api/accounts/{self.ig.id}/audio/?q=birthday')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['songs'][0], {'id': '587', 'title': 'Birthday Wish', 'artist': 'Shuba',
                                                'duration_ms': 153760, 'cover': 'https://cdn/c.jpg',
                                                'preview_url': 'https://cdn/x.mp3', 'kind': 'song'})
        first = mget.call_args_list[0]
        params = first[1]['params']
        self.assertEqual((params['audio_type'], params['user_id'], params['search_query']), ('music', '1784', 'birthday'))
        self.assertTrue(first[0][0].endswith('/ig_audio'))

    def test_draft_with_song_and_several_photos(self):
        ids = []
        for i in range(3):
            a = MediaAsset.objects.create(organization=self.org, uploaded_by=self.user, file=_jpeg(f'x{i}.jpg', 'red'),
                                          filename=f'x{i}.jpg', file_type='image', mime_type='image/jpeg')
            ids.append(a.id)
        res = self.api.post('/api/posts/', {
            'mode': 'draft', 'caption': 'hi', 'media_ids': ids, 'account_ids': [self.ig.id],
            'audio': {'id': '587', 'title': 'Birthday Wish', 'artist': 'Shuba', 'duration_ms': 153760, 'junk': 'x'},
        }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        post = Post.objects.get(pk=res.data['id'])
        self.assertEqual(post.post_type, 'feed')  # several photos stay a swipeable carousel
        self.assertEqual(post.audio, {'id': '587', 'title': 'Birthday Wish', 'artist': 'Shuba', 'duration_ms': 153760})
        self.assertEqual([m.media_file_id for m in post.media_items.order_by('order')], ids)
        res = self.api.post('/api/posts/', {
            'mode': 'draft', 'caption': 'hi', 'media_ids': ids, 'account_ids': [self.ig.id],
            'format_type': 'reel', 'audio': {'id': '587'},
        }, format='json')
        self.assertEqual(Post.objects.get(pk=res.data['id']).post_type, 'reel')
        res = self.api.post('/api/posts/', {
            'mode': 'draft', 'caption': 'hi', 'media_ids': ids[:1], 'account_ids': [self.ig.id], 'audio': {'id': '587'},
        }, format='json')
        self.assertEqual(Post.objects.get(pk=res.data['id']).post_type, 'reel')  # one photo + song -> Reel

    def test_collaborator_lookup(self):
        found = FakeResp({'business_discovery': {'username': 'bizentrixbytes', 'name': 'Bizentrix Bytes',
                                                 'profile_picture_url': 'https://cdn/p.jpg', 'followers_count': 120}})
        with mock.patch('apps.social_accounts.media_service.requests.get', return_value=found) as mget:
            res = self.api.get(f'/api/accounts/{self.ig.id}/users/lookup/?username=@BizentrixBytes')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['found'])
        self.assertEqual(res.data['name'], 'Bizentrix Bytes')
        self.assertIn('business_discovery.username(bizentrixbytes)', mget.call_args[1]['params']['fields'])
        missing = FakeResp({'error': {'code': 110, 'message': 'Invalid user id'}})
        with mock.patch('apps.social_accounts.media_service.requests.get', return_value=missing):
            res = self.api.get(f'/api/accounts/{self.ig.id}/users/lookup/?username=someone.personal')
        self.assertFalse(res.data['found'])
        self.assertIn('Personal accounts', res.data['note'])
        res = self.api.get(f'/api/accounts/{self.ig.id}/users/lookup/?username=bad name!')
        self.assertEqual(res.status_code, 400)


class TagsCollaboratorsLocationTests(CarouselAndSongPublishTests):
    """People tags, collaborators and a real location tag reach Instagram."""

    def _only_these(self):
        pass

    def test_carousel_tags_each_photo_and_parent_gets_location_and_collaborators(self):
        self.post.user_tags = [{'username': 'vicky', 'x': 0.2, 'y': 0.3, 'media_index': 0},
                               {'username': 'bharath', 'x': 0.7, 'y': 0.6, 'media_index': 2}]
        self.post.collaborators = ['bizentrix']
        self.post.location_id = '110970792263184'
        self.post.location = 'Chennai'
        self.post.save()
        calls = []
        res = self._publish(self.ig, calls)
        self.assertTrue(res['success'], res)
        containers = [c[2] for c in calls if c[1].endswith('/999/media')]
        self.assertEqual(json.loads(containers[0]['user_tags']), [{'username': 'vicky', 'x': 0.2, 'y': 0.3}])
        self.assertNotIn('user_tags', containers[1])
        self.assertEqual(json.loads(containers[2]['user_tags'])[0]['username'], 'bharath')
        parent = containers[3]
        self.assertEqual(parent['location_id'], '110970792263184')
        self.assertEqual(json.loads(parent['collaborators']), ['bizentrix'])
        self.assertNotIn('Chennai', parent['caption'])  # real location tag instead of caption text

    def test_reel_with_song_gets_name_tags(self):
        self.post.audio = {'id': '587'}
        self.post.post_type = 'reel'
        self.post.user_tags = [{'username': 'vicky', 'x': 0.2, 'y': 0.3, 'media_index': 1}]
        self.post.save()
        calls = []

        def fake_slideshow(paths, out, seconds_each=None, **kw):
            open(out, 'wb').write(b'mp4')
            return out

        self._publish(self.ig, calls, [mock.patch.object(publish_service, 'build_photo_slideshow', side_effect=fake_slideshow)])
        container = [c[2] for c in calls if c[1].endswith('/999/media')][0]
        self.assertEqual(json.loads(container['user_tags']), [{'username': 'vicky'}])


# don't re-run the parent's tests through the subclass
for _name in [n for n in dir(CarouselAndSongPublishTests) if n.startswith('test_')]:
    if _name in TagsCollaboratorsLocationTests.__dict__:
        continue
    setattr(TagsCollaboratorsLocationTests, _name, None)


class SaveExtrasTests(AudioSearchAndComposerTests):
    def test_draft_saves_tags_collaborators_location(self):
        res = self.api.post('/api/posts/', {
            'mode': 'draft', 'caption': 'hi', 'account_ids': [self.ig.id],
            'user_tags': [{'username': '@Vicky', 'x': 1.4, 'y': 0.5, 'media_index': 0}, {'username': 'bad name!'}],
            'collaborators': ['@a.b', 'c_d', 'e', 'f'], 'location_id': '1234567',
        }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        post = Post.objects.get(pk=res.data['id'])
        self.assertEqual(post.user_tags, [{'username': 'vicky', 'x': 1.0, 'y': 0.5, 'media_index': 0}])
        self.assertEqual(post.collaborators, ['a.b', 'c_d', 'e'])
        self.assertEqual(post.location_id, '1234567')

    def test_location_search_falls_back_with_note(self):
        err = FakeResp({'error': {'code': 10, 'message': 'requires Page Public Metadata Access'}})
        with mock.patch('apps.social_accounts.media_service.requests.get', return_value=err):
            res = self.api.get(f'/api/accounts/{self.ig.id}/locations/?q=chennai')
        self.assertEqual(res.data['places'], [])
        self.assertIn('App Review', res.data['note'])


for _name in [n for n in dir(AudioSearchAndComposerTests) if n.startswith('test_')]:
    if _name not in SaveExtrasTests.__dict__:
        setattr(SaveExtrasTests, _name, None)
