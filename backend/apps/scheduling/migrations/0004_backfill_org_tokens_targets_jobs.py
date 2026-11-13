import uuid
from django.db import migrations
from apps.social_accounts.crypto import reencrypt_token


def backfill_all(apps, schema_editor):
    Organization = apps.get_model('accounts', 'Organization')
    UserProfile = apps.get_model('accounts', 'UserProfile')
    TeamMember = apps.get_model('accounts', 'TeamMember')
    BrandVoiceSettings = apps.get_model('accounts', 'BrandVoiceSettings')

    SocialAccount = apps.get_model('social_accounts', 'SocialAccount')
    OAuthCredential = apps.get_model('social_accounts', 'OAuthCredential')
    MetaOAuthSession = apps.get_model('social_accounts', 'MetaOAuthSession')
    ChannelScheduleSlot = apps.get_model('social_accounts', 'ChannelScheduleSlot')

    Post = apps.get_model('content', 'Post')
    PostTarget = apps.get_model('content', 'PostTarget')
    ScheduledPost = apps.get_model('scheduling', 'ScheduledPost')
    ScheduledJob = apps.get_model('scheduling', 'ScheduledJob')

    Notification = apps.get_model('notifications', 'Notification')
    AutomationRule = apps.get_model('automation', 'AutomationRule')
    PostAnalytics = apps.get_model('analytics', 'PostAnalytics')
    PostInsightSnapshot = apps.get_model('analytics', 'PostInsightSnapshot')

    # 1. Backfill UserProfile.organization & BrandVoiceSettings for each Organization
    for org in Organization.objects.all():
        BrandVoiceSettings.objects.get_or_create(
            organization=org,
            defaults={'brand_prompt': org.brand_voice or ''},
        )

    for profile in UserProfile.objects.filter(organization__isnull=True):
        tm = TeamMember.objects.filter(user_id=profile.user_id).first()
        if tm:
            profile.organization_id = tm.organization_id
            profile.save(update_fields=['organization'])

    # 2. Re-encrypt tokens with FERNET_KEY and backfill SocialAccount fields
    cred_by_acc = {}
    for cred in OAuthCredential.objects.select_related('social_account').all():
        changed = False
        if not cred.organization_id and cred.social_account_id:
            cred.organization_id = cred.social_account.organization_id
            changed = True
        if cred.access_token:
            new_tok = reencrypt_token(cred.access_token)
            if new_tok != cred.access_token:
                cred.access_token = new_tok
                changed = True
        if changed:
            cred.save()
        cred_by_acc[cred.social_account_id] = cred

    for sess in MetaOAuthSession.objects.all():
        if sess.user_access_token:
            new_tok = reencrypt_token(sess.user_access_token)
            if new_tok != sess.user_access_token:
                sess.user_access_token = new_tok
                sess.save(update_fields=['user_access_token'])

    for acc in SocialAccount.objects.all():
        cred = cred_by_acc.get(acc.id)
        if not acc.external_id:
            acc.external_id = acc.account_id
        if cred:
            if cred.access_token and not acc.access_token:
                acc.access_token = cred.access_token
            if cred.expires_at and not acc.token_expires_at:
                acc.token_expires_at = cred.expires_at
        if not acc.is_active:
            acc.status = 'disconnected'
        elif acc.publishing_mode == 'notification':
            acc.status = 'reminder'
        else:
            acc.status = 'active'
        acc.save()

    for slot in ChannelScheduleSlot.objects.filter(organization__isnull=True).select_related('social_account'):
        if slot.social_account_id:
            slot.organization_id = slot.social_account.organization_id
            slot.save(update_fields=['organization'])

    # 3. Backfill ScheduledPost.organization -> PostTarget + ScheduledJob
    target_status_map = {
        'queued': 'queued',
        'publishing': 'publishing',
        'completed': 'published',
        'reminder_sent': 'reminder_sent',
        'failed': 'failed',
        'cancelled': 'cancelled',
    }
    job_status_map = {
        'queued': 'queued',
        'publishing': 'running',
        'completed': 'completed',
        'reminder_sent': 'reminder_sent',
        'failed': 'failed',
        'cancelled': 'cancelled',
    }
    for sp in ScheduledPost.objects.select_related('post').prefetch_related('social_accounts').all():
        if not sp.organization_id and sp.post_id:
            sp.organization_id = sp.post.organization_id
            sp.save(update_fields=['organization'])
        if sp.post_id and sp.post.scheduled_at is None:
            sp.post.scheduled_at = sp.scheduled_time
            sp.post.timezone = sp.timezone or 'UTC'
            sp.post.save(update_fields=['scheduled_at', 'timezone'])

        for acc in sp.social_accounts.all():
            target, _ = PostTarget.objects.get_or_create(
                post_id=sp.post_id,
                account_id=acc.id,
                defaults={
                    'organization_id': sp.organization_id or acc.organization_id,
                    'custom_caption': (sp.per_channel_captions or {}).get(str(acc.id), ''),
                    'status': target_status_map.get(sp.status, 'queued'),
                    'idempotency_key': f"backfill-{sp.id}-{acc.id}",
                    'scheduled_at': sp.scheduled_time,
                },
            )
            ScheduledJob.objects.get_or_create(
                idempotency_key=f"sp-{sp.id}-acc-{acc.id}",
                defaults={
                    'organization_id': sp.organization_id or acc.organization_id,
                    'post_id': sp.post_id,
                    'account_id': acc.id,
                    'post_target_id': target.id,
                    'scheduled_post_id': sp.id,
                    'scheduled_at': sp.scheduled_time,
                    'timezone': sp.timezone or 'UTC',
                    'status': job_status_map.get(sp.status, 'queued'),
                    'celery_task_id': sp.celery_task_id or '',
                    'attempts': sp.retry_count or 0,
                },
            )

    # 4. Backfill Notification.organization & status
    for noti in Notification.objects.all():
        update_fields = []
        if not noti.organization_id and noti.user_id:
            tm = TeamMember.objects.filter(user_id=noti.user_id).first()
            if tm:
                noti.organization_id = tm.organization_id
                update_fields.append('organization')
        expected_status = 'read' if noti.is_read else 'unread'
        if noti.status != expected_status:
            noti.status = expected_status
            update_fields.append('status')
        if update_fields:
            noti.save(update_fields=update_fields)

    # 5. Backfill AutomationRule keywords & status
    for rule in AutomationRule.objects.all():
        rule.keywords = [k.strip() for k in (rule.trigger_keyword or '').split(',') if k.strip()]
        rule.status = 'active' if rule.is_active else 'paused'
        rule.save(update_fields=['keywords', 'status'])

    # 6. Backfill PostAnalytics.organization & PostInsightSnapshot
    default_acc = SocialAccount.objects.first()
    for pa in PostAnalytics.objects.select_related('post').all():
        if not pa.organization_id and pa.post_id:
            pa.organization_id = pa.post.organization_id
            pa.save(update_fields=['organization'])
        acc = pa.account or SocialAccount.objects.filter(organization_id=pa.organization_id).first() or default_acc
        if acc and pa.post_id:
            PostInsightSnapshot.objects.get_or_create(
                organization_id=pa.organization_id or acc.organization_id,
                post_id=pa.post_id,
                account_id=acc.id,
                defaults={
                    'reach': pa.reach,
                    'impressions': pa.impressions,
                    'likes': pa.likes,
                    'comments': pa.comments,
                    'shares': pa.shares,
                    'saves': pa.saves,
                    'video_views': pa.video_views,
                    'completion_rate': pa.completion_rate,
                },
            )


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0004_brandvoicesettings_userprofile_organization_and_more'),
        ('ai_assistant', '0002_aiinsight_and_more'),
        ('analytics', '0002_accountinsightsnapshot_audienceactivity_and_more'),
        ('automation', '0002_automationlog_account_automationlog_details_and_more'),
        ('comments', '0002_aireplysuggestion_comment_author_username_and_more'),
        ('content', '0003_posttarget_caption_organization_hashtag_organization_and_more'),
        ('notifications', '0002_notification_account_notification_metadata_and_more'),
        ('reports', '0002_report_accounts_report_celery_task_id_and_more'),
        ('scheduling', '0003_scheduledjob_publishinghistory_organization_and_more'),
        ('social_accounts', '0004_alter_socialaccount_unique_together_and_more'),
    ]

    operations = [
        migrations.RunPython(backfill_all, reverse_code=migrations.RunPython.noop),
    ]
