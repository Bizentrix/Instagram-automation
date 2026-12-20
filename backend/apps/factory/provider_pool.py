"""
Multi-Account AI Provider Credential Pool, Live Quota/Credit Monitor & Automatic Failover.

Unified across Voice & Video generation APIs:
  - `groq`: Ultra-fast free Llama/Qwen LLM + `whisper-large-v3-turbo` audio-to-word captions
  - `openrouter`: Free `:free` Open-Source LLM router (DeepSeek / Qwen / Llama failover)
  - `cloudflare_ai`: Cloudflare Workers AI (`10,000` free neurons/day · FLUX.1-schnell + Llama)
  - `elevenlabs`: Studio AI voiceover + word timestamps + live `/v1/user/subscription` character balance
  - `sarvam`: Sarvam AI Indian-English / Tamil / Hindi natural TTS voices
  - `freesound`: Royalty-free transition SFX (whoosh/pop) & background beats
  - `youtube`: YouTube Data API v3 live trending Shorts/topics radar
  - `fal_ai`: Fast Cloud GPU Video (`fal-ai/wan/v2.2-a14b/image-to-video`, `fal-ai/ltx-video`, `fal-ai/flux`)
  - `replicate`: Cloud AI Video (`wan-video/wan-2.2`, `minimax/video-01-live`)
  - `huggingface`: Free & Pro ZeroGPU spaces + `/api/whoami-v2` & `/api/settings/billing/credits`
  - `pexels` / `pixabay`: Live HD Vertical Stock B-Roll APIs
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

HF_AVG_SCENE_GPU_SEC = 18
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
    'character limit',
)

PROVIDER_VERIFIER_URLS = {
    'anthropic',
    'gemini',
    'groq',
    'openrouter',
    'cloudflare_ai',
    'elevenlabs',
    'sarvam',
    'freesound',
    'youtube',
    'fal_ai',
    'replicate',
    'huggingface',
    'pexels',
    'pixabay',
}


def _is_testing() -> bool:
    return bool(getattr(settings, 'TESTING', False) or ('test' in sys.argv))


# Network failures say nothing about the key; "Max retries exceeded" used to match 'exceeded'.
_NETWORK_ERROR_TOKENS = (
    'max retries exceeded',
    'connection aborted',
    'connection refused',
    'connection reset',
    'name or service not known',
    'temporary failure in name resolution',
    'read timed out',
    'connect timeout',
    'timed out',
    'ssl',
)
# Quota messages that some providers (ElevenLabs) send with HTTP 401.
_QUOTA_ON_401_TOKENS = ('quota_exceeded', 'quota exceeded', 'character limit', 'credits')


def is_quota_or_auth_error(status_code: int | None = None, message: str = '') -> tuple[bool, bool]:
    """Return (should_failover, is_permanent_auth_invalid)."""
    low = (message or '').lower()
    if status_code == 401:
        if any(tok in low for tok in _QUOTA_ON_401_TOKENS):
            return True, False  # out of credits, not a bad key
        return True, True
    if status_code in (402, 403, 429):
        return True, False
    if status_code is None and any(tok in low for tok in _NETWORK_ERROR_TOKENS):
        return False, False
    if any(tok in low for tok in _QUOTA_ON_401_TOKENS) or 'quota' in low:
        return True, False
    if 'unauthorized' in low or 'invalid token' in low or 'invalid api key' in low or 'api key not valid' in low:
        return True, True
    if any(tok in low for tok in _QUOTA_TOKENS):
        return True, False
    return False, False


_COOLDOWN_HOURS = {'elevenlabs': 12}


def _reset_usage_window(c, today) -> bool:
    """Reset a credential's usage counter when its window rolls over. Returns True if changed.

    Hugging Face GPU time and per-day API counters reset daily; ElevenLabs characters
    reset monthly (the live count is refreshed from the API anyway).
    """
    last = c.usage_reset_date
    if last == today:
        return False
    if c.provider == 'elevenlabs' and last and (last.year, last.month) == (today.year, today.month):
        return False
    c.gpu_seconds_used_today = 0
    c.usage_reset_date = today
    if c.status == 'cooldown' and (c.cooldown_until is None or c.provider == 'huggingface'):
        c.status = 'active'
        c.cooldown_until = None
        c.last_error = ''
    return True


def _start_cooldown(c, reason: str, now=None) -> None:
    now = now or timezone.now()
    c.status = 'cooldown'
    c.cooldown_until = now + timedelta(hours=_COOLDOWN_HOURS.get(c.provider, 6))
    c.last_error = reason[:400]


def _platform_keys_allowed(org) -> bool:
    """Paid platform `.env` keys are only for workspaces the operator lists.

    PLATFORM_AI_KEYS_ORG_IDS: comma-separated organization IDs or slugs. When unset,
    only the platform's own (first) workspace may use them; other workspaces must
    link their own accounts.
    """
    if not org:
        return False
    raw = str(getattr(settings, 'PLATFORM_AI_KEYS_ORG_IDS', '') or '').strip()
    if raw:
        allowed = {x.strip().lower() for x in raw.split(',') if x.strip()}
        return str(org.pk) in allowed or (getattr(org, 'slug', '') or '').lower() in allowed
    first_id = type(org).objects.order_by('pk').values_list('pk', flat=True).first()
    return org.pk == first_id


_PAID_PLATFORM_PROVIDERS = ('anthropic', 'gemini', 'elevenlabs', 'fal_ai', 'replicate')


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
            'used_units': 0,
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


def verify_elevenlabs_token(raw_token: str) -> dict:
    """Validate an ElevenLabs `xi-api-key` and fetch live subscription character limit/usage."""
    token = (raw_token or '').strip()
    if not token:
        return {'valid': False, 'error': 'Empty ElevenLabs API key.'}
    if _is_testing():
        return {
            'valid': True,
            'username': 'test_eleven_user',
            'plan_tier': 'free',
            'daily_gpu_quota_sec': 10000,
            'used_units': 0,
        }
    headers = {'xi-api-key': token}
    try:
        r = requests.get('https://api.elevenlabs.io/v1/user/subscription', headers=headers, timeout=10)
    except Exception as exc:
        return {'valid': True, 'username': '', 'plan_tier': 'free', 'daily_gpu_quota_sec': 10000, 'warning': str(exc)[:180]}

    if r.status_code in (401, 403):
        return {'valid': False, 'status_code': r.status_code, 'error': 'Invalid ElevenLabs API key (401).'}
    if r.status_code != 200:
        return {'valid': True, 'username': '', 'plan_tier': 'free', 'daily_gpu_quota_sec': 10000, 'warning': f'HTTP {r.status_code}'}

    sub = r.json() or {}
    tier = str(sub.get('tier') or 'free').strip()
    char_limit = max(1, int(sub.get('character_limit') or 10000))
    char_count = max(0, int(sub.get('character_count') or 0))
    username = ''
    try:
        ur = requests.get('https://api.elevenlabs.io/v1/user', headers=headers, timeout=6)
        if ur.status_code == 200:
            udata = ur.json() or {}
            username = str(udata.get('first_name') or '').strip()
    except Exception:
        pass

    return {
        'valid': True,
        'username': username or f'ElevenLabs ({tier})',
        'plan_tier': tier[:40],
        'daily_gpu_quota_sec': char_limit,
        'used_units': char_count,
    }


def verify_replicate_token(raw_token: str) -> dict:
    """Validate a Replicate API token via `/v1/account`."""
    token = (raw_token or '').strip()
    if not token:
        return {'valid': False, 'error': 'Empty Replicate token.'}
    if _is_testing():
        return {'valid': True, 'username': 'test_rep', 'plan_tier': 'api', 'daily_gpu_quota_sec': 100}
    try:
        r = requests.get('https://api.replicate.com/v1/account', headers={'Authorization': f'Bearer {token}'}, timeout=10)
        if r.status_code == 401:
            return {'valid': False, 'status_code': 401, 'error': 'Invalid Replicate API token.'}
        if r.status_code == 200:
            d = r.json() or {}
            return {
                'valid': True,
                'username': str(d.get('username') or '').strip(),
                'plan_tier': str(d.get('type') or 'api').strip(),
                'daily_gpu_quota_sec': 100,
            }
    except Exception as exc:
        return {'valid': True, 'warning': str(exc)[:160], 'daily_gpu_quota_sec': 100}
    return {'valid': True, 'plan_tier': 'api', 'daily_gpu_quota_sec': 100}


def verify_fal_ai_token(raw_token: str) -> dict:
    """Validate a fal.ai API key cleanly without consuming GPU credits."""
    token = (raw_token or '').strip()
    if token.lower().startswith('key '):
        token = token[4:].strip()
    if not token:
        return {'valid': False, 'error': 'Empty fal.ai key.'}
    if _is_testing():
        return {'valid': True, 'username': 'test_fal', 'plan_tier': 'api', 'daily_gpu_quota_sec': 100}
    try:
        r = requests.get(
            'https://queue.fal.run/fal-ai/flux/schnell/requests/00000000-0000-0000-0000-000000000000/status',
            headers={'Authorization': f'Key {token}'},
            timeout=10,
        )
        if r.status_code == 401:
            return {'valid': False, 'status_code': 401, 'error': 'Invalid fal.ai API key.'}
        if r.status_code == 402:
            return {'valid': True, 'plan_tier': 'empty_credits', 'daily_gpu_quota_sec': 100, 'quota_exhausted': True}
    except Exception as exc:
        return {'valid': True, 'warning': str(exc)[:160], 'daily_gpu_quota_sec': 100}
    return {'valid': True, 'username': 'fal.ai Key', 'plan_tier': 'cloud_gpu', 'daily_gpu_quota_sec': 100}


def verify_stock_token(provider: str, raw_token: str) -> dict:
    """Validate Pexels or Pixabay HD Video API keys."""
    token = (raw_token or '').strip()
    if not token:
        return {'valid': False, 'error': f'Empty {provider} API key.'}
    if _is_testing():
        return {'valid': True, 'plan_tier': 'free', 'daily_gpu_quota_sec': 500}
    try:
        if provider == 'pexels':
            r = requests.get('https://api.pexels.com/v1/curated?per_page=1', headers={'Authorization': token}, timeout=8)
            if r.status_code == 401:
                return {'valid': False, 'error': 'Invalid Pexels API key.'}
            limit = int(r.headers.get('X-Ratelimit-Limit') or 20000) if r.status_code == 200 else 20000
            return {'valid': True, 'username': 'Pexels Video API', 'plan_tier': 'free_hd', 'daily_gpu_quota_sec': limit}
        if provider == 'pixabay':
            r = requests.get('https://pixabay.com/api/videos/', params={'key': token, 'per_page': 3}, timeout=8)
            if r.status_code in (400, 401, 403):
                return {'valid': False, 'error': 'Invalid Pixabay API key.'}
            return {'valid': True, 'username': 'Pixabay Video API', 'plan_tier': 'free_hd', 'daily_gpu_quota_sec': 5000}
    except Exception as exc:
        from apps.social_accounts.redaction import scrub_secrets
        return {'valid': True, 'warning': scrub_secrets(exc)[:160], 'daily_gpu_quota_sec': 500}
    return {'valid': True, 'plan_tier': 'free', 'daily_gpu_quota_sec': 500}


def verify_anthropic_token(raw_token: str) -> dict:
    """Validate an Anthropic Claude `sk-ant-...` key against a current model (free retrieve call)."""
    token = (raw_token or '').strip()
    if not token:
        return {'valid': False, 'error': 'Empty Claude API key.'}
    if _is_testing():
        return {'valid': True, 'username': 'Claude Sonnet 5.5', 'plan_tier': 'api', 'daily_gpu_quota_sec': 500}
    from .reel_generator import CLAUDE_STORYBOARD_MODELS
    headers = {'x-api-key': token, 'anthropic-version': '2023-06-01'}
    try:
        saw_404 = False
        for model_id in CLAUDE_STORYBOARD_MODELS:
            r = requests.get(f'https://api.anthropic.com/v1/models/{model_id}', headers=headers, timeout=10)
            if r.status_code == 401:
                return {'valid': False, 'status_code': 401, 'error': 'Invalid Anthropic Claude API key.'}
            if r.status_code in (402, 429):
                return {'valid': True, 'plan_tier': 'cooldown', 'daily_gpu_quota_sec': 500, 'quota_exhausted': True}
            if r.status_code == 200:
                name = (r.json() or {}).get('display_name') or model_id
                return {'valid': True, 'username': str(name)[:60], 'plan_tier': 'claude_api', 'daily_gpu_quota_sec': 500}
            if r.status_code == 404:
                saw_404 = True
        if saw_404:
            return {'valid': False, 'status_code': 404,
                    'error': 'This key cannot use any current Claude model (Sonnet/Haiku/Opus 5.5).'}
    except Exception as exc:
        return {'valid': True, 'warning': str(exc)[:160], 'daily_gpu_quota_sec': 500}
    return {'valid': True, 'username': 'Claude API', 'plan_tier': 'claude_api', 'daily_gpu_quota_sec': 500}


def verify_gemini_token(raw_token: str) -> dict:
    """Validate a Google Gemini (`AIza...`) API key via `/v1beta/models`."""
    token = (raw_token or '').strip()
    if not token:
        return {'valid': False, 'error': 'Empty Google Gemini API key.'}
    if _is_testing():
        return {'valid': True, 'username': 'Gemini 2.5 Flash', 'plan_tier': 'api', 'daily_gpu_quota_sec': 1500}
    try:
        r = requests.get(
            'https://generativelanguage.googleapis.com/v1beta/models',
            params={'key': token, 'pageSize': 5},
            timeout=10,
        )
        if r.status_code in (400, 401, 403):
            return {'valid': False, 'status_code': r.status_code, 'error': 'Invalid or unauthorized Google Gemini API key.'}
        if r.status_code == 429:
            return {'valid': True, 'plan_tier': 'cooldown', 'daily_gpu_quota_sec': 1500, 'quota_exhausted': True}
        if r.status_code == 200:
            return {'valid': True, 'username': 'Google Gemini 2.5 / Imagen', 'plan_tier': 'gemini_api', 'daily_gpu_quota_sec': 1500}
    except Exception as exc:
        return {'valid': True, 'warning': str(exc)[:160], 'daily_gpu_quota_sec': 1500}
    return {'valid': True, 'username': 'Google Gemini', 'plan_tier': 'gemini_api', 'daily_gpu_quota_sec': 1500}


def parse_cloudflare_token(raw_token: str) -> tuple[str, str]:
    """Accept `<account_id>:<api_token>` or bare `<api_token>` (+ env CLOUDFLARE_ACCOUNT_ID)."""
    tok = (raw_token or '').strip()
    if ':' in tok and len(tok.split(':', 1)[0].strip()) in (32, 36):
        acct, key = tok.split(':', 1)
        return acct.strip(), key.strip()
    import os
    acct_env = (getattr(settings, 'CLOUDFLARE_ACCOUNT_ID', '') or os.getenv('CLOUDFLARE_ACCOUNT_ID', '')).strip()
    return acct_env, tok


def verify_groq_token(raw_token: str) -> dict:
    """Validate a Groq (`gsk_...`) free-tier API key via `/openai/v1/models`."""
    token = (raw_token or '').strip()
    if not token:
        return {'valid': False, 'error': 'Empty Groq API key.'}
    if _is_testing():
        return {'valid': True, 'username': 'Groq Whisper + Llama 3.3', 'plan_tier': 'groq_free', 'daily_gpu_quota_sec': 14400}
    try:
        r = requests.get('https://api.groq.com/openai/v1/models', headers={'Authorization': f'Bearer {token}'}, timeout=10)
        if r.status_code in (401, 403):
            return {'valid': False, 'status_code': r.status_code, 'error': 'Invalid Groq API key.'}
        if r.status_code == 429:
            return {'valid': True, 'plan_tier': 'cooldown', 'daily_gpu_quota_sec': 14400, 'quota_exhausted': True}
        if r.status_code == 200:
            return {'valid': True, 'username': 'Groq Whisper + Llama 3.3', 'plan_tier': 'groq_free', 'daily_gpu_quota_sec': 14400}
    except Exception as exc:
        return {'valid': True, 'warning': str(exc)[:160], 'daily_gpu_quota_sec': 14400}
    return {'valid': True, 'username': 'Groq AI', 'plan_tier': 'groq_free', 'daily_gpu_quota_sec': 14400}


def verify_openrouter_token(raw_token: str) -> dict:
    """Validate an OpenRouter (`sk-or-...`) free key via `/api/v1/key`."""
    token = (raw_token or '').strip()
    if not token:
        return {'valid': False, 'error': 'Empty OpenRouter API key.'}
    if _is_testing():
        return {'valid': True, 'username': 'OpenRouter Free Models', 'plan_tier': 'openrouter_free', 'daily_gpu_quota_sec': 1000}
    try:
        r = requests.get('https://openrouter.ai/api/v1/key', headers={'Authorization': f'Bearer {token}'}, timeout=10)
        if r.status_code == 404:
            r = requests.get('https://openrouter.ai/api/v1/auth/key', headers={'Authorization': f'Bearer {token}'}, timeout=10)
        if r.status_code in (401, 403):
            return {'valid': False, 'status_code': r.status_code, 'error': 'Invalid OpenRouter API key.'}
        if r.status_code == 402:
            return {'valid': True, 'plan_tier': 'cooldown', 'daily_gpu_quota_sec': 1000, 'quota_exhausted': True}
        if r.status_code == 200:
            data = (r.json() or {}).get('data') or {}
            lbl = str(data.get('label') or 'OpenRouter Free Models')[:60]
            return {
                'valid': True,
                'username': lbl,
                'plan_tier': 'free_tier' if data.get('is_free_tier', True) else 'openrouter_api',
                'daily_gpu_quota_sec': int(data.get('limit_remaining') or 1000),
            }
    except Exception as exc:
        return {'valid': True, 'warning': str(exc)[:160], 'daily_gpu_quota_sec': 1000}
    return {'valid': True, 'username': 'OpenRouter', 'plan_tier': 'openrouter_free', 'daily_gpu_quota_sec': 1000}


def verify_cloudflare_token(raw_token: str) -> dict:
    """Validate a Cloudflare Workers AI token (10,000 free neurons/day)."""
    acct_id, token = parse_cloudflare_token(raw_token)
    if not token:
        return {'valid': False, 'error': 'Empty Cloudflare Workers AI token.'}
    if _is_testing():
        return {'valid': True, 'username': 'Cloudflare AI (10k Neurons/d)', 'plan_tier': 'cf_free_10k', 'daily_gpu_quota_sec': 10000}
    try:
        headers = {'Authorization': f'Bearer {token}'}
        r = requests.get('https://api.cloudflare.com/client/v4/user/tokens/verify', headers=headers, timeout=10)
        if r.status_code in (401, 403):
            return {'valid': False, 'status_code': r.status_code, 'error': 'Invalid Cloudflare API token.'}
        if not acct_id:
            ar = requests.get('https://api.cloudflare.com/client/v4/accounts?per_page=1', headers=headers, timeout=8)
            if ar.status_code == 200:
                accts = (ar.json() or {}).get('result') or []
                if accts and accts[0].get('name'):
                    acct_id = str(accts[0]['name'])[:50]
        return {
            'valid': True,
            'username': f'Cloudflare AI ({acct_id or "10k Neurons/d"})'[:60],
            'plan_tier': 'cf_free_10k',
            'daily_gpu_quota_sec': 10000,
        }
    except Exception as exc:
        return {'valid': True, 'warning': str(exc)[:160], 'daily_gpu_quota_sec': 10000}


def verify_freesound_token(raw_token: str) -> dict:
    """Validate a Freesound API v2 token (royalty-free SFX & music beats)."""
    token = (raw_token or '').strip()
    if not token:
        return {'valid': False, 'error': 'Empty Freesound API key.'}
    if _is_testing():
        return {'valid': True, 'username': 'Freesound SFX & Music', 'plan_tier': 'freesound_free', 'daily_gpu_quota_sec': 2000}
    try:
        r = requests.get(
            'https://freesound.org/apiv2/search/text/',
            params={'query': 'whoosh', 'page_size': 1, 'token': token},
            timeout=10,
        )
        if r.status_code in (401, 403):
            return {'valid': False, 'status_code': r.status_code, 'error': 'Invalid Freesound API key.'}
        if r.status_code == 429:
            return {'valid': True, 'plan_tier': 'cooldown', 'daily_gpu_quota_sec': 2000, 'quota_exhausted': True}
        if r.status_code == 200:
            return {'valid': True, 'username': 'Freesound SFX & Music', 'plan_tier': 'freesound_free', 'daily_gpu_quota_sec': 2000}
    except Exception as exc:
        return {'valid': True, 'warning': str(exc)[:160], 'daily_gpu_quota_sec': 2000}
    return {'valid': True, 'username': 'Freesound API', 'plan_tier': 'freesound_free', 'daily_gpu_quota_sec': 2000}


def verify_sarvam_token(raw_token: str) -> dict:
    """Validate a Sarvam AI API subscription key without incurring synthesis usage."""
    token = (raw_token or '').strip()
    if not token:
        return {'valid': False, 'error': 'Empty Sarvam AI API key.'}
    if _is_testing():
        return {'valid': True, 'username': 'Sarvam AI (IN Voices)', 'plan_tier': 'sarvam_free', 'daily_gpu_quota_sec': 10000}
    try:
        # Empty payload tests authentication first without consuming synthesis credits
        r = requests.post(
            'https://api.sarvam.ai/text-to-speech',
            headers={'api-subscription-key': token, 'Content-Type': 'application/json'},
            json={},
            timeout=8,
        )
        if r.status_code in (401, 403):
            return {'valid': False, 'status_code': r.status_code, 'error': 'Invalid Sarvam AI subscription key.'}
        if r.status_code in (402, 429):
            return {'valid': True, 'plan_tier': 'cooldown', 'daily_gpu_quota_sec': 10000, 'quota_exhausted': True}
        return {'valid': True, 'username': 'Sarvam AI (IN English/Tamil/Hindi)', 'plan_tier': 'sarvam_free', 'daily_gpu_quota_sec': 10000}
    except Exception as exc:
        return {'valid': True, 'warning': str(exc)[:160], 'daily_gpu_quota_sec': 10000}


def verify_youtube_token(raw_token: str) -> dict:
    """Validate a Google YouTube Data API v3 key (10,000 free quota units/day)."""
    token = (raw_token or '').strip()
    if not token:
        return {'valid': False, 'error': 'Empty YouTube Data API key.'}
    if _is_testing():
        return {'valid': True, 'username': 'YouTube Data v3 Radar', 'plan_tier': 'yt_free_10k', 'daily_gpu_quota_sec': 10000}
    try:
        r = requests.get(
            'https://www.googleapis.com/youtube/v3/videos',
            params={'part': 'id', 'chart': 'mostPopular', 'regionCode': 'IN', 'maxResults': 1, 'key': token},
            timeout=10,
        )
        if r.status_code in (400, 401):
            return {'valid': False, 'status_code': r.status_code, 'error': 'Invalid YouTube Data API v3 key.'}
        if r.status_code == 403:
            txt = (r.text or '').lower()
            if 'quota' in txt:
                return {'valid': True, 'plan_tier': 'cooldown', 'daily_gpu_quota_sec': 10000, 'quota_exhausted': True}
            return {'valid': False, 'status_code': 403, 'error': 'Enable YouTube Data API v3 in Google Cloud Console first.'}
        if r.status_code == 200:
            return {'valid': True, 'username': 'YouTube Viral Trends v3', 'plan_tier': 'yt_free_10k', 'daily_gpu_quota_sec': 10000}
    except Exception as exc:
        return {'valid': True, 'warning': str(exc)[:160], 'daily_gpu_quota_sec': 10000}
    return {'valid': True, 'username': 'YouTube Data v3', 'plan_tier': 'yt_free_10k', 'daily_gpu_quota_sec': 10000}


def _verify_provider_token(provider: str, raw_token: str) -> dict:
    if provider == 'anthropic':
        return verify_anthropic_token(raw_token)
    if provider == 'gemini':
        return verify_gemini_token(raw_token)
    if provider == 'groq':
        return verify_groq_token(raw_token)
    if provider == 'openrouter':
        return verify_openrouter_token(raw_token)
    if provider == 'cloudflare_ai':
        return verify_cloudflare_token(raw_token)
    if provider == 'freesound':
        return verify_freesound_token(raw_token)
    if provider == 'sarvam':
        return verify_sarvam_token(raw_token)
    if provider == 'youtube':
        return verify_youtube_token(raw_token)
    if provider == 'huggingface':
        return verify_huggingface_token(raw_token)
    if provider == 'elevenlabs':
        return verify_elevenlabs_token(raw_token)
    if provider == 'replicate':
        return verify_replicate_token(raw_token)
    if provider == 'fal_ai':
        return verify_fal_ai_token(raw_token)
    if provider in ('pexels', 'pixabay'):
        return verify_stock_token(provider, raw_token)
    return {'valid': True, 'daily_gpu_quota_sec': 100}


def refresh_credential_status(cred: ProviderCredential, *, save: bool = True) -> ProviderCredential:
    """Refresh live provider account metadata, reset daily HF window if needed, and recover expired cooldowns."""
    now = timezone.now()
    today = now.date()
    _reset_usage_window(cred, today)

    if cred.status == 'cooldown' and (cred.cooldown_until is None or cred.cooldown_until <= now):
        cred.status = 'active'
        cred.cooldown_until = None
        cred.last_error = ''

    raw = cred.get_token()
    if raw:
        info = _verify_provider_token(cred.provider, raw)
        if not info.get('valid'):
            cred.status = 'invalid'
            cred.last_error = info.get('error') or f'Invalid {cred.provider} API key.'
        else:
            if info.get('username'):
                cred.account_username = info['username'][:120]
            if info.get('plan_tier'):
                cred.plan_tier = info['plan_tier'][:40]
            if info.get('daily_gpu_quota_sec'):
                cred.daily_gpu_quota_sec = int(info['daily_gpu_quota_sec'])
            if info.get('used_units') is not None:
                cred.gpu_seconds_used_today = int(info['used_units'])
            if info.get('billing_credits_usd') is not None:
                cred.billing_credits_usd = info['billing_credits_usd']
            if info.get('quota_exhausted'):
                _start_cooldown(cred, 'Credits depleted — add another account or top up credits.', now)
            elif cred.provider == 'elevenlabs' and cred.gpu_seconds_used_today >= cred.daily_gpu_quota_sec:
                _start_cooldown(cred, 'ElevenLabs monthly character quota reached — auto-failing over.', now)
            elif cred.status == 'invalid':
                cred.status = 'active'
                cred.last_error = ''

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
        if not any(c.get_token() == hf_tok for c in existing):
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
    """Add or reactivate an account token in the organization's multi-API failover pool."""
    sync_legacy_credentials(org, check_remote=False)
    clean_tok = (raw_token or '').strip()
    if provider == 'fal_ai' and clean_tok.lower().startswith('key '):
        clean_tok = clean_tok[4:].strip()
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
    default_quotas = {
        'huggingface': HF_FREE_DAILY_GPU_SEC,
        'elevenlabs': 10000,
        'sarvam': 10000,
        'groq': 14400,
        'openrouter': 1000,
        'cloudflare_ai': 10000,
        'freesound': 2000,
        'youtube': 10000,
        'fal_ai': 100,
        'replicate': 100,
    }
    cred = ProviderCredential(
        organization=org,
        provider=provider,
        label=(label or f'{provider.replace("_", ".").title()} #{count + 1}')[:120],
        priority=count + 1,
        daily_gpu_quota_sec=default_quotas.get(provider, 500),
        usage_reset_date=timezone.now().date(),
    )
    cred.set_token(clean_tok)
    if verify:
        refresh_credential_status(cred, save=False)
        if not label and cred.account_username:
            cred.label = f'{cred.account_username} (#{count + 1})'[:120]
    cred.save()

    if provider == 'huggingface' and not org.hf_token:
        org.set_hf_token(clean_tok)
        org.save(update_fields=['hf_token', 'updated_at'])
    elif provider == 'pexels' and not org.pexels_api_key:
        org.set_pexels_api_key(clean_tok)
        org.save(update_fields=['pexels_api_key', 'updated_at'])
    return cred, True


