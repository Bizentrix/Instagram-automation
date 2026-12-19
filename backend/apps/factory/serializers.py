from rest_framework import serializers

from apps.content.serializers import MediaAssetSerializer
from .models import (
    ContentLesson,
    ContentPipelineItem,
    TrendTopic,
    VideoRenderJob,
    VideoSeries,
    WeeklyPerformanceSnapshot,
)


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


class VideoSeriesSerializer(serializers.ModelSerializer):
    episodes_summary = serializers.SerializerMethodField()
    episodes_count = serializers.SerializerMethodField()

    class Meta:
        model = VideoSeries
        fields = [
            'id',
            'organization',
            'created_by',
            'title',
            'premise',
            'style',
            'character_sheet',
            'last_cliffhanger',
            'episodes_count',
            'episodes_summary',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['organization', 'created_by', 'created_at', 'updated_at']

    def get_episodes_count(self, obj):
        return obj.episodes.count()

    def get_episodes_summary(self, obj):
        eps = obj.episodes.order_by('episode_number', 'id')[:20]
        return [
            {
                'id': ep.id,
                'episode_number': ep.episode_number or (idx + 1),
                'topic_prompt': ep.topic_prompt,
                'status': ep.status,
                'episode_recap': ep.episode_recap,
                'cliffhanger_hook': ep.cliffhanger_hook,
            }
            for idx, ep in enumerate(eps)
        ]


class VideoRenderJobSerializer(serializers.ModelSerializer):
    output_media_detail = MediaAssetSerializer(source='output_media', read_only=True)
    series_title = serializers.CharField(source='series.title', read_only=True, default='')

    class Meta:
        model = VideoRenderJob
        fields = '__all__'
        read_only_fields = [
            'organization',
            'created_by',
            'status',
            'progress_pct',
            'step_label',
            'error',
            'output_media',
        ]
