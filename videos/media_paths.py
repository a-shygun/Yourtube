from pathlib import Path

from django.conf import settings


def resolve_media_path(path):
    """Translate a host path into its read-only container mount when configured."""
    requested = Path(path).expanduser()
    host_root = getattr(settings, "HOST_MEDIA_ROOT", None)
    if host_root:
        host_root = Path(host_root).expanduser().resolve()
        requested = requested.resolve()
        if requested == host_root or requested.is_relative_to(host_root):
            container_root = Path(settings.HOST_MEDIA_CONTAINER_ROOT)
            return (container_root / requested.relative_to(host_root)).resolve()
    return requested.resolve()


def get_media_path():
    from .models import AppPreference

    preference = AppPreference.objects.filter(pk=1).first()
    path = preference.media_path if preference and preference.media_path else settings.DEFAULT_MEDIA_PATH
    return resolve_media_path(path)


def get_media_path_label():
    from .models import AppPreference

    preference = AppPreference.objects.filter(pk=1).first()
    path = preference.media_path if preference and preference.media_path else settings.DEFAULT_MEDIA_PATH
    return str(path)
