from celery import shared_task

from .poller import poll_dm_flow_comments


@shared_task
def poll_dm_flow_comments_task():
    """Check the posts active Comment-to-DM flows watch, every 30 s."""
    return poll_dm_flow_comments()
