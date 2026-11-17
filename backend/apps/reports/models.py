from django.db import models
from django.contrib.auth.models import User
from apps.accounts.models import Organization
from apps.social_accounts.models import SocialAccount
from apps.accounts import scoping as _scoping



class ReportScopedManager(_scoping.AccountScopedManager):
    def scope_q(self, scope):
        return _scoping.m2m_all_allowed_q(Report, 'accounts', scope, owner_field='generated_by')


class Report(models.Model):
    objects = ReportScopedManager()
    FORMAT_CHOICES = (
        ('pdf', 'PDF Document'),
        ('xlsx', 'Excel Spreadsheet'),
    )
    STATUS_CHOICES = (
        ('queued', 'Queued'),
        ('processing', 'Processing'),
        ('ready', 'Ready'),
        ('failed', 'Failed'),
    )
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='reports')
    generated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    accounts = models.ManyToManyField(SocialAccount, blank=True, related_name='reports')
    title = models.CharField(max_length=255)
    report_type = models.CharField(max_length=100, default='Executive Summary')
    date_range_start = models.DateField()
    date_range_end = models.DateField()
    metrics = models.JSONField(default=list, blank=True)
    format = models.CharField(max_length=20, choices=FORMAT_CHOICES, default='pdf')
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='ready', db_index=True)
    celery_task_id = models.CharField(max_length=255, blank=True, default='')
    error_message = models.TextField(blank=True, default='')
    file = models.FileField(upload_to='reports/', blank=True, null=True)
    file_size = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['organization', 'status', 'created_at']),
        ]

    def __str__(self):
        return f"{self.title} ({self.format})"
