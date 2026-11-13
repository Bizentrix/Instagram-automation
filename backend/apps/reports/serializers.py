from rest_framework import serializers
from .models import Report
from apps.social_accounts.models import SocialAccount


class ReportAccountSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = SocialAccount
        fields = ['id', 'platform', 'username', 'display_name', 'status', 'followers_count']


class ReportSerializer(serializers.ModelSerializer):
    generated_by_name = serializers.ReadOnlyField(source='generated_by.username')
    organization_name = serializers.ReadOnlyField(source='organization.name')
    file_url = serializers.SerializerMethodField()
    accounts_info = ReportAccountSummarySerializer(source='accounts', many=True, read_only=True)
    accounts = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=SocialAccount.objects.all(),
        required=False
    )

    class Meta:
        model = Report
        fields = [
            'id',
            'organization',
            'organization_name',
            'generated_by',
            'generated_by_name',
            'accounts',
            'accounts_info',
            'title',
            'report_type',
            'date_range_start',
            'date_range_end',
            'metrics',
            'format',
            'status',
            'celery_task_id',
            'error_message',
            'file',
            'file_url',
            'file_size',
            'created_at',
            'completed_at',
        ]
        read_only_fields = [
            'id',
            'organization',
            'generated_by',
            'status',
            'celery_task_id',
            'error_message',
            'file',
            'file_url',
            'file_size',
            'created_at',
            'completed_at',
        ]

    def get_file_url(self, obj):
        if obj.file:
            return obj.file.url
        return ''
