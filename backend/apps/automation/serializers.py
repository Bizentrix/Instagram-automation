import re
from rest_framework import serializers
from .models import AutomationLog, AutomationRule


class AutomationLogSerializer(serializers.ModelSerializer):
    rule_name = serializers.CharField(source='automation_rule.name', read_only=True)
    account_handle = serializers.SerializerMethodField()
    account_platform = serializers.CharField(source='account.platform', read_only=True)
    comment_author = serializers.SerializerMethodField()
    comment_excerpt = serializers.SerializerMethodField()

    class Meta:
        model = AutomationLog
        fields = [
            'id',
            'organization',
            'automation_rule',
            'rule_name',
            'account',
            'account_handle',
            'account_platform',
            'comment',
            'comment_author',
            'comment_excerpt',
            'action_taken',
            'status',
            'details',
            'executed_at',
        ]
        read_only_fields = fields

    def get_account_handle(self, obj):
        if obj.account:
            raw = (obj.account.username or obj.account.display_name or 'channel').lstrip('@')
            return f'@{raw}'
        return ''

    def get_comment_author(self, obj):
        if obj.comment:
            raw = (obj.comment.author_username or obj.comment.author_name or '').lstrip('@')
            return f'@{raw}' if raw else obj.comment.author_name
        return ''

    def get_comment_excerpt(self, obj):
        if obj.comment and obj.comment.content:
            return obj.comment.content[:90]
        return ''


class AutomationRuleSerializer(serializers.ModelSerializer):
    logs = serializers.SerializerMethodField()
    account_handle = serializers.SerializerMethodField()
    account_platform = serializers.CharField(source='account.platform', read_only=True)

    class Meta:
        model = AutomationRule
        fields = [
            'id',
            'organization',
            'account',
            'account_handle',
            'account_platform',
            'name',
            'category',
            'trigger_type',
            'trigger_keyword',
            'keywords',
            'action_type',
            'action_payload',
            'auto_reply_enabled',
            'rate_limit_per_hour',
            'status',
            'is_active',
            'execution_count',
            'created_at',
            'updated_at',
            'logs',
        ]
        read_only_fields = ['id', 'organization', 'execution_count', 'created_at', 'updated_at', 'logs']

    def get_logs(self, obj):
        recent = obj.logs.select_related('account', 'comment', 'automation_rule').order_by('-executed_at')[:5]
        return AutomationLogSerializer(recent, many=True).data

    def get_account_handle(self, obj):
        if obj.account:
            raw = (obj.account.username or obj.account.display_name or 'channel').lstrip('@')
            return f'@{raw}'
        return 'All Connected Channels'

    def validate_rate_limit_per_hour(self, value):
        if value is None:
            return 20
        val = int(value)
        if val < 1 or val > 500:
            raise serializers.ValidationError('Rate limit per hour must be between 1 and 500.')
        return val

    def validate(self, attrs):
        # is_active and status describe the same switch; keep them in step so a paused
        # rule can be re-activated by PATCHing either field.
        if 'is_active' in attrs and 'status' not in attrs:
            attrs['status'] = 'active' if attrs['is_active'] else 'paused'
        elif 'status' in attrs and 'is_active' not in attrs:
            attrs['is_active'] = attrs['status'] == 'active'
        trig = attrs.get('trigger_keyword')
        kws = attrs.get('keywords')
        if kws and not trig:
            attrs['trigger_keyword'] = ', '.join(str(k).strip() for k in kws if str(k).strip())
        elif trig and not kws:
            attrs['keywords'] = [
                tok.strip().strip('"\' ')
                for tok in re.split(r'[,\n]+', str(trig))
                if tok.strip().strip('"\' ')
            ]
        return attrs
