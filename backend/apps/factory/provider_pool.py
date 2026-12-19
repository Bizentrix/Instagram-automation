"""
Multi-Account AI Provider Credential Pool, Live Quota/Credit Monitor & Automatic Failover.

Supports connecting multiple Hugging Face accounts (plus Pexels/Pixabay keys) per workspace,
checking live account plan & credits via `/api/whoami-v2` + `/api/settings/billing/credits`,
and failing over seamlessly across accounts + free zero-key engines so video renders never stop.
"""
from __future__ import annotations

from datetime import timedelta
import logging
import sys
import threading

import requests
from django.conf import settings
from django.utils import timezone

from .models import ProviderCredential

logger = logging.getLogger(__name__)
_POOL_LOCK = threading.Lock()

HF_AVG_SCENE_GPU_SEC = 18  # Avg Wan 2.2 + Z-Image ZeroGPU seconds per animated beat
HF_FREE_DAILY_GPU_SEC = 300
HF_PRO_DAILY_GPU_SEC = 1500
_QUOTA_TOKENS = (
    'quota',
    'exceeded',
    'payment required',
    'credit',
    'credits',
    'rate limit',
    'too many requests',
    '402',
    '429',
    'insufficient',
    'subscribe to pro',
)


def _is_testing() -> bool:
    return bool(getattr(settings, 'TESTING', False) or ('test' in sys.argv))


def is_quota_or_auth_error(status_code: int | None = None, message: str = '') -> tuple[bool, bool]:
    """Return (should_failover, is_permanent_auth_invalid)."""
    if status_code == 401:
        return True, True
    if status_code in (402, 403, 429):
        return True, False
    low = (message or '').lower()
    if 'unauthorized' in low or 'invalid token' in low or '401' in low:
        return True, True
    if any(tok in low for tok in _QUOTA_TOKENS):
        return True, False
    return False, False


def verify_huggingface_token(raw_token: str) -> dict:
    """Validate a Hugging Face token via `/api/whoami-v2` and check optional billing credit balance."""
    token = (raw_token or '').strip()
    if not token:
        return {'valid': False, 'error': 'Empty token.'}
    if _is_testing():
        return {
            'valid': True,
            'username': 'test_hf_user',
            'plan_tier': 'free',
            'daily_gpu_quota_sec': HF_FREE_DAILY_GPU_SEC,
            'billing_credits_usd': None,
        }
    headers = {'Authorization': f'Bearer {token}'}
    try:
        who = requests.get('https://huggingface.co/api/whoami-v2', headers=headers, timeout=10)
    except Exception as exc:
        return {'valid': True, 'username': '', 'plan_tier': 'free', 'daily_gpu_quota_sec': HF_FREE_DAILY_GPU_SEC, 'warning': str(exc)[:180]}

    if who.status_code == 401:
        return {'valid': False, 'status_code': 401, 'error': 'Invalid or revoked Hugging Face token.'}
    if who.status_code != 200:
        return {'valid': True, 'username': '', 'plan_tier': 'free', 'daily_gpu_quota_sec': HF_FREE_DAILY_GPU_SEC, 'warning': f'HTTP {who.status_code}'}

    data = who.json() or {}
    username = str(data.get('name') or data.get('fullname') or '').strip()
    is_pro = bool(data.get('isPro'))
    plan_tier = 'pro' if is_pro else 'free'
    quota_sec = HF_PRO_DAILY_GPU_SEC if is_pro else HF_FREE_DAILY_GPU_SEC

    billing_usd = None
    try:
        bill = requests.get('https://huggingface.co/api/settings/billing/credits', headers=headers, timeout=8)
        if bill.status_code == 200:
            bjson = bill.json()
            if isinstance(bjson, dict):
                for key in ('availableCredits', 'balance', 'remaining', 'credits', 'amount'):
                    val = bjson.get(key)
                    if isinstance(val, (int, float)):
                        billing_usd = round(float(val), 4)
                        break
    except Exception:
        pass

    return {
        'valid': True,
        'username': username,
        'plan_tier': plan_tier,
        'daily_gpu_quota_sec': quota_sec,
        'billing_credits_usd': billing_usd,
    }


