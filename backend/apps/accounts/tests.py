from datetime import date, timedelta
from django.contrib.auth.models import User
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import BrandVoiceSettings, Organization, TeamMember, UserProfile
from apps.ai_assistant.models import AIInsight
from apps.analytics.models import (
    AccountInsightSnapshot,
    AudienceActivity,
    PostInsightSnapshot,
)
from apps.automation.models import AutomationLog, AutomationRule
from apps.comments.models import AIReplySuggestion, Comment
from apps.content.models import MediaAsset, Post, PostTarget
from apps.notifications.models import Notification
from apps.reports.models import Report
from apps.scheduling.models import ScheduledJob
from apps.social_accounts.crypto import decrypt_token, encrypt_token
from apps.social_accounts.models import SocialAccount


class Step1DatabaseSchemaTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(
            name='Acme Social',
            slug='acme-social',
            brand_voice='Sharp, friendly, metric-driven.',
        )
        self.user = User.objects.create_user(
            username='alex_owner',
            email='alex@acme.io',
            password='StrongPassword@2026',
        )
        self.profile = UserProfile.objects.create(
            user=self.user,
            organization=self.org,
            role='Owner',
        )
        self.member = TeamMember.objects.create(
            organization=self.org,
            user=self.user,
            role='owner',
        )
        self.brand_voice = BrandVoiceSettings.objects.create(
            organization=self.org,
            tone='Educational',
        )
        self.account = SocialAccount.objects.create(
            organization=self.org,
            platform='instagram',
            external_id='17841400001',
            username='@acmesocial',
            token_expires_at=timezone.now() + timedelta(days=60),
            status='active',
        )
        self.account.set_access_token('EAAB_test_secret_token_987654')
        self.account.save()

    def test_fernet_token_encryption_roundtrip(self):
        self.account.refresh_from_db()
        self.assertTrue(self.account.access_token.startswith('enc::'))
        self.assertNotIn('EAAB_test_secret_token_987654', self.account.access_token)
        self.assertEqual(self.account.get_access_token(), 'EAAB_test_secret_token_987654')

        cipher = encrypt_token('plain_meta_token')
        self.assertTrue(cipher.startswith('enc::'))
        self.assertEqual(decrypt_token(cipher), 'plain_meta_token')

    def test_brand_voice_inherits_prompt_and_scoping(self):
        self.assertEqual(self.brand_voice.brand_prompt, 'Sharp, friendly, metric-driven.')
        self.assertEqual(self.brand_voice.organization_id, self.org.id)

    def test_all_domain_tables_create_and_scope_by_organization(self):
        asset = MediaAsset.objects.create(
            organization=self.org,
            file='content_library/sample.jpg',
            filename='sample.jpg',
            file_type='image',
            uploaded_by=self.user,
        )
        self.assertEqual(asset.organization, self.org)

        post = Post.objects.create(
            organization=self.org,
            author=self.user,
            title='Launch Day',
            caption_text='Big release today!',
            status='scheduled',
            scheduled_at=timezone.now() + timedelta(hours=2),
        )
        target = PostTarget.objects.create(
            post=post,
            account=self.account,
            status='queued',
            scheduled_at=post.scheduled_at,
        )
        self.assertEqual(target.organization_id, self.org.id)

        job = ScheduledJob.objects.create(
            post=post,
            account=self.account,
            post_target=target,
            scheduled_at=post.scheduled_at,
            status='queued',
        )
        self.assertEqual(job.organization_id, self.org.id)
        self.assertTrue(job.idempotency_key.startswith('job-'))

        snap = PostInsightSnapshot.objects.create(
            post=post,
            post_target=target,
            account=self.account,
            likes=42,
            comments=5,
            reach=900,
        )
        self.assertEqual(snap.organization_id, self.org.id)

        acct_snap = AccountInsightSnapshot.objects.create(
            account=self.account,
            followers_count=1200,
            profile_visits=85,
        )
        self.assertEqual(acct_snap.organization_id, self.org.id)

        activity = AudienceActivity.objects.create(
            account=self.account,
            weekday=2,
            hour=18,
            score=94.5,
        )
        self.assertEqual(activity.organization_id, self.org.id)

        insight = AIInsight.objects.create(
            account=self.account,
            date_range_start=date.today() - timedelta(days=30),
            date_range_end=date.today(),
            positive_momentum=[{'title': 'Reels working well'}],
        )
        self.assertEqual(insight.organization_id, self.org.id)

        comment = Comment.objects.create(
            social_account=self.account,
            platform_comment_id='cm_1001',
            author_name='Jane Doe',
            content='How much does this cost?',
            sentiment='inquiry',
        )
        self.assertEqual(comment.organization_id, self.org.id)

        suggestion = AIReplySuggestion.objects.create(
            comment=comment,
            account=self.account,
            suggested_text='Thanks for asking! Check your DM.',
            status='pending',
        )
        self.assertEqual(suggestion.organization_id, self.org.id)

        rule = AutomationRule.objects.create(
            organization=self.org,
            account=self.account,
            name='Price Inquiry DM',
            trigger_keyword='cost, price',
            action_payload='Sent pricing details',
        )
        self.assertEqual(rule.keywords, ['cost', 'price'])

        log = AutomationLog.objects.create(
            automation_rule=rule,
            comment=comment,
            action_taken='Replied via rule',
        )
        self.assertEqual(log.organization_id, self.org.id)
        self.assertEqual(log.account_id, self.account.id)

        report = Report.objects.create(
            organization=self.org,
            generated_by=self.user,
            title='Monthly KPI Report',
            date_range_start=date.today() - timedelta(days=30),
            date_range_end=date.today(),
            format='pdf',
            status='ready',
        )
        report.accounts.add(self.account)
        self.assertEqual(report.accounts.count(), 1)

        noti = Notification.objects.create(
            user=self.user,
            account=self.account,
            title='Published',
            description='Post went live',
        )
        self.assertEqual(noti.organization_id, self.org.id)
        self.assertEqual(noti.status, 'unread')

    def test_unique_constraints_and_postgres_indexes(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                SocialAccount.objects.create(
                    organization=self.org,
                    platform='instagram',
                    account_id=self.account.account_id,
                    username='@dup',
                )

        if connection.vendor == 'postgresql':
            with connection.cursor() as cur:
                cur.execute(
                    "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'scheduling_scheduledjob'"
                )
                idx_names = [row[0] for row in cur.fetchall()]
            joined = ' '.join(idx_names)
            self.assertIn('account', joined)
            self.assertIn('status', joined)
            self.assertIn('schedul', joined)


class ProfileAndTeamViewTests(TestCase):
    def setUp(self):
        from rest_framework.test import APIClient
        self.client = APIClient()

        self.org = Organization.objects.create(
            name='Lumina Studio',
            slug='lumina-studio',
            brand_voice='Bold, refined, and authentic.',
        )
        self.owner = User.objects.create_user(
            username='owner_user',
            email='owner@lumina.io',
            password='InitialPassword@2026',
            first_name='Owner',
            last_name='User',
        )
        self.profile = UserProfile.objects.create(
            user=self.owner,
            organization=self.org,
            role='Director',
            avatar_url='https://example.com/avatar.png',
        )
        self.owner_member = TeamMember.objects.create(
            organization=self.org,
            user=self.owner,
            role='owner',
        )

    def test_get_and_patch_profile(self):
        self.client.force_authenticate(user=self.owner)

        # GET profile
        res = self.client.get('/api/auth/profile/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['name'], 'Owner User')
        self.assertEqual(res.data['role'], 'Director')
        self.assertEqual(res.data['avatar_url'], 'https://example.com/avatar.png')

        # PATCH profile name and role
        res_patch = self.client.patch('/api/auth/profile/', {
            'name': 'Sarah Jenkins',
            'role': 'Creative Director',
            'avatar_url': 'https://example.com/sarah.png',
        })
        self.assertEqual(res_patch.status_code, 200)
        self.owner.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.owner.first_name, 'Sarah Jenkins')
        self.assertEqual(self.profile.role, 'Creative Director')
        self.assertEqual(self.profile.avatar_url, 'https://example.com/sarah.png')

    def test_profile_password_change(self):
        self.client.force_authenticate(user=self.owner)

        # Bad current password
        res_bad = self.client.patch('/api/auth/profile/', {
            'current_password': 'WrongPassword',
            'new_password': 'NewPassword@2026',
        })
        self.assertEqual(res_bad.status_code, 400)

        # Good password
        res_good = self.client.patch('/api/auth/profile/', {
            'current_password': 'InitialPassword@2026',
            'new_password': 'NewPassword@2026',
        })
        self.assertEqual(res_good.status_code, 200)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password('NewPassword@2026'))

    def test_team_member_lifecycle(self):
        self.client.force_authenticate(user=self.owner)

        # GET team
        res = self.client.get('/api/auth/team/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data['members']), 1)
        self.assertEqual(res.data['organization']['name'], 'Lumina Studio')

        # PATCH team (organization and brand voice)
        res_patch = self.client.patch('/api/auth/team/', {
            'organization_name': 'Lumina Global Studio',
            'brand_voice': 'Ultra-modern, minimalist, punchy.',
        })
        self.assertEqual(res_patch.status_code, 200)
        self.org.refresh_from_db()
        self.assertEqual(self.org.name, 'Lumina Global Studio')
        self.assertEqual(self.org.brand_voice, 'Ultra-modern, minimalist, punchy.')

        # POST invite member
        res_invite = self.client.post('/api/auth/team/', {
            'email': 'mark@lumina.io',
            'name': 'Mark Editor',
            'role': 'editor',
        })
        self.assertEqual(res_invite.status_code, 201)
        self.assertEqual(TeamMember.objects.filter(organization=self.org).count(), 2)
        invited_member_id = res_invite.data['member']['id']

        # DELETE cannot remove last owner
        res_del_owner = self.client.delete(f'/api/auth/team/?id={self.owner_member.id}')
        self.assertEqual(res_del_owner.status_code, 400)

        # DELETE invited member
        res_del = self.client.delete(f'/api/auth/team/?id={invited_member_id}')
        self.assertEqual(res_del.status_code, 204)
        self.assertEqual(TeamMember.objects.filter(organization=self.org).count(), 1)

