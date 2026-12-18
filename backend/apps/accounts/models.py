from django.db import models
from django.contrib.auth.models import User


class Organization(models.Model):
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    plan = models.CharField(max_length=50, default='Enterprise Growth')
    brand_voice = models.TextField(blank=True, default='')
    weekly_posting_goal = models.PositiveIntegerField(default=3)
    timezone = models.CharField(max_length=64, default='UTC')
    publishing_paused = models.BooleanField(default=False)
    require_post_approval = models.BooleanField(default=False)
    max_posts_per_day = models.PositiveIntegerField(default=2)
    quiet_hours_start = models.PositiveSmallIntegerField(default=23)
    quiet_hours_end = models.PositiveSmallIntegerField(default=7)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['slug']),
        ]

    def __str__(self):
        return self.name


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    organization = models.ForeignKey(
        Organization,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='user_profiles',
    )
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)
    avatar_url = models.URLField(max_length=500, blank=True, default='')
    role = models.CharField(max_length=100, default='Marketing Lead')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['organization']),
        ]

    def __str__(self):
        return f"{self.user.username} Profile"


class TeamMember(models.Model):
    ROLE_CHOICES = (
        ('owner', 'Owner'),
        ('editor', 'Editor'),
        ('analyst', 'Analyst'),
    )
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='memberships')
    role = models.CharField(max_length=50, choices=ROLE_CHOICES, default='editor')
    # Members (non-owners) can only see and post to these accounts.
    assigned_accounts = models.ManyToManyField(
        'social_accounts.SocialAccount', blank=True, related_name='assigned_members'
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('organization', 'user')
        indexes = [
            models.Index(fields=['organization', 'role']),
        ]

    def __str__(self):
        return f"{self.user.username} - {self.organization.name} ({self.role})"


class BrandVoiceSettings(models.Model):
    organization = models.OneToOneField(
        Organization,
        on_delete=models.CASCADE,
        related_name='brand_voice_settings',
    )
    brand_prompt = models.TextField(blank=True, default='')
    tone = models.CharField(max_length=100, default='Professional & Approachable')
    target_audience = models.CharField(max_length=255, blank=True, default='')
    cta_style = models.CharField(max_length=150, blank=True, default='')
    emoji_usage = models.CharField(max_length=50, default='moderate')
    banned_words = models.JSONField(default=list, blank=True)
    default_hashtags = models.JSONField(default=list, blank=True)
    sample_scripts = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['organization']),
        ]

    def save(self, *args, **kwargs):
        if not self.brand_prompt and self.organization_id and self.organization.brand_voice:
            self.brand_prompt = self.organization.brand_voice
        super().save(*args, **kwargs)

    def __str__(self):
        return f"BrandVoiceSettings ({self.organization.name})"
