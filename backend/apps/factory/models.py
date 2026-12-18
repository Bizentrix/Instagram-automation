from django.contrib.auth.models import User
from django.db import models

from apps.accounts.models import Organization
from apps.content.models import MediaAsset, Post
from apps.social_accounts.models import SocialAccount


class TrendTopic(models.Model):
    """Room 1: Scored trend candidates with mandatory verified source links."""
    STATUS_CHOICES = (
        ('new', 'New'),
        ('promoted', 'Promoted to Pipeline'),
        ('dismissed', 'Dismissed'),
    )
    CATEGORY_CHOICES = (
        ('tech', 'Tech'),
        ('ai', 'AI'),
        ('business', 'Business'),
        ('india', 'India News'),
        ('custom', 'Custom Niche'),
    )

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='trend_topics')
    title = models.CharField(max_length=300)
    summary = models.TextField(blank=True, default='')
    source_url = models.URLField(max_length=1000)
    source_name = models.CharField(max_length=120, blank=True, default='')
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default='tech')
    score = models.PositiveSmallIntegerField(default=0, db_index=True)
    score_breakdown = models.JSONField(default=dict, blank=True)
    story_count = models.PositiveIntegerField(default=1)
    site_count = models.PositiveIntegerField(default=1)
    tech_points = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='new', db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-score', '-created_at']
        indexes = [
            models.Index(fields=['organization', 'status', '-score']),
            models.Index(fields=['organization', '-created_at']),
        ]

    def __str__(self):
        return f"[{self.score}] {self.title[:50]}"


class ContentPipelineItem(models.Model):
    """Kanban Sheet tracking a single piece of content through Rooms 1-7."""
    STATUS_CHOICES = (
        ('idea', '1. Idea'),
        ('script', '2. Script'),
        ('footage', '3. Raw Footage'),
        ('edited', '4. Edited & Sound'),
        ('qc_ready', '5. QC Ready'),
        ('pending_approval', '6. Waiting OK'),
        ('approved', '7. Approved (Locked)'),
        ('scheduled', '8. Scheduled'),
        ('posted', '9. Posted'),
        ('learned', '10. Learned'),
    )
    FORMAT_CHOICES = (
        ('reel', 'Instagram Reel'),
        ('feed', 'Feed Post'),
        ('carousel', 'Carousel'),
    )
    EDIT_STATUS_CHOICES = (
        ('idle', 'Not Edited'),
        ('queued', 'Queued'),
        ('processing', 'Editing...'),
        ('completed', 'Edited Draft Ready'),
        ('failed', 'Edit Failed'),
    )
    QC_STATUS_CHOICES = (
        ('pending', 'Not Checked'),
        ('passed', 'QC Passed'),
        ('warnings', 'Warnings'),
        ('failed', 'QC Failed'),
    )

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='pipeline_items')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    topic = models.ForeignKey(TrendTopic, on_delete=models.SET_NULL, null=True, blank=True, related_name='pipeline_items')
    title = models.CharField(max_length=255)
    source_url = models.URLField(max_length=1000, blank=True, default='')
    target_format = models.CharField(max_length=20, choices=FORMAT_CHOICES, default='reel')
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='idea', db_index=True)

    # Room 1b: Script Writer output
    hooks = models.JSONField(default=list, blank=True)
    selected_hook_index = models.PositiveSmallIntegerField(default=0)
    body_script = models.TextField(blank=True, default='')
    visual_cues = models.JSONField(default=list, blank=True)
    caption = models.TextField(blank=True, default='')
    fact_checks = models.JSONField(default=list, blank=True)
    lessons_applied = models.JSONField(default=list, blank=True)

    # Rooms 2-4: Raw Footage (Google Photos / Upload) + Edit Bay + Sound Booth
    raw_media = models.ForeignKey(
        MediaAsset, on_delete=models.SET_NULL, null=True, blank=True, related_name='raw_pipeline_items'
    )
    edited_media = models.ForeignKey(
        MediaAsset, on_delete=models.SET_NULL, null=True, blank=True, related_name='edited_pipeline_items'
    )
    background_audio_path = models.CharField(max_length=500, blank=True, default='')
    edit_options = models.JSONField(default=dict, blank=True)
    edit_job_status = models.CharField(max_length=20, choices=EDIT_STATUS_CHOICES, default='idle')
    edit_job_error = models.TextField(blank=True, default='')

    # Room 3 QC Checklist (Listen + Look + Safe-Zone)
    qc_status = models.CharField(max_length=20, choices=QC_STATUS_CHOICES, default='pending')
    qc_report = models.JSONField(default=dict, blank=True)

    # Rooms 5-6: Linked Post for In-App Approval Lock & Scheduling
    linked_post = models.ForeignKey(
        Post, on_delete=models.SET_NULL, null=True, blank=True, related_name='pipeline_items'
    )
    target_account_ids = models.JSONField(default=list, blank=True)
    scheduled_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-created_at']
        indexes = [
            models.Index(fields=['organization', 'status']),
            models.Index(fields=['organization', '-created_at']),
        ]

    def __str__(self):
        return f"{self.title[:45]} ({self.status})"


