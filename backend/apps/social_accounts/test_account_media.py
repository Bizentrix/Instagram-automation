"""Account posts list (all posts from Instagram/Facebook) and admin-only delete."""
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import Organization, TeamMember, UserProfile
from apps.content.models import Post, PostTarget
from apps.social_accounts.models import SocialAccount


class FakeResp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


IG_PAGE = {
    'data': [
        {'id': '1801', 'caption': 'Hello', 'media_type': 'IMAGE', 'media_product_type': 'FEED',
         'media_url': 'https://cdn/1.jpg', 'permalink': 'https://instagram.com/p/a', 'timestamp': '2026-11-01T10:00:00+0000',
         'like_count': 5, 'comments_count': 2},
        {'id': '1802', 'caption': 'Reel', 'media_type': 'VIDEO', 'media_product_type': 'REELS',
         'media_url': 'https://cdn/2.mp4', 'thumbnail_url': 'https://cdn/2.jpg', 'timestamp': '2026-11-02T10:00:00+0000'},
    ],
    'paging': {'cursors': {'after': 'CUR2'}, 'next': 'https://graph/next'},
}


class AccountMediaTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.org = Organization.objects.create(name='Biz', slug='biz')
        self.admin = User.objects.create_user('boss', password='Admin#Garden2026')
        UserProfile.objects.create(user=self.admin, organization=self.org)
        TeamMember.objects.create(organization=self.org, user=self.admin, role='owner')
        self.member = User.objects.create_user('vicky', password='Vicky#River2026')
        UserProfile.objects.create(user=self.member, organization=self.org)
        tm = TeamMember.objects.create(organization=self.org, user=self.member, role='editor')
        self.ig = SocialAccount.objects.create(
            organization=self.org, platform='instagram', account_id='1784', external_id='1784',
            username='brand', status='active', is_active=True, connection_source='meta_oauth', media_count=10)
        self.ig.set_access_token('REAL_TOKEN'); self.ig.save()
        self.fb = SocialAccount.objects.create(
            organization=self.org, platform='facebook', account_id='555', external_id='555',
            username='Page', status='active', is_active=True)
        self.fb.set_access_token('PAGE_TOKEN'); self.fb.save()
        tm.assigned_accounts.add(self.ig)
        post = Post.objects.create(organization=self.org, author=self.admin, title='t', caption_text='Hello', status='published')
        self.target = PostTarget.objects.create(organization=self.org, post=post, account=self.ig,
                                                status='published', external_post_id='1801')

    def client_for(self, user, pw):
        c = APIClient()
        res = c.post('/api/auth/login/', {'email': user, 'password': pw}, format='json')
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        return c

    @mock.patch('apps.social_accounts.media_service.requests.get', return_value=FakeResp(IG_PAGE))
    def test_lists_all_instagram_posts_with_paging(self, mget):
        c = self.client_for('boss', 'Admin#Garden2026')
        res = c.get(f'/api/accounts/{self.ig.id}/media/')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual([i['id'] for i in res.data['items']], ['1801', '1802'])
        self.assertTrue(res.data['items'][0]['via_app'])
        self.assertEqual(res.data['items'][1]['kind'], 'reel')
        self.assertEqual(res.data['items'][1]['thumbnail'], 'https://cdn/2.jpg')
        self.assertEqual(res.data['next'], 'CUR2')
        self.assertTrue(res.data['can_delete'])
        self.assertIn('/1784/media', mget.call_args_list[0][0][0])
        mget.reset_mock()
        c.get(f'/api/accounts/{self.ig.id}/media/?after=CUR2')
        self.assertEqual(mget.call_args_list[0][1]['params']['after'], 'CUR2')

    def test_oldest_first_reads_all_pages_and_reverses(self):
        def page(ids, nxt):
            return FakeResp({'data': [{'id': i, 'caption': i, 'media_type': 'IMAGE', 'media_url': 'https://cdn/x.jpg',
                                       'timestamp': '2026-11-01T10:00:00+0000'} for i in ids],
                             'paging': {'cursors': {'after': nxt}, 'next': 'https://graph/next'} if nxt else {}})
        newest_first = [str(n) for n in range(60, 0, -1)]   # Meta lists 60..1
        pages = [page(newest_first[:30], 'P2'), page(newest_first[30:], None)]
        c = self.client_for('boss', 'Admin#Garden2026')
        with mock.patch('apps.social_accounts.media_service.requests.get', side_effect=pages) as mget:
            res = c.get(f'/api/accounts/{self.ig.id}/media/?order=oldest')
            self.assertEqual(mget.call_count, 2)
            self.assertEqual(mget.call_args_list[0][1]['params']['limit'], 100)
            self.assertEqual([i['id'] for i in res.data['items']][:3], ['1', '2', '3'])
            self.assertEqual(len(res.data['items']), 24)
            self.assertEqual(res.data['next'], '24')
            res2 = c.get(f'/api/accounts/{self.ig.id}/media/?order=oldest&after=48')   # from cache
            self.assertEqual(mget.call_count, 2)
        self.assertEqual([i['id'] for i in res2.data['items']], [str(n) for n in range(49, 61)])
        self.assertIsNone(res2.data['next'])

    @mock.patch('apps.social_accounts.media_service.requests.get', return_value=FakeResp({'data': [
        {'id': '555_9', 'message': 'Page post', 'full_picture': 'https://cdn/p.jpg', 'created_time': '2026-11-03T10:00:00+0000',
         'permalink_url': 'https://facebook.com/555_9', 'reactions': {'summary': {'total_count': 7}},
         'comments': {'summary': {'total_count': 1}}}]}))
    def test_lists_facebook_page_posts(self, _):
        res = self.client_for('boss', 'Admin#Garden2026').get(f'/api/accounts/{self.fb.id}/media/')
        self.assertEqual(res.status_code, 200, res.data)
        item = res.data['items'][0]
        self.assertEqual((item['caption'], item['likes'], item['comments'], item['media_type']), ('Page post', 7, 1, 'image'))
        self.assertIsNone(res.data['next'])

    @mock.patch('apps.social_accounts.media_service.requests.get', return_value=FakeResp(IG_PAGE))
    def test_member_sees_assigned_posts_but_cannot_delete(self, _):
        c = self.client_for('vicky', 'Vicky#River2026')
        res = c.get(f'/api/accounts/{self.ig.id}/media/')
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data['can_delete'])
        self.assertEqual(c.get(f'/api/accounts/{self.fb.id}/media/').status_code, 404)
        with mock.patch('apps.social_accounts.media_service.requests.delete') as mdel:
            self.assertEqual(c.delete(f'/api/accounts/{self.ig.id}/media/1801/').status_code, 403)
            mdel.assert_not_called()

    @mock.patch('apps.social_accounts.media_service.requests.delete', return_value=FakeResp({'success': True, 'deleted_id': '1801'}))
    def test_admin_deletes_instagram_post(self, mdel):
        res = self.client_for('boss', 'Admin#Garden2026').delete(f'/api/accounts/{self.ig.id}/media/1801/')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(mdel.call_args[0][0].endswith('/1801'))
        self.assertIn('graph.facebook.com', mdel.call_args[0][0])
        self.target.refresh_from_db()
        self.assertEqual(self.target.status, 'cancelled')
        self.ig.refresh_from_db()
        self.assertEqual(self.ig.media_count, 9)

    @mock.patch('apps.social_accounts.media_service.requests.delete', return_value=FakeResp({'success': True}))
    def test_deleting_post_removes_its_auto_dm_flows(self, _):
        from apps.automation.models import AutomationRule
        from apps.notifications.models import Notification
        only = AutomationRule.objects.create(organization=self.org, account=self.ig, name='Only this post',
                                             trigger_keyword='link', keywords=['link'], action_type='dm_flow',
                                             action_payload='', post_ids=['1801'],
                                             flow={'post_previews': [{'id': '1801', 'caption': 'x'}]})
        two = AutomationRule.objects.create(organization=self.org, account=self.ig, name='Two posts',
                                            trigger_keyword='pic', keywords=['pic'], action_type='dm_flow',
                                            action_payload='', post_ids=['1801', '1802'],
                                            flow={'post_previews': [{'id': '1801'}, {'id': '1802'}]})
        other = AutomationRule.objects.create(organization=self.org, account=self.ig, name='Other post',
                                              trigger_keyword='x', keywords=['x'], action_type='dm_flow',
                                              action_payload='', post_ids=['1900'])
        res = self.client_for('boss', 'Admin#Garden2026').delete(f'/api/accounts/{self.ig.id}/media/1801/')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual((res.data['flows']['deleted'], res.data['flows']['updated']), (1, 1))
        self.assertFalse(AutomationRule.objects.filter(pk=only.pk).exists())
        two.refresh_from_db()
        self.assertEqual(two.post_ids, ['1802'])
        self.assertEqual([p['id'] for p in two.flow['post_previews']], ['1802'])
        self.assertTrue(AutomationRule.objects.filter(pk=other.pk).exists())
        self.assertTrue(Notification.objects.filter(user=self.admin, title='Auto DM flow removed').exists())

    def test_post_deleted_on_instagram_removes_flow(self):
        from apps.automation.models import AutomationRule
        from apps.automation.poller import poll_dm_flow_comments
        rule = AutomationRule.objects.create(organization=self.org, account=self.ig, name='Gone', trigger_keyword='link',
                                             keywords=['link'], action_type='dm_flow', action_payload='', post_ids=['1801'])
        gone = FakeResp({'error': {'message': "Unsupported get request. Object with ID '1801' does not exist, "
                                              'cannot be loaded due to missing permissions', 'code': 100, 'error_subcode': 33}})
        own = str(self.ig.external_id or self.ig.account_id)

        def fake_get(url, *a, **kw):  # the post is gone, but the account's own login still works
            return FakeResp({'id': own}) if url.rstrip('/').endswith(('/' + own, '/me')) else gone

        with mock.patch('requests.get', side_effect=fake_get):
            poll_dm_flow_comments()
        self.assertFalse(AutomationRule.objects.filter(pk=rule.pk).exists())

    @mock.patch('apps.social_accounts.media_service.requests.delete', return_value=FakeResp({'error': {
        'message': '(#10) Application does not have permission for this action', 'code': 10}}))
    def test_missing_permission_gives_clear_message(self, _):
        debug = FakeResp({'data': {'type': 'USER', 'is_valid': True, 'scopes': ['instagram_basic', 'pages_show_list']}})
        with mock.patch('apps.social_accounts.media_service.requests.get', return_value=debug), \
                self.settings(META_APP_ID='1', META_APP_SECRET='s'):
            res = self.client_for('boss', 'Admin#Garden2026').delete(f'/api/accounts/{self.ig.id}/media/1801/')
        self.assertEqual(res.status_code, 403)
        self.assertIn('does not have the "instagram_manage_contents"', res.data['detail'])
        self.assertIn('instagram_basic, pages_show_list', res.data['detail'])
        self.target.refresh_from_db()
        self.assertEqual(self.target.status, 'published')

    @mock.patch('apps.social_accounts.media_service.requests.delete', return_value=FakeResp({'error': {
        'message': '(#10) Application does not have permission for this action', 'code': 10}}))
    def test_unified_login_token_explained(self, _):
        debug = FakeResp({'data': {'type': 'SYSTEM_USER', 'is_valid': True, 'scopes': ['instagram_basic', 'instagram_manage_contents']}})
        with mock.patch('apps.social_accounts.media_service.requests.get', return_value=debug), \
                self.settings(META_APP_ID='1', META_APP_SECRET='s'):
            res = self.client_for('boss', 'Admin#Garden2026').delete(f'/api/accounts/{self.ig.id}/media/1801/')
        self.assertIn('Facebook login', res.data['detail'])
        self.assertIn('system user', res.data['detail'])

    @mock.patch('apps.social_accounts.media_service.requests.delete', return_value=FakeResp(True))
    def test_admin_deletes_facebook_post(self, mdel):
        res = self.client_for('boss', 'Admin#Garden2026').delete(f'/api/accounts/{self.fb.id}/media/555_9/')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(mdel.call_args[0][0].endswith('/555_9'))



