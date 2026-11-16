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

    def test_skip_button_sends_link_directly(self):
        fid = self._create(opening_dm={'enabled': False})
        ingest_incoming_comment(self.acc, {'platform_comment_id': 'c5', 'content': 'LINK',
                                           'author_username': 'z', 'post_ext_id': 'm1'})
        self.assertEqual(DMFlowRun.objects.get(rule_id=fid).stage, 'link_sent')