def refresh_credential_status(cred: ProviderCredential, *, save: bool = True) -> ProviderCredential:
    """Refresh live provider account metadata, reset daily usage window if needed, and recover expired cooldowns."""
    now = timezone.now()
    today = now.date()
    if cred.usage_reset_date != today:
        cred.gpu_seconds_used_today = 0
        cred.usage_reset_date = today

    if cred.status == 'cooldown' and cred.cooldown_until and cred.cooldown_until <= now:
        cred.status = 'active'
        cred.cooldown_until = None
        cred.last_error = ''

    raw = cred.get_token()
    if cred.provider == 'huggingface' and raw:
        info = verify_huggingface_token(raw)
        if not info.get('valid'):
            cred.status = 'invalid'
            cred.last_error = info.get('error') or 'Invalid Hugging Face token.'
        else:
            if info.get('username'):
                cred.account_username = info['username'][:120]
            if info.get('plan_tier'):
                cred.plan_tier = info['plan_tier'][:40]
            if info.get('daily_gpu_quota_sec'):
                cred.daily_gpu_quota_sec = int(info['daily_gpu_quota_sec'])
            if info.get('billing_credits_usd') is not None:
                cred.billing_credits_usd = info['billing_credits_usd']
            if cred.status == 'invalid':
                cred.status = 'active'
                cred.last_error = ''
    elif cred.provider == 'pexels' and raw and not _is_testing():
        try:
            r = requests.get('https://api.pexels.com/v1/curated?per_page=1', headers={'Authorization': raw}, timeout=8)
            if r.status_code == 401:
                cred.status = 'invalid'
                cred.last_error = 'Invalid Pexels API key.'
            elif r.status_code == 200:
                cred.status = 'active'
                cred.last_error = ''
                rem = r.headers.get('X-Ratelimit-Remaining')
                if rem and rem.isdigit():
                    cred.daily_gpu_quota_sec = max(1, int(r.headers.get('X-Ratelimit-Limit') or 20000))
        except Exception:
            pass

    cred.last_checked_at = now
    if save:
        cred.save()
    return cred


def sync_legacy_credentials(org, *, check_remote: bool = False) -> None:
    """Ensure legacy `Organization.hf_token` / `pexels_api_key` appear seamlessly in `ProviderCredential`."""
    if not org:
        return
    hf_tok = (org.get_hf_token() or '').strip()
    if hf_tok:
        existing = ProviderCredential.objects.filter(organization=org, provider='huggingface')
        matched = any(c.get_token() == hf_tok for c in existing)
        if not matched:
            cred = ProviderCredential(
                organization=org,
                provider='huggingface',
                label=f'Primary HF Account ({hf_tok[:5]}...{hf_tok[-4:]})',
                priority=1,
                usage_reset_date=timezone.now().date(),
            )
            cred.set_token(hf_tok)
            if check_remote:
                refresh_credential_status(cred, save=False)
            cred.save()

    px_key = (org.get_pexels_api_key() or '').strip()
    if px_key:
        existing_px = ProviderCredential.objects.filter(organization=org, provider='pexels')
        if not any(c.get_token() == px_key for c in existing_px):
            pcred = ProviderCredential(
                organization=org,
                provider='pexels',
                label=f'Pexels Key ({px_key[:5]}...{px_key[-4:]})',
                priority=1,
                usage_reset_date=timezone.now().date(),
            )
            pcred.set_token(px_key)
            pcred.save()


