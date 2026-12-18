"""Shared security, boolean-parsing, SSRF-guard, spreadsheet-sanitization, and S3-safe storage helpers."""
from __future__ import annotations

from contextlib import contextmanager
import ipaddress
import os
import socket
import tempfile
from urllib.parse import urlparse

from django.conf import settings
from django.core.files.storage import default_storage

_TRUE_TOKENS = {'1', 'true', 'yes', 'on'}
_FALSE_TOKENS = {'0', 'false', 'no', 'off', ''}


def parse_bool(value, default: bool = False) -> bool:
    """Safely parse booleans from JSON or form/string inputs (never treats 'false' as True)."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in _TRUE_TOKENS:
        return True
    if text in _FALSE_TOKENS:
        return False
    return default


def is_s3_storage_active() -> bool:
    """Return True when Django default storage is configured for S3 (not local/test FileSystemStorage)."""
    backend = str(getattr(settings, 'MEDIA_STORAGE_BACKEND', 'local') or 'local').strip().lower()
    bucket = str(getattr(settings, 'AWS_STORAGE_BUCKET_NAME', '') or '').strip()
    storages_cfg = getattr(settings, 'STORAGES', {}) or {}
    default_backend = str((storages_cfg.get('default') or {}).get('BACKEND') or '').lower()
    return ('s3' in default_backend) or (backend == 's3' and bool(bucket))


def sanitize_spreadsheet_cell(value):
    """Neutralize CSV/XLSX formula injection (`=`, `+`, `-`, `@`, `\\t`, `\\r`) on string cells."""
    if not isinstance(value, str):
        return value
    stripped = value.lstrip(' \t\r\n')
    if stripped and stripped[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + value
    return value


def _is_blocked_ip(ip_obj) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_public_http_url(url: str, *, require_https: bool = False, allow_relative: bool = False) -> str:
    """
    Validate that a URL is an http(s) URL (or optionally relative `/...`) pointing to a public non-internal host.
    Raises ValueError on unsafe schemes, loopback/private/metadata IPs, or missing hostnames.
    """
    clean = str(url or '').strip()
    if not clean:
        return ''
    if allow_relative and clean.startswith('/') and not clean.startswith('//'):
        return clean

    parsed = urlparse(clean)
    allowed_schemes = ('https',) if require_https else ('http', 'https')
    if parsed.scheme.lower() not in allowed_schemes or not parsed.netloc or not parsed.hostname:
        raise ValueError('URL must use a valid public http(s) address.')

    host = parsed.hostname.strip().lower()
    if host in ('localhost', 'localhost.localdomain', 'metadata.google.internal') or host.endswith('.local'):
        raise ValueError('Internal or loopback hosts are not allowed.')

    # Literal IP check
    try:
        ip_obj = ipaddress.ip_address(host.strip('[]'))
        if _is_blocked_ip(ip_obj):
            raise ValueError('Private, loopback, or metadata IP addresses are not allowed.')
        return clean
    except ValueError as exc:
        if 'not allowed' in str(exc):
            raise

    # DNS resolution check (blocks DNS rebinding to private/loopback/metadata IPs)
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == 'https' else 80), proto=socket.IPPROTO_TCP)
    except OSError:
        # Unresolvable or offline environment: hostname already passed static checks
        return clean

    for info in infos:
        addr_str = info[4][0].split('%')[0]
        try:
            ip_obj = ipaddress.ip_address(addr_str)
            if _is_blocked_ip(ip_obj):
                raise ValueError('Target host resolves to a restricted internal network address.')
        except ValueError as exc:
            if 'restricted internal' in str(exc):
                raise
    return clean


@contextmanager
def storage_file_to_temp_path(storage_name: str, suffix: str = ''):
    """
    Yield a local filesystem path for `storage_name` whether using FileSystemStorage or S3Storage.
    Downloads S3 objects to a temporary file and cleans up automatically.
    """
    if not storage_name:
        yield None
        return
    try:
        local_path = default_storage.path(storage_name)
        if local_path and os.path.exists(local_path):
            yield local_path
            return
    except (NotImplementedError, ValueError, AttributeError):
        pass

    ext = suffix or os.path.splitext(storage_name)[1] or '.bin'
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    tmp_path = tmp.name
    try:
        with default_storage.open(storage_name, 'rb') as src:
            while True:
                chunk = src.read(256 * 1024)
                if not chunk:
                    break
                tmp.write(chunk)
        tmp.close()
        yield tmp_path
    finally:
        try:
            tmp.close()
        except Exception:
            pass
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
