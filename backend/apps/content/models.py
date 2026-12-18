from django.db import models
from django.contrib.auth.models import User
from apps.accounts.models import Organization
from apps.social_accounts.models import SocialAccount
from apps.accounts import scoping as _scoping



class PostScopedManager(_scoping.AccountScopedManager):
    """Members see their own posts plus posts aimed only at their accounts."""
    def scope_q(self, scope):
        targets = PostTarget._base_manager
        allowed = targets.filter(account_id__in=scope.account_ids).values('post_id')
        blocked = targets.exclude(account_id__in=scope.account_ids).values('post_id')
        return _scoping.Q(author_id=scope.user_id) | (_scoping.Q(pk__in=allowed) & ~_scoping.Q(pk__in=blocked))


class MediaAssetScopedManager(_scoping.AccountScopedManager):
    def scope_q(self, scope):
        allowed_posts = PostTarget._base_manager.filter(account_id__in=scope.account_ids).values('post_id')
        return _scoping.Q(uploaded_by_id=scope.user_id) | _scoping.Q(postmedia__post_id__in=allowed_posts)


class MediaAsset(models.Model):
    objects = MediaAssetScopedManager()
    TYPE_CHOICES = (
        ('image', 'Image'),
        ('video', 'Video'),
        ('carousel', 'Carousel'),
    )
    STORAGE_CHOICES = (
        ('local', 'Local Filesystem'),
        ('s3', 'AWS S3'),
        ('cloudinary', 'Cloudinary'),
    )
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='media_files')
    file = models.FileField(upload_to='content_library/')
    thumbnail = models.ImageField(upload_to='thumbnails/', blank=True, null=True)
    filename = models.CharField(max_length=255)
    file_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='image')
    mime_type = models.CharField(max_length=120, blank=True, default='')
    file_size = models.BigIntegerField(default=0)  # bytes
    dimensions = models.CharField(max_length=50, blank=True)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    duration = models.CharField(max_length=50, blank=True)
    duration_seconds = models.FloatField(null=True, blank=True)
    frames = models.JSONField(default=list, blank=True)
    storage_backend = models.CharField(max_length=32, choices=STORAGE_CHOICES, default='local')
    external_url = models.URLField(max_length=1000, blank=True, default='')
    source = models.CharField(max_length=32, blank=True, default='upload')
    is_raw = models.BooleanField(default=False)
    tags = models.JSONField(default=list)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['organization', 'file_type']),
            models.Index(fields=['organization', 'created_at']),
        ]

    def __str__(self):
        return self.filename


# Backward-compatible alias for existing views/tests importing MediaFile
MediaFile = MediaAsset


class Post(models.Model):
    objects = PostScopedManager()
    STATUS_CHOICES = (
        ('draft', 'Draft'),
        ('pending_approval', 'Pending Approval'),
        ('rejected', 'Rejected'),
        ('scheduled', 'Scheduled'),
        ('publishing', 'Publishing'),
        ('published', 'Published'),
        ('failed', 'Failed'),
    )
    POST_TYPE_CHOICES = (
        ('feed', 'Feed Post'),
        ('reel', 'Reel'),
        ('story', 'Story'),
    )
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='posts')
    author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    title = models.CharField(max_length=255)
    caption_text = models.TextField()
    post_type = models.CharField(max_length=20, choices=POST_TYPE_CHOICES, default='feed')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', db_index=True)
    approval_hash = models.CharField(max_length=64, blank=True, default='')
    approved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_posts',
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    submitted_for_approval_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True, default='')
    location = models.CharField(max_length=255, blank=True)
    # Posted automatically as the first comment right after the post goes live (e.g. hashtags, a link)
    first_comment = models.TextField(blank=True, default='')
    # Instagram song (Audio API): {id, title, artist, cover, duration_ms}. Posts with a song publish as Reels.
    audio = models.JSONField(default=dict, blank=True)
    # Instagram extras: people tagged on photos [{username, x, y, media_index}], collaborator usernames,
    # and a real location tag (Facebook Page ID of the place). Without location_id the location text goes in the caption.
    user_tags = models.JSONField(default=list, blank=True)
    collaborators = models.JSONField(default=list, blank=True)
    location_id = models.CharField(max_length=64, blank=True, default='')
    tags = models.JSONField(default=list, blank=True)
    ai_score = models.IntegerField(null=True, blank=True)
    scheduled_at = models.DateTimeField(null=True, blank=True, db_index=True)
    timezone = models.CharField(max_length=100, default='UTC')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['scheduled_at']),
            models.Index(fields=['organization', 'status']),
            models.Index(fields=['organization', 'scheduled_at']),
        ]

    def __str__(self):
        return f"{self.title} ({self.status})"


