from django.apps import AppConfig


class SchedulingConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.scheduling'

    def ready(self):
        if self._is_server():
            self._apply_pending_migrations()
        from .local_scheduler import should_start, start
        start()
        # Same process rules as the scheduler: only in the real server process, never in tests/migrate
        if should_start() or self._is_server():
            from .auto_tunnel import start as start_tunnel
            start_tunnel()

    @staticmethod
    def _apply_pending_migrations():
        """Development convenience: new features ship with database changes; apply them on start
        so nobody has to remember `python manage.py migrate`. Off with AUTO_MIGRATE=False."""
        import os
        import warnings
        from django.conf import settings
        if not settings.DEBUG or str(os.getenv('AUTO_MIGRATE', 'True')).lower() in ('0', 'false', 'no'):
            return
        try:
            from django.core.management import call_command
            from django.db import connection
            from django.db.migrations.executor import MigrationExecutor
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', RuntimeWarning)  # "accessing the database during app init"
                executor = MigrationExecutor(connection)
                plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
                if plan:
                    print(f'\n  >>> Applying {len(plan)} database update(s)…', flush=True)
                    call_command('migrate', interactive=False, verbosity=1)
        except Exception as exc:  # noqa: BLE001 - never stop the server from starting
            print(f'\n  >>> Could not apply database updates automatically: {exc}\n'
                  f'  >>> Run:  python manage.py migrate\n', flush=True)

    @staticmethod
    def _is_server():
        import os, sys
        argv = ' '.join(sys.argv)
        if 'runserver' in argv:
            return os.environ.get('RUN_MAIN') == 'true' or '--noreload' in argv
        return False