class ContentLesson(models.Model):
    """Room 7: Proven lessons learned after >=3 Reels, fed back into Room 1 Script Writer."""
    FOCUS_CHOICES = (
        ('hook_3s', '3-Second Hook'),
        ('watch_time', 'Watch Time & Pacing'),
        ('saves', 'Saves & Actionable Steps'),
        ('shares', 'Shares & Relatability'),
        ('best_time', 'Posting Slot'),
        ('general', 'General Content'),
    )
    SOURCE_CHOICES = (
        ('weekly_loop', 'Weekly Loop'),
        ('manual', 'Manual'),
    )

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='content_lessons')
    lesson_text = models.TextField()
    metric_focus = models.CharField(max_length=24, choices=FOCUS_CHOICES, default='general')
    evidence_count = models.PositiveIntegerField(default=1)
    multiplier_avg = models.FloatField(default=1.0)
    is_active = models.BooleanField(default=False, db_index=True)
    supporting_post_ids = models.JSONField(default=list, blank=True)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default='weekly_loop')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_active', '-evidence_count', '-updated_at']
        indexes = [
            models.Index(fields=['organization', 'is_active']),
        ]

    def save(self, *args, **kwargs):
        # Enforce PDF >= 3 Reels threshold for automatic activation unless created manually
        if self._state.adding and self.source == 'weekly_loop' and self.evidence_count >= 3:
            self.is_active = True
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{'ACTIVE' if self.is_active else 'DRAFT'}] {self.lesson_text[:60]}"


class WeeklyPerformanceSnapshot(models.Model):
    """Room 7: Saved weekly 'Times My Average' post-mortem snapshots."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='weekly_factory_reports')
    account = models.ForeignKey(SocialAccount, on_delete=models.SET_NULL, null=True, blank=True)
    period_start = models.DateField()
    period_end = models.DateField()
    baseline_avg_reach = models.FloatField(default=0.0)
    baseline_avg_engagement = models.FloatField(default=0.0)
    reels_analyzed = models.PositiveIntegerField(default=0)
    report_payload = models.JSONField(default=dict, blank=True)
    top_lesson = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class VideoRenderJob(models.Model):
    """Background 60s AI Reel rendering job (Gemini script + edge-tts voice + HF/Pexels/Motion B-roll + subtitles)."""
    STATUS_CHOICES = (
        ('queued', 'Queued'),
        ('scripting', 'Writing 60s Script'),
        ('voicing', 'Recording AI Voiceover'),
        ('rendering_scenes', 'Generating Scene Clips'),
        ('assembling', 'Burning Captions & Assembling MP4'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    )
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='video_render_jobs')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    pipeline_item = models.ForeignKey(
        ContentPipelineItem, on_delete=models.SET_NULL, null=True, blank=True, related_name='render_jobs'
    )
    topic_prompt = models.CharField(max_length=500)
    provider = models.CharField(max_length=32, default='auto')  # auto | huggingface | pexels | motion_ai
    style = models.CharField(max_length=32, default='pixar_story')  # pixar_story | tech_modern
    voice = models.CharField(max_length=64, default='en-US-AndrewNeural')
    target_seconds = models.PositiveSmallIntegerField(default=60)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='queued', db_index=True)
    progress_pct = models.PositiveSmallIntegerField(default=0)
    step_label = models.CharField(max_length=200, blank=True, default='Queued...')
    error = models.TextField(blank=True, default='')
    storyboard = models.JSONField(default=dict, blank=True)
    output_media = models.ForeignKey(
        MediaAsset, on_delete=models.SET_NULL, null=True, blank=True, related_name='video_render_jobs'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['organization', '-created_at']),
        ]
