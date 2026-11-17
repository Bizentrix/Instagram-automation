from django.db import models
from django.contrib.auth.models import User
from apps.accounts.models import Organization
from apps.content.models import Post
from apps.social_accounts.models import SocialAccount
from apps.accounts import scoping as _scoping



class CommentReplyScopedManager(_scoping.AccountScopedManager):
    def scope_q(self, scope):
        return _scoping.Q(comment__social_account_id__in=scope.account_ids)


class Comment(models.Model):
    objects = _scoping.SocialAccountFieldManager()
    SENTIMENT_CHOICES = (
        ('positive', 'Positive'),
        ('inquiry', 'Inquiry'),
        ('spam', 'Spam'),
        ('neutral', 'Neutral'),
        ('negative', 'Negative'),
    )
    STATUS_CHOICES = (
        ('unread', 'Unread'),
        ('replied', 'Replied'),
        ('hidden', 'Hidden'),
        ('deleted', 'Deleted'),
        ('ignored', 'Ignored'),
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='comments',
        null=True,
        blank=True,
    )
    social_account = models.ForeignKey(SocialAccount, on_delete=models.CASCADE, related_name='comments')
    content_post = models.ForeignKey(Post, on_delete=models.SET_NULL, null=True, blank=True, related_name='synced_comments')
    platform_comment_id = models.CharField(max_length=255, unique=True)
    post_id = models.CharField(max_length=255, blank=True)
    post_title = models.CharField(max_length=255, blank=True)
    author_name = models.CharField(max_length=255)
    author_username = models.CharField(max_length=255, blank=True, default='')
    author_avatar = models.URLField(blank=True, max_length=500)
    content = models.TextField()
    sentiment = models.CharField(max_length=50, choices=SENTIMENT_CHOICES, default='neutral', db_index=True)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='unread', db_index=True)
    external_created_at = models.DateTimeField(null=True, blank=True)
    is_read = models.BooleanField(default=False)
    is_hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['social_account']),
            models.Index(fields=['status']),
            models.Index(fields=['social_account', 'status']),
            models.Index(fields=['organization', 'status', 'sentiment']),
        ]

    @property
    def account(self):
        return self.social_account

    def save(self, *args, **kwargs):
        if not self.organization_id and self.social_account_id:
            self.organization_id = self.social_account.organization_id
        if self.is_hidden and self.status == 'unread':
            self.status = 'hidden'
        elif self.is_read and self.status == 'unread':
            self.status = 'replied'
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.author_name}: {self.content[:30]}..."


class CommentReply(models.Model):
    objects = CommentReplyScopedManager()
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='comment_replies',
        null=True,
        blank=True,
    )
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name='replies')
    author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    reply_text = models.TextField()
    external_reply_id = models.CharField(max_length=255, blank=True, default='')
    is_ai_generated = models.BooleanField(default=False)
    is_approved = models.BooleanField(default=True)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['organization']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.comment_id:
            self.organization_id = self.comment.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Reply to {self.comment.id}"


class AIReplySuggestion(models.Model):
    objects = _scoping.AccountFieldManager()
    STATUS_CHOICES = (
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('sent', 'Sent'),
        ('failed', 'Failed'),
    )
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='ai_reply_suggestions')
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name='ai_suggestions')
    account = models.ForeignKey(SocialAccount, on_delete=models.CASCADE, related_name='ai_reply_suggestions')
    suggested_text = models.TextField()
    edited_text = models.TextField(blank=True, default='')
    tone_used = models.CharField(max_length=100, default='Brand Voice')
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='pending', db_index=True)
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True, default='')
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
        if not self.organization_id:
            if self.account_id:
                self.organization_id = self.account.organization_id
            elif self.comment_id:
                self.organization_id = self.comment.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"AIReplySuggestion #{self.id} ({self.status})"
