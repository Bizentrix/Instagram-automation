import shutil
import tempfile
from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from apps.automation import dm_flow
from apps.automation.models import DMFlowRun
from apps.comments.sync_service import ingest_incoming_comment

from .test_dm_flow import DMFlowTests as _Base

TMP_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TMP_MEDIA, PUBLIC_BASE_URL='https://abc.trycloudflare.com')
class DMFlowFileTests(_Base):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def _upload(self, name, data, ctype):
        return self.client.post('/api/automation/dm-flows/files/',
                                {'file': SimpleUploadedFile(name, data, content_type=ctype)}, format='multipart')

    def test_upload_pdf_and_reject_bad_type(self):
        r = self._upload('guide.pdf', b'%PDF-1.4 test', 'application/pdf')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['kind'], 'file')
        self.assertTrue(r.json()['path'].startswith('dm_files/'))
        self.assertTrue(r.json()['path'].endswith('/guide.pdf'))  # real name kept for Instagram
        self.assertEqual(self._upload('x.exe', b'MZ', 'application/octet-stream').status_code, 400)

    def test_webp_is_converted_to_jpg(self):
        from io import BytesIO
        from PIL import Image
        buf = BytesIO()
        Image.new('RGB', (20, 20), 'red').save(buf, 'WEBP')
        r = self._upload('pic.webp', buf.getvalue(), 'image/webp')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()['path'].endswith('.jpg'))
        self.assertEqual(r.json()['kind'], 'image')

    def test_file_only_flow_is_valid_and_path_is_sanitised(self):
        r = self.client.post('/api/automation/dm-flows/', {
            'account_id': self.acc.id, 'keywords': ['guide'],
            'flow': {'link_dm': {'url': '', 'file': {'path': '../../.env', 'name': 'x', 'kind': 'file'}}},
        }, format='json')
        self.assertEqual(r.status_code, 400)
        up = self._upload('guide.pdf', b'%PDF-1.4 test', 'application/pdf').json()
        r = self.client.post('/api/automation/dm-flows/', {
            'account_id': self.acc.id, 'keywords': ['guide'],
            'flow': {'link_dm': {'url': '', 'file': up}},
        }, format='json')
        self.assertEqual(r.status_code, 201, r.content)

    def test_file_sent_after_button_tap(self):
        up = self._upload('guide.pdf', b'%PDF-1.4 test', 'application/pdf').json()
        fid = self._create(link_dm={'url': 'https://example.com/x', 'file': up}, opening_dm={'enabled': True})
        ingest_incoming_comment(self.acc, {'platform_comment_id': 'f1', 'content': 'link',
                                           'author_username': 'fan', 'post_ext_id': 'm1'})
        run = DMFlowRun.objects.get(rule_id=fid)
        with mock.patch.object(dm_flow, '_send_file', wraps=dm_flow._send_file) as sent:
            dm_flow.handle_postback(self.acc, '55', f'SSFLOW:{run.id}')
        sent.assert_called_once()
        run.refresh_from_db()
        self.assertEqual(run.stage, 'link_sent')

    def test_public_file_url_and_attachment_payload(self):
        info = {'path': 'dm_files/a.pdf', 'kind': 'file'}
        self.assertEqual(dm_flow.public_file_url(info), 'https://abc.trycloudflare.com/media/dm_files/a.pdf')
        self.acc.account_id = self.acc.external_id = '1784'
        self.acc.connection_source = 'meta_unified'
        self.acc.save()
        with mock.patch.object(dm_flow, 'require_active_meta_token', return_value='tok'), \
                mock.patch.object(dm_flow.requests, 'post') as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = {'message_id': 'm'}
            dm_flow._send_file(self.acc, {'id': '55'}, info)
        body = post.call_args.kwargs['json']
        self.assertEqual(body['message'], {'attachment': {'type': 'file', 'payload': {
            'url': 'https://abc.trycloudflare.com/media/dm_files/a.pdf'}}})

    def test_temporary_address_sends_real_link(self):
        fid = self._create()
        run = DMFlowRun.objects.create(organization=self.org, rule_id=fid, account=self.acc, token='t1')
        with override_settings(PUBLIC_BASE_URL_IS_TEMPORARY=True):
            self.assertEqual(dm_flow.tracked_url(run, 'https://example.com/x'), 'https://example.com/x')
        with override_settings(PUBLIC_BASE_URL_IS_TEMPORARY=False):
            self.assertIn('/api/automation/r/t1/', dm_flow.tracked_url(run, 'https://example.com/x'))

    def test_old_comments_never_get_a_dm(self):
        fid = self._create()
        old = timezone.now() - timedelta(days=60)
        _, _, logs = ingest_incoming_comment(self.acc, {'platform_comment_id': 'o1', 'content': 'Link',
                                                         'author_username': 'old_fan', 'post_ext_id': 'm1',
                                                         'external_created_at': old})
        self.assertEqual(logs, [])
        self.assertFalse(DMFlowRun.objects.filter(rule_id=fid).exists())


