"""
Automatic public address for a SocialSync backend running on a laptop.

Instagram downloads photos from a public https URL, and Meta webhooks need one too. When the backend
starts (runserver) and no public address is configured, this starts a free Cloudflare "quick tunnel"
(`cloudflared tunnel --url http://localhost:8000`) in the background, reads the
https://<random>.trycloudflare.com address it prints, and uses it as META_PUBLIC_MEDIA_BASE_URL and
PUBLIC_BASE_URL for this run. The address is also written to backend/tunnel_url.txt.

If cloudflared is not installed, the official build is downloaded once from Cloudflare's GitHub releases
into backend/bin/ (same program `winget install --id Cloudflare.cloudflared` would install).
Turn off with AUTO_TUNNEL=False in backend/.env.
"""
import atexit
import glob
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)
URL_RE = re.compile(r'https://[a-z0-9-]+\.trycloudflare\.com')
_proc = None
_started = False


def find_cloudflared() -> str:
    exe = shutil.which('cloudflared')
    if exe:
        return exe
    home = Path.home()
    local = os.environ.get('LOCALAPPDATA', str(home / 'AppData' / 'Local'))
    candidates = [
        r'C:\Program Files (x86)\cloudflared\cloudflared.exe',
        r'C:\Program Files\cloudflared\cloudflared.exe',
        str(home / '.cloudflared' / 'cloudflared.exe'),
        str(Path(settings.BASE_DIR) / 'cloudflared.exe'),
        str(Path(settings.BASE_DIR) / 'bin' / 'cloudflared.exe'),
        str(Path(settings.BASE_DIR) / 'bin' / 'cloudflared'),
        *glob.glob(os.path.join(local, 'Microsoft', 'WinGet', 'Packages', 'Cloudflare.cloudflared*', '*.exe')),
        *glob.glob(os.path.join(local, 'Microsoft', 'WinGet', 'Links', 'cloudflared.exe')),
        '/usr/local/bin/cloudflared', '/opt/homebrew/bin/cloudflared',
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return ''


OFFICIAL_DOWNLOADS = {
    # Official Cloudflare release assets (https://github.com/cloudflare/cloudflared/releases)
    ('win32', 'amd64'): 'cloudflared-windows-amd64.exe',
    ('win32', 'x86_64'): 'cloudflared-windows-amd64.exe',
    ('win32', 'arm64'): 'cloudflared-windows-arm64.exe',
    ('linux', 'x86_64'): 'cloudflared-linux-amd64',
    ('linux', 'aarch64'): 'cloudflared-linux-arm64',
}


def download_cloudflared() -> str:
    """Download the official cloudflared build once into backend/bin/. Returns its path or ''."""
    import platform
    import requests
    asset = OFFICIAL_DOWNLOADS.get((sys.platform, platform.machine().lower()))
    if not asset:
        return ''
    target_dir = Path(settings.BASE_DIR) / 'bin'
    target = target_dir / ('cloudflared.exe' if sys.platform == 'win32' else 'cloudflared')
    if target.is_file() and target.stat().st_size > 1_000_000:
        return str(target)
    url = f'https://github.com/cloudflare/cloudflared/releases/latest/download/{asset}'
    print(f'\n  >>> Downloading the free Cloudflare tunnel (one time) from {url}\n', flush=True)
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix('.part')
        with requests.get(url, stream=True, timeout=60, allow_redirects=True) as r:
            r.raise_for_status()
            with open(tmp, 'wb') as fh:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    fh.write(chunk)
        if tmp.stat().st_size < 1_000_000:
            tmp.unlink(missing_ok=True)
            return ''
        tmp.replace(target)
        if sys.platform != 'win32':
            target.chmod(0o755)
        return str(target)
    except Exception as exc:  # noqa: BLE001
        logger.warning('Could not download cloudflared: %s', exc)
        print('  >>> Could not download the tunnel automatically. Install it once with:\n'
              '  >>>   winget install --id Cloudflare.cloudflared   (then restart the backend)\n', flush=True)
        return ''


def _has_production_domain() -> bool:
    """True when FRONTEND_URL or META_REDIRECT_URI already points to a non-localhost https origin."""
    from urllib.parse import urlparse
    for raw in (getattr(settings, 'FRONTEND_URL', ''), getattr(settings, 'META_REDIRECT_URI', '')):
        val = (raw or '').strip()
        if not val:
            continue
        parsed = urlparse(val)
        host = (parsed.hostname or '').lower()
        if parsed.scheme == 'https' and host and host not in ('localhost', '127.0.0.1', '::1'):
            return True
    return False


def _enabled() -> bool:
    flag = str(os.getenv('AUTO_TUNNEL', 'auto')).strip().lower()
    if flag in ('0', 'false', 'no', 'off'):
        return False
    if flag == 'auto' and (not settings.DEBUG or _has_production_domain()):
        return False
    already = (getattr(settings, 'META_PUBLIC_MEDIA_BASE_URL', '') or getattr(settings, 'PUBLIC_BASE_URL', '')).strip()
    return not already


def _port() -> str:
    for arg in sys.argv[2:]:
        m = re.search(r'(?:^|:)(\d{2,5})$', arg)
        if m:
            return m.group(1)
    return '8000'


def _apply(url: str) -> None:
    settings.META_PUBLIC_MEDIA_BASE_URL = url
    settings.PUBLIC_BASE_URL = url
    os.environ['META_PUBLIC_MEDIA_BASE_URL'] = url
    os.environ['PUBLIC_BASE_URL'] = url
    hosts = list(getattr(settings, 'ALLOWED_HOSTS', []) or [])
    if '*' not in hosts and '.trycloudflare.com' not in hosts:
        hosts.append('.trycloudflare.com')
        settings.ALLOWED_HOSTS = hosts
    try:
        (Path(settings.BASE_DIR) / 'tunnel_url.txt').write_text(
            f"{url}\nWebhook callback URL: {url}/api/comments/webhook/meta/\n", encoding='utf-8')
    except OSError:
        pass
    settings.PUBLIC_BASE_URL_IS_TEMPORARY = True
    try:
        from apps.automation.webhook_setup import register_in_background
        register_in_background(url)
    except Exception:  # noqa: BLE001 - webhooks are optional
        logger.exception('Could not start Meta webhook registration')
    logger.warning('SocialSync public address (auto tunnel): %s', url)
    print(f'\n  >>> SocialSync public address: {url}\n  >>> Meta webhook URL: {url}/api/comments/webhook/meta/\n', flush=True)


def _reader(stream) -> None:
    for line in iter(stream.readline, ''):
        m = URL_RE.search(line or '')
        if m:
            _apply(m.group(0))
            break
    # keep draining so cloudflared never blocks on a full pipe
    for _ in iter(stream.readline, ''):
        pass


def _stop() -> None:
    if _proc and _proc.poll() is None:
        try:
            _proc.terminate()
        except OSError:
            pass


def _launch(exe: str) -> None:
    global _proc
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        _proc = subprocess.Popen(
            [exe, 'tunnel', '--no-autoupdate', '--url', f'http://localhost:{_port()}'],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding='utf-8',
            errors='replace', creationflags=flags,
        )
    except OSError as exc:
        logger.warning('Could not start cloudflared: %s', exc)
        return
    atexit.register(_stop)
    _reader(_proc.stderr)


def _run() -> None:
    exe = find_cloudflared() or download_cloudflared()
    if exe:
        _launch(exe)


def start() -> None:
    global _started
    if _started or not _enabled():
        return
    _started = True
    # In the background so the web server starts instantly even while the tunnel downloads/connects
    threading.Thread(target=_run, name='socialsync-tunnel', daemon=True).start()
