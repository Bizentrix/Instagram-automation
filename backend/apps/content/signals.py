"""Delete the actual files from disk when a library item is deleted (keeps the PC's disk from filling up)."""
import logging

from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import MediaAsset

logger = logging.getLogger(__name__)


def _remove(field_file):
    try:
        if field_file and field_file.name:
            storage, name = field_file.storage, field_file.name
            if storage.exists(name):
                storage.delete(name)
            # padded copy made for Instagram's aspect-ratio rules (publish_service)
            base, _, _ = name.rpartition('.')
            for extra in (f'{base}_ig.jpg',):
                if base and storage.exists(extra):
                    storage.delete(extra)
    except Exception as exc:  # noqa: BLE001 - a missing file must never block the delete
        logger.warning('Could not remove media file %s: %s', getattr(field_file, 'name', ''), exc)


@receiver(post_delete, sender=MediaAsset)
def delete_media_files(sender, instance, **kwargs):
    _remove(instance.file)
    _remove(instance.thumbnail)
