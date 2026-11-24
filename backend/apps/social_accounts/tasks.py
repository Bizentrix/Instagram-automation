from celery import shared_task
from datetime import timedelta
from django.utils import timezone
from apps.accounts.models import TeamMember
from apps.notifications.models import Notification
from .crypto import encrypt_token
from .meta_service import is_meta_configured, refresh_meta_access_token
from .models import OAuthCredential, SocialAccount


def _notify_org_token_failure(account, reason):
    """Create one unread Notification per active org owner/member without duplicating recent alerts."""
    if not account.organization_id:
        return 0

    recent_cutoff = timezone.now() - timedelta(hours=24)
    if Notification.objects.filter(
        organization_id=account.organization_id,
        account=account,
        category='accounts',
        is_read=False,
        created_at__gte=recent_cutoff,
    ).exists():
        return 0

    members = (
        TeamMember.objects.filter(organization_id=account.organization_id)
        .select_related('user')
        .order_by('id')
    )
    users = [m.user for m in members if m.user and m.user.is_active]
    if not users:
        return 0

    created_count = 0
    for user in users[:5]:
        Notification.objects.create(
            organization_id=account.organization_id,
            user=user,
            account=account,
            title=f"Action Required: {account.username} token expired",
            description=(
                f"Automatic Meta token refresh failed for {account.username} ({account.platform}). "
                f"Reason: {reason}. Reconnect the channel to restore publishing and insights."
            ),
            notification_type='error',
            category='accounts',
            status='unread',
            action_link='/social-accounts',
            metadata={'account_id': account.id, 'platform': account.platform, 'reason': reason},
        )
        created_count += 1
    return created_count


def attempt_account_token_refresh(account):
    """
    Attempt to refresh a single SocialAccount's Meta OAuth token.
    Returns (refreshed: bool, message: str). On failure marks status='expired'
    and creates a Notification.
    """
    now = timezone.now()
    plain_token = account.get_access_token()
    if not plain_token:
        reason = 'No stored OAuth access token available for refresh.'
        account.status = 'expired'
        account.save(update_fields=['status'])
        _notify_org_token_failure(account, reason)
        return False, reason

    try:
        new_token, expires_in = refresh_meta_access_token(
            plain_token,
            connection_source=account.connection_source,
            platform=account.platform,
            account_id=account.account_id,
        )
        new_expires_at = now + timedelta(seconds=int(expires_in or 5184000))
        encrypted = encrypt_token(new_token)

        account.access_token = encrypted
        account.token_expires_at = new_expires_at
        account.status = 'active'
        account.is_active = True
        account.last_synced_at = now
        account.save()

        OAuthCredential.objects.update_or_create(
            social_account=account,
            defaults={
                'organization': account.organization,
                'access_token': encrypted,
                'expires_at': new_expires_at,
            },
        )
        # Clear any unread error notifications for this account
        Notification.objects.filter(
            account=account,
            category='accounts',
            is_read=False,
        ).update(is_read=True, status='read')
        return True, 'Token refreshed cleanly with Meta Graph API.'
    except Exception as exc:
        reason = str(exc)
        is_true_invalidation = any(k in reason.lower() for k in ('expired', 'invalidat', 'revok', 'changed their password', 'session has been'))
        if is_true_invalidation:
            account.status = 'expired'
            account.save(update_fields=['status'])
            _notify_org_token_failure(account, reason)
        return False, reason


@shared_task
def check_and_refresh_tokens_task():
    """
    Periodic Celery Beat task to refresh expiring Meta tokens (< 7 days left)
    before expiration. Marks failed/unrefreshable tokens as 'expired' and
    creates Notifications for the owning Organization.
    """
    now = timezone.now()
    warning_threshold = now + timedelta(days=7)

    candidate_accounts = SocialAccount.objects.filter(
        publishing_mode='automatic',
        platform__in=('instagram', 'facebook'),
    ).exclude(status='disconnected').select_related('oauth_credential', 'organization')

    refreshed_count = 0
    expired_count = 0
    meta_ready = is_meta_configured()

    for account in candidate_accounts:
        cred = getattr(account, 'oauth_credential', None)
        exp = account.token_expires_at or (cred.expires_at if cred else None)
        if exp is None or exp > warning_threshold:
            continue

        if not meta_ready:
            reason = 'META_APP_ID / META_APP_SECRET are not configured.'
            account.status = 'expired'
            account.save(update_fields=['status'])
            _notify_org_token_failure(account, reason)
            expired_count += 1
            continue

        ok, _ = attempt_account_token_refresh(account)
        if ok:
            refreshed_count += 1
        else:
            expired_count += 1

    return f"Token health check completed: {refreshed_count} refreshed, {expired_count} marked expired."