def batch_reply(bodies):
    import json as _j
    return FakeResp([{'code': 200, 'body': _j.dumps(b)} for b in bodies])


class AccountMediaInsightsTests(TestCase):
    """Views / reach / shares / saves load in one batch call after the posts."""
    setUp = AccountMediaTests.setUp
    client_for = AccountMediaTests.client_for

    def ins(self, **vals):
        return {'data': [{'name': k, 'values': [{'value': v}]} for k, v in vals.items()]}

    def test_posts_list_makes_one_fast_call(self):
        with mock.patch('apps.social_accounts.media_service.requests.get', return_value=FakeResp(IG_PAGE)) as mget:
            res = self.client_for('boss', 'Admin#Garden2026').get(f'/api/accounts/{self.ig.id}/media/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(mget.call_count, 1)
        self.assertNotIn('insights', mget.call_args[1]['params']['fields'])

    def test_batch_insights_in_one_request(self):
        with mock.patch('apps.social_accounts.media_service.requests.post',
                        return_value=batch_reply([self.ins(views=230, reach=180, saved=6, shares=3), self.ins(views=11)])) as mpost:
            res = self.client_for('boss', 'Admin#Garden2026').get(f'/api/accounts/{self.ig.id}/media/insights/?ids=1801,1802')
        self.assertEqual(mpost.call_count, 1)
        self.assertEqual(res.data['insights']['1801'], {'views': 230, 'reach': 180, 'saved': 6, 'shares': 3})
        self.assertEqual(res.data['insights']['1802']['views'], 11)
        self.assertEqual(res.data['error'], '')
        # Cached: the posts list now includes the numbers, no second batch call
        with mock.patch('apps.social_accounts.media_service.requests.get', return_value=FakeResp(IG_PAGE)), \
                mock.patch('apps.social_accounts.media_service.requests.post') as mpost2:
            items = self.client_for('boss', 'Admin#Garden2026').get(f'/api/accounts/{self.ig.id}/media/').data['items']
            mpost2.assert_not_called()
        self.assertEqual(items[0]['views'], 230)
        self.assertEqual(items[0]['saves'], 6)

    def test_retries_only_failed_posts_with_simpler_metrics(self):
        bad = {'error': {'code': 100, 'message': 'metric not supported'}}
        replies = [batch_reply([self.ins(views=5, reach=4, saved=0, shares=0), bad]), batch_reply([self.ins(reach=9, saved=1, shares=0)])]
        with mock.patch('apps.social_accounts.media_service.requests.post', side_effect=replies) as mpost:
            res = self.client_for('boss', 'Admin#Garden2026').get(f'/api/accounts/{self.ig.id}/media/insights/?ids=1801,1802')
        self.assertEqual(mpost.call_count, 2)
        import json as _j
        second = _j.loads(mpost.call_args_list[1][1]['data']['batch'])
        self.assertEqual([b['relative_url'].split('/')[0] for b in second], ['1802'])
        self.assertEqual(res.data['insights']['1802']['reach'], 9)

    def test_reports_reason_when_permission_missing(self):
        perm = {'error': {'code': 10, 'message': '(#10) Application does not have permission for this action'}}
        with mock.patch('apps.social_accounts.media_service.requests.post', return_value=batch_reply([perm])) as mpost:
            res = self.client_for('boss', 'Admin#Garden2026').get(f'/api/accounts/{self.ig.id}/media/insights/?ids=1801')
        self.assertEqual(mpost.call_count, 1)  # no pointless retries
        self.assertIn('permission', res.data['error'])

    def test_member_cannot_read_unassigned_account_insights(self):
        res = self.client_for('vicky', 'Vicky#River2026').get(f'/api/accounts/{self.fb.id}/media/insights/?ids=1')
        self.assertEqual(res.status_code, 404)


class AccountMediaUpdateTests(TestCase):
    setUp = AccountMediaTests.setUp
    client_for = AccountMediaTests.client_for

    @mock.patch('apps.social_accounts.media_service.requests.post', return_value=FakeResp({'success': True}))
    def test_admin_turns_off_instagram_comments(self, mpost):
        res = self.client_for('boss', 'Admin#Garden2026').patch(
            f'/api/accounts/{self.ig.id}/media/1801/', {'comments_enabled': False}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(mpost.call_args[0][0].endswith('/1801'))
        self.assertEqual(mpost.call_args[1]['params']['comment_enabled'], 'false')

    @mock.patch('apps.social_accounts.media_service.requests.post', return_value=FakeResp({'success': True}))
    def test_admin_edits_facebook_caption(self, mpost):
        res = self.client_for('boss', 'Admin#Garden2026').patch(
            f'/api/accounts/{self.fb.id}/media/555_9/', {'caption': 'New text'}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(mpost.call_args[1]['params']['message'], 'New text')

    @mock.patch('apps.social_accounts.media_service.requests.post')
    def test_instagram_caption_edit_explains_limit(self, mpost):
        res = self.client_for('boss', 'Admin#Garden2026').patch(
            f'/api/accounts/{self.ig.id}/media/1801/', {'caption': 'x'}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertIn('Edit on Instagram', res.data['detail'])
        mpost.assert_not_called()

    @mock.patch('apps.social_accounts.media_service.requests.post')
    def test_member_cannot_change_posts(self, mpost):
        res = self.client_for('vicky', 'Vicky#River2026').patch(
            f'/api/accounts/{self.ig.id}/media/1801/', {'comments_enabled': False}, format='json')
        self.assertEqual(res.status_code, 403)
        mpost.assert_not_called()
