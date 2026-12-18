from django.contrib.auth.models import User
from django.db import models

from apps.accounts.models import Organization


class BrandKit(models.Model):
    """Logo, name and colours stamped on every AI Image post (one per workspace)."""

    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name='brand_kit')
    brand_name = models.CharField(max_length=40, default='BYTES NEWS')
    logo = models.ImageField(upload_to='brand/', blank=True, null=True)
    handle = models.CharField(max_length=60, blank=True, default='')
    website = models.CharField(max_length=120, blank=True, default='')
    accent_color = models.CharField(max_length=9, default='#FF5A1F')
    color2 = models.CharField(max_length=9, default='#8BC34A')
    color3 = models.CharField(max_length=9, default='#4F7DF3')
    follow_title = models.CharField(max_length=24, default='FOLLOW US')
    follow_sub_1 = models.CharField(max_length=24, default='FOR MORE')
    follow_sub_2 = models.CharField(max_length=24, default='UPDATES')
    hashtags = models.JSONField(default=list, blank=True)
    feeds = models.JSONField(default=list, blank=True)
    default_size = models.CharField(max_length=4, default='4:5')
    watermark = models.CharField(max_length=60, blank=True, default='')
    tag_style = models.CharField(max_length=8, default='line')
    auto_colors = models.BooleanField(default=True)

    # Auto-post (like the original news bot): make a news carousel every N hours and post it
    autopilot_enabled = models.BooleanField(default=False)
    autopilot_every_hours = models.PositiveIntegerField(default=4)
    autopilot_mode = models.CharField(max_length=10, default='carousel')
    autopilot_account_ids = models.JSONField(default=list, blank=True)
    autopilot_user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    autopilot_require_approval = models.BooleanField(default=False)
    autopilot_last_run = models.DateTimeField(null=True, blank=True)
    autopilot_last_status = models.CharField(max_length=300, blank=True, default='')

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'BrandKit({self.organization_id}: {self.brand_name})'


class GeneratedSet(models.Model):
    """One generated post (single image or carousel) and the text used for each slide."""

    MODE_CHOICES = (('single', 'Single image'), ('carousel', 'Carousel'))
    SOURCE_CHOICES = (('news', 'Tech news'), ('link', 'Link'), ('topic', 'Own topic'))

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='ai_image_sets')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    mode = models.CharField(max_length=10, choices=MODE_CHOICES, default='carousel')
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default='news')
    size = models.CharField(max_length=4, default='4:5')
    title = models.CharField(max_length=255, blank=True, default='')
    source_name = models.CharField(max_length=60, blank=True, default='')
    link = models.URLField(max_length=1000, blank=True, default='')
    guid = models.CharField(max_length=1000, blank=True, default='', db_index=True)
    caption = models.TextField(blank=True, default='')
    slides = models.JSONField(default=list, blank=True)
    media_ids = models.JSONField(default=list, blank=True)
    post_id = models.IntegerField(null=True, blank=True)
    auto = models.BooleanField(default=False)
    status = models.CharField(max_length=10, default='ready')   # working | ready | failed
    error = models.CharField(max_length=500, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['organization', 'created_at'])]

    def __str__(self):
        return f'GeneratedSet({self.pk}: {self.title[:40]})'
