from django.db import models
from django.contrib.auth.models import User
from apps.accounts.models import Organization
from apps.social_accounts.models import SocialAccount
from apps.accounts import scoping as _scoping



class NotificationScopedManager(_scoping.AccountScopedManager):
    def scope_q(self, scope):
        return _scoping.Q(user_id=scope.user_id) & (
            _scoping.Q(account__isnull=True) | _scoping.Q(account_id__in=scope.account_ids)
        )


class Notification(models.Model):
    objects = NotificationScopedManager()
    TYPE_CHOICES = (
        ('success', 'Success'),
        ('warning', 'Warning'),
        ('error', 'Error'),
        ('ai', 'AI Insight'),
        ('milestone', 'Milestone'),
    )
    STATUS_CHOICES = (
        ('unread', 'Unread'),
        ('read', 'Read'),
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='notifications',
        null=True,
        blank=True,
    )
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    account = models.ForeignKey(
        SocialAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifications',
    )
    title = models.CharField(max_length=255)
    description = models.TextField()
    notification_type = models.CharField(max_length=50, choices=TYPE_CHOICES, default='success')
    category = models.CharField(max_length=50, default='publishing')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='unread', db_index=True)
    action_link = models.CharField(max_length=255, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['account']),
            models.Index(fields=['status']),
            models.Index(fields=['organization', 'status', 'created_at']),
            models.Index(fields=['user', 'is_read']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id:
            if self.account_id:
                self.organization_id = self.account.organization_id
            elif self.user_id:
                membership = self.user.memberships.first()
                if membership:
                    self.organization_id = membership.organization_id
        if self.is_read:
            self.status = 'read'
        elif self.status == 'read':
            self.is_read = True
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title} ({self.notification_type})"