def add_provider_credential(
    org,
    *,
    provider: str,
    raw_token: str,
    label: str = '',
    verify: bool = True,
) -> tuple[ProviderCredential, bool]:
    """Add or reactivate an account token in the organization's failover pool."""
    sync_legacy_credentials(org, check_remote=False)
    clean_tok = (raw_token or '').strip()
    if not clean_tok:
        raise ValueError('Token or API key is required.')

    for existing in ProviderCredential.objects.filter(organization=org, provider=provider):
        if existing.get_token() == clean_tok:
            if label:
                existing.label = label[:120]
            existing.is_active = True
            existing.status = 'active'
            existing.cooldown_until = None
            existing.last_error = ''
            if verify:
                refresh_credential_status(existing, save=False)
            existing.save()
            return existing, False

    count = ProviderCredential.objects.filter(organization=org, provider=provider).count()
    cred = ProviderCredential(
        organization=org,
        provider=provider,
        label=(label or f'{provider.title()} Account #{count + 1}')[:120],
        priority=count + 1,
        usage_reset_date=timezone.now().date(),
    )
    cred.set_token(clean_tok)
    if verify:
        refresh_credential_status(cred, save=False)
        if not label and cred.account_username:
            cred.label = f'@{cred.account_username} (#{count + 1})'[:120]
    cred.save()

    # Keep legacy fields synchronized with highest-priority active credential
    if provider == 'huggingface' and not org.hf_token:
        org.set_hf_token(clean_tok)
        org.save(update_fields=['hf_token', 'updated_at'])
    elif provider == 'pexels' and not org.pexels_api_key:
        org.set_pexels_api_key(clean_tok)
        org.save(update_fields=['pexels_api_key', 'updated_at'])
    return cred, True


def get_hf_candidates(org) -> list[tuple[int | None, str, str]]:
    """
    Return ordered `(cred_id, raw_token, account_label)` list of active, non-cooldown HF accounts.
    Accounts with higher remaining quota are prioritized while expired cooldowns auto-recover.
    """
    if not org:
        return []
    sync_legacy_credentials(org, check_remote=False)
    now = timezone.now()
    today = now.date()
    creds = list(ProviderCredential.objects.filter(organization=org, provider='huggingface', is_active=True))

    ready: list[tuple[int, int, int | None, str, str]] = []
    seen_tokens: set[str] = set()
    for c in creds:
        if c.usage_reset_date != today:
            c.gpu_seconds_used_today = 0
            c.usage_reset_date = today
            if c.status == 'cooldown':
                c.status = 'active'
                c.cooldown_until = None
                c.last_error = ''
            c.save(update_fields=['gpu_seconds_used_today', 'usage_reset_date', 'status', 'cooldown_until', 'last_error', 'updated_at'])
        elif c.status == 'cooldown' and c.cooldown_until and c.cooldown_until <= now:
            c.status = 'active'
            c.cooldown_until = None
            c.last_error = ''
            c.save(update_fields=['status', 'cooldown_until', 'last_error', 'updated_at'])

        if c.status != 'active':
            continue
        tok = c.get_token()
        if not tok or tok in seen_tokens:
            continue
        seen_tokens.add(tok)
        rem = c.remaining_gpu_seconds()
        lbl = c.account_username or c.label or f'HF#{c.id}'
        ready.append((-rem, int(c.priority or 10), c.id, tok, lbl))

    ready.sort(key=lambda x: (x[0], x[1]))
    out = [(cid, tok, lbl) for _, _, cid, tok, lbl in ready]

    # Also include global settings fallback HF_TOKEN if present and not listed
    fallback_tok = (org.get_hf_token() or '').strip()
    if fallback_tok and fallback_tok not in seen_tokens:
        out.append((None, fallback_tok, 'env_hf'))
    return out


def record_credential_usage(cred_id: int | None, gpu_sec: int = HF_AVG_SCENE_GPU_SEC) -> None:
    if not cred_id:
        return
    with _POOL_LOCK:
        try:
            cred = ProviderCredential.objects.filter(pk=cred_id).first()
            if not cred:
                return
            today = timezone.now().date()
            if cred.usage_reset_date != today:
                cred.gpu_seconds_used_today = 0
                cred.usage_reset_date = today
            cred.gpu_seconds_used_today = int(cred.gpu_seconds_used_today or 0) + max(1, int(gpu_sec))
            cred.scenes_generated = int(cred.scenes_generated or 0) + 1
            if cred.gpu_seconds_used_today >= int(cred.daily_gpu_quota_sec or HF_FREE_DAILY_GPU_SEC):
                cred.status = 'cooldown'
                cred.cooldown_until = timezone.now() + timedelta(hours=6)
                cred.last_error = 'Estimated daily ZeroGPU budget reached — auto-failing over to next account.'
            cred.save(
                update_fields=[
                    'gpu_seconds_used_today',
                    'usage_reset_date',
                    'scenes_generated',
                    'status',
                    'cooldown_until',
                    'last_error',
                    'updated_at',
                ]
            )
        except Exception:
            pass


