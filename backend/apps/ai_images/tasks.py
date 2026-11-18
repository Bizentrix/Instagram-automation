import logging

from celery import shared_task

logger = logging.getLogger(__name__)


def run_due_autopilots():
    """Post an AI Image news post for every workspace whose auto-post interval has passed."""
    from .models import BrandKit
    from .services import autopilot_due, run_autopilot
    done = 0
    for kit in BrandKit.objects.filter(autopilot_enabled=True).select_related('organization', 'autopilot_user'):
        if autopilot_due(kit):
            run_autopilot(kit)
            done += 1
    return done


@shared_task(name='apps.ai_images.tasks.run_due_autopilots_task')
def run_due_autopilots_task():
    return run_due_autopilots()
