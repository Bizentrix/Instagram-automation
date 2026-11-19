from django.utils import timezone
from rest_framework import serializers
from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    account_info = serializers.SerializerMethodField()
    time_ago = serializers.SerializerMethodField()
    time = serializers.SerializerMethodField()
    icon = serializers.SerializerMethodField()
    desc = serializers.CharField(source='description', read_only=True)
    unread = serializers.SerializerMethodField()
    action = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = (
            'id',
            'organization',
            'user',
            'account',
            'account_info',
            'title',
            'description',
            'desc',
            'notification_type',
            'category',
            'status',
            'action_link',
            'action',
            'metadata',
            'is_read',
            'unread',
            'icon',
            'time_ago',
            'time',
            'created_at',
        )
        read_only_fields = ('id', 'created_at', 'organization', 'user')

    def get_account_info(self, obj):
        if not obj.account:
            return None
        return {
            'id': obj.account.id,
            'platform': obj.account.platform,
            'username': obj.account.username,
            'avatar_url': getattr(obj.account, 'profile_picture_url', '') or getattr(obj.account, 'avatar_url', ''),
        }

    def get_time_ago(self, obj):
        if not obj.created_at:
            return 'Just now'
        now = timezone.now()
        diff = now - obj.created_at
        seconds = max(0, diff.total_seconds())

        if seconds < 60:
            return 'Just now'
        if seconds < 3600:
            mins = max(1, int(seconds // 60))
            return f"{mins}m ago"
        if seconds < 86400:
            hours = max(1, int(seconds // 3600))
            return f"{hours}h ago"
        days = max(1, int(seconds // 86400))
        return f"{days}d ago"

    def get_time(self, obj):
        return self.get_time_ago(obj)

    def get_unread(self, obj):
        return not obj.is_read

    def get_icon(self, obj):
        icon_map = {
            'success': 'check_circle',
            'warning': 'warning',
            'error': 'error',
            'ai': 'psychology',
            'milestone': 'celebration',
        }
        return icon_map.get(obj.notification_type, 'notifications')

    def get_action(self, obj):
        if not obj.action_link:
            return None
        label = (obj.metadata or {}).get('action_label')
        if not label:
            link = obj.action_link.lower()
            if 'reports' in link:
                label = 'View Report'
            elif 'best-time' in link:
                label = 'View Insights'
            elif 'post-analytics' in link or 'analytics' in link:
                label = 'View Analytics'
            elif 'social-accounts' in link:
                label = 'Re-authorize Channel'
            elif 'calendar' in link:
                label = 'Open Calendar'
            elif 'comments' in link:
                label = 'Open Inbox'
            else:
                label = 'View Details'
        return {
            'label': label,
            'link': obj.action_link,
        }