class PostTarget(models.Model):
    objects = _scoping.AccountFieldManager()
    STATUS_CHOICES = (
        ('draft', 'Draft'),
        ('queued', 'Queued'),
        ('publishing', 'Publishing'),
        ('published', 'Published'),
        ('failed', 'Failed'),
        ('reminder_sent', 'Reminder Sent'),
        ('cancelled', 'Cancelled'),
    )
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='post_targets')
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='targets')
    account = models.ForeignKey(SocialAccount, on_delete=models.CASCADE, related_name='post_targets')
    custom_caption = models.TextField(blank=True, default='')
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='draft', db_index=True)
    external_post_id = models.CharField(max_length=255, blank=True, default='')
    container_id = models.CharField(max_length=255, blank=True, default='')
    permalink = models.URLField(max_length=500, blank=True, default='')
    error_message = models.TextField(blank=True, default='')
    idempotency_key = models.CharField(max_length=128, blank=True, default='', db_index=True)
    scheduled_at = models.DateTimeField(null=True, blank=True, db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('post', 'account')
        indexes = [
            models.Index(fields=['account']),
            models.Index(fields=['status']),
            models.Index(fields=['scheduled_at']),
            models.Index(fields=['account', 'status', 'scheduled_at']),
            models.Index(fields=['organization', 'status']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id:
            if self.post_id:
                self.organization_id = self.post.organization_id
            elif self.account_id:
                self.organization_id = self.account.organization_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.post.title} -> {self.account.username} ({self.status})"


class PostMedia(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='post_media',
        null=True,
        blank=True,
    )
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='media_items')
    media_file = models.ForeignKey(MediaAsset, on_delete=models.CASCADE)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order']
        indexes = [
            models.Index(fields=['organization']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.post_id:
            self.organization_id = self.post.organization_id
        super().save(*args, **kwargs)


class Caption(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='captions',
        null=True,
        blank=True,
    )
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='captions', null=True, blank=True)
    tone = models.CharField(max_length=100, default='Viral Hook')
    content = models.TextField()
    is_ai_generated = models.BooleanField(default=False)
    viral_score = models.IntegerField(default=85)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['organization']),
        ]

    def save(self, *args, **kwargs):
        if not self.organization_id and self.post_id:
            self.organization_id = self.post.organization_id
        super().save(*args, **kwargs)


class Hashtag(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='hashtags',
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=100)
    posts = models.ManyToManyField(Post, related_name='hashtags', blank=True)

    class Meta:
        unique_together = ('organization', 'name')
        indexes = [
            models.Index(fields=['organization']),
        ]

    def __str__(self):
        return f"#{self.name}"


class GooglePhotosConnection(models.Model):
    """Per-user / workspace OAuth connection to the Google Photos Picker API."""
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='google_photos_connections',
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='google_photos_connections',
    )
    google_email = models.EmailField(blank=True, default='')
    access_token = models.TextField(blank=True, default='')
    refresh_token = models.TextField(blank=True, default='')
    token_expires_at = models.DateTimeField(null=True, blank=True)
    scopes = models.TextField(blank=True, default='')
    status = models.CharField(max_length=32, default='connected')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('organization', 'user')
        indexes = [
            models.Index(fields=['organization', 'status']),
        ]

    def set_tokens(self, access_token: str = '', refresh_token: str = ''):
        from apps.social_accounts.crypto import encrypt_token
        if access_token is not None and access_token != '':
            self.access_token = encrypt_token(access_token)
        if refresh_token is not None and refresh_token != '':
            self.refresh_token = encrypt_token(refresh_token)

    def get_access_token(self) -> str:
        from apps.social_accounts.crypto import decrypt_token
        return decrypt_token(self.access_token) if self.access_token else ''

    def get_refresh_token(self) -> str:
        from apps.social_accounts.crypto import decrypt_token
        return decrypt_token(self.refresh_token) if self.refresh_token else ''

    def save(self, *args, **kwargs):
        from apps.social_accounts.crypto import encrypt_token
        if self.access_token and not self.access_token.startswith('enc::'):
            self.access_token = encrypt_token(self.access_token)
        if self.refresh_token and not self.refresh_token.startswith('enc::'):
            self.refresh_token = encrypt_token(self.refresh_token)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"GooglePhotos({self.google_email or self.user_id})"
