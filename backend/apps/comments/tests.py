import hashlib
import hmac
import json
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import BrandVoiceSettings, Organization, TeamMember, UserProfile
from apps.automation.models import AutomationLog, AutomationRule
from apps.comments.models import AIReplySuggestion, Comment, CommentReply
from apps.comments.tasks import sync_all_comments_task
from apps.content.models import Post, PostTarget
from apps.social_accounts.models import SocialAccount

User = get_user_model()


def _mock_json_resp(payload, status_code=200):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.text = json.dumps(payload)
    return resp


def _sign_webhook_body(body_bytes: bytes, secret: str) -> str:
    return 'sha256=' + hmac.new(secret.encode('utf-8'), body_bytes, hashlib.sha256).hexdigest()


class Step8CommentsAndAIAssistantTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(
            name='Community Org',
            slug='community-org',
            brand_voice='Helpful, crisp agency partner',
        )
        self.other_org = Organization.objects.create(name='Other Community Org', slug='other-comm-org')

        self.user = User.objects.create_user(username='mod1', email='mod1@example.com', password='Password123!')
        self.other_user = User.objects.create_user(username='mod2', email='mod2@example.com', password='Password123!')
        UserProfile.objects.create(user=self.user, organization=self.org, role='Owner')
        UserProfile.objects.create(user=self.other_user, organization=self.other_org, role='Owner')
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')
        TeamMember.objects.create(organization=self.other_org, user=self.other_user, role='owner')

        BrandVoiceSettings.objects.create(
            organization=self.org,
            brand_prompt='Warm tactical social partner.',
            tone='Educational',
            cta_style='Ask a clarifying follow-up',
            emoji_usage='minimal',
        )

        self.ig_acc = SocialAccount.objects.create(
            organization=self.org,
            platform='instagram',
            account_id='ig_comm_100',
            external_id='ig_comm_100',
            username='creator_ig',
            display_name='Creator IG',
            access_token='EAAG_IG_COMM',
            token_expires_at=timezone.now() + timedelta(days=30),
            status='active',
            is_active=True,
        )
        self.fb_acc = SocialAccount.objects.create(
            organization=self.org,
            platform='facebook',
            account_id='fb_comm_200',
            external_id='fb_comm_200',
            username='Creator Page',
            display_name='Creator Page',
            access_token='EAAG_FB_COMM',
            token_expires_at=timezone.now() + timedelta(days=30),
            status='active',
            is_active=True,
        )

        self.client = APIClient()
        self.other_client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.other_client.force_authenticate(user=self.other_user)

    @override_settings(META_WEBHOOK_VERIFY_TOKEN='verify_123', META_APP_SECRET='app_sec_456')
    def test_webhook_verification_signature_gemini_sentiment_and_inbox_reply_via_graph(self):
        # 1. GET webhook challenge verification
        bad_verify = self.client.get('/api/comments/webhook/meta/?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=999')
        self.assertEqual(bad_verify.status_code, status.HTTP_403_FORBIDDEN)

        ok_verify = self.client.get('/api/comments/webhook/meta/?hub.mode=subscribe&hub.verify_token=verify_123&hub.challenge=CHALLENGE_OK')
        self.assertEqual(ok_verify.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_verify.content.decode(), 'CHALLENGE_OK')

        # 2. Invalid HMAC signature rejected
        payload = {
            'object': 'instagram',
            'entry': [{
                'id': 'ig_comm_100',
                'time': 1700000000,
                'changes': [{
                    'field': 'comments',
                    'value': {
                        'id': 'ig_c_1',
                        'text': 'Do you offer agency pricing for 20 accounts?',
                        'from': {'id': 'fan_1', 'username': 'sarah_growth'},
                        'media': {'id': 'ig_media_55'},
                    },
                }],
            }],
        }
        raw_bytes = json.dumps(payload).encode('utf-8')
        anon = APIClient()
        bad_post = anon.post(
            '/api/comments/webhook/meta/',
            data=raw_bytes,
            content_type='application/json',
            HTTP_X_HUB_SIGNATURE_256='sha256=deadbeef',
        )
        self.assertEqual(bad_post.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Signed webhook ingests IG comment and tags sentiment with Gemini
        fake_client = MagicMock()
        sentiment_resp = MagicMock()
        sentiment_resp.text = json.dumps({'sentiment': 'inquiry'})
        fake_client.models.generate_content.return_value = sentiment_resp

        with patch('apps.ai_assistant.gemini_service.get_gemini_client', return_value=fake_client):
            ok_post = anon.post(
                '/api/comments/webhook/meta/',
                data=raw_bytes,
                content_type='application/json',
                HTTP_X_HUB_SIGNATURE_256=_sign_webhook_body(raw_bytes, 'app_sec_456'),
            )
        self.assertEqual(ok_post.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_post.data['ingested'], 1)

        comment = Comment.objects.get(platform_comment_id='ig_c_1')
        self.assertEqual(comment.organization_id, self.org.id)
        self.assertEqual(comment.sentiment, 'inquiry')
        self.assertEqual(comment.status, 'unread')

        # 4. Unified Inbox filters work (sentiment & search & org isolation)
        inbox = self.client.get('/api/comments/?sentiment=inquiry&search=sarah')
        self.assertEqual(inbox.status_code, status.HTTP_200_OK)
        self.assertEqual(len(inbox.data['results']), 1)
        self.assertEqual(inbox.data['counts']['inquiry'], 1)

        # Cross-org isolation: other_org cannot see or reply
        self.assertEqual(len(self.other_client.get('/api/comments/').data['results']), 0)
        self.assertEqual(
            self.other_client.post(f'/api/comments/{comment.id}/reply/', {'reply_text': 'Hi'}, format='json').status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # 5. Graph API error on reply does NOT mark replied
        with patch('apps.comments.meta_comments_service.requests.post', return_value=_mock_json_resp({'error': {'message': 'OAuth token invalid'}}, status_code=400)):
            err_reply = self.client.post(f'/api/comments/{comment.id}/reply/', {'reply_text': 'Yes!'}, format='json')
        self.assertEqual(err_reply.status_code, status.HTTP_502_BAD_GATEWAY)
        comment.refresh_from_db()
        self.assertEqual(comment.status, 'unread')
        self.assertEqual(CommentReply.objects.filter(comment=comment).count(), 0)

        # 6. Successful reply posts to /{comment_id}/replies on IG and marks replied
        with patch('apps.comments.meta_comments_service.requests.post', return_value=_mock_json_resp({'id': 'ig_reply_99'})) as mock_post:
            ok_reply = self.client.post(f'/api/comments/{comment.id}/reply/', {'reply_text': 'Yes, plans scale to 50 accounts!'}, format='json')
        self.assertEqual(ok_reply.status_code, status.HTTP_201_CREATED)
        self.assertIn('/ig_c_1/replies', mock_post.call_args[0][0])
        comment.refresh_from_db()
        self.assertEqual(comment.status, 'replied')
        self.assertEqual(CommentReply.objects.get(comment=comment).external_reply_id, 'ig_reply_99')

    def test_polling_sync_and_ai_comment_assistant_approve_edit_reject_workflow(self):
        post_ig = Post.objects.create(
            organization=self.org,
            author=self.user,
            title='Launch Reel',
            caption_text='Big launch',
            post_type='reel',
            status='published',
        )
        PostTarget.objects.create(
            organization=self.org,
            post=post_ig,
            account=self.ig_acc,
            status='published',
            external_post_id='ig_media_777',
            published_at=timezone.now(),
        )

        def _meta_poll_get(url, params=None, timeout=15):
            if '/ig_media_777/comments' in url:
                return _mock_json_resp({
                    'data': [
                        {
                            'id': 'ig_poll_c1',
                            'text': 'Incredible color grading on this video!',
                            'username': 'alex_film',
                            'timestamp': '2026-11-10T10:00:00+0000',
                            'from': {'id': 'fan_alex', 'username': 'alex_film'},
                            'hidden': False,
                        },
                        {
                            'id': 'ig_poll_c2',
                            'text': 'What microphone was used here?',
                            'username': 'nina_audio',
                            'timestamp': '2026-11-10T10:05:00+0000',
                            'from': {'id': 'fan_nina', 'username': 'nina_audio'},
                            'hidden': False,
                        },
                    ]
                })
            return _mock_json_resp({'data': []})

        sent_1 = MagicMock(text=json.dumps({'sentiment': 'positive'}))
        sent_2 = MagicMock(text=json.dumps({'sentiment': 'inquiry'}))
        draft_1 = MagicMock(text='Thank you so much @alex_film! What part of the grade stood out most?')
        draft_2 = MagicMock(text='Hi @nina_audio! We recorded using the Rode NTG5 — happy to share our signal chain!')

        fake_client = MagicMock()
        fake_client.models.generate_content.side_effect = [sent_1, sent_2, draft_1, draft_2]

        with (
            patch('apps.comments.meta_comments_service.requests.get', side_effect=_meta_poll_get),
            patch('apps.ai_assistant.gemini_service.get_gemini_client', return_value=fake_client),
        ):
            sync_res = sync_all_comments_task(organization_id=self.org.id)
            self.assertEqual(sync_res['new_comments'], 2)

            gen_res = self.client.post('/api/comments/ai-suggestions/generate/', {}, format='json')
            self.assertEqual(gen_res.status_code, status.HTTP_200_OK)
            self.assertEqual(gen_res.data['generated_count'], 2)

        list_res = self.client.get('/api/comments/ai-suggestions/?status=pending')
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(list_res.data['metrics']['total_comments'], 2)
        self.assertEqual(list_res.data['metrics']['positive_count'], 1)
        self.assertEqual(list_res.data['metrics']['inquiry_count'], 1)
        self.assertEqual(len(list_res.data['suggestions']), 2)

        sugg_by_user = {s['author_username']: s for s in list_res.data['suggestions']}
        s1_id = sugg_by_user['alex_film']['id']
        s2_id = sugg_by_user['nina_audio']['id']

        # Edit suggestion 1
        edit_res = self.client.patch(
            f'/api/comments/ai-suggestions/{s1_id}/',
            {'edited_text': 'Appreciate the kind words Alex! Drop a follow for the LUT pack.'},
            format='json',
        )
        self.assertEqual(edit_res.status_code, status.HTTP_200_OK)
        self.assertEqual(edit_res.data['effective_text'], 'Appreciate the kind words Alex! Drop a follow for the LUT pack.')

        # Approve suggestion 1 -> sends edited text via Meta Graph API
        with patch('apps.comments.meta_comments_service.requests.post', return_value=_mock_json_resp({'id': 'ig_rep_s1'})) as mock_post:
            app_res = self.client.post(f'/api/comments/ai-suggestions/{s1_id}/approve/', {}, format='json')
        self.assertEqual(app_res.status_code, status.HTTP_200_OK)
        self.assertEqual(app_res.data['status'], 'sent')
        self.assertEqual(mock_post.call_args[1]['data']['message'], 'Appreciate the kind words Alex! Drop a follow for the LUT pack.')

        # Reject suggestion 2
        rej_res = self.client.post(f'/api/comments/ai-suggestions/{s2_id}/reject/', {}, format='json')
        self.assertEqual(rej_res.status_code, status.HTTP_200_OK)
        self.assertEqual(rej_res.data['status'], 'rejected')

        # Suggest reply endpoint handles missing Gemini API key gracefully
        c_nina = Comment.objects.get(platform_comment_id='ig_poll_c2')
        with override_settings(GEMINI_API_KEY=''):
            no_key = self.client.post(f'/api/comments/{c_nina.id}/suggest-reply/', {}, format='json')
        self.assertEqual(no_key.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(no_key.data['code'], 'ai_unconfigured')

