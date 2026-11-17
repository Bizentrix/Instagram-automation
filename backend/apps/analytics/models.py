from django.db import models
from django.utils import timezone
from apps.accounts.models import Organization
from apps.content.models import Post, PostTarget
from apps.social_accounts.models import SocialAccount
from apps.accounts import scoping as _scoping


class PostAnalytics(models.Model):
    objects = _scoping.AccountFieldManager()
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='post_analytics',
        null=True,
        blank=True,
    )
    account = models.ForeignKey(
        SocialAccount,
        on_delete=models.CASCADE,
        related_name='post_analytics',
        null=True,
        blank=True,
    )
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='analytics')
    reach = models.IntegerField(default=0)
    impressions = models.IntegerField(default=0)
    likes = models.IntegerField(default=0)
    comments = models.IntegerField(default=0)
    shares = models.IntegerField(default=0)
    saves = models.IntegerField(default=0)
    video_views = models.IntegerField(default=0)
    completion_rate = models.FloatField(default=0.0)  # percentage
    snapshot_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['organization', 'snapshot_at']),
            models.Index(fields=['account', 'snapshot_at']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.post_id:
            self.organization_id = self.post.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Analytics for {self.post.title} at {self.snapshot_at}"


class AccountAnalytics(models.Model):
    objects = _scoping.SocialAccountFieldManager()
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='account_analytics',
        null=True,
        blank=True,
    )
    social_account = models.ForeignKey(SocialAccount, on_delete=models.CASCADE, related_name='analytics_snapshots')
    followers_count = models.IntegerField(default=0)
    profile_views = models.IntegerField(default=0)
    website_clicks = models.IntegerField(default=0)
    reach_30d = models.IntegerField(default=0)
    engagement_rate = models.FloatField(default=0.0)
    snapshot_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['organization', 'snapshot_at']),
            models.Index(fields=['social_account', 'snapshot_at']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.social_account_id:
            self.organization_id = self.social_account.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.social_account} - {self.snapshot_at}"


class PostInsightSnapshot(models.Model):
    objects = _scoping.AccountFieldManager()
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='post_insight_snapshots')
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='insight_snapshots')
    post_target = models.ForeignKey(
        PostTarget,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='insight_snapshots',
    )
    account = models.ForeignKey(SocialAccount, on_delete=models.CASCADE, related_name='post_insight_snapshots')
    likes = models.IntegerField(default=0)
    comments = models.IntegerField(default=0)
    reach = models.IntegerField(default=0)
    impressions = models.IntegerField(default=0)
    saves = models.IntegerField(default=0)
    shares = models.IntegerField(default=0)
    video_views = models.IntegerField(default=0)
    engagement_rate = models.FloatField(default=0.0)
    completion_rate = models.FloatField(default=0.0)
    snapshot_date = models.DateField(default=timezone.localdate, db_index=True)
    snapshot_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=['account']),
            models.Index(fields=['organization', 'snapshot_date']),
            models.Index(fields=['account', 'snapshot_date']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id:
            if self.account_id:
                self.organization_id = self.account.organization_id
            elif self.post_id:
                self.organization_id = self.post.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"PostInsightSnapshot {self.post.title} ({self.account.username} @ {self.snapshot_date})"


class AccountInsightSnapshot(models.Model):
    objects = _scoping.AccountFieldManager()
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='account_insight_snapshots')
    account = models.ForeignKey(SocialAccount, on_delete=models.CASCADE, related_name='insight_snapshots')
    followers_count = models.IntegerField(default=0)
    followers_delta = models.IntegerField(default=0)
    profile_visits = models.IntegerField(default=0)
    website_clicks = models.IntegerField(default=0)
    reach = models.IntegerField(default=0)
    impressions = models.IntegerField(default=0)
    engagement_rate = models.FloatField(default=0.0)
    demographics = models.JSONField(default=dict, blank=True)
    snapshot_date = models.DateField(default=timezone.localdate, db_index=True)
    snapshot_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=['account']),
            models.Index(fields=['organization', 'snapshot_date']),
            models.Index(fields=['account', 'snapshot_date']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.account_id:
            self.organization_id = self.account.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"AccountInsightSnapshot {self.account.username} @ {self.snapshot_date}"


class AudienceActivity(models.Model):
    objects = _scoping.AccountFieldManager()
    SOURCE_CHOICES = (
        ('meta_online_followers', 'Meta Online Followers'),
        ('historical_posts', 'Historical Post Engagement'),
        ('default', 'Default Heuristic'),
    )
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='audience_activities')
    account = models.ForeignKey(SocialAccount, on_delete=models.CASCADE, related_name='audience_activities')
    weekday = models.PositiveSmallIntegerField()  # 0=Mon .. 6=Sun
    hour = models.PositiveSmallIntegerField()     # 0 .. 23
    score = models.FloatField(default=0.0)
    source = models.CharField(max_length=50, choices=SOURCE_CHOICES, default='historical_posts')
    sample_size = models.IntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('account', 'weekday', 'hour')
        indexes = [
            models.Index(fields=['account']),
            models.Index(fields=['account', 'weekday', 'hour']),
            models.Index(fields=['organization', 'account']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.account_id:
            self.organization_id = self.account.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"AudienceActivity {self.account.username} d{self.weekday} h{self.hour}: {self.score:.2f}"
