from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from apps.accounts.models import Organization, UserProfile
from apps.automation.dm_flow import handle_postback, parse_messaging_events
from apps.automation.models import AutomationRule, DMFlowRun
from apps.comments.sync_service import ingest_incoming_comment
from apps.social_accounts.models import SocialAccount


class DMFlowTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Org')
        self.user = get_user_model().objects.create_user(username='u', email='u@x.com', password='pw12345!')
        prof, _ = UserProfile.objects.get_or_create(user=self.user, defaults={'organization': self.org})
        if prof.organization_id != self.org.id:
            prof.organization = self.org
            prof.save()
        self.acc = SocialAccount.objects.create(
            organization=self.org, platform='instagram', account_id='demo_ig_77', external_id='demo_ig_77',
            username='brand', access_token='demo', connection_source='demo',
        )
        self.client.force_authenticate(self.user)

    def _create(self, **flow):
        r = self.client.post('/api/automation/dm-flows/', {
            'name': 'Link', 'account_id': self.acc.id, 'keywords': ['link'],
            'flow': {'link_dm': {'url': 'https://example.com/x'}, **flow},
        }, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()['id']

    def test_validation_needs_link(self):
        r = self.client.post('/api/automation/dm-flows/', {'account_id': self.acc.id, 'keywords': ['link']}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('link', r.json()['error'].lower())

    def test_full_flow(self):
        fid = self._create(opening_dm={'enabled': True})
        _, _, logs = ingest_incoming_comment(self.acc, {'platform_comment_id': 'c1', 'content': 'Link pls',
                                                         'author_username': 'fan', 'post_ext_id': 'm1'})
        self.assertEqual([l.status for l in logs], ['success'])
        run = DMFlowRun.objects.get(rule_id=fid)
        self.assertEqual(run.stage, 'dm_sent')
        evs = parse_messaging_events({'object': 'instagram', 'entry': [{'id': 'demo_ig_77', 'messaging': [
            {'sender': {'id': '55'}, 'postback': {'payload': f'SSFLOW:{run.id}'}}]}]})
        handle_postback(self.acc, evs[0]['sender_id'], evs[0]['payload'])
        run.refresh_from_db()
        self.assertEqual(run.stage, 'link_sent')
        self.assertEqual(self.client.get(f'/api/automation/r/{run.token}/').status_code, 302)
        # same person again on the same post -> no second DM
        _, _, logs = ingest_incoming_comment(self.acc, {'platform_comment_id': 'c2', 'content': 'link',
                                                         'author_username': 'fan', 'post_ext_id': 'm1'})
        self.assertEqual(logs, [])

    def test_keyword_word_match_and_post_filter(self):
        fid = self._create()
        AutomationRule.objects.filter(pk=fid).update(post_ids=['m9'])
        _, _, logs = ingest_incoming_comment(self.acc, {'platform_comment_id': 'c3', 'content': 'link',
                                                         'author_username': 'a', 'post_ext_id': 'other'})
        self.assertEqual(logs, [])
        _, _, logs = ingest_incoming_comment(self.acc, {'platform_comment_id': 'c4', 'content': 'blinking lights',
                                                         'author_username': 'b', 'post_ext_id': 'm9'})
        self.assertEqual(logs, [])

    def test_flow_limited_to_one_post_keeps_preview(self):
        r = self.client.post('/api/automation/dm-flows/', {
            'name': 'Link', 'account_id': self.acc.id, 'keywords': ['link'], 'post_ids': ['m9'],
            'post_previews': [{'id': 'm9', 'image': 'https://cdn/x.jpg', 'caption': 'Ganesh post',
                               'permalink': 'https://www.instagram.com/p/abc/'},
                              {'id': 'other', 'image': 'https://cdn/y.jpg'}],
            'flow': {'link_dm': {'url': 'https://example.com/x'}},
        }, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        fid = r.json()['id']
        posts = self.client.get('/api/automation/dm-flows/').json()
        flow = next(f for f in (posts.get('results', posts) if isinstance(posts, dict) else posts) if f['id'] == fid)
        self.assertEqual(flow['posts'], [{'id': 'm9', 'image': 'https://cdn/x.jpg', 'caption': 'Ganesh post',
                                          'permalink': 'https://www.instagram.com/p/abc/', 'type': '', 'timestamp': ''}])
        self.assertNotIn('post_previews', flow['flow'])
        # editing only the message keeps the saved post preview
        self.client.patch(f'/api/automation/dm-flows/{fid}/', {'flow': {'link_dm': {'url': 'https://example.com/y'}}}, format='json')
        self.assertEqual(self.client.get(f'/api/automation/dm-flows/{fid}/').json()['posts'][0]['caption'], 'Ganesh post')
        # comment on another post does nothing, on the chosen post sends the DM
        _, _, logs = ingest_incoming_comment(self.acc, {'platform_comment_id': 'p1', 'content': 'link',
                                                         'author_username': 'a', 'post_ext_id': 'other'})
        self.assertEqual(logs, [])
        _, _, logs = ingest_incoming_comment(self.acc, {'platform_comment_id': 'p2', 'content': 'link',
                                                         'author_username': 'a', 'post_ext_id': 'm9'})
        self.assertEqual([l.status for l in logs], ['success'])

    def test_skip_button_sends_link_directly(self):
        fid = self._create(opening_dm={'enabled': False})
        ingest_incoming_comment(self.acc, {'platform_comment_id': 'c5', 'content': 'LINK',
                                           'author_username': 'z', 'post_ext_id': 'm1'})
        self.assertEqual(DMFlowRun.objects.get(rule_id=fid).stage, 'link_sent')


class DMFlowPollerAndActivityTests(APITestCase):
    """Comments are read every ~30 s (no webhooks needed) and the activity explains each result."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.org = Organization.objects.create(name='Org')
        self.user = get_user_model().objects.create_user(username='u', email='u@x.com', password='pw12345!')
        prof, _ = UserProfile.objects.get_or_create(user=self.user, defaults={'organization': self.org})
        if prof.organization_id != self.org.id:
            prof.organization = self.org
            prof.save()
        self.acc = SocialAccount.objects.create(
            organization=self.org, platform='instagram', account_id='1784', external_id='1784',
            username='angel__butterfly143', connection_source='meta_unified',
        )
        self.acc.set_access_token('TOKEN')
        self.acc.save()
        self.client.force_authenticate(self.user)
        r = self.client.post('/api/automation/dm-flows/', {
            'name': 'Pic', 'account_id': self.acc.id, 'keywords': ['pic'], 'post_ids': ['m1'],
            'flow': {'link_dm': {'url': 'https://example.com/x'}},
        }, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.fid = r.json()['id']

    def test_poll_reads_post_comments_and_explains(self):
        from unittest import mock
        from django.utils import timezone
        now = timezone.now().strftime('%Y-%m-%dT%H:%M:%S+0000')
        rows = {'data': [
            {'id': 'c1', 'text': 'pic please', 'username': 'fan1', 'timestamp': now, 'from': {'id': '9', 'username': 'fan1'}},
            {'id': 'c2', 'text': 'nice', 'username': 'fan2', 'timestamp': now, 'from': {'id': '8', 'username': 'fan2'}},
            {'id': 'c3', 'text': 'pic', 'username': 'angel__butterfly143', 'timestamp': now,
             'from': {'id': '1784', 'username': 'angel__butterfly143'}},
        ]}

        class R:
            def __init__(self, d):
                self.d = d
                self.ok = True
                self.status_code = 200

            def json(self):
                return self.d

        with mock.patch('requests.get', return_value=R(rows)) as mget, \
                mock.patch('apps.automation.dm_flow.requests.post', return_value=R({'message_id': 'mid', 'id': 'r1'})), \
                mock.patch('apps.automation.dm_flow.post_comment_reply_on_meta', return_value='r1', create=True):
            res = self.client.post(f'/api/automation/dm-flows/{self.fid}/activity/')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(any('/m1/comments' in c[0][0] for c in mget.call_args_list))
        items = {i['username']: i for i in res.json()['items']}
        self.assertIn('fan1', items)
        self.assertIn('fan2', items)
        self.assertNotIn('angel__butterfly143', items)          # own comments are never DMed
        self.assertIn("doesn't contain", items['fan2']['message'])
        self.assertEqual(res.json()['own_comment']['text'], 'pic')
        self.assertTrue(res.json()['checks'][0]['ok'])
        self.assertEqual(items['fan1']['state'], 'sent', items['fan1'])
