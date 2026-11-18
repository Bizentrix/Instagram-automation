"""Keep SocialSync in step with posts: when a post is deleted, its Auto DM flows and its comments go too."""
import logging

logger = logging.getLogger(__name__)

# Meta's answer when a post no longer exists (code 100, subcode 33) or was removed
MISSING_POST_HINTS = ('does not exist', 'cannot be loaded due to missing permissions', 'unsupported get request',
                      'object with id')


def looks_like_missing_post(message: str) -> bool:
    low = str(message or '').lower()
    return 'does not exist' in low or ('unsupported get request' in low and 'object with id' in low)


def _notify_admins(org, title, text, account=None):
    try:
        from apps.accounts.models import TeamMember, UserProfile
        from apps.notifications.models import Notification
        users = {tm.user for tm in TeamMember.objects.filter(organization=org, role='owner').select_related('user')}
        if not users:
            users = {up.user for up in UserProfile.objects.filter(organization=org).select_related('user')
                     if up.user.is_superuser}
        for u in users:
            Notification.objects.create(organization=org, user=u, account=account, title=title, description=text,
                                        notification_type='warning', category='automation', action_link='/auto-dm')
    except Exception:  # noqa: BLE001 - a notification must never break the cleanup
        logger.exception('Could not notify admins about removed Auto DM flow')


def remove_deleted_post_from_flows(account, media_id) -> dict:
    """
    The post `media_id` of `account` was deleted: take it out of every Auto DM flow.
    A flow that worked only on that post is deleted. Returns {'deleted': n, 'updated': n}.
    """
    from apps.comments.models import Comment
    from .models import AutomationRule
    media_id = str(media_id or '').strip()
    if not media_id or account is None:
        return {'deleted': 0, 'updated': 0, 'comments': 0}
    deleted = updated = 0
    # the comments on that post are gone on Instagram/Facebook too: remove them from Community
    comments, _ = Comment._base_manager.filter(social_account=account, post_id=media_id).delete()
    rules = AutomationRule._base_manager.filter(organization=account.organization, action_type='dm_flow')
    for rule in rules:
        if rule.account_id and rule.account_id != account.id:
            continue
        ids = [str(p) for p in (rule.post_ids or [])]
        if media_id not in ids:
            continue
        remaining = [p for p in ids if p != media_id]
        if not remaining:
            name = rule.name
            rule.delete()
            deleted += 1
            _notify_admins(account.organization, 'Auto DM flow removed',
                           f'"{name}" was deleted because its post was deleted.', account)
        else:
            flow = dict(rule.flow or {})
            flow['post_previews'] = [p for p in (flow.get('post_previews') or [])
                                     if str((p or {}).get('id')) != media_id]
            AutomationRule._base_manager.filter(pk=rule.pk).update(post_ids=remaining, flow=flow)
            updated += 1
    if deleted or updated or comments:
        logger.warning('Post %s deleted: removed %d Auto DM flow(s), updated %d, removed comments/related rows: %d',
                       media_id, deleted, updated, comments)
    return {'deleted': deleted, 'updated': updated, 'comments': comments}
