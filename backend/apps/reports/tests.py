import io
from datetime import date, timedelta
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
import openpyxl

from apps.accounts.models import Organization, TeamMember, UserProfile
from apps.analytics.models import AccountInsightSnapshot, PostInsightSnapshot
from apps.content.models import Post, PostTarget
from apps.notifications.models import Notification
from apps.reports.models import Report
from apps.reports.report_generator import generate_excel_report, generate_pdf_report
from apps.reports.tasks import generate_report_task
from apps.social_accounts.models import SocialAccount


class Step9ReportsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='report.analyst',
            email='analyst@lumina-studio.io',
            password='TestPassword123!',
        )
        self.org = Organization.objects.create(name='Lumina Agency', slug='lumina-agency')
        UserProfile.objects.create(user=self.user, organization=self.org)
        TeamMember.objects.create(organization=self.org, user=self.user, role='owner')

        # Other org for tenant isolation testing
        self.other_user = User.objects.create_user(
            username='other.agent',
            email='other@competitor.io',
            password='OtherPassword123!',
        )
        self.other_org = Organization.objects.create(name='Competitor Studio', slug='competitor-studio')
        UserProfile.objects.create(user=self.other_user, organization=self.other_org)
        TeamMember.objects.create(organization=self.other_org, user=self.other_user, role='owner')

        # Seed SocialAccount
        self.account = SocialAccount.objects.create(
            organization=self.org,
            platform='instagram',
            account_id='17841400010',
            username='@lumina.agency',
            display_name='Lumina Agency',
            followers_count=14500,
            status='connected',
            is_active=True,
        )

        today = timezone.localdate()
        # Seed a post & snapshot
        self.post = Post.objects.create(
            organization=self.org,
            author=self.user,
            title='Viral Reel Strategy',
            caption_text='10 productivity workflows to master social media #ai #strategy',
            post_type='reel',
            status='published',
        )
        self.target = PostTarget.objects.create(
            organization=self.org,
            post=self.post,
            account=self.account,
            status='published',
            published_at=timezone.now() - timedelta(days=2),
        )
        PostInsightSnapshot.objects.create(
            organization=self.org,
            account=self.account,
            post=self.post,
            post_target=self.target,
            snapshot_date=today - timedelta(days=2),
            reach=5420,
            impressions=12300,
            likes=480,
            comments=94,
            saves=165,
            shares=72,
            engagement_rate=6.59,
        )
        AccountInsightSnapshot.objects.create(
            organization=self.org,
            account=self.account,
            snapshot_date=today - timedelta(days=2),
            followers_count=14500,
            followers_delta=85,
            profile_visits=240,
            website_clicks=48,
            impressions=12300,
            reach=5420,
        )

        self.client.force_authenticate(user=self.user)

    def test_pdf_report_generator_produces_valid_pdf_bytes(self):
        today = timezone.localdate()
        report = Report.objects.create(
            organization=self.org,
            generated_by=self.user,
            title='Q4 Executive Briefing',
            report_type='Executive Summary',
            date_range_start=today - timedelta(days=30),
            date_range_end=today,
            format='pdf',
            status='queued',
        )
        report.accounts.add(self.account)

        pdf_bytes = generate_pdf_report(report)
        self.assertTrue(isinstance(pdf_bytes, bytes))
        self.assertTrue(pdf_bytes.startswith(b'%PDF-'))
        self.assertGreater(len(pdf_bytes), 1500)

    def test_excel_report_generator_produces_four_sheets_with_headers(self):
        today = timezone.localdate()
        report = Report.objects.create(
            organization=self.org,
            generated_by=self.user,
            title='Monthly Multi-Channel Ledger',
            report_type='Executive Summary',
            date_range_start=today - timedelta(days=30),
            date_range_end=today,
            format='xlsx',
            status='queued',
        )
        report.accounts.add(self.account)

        xlsx_bytes = generate_excel_report(report)
        self.assertTrue(isinstance(xlsx_bytes, bytes))
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
        expected_sheets = ['Executive Summary', 'Daily Timeline', 'Top Posts', 'Audience Growth']
        for s in expected_sheets:
            self.assertIn(s, wb.sheetnames)

        # Check sheet 1 content
        ws1 = wb['Executive Summary']
        self.assertIn('SocialSync Performance Report', str(ws1['A1'].value))

    def test_generate_report_task_lifecycle_and_notification(self):
        today = timezone.localdate()
        report = Report.objects.create(
            organization=self.org,
            generated_by=self.user,
            title='Automated Performance Snapshot',
            date_range_start=today - timedelta(days=7),
            date_range_end=today,
            format='pdf',
            status='queued',
        )

        result = generate_report_task(report.id)
        self.assertEqual(result['status'], 'ready')

        report.refresh_from_db()
        self.assertEqual(report.status, 'ready')
        self.assertTrue(report.file)
        self.assertTrue(report.file_size)
        self.assertIsNotNone(report.completed_at)

        # Verify in-app notification created
        notif = Notification.objects.filter(organization=self.org, user=self.user, category='reporting').first()
        self.assertIsNotNone(notif)
        self.assertIn('ready for download', notif.description)

    def test_report_api_crud_and_tenant_isolation(self):
        today = timezone.localdate()

        # 1. POST create report
        payload = {
            'title': 'API Generated Brief',
            'report_type': 'Campaign Audit',
            'format': 'pdf',
            'date_range': '30d',
            'accounts': [self.account.id],
            'metrics': ['reach', 'engagement', 'followers'],
        }
        res = self.client.post('/api/reports/', payload, format='json')
        self.assertEqual(res.status_code, 201)
        report_id = res.data['id']
        self.assertEqual(res.data['title'], 'API Generated Brief')
        self.assertEqual(res.data['status'], 'ready')

        # 2. GET list reports
        res_list = self.client.get('/api/reports/')
        self.assertEqual(res_list.status_code, 200)
        self.assertTrue(len(res_list.data) >= 1)
        self.assertEqual(res_list.data[0]['id'], report_id)

        # 3. GET download report
        res_down = self.client.get(f'/api/reports/{report_id}/download/')
        self.assertEqual(res_down.status_code, 200)
        self.assertEqual(res_down['Content-Type'], 'application/pdf')

        # 4. Tenant Isolation Check: other user cannot access or delete
        other_client = APIClient()
        other_client.force_authenticate(user=self.other_user)

        res_other_list = other_client.get('/api/reports/')
        self.assertEqual(res_other_list.status_code, 200)
        self.assertEqual(len(res_other_list.data), 0)

        res_other_get = other_client.get(f'/api/reports/{report_id}/')
        self.assertEqual(res_other_get.status_code, 404)

        res_other_del = other_client.delete(f'/api/reports/{report_id}/')
        self.assertEqual(res_other_del.status_code, 404)

        # 5. Author DELETE report
        res_del = self.client.delete(f'/api/reports/{report_id}/')
        self.assertEqual(res_del.status_code, 204)
        self.assertFalse(Report.objects.filter(id=report_id).exists())
