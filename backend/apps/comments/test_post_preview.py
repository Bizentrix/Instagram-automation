from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APITestCase

from apps.accounts.models import Organization, UserProfile
from apps.comments.models import Comment
from apps.social_accounts.models import SocialAccount


class FakeResp:
    status_code = 200
    ok = True

    def __init__(self, d):
        self.d = d

    def json(self):
        return self.d


class CommentPostPreviewTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(name='Org')
        user = get_user_model().objects.create_user(username='u', email='u@x.com', password='pw12345!')
        prof, _ = UserProfile.objects.get_or_create(user=user, defaults={'organization': self.org})
        if prof.organization_id != self.org.id:
            prof.organization = self.org
            prof.save()
        self.acc = SocialAccount.objects.create(organization=self.org, platform='instagram', account_id='1784',
                                                external_id='1784', username='brand', connection_source='meta_unified')
        self.acc.set_access_token('TOKEN')
        self.acc.save()
        self.c1 = Comment.objects.create(organization=self.org, social_account=self.acc, platform_comment_id='c1',
                                         post_id='m1', post_title='Instagram Post', author_name='a', content='Image')
        self.c2 = Comment.objects.create(organization=self.org, social_account=self.acc, platform_comment_id='c2',
                                         post_id='m1', post_title='Instagram Post', author_name='b', content='Pic')
        self.client.force_authenticate(user)

    def test_preview_for_comment_post(self):
        reply = FakeResp({'id': 'm1', 'caption': 'Roses 🌹', 'media_url': 'https://cdn/r.jpg',
                          'permalink': 'https://www.instagram.com/p/xyz/', 'media_type': 'IMAGE'})
        with mock.patch('apps.comments.meta_comments_service.requests.get', return_value=reply) as mget:
            res = self.client.get(f'/api/comments/post-previews/?comment_ids={self.c1.id},{self.c2.id}')
            self.client.get(f'/api/comments/post-previews/?comment_ids={self.c1.id}')  # cached
        self.assertEqual(res.status_code, 200)
        post = res.data['posts']['m1']
        self.assertEqual((post['caption'], post['image'], post['permalink']),
                         ('Roses 🌹', 'https://cdn/r.jpg', 'https://www.instagram.com/p/xyz/'))
        self.assertEqual(mget.call_count, 1)

    def test_deleted_post_removes_its_comments_and_flows(self):
        from apps.automation.models import AutomationRule
        rule = AutomationRule.objects.create(organization=self.org, account=self.acc, name='f', trigger_keyword='pic',
                                             keywords=['pic'], action_type='dm_flow', action_payload='', post_ids=['m1'])
        gone = FakeResp({'error': {'message': "Unsupported get request. Object with ID 'm1' does not exist", 'code': 100}})

        def fake_get(url, *a, **kw):  # the post is gone, but the account's own login still works
            return FakeResp({'id': '1784'}) if url.rstrip('/').endswith('/1784') else gone

        with mock.patch('apps.comments.meta_comments_service.requests.get', side_effect=fake_get):
            res = self.client.get(f'/api/comments/post-previews/?comment_ids={self.c1.id}')
            self.assertTrue(res.data['posts']['m1']['missing'])
            # A read never deletes anything.
            self.assertTrue(Comment.objects.filter(post_id='m1').exists())
            self.assertTrue(AutomationRule.objects.filter(pk=rule.pk).exists())
            cleanup = self.client.post('/api/comments/post-previews/', {'comment_ids': [self.c1.id]}, format='json')
        self.assertEqual(cleanup.data['removed_posts'], ['m1'])
        self.assertFalse(Comment.objects.filter(post_id='m1').exists())
        self.assertFalse(AutomationRule.objects.filter(pk=rule.pk).exists())

    def test_permission_error_keeps_comments_and_flows(self):
        """Meta uses the same "does not exist" text for missing permissions: never delete then."""
        from apps.automation.models import AutomationRule
        rule = AutomationRule.objects.create(organization=self.org, account=self.acc, name='f', trigger_keyword='pic',
                                             keywords=['pic'], action_type='dm_flow', action_payload='', post_ids=['m1'])
        err = FakeResp({'error': {'message': "Object with ID 'x' does not exist, cannot be loaded due to missing "
                                             "permissions", 'code': 100}})
        with mock.patch('apps.comments.meta_comments_service.requests.get', return_value=err):
            self.client.get(f'/api/comments/post-previews/?comment_ids={self.c1.id}')
        self.assertTrue(Comment.objects.filter(post_id='m1').exists())
        self.assertTrue(AutomationRule.objects.filter(pk=rule.pk).exists())
