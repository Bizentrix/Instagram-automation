import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from django.contrib.auth.models import User
from apps.accounts.models import Organization, UserProfile, TeamMember
from apps.social_accounts.models import SocialAccount, OAuthCredential
from apps.content.models import MediaFile, Post, PostMedia, Caption, Hashtag
from apps.scheduling.models import ScheduledPost, PublishingHistory
from apps.analytics.models import PostAnalytics, AccountAnalytics
from apps.ai_assistant.models import AIRecommendation
from apps.comments.models import Comment, CommentReply
from apps.automation.models import AutomationRule
from apps.notifications.models import Notification
from django.utils import timezone
from datetime import timedelta

print("Seeding SocialSync PostgreSQL Database...")

# 1. Organization & User
org, _ = Organization.objects.get_or_create(
    slug='lumina-agency',
    defaults={
        'name': 'Lumina Agency',
        'plan': 'Enterprise Growth',
        'brand_voice': 'Decisive, dependable, fluid and polite. We speak with the precision utility of modern developer tooling while maintaining the warm approachable ergonomics of collaborative software.',
    }
)

user, created = User.objects.get_or_create(
    username='sarah.jenkins',
    defaults={
        'email': 'sarah.jenkins@lumina-studio.io',
        'first_name': 'Sarah',
        'last_name': 'Jenkins',
        'is_staff': True,
        'is_superuser': True,
    }
)
if created:
    user.set_password('SocialSync@2026')
    user.save()

profile, _ = UserProfile.objects.get_or_create(
    user=user,
    defaults={
        'role': 'Marketing Lead',
        'avatar_url': 'https://lh3.googleusercontent.com/aida-public/AB6AXuCv0ZB9nXUU4gm_tM5huzKxjOmMGiuaz5aX-mKimqSgpfoFgpYwWPxGZy8ADvnt9r7eeO-l07_tmfPcHvvoX4WeGkaZtW_OEVYvDDKqBThSDPO0wv3cPT4U2Szf0lQDib1TvQxu7-cRbfWzX9n0sJgzFJLON4BvqJQYTs_QzyAJEsC8Cvi-LqrVeGOGZHuJ8RhPjY1EnC3H8XBUWN_iV6pXwT3qPTqc3LkYU-QM'
    }
)

TeamMember.objects.get_or_create(
    organization=org,
    user=user,
    defaults={'role': 'owner'}
)

# 2. Social Accounts (Only real accounts connected by user are saved)
# No hardcoded dummy accounts are seeded.

# 3. Post & Analytics
post, _ = Post.objects.get_or_create(
    organization=org,
    title='Autumn Fashion Drop – Behind the Scenes',
    defaults={
        'author': user,
        'caption_text': 'Step into the new season with an elevated perspective. Our Autumn/Winter collection blends fluid ergonomics with deliberate precision.',
        'post_type': 'reel',
        'status': 'published',
        'location': 'SoHo, New York',
    }
)

PostAnalytics.objects.get_or_create(
    post=post,
    defaults={
        'reach': 48290,
        'impressions': 89200,
        'likes': 5340,
        'comments': 412,
        'shares': 890,
        'saves': 2420,
        'video_views': 38200,
        'completion_rate': 68.2,
    }
)

# 4. Comments
first_acc = SocialAccount.objects.first()
if first_acc:
    c1, _ = Comment.objects.get_or_create(
        platform_comment_id='c_ig_101',
        defaults={
            'social_account': first_acc,
            'post_id': str(post.id),
            'post_title': post.title,
            'author_name': 'Marcus Vance (@marcus_design)',
            'author_avatar': 'https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?w=100',
            'content': 'What camera setup did you use for that slow pan at 0:14? The color grading is insane! 🔥',
            'sentiment': 'positive',
            'is_read': False,
        }
    )

# 5. Automation Rules
AutomationRule.objects.get_or_create(
    organization=org,
    name='Viral Keyword DM & Comment Trigger',
    defaults={
        'category': 'Growth & Leads',
        'trigger_type': 'keyword_match',
        'trigger_keyword': 'TEMPLATE, GUIDE, BLUEPRINT',
        'action_type': 'auto_reply_dm',
        'action_payload': 'Send automated Instagram DM with download link and reply publicly',
        'execution_count': 1420,
        'is_active': True,
    }
)

# 6. Notifications
Notification.objects.get_or_create(
    user=user,
    title='Carousel Published Successfully',
    defaults={
        'description': 'Autumn Fashion Campaign Cover deployed across Instagram Feed & Facebook Page with zero latency.',
        'notification_type': 'success',
        'category': 'publishing',
        'is_read': False,
    }
)

Notification.objects.get_or_create(
    user=user,
    title='Meta OAuth Token Expiring in 48 Hours',
    defaults={
        'description': 'The Long-Lived Access Token for Facebook Page "Creative Pulse Studio" expires in 48 hours. Please re-authorize.',
        'notification_type': 'warning',
        'category': 'health',
        'action_link': '/social-accounts',
        'is_read': False,
    }
)

print("Database seeding completed successfully.")

