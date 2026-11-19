import io
import os
import struct
import tempfile
import wave

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import Organization, TeamMember, UserProfile

TMP = tempfile.mkdtemp(prefix='ownaudio_')


def wav_bytes(seconds=6, rate=8000):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b''.join(struct.pack('<h', int(8000 * ((i // 20) % 2 * 2 - 1))) for i in range(seconds * rate)))
    return buf.getvalue()


@override_settings(MEDIA_ROOT=TMP)
class OwnAudioAndTextTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name='A', slug='a-own')
        self.u = User.objects.create_user('aud', password='Aud#Pass2026x')
        UserProfile.objects.create(user=self.u, organization=org)
        TeamMember.objects.create(organization=org, user=self.u, role='owner')
        self.c = APIClient(); self.c.force_authenticate(self.u)

    def test_upload_audio_and_reel_uses_chosen_part(self):
        res = self.c.post('/api/media/audio/', {'file': SimpleUploadedFile('my song.wav', wav_bytes(), content_type='audio/wav')}, format='multipart')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['kind'], 'own')
        self.assertTrue(5500 <= res.data['duration_ms'] <= 6500, res.data['duration_ms'])
        bad = self.c.post('/api/media/audio/', {'file': SimpleUploadedFile('x.exe', b'123', content_type='application/octet-stream')}, format='multipart')
        self.assertEqual(bad.status_code, 400)

        from apps.scheduling.services import _clean_audio
        cleaned = _clean_audio({**res.data, 'start_ms': 2000, 'clip_ms': 3000})
        self.assertEqual((cleaned['kind'], cleaned['start_ms'], cleaned['clip_ms']), ('own', 2000, 3000))
        self.assertEqual(_clean_audio({'id': 'x', 'kind': 'own', 'file': '../../etc/passwd'}).get('kind'), None)

        from apps.social_accounts import publish_service as ps
        from apps.content.models import Post
        post = Post(title='t', audio=cleaned); post.pk = 1
        photo = os.path.join(TMP, 'p.jpg'); Image.new('RGB', (600, 600), (10, 120, 200)).save(photo)
        out = os.path.join(TMP, 'reel.mp4')
        own = ps.own_audio_of(post)
        self.assertIsNotNone(own)
        ps.build_photo_slideshow([photo], out, seconds_each=3, audio_path=own['path'], audio_start=2)
        self.assertGreater(os.path.getsize(out), 1000)
        self.assertEqual(ps._audio_configuration(post), {'own': True})

    def test_text_and_overlay_are_drawn(self):
        from apps.content.photo_edit import draw_overlays, draw_texts
        base = Image.new('RGB', (400, 400), (0, 0, 0))
        out = draw_texts(base, [{'text': 'HELLO', 'x': 0.5, 'y': 0.5, 'size': 0.1, 'color': '#ffffff', 'font': 'strong'}])
        self.assertGreater(max(out.crop((150, 170, 250, 230)).getdata())[0], 200)   # white letters in the middle
        logo = Image.new('RGBA', (100, 100), (255, 0, 0, 255))
        out2 = draw_overlays(base, [{'media_id': 1, 'x': 0.9, 'y': 0.1, 'w': 0.2, 'opacity': 1}], lambda _id: logo)
        self.assertEqual(out2.getpixel((360, 40))[:3], (255, 0, 0))                    # logo top-right
        self.assertEqual(out2.getpixel((40, 360))[:3], (0, 0, 0))


class InstagramSongLengthTests(TestCase):
    def test_clean_keeps_song_length(self):
        from apps.scheduling.services import _clean_audio
        self.assertEqual(_clean_audio({'id': '123', 'clip_ms': 30000})['clip_ms'], 30000)
        self.assertEqual(_clean_audio({'id': '123', 'clip_ms': 999999})['clip_ms'], 90000)
        self.assertNotIn('clip_ms', _clean_audio({'id': '123'}))


@override_settings(MEDIA_ROOT=TMP)
class InstagramSongPartTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name='B', slug='b-igpart')
        self.u = User.objects.create_user('igpart', password='Aud#Pass2026x')
        UserProfile.objects.update_or_create(user=self.u, defaults={'organization': org})
        TeamMember.objects.get_or_create(user=self.u, organization=org, defaults={'role': 'admin'})
        self.c = APIClient(); self.c.force_authenticate(self.u)

    def test_rejects_other_hosts(self):
        r = self.c.post('/api/media/audio/instagram/', {'url': 'https://evil.example.com/a.mp3'}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.c.post('/api/media/audio/instagram/', {'url': 'http://scontent.fbcdn.net/a.mp4'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_downloads_song_as_own_audio(self):
        from unittest import mock

        class Resp:
            status_code = 200
            headers = {'Content-Type': 'audio/wav'}
            def iter_content(self, n):
                yield wav_bytes(5)

        with mock.patch('requests.get', return_value=Resp()):
            r = self.c.post('/api/media/audio/instagram/', {
                'url': 'https://scontent.xx.fbcdn.net/song.m4a', 'title': 'Boys Love', 'artist': 'Anirudh', 'audio_id': '42'},
                format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['kind'], 'own'); self.assertEqual(r.data['source'], 'instagram')
        self.assertGreater(r.data['duration_ms'], 4000)
        from apps.scheduling.services import _clean_audio
        clean = _clean_audio({**r.data, 'start_ms': 1000, 'clip_ms': 3000})
        self.assertEqual((clean['kind'], clean['source'], clean['start_ms']), ('own', 'instagram', 1000))
