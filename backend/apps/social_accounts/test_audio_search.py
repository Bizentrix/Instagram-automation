from unittest import mock

from django.core.cache import cache
from django.test import TestCase

from apps.accounts.models import Organization
from apps.social_accounts import media_service as ms
from apps.social_accounts.models import SocialAccount


class SmartSongSearchTests(TestCase):
    def setUp(self):
        cache.clear()
        org = Organization.objects.create(name='S', slug='s-audio')
        self.acc = SocialAccount.objects.create(organization=org, platform='instagram', account_id='1', username='brand')

    def test_spelling_variants(self):
        self.assertIn('vennilave', ms.spelling_variants('vennilavey'))
        self.assertEqual(ms.spelling_variants('vennilavey song')[0], 'vennilavey')
        self.assertNotIn('song', ms.spelling_variants('vennilavey song'))

    def test_finds_song_spelled_differently_and_original_audio(self):
        library = {
            ('vennilave', 'music'): [{'id': 'a1', 'title': 'Vennilave Vennilave', 'artist': 'Hariharan', 'duration_ms': 1, 'cover': '', 'preview_url': ''}],
            ('vennilavey', 'original_sound'): [{'id': 'o1', 'title': 'vennilavey cover', 'artist': 'someone', 'duration_ms': 1, 'cover': '', 'preview_url': ''}],
        }

        def fake(account, query='', audio_type='music'):
            return library.get(((query or '').lower(), audio_type), [])
        with mock.patch.object(ms, 'search_instagram_audio', side_effect=fake):
            res = ms.smart_audio_search(self.acc, 'vennilavey')
        ids = [s['id'] for s in res['songs']]
        self.assertEqual(set(ids), {'a1', 'o1'})
        self.assertEqual(ids[0], 'a1')                 # licensed song ranked first
        self.assertEqual(res['songs'][1]['kind'], 'original')
        self.assertIn('No exact match', res['note'])
        self.assertIn('vennilave', res['searched_as'])
