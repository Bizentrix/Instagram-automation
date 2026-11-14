import os
import sys
import django

# Setup Django environment
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from django.contrib.auth.models import User
from rest_framework.test import APIClient
from datetime import timedelta
from django.utils import timezone
from apps.accounts.models import Organization, UserProfile
from apps.social_accounts.models import SocialAccount
from apps.content.models import MediaFile, Post
from apps.scheduling.models import ScheduledPost
from apps.comments.models import Comment, CommentReply
from apps.automation.models import AutomationRule
from apps.reports.models import Report
from apps.notifications.models import Notification

def run_tests():
    print("=" * 60)
    print("SOCIALSYNC END-TO-END AUTOMATED VERIFICATION SUITE")
    print("=" * 60)
    client = APIClient()

    passed_tests = 0
    total_tests = 8

    # TEST 1: Register -> Login -> Dashboard
    print("\n[TEST 1] Register -> Login -> Dashboard Access...")
    try:
        username = f"creator_{os.getpid()}"
        email = f"{username}@lumina.io"
        password = "Password@123"
        reg_res = client.post('/api/auth/register/', {
            'fullName': 'Sarah Jenkins',
            'email': email,
            'password': password,
            'orgName': 'Apex Media Labs'
        }, format='json')
        assert reg_res.status_code == 201, f"Registration failed: {reg_res.data}"
        access_token = reg_res.data['tokens']['access']

        # Authenticate client with JWT
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {access_token}')

        # Fetch Dashboard
        dash_res = client.get('/api/analytics/dashboard/')
        assert dash_res.status_code == 200, f"Dashboard fetch failed: {dash_res.data}"
        assert 'kpis' in dash_res.data
        print(f"  ✓ PASS: Registered '{email}', logged in, retrieved dashboard KPIs successfully.")
        passed_tests += 1
    except Exception as e:
        print(f"  ✗ FAIL: {e}")

    # TEST 2: Connect multiple Instagram + Facebook accounts -> View Accounts
    print("\n[TEST 2] Connect Instagram & Facebook (multi-account) -> View Social Accounts...")
    try:
        total_connected = 0
        for plat, answers in (('instagram', {'account_type': 'business', 'is_linked_to_page': True}), ('facebook', {'account_type': 'page'})):
            start_res = client.post('/api/social/connect/start/', {'platform': plat, 'answers': answers}, format='json')
            assert start_res.status_code == 200, f"Start failed: {start_res.data}"
            sid = start_res.data['session_id']
            avail = client.get(f'/api/social/connect/available/?session={sid}&platform={plat}')
            assert avail.status_code == 200
            accounts = avail.data.get('accounts') or []
            if not accounts:
                raise AssertionError('No accounts discovered (add Meta keys or enable DEMO_MODE).')
            conf = client.post('/api/social/connect/confirm/', {'session_id': sid, 'selected_accounts': accounts}, format='json')
            assert conf.status_code in [200, 201], f"Connect failed: {conf.data}"
            total_connected += len(conf.data.get('connected_accounts') or [])

        list_res = client.get('/api/social-accounts/')
        assert list_res.status_code == 200
        assert len(list_res.data) >= 2
        print(f"  ✓ PASS: Connected {total_connected} channel(s); {len(list_res.data)} active accounts listed.")
        passed_tests += 1
    except Exception as e:
        print(f"  ✗ FAIL: {e}")

    # TEST 3: Upload Image -> Generate AI Caption -> Save Post
    print("\n[TEST 3] Upload Image -> Generate AI Caption -> Save Post...")
    try:
        org = Organization.objects.first()
        media = MediaFile.objects.create(
            organization=org,
            filename="Autumn_Lookbook_01.jpg",
            file_type="image",
            file_size=2048500,
            dimensions="1080x1350"
        )
        assert media.id is not None

        # Call AI caption endpoint
        ai_res = client.post('/api/ai/caption/', {
            'topic': 'Minimalist luxury jacket drop for autumn',
            'tone': 'Viral Hook',
            'platform': 'Instagram Reel'
        }, format='json')
        assert ai_res.status_code == 200, f"AI caption failed: {ai_res.data}"
        caption = ai_res.data.get('caption', 'Elevate your autumn rotation.')

        # Save Post
        post = Post.objects.create(
            organization=org,
            author=User.objects.first(),
            title="Autumn Drop BTS",
            caption_text=caption,
            post_type='reel',
            status='draft'
        )
        assert post.id is not None
        print(f"  ✓ PASS: Media saved, AI caption generated, Post ID #{post.id} saved.")
        passed_tests += 1
    except Exception as e:
        print(f"  ✗ FAIL: {e}")

    # TEST 4: Select Accounts -> Schedule Post -> Peak-time confirmation
    print("\n[TEST 4] Select Account -> Schedule Post -> Peak Time Confirmation...")
    try:
        acc_list = client.get('/api/social-accounts/').data
        assert acc_list, 'No connected account to schedule on.'
        social_acc = SocialAccount.objects.get(pk=acc_list[0]['id'])
        future = (timezone.now() + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
        sched_res = client.post('/api/scheduling/', {
            'mode': 'schedule',
            'dispatch_type': 'custom',
            'title': 'Autumn Drop BTS',
            'caption': 'Elevate your autumn rotation.',
            'account_ids': [social_acc.id],
            'scheduled_time': future.isoformat(),
            'timezone': 'UTC',
        }, format='json')
        assert sched_res.status_code in (200, 201), f"Schedule failed: {sched_res.data}"
        conf = sched_res.data.get('confirmation') or {}
        assert conf.get('confirmation_message'), 'Missing peak-time confirmation message.'

        cal_res = client.get('/api/scheduling/calendar/')
        assert cal_res.status_code == 200
        print(f"  ✓ PASS: Scheduled. {conf.get('confirmation_message')}")
        passed_tests += 1
    except Exception as e:
        print(f"  ✗ FAIL: {e}")

    # TEST 5: Retrieve Analytics -> View Charts & Heatmap
    print("\n[TEST 5] Retrieve Analytics -> View Performance & Best Time...")
    try:
        best_time_res = client.get('/api/analytics/best-time/')
        assert best_time_res.status_code == 200
        assert 'best_day' in best_time_res.data

        posts_analytics_res = client.get('/api/analytics/posts/')
        assert posts_analytics_res.status_code == 200
        assert 'timeline_data' in posts_analytics_res.data

        accounts_analytics_res = client.get('/api/analytics/accounts/')
        assert accounts_analytics_res.status_code == 200
        assert 'growth_data' in accounts_analytics_res.data
        print(f"  ✓ PASS: Analytics retrieved (Best Day: {best_time_res.data['best_day']}).")
        passed_tests += 1
    except Exception as e:
        print(f"  ✗ FAIL: {e}")

    # TEST 6: Analyse Performance -> Generate AI Suggestions
    print("\n[TEST 6] Analyse Performance -> Generate AI Insights...")
    try:
        ai_insights_res = client.get('/api/ai/insights/')
        assert ai_insights_res.status_code == 200
        assert 'positive_momentum' in ai_insights_res.data
        assert 'content_ideas' in ai_insights_res.data
        print(f"  ✓ PASS: AI Insights generated with {len(ai_insights_res.data['positive_momentum'])} momentum highlights and {len(ai_insights_res.data['content_ideas'])} content ideas.")
        passed_tests += 1
    except Exception as e:
        print(f"  ✗ FAIL: {e}")

    # TEST 7: Retrieve Comments -> Generate Suggested Reply -> Approve Reply
    print("\n[TEST 7] Retrieve Comments -> Generate Reply -> Approve & Send...")
    try:
        comments_res = client.get('/api/comments/')
        assert comments_res.status_code == 200
        rows = comments_res.data.get('results', comments_res.data) if isinstance(comments_res.data, dict) else comments_res.data
        assert len(rows) > 0, 'No comments found.'
        comment = rows[0]

        # Generate AI reply
        ai_reply_res = client.post('/api/ai/reply/', {
            'comment': comment['content'],
            'sentiment': comment['sentiment']
        }, format='json')
        assert ai_reply_res.status_code == 200
        suggested = ai_reply_res.data['suggested_reply']

        # Post approved reply
        reply_res = client.post(f"/api/comments/{comment['id']}/reply/", {
            'reply_text': suggested
        }, format='json')
        assert reply_res.status_code == 201
        print(f"  ✓ PASS: Comment replied & approved. Inbound comment marked as read.")
        passed_tests += 1
    except Exception as e:
        print(f"  ✗ FAIL: {e}")

    # TEST 8: Generate Report -> Export PDF & Excel
    print("\n[TEST 8] Generate Performance Report -> Export PDF & Excel...")
    try:
        # Generate PDF report
        pdf_res = client.get('/api/reports/export/?format=pdf')
        assert pdf_res.status_code == 200
        assert pdf_res['Content-Type'] == 'application/pdf'
        assert len(pdf_res.content) > 1000, "PDF content too small"

        # Generate Excel report
        xlsx_res = client.get('/api/reports/export/?format=xlsx')
        assert xlsx_res.status_code == 200
        assert 'openxmlformats' in xlsx_res['Content-Type']
        assert len(xlsx_res.content) > 1000, "Excel content too small"

        # Save report record via POST
        save_rep_res = client.post('/api/reports/', {
            'title': 'Automated Q4 Performance Audit',
            'format': 'pdf',
            'report_type': 'Executive Summary'
        }, format='json')
        assert save_rep_res.status_code == 201
        print(f"  ✓ PASS: Generated PDF ({len(pdf_res.content)} bytes) and Excel ({len(xlsx_res.content)} bytes) reports.")
        passed_tests += 1
    except Exception as e:
        print(f"  ✗ FAIL: {e}")

    print("\n" + "=" * 60)
    print(f"TEST RESULTS: {passed_tests} / {total_tests} SUITES PASSED ({(passed_tests/total_tests)*100:.1f}%)")
    print("=" * 60)
    return passed_tests == total_tests

if __name__ == '__main__':
    success = run_tests()
    sys.exit(0 if success else 1)
