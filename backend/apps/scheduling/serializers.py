from rest_framework import serializers
from apps.content.serializers import PostSerializer, PostTargetSerializer
from apps.social_accounts.serializers import SocialAccountSerializer
from .models import PublishingHistory, ScheduledJob, ScheduledPost


class PublishingHistorySerializer(serializers.ModelSerializer):
    account_username = serializers.CharField(source='social_account.username', read_only=True)
    account_platform = serializers.CharField(source='social_account.platform', read_only=True)

    class Meta:
        model = PublishingHistory
        fields = [
            'id',
            'social_account',
            'account_username',
            'account_platform',
            'platform_post_id',
            'published_at',
            'status',
            'error_message',
        ]


class ScheduledJobSerializer(serializers.ModelSerializer):
    account_username = serializers.CharField(source='account.username', read_only=True)
    account_platform = serializers.CharField(source='account.platform', read_only=True)

    class Meta:
        model = ScheduledJob
        fields = [
            'id',
            'account',
            'account_username',
            'account_platform',
            'post_target',
            'scheduled_at',
            'timezone',
            'status',
            'idempotency_key',
            'attempts',
            'max_attempts',
            'next_retry_at',
            'last_error',
            'executed_at',
        ]


class ScheduledPostSerializer(serializers.ModelSerializer):
    post_title = serializers.CharField(source='post.title', read_only=True)
    post_caption = serializers.CharField(source='post.caption_text', read_only=True)
    post_type = serializers.CharField(source='post.post_type', read_only=True)
    post_details = PostSerializer(source='post', read_only=True)
    accounts = SocialAccountSerializer(source='social_accounts', many=True, read_only=True)
    targets = PostTargetSerializer(source='post.targets', many=True, read_only=True)
    jobs = ScheduledJobSerializer(many=True, read_only=True)
    history = PublishingHistorySerializer(many=True, read_only=True)

    class Meta:
        model = ScheduledPost
        fields = '__all__'
