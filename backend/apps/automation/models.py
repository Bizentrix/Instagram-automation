from django.db import models
from apps.accounts.models import Organization
from apps.comments.models import Comment
from apps.social_accounts.models import SocialAccount
from apps.accounts import scoping as _scoping


class AutomationRule(models.Model):
    objects = _scoping.AccountFieldManager()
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
    # Comment-to-DM flow builder ("dm_flow" action): steps + messages, see dm_flow.default_flow()
    flow = models.JSONField(default=dict, blank=True)
    # Empty list = any post; otherwise only comments on these external post/media ids trigger
    post_ids = models.JSONField(default=list, blank=True)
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
    objects = _scoping.AccountFieldManager()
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


class DMFlowRun(models.Model):
    objects = _scoping.AccountFieldManager()
    """One person moving through a Comment-to-DM flow (comment -> DM -> button tap -> link)."""
    STAGES = (
        ('commented', 'Commented'),
        ('dm_sent', 'DM sent'),
        ('clicked', 'Tapped button'),
        ('follow_gate', 'Asked to follow'),
        ('link_sent', 'Link sent'),
        ('link_opened', 'Opened link'),
        ('failed', 'Failed'),
    )
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='dm_flow_runs')
    rule = models.ForeignKey(AutomationRule, on_delete=models.CASCADE, related_name='dm_runs')
    account = models.ForeignKey(SocialAccount, on_delete=models.CASCADE, related_name='dm_flow_runs')
    comment = models.ForeignKey(Comment, on_delete=models.SET_NULL, null=True, blank=True, related_name='dm_flow_runs')
    commenter_id = models.CharField(max_length=255, blank=True, default='')
    commenter_username = models.CharField(max_length=255, blank=True, default='')
    recipient_id = models.CharField(max_length=255, blank=True, default='')  # IGSID / PSID once they reply
    post_id = models.CharField(max_length=255, blank=True, default='')
    comment_text = models.TextField(blank=True, default='')
    stage = models.CharField(max_length=20, choices=STAGES, default='commented', db_index=True)
    public_reply_text = models.TextField(blank=True, default='')
    token = models.CharField(max_length=32, unique=True)
    error = models.TextField(blank=True, default='')
    is_test = models.BooleanField(default=False)
    dm_sent_at = models.DateTimeField(null=True, blank=True)
    clicked_at = models.DateTimeField(null=True, blank=True)
    link_sent_at = models.DateTimeField(null=True, blank=True)
    file_sent_at = models.DateTimeField(null=True, blank=True)  # 'Send me the file' delivered once
    link_opened_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['rule', 'stage']),
            models.Index(fields=['account', 'commenter_id']),
        ]

    def __str__(self):
        return f"{self.rule.name} -> {self.commenter_username or self.commenter_id} ({self.stage})"