def _remaining_units(c: ProviderCredential) -> int:
    if c.status == 'invalid' or not c.is_active:
        return 0
    if c.status == 'cooldown' and c.cooldown_until and c.cooldown_until > timezone.now():
        return 0
    if c.provider == 'huggingface':
        return c.remaining_gpu_seconds()
    quota = max(1, int(c.daily_gpu_quota_sec or 100))
    used = max(0, int(c.gpu_seconds_used_today or 0))
    return max(0, quota - used)


def get_provider_candidates(org, provider: str) -> list[tuple[int | None, str, str]]:
    """
    Unified prioritized candidate selector `(cred_id, raw_token, account_label)` for any provider
    (`elevenlabs`, `fal_ai`, `replicate`, `huggingface`, `pexels`, `pixabay`), sorting higher leftover quota first.
    """
    if not org:
        return []
    sync_legacy_credentials(org, check_remote=False)
    now = timezone.now()
    today = now.date()
    all_creds = list(ProviderCredential.objects.filter(organization=org, provider=provider))
    # Every linked token, whatever its state: a disabled, invalid or cooling key must not
    # come back through the legacy/.env fallback below.
    known_tokens: set[str] = {t for t in (c.get_token() for c in all_creds) if t}
    creds = [c for c in all_creds if c.is_active]

    ready: list[tuple[int, int, int | None, str, str]] = []
    seen_tokens: set[str] = set()
    for c in creds:
        dirty = _reset_usage_window(c, today)
        if c.status == 'cooldown' and (c.cooldown_until is None or c.cooldown_until <= now):
            c.status = 'active'
            c.cooldown_until = None
            c.last_error = ''
            dirty = True
        if dirty:
            c.save(update_fields=['gpu_seconds_used_today', 'usage_reset_date', 'status', 'cooldown_until', 'last_error', 'updated_at'])

        if c.status != 'active':
            continue
        tok = c.get_token()
        if not tok or tok in seen_tokens:
            continue
        seen_tokens.add(tok)
        rem = _remaining_units(c)
        if c.provider == 'elevenlabs' and rem <= 0:
            continue
        lbl = c.account_username or c.label or f'{provider}#{c.id}'
        ready.append((-rem, int(c.priority or 10), c.id, tok, lbl))

    ready.sort(key=lambda x: (x[0], x[1]))
    out = [(cid, tok, lbl) for _, _, cid, tok, lbl in ready]

    env_map = {
        'anthropic': str(getattr(settings, 'ANTHROPIC_API_KEY', '') or '').strip(),
        'gemini': str(getattr(settings, 'GEMINI_API_KEY', '') or '').strip(),
        'huggingface': (org.get_hf_token() or '').strip(),
        'pexels': (org.get_pexels_api_key() or '').strip(),
        'elevenlabs': str(getattr(settings, 'ELEVENLABS_API_KEY', '') or '').strip(),
        'fal_ai': str(getattr(settings, 'FAL_KEY', '') or '').strip(),
        'replicate': str(getattr(settings, 'REPLICATE_API_TOKEN', '') or '').strip(),
        'pixabay': str(getattr(settings, 'PIXABAY_API_KEY', '') or '').strip(),
    }
    fallback_tok = env_map.get(provider, '')
    if provider in _PAID_PLATFORM_PROVIDERS and not _platform_keys_allowed(org):
        fallback_tok = ''
    if fallback_tok and fallback_tok not in known_tokens:
        out.append((None, fallback_tok, f'env_{provider}'))
    return out


