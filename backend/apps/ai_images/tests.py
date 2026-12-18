import io
import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APITestCase

from apps.accounts.models import Organization, TeamMember, UserProfile
from apps.content.models import MediaAsset
from apps.social_accounts.models import SocialAccount

from . import renderer, services, sources
from .models import BrandKit, GeneratedSet

TMP_MEDIA = tempfile.mkdtemp(prefix='aiimg_test_')

RSS = b"""<?xml version="1.0"?>
<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel><title>TechCrunch</title>
<item><title>Levoit&#8217;s new air purifier is for pet odors</title><link>https://tc.com/a</link><guid>g1</guid>
<pubDate>Mon, 16 Nov 2026 10:00:00 +0000</pubDate>
<description>&lt;p&gt;The $99 purifier removes up to 70% of odors in one hour. It ships next month in the US.&lt;/p&gt;</description>
<media:content url="https://img/a.jpg" medium="image"/></item>
<item><title>No photo story</title><link>https://tc.com/b</link><guid>g2</guid><description>text</description></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>The Verge</title>
<entry><title>Phone launch</title><link rel="alternate" href="https://v.com/p"/><id>v1</id>
<updated>2026-11-16T09:00:00Z</updated><content type="html">&lt;img src="https://img/v.jpg"&gt; A new phone is here today with a bigger battery and faster chip.</content></entry></feed>"""


def jpeg_bytes(color=(40, 90, 160), size=(1200, 800)):
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, 'JPEG')
    return buf.getvalue()


def png_logo():
    buf = io.BytesIO()
    Image.new('RGBA', (300, 300), (60, 180, 90, 255)).save(buf, 'PNG')
    return buf.getvalue()


class ParseTests(TestCase):
    def test_rss_and_atom(self):
        title, items = sources.parse_feed(RSS)
        self.assertEqual(title, 'TechCrunch')
        self.assertEqual(items[0]['title'], 'Levoit’s new air purifier is for pet odors')
        self.assertEqual(items[0]['image_url'], 'https://img/a.jpg')
        self.assertIn('$99 purifier', items[0]['summary'])
        self.assertEqual(items[1]['image_url'], '')
        title, items = sources.parse_feed(ATOM)
        self.assertEqual((title, items[0]['link'], items[0]['image_url']), ('The Verge', 'https://v.com/p', 'https://img/v.jpg'))

    def test_takeaways_from_summary_without_ai(self):
        with mock.patch.object(sources, '_gemini_ready', return_value=False):
            r = sources.ai_slide_text('Purifier', 'The $99 purifier removes up to 70% of odors in one hour. It ships next month in the US.', 2)
        self.assertEqual(len(r['takeaways']), 2)
        self.assertTrue(r['takeaways'][0].startswith('The $99 purifier'))

    def test_hd_output_and_palette(self):
        small = Image.new('RGB', (400, 260), (30, 120, 200))
        buf = io.BytesIO(); small.save(buf, 'JPEG')
        img = renderer.render_text_slide('4:5', renderer.Brand(), 'Hello world headline', 'Tag', buf.getvalue())
        self.assertEqual(img.size, (1080, 1350))
        jpg = renderer.to_jpeg(img)
        with Image.open(io.BytesIO(jpg)) as im:
            self.assertEqual(im.size, (1080, 1350))
        self.assertIsNone(renderer.palette_from_logo(Image.new('RGB', (40, 40), 'white')))
        red = Image.new('RGBA', (60, 60), (0, 0, 0, 0)); red.paste((220, 30, 40, 255), (5, 5, 55, 55))
        accent, _, _ = renderer.palette_from_logo(red)
        self.assertTrue(accent[0] > 180 and accent[1] < 120)

    def test_watermark_and_photo_colour(self):
        orange = jpeg_bytes((230, 120, 20))
        acc = renderer.accent_from_photo(orange)
        self.assertTrue(acc[0] > 200 and acc[2] < 100, acc)
        self.assertIsNone(renderer.accent_from_photo(jpeg_bytes((128, 128, 128))))
        plain = renderer.render_text_slide('4:5', renderer.Brand(), 'Headline here', '', None)
        marked = renderer.render_text_slide('4:5', renderer.Brand(watermark='vennila@developer'), 'Headline here', '', None)
        corner = (850, 1290, 1060, 1340)
        self.assertNotEqual(plain.crop(corner).tobytes(), marked.crop(corner).tobytes())

    def test_wide_photo_is_not_cut_off(self):
        wide = Image.new('RGB', (1600, 900), (0, 0, 0))
        wide.paste((255, 0, 0), (0, 0, 40, 900))        # red strip on the far left
        wide.paste((0, 0, 255), (1560, 0, 1600, 900))   # blue strip on the far right
        out = renderer.fit_photo(wide, 1080, 1350)
        self.assertEqual(out.size, (1080, 1350))
        left, right = out.getpixel((5, 540)), out.getpixel((1074, 540))
        self.assertTrue(left[0] > 150 and right[2] > 150, (left, right))   # both edges still visible
        square = renderer.fit_photo(Image.new('RGB', (900, 1000), (10, 200, 10)), 1080, 1350)
        self.assertEqual(square.size, (1080, 1350))

    def test_bigger_image_urls(self):
        self.assertIn('https://tc.com/x.jpg', sources.bigger_image_urls('https://tc.com/x-300x200.jpg?w=640'))
        self.assertEqual(sources.bigger_image_urls('https://cdn/x.jpg'), [])

    def test_highlight(self):
        self.assertEqual(renderer.pick_highlight("Levoit's new air purifier"), 'new')
        self.assertEqual(renderer.pick_highlight('The $99 purifier removes'), '$99')


