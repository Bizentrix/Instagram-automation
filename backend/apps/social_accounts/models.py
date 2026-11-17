from django.db import models
from apps.accounts.models import Organization
from .crypto import decrypt_token, encrypt_token
from apps.accounts import scoping as _scoping


class SocialAccount(models.Model):
    objects = _scoping.SocialAccountScopedManager()
    PLATFORM_CHOICES = (
        ('instagram', 'Instagram'),
        ('facebook', 'Facebook'),
        ('threads', 'Threads'),
        ('linkedin', 'LinkedIn'),
        ('bluesky', 'Bluesky'),
        ('substack', 'Substack'),
        ('youtube', 'YouTube'),
        ('tiktok', 'TikTok'),
        ('mastodon', 'Mastodon'),
    )
    TIER_CHOICES = (
        ('business', 'Business'),
        ('creator', 'Creator'),
        ('personal', 'Personal'),
        ('page', 'Page'),
        ('group', 'Group'),
        ('profile', 'Profile'),
        ('channel', 'Channel'),
    )
    PUBLISHING_MODE_CHOICES = (
        ('automatic', 'Automatic Publishing'),
        ('notification', 'Notification / Reminder'),
    )
    STATUS_CHOICES = (
        ('active', 'Active'),
        ('expiring_soon', 'Expiring Soon'),
        ('expired', 'Expired'),
        ('disconnected', 'Disconnected'),
        ('reminder', 'Reminder Mode'),
    )

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='social_accounts')
    platform = models.CharField(max_length=50, choices=PLATFORM_CHOICES)
    account_id = models.CharField(max_length=255, db_index=True)
    external_id = models.CharField(max_length=255, blank=True, default='', db_index=True)
    username = models.CharField(max_length=255)
    display_name = models.CharField(max_length=255, blank=True)
    profile_picture_url = models.TextField(blank=True)
    followers_count = models.IntegerField(default=0)
    follows_count = models.IntegerField(default=0)
    media_count = models.IntegerField(default=0)
    category = models.CharField(max_length=255, blank=True)
    biography = models.TextField(blank=True)
    linked_page_id = models.CharField(max_length=255, blank=True)
    linked_page_name = models.CharField(max_length=255, blank=True)
    is_verified = models.BooleanField(default=False)
    connection_source = models.CharField(max_length=50, default='meta_oauth')
    account_tier = models.CharField(max_length=50, choices=TIER_CHOICES, default='business')
    publishing_mode = models.CharField(max_length=50, choices=PUBLISHING_MODE_CHOICES, default='automatic')
    timezone = models.CharField(max_length=100, default='UTC')
    access_token = models.TextField(blank=True, default='')  # Fernet encrypted
    token_expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='active', db_index=True)
    is_active = models.BooleanField(default=True)
    last_synced_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('organization', 'platform', 'account_id')
        indexes = [
            models.Index(fields=['organization', 'status']),
            models.Index(fields=['organization', 'platform']),
            models.Index(fields=['status']),
            models.Index(fields=['token_expires_at']),
            models.Index(fields=['external_id']),
        ]

    def set_access_token(self, plain_token: str) -> None:
        self.access_token = encrypt_token(plain_token) if plain_token else ''

    def get_access_token(self) -> str:
        if self.access_token:
            return decrypt_token(self.access_token)
        cred = getattr(self, 'oauth_credential', None)
        if cred and cred.access_token:
            return decrypt_token(cred.access_token)
        return ''

    def save(self, *args, **kwargs):
        if self.external_id and not self.account_id:
            self.account_id = self.external_id
        elif self.account_id and not self.external_id:
            self.external_id = self.account_id

        if self.access_token and not self.access_token.startswith('enc::'):
            self.access_token = encrypt_token(self.access_token)

        # New channels follow the workspace timezone (set from the user's browser) instead of UTC.
        if self._state.adding and (self.timezone or 'UTC') == 'UTC' and self.organization_id:
            org_tz = getattr(self.organization, 'timezone', '') or 'UTC'
            if org_tz != 'UTC':
                self.timezone = org_tz

        if not self.is_active and self.status == 'active':
            self.status = 'disconnected'
        elif self.publishing_mode == 'notification' and self.status == 'active':
            self.status = 'reminder'
        self.is_active = self.status != 'disconnected'
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.display_name or self.username} ({self.platform})"


class OAuthCredential(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='oauth_credentials',
        null=True,
        blank=True,
    )
    social_account = models.OneToOneField(SocialAccount, on_delete=models.CASCADE, related_name='oauth_credential')
    access_token = models.TextField()  # Fernet encrypted
    token_type = models.CharField(max_length=50, default='Bearer')
    expires_at = models.DateTimeField(null=True, blank=True)
    scopes = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['organization']),
            models.Index(fields=['expires_at']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.social_account_id:
            self.organization_id = self.social_account.organization_id
        if self.access_token and not self.access_token.startswith('enc::'):
            self.access_token = encrypt_token(self.access_token)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"OAuthCredential for {self.social_account}"


class MetaOAuthSession(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='meta_oauth_sessions',
        null=True,
        blank=True,
    )
    session_id = models.CharField(max_length=64, unique=True, db_index=True)
    platform = models.CharField(max_length=50, default='instagram')
    mode = models.CharField(max_length=30, default='live')
    user_access_token = models.TextField(blank=True)  # Fernet encrypted
    expires_at = models.DateTimeField(null=True, blank=True)
    answers = models.JSONField(default=dict)
    raw_meta_data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['organization']),
        ]

    def save(self, *args, **kwargs):
        if self.user_access_token and not self.user_access_token.startswith('enc::'):
            self.user_access_token = encrypt_token(self.user_access_token)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"MetaOAuthSession {self.session_id} ({self.platform})"


class ChannelScheduleSlot(models.Model):
    objects = _scoping.SocialAccountFieldManager()
    DAY_CHOICES = (
        (0, 'Monday'),
        (1, 'Tuesday'),
        (2, 'Wednesday'),
        (3, 'Thursday'),
        (4, 'Friday'),
        (5, 'Saturday'),
        (6, 'Sunday'),
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='channel_schedule_slots',
        null=True,
        blank=True,
    )
    social_account = models.ForeignKey(SocialAccount, on_delete=models.CASCADE, related_name='schedule_slots')
    day_of_week = models.IntegerField(choices=DAY_CHOICES)
    time_slot = models.TimeField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('social_account', 'day_of_week', 'time_slot')
        ordering = ['day_of_week', 'time_slot']
        indexes = [
            models.Index(fields=['organization', 'social_account']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.social_account_id:
            self.organization_id = self.social_account.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.social_account} - {self.get_day_of_week_display()} {self.time_slot}"