def get_hf_candidates(org) -> list[tuple[int | None, str, str]]:
    """Backward-compatible wrapper returning active Hugging Face pool candidates."""
    return get_provider_candidates(org, 'huggingface')


def record_credential_usage(cred_id: int | None, gpu_sec: int = HF_AVG_SCENE_GPU_SEC, units: int | None = None) -> None:
    """Increment consumed quota units (`gpu_sec` for HF, chars for ElevenLabs, 1 clip for fal/Replicate)."""
    if not cred_id:
        return
    with _POOL_LOCK:
        try:
            cred = ProviderCredential.objects.filter(pk=cred_id).first()
            if not cred:
                return
            today = timezone.now().date()
            _reset_usage_window(cred, today)
            delta = max(1, int(units if units is not None else gpu_sec))
            cred.gpu_seconds_used_today = int(cred.gpu_seconds_used_today or 0) + delta
            cred.scenes_generated = int(cred.scenes_generated or 0) + 1
            quota = int(cred.daily_gpu_quota_sec or HF_FREE_DAILY_GPU_SEC)
            if cred.provider in ('huggingface', 'elevenlabs') and cred.gpu_seconds_used_today >= quota:
                cred.status = 'cooldown'
                cred.cooldown_until = timezone.now() + timedelta(hours=12 if cred.provider == 'elevenlabs' else 6)
                cred.last_error = f'{cred.provider} quota reached — auto-failing over to next connected account.'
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
    """Return structured pool status across ElevenLabs, fal.ai, Replicate, Hugging Face, Pexels & Pixabay."""
    sync_legacy_credentials(org, check_remote=refresh_stale)
    now = timezone.now()
    today = now.date()
    creds = list(ProviderCredential.objects.filter(organization=org))
    accounts_out = []
    total_rem_gpu = 0
    active_hf = 0
    cooldown_hf = 0
    total_hf = 0
    eleven_chars_left = 0
    active_eleven = 0
    active_video_apis = 0
    active_claude = 0
    active_gemini = 0

    for c in creds:
        dirty = _reset_usage_window(c, today)
        if c.status == 'cooldown' and (c.cooldown_until is None or c.cooldown_until <= now):
            c.status = 'active'
            c.cooldown_until = None
            c.last_error = ''
            dirty = True
        if refresh_stale and (not c.last_checked_at or (now - c.last_checked_at).total_seconds() > 3600):
            refresh_credential_status(c, save=True)
        elif dirty:
            c.save()

        rem_units = _remaining_units(c)
        quota = max(1, int(c.daily_gpu_quota_sec or (HF_FREE_DAILY_GPU_SEC if c.provider == 'huggingface' else 100)))
        used_today = int(c.gpu_seconds_used_today or 0) if (c.provider != 'huggingface' or c.usage_reset_date == today) else 0
        pct_left = max(0, min(100, int(round((rem_units / quota) * 100)))) if c.is_active and c.status == 'active' else 0
        est_scenes = (rem_units // HF_AVG_SCENE_GPU_SEC) if c.provider == 'huggingface' else (rem_units if c.provider in ('fal_ai', 'replicate') else rem_units // 80)

        if c.provider == 'huggingface':
            total_hf += 1
            if c.is_active and c.status == 'active':
                active_hf += 1
                total_rem_gpu += rem_units
            elif c.status == 'cooldown':
                cooldown_hf += 1
        elif c.provider == 'elevenlabs' and c.is_active and c.status == 'active':
            active_eleven += 1
            eleven_chars_left += rem_units
        elif c.provider in ('fal_ai', 'replicate') and c.is_active and c.status == 'active':
            active_video_apis += 1
        elif c.provider == 'anthropic' and c.is_active and c.status == 'active':
            active_claude += 1
        elif c.provider == 'gemini' and c.is_active and c.status == 'active':
            active_gemini += 1

        if c.provider == 'huggingface':
            quota_label = f'{rem_units}s / {quota}s GPU'
        elif c.provider == 'elevenlabs':
            quota_label = f'{rem_units:,} / {quota:,} chars'
        elif c.provider == 'sarvam':
            quota_label = f'{rem_units:,} / {quota:,} IN voice chars'
        elif c.provider in ('anthropic', 'gemini', 'groq', 'openrouter'):
            quota_label = f'{rem_units} / {quota} AI reqs · {c.status.upper()}'
        elif c.provider == 'cloudflare_ai':
            quota_label = f'{rem_units:,} / {quota:,} neurons · {c.status.upper()}'
        elif c.provider in ('freesound', 'youtube'):
            quota_label = f'{rem_units:,} / {quota:,} calls · {c.status.upper()}'
        elif c.provider in ('fal_ai', 'replicate'):
            quota_label = f'{rem_units} / {quota} clips · {c.status.upper()}'
        else:
            quota_label = f'{rem_units} fetches · Ready'

        reset_in_label = ''
        if c.status == 'cooldown' and c.cooldown_until and c.cooldown_until > now:
            secs = max(60, int((c.cooldown_until - now).total_seconds()))
            hrs, rem_m = divmod(secs // 60, 60)
            reset_in_label = f'Resets in {hrs}h {rem_m}m' if hrs else f'Resets in {rem_m}m'
        elif c.provider == 'huggingface':
            next_midnight = timezone.make_aware(
                timezone.datetime.combine(today + timedelta(days=1), timezone.datetime.min.time())
            ) if timezone.is_aware(now) else (now.replace(hour=0, minute=0, second=0) + timedelta(days=1))
            secs = max(60, int((next_midnight - now).total_seconds()))
            hrs, rem_m = divmod(secs // 60, 60)
            reset_in_label = f'Daily reset in {hrs}h {rem_m}m'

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
            'reset_in_label': reset_in_label,
            'daily_gpu_quota_sec': quota,
            'gpu_seconds_used_today': used_today,
            'remaining_gpu_sec': rem_units,
            'quota_label': quota_label,
            'quota_pct_left': pct_left,
            'estimated_scenes_left': est_scenes,
            'scenes_generated': c.scenes_generated,
            'videos_completed': c.videos_completed,
            'billing_credits_usd': c.billing_credits_usd,
            'last_error': c.last_error,
            'last_checked_at': c.last_checked_at.isoformat() if c.last_checked_at else None,
        })

    # Per-provider combined pool rollup ("Reels you can still make" + combined tokens/credits per engine)
    by_provider: dict[str, dict] = {}
    scenes_per_reel = 12
    provider_labels = {
        'anthropic': 'Claude AI (Scripts & Strategy)',
        'gemini': 'Google Gemini (Veo Video + Imagen + Scripts)',
        'groq': 'Groq AI (Whisper Captions + Fast LLM)',
        'openrouter': 'OpenRouter Free Models (DeepSeek/Qwen/Llama)',
        'cloudflare_ai': 'Cloudflare Workers AI (FLUX + Llama · 10k/d)',
        'elevenlabs': 'ElevenLabs Studio Voice',
        'sarvam': 'Sarvam AI Voice (IN English/Tamil/Hindi)',
        'freesound': 'Freesound Royalty-Free SFX & Music',
        'youtube': 'YouTube Data v3 Viral Trends Radar',
        'fal_ai': 'fal.ai Cloud GPU Video',
        'replicate': 'Replicate AI Video',
        'huggingface': 'Hugging Face ZeroGPU Video + Kokoro + LivePortrait',
        'pexels': 'Pexels 4K Stock B-Roll',
        'pixabay': 'Pixabay HD Stock Video',
    }
    for acc in accounts_out:
        prov = acc['provider']
        b = by_provider.setdefault(prov, {
            'provider': prov,
            'label': provider_labels.get(prov, prov.title()),
            'total_accounts': 0,
            'active_accounts': 0,
            'cooldown_accounts': 0,
            'remaining_units': 0,
            'total_quota': 0,
            'pct_left': 0,
            'estimated_scenes_left': 0,
            'estimated_reels_left': 0,
            'reset_in_label': '',
        })
        b['total_accounts'] += 1
        if acc['is_active'] and acc['status'] == 'active':
            b['active_accounts'] += 1
            b['remaining_units'] += int(acc['remaining_gpu_sec'] or 0)
            b['total_quota'] += int(acc['daily_gpu_quota_sec'] or 0)
            b['estimated_scenes_left'] += int(acc['estimated_scenes_left'] or 0)
        elif acc['status'] == 'cooldown':
            b['cooldown_accounts'] += 1
            if not b['reset_in_label'] and acc['reset_in_label']:
                b['reset_in_label'] = acc['reset_in_label']

    combined_video_reels = 0
    for prov, b in by_provider.items():
        b['pct_left'] = max(0, min(100, int(round((b['remaining_units'] / max(1, b['total_quota'])) * 100)))) if b['active_accounts'] else 0
        if prov in ('elevenlabs', 'sarvam'):
            b['estimated_reels_left'] = b['remaining_units'] // 950  # ~950 chars per 45-60s Reel
        elif prov in ('anthropic', 'gemini', 'groq', 'openrouter'):
            b['estimated_reels_left'] = b['remaining_units'] if prov == 'anthropic' else (b['remaining_units'] // 4)
        elif prov == 'cloudflare_ai':
            b['estimated_reels_left'] = max(1, b['remaining_units'] // 450)
        elif prov in ('pexels', 'pixabay', 'freesound', 'youtube'):
            b['estimated_reels_left'] = max(50, b['active_accounts'] * 50)
        else:
            b['estimated_reels_left'] = b['estimated_scenes_left'] // scenes_per_reel
        if prov in ('gemini', 'cloudflare_ai', 'fal_ai', 'replicate', 'huggingface'):
            combined_video_reels += b['estimated_reels_left']

    est_total_scenes = total_rem_gpu // HF_AVG_SCENE_GPU_SEC
    return {
        'accounts': accounts_out,
        'by_provider': by_provider,
        'summary': {
            'total_connected_accounts': len(accounts_out),
            'active_total_accounts': sum(1 for a in accounts_out if a['is_active'] and a['status'] == 'active'),
            'total_hf_accounts': total_hf,
            'active_hf_accounts': active_hf,
            'cooldown_hf_accounts': cooldown_hf,
            'active_claude_accounts': active_claude,
            'active_gemini_accounts': active_gemini,
            'active_groq_accounts': by_provider.get('groq', {}).get('active_accounts', 0),
            'active_openrouter_accounts': by_provider.get('openrouter', {}).get('active_accounts', 0),
            'active_cloudflare_accounts': by_provider.get('cloudflare_ai', {}).get('active_accounts', 0),
            'active_freesound_accounts': by_provider.get('freesound', {}).get('active_accounts', 0),
            'active_sarvam_accounts': by_provider.get('sarvam', {}).get('active_accounts', 0),
            'active_youtube_accounts': by_provider.get('youtube', {}).get('active_accounts', 0),
            'active_elevenlabs_accounts': active_eleven,
            'elevenlabs_chars_left': eleven_chars_left,
            'combined_voice_reels_left': eleven_chars_left // 950,
            'active_video_api_accounts': active_video_apis,
            'total_remaining_gpu_sec': total_rem_gpu,
            'total_estimated_scenes_left': est_total_scenes,
            'estimated_65s_reels_left': est_total_scenes // 14,
            'estimated_115s_reels_left': est_total_scenes // 24,
            'combined_video_reels_left': combined_video_reels,
            'auto_failover_active': True,
            'unstoppable_fallback': 'Dark UI Explainer + Pexels/Pixabay HD + Pollinations Sana',
        },
    }


def gemini_candidates(org, env_configured=None) -> list[tuple[int | None, str | None, str]]:
    """Pooled Gemini keys first; the platform `.env` key only for workspaces allowed to use it.

    `env_configured` is the caller's own `_gemini_configured` (so tests can patch it per module).
    The env key is returned as `(None, None, 'env_gemini')`: use the platform client for it.
    """
    cands = [c for c in (get_provider_candidates(org, 'gemini') if org else []) if c[0] is not None]
    if cands:
        return cands
    if env_configured is None:
        from apps.ai_assistant.gemini_service import _gemini_configured as env_configured
    if env_configured() and (org is None or _platform_keys_allowed(org)):
        return [(None, None, 'env_gemini')]
    return []


def gemini_client_for(token: str | None):
    """A google-genai client for a pooled key, or the platform client when token is None."""
    if token:
        from google import genai as _genai
        return _genai.Client(api_key=token)
    from apps.ai_assistant.gemini_service import get_gemini_client
    return get_gemini_client()