class WebhookRegisterTests(_Base):
    @override_settings(META_APP_ID='123', META_APP_SECRET='sec', META_WEBHOOK_VERIFY_TOKEN='vt')
    def test_register_calls_app_subscriptions(self):
        from apps.automation import webhook_setup
        with mock.patch.object(webhook_setup.time, 'sleep'), \
                mock.patch.object(webhook_setup.requests, 'post') as post, \
                mock.patch.object(webhook_setup, '_subscribe_accounts'):
            post.return_value.ok = True
            post.return_value.content = b'{}'
            post.return_value.json.return_value = {'success': True}
            st = webhook_setup.register('https://abc.trycloudflare.com')
        self.assertEqual(st['state'], 'registered')
        args = post.call_args_list[0]
        self.assertTrue(args.args[0].endswith('/123/subscriptions'))
        self.assertEqual(args.kwargs['data']['callback_url'], 'https://abc.trycloudflare.com/api/comments/webhook/meta/')
        self.assertEqual(args.kwargs['data']['access_token'], '123|sec')


@override_settings(MEDIA_ROOT=TMP_MEDIA, PUBLIC_BASE_URL='https://abc.trycloudflare.com')
class InstantAndAllAccountsTests(_Base):
    def test_instant_is_default_and_offers_file_button(self):
        up = self.client.post('/api/automation/dm-flows/files/', {
            'file': SimpleUploadedFile('guide.pdf', b'%PDF-1.4', content_type='application/pdf')}, format='multipart').json()
        fid = self._create(link_dm={'url': 'https://example.com/x', 'file': up})
        sent = []
        with mock.patch.object(dm_flow, '_send_buttons', side_effect=lambda a, r, t, b: sent.append((r, b)) or 'm'):
            ingest_incoming_comment(self.acc, {'platform_comment_id': 'i1', 'content': 'link',
                                               'author_username': 'stranger', 'post_ext_id': 'm1'})
        run = DMFlowRun.objects.get(rule_id=fid)
        self.assertEqual(run.stage, 'link_sent')                # link in the very first DM
        recipient, buttons = sent[0]
        self.assertIn('comment_id', recipient)
        self.assertEqual([b['type'] for b in buttons], ['web_url', 'postback'])
        self.assertTrue(buttons[1]['payload'].startswith('SSFILE:'))
        with mock.patch.object(dm_flow, '_send_file') as send_file:
            dm_flow.handle_postback(self.acc, '99', buttons[1]['payload'])
        send_file.assert_called_once()
        self.assertEqual(send_file.call_args.args[1], {'id': '99'})

    def test_flow_for_all_accounts(self):
        from apps.social_accounts.models import SocialAccount
        other = SocialAccount.objects.create(organization=self.org, platform='instagram', account_id='demo_ig_88',
                                             external_id='demo_ig_88', username='second', access_token='demo',
                                             connection_source='demo')
        r = self.client.post('/api/automation/dm-flows/', {
            'account_id': 'all', 'keywords': ['link'], 'flow': {'link_dm': {'url': 'https://example.com/x'}},
        }, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertIsNone(r.json()['account'])
        for acc, cid in ((self.acc, 'a1'), (other, 'a2')):
            _, _, logs = ingest_incoming_comment(acc, {'platform_comment_id': cid, 'content': 'Link',
                                                       'author_username': f'u_{cid}', 'post_ext_id': 'p'})
            self.assertEqual([l.status for l in logs], ['success'])
        self.assertEqual(DMFlowRun.objects.filter(rule_id=r.json()['id']).count(), 2)
