import json
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import BrandVoiceSettings, Organization, TeamMember, UserProfile
from apps.automation.models import AutomationLog, AutomationRule
from apps.comments.models import AIReplySuggestion, Comment, CommentReply
from apps.comments.sync_service import ingest_incoming_comment
from apps.social_accounts.models import SocialAccount

User = get_user_model()


def _mock_graph_ok(payload, status_code=200):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.text = json.dumps(payload)
    return resp


class Step8AutomationRulesTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Auto Agency', slug='auto-agency', brand_voice='Crisp & helpful')
        self.other_org = Organization.objects.create(name='Other Auto', slug='other-auto')

        self.user = User.objects.create_user(username='auto_owner', email='auto@example.com', password='Password123!')
        self.other_user = User.objects.create_user(username='other_auto', email='otherauto@example.com', password='Password123!')
        UserProfile.objects.create(user=self.user, organization=self.org, role='Owner')
        UserProfile.objects.create(user=self.other_user, organization=self.other_org, role='Owner')
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')
        TeamMember.objects.create(organization=self.other_org, user=self.other_user, role='owner')

        BrandVoiceSettings.objects.create(
            organization=self.org,
            brand_prompt='Direct, polite creative team.',
            tone='Friendly',
        )

        self.ig_acc = SocialAccount.objects.create(
            organization=self.org,
            platform='instagram',
            account_id='ig_auto_1',
            external_id='ig_auto_1',
            username='auto_ig',
            access_token='EAAG_AUTO_IG',
            token_expires_at=timezone.now() + timedelta(days=30),
            status='active',
            is_active=True,
        )
        self.fb_acc = SocialAccount.objects.create(
            organization=self.org,
            platform='facebook',
            account_id='fb_auto_2',
            external_id='fb_auto_2',
            username='Auto Page',
            access_token='EAAG_AUTO_FB',
            token_expires_at=timezone.now() + timedelta(days=30),
            status='active',
            is_active=True,
        )

        self.client = APIClient()
        self.other_client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.other_client.force_authenticate(user=self.other_user)

    def test_keyword_dm_and_spam_shield_and_per_account_rate_limits(self):
        # 1. Create Keyword -> Reply & DM rule scoped with rate_limit_per_hour=2
        kw_res = self.client.post(
            '/api/automation/rules/',
            {
                'name': 'Template Keyword DM',
                'category': 'Growth & Leads',
                'trigger_type': 'keyword_match',
                'trigger_keyword': 'TEMPLATE, GUIDE',
                'action_type': 'auto_reply_dm',
                'action_payload': 'Here is your template pack link, {author}!',
                'rate_limit_per_hour': 2,
                'account': self.ig_acc.id,
            },
            format='json',
        )
        self.assertEqual(kw_res.status_code, status.HTTP_201_CREATED)
        kw_rule_id = kw_res.data['id']

        # 2. Create Spam/Link Shield -> Hide Comment rule
        spam_res = self.client.post(
            '/api/automation/rules/',
            {
                'name': 'Crypto Link Shield',
                'category': 'Auto-Moderation',
                'trigger_type': 'spam_link_shield',
                'trigger_keyword': 't.me, crypto',
                'action_type': 'hide_comment',
                'action_payload': 'Hide spam or unsolicited links',
                'rate_limit_per_hour': 20,
            },
            format='json',
        )
        self.assertEqual(spam_res.status_code, status.HTTP_201_CREATED)

        fake_ai = MagicMock()
        fake_ai.models.generate_content.side_effect = [
            MagicMock(text=json.dumps({'sentiment': 'spam'})),
            MagicMock(text=json.dumps({'sentiment': 'inquiry'})),
            MagicMock(text=json.dumps({'sentiment': 'inquiry'})),
            MagicMock(text=json.dumps({'sentiment': 'inquiry'})),
        ]

        with (
            patch('apps.ai_assistant.gemini_service.get_gemini_client', return_value=fake_ai),
            patch('apps.comments.meta_comments_service.requests.post', return_value=_mock_graph_ok({'id': 'graph_1', 'message_id': 'dm_1'})) as mock_post,
        ):
            # A) Spam comment ALSO containing keyword "GUIDE" -> Spam Shield runs FIRST and hides it; keyword DM does NOT fire!
            spam_c, _, spam_logs = ingest_incoming_comment(self.ig_acc, {
                'platform_comment_id': 'c_spam_1',
                'author_name': 'bot99',
                'author_username': 'bot99',
                'content': 'Free GUIDE + crypto signals at https://t.me/scam!',
            })
            self.assertTrue(spam_c.is_hidden)
            self.assertEqual(spam_c.status, 'hidden')
            self.assertEqual(len(spam_logs), 1)
            self.assertEqual(spam_logs[0].action_taken, 'hide_comment')
            self.assertEqual(spam_logs[0].status, 'success')

            # B) Three valid keyword comments on ig_acc -> 1st & 2nd succeed, 3rd hits per-account rate_limit_per_hour=2!
            c1, _, l1 = ingest_incoming_comment(self.ig_acc, {
                'platform_comment_id': 'c_kw_1',
                'author_name': 'User One',
                'author_username': 'userone',
                'content': 'Please send me the TEMPLATE!',
            })
            self.assertEqual(l1[0].status, 'success')
            self.assertEqual(c1.status, 'replied')
            self.assertEqual(CommentReply.objects.filter(comment=c1).count(), 1)

            c2, _, l2 = ingest_incoming_comment(self.ig_acc, {
                'platform_comment_id': 'c_kw_2',
                'author_name': 'User Two',
                'author_username': 'usertwo',
                'content': 'Can I get the GUIDE?',
            })
            self.assertEqual(l2[0].status, 'success')

            call_count_before_3rd = mock_post.call_count
            c3, _, l3 = ingest_incoming_comment(self.ig_acc, {
                'platform_comment_id': 'c_kw_3',
                'author_name': 'User Three',
                'author_username': 'userthree',
                'content': 'TEMPLATE please!',
            })
            self.assertEqual(l3[0].status, 'rate_limited')
            self.assertEqual(c3.status, 'unread')
            # Ensure Meta Graph API was NOT called when rate-limited
            self.assertEqual(mock_post.call_count, call_count_before_3rd)

        # Logs API returns full audit trail including rate_limited entry
        logs_res = self.client.get(f'/api/automation/logs/?rule={kw_rule_id}')
        self.assertEqual(logs_res.status_code, status.HTTP_200_OK)
        statuses = [row['status'] for row in logs_res.data]
        self.assertEqual(statuses.count('success'), 2)
        self.assertEqual(statuses.count('rate_limited'), 1)

        # Cross-org isolation on AutomationRule CRUD / Toggle / Logs
        self.assertEqual(len(self.other_client.get('/api/automation/rules/').data), 0)
        self.assertEqual(self.other_client.post(f'/api/automation/rules/{kw_rule_id}/toggle/').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.other_client.delete(f'/api/automation/rules/{kw_rule_id}/').status_code, status.HTTP_404_NOT_FOUND)

    def test_optional_ai_auto_reply_and_delete_shield_per_automation_rule(self):
        # Delete Shield rule + AI Auto-Reply rule on fb_acc
        AutomationRule.objects.create(
            organization=self.org,
            account=self.fb_acc,
            name='Toxic Link Deleter',
            category='Auto-Moderation',
            trigger_type='spam_link_shield',
            trigger_keyword='wa.me, scam',
            action_type='delete_comment',
            action_payload='Delete prohibited link',
            rate_limit_per_hour=10,
        )
        AutomationRule.objects.create(
            organization=self.org,
            account=self.fb_acc,
            name='AI Auto-Responder',
            category='Community Service',
            trigger_type='ai_auto_reply',
            trigger_keyword='',
            action_type='ai_auto_reply',
            action_payload='',
            auto_reply_enabled=True,
            rate_limit_per_hour=10,
        )

        fake_ai = MagicMock()
        fake_ai.models.generate_content.side_effect = [
            MagicMock(text=json.dumps({'sentiment': 'spam'})),
            MagicMock(text=json.dumps({'sentiment': 'positive'})),
            MagicMock(text='Thank you so much for the encouragement! Stay tuned for Friday updates!'),
        ]

        with (
            patch('apps.ai_assistant.gemini_service.get_gemini_client', return_value=fake_ai),
            patch('apps.comments.meta_comments_service.requests.delete', return_value=_mock_graph_ok({'success': True})) as mock_del,
            patch('apps.comments.meta_comments_service.requests.post', return_value=_mock_graph_ok({'id': 'fb_rep_ai_1'})) as mock_post,
        ):
            c_del, _, logs_del = ingest_incoming_comment(self.fb_acc, {
                'platform_comment_id': 'fb_c_del',
                'author_name': 'Link Spam',
                'content': 'Message wa.me/12345 right now',
            })
            self.assertEqual(c_del.status, 'deleted')
            self.assertTrue(c_del.is_hidden)
            self.assertEqual(logs_del[0].action_taken, 'delete_comment')
            self.assertEqual(mock_del.call_count, 1)

            c_ok, _, logs_ok = ingest_incoming_comment(self.fb_acc, {
                'platform_comment_id': 'fb_c_love',
                'author_name': 'Happy Client',
                'content': 'This feature launch is awesome!',
            })
            self.assertEqual(c_ok.status, 'replied')
            self.assertEqual(logs_ok[0].action_taken, 'ai_auto_reply')
            self.assertEqual(mock_post.call_count, 1)
            self.assertEqual(AIReplySuggestion.objects.filter(comment=c_ok, status='sent').count(), 1)
            self.assertEqual(CommentReply.objects.filter(comment=c_ok, is_ai_generated=True).count(), 1)

