"""Admin user management and per-member account access."""
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import Organization, TeamMember, UserProfile
from apps.accounts.scoping import current_scope
from apps.content.models import Post, PostTarget
from apps.social_accounts.models import SocialAccount

ADMIN_PW = 'Admin#Garden2026'
MEMBER_PW = 'Vicky#River2026'


class AdminAccessTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Bizentrix', slug='bizentrix')
        self.admin = User.objects.create_user(username='boss', email='boss@example.com', password=ADMIN_PW)
        UserProfile.objects.create(user=self.admin, organization=self.org)
        TeamMember.objects.create(organization=self.org, user=self.admin, role='owner')
        self.ig1 = self._account('instagram', 'ig_one')
        self.ig2 = self._account('instagram', 'ig_two')
        self.fb1 = self._account('facebook', 'fb_page')
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {self._login("boss", ADMIN_PW)}')

    def _account(self, platform, username):
        return SocialAccount.objects.create(
            organization=self.org, platform=platform, account_id=username, external_id=username,
            username=username, access_token='tok', status='active', is_active=True,
        )

    def _login(self, identifier, password):
        res = APIClient().post('/api/auth/login/', {'email': identifier, 'password': password}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data['access']

    def _create_vicky(self, account_ids):
        res = self.api.post('/api/auth/admin/users/', {
            'name': 'Vicky', 'username': 'vicky', 'email': 'vicky@example.com',
            'password': MEMBER_PW, 'role': 'member', 'account_ids': account_ids,
        }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        return res.data

    def _member_client(self, username='vicky', password=MEMBER_PW):
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f'Bearer {self._login(username, password)}')
        return c

    def _ids(self, res):
        data = res.data if isinstance(res.data, list) else res.data.get('results', res.data)
        return sorted(a['id'] for a in data)

    def test_admin_lists_users_and_all_accounts(self):
        res = self.api.get('/api/auth/admin/users/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data['accounts']), 3)
        self.assertEqual(res.data['users'][0]['role'], 'admin')
        me = self.api.get('/api/auth/profile/').data
        self.assertTrue(me['is_workspace_admin'])

    def test_member_sees_only_assigned_accounts_without_connecting(self):
        self._create_vicky([self.ig1.id])
        vicky = self._member_client()
        self.assertFalse(vicky.get('/api/auth/profile/').data['is_workspace_admin'])
        self.assertEqual(self._ids(vicky.get('/api/social/')), [self.ig1.id])
        self.assertEqual(vicky.get(f'/api/social/{self.ig2.id}/overview/').status_code, 404)
        # Admin still sees everything
        self.assertEqual(len(self._ids(self.api.get('/api/social/'))), 3)

    def test_assignment_changes_apply_immediately_without_new_login(self):
        created = self._create_vicky([self.ig1.id])
        vicky = self._member_client()
        self.assertEqual(self._ids(vicky.get('/api/social/')), [self.ig1.id])
        res = self.api.patch(f"/api/auth/admin/users/{created['id']}/",
                             {'account_ids': [self.ig2.id, self.fb1.id]}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self._ids(vicky.get('/api/social/')), sorted([self.ig2.id, self.fb1.id]))

    def test_member_cannot_manage_users_or_connections(self):
        self._create_vicky([self.ig1.id])
        vicky = self._member_client()
        self.assertEqual(vicky.get('/api/auth/admin/users/').status_code, 403)
        self.assertEqual(vicky.post('/api/social/connect/start/', {}, format='json').status_code, 403)
        self.assertEqual(vicky.post(f'/api/social/{self.ig1.id}/disconnect/').status_code, 403)
        self.assertEqual(vicky.delete('/api/social/').status_code, 403)
        self.ig1.refresh_from_db()
        self.assertEqual(self.ig1.status, 'active')

    def test_member_cannot_post_to_unassigned_account(self):
        self._create_vicky([self.ig1.id])
        vicky = self._member_client()
        res = vicky.post('/api/posts/', {
            'caption': 'hello', 'account_ids': [self.ig1.id, self.ig2.id], 'mode': 'now',
        }, format='json')
        self.assertEqual(res.status_code, 403, res.data)
        self.assertFalse(PostTarget.objects.filter(account=self.ig2).exists())

    def test_member_does_not_see_posts_for_other_accounts(self):
        self._create_vicky([self.ig1.id])
        mine = Post.objects.create(organization=self.org, author=self.admin, title='a', caption_text='on ig1')
        PostTarget.objects.create(organization=self.org, post=mine, account=self.ig1)
        theirs = Post.objects.create(organization=self.org, author=self.admin, title='b', caption_text='on ig2')
        PostTarget.objects.create(organization=self.org, post=theirs, account=self.ig2)
        mixed = Post.objects.create(organization=self.org, author=self.admin, title='c', caption_text='both')
        PostTarget.objects.create(organization=self.org, post=mixed, account=self.ig1)
        PostTarget.objects.create(organization=self.org, post=mixed, account=self.ig2)
        vicky = self._member_client()
        self.assertEqual(vicky.get(f'/api/posts/{mine.id}/').status_code, 200)
        self.assertEqual(vicky.get(f'/api/posts/{theirs.id}/').status_code, 404)
        self.assertEqual(vicky.get(f'/api/posts/{mixed.id}/').status_code, 404)
        # Scope never leaks out of the request
        self.assertIsNone(current_scope())
        self.assertEqual(Post.objects.count(), 3)

    def test_password_reset_role_and_deactivate(self):
        created = self._create_vicky([self.ig1.id])
        url = f"/api/auth/admin/users/{created['id']}/"
        self.assertEqual(self.api.patch(url, {'password': 'Fresh#Lotus2026'}, format='json').status_code, 200)
        self._login('vicky', 'Fresh#Lotus2026')
        token_client = self._member_client('vicky@example.com', 'Fresh#Lotus2026')
        self.assertEqual(self.api.patch(url, {'is_active': False}, format='json').status_code, 200)
        self.assertEqual(token_client.get('/api/social/').status_code, 401)
        self.assertEqual(self.api.patch(url, {'is_active': True, 'role': 'admin'}, format='json').status_code, 200)
        self.assertEqual(len(self._ids(self._member_client('vicky', 'Fresh#Lotus2026').get('/api/social/'))), 3)

    def test_guards(self):
        weak = self.api.post('/api/auth/admin/users/', {'username': 'bharath', 'password': '123'}, format='json')
        self.assertEqual(weak.status_code, 400)
        self._create_vicky([])
        dup = self.api.post('/api/auth/admin/users/', {'username': 'VICKY', 'password': MEMBER_PW}, format='json')
        self.assertEqual(dup.status_code, 400)
        bad = self.api.post('/api/auth/admin/users/', {'username': 'bharath', 'password': MEMBER_PW,
                                                        'account_ids': [999999]}, format='json')
        self.assertEqual(bad.status_code, 400)
        self_url = f'/api/auth/admin/users/{self.admin.id}/'
        self.assertEqual(self.api.patch(self_url, {'role': 'member'}, format='json').status_code, 400)
        self.assertEqual(self.api.delete(self_url).status_code, 400)

    def test_remove_user_deletes_login(self):
        created = self._create_vicky([self.ig1.id])
        self.assertEqual(self.api.delete(f"/api/auth/admin/users/{created['id']}/").status_code, 204)
        self.assertFalse(User.objects.filter(username='vicky').exists())
        self.assertTrue(SocialAccount.objects.filter(pk=self.ig1.pk).exists())

    def test_member_auto_dm_rule_must_target_own_account(self):
        self._create_vicky([self.ig1.id])
        vicky = self._member_client()
        res = vicky.post('/api/automation/rules/', {'name': 'x', 'account': 'all'}, format='json')
        self.assertIn(res.status_code, (400, 404))

    def test_member_cannot_see_team_or_change_workspace(self):
        self._create_vicky([self.ig1.id])
        vicky = self._member_client()
        res = vicky.get('/api/auth/team/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['members'], [])
        self.assertEqual(len(self.api.get('/api/auth/team/').data['members']), 2)
        self.assertEqual(vicky.patch('/api/auth/team/', {'brand_voice': 'x'}, format='json').status_code, 403)
        self.assertEqual(vicky.patch('/api/auth/team/', {'profile_name': 'Vicky R'}, format='json').status_code, 200)


class LoginWithAdminSessionTests(TestCase):
    """Being logged in to Django admin in the same browser must not break app sign-in."""

    def test_login_ignores_django_admin_session_cookie(self):
        su = User.objects.create_superuser('root', 'root@example.com', 'Root#Pass2026')
        User.objects.create_user('vennila', password=MEMBER_PW)
        c = APIClient(enforce_csrf_checks=True)
        c.force_login(su)  # Django admin session cookie
        res = c.post('/api/auth/login/', {'email': 'vennila', 'password': MEMBER_PW},
                     format='json', HTTP_ORIGIN='https://localhost:5173')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['user']['username'], 'vennila')



class DisconnectedAssignmentTests(TestCase):
    setUp = AdminAccessTests.setUp
    _login = AdminAccessTests._login
    _account = AdminAccessTests._account
    _create_vicky = AdminAccessTests._create_vicky

    def test_disconnected_account_does_not_block_saving(self):
        created = self._create_vicky([self.ig1.id, self.ig2.id])
        self.ig2.status = 'disconnected'
        self.ig2.save()
        row = next(u for u in self.api.get('/api/auth/admin/users/').data['users'] if u['id'] == created['id'])
        self.assertEqual(row['account_ids'], [self.ig1.id])
        res = self.api.patch(f"/api/auth/admin/users/{created['id']}/", {'account_ids': row['account_ids'] + [self.fb1.id]}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
