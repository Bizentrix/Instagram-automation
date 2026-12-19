"""Helpers that keep Meta secrets out of stored or returned error text."""
import re

_SECRET_PARAM_RE = re.compile(
    r'((?:access_token|client_secret|fb_exchange_token|input_token|appsecret_proof|code|key|api_key|token)=)[^&\s\'"]+',
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r'(Bearer\s+)[A-Za-z0-9._\-]+', re.IGNORECASE)


def scrub_secrets(text) -> str:
    """Mask token-like query params and bearer tokens in ``text``."""
    if text is None:
        return ''
    s = str(text)
    s = _SECRET_PARAM_RE.sub(r'\1[REDACTED]', s)
    s = _BEARER_RE.sub(r'\1[REDACTED]', s)
    return s


def safe_error(exc) -> str:
    return scrub_secrets(exc)
