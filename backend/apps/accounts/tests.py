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

        with connection.cursor() as cur:
            cur.execute(
                "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'scheduling_scheduledjob'"
            )
            idx_names = [row[0] for row in cur.fetchall()]
        joined = ' '.join(idx_names)
        self.assertIn('account', joined)
        self.assertIn('status', joined)
        self.assertIn('schedul', joined)
