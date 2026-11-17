from django.db import models
from django.contrib.auth.models import User
from apps.accounts.models import Organization
from apps.social_accounts.models import SocialAccount
from apps.accounts import scoping as _scoping



class AIConversationScopedManager(_scoping.AccountScopedManager):
    def scope_q(self, scope):
        return _scoping.Q(user_id=scope.user_id)


class AIRecommendation(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='ai_recommendations')
    title = models.CharField(max_length=255)
    description = models.TextField()
    category = models.CharField(max_length=100, default='Content Strategy')
    impact_level = models.CharField(max_length=50, default='High')
    actionable_link = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['organization', 'created_at']),
        ]

    def __str__(self):
        return f"[{self.impact_level}] {self.title}"


class AIConversation(models.Model):
    objects = AIConversationScopedManager()
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='ai_conversations')
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    prompt = models.TextField()
    response = models.TextField()
    model_used = models.CharField(max_length=100, default='gemini-2.5-flash')
    tokens_used = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['organization', 'created_at']),
        ]

    def __str__(self):
        return f"AI Query by {self.user} at {self.created_at}"


class AIInsight(models.Model):
    objects = _scoping.AccountFieldManager()
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='ai_insights')
    account = models.ForeignKey(
        SocialAccount,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='ai_insights',
    )
    date_range_start = models.DateField(db_index=True)
    date_range_end = models.DateField(db_index=True)
    positive_momentum = models.JSONField(default=list, blank=True)
    bottlenecks = models.JSONField(default=list, blank=True)
    recommendations = models.JSONField(default=list, blank=True)
    content_ideas = models.JSONField(default=list, blank=True)
    posts_analyzed = models.IntegerField(default=0)
    model_used = models.CharField(max_length=100, default='gemini-2.5-flash')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['account']),
            models.Index(fields=['organization', 'account', 'date_range_start', 'date_range_end']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.account_id:
            self.organization_id = self.account.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        scope = self.account.username if self.account_id else self.organization.name
        return f"AIInsight {scope} ({self.date_range_start}..{self.date_range_end})"
