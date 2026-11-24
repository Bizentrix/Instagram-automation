from datetime import timedelta
from django.utils import timezone
from rest_framework import serializers
from .models import SocialAccount, OAuthCredential, ChannelScheduleSlot


class ChannelScheduleSlotSerializer(serializers.ModelSerializer):
    day_name = serializers.CharField(source='get_day_of_week_display', read_only=True)

    class Meta:
        model = ChannelScheduleSlot
        fields = ['id', 'social_account', 'day_of_week', 'day_name', 'time_slot', 'is_active']


class SocialAccountSerializer(serializers.ModelSerializer):
    tokenDaysLeft = serializers.SerializerMethodField()
    tokenHoursLeft = serializers.SerializerMethodField()
    is_token_expired = serializers.SerializerMethodField()
    is_token_expiring_soon = serializers.SerializerMethodField()
    token_warning = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    raw_status = serializers.CharField(source='status', read_only=True)
    avatar = serializers.SerializerMethodField()
    name = serializers.SerializerMethodField()
    type = serializers.SerializerMethodField()
    followers = serializers.SerializerMethodField()
    posts_count = serializers.SerializerMethodField()
    queued_count = serializers.SerializerMethodField()
    schedule_slots = ChannelScheduleSlotSerializer(many=True, read_only=True)

    class Meta:
        model = SocialAccount
        fields = [
            'id',
            'organization',
            'platform',
            'account_id',
            'external_id',
            'username',
            'display_name',
            'profile_picture_url',
            'followers_count',
            'follows_count',
            'media_count',
            'category',
            'biography',
            'linked_page_id',
            'linked_page_name',
            'is_verified',
            'connection_source',
            'account_tier',
            'publishing_mode',
            'timezone',
            'is_active',
            'token_expires_at',
            'last_synced_at',
            'created_at',
            'tokenDaysLeft',
            'tokenHoursLeft',
            'is_token_expired',
            'is_token_expiring_soon',
            'token_warning',
            'permissions',
            'status',
            'raw_status',
            'avatar',
            'name',
            'type',
            'followers',
            'posts_count',
            'queued_count',
            'schedule_slots',
        ]
        read_only_fields = ['organization']

    def _resolve_expiry(self, obj):
        if obj.token_expires_at:
            return obj.token_expires_at
        cred = getattr(obj, 'oauth_credential', None)
        return cred.expires_at if cred and cred.expires_at else None

    def get_posts_count(self, obj):
        return obj.media_count or 0

    def get_queued_count(self, obj):
        return obj.scheduled_dispatches.filter(status='queued').count()

    def get_tokenDaysLeft(self, obj):
        if obj.publishing_mode == 'notification':
            return None
        # Facebook Page tokens derived from long-lived tokens never expire in Meta Graph API
        if obj.platform == 'facebook' and obj.status == 'active':
            return 366  # Signals permanent access ("Access never expires") in UI
        exp = self._resolve_expiry(obj)
        if not exp:
            return None
        delta = exp - timezone.now()
        return max(0, delta.days)

    def get_tokenHoursLeft(self, obj):
        if obj.publishing_mode == 'notification':
            return None
        if obj.platform == 'facebook' and obj.status == 'active':
            return None
        exp = self._resolve_expiry(obj)
        if not exp:
            return None
        seconds = (exp - timezone.now()).total_seconds()
        return max(0, int(seconds // 3600))

    def get_is_token_expired(self, obj):
        if obj.publishing_mode == 'notification' or obj.status == 'disconnected':
            return False
        if obj.status == 'expired':
            return True
        # Active Facebook Page tokens do not expire by time
        if obj.platform == 'facebook' and obj.status == 'active':
            return False
        exp = self._resolve_expiry(obj)
        return bool(exp and exp <= timezone.now())

    def get_is_token_expiring_soon(self, obj):
        if self.get_is_token_expired(obj) or obj.publishing_mode == 'notification' or obj.status == 'disconnected':
            return False
        if obj.platform == 'facebook' and obj.status == 'active':
            return False
        if obj.status == 'expiring_soon':
            return True
        exp = self._resolve_expiry(obj)
        if not exp:
            return False
        return exp <= timezone.now() + timedelta(days=7)

    def get_token_warning(self, obj):
        if self.get_is_token_expired(obj):
            return 'Access token has expired. Reconnect this channel to resume publishing and insights sync.'
        if self.get_is_token_expiring_soon(obj):
            days = self.get_tokenDaysLeft(obj)
            if days is not None:
                return f'Access token expires in {days} day(s). Refresh or reconnect soon.'
            return 'Access token is expiring soon. Refresh or reconnect soon.'
        return ''

    def get_permissions(self, obj):
        if obj.publishing_mode == 'notification':
            return ['reminder_notifications', 'queue_scheduling']
        cred = getattr(obj, 'oauth_credential', None)
        if cred and cred.scopes:
            return cred.scopes
        if obj.platform == 'instagram':
            return ['instagram_basic', 'instagram_content_publish', 'instagram_manage_comments', 'instagram_manage_insights']
        if obj.platform == 'facebook':
            return ['pages_show_list', 'pages_read_engagement', 'pages_manage_posts']
        return ['profile_publish', 'queue_scheduling']

    def get_status(self, obj):
        if not obj.is_active or obj.status == 'disconnected':
            return 'Disconnected'
        if obj.publishing_mode == 'notification' or obj.status == 'reminder':
            return 'Reminder Mode'
        if self.get_is_token_expired(obj):
            return 'Expired'
        if self.get_is_token_expiring_soon(obj):
            return 'Expiring Soon'
        return 'Active'

    def get_avatar(self, obj):
        return obj.profile_picture_url or ''

    def get_name(self, obj):
        if obj.platform in ('instagram', 'threads', 'tiktok', 'bluesky', 'mastodon'):
            handle = (obj.username or obj.display_name or '').lstrip('@')
            return f"@{handle}" if handle else f"@{obj.platform}_user"
        return obj.display_name or obj.username

    def get_type(self, obj):
        platform_labels = {
            'instagram': 'Instagram',
            'facebook': 'Facebook',
            'threads': 'Threads',
            'linkedin': 'LinkedIn',
            'bluesky': 'Bluesky',
            'substack': 'Substack',
            'youtube': 'YouTube',
            'tiktok': 'TikTok',
            'mastodon': 'Mastodon',
        }
        base = platform_labels.get(obj.platform, obj.platform.title())
        tier = (obj.account_tier or 'business').replace('_', ' ').title()
        if obj.platform == 'instagram' and obj.is_verified:
            return f"Instagram {tier} (Verified)"
        if obj.publishing_mode == 'notification':
            return f"{base} {tier} (Reminders)"
        return f"{base} {tier}"

    def get_followers(self, obj):
        if obj.followers_count:
            return f"{obj.followers_count:,} followers"
        return '0 followers' if obj.publishing_mode == 'automatic' else 'Reminder Channel'


class OAuthCredentialSerializer(serializers.ModelSerializer):
    class Meta:
        model = OAuthCredential
        exclude = ('access_token',)