def mark_credential_issue(cred_id: int | None, reason: str, *, is_invalid: bool = False, cooldown_hours: int = 6) -> None:
    if not cred_id:
        return
    with _POOL_LOCK:
        try:
            cred = ProviderCredential.objects.filter(pk=cred_id).first()
            if not cred:
                return
            cred.status = 'invalid' if is_invalid else 'cooldown'
            cred.cooldown_until = None if is_invalid else (timezone.now() + timedelta(hours=cooldown_hours))
            cred.last_error = (reason or 'Quota limit hit — switched to next account.')[:400]
            cred.save(update_fields=['status', 'cooldown_until', 'last_error', 'updated_at'])
        except Exception:
            pass


def get_pool_summary(org, *, refresh_stale: bool = False) -> dict:
    """Return structured pool status, leftover GPU/scene estimates, and per-account cards for UI."""
    sync_legacy_credentials(org, check_remote=refresh_stale)
    now = timezone.now()
    today = now.date()
    creds = list(ProviderCredential.objects.filter(organization=org))
    accounts_out = []
    total_rem_gpu = 0
    active_hf = 0
    cooldown_hf = 0
    total_hf = 0

    for c in creds:
        dirty = False
        if c.usage_reset_date != today:
            c.gpu_seconds_used_today = 0
            c.usage_reset_date = today
            if c.status == 'cooldown':
                c.status = 'active'
                c.cooldown_until = None
                c.last_error = ''
            dirty = True
        elif c.status == 'cooldown' and c.cooldown_until and c.cooldown_until <= now:
            c.status = 'active'
            c.cooldown_until = None
            c.last_error = ''
            dirty = True
        if refresh_stale and c.provider == 'huggingface' and (not c.last_checked_at or (now - c.last_checked_at).total_seconds() > 3600):
            refresh_credential_status(c, save=True)
        elif dirty:
            c.save()

        rem_gpu = c.remaining_gpu_seconds()
        quota = max(1, int(c.daily_gpu_quota_sec or HF_FREE_DAILY_GPU_SEC))
        used_today = int(c.gpu_seconds_used_today or 0) if c.usage_reset_date == today else 0
        pct_left = max(0, min(100, int(round((rem_gpu / quota) * 100)))) if c.is_active and c.status == 'active' else 0
        est_scenes = rem_gpu // HF_AVG_SCENE_GPU_SEC

        if c.provider == 'huggingface':
            total_hf += 1
            if c.is_active and c.status == 'active':
                active_hf += 1
                total_rem_gpu += rem_gpu
            elif c.status == 'cooldown':
                cooldown_hf += 1

        accounts_out.append({
            'id': c.id,
            'provider': c.provider,
            'label': c.label,
            'account_username': c.account_username,
            'plan_tier': c.plan_tier,
            'masked_token': c.masked_token(),
            'is_active': c.is_active,
            'status': c.status,
            'cooldown_until': c.cooldown_until.isoformat() if c.cooldown_until else None,
            'daily_gpu_quota_sec': quota,
            'gpu_seconds_used_today': used_today,
            'remaining_gpu_sec': rem_gpu,
            'quota_pct_left': pct_left,
            'estimated_scenes_left': est_scenes,
            'scenes_generated': c.scenes_generated,
            'videos_completed': c.videos_completed,
            'billing_credits_usd': c.billing_credits_usd,
            'last_error': c.last_error,
            'last_checked_at': c.last_checked_at.isoformat() if c.last_checked_at else None,
        })

    est_total_scenes = total_rem_gpu // HF_AVG_SCENE_GPU_SEC
    return {
        'accounts': accounts_out,
        'summary': {
            'total_hf_accounts': total_hf,
            'active_hf_accounts': active_hf,
            'cooldown_hf_accounts': cooldown_hf,
            'total_remaining_gpu_sec': total_rem_gpu,
            'total_estimated_scenes_left': est_total_scenes,
            'estimated_65s_reels_left': est_total_scenes // 14,
            'estimated_115s_reels_left': est_total_scenes // 24,
            'auto_failover_active': True,
            'unstoppable_fallback': 'Pollinations Sana + AI Horde + Wikimedia Commons',
        },
    }
