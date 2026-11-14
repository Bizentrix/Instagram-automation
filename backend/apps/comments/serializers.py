from rest_framework import serializers
from .models import AIReplySuggestion, Comment, CommentReply


class CommentReplySerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()

    class Meta:
        model = CommentReply
        fields = [
            'id',
            'comment',
            'author',
            'author_name',
            'reply_text',
            'external_reply_id',
            'is_ai_generated',
            'is_approved',
            'sent_at',
        ]

    def get_author_name(self, obj):
        if obj.author:
            return obj.author.get_full_name() or obj.author.username
        return 'AI Assistant' if obj.is_ai_generated else 'SocialSync Staff'


class AIReplySuggestionSerializer(serializers.ModelSerializer):
    comment_content = serializers.CharField(source='comment.content', read_only=True)
    author_name = serializers.CharField(source='comment.author_name', read_only=True)
    author_username = serializers.CharField(source='comment.author_username', read_only=True)
    sentiment = serializers.CharField(source='comment.sentiment', read_only=True)
    post_title = serializers.CharField(source='comment.post_title', read_only=True)
    platform = serializers.CharField(source='account.platform', read_only=True)
    account_handle = serializers.SerializerMethodField()
    effective_text = serializers.SerializerMethodField()

    class Meta:
        model = AIReplySuggestion
        fields = [
            'id',
            'comment',
            'account',
            'platform',
            'account_handle',
            'author_name',
            'author_username',
            'comment_content',
            'sentiment',
            'post_title',
            'suggested_text',
            'edited_text',
            'effective_text',
            'tone_used',
            'status',
            'error_message',
            'sent_at',
            'created_at',
            'updated_at',
        ]

    def get_account_handle(self, obj):
        if obj.account:
            raw = (obj.account.username or obj.account.display_name or 'channel').lstrip('@')
            return raw if obj.account.platform == 'facebook' else f'@{raw}'
        return ''

    def get_effective_text(self, obj):
        return (obj.edited_text or obj.suggested_text or '').strip()


class CommentSerializer(serializers.ModelSerializer):
    replies = CommentReplySerializer(many=True, read_only=True)
    platform = serializers.CharField(source='social_account.platform', read_only=True)
    account_id = serializers.IntegerField(source='social_account_id', read_only=True)
    account_handle = serializers.SerializerMethodField()
    account_username = serializers.CharField(source='social_account.username', read_only=True)
    post_thumbnail = serializers.SerializerMethodField()
    pending_suggestion = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = [
            'id',
            'organization',
            'social_account',
            'account_id',
            'platform',
            'account_handle',
            'account_username',
            'content_post',
            'platform_comment_id',
            'post_id',
            'post_title',
            'post_thumbnail',
            'author_name',
            'author_username',
            'author_avatar',
            'content',
            'sentiment',
            'status',
            'is_read',
            'is_hidden',
            'external_created_at',
            'created_at',
            'updated_at',
            'replies',
            'pending_suggestion',
        ]

    def get_account_handle(self, obj):
        acc = obj.social_account
        if not acc:
            return ''
        raw = (acc.username or acc.display_name or 'channel').lstrip('@')
        return raw if acc.platform == 'facebook' else f'@{raw}'

    def get_post_thumbnail(self, obj):
        if obj.content_post:
            first_media = obj.content_post.media_items.select_related('media_file').first()
            if first_media and first_media.media_file:
                mf = first_media.media_file
                if mf.thumbnail:
                    return mf.thumbnail.url
                if mf.file:
                    return mf.file.url
                return mf.external_url or ''
        return ''

    def get_pending_suggestion(self, obj):
        pending = obj.ai_suggestions.filter(status='pending').order_by('-updated_at').first()
        if not pending:
            return None
        return {
            'id': pending.id,
            'text': pending.edited_text or pending.suggested_text,
            'tone_used': pending.tone_used,
            'status': pending.status,
        }
