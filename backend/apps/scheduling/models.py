import uuid
from django.db import models
from apps.accounts.models import Organization
from apps.content.models import Post, PostTarget
from apps.social_accounts.models import SocialAccount
from apps.accounts import scoping as _scoping



class ScheduledPostScopedManager(_scoping.AccountScopedManager):
    def scope_q(self, scope):
        return _scoping.m2m_all_allowed_q(ScheduledPost, 'social_accounts', scope)


class ScheduledPost(models.Model):
    objects = ScheduledPostScopedManager()
    STATUS_CHOICES = (
        ('queued', 'Queued'),
        ('publishing', 'Publishing'),
        ('completed', 'Completed'),
        ('reminder_sent', 'Reminder Sent'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
    )
    PUBLISHING_MODE_CHOICES = (
        ('automatic', 'Automatic Publishing'),
        ('notification', 'Notification / Reminder'),
    )
    DISPATCH_TYPE_CHOICES = (
        ('queue', 'Add to Queue'),
        ('next', 'Share Next'),
        ('custom', 'Schedule Custom Time'),
        ('now', 'Share Now'),
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='scheduled_posts',
        null=True,
        blank=True,
    )
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='schedules')
    social_accounts = models.ManyToManyField(SocialAccount, related_name='scheduled_dispatches')
    scheduled_time = models.DateTimeField(db_index=True)
    timezone = models.CharField(max_length=100, default='UTC')
    celery_task_id = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='queued', db_index=True)
    publishing_mode = models.CharField(max_length=50, choices=PUBLISHING_MODE_CHOICES, default='automatic')
    dispatch_type = models.CharField(max_length=30, choices=DISPATCH_TYPE_CHOICES, default='queue')
    per_channel_captions = models.JSONField(default=dict, blank=True)
    retry_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['scheduled_time']),
            models.Index(fields=['organization', 'status', 'scheduled_time']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.post_id:
            self.organization_id = self.post.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Schedule for {self.post.title} at {self.scheduled_time} ({self.status})"


class ScheduledJob(models.Model):
    objects = _scoping.AccountFieldManager()
    STATUS_CHOICES = (
        ('queued', 'Queued'),
        ('running', 'Running'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
        ('reminder_sent', 'Reminder Sent'),
    )
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='scheduled_jobs')
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='scheduled_jobs')
    account = models.ForeignKey(
        SocialAccount,
        on_delete=models.CASCADE,
        related_name='scheduled_jobs',
        null=True,
        blank=True,
    )
    post_target = models.ForeignKey(
        PostTarget,
        on_delete=models.CASCADE,
        related_name='scheduled_jobs',
        null=True,
        blank=True,
    )
    scheduled_post = models.ForeignKey(
        ScheduledPost,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='jobs',
    )
    scheduled_at = models.DateTimeField(db_index=True)
    timezone = models.CharField(max_length=100, default='UTC')
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='queued', db_index=True)
    idempotency_key = models.CharField(max_length=128, unique=True)
    celery_task_id = models.CharField(max_length=255, blank=True, default='')
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=3)
    next_retry_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default='')
    executed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['account']),
            models.Index(fields=['status']),
            models.Index(fields=['scheduled_at']),
            models.Index(fields=['account', 'status', 'scheduled_at']),
            models.Index(fields=['status', 'scheduled_at']),
            models.Index(fields=['organization', 'status', 'scheduled_at']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id:
            if self.post_id:
                self.organization_id = self.post.organization_id
            elif self.account_id:
                self.organization_id = self.account.organization_id
            elif self.scheduled_post_id:
                self.organization_id = self.scheduled_post.organization_id
        if not self.idempotency_key:
            self.idempotency_key = f"job-{uuid.uuid4().hex}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"ScheduledJob #{self.id} ({self.status} @ {self.scheduled_at})"


class PublishingHistory(models.Model):
    objects = _scoping.SocialAccountFieldManager()
    STATUS_CHOICES = (
        ('success', 'Success'),
        ('failed', 'Failed'),
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='publishing_history',
        null=True,
        blank=True,
    )
    scheduled_post = models.ForeignKey(ScheduledPost, on_delete=models.CASCADE, related_name='history')
    social_account = models.ForeignKey(SocialAccount, on_delete=models.CASCADE)
    platform_post_id = models.CharField(max_length=255, blank=True)
    published_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='success', db_index=True)
    error_message = models.TextField(blank=True)

    class Meta:
        indexes = [
            models.Index(fields=['social_account', 'status']),
            models.Index(fields=['organization', 'published_at']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id:
            if self.social_account_id:
                self.organization_id = self.social_account.organization_id
            elif self.scheduled_post_id:
                self.organization_id = self.scheduled_post.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Dispatch {self.social_account} - {self.status}"
