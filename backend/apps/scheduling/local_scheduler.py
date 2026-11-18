"""
Built-in background scheduler for running SocialSync WITHOUT Celery/Redis (e.g. on a laptop).

When CELERY_TASK_ALWAYS_EAGER is on (no worker), Celery Beat never runs, so scheduled posts would
never publish. This starts one daemon thread inside the Django server that runs the same jobs:
  - publish due scheduled posts ......... every 60 s
  - comments on Auto DM flow posts ...... every 30 s (so the DM comes quickly without webhooks)
  - sync comments (+ auto-replies/DMs) ... every 5 min
  - sync insights ........................ every 60 min
  - check/refresh access tokens ......... every 6 h
With a real Celery worker + Beat (CELERY_ALWAYS_EAGER=False) this thread is not started.
"""
import logging
import os
import sys
import threading
import time

from django.conf import settings
from django.db import close_old_connections

logger = logging.getLogger(__name__)
_started = False

JOBS = [
    # (name, every_seconds, dotted path)
    ('publish due posts', 60, 'apps.scheduling.tasks.process_due_scheduled_jobs_task'),
    ('sync comments', 300, 'apps.comments.tasks.sync_all_comments_task'),
    ('sync insights', 3600, 'apps.analytics.tasks.sync_all_insights_task'),
    ('refresh tokens', 21600, 'apps.social_accounts.tasks.check_and_refresh_tokens_task'),
    ('AI Image auto-post', 300, 'apps.ai_images.tasks.run_due_autopilots'),
]


def _resolve(path):
    mod, fn = path.rsplit('.', 1)
    module = __import__(mod, fromlist=[fn])
    return getattr(module, fn)


# Runs in its own thread so slow jobs (comment sync, insights) never delay Auto DM replies.
FAST_JOB = ('dm flow comments', 30, 'apps.automation.poller.poll_dm_flow_comments')


def _heartbeat(**fields):
    """backend/dm_poll_heartbeat.txt - shows the Auto DM checker is alive (troubleshooting only)."""
    import json
    from pathlib import Path
    try:
        path = Path(settings.BASE_DIR) / 'dm_poll_heartbeat.txt'
        data = {'pid': os.getpid(), 'at': time.strftime('%Y-%m-%d %H:%M:%S'), **fields}
        path.write_text(json.dumps(data, indent=2, default=str), encoding='utf-8')
    except Exception:  # noqa: BLE001
        pass


def _fast_loop():
    import traceback
    name, every, path = FAST_JOB
    _heartbeat(state='started')
    time.sleep(10)
    runs = 0
    while True:
        started = time.time()
        _heartbeat(state='checking', runs=runs)
        try:
            close_old_connections()
            _resolve(path)()
            runs += 1
            _heartbeat(state='ok', runs=runs, seconds=round(time.time() - started, 1))
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            logger.exception('Local scheduler job "%s" failed', name)
            _heartbeat(state='error', runs=runs, error=str(exc)[:500], traceback=traceback.format_exc()[-3000:])
        finally:
            close_old_connections()
        time.sleep(max(5, every - (time.time() - started)))


def _loop():
    last = {name: 0.0 for name, _, _ in JOBS}
    last['sync insights'] = time.time()   # don't hammer Meta right at startup
    last['refresh tokens'] = time.time()
    time.sleep(5)
    while True:
        for name, every, path in JOBS:
            if time.time() - last[name] < every:
                continue
            last[name] = time.time()
            try:
                close_old_connections()
                result = _resolve(path)()
                if name == 'publish due posts' and isinstance(result, dict) and result.get('processed'):
                    logger.info('Local scheduler published: %s', result)
            except Exception:  # noqa: BLE001 - keep the loop alive
                logger.exception('Local scheduler job "%s" failed', name)
            finally:
                close_old_connections()
        time.sleep(15)


def should_start() -> bool:
    if not getattr(settings, 'LOCAL_SCHEDULER_ENABLED', False):
        return False
    argv = ' '.join(sys.argv)
    if 'runserver' in argv:
        # With autoreload Django starts twice; only the child process (RUN_MAIN) serves requests.
        return os.environ.get('RUN_MAIN') == 'true' or '--noreload' in argv
    return any(s in argv for s in ('gunicorn', 'uvicorn', 'daphne', 'waitress'))


def start():
    global _started
    if _started or not should_start():
        return
    _started = True
    threading.Thread(target=_loop, name='socialsync-local-scheduler', daemon=True).start()
    threading.Thread(target=_fast_loop, name='socialsync-auto-dm-checker', daemon=True).start()
    logger.warning('SocialSync local scheduler started (no Celery worker needed): publishes due posts every minute.')
