from rest_framework import serializers

from apps.content.serializers import MediaAssetSerializer
from .models import ContentLesson, ContentPipelineItem, TrendTopic, VideoRenderJob, WeeklyPerformanceSnapshot


class TrendTopicSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrendTopic
        fields = '__all__'


class ContentLessonSerializer(serializers.ModelSerializer):
    threshold_met = serializers.SerializerMethodField()

    class Meta:
        model = ContentLesson
        fields = '__all__'

    def get_threshold_met(self, obj):
        return int(obj.evidence_count or 0) >= 3


class ContentPipelineItemSerializer(serializers.ModelSerializer):
    raw_media_detail = MediaAssetSerializer(source='raw_media', read_only=True)
    edited_media_detail = MediaAssetSerializer(source='edited_media', read_only=True)
    linked_post_status = serializers.CharField(source='linked_post.status', read_only=True)
    linked_post_approval_hash = serializers.CharField(source='linked_post.approval_hash', read_only=True)
    linked_post_rejection_reason = serializers.CharField(source='linked_post.rejection_reason', read_only=True)

    class Meta:
        model = ContentPipelineItem
        fields = '__all__'
        read_only_fields = ['organization', 'created_by']


class WeeklyPerformanceSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = WeeklyPerformanceSnapshot
        fields = '__all__'


class VideoRenderJobSerializer(serializers.ModelSerializer):
    output_media_detail = MediaAssetSerializer(source='output_media', read_only=True)

    class Meta:
        model = VideoRenderJob
        fields = '__all__'
        read_only_fields = ['organization', 'created_by', 'status', 'progress_pct', 'step_label', 'error', 'output_media']
