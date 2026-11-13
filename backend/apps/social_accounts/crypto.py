import base64
import hashlib
import os
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def _get_legacy_fernet() -> Fernet:
    """Legacy fallback derived from SECRET_KEY to decrypt pre-FERNET_KEY tokens."""
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode('utf-8')).digest())
    return Fernet(key)


def _get_fernet() -> Fernet:
    """Return primary Fernet cipher initialized from FERNET_KEY env/setting."""
    raw_key = getattr(settings, 'FERNET_KEY', '') or os.getenv('FERNET_KEY', '')
    raw_key = raw_key.strip()
    if raw_key:
        return Fernet(raw_key.encode('utf-8'))
    return _get_legacy_fernet()


def encrypt_token(plain_token: str) -> str:
    """Encrypt an OAuth access token using Fernet before storing in PostgreSQL."""
    if not plain_token:
        return ''
    if plain_token.startswith('enc::'):
        return plain_token
    f = _get_fernet()
    enc_bytes = f.encrypt(plain_token.encode('utf-8'))
    return f"enc::{enc_bytes.decode('utf-8')}"


def decrypt_token(stored_token: str) -> str:
    """Decrypt a stored OAuth token, supporting legacy SECRET_KEY migration fallback."""
    if not stored_token:
        return ''
    if not stored_token.startswith('enc::'):
        return stored_token

    raw_token = stored_token[5:].encode('utf-8')
    try:
        return _get_fernet().decrypt(raw_token).decode('utf-8')
    except InvalidToken:
        try:
            return _get_legacy_fernet().decrypt(raw_token).decode('utf-8')
        except Exception:
            return ''


def reencrypt_token(stored_token: str) -> str:
    """Re-encrypt any plain or legacy-encrypted token using the current FERNET_KEY."""
    if not stored_token:
        return ''
    plain = decrypt_token(stored_token)
    if not plain:
        return stored_token
    f = _get_fernet()
    return f"enc::{f.encrypt(plain.encode('utf-8')).decode('utf-8')}"
