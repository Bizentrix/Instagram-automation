from django.db import models
from apps.accounts.models import Organization
from apps.comments.models import Comment
from apps.social_accounts.models import SocialAccount


class AutomationRule(models.Model):
    STATUS_CHOICES = (
        ('active', 'Active'),
        ('paused', 'Paused'),
    )
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='automation_rules')
    account = models.ForeignKey(
        SocialAccount,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='automation_rules',
    )
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=100, default='Growth & Leads')
    trigger_type = models.CharField(max_length=100, default='keyword_match')
    trigger_keyword = models.CharField(max_length=255)
    keywords = models.JSONField(default=list, blank=True)
    action_type = models.CharField(max_length=100, default='auto_reply_dm')
    action_payload = models.TextField()
    auto_reply_enabled = models.BooleanField(default=False)
    rate_limit_per_hour = models.PositiveIntegerField(default=20)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active', db_index=True)
    is_active = models.BooleanField(default=True)
    execution_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['account']),
            models.Index(fields=['status']),
            models.Index(fields=['organization', 'status']),
            models.Index(fields=['account', 'status']),
        ]

    def save(self, *args, **kwargs):
        if not self.keywords and self.trigger_keyword:
            self.keywords = [k.strip() for k in self.trigger_keyword.split(',') if k.strip()]
        if not self.is_active and self.status == 'active':
            self.status = 'paused'
        elif self.is_active and self.status == 'paused':
            self.is_active = False
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({'Active' if self.is_active else 'Paused'})"


class AutomationLog(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='automation_logs',
        null=True,
        blank=True,
    )
    automation_rule = models.ForeignKey(AutomationRule, on_delete=models.CASCADE, related_name='logs')
    account = models.ForeignKey(
        SocialAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='automation_logs',
    )
    comment = models.ForeignKey(Comment, on_delete=models.SET_NULL, null=True, blank=True)
    action_taken = models.CharField(max_length=255)
    status = models.CharField(max_length=50, default='success', db_index=True)
    details = models.TextField(blank=True, default='')
    executed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['account']),
            models.Index(fields=['status']),
            models.Index(fields=['organization', 'status', 'executed_at']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.automation_rule_id:
            self.organization_id = self.automation_rule.organization_id
        if not self.account_id:
            if self.comment_id and self.comment.social_account_id:
                self.account_id = self.comment.social_account_id
            elif self.automation_rule_id and self.automation_rule.account_id:
                self.account_id = self.automation_rule.account_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.automation_rule.name} - {self.status} at {self.executed_at}"