@override_settings(MEDIA_ROOT=TMP_MEDIA, AI_IMAGE_INLINE=True)
class GenerateApiTests(APITestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        sources._CACHE.clear()
        self.org = Organization.objects.create(name='Bizentrix', slug='biz')
        U = get_user_model()
        self.admin = U.objects.create_user(username='boss', password='pw12345!x')
        TeamMember.objects.create(organization=self.org, user=self.admin, role='owner')
        UserProfile.objects.get_or_create(user=self.admin, defaults={'organization': self.org})
        self.member = U.objects.create_user(username='mem', password='pw12345!x')
        TeamMember.objects.create(organization=self.org, user=self.member, role='editor')
        self.client.force_authenticate(self.admin)
        self.acc = SocialAccount.objects.create(organization=self.org, platform='instagram', account_id='1', username='bizentrix')

    def _patches(self):
        title, items = sources.parse_feed(RSS)
        for it in items:
            it['source'] = 'TechCrunch'
        return [
            mock.patch.object(sources, 'fetch_feed', return_value=items),
            mock.patch.object(sources, 'download_image', return_value=jpeg_bytes()),
            mock.patch.object(sources, '_page_image', return_value=''),
            mock.patch.object(sources, 'ai_background', return_value=None),
            mock.patch.object(sources, '_gemini_ready', return_value=False),
        ]

    def _run(self, fn):
        ps = self._patches()
        for p in ps:
            p.start()
        try:
            return fn()
        finally:
            for p in ps:
                p.stop()

    def test_brand_kit_logo_and_member_cannot_edit(self):
        res = self.client.get('/api/ai-images/brand/')
        self.assertEqual(res.data['brand_name'], 'Bizentrix')
        logo = io.BytesIO(png_logo())
        logo.name = 'logo.png'
        res = self.client.put('/api/ai-images/brand/', {'brand_name': 'BYTES NEWS', 'accent_color': 'ff5a1f',
                                                        'hashtags': 'News TechNews #India', 'logo': logo}, format='multipart')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data['logo_url'])
        self.assertEqual(res.data['hashtags'], ['#News', '#TechNews', '#India'])
        # colours come from the (green) logo automatically
        self.assertNotEqual(res.data['accent_color'].lower(), '#ff5a1f')
        r, g, b = (int(res.data['accent_color'][i:i + 2], 16) for i in (1, 3, 5))
        self.assertTrue(g > r and g > b, res.data['accent_color'])
        res = self.client.put('/api/ai-images/brand/', {'watermark': 'vennila@developer', 'tag_style': 'filled', 'auto_colors': 'false'}, format='multipart')
        self.assertEqual((res.data['watermark'], res.data['tag_style'], res.data['auto_colors']), ('vennila@developer', 'filled', False))
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.put('/api/ai-images/brand/', {'brand_name': 'X'}).status_code, 403)
        self.assertFalse(self.client.get('/api/ai-images/brand/').data['can_edit'])

    def test_news_list_marks_used(self):
        res = self._run(lambda: self.client.get('/api/ai-images/news/'))
        self.assertEqual(len(res.data['items']), 1)   # story without photo is skipped
        self.assertFalse(res.data['items'][0]['used'])

    def test_generate_news_carousel(self):
        res = self._run(lambda: self.client.post('/api/ai-images/generate/', {'mode': 'carousel', 'source': 'news', 'takeaways': 1}, format='json'))
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual([s['kind'] for s in res.data['slides']], ['cover', 'takeaway', 'outro'])
        self.assertEqual(len(res.data['media_ids']), 3)
        self.assertIn('(Swipe For Details 👉)', res.data['caption'])
        self.assertIn('🗞️ Source: TechCrunch', res.data['caption'])
        self.assertIn('#Bizentrix', res.data['caption'])
        a = MediaAsset._base_manager.get(pk=res.data['media_ids'][0])
        self.assertEqual((a.width, a.height), (1080, 1350))
        self.assertIn('#AIImage', a.tags)
        # the same story is not picked again automatically
        res2 = self._run(lambda: self.client.post('/api/ai-images/generate/', {'source': 'news'}, format='json'))
        self.assertEqual(res2.status_code, 400)
        news = self._run(lambda: self.client.get('/api/ai-images/news/'))
        self.assertTrue(news.data['items'][0]['used'])

    def test_generate_single_topic_square(self):
        res = self._run(lambda: self.client.post('/api/ai-images/generate/', {
            'mode': 'single', 'source': 'topic', 'size': '1:1',
            'topic': {'headline': 'Bizentrix launches a new AI tool', 'background': 'brand'}}, format='json'))
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(len(res.data['slides']), 1)
        self.assertNotIn('Swipe', res.data['caption'])
        a = MediaAsset._base_manager.get(pk=res.data['media_ids'][0])
        self.assertEqual((a.width, a.height), (1080, 1080))

    def test_topic_points_become_slides_and_edit_rerenders(self):
        res = self._run(lambda: self.client.post('/api/ai-images/generate/', {
            'mode': 'carousel', 'source': 'topic', 'takeaways': 2, 'takeaway_background': 'brand',
            'topic': {'headline': 'Five tips', 'points': ['Tip one is great', 'Tip two is better'], 'background': 'brand'}}, format='json'))
        self.assertEqual([s['text'] for s in res.data['slides'][1:3]], ['Tip one is great', 'Tip two is better'])
        sid, old = res.data['id'], res.data['media_ids']
        edit = self.client.patch(f'/api/ai-images/sets/{sid}/', {'slides': [
            {'index': 0, 'text': 'Five quick tips'}, {'index': 2, 'text': 'Tip two edited'}, {'index': 3}],
            'caption': 'new caption'}, format='json')
        self.assertEqual(edit.status_code, 200, edit.data)
        self.assertEqual([s['text'] for s in edit.data['slides']], ['Five quick tips', 'Tip two edited', ''])
        self.assertEqual(edit.data['caption'], 'new caption')
        self.assertFalse(MediaAsset._base_manager.filter(pk__in=old).exists())
        self.assertEqual(self.client.delete(f'/api/ai-images/sets/{sid}/').status_code, 204)
        self.assertFalse(GeneratedSet.objects.filter(pk=sid).exists())

    def test_topic_needs_headline_and_bad_link(self):
        res = self.client.post('/api/ai-images/generate/', {'source': 'topic', 'topic': {}}, format='json')
        self.assertEqual(res.status_code, 400)
        res = self.client.post('/api/ai-images/generate/', {'source': 'link', 'link': 'not a link'}, format='json')
        self.assertIn('http', res.data['error'])

    def test_generate_runs_in_background_and_page_polls(self):
        with override_settings(AI_IMAGE_INLINE=False), mock.patch('threading.Thread') as th:
            res = self.client.post('/api/ai-images/generate/', {'source': 'topic', 'topic': {'headline': 'Hello there'}}, format='json')
        self.assertEqual(res.status_code, 202)
        self.assertEqual(res.data['status'], 'working')
        self.assertTrue(th.return_value.start.called)
        self.assertEqual(self.client.get('/api/ai-images/sets/').data, [])   # unfinished sets are not listed
        # the background job fills the same set
        ps = self._patches()
        for p in ps:
            p.start()
        try:
            services._run_job(res.data['id'], self.org.id, self.admin.id, {'mode': 'single', 'source': 'topic', 'topic': {'headline': 'Hello there', 'background': 'brand'}}, inline=True)
        finally:
            for p in ps:
                p.stop()
        got = self.client.get(f"/api/ai-images/sets/{res.data['id']}/").data
        self.assertEqual((got['status'], len(got['slides'])), ('ready', 1))

    def test_autopilot_settings_and_run(self):
        res = self.client.put('/api/ai-images/autopilot/', {'enabled': True, 'every_hours': 2, 'account_ids': []}, format='json')
        self.assertEqual(res.status_code, 400)
        res = self.client.put('/api/ai-images/autopilot/', {'enabled': True, 'every_hours': 2, 'account_ids': [self.acc.id]}, format='json')
        self.assertTrue(res.data['autopilot']['enabled'])
        kit = BrandKit.objects.get(organization=self.org)
        self.assertFalse(services.autopilot_due(kit))   # first post after one interval
        with mock.patch('apps.scheduling.services.create_post_and_dispatch', return_value=({'post_id': 77}, 201)) as cp:
            res = self._run(lambda: self.client.post('/api/ai-images/autopilot/'))
        self.assertEqual(res.status_code, 200, res.data)
        sent = cp.call_args[0][2]
        self.assertEqual((sent['mode'], sent['account_ids'], len(sent['media_ids'])), ('now', [self.acc.id], 3))
        self.assertEqual(GeneratedSet.objects.get(pk=res.data['set_id']).post_id, 77)
        self.assertIn('Posted', res.data['brand']['autopilot']['last_status'])

    def test_make_video_from_ai_image_set(self):
        res = self._run(lambda: self.client.post('/api/ai-images/generate/', {
            'mode': 'carousel', 'source': 'topic', 'takeaways': 1, 'takeaway_background': 'brand',
            'topic': {'headline': 'AI Video Test', 'points': ['Step one fast'], 'background': 'brand'}}, format='json'))
        self.assertEqual(res.status_code, 201, res.data)
        sid = res.data['id']
        vres = self.client.post(f'/api/ai-images/sets/{sid}/make-video/', {'seconds_each': 2}, format='json')
        self.assertEqual(vres.status_code, 201, vres.data)
        self.assertEqual(vres.data['asset']['file_type'], 'video')
        self.assertTrue(vres.data['asset']['filename'].endswith('_reel.mp4'))
