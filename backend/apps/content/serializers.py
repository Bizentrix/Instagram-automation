from rest_framework import serializers
from .models import MediaAsset, Post, PostMedia, PostTarget, Caption, Hashtag


class MediaAssetSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()
    thumbnail_url = serializers.SerializerMethodField()
    frame_urls = serializers.SerializerMethodField()

    class Meta:
        model = MediaAsset
        fields = [
            'id',
            'organization',
            'file',
            'file_url',
            'thumbnail',
            'thumbnail_url',
            'frames',
            'frame_urls',
            'filename',
            'file_type',
            'mime_type',
            'file_size',
            'dimensions',
            'width',
            'height',
            'duration',
            'duration_seconds',
            'storage_backend',
            'external_url',
            'tags',
            'uploaded_by',
            'created_at',
        ]
        read_only_fields = ['organization', 'uploaded_by']

    def get_file_url(self, obj):
        if obj.external_url:
            return obj.external_url
        return obj.file.url if obj.file else ''

    def get_thumbnail_url(self, obj):
        if obj.thumbnail:
            return obj.thumbnail.url
        if obj.file_type == 'image' and obj.file:
            return obj.file.url
        return ''

    def get_frame_urls(self, obj):
        return obj.frames or []


# Backward-compatible alias
MediaFileSerializer = MediaAssetSerializer


class PostMediaSerializer(serializers.ModelSerializer):
    media_file = MediaAssetSerializer(read_only=True)

    class Meta:
        model = PostMedia
        fields = ('id', 'media_file', 'order')


class PostTargetSerializer(serializers.ModelSerializer):
    account_username = serializers.CharField(source='account.username', read_only=True)
    account_platform = serializers.CharField(source='account.platform', read_only=True)
    account_display_name = serializers.CharField(source='account.display_name', read_only=True)
    account_avatar = serializers.CharField(source='account.profile_picture_url', read_only=True)

    class Meta:
        model = PostTarget
        fields = '__all__'


class PostSerializer(serializers.ModelSerializer):
    media_items = PostMediaSerializer(many=True, read_only=True)
    targets = PostTargetSerializer(many=True, read_only=True)

    class Meta:
        model = Post
        fields = '__all__'
