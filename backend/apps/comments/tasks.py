from celery import shared_task

from apps.social_accounts.models import SocialAccount
from .sync_service import sync_comments_for_account


@shared_task
def sync_all_comments_task(account_id=None, organization_id=None):
    """
    Celery Beat task: polls recent comments from connected Meta IG/FB accounts,
    tags sentiment with Gemini, and runs matching AutomationRules.
    """
    qs = SocialAccount.objects.filter(is_active=True).exclude(status__in=['disconnected', 'expired']).order_by('id')
    if account_id:
        qs = qs.filter(pk=account_id)
    if organization_id:
        qs = qs.filter(organization_id=organization_id)

    results = []
    total_new = 0
    total_auto = 0
    for acc in qs.select_related('organization'):
        res = sync_comments_for_account(acc)
        results.append(res)
        total_new += res.get('new_comments', 0)
        total_auto += res.get('automation_runs', 0)

    return {
        'accounts_processed': len(results),
        'new_comments': total_new,
        'automation_runs': total_auto,
        'results': results,
    }

