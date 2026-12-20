"""
Shared Multi-Provider Zero-Cost AI Tools Service:
  - `groq`: Fast OpenAI-compatible LLM (`llama-3.3-70b-versatile`, `qwen/qwen3-32b`) + `whisper-large-v3-turbo` word timestamps
  - `openrouter`: OpenRouter `:free` LLM router (`deepseek-chat-v3-0324:free`, `qwen3-235b-a22b:free`, `llama-3.3-70b-instruct:free`)
  - `cloudflare_ai`: Cloudflare Workers AI (`@cf/meta/llama-3.3-70b-instruct-fp8-fast` + `@cf/black-forest-labs/flux-1-schnell`)
  - `freesound`: Freesound API v2 royalty-free transition SFX & background beats (CC0/attribution-safe)
  - `sarvam`: Sarvam AI Indian-English / Tamil / Hindi TTS (`bulbul:v2`)
  - `youtube`: YouTube Data API v3 live trending Shorts/videos radar (`10,000` free quota units/day)
  - `kokoro` & `liveportrait`: Free Hugging Face ZeroGPU Space TTS & portrait animation helpers
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import os
import re
import subprocess
import tempfile
from urllib.parse import quote_plus

from PIL import Image
import requests

from apps.ai_images import sources as img_sources

from .provider_pool import (
    get_hf_candidates,
    get_provider_candidates,
    is_quota_or_auth_error,
    mark_credential_issue,
    parse_cloudflare_token,
    record_credential_usage,
)

logger = logging.getLogger(__name__)

GROQ_LLM_MODELS = ('llama-3.3-70b-versatile', 'qwen/qwen3-32b', 'llama-3.1-8b-instant')
OPENROUTER_FREE_MODELS = (
    'deepseek/deepseek-chat-v3-0324:free',
    'qwen/qwen3-235b-a22b:free',
    'meta-llama/llama-3.3-70b-instruct:free',
    'openrouter/free',
)
CF_LLM_MODELS = ('@cf/meta/llama-3.3-70b-instruct-fp8-fast', '@cf/meta/llama-3.1-8b-instruct')

SARVAM_VOICE_MAP = {
    'sarvam_anushka': ('anushka', 'en-IN'),
    'sarvam_abhilash': ('abhilash', 'en-IN'),
    'sarvam_manisha': ('manisha', 'en-IN'),
    'sarvam_vidya': ('vidya', 'ta-IN'),
    'sarvam_arya': ('arya', 'hi-IN'),
}

KOKORO_VOICE_MAP = {
    'kokoro_adam': 'am_adam',
    'kokoro_bella': 'af_bella',
    'kokoro_michael': 'am_michael',
    'kokoro_sarah': 'af_sarah',
    'en-US-AndrewNeural': 'am_adam',
    'en-US-AvaNeural': 'af_bella',
}

_CF_ACCT_CACHE: dict[str, str] = {}


def _extract_json_dict(raw_text: str) -> dict | None:
    txt = (raw_text or '').strip()
    if not txt:
        return None
    if txt.startswith('```'):
        txt = re.sub(r'^```(?:json)?\s*', '', txt)
        txt = re.sub(r'\s*```$', '', txt)
    try:
        parsed = json.loads(txt)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        m = re.search(r'\{[\s\S]*\}', txt)
        if m:
            try:
                parsed = json.loads(m.group(0))
                return parsed if isinstance(parsed, dict) else None
            except ValueError:
                return None
    return None


def _resolve_cloudflare_acct_and_key(raw_token: str) -> tuple[str, str]:
    acct_id, api_key = parse_cloudflare_token(raw_token)
    if acct_id or not api_key:
        return acct_id, api_key
    tok_hash = hashlib.sha256(api_key.encode()).hexdigest()[:16]
    if tok_hash in _CF_ACCT_CACHE:
        return _CF_ACCT_CACHE[tok_hash], api_key
    try:
        r = requests.get(
            'https://api.cloudflare.com/client/v4/accounts?per_page=1',
            headers={'Authorization': f'Bearer {api_key}'},
            timeout=8,
        )
        if r.status_code == 200:
            res = (r.json() or {}).get('result') or []
            if res and res[0].get('id'):
                acct_id = str(res[0]['id']).strip()
                _CF_ACCT_CACHE[tok_hash] = acct_id
    except Exception:
        pass
    return acct_id, api_key


def _openai_compat_json(
    *,
    provider: str,
    endpoint_url: str,
    api_key: str,
    models: tuple[str, ...],
    prompt: str,
    system_prompt: str,
    cred_id: int | None = None,
    extra_headers: dict | None = None,
    timeout: int = 35,
) -> tuple[dict | None, str]:
    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json',
        **(extra_headers or {}),
    }
    for model_id in models:
        try:
            r = requests.post(
                endpoint_url,
                headers=headers,
                json={
                    'model': model_id,
                    'messages': [
                        {'role': 'system', 'content': system_prompt},
                        {'role': 'user', 'content': prompt},
                    ],
                    'temperature': 0.65,
                    'max_tokens': 3000,
                },
                timeout=timeout,
            )
            if r.status_code == 200:
                payload = r.json() or {}
                txt = (((payload.get('choices') or [{}])[0].get('message') or {}).get('content') or '')
                parsed = _extract_json_dict(txt)
                if parsed:
                    if cred_id:
                        record_credential_usage(cred_id, units=1)
                    return parsed, f'{provider}_{model_id.split("/")[-1]}'
                continue
            should_fo, is_inv = is_quota_or_auth_error(r.status_code, r.text[:200])
            if should_fo and cred_id:
                mark_credential_issue(cred_id, f'{provider} HTTP {r.status_code}: {r.text[:140]}', is_invalid=is_inv)
                return None, ''
        except Exception as exc:
            logger.info('%s LLM (%s) skipped: %s', provider, model_id, exc)
    return None, ''


def llm_pool_json(
    org,
    prompt: str,
    *,
    system_prompt: str = 'Return ONLY strict valid JSON with no markdown commentary.',
    validator=None,
) -> tuple[dict | None, str]:
    """
    Failover across `$0`-friendly LLM pool providers (`groq` -> `openrouter` -> `cloudflare_ai`)
    returning `(parsed_json, engine_tag)`.
    """
    if not org:
        return None, ''

    # 1. Groq (ultra-fast Llama 3.3 / Qwen 3)
    for cred_id, gtok, _ in get_provider_candidates(org, 'groq'):
        data, eng = _openai_compat_json(
            provider='groq',
            endpoint_url='https://api.groq.com/openai/v1/chat/completions',
            api_key=gtok,
            models=GROQ_LLM_MODELS,
            prompt=prompt,
            system_prompt=system_prompt,
            cred_id=cred_id,
        )
        if data and (validator is None or validator(data)):
            return data, eng

    # 2. OpenRouter (`:free` DeepSeek / Qwen / Llama models)
    for cred_id, otok, _ in get_provider_candidates(org, 'openrouter'):
        data, eng = _openai_compat_json(
            provider='openrouter',
            endpoint_url='https://openrouter.ai/api/v1/chat/completions',
            api_key=otok,
            models=OPENROUTER_FREE_MODELS,
            prompt=prompt,
            system_prompt=system_prompt,
            cred_id=cred_id,
            extra_headers={'HTTP-Referer': 'https://socialsync.bizentrix.com', 'X-Title': 'SocialSync AI Studio'},
        )
        if data and (validator is None or validator(data)):
            return data, eng

    # 3. Cloudflare Workers AI (`10,000` free neurons/day)
    for cred_id, ctok, _ in get_provider_candidates(org, 'cloudflare_ai'):
        acct_id, api_key = _resolve_cloudflare_acct_and_key(ctok)
        if not acct_id or not api_key:
            continue
        for cf_model in CF_LLM_MODELS:
            try:
                r = requests.post(
                    f'https://api.cloudflare.com/client/v4/accounts/{acct_id}/ai/run/{cf_model}',
                    headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
                    json={
                        'messages': [
                            {'role': 'system', 'content': system_prompt},
                            {'role': 'user', 'content': prompt},
                        ],
                        'max_tokens': 2500,
                    },
                    timeout=35,
                )
                if r.status_code == 200:
                    res_obj = (r.json() or {}).get('result') or {}
                    txt = str(res_obj.get('response') or '')
                    data = _extract_json_dict(txt)
                    if data and (validator is None or validator(data)):
                        if cred_id:
                            record_credential_usage(cred_id, units=50)
                        return data, f'cloudflare_{cf_model.split("/")[-1]}'
                    continue
                should_fo, is_inv = is_quota_or_auth_error(r.status_code, r.text[:200])
                if should_fo and cred_id:
                    mark_credential_issue(cred_id, f'Cloudflare HTTP {r.status_code}', is_invalid=is_inv)
                    break
            except Exception as exc:
                logger.info('Cloudflare LLM (%s) skipped: %s', cf_model, exc)

    return None, ''


def transcribe_audio_with_groq_whisper(org, audio_path: str) -> list[dict]:
    """
    Transcribe speech to word-level timestamps `[{'word', 'start', 'end'}]` via Groq
    `whisper-large-v3-turbo` (free tier) across pooled `groq` credentials.
    """
    if not org or not audio_path or not os.path.exists(audio_path):
        return []
    if os.path.getsize(audio_path) > 24 * 1024 * 1024:
        return []
    cands = get_provider_candidates(org, 'groq')
    if not cands:
        return []

    for cred_id, gtok, _ in cands:
        try:
            with open(audio_path, 'rb') as fp:
                r = requests.post(
                    'https://api.groq.com/openai/v1/audio/transcriptions',
                    headers={'Authorization': f'Bearer {gtok}'},
                    files={'file': (os.path.basename(audio_path), fp, 'audio/mpeg')},
                    data=[
                        ('model', 'whisper-large-v3-turbo'),
                        ('response_format', 'verbose_json'),
                        ('timestamp_granularities[]', 'word'),
                    ],
                    timeout=60,
                )
            if r.status_code == 200:
                payload = r.json() or {}
                raw_words = payload.get('words') or []
                out = []
                for w in raw_words:
                    wtok = str(w.get('word') or '').strip()
                    if not wtok:
                        continue
                    st = float(w.get('start') or 0.0)
                    en = max(st + 0.08, float(w.get('end') or st + 0.25))
                    out.append({'word': wtok, 'start': round(st, 2), 'end': round(en, 2)})
                if out and cred_id:
                    dur_units = max(10, int(round(out[-1]['end'])))
                    record_credential_usage(cred_id, units=dur_units)
                return out
            should_fo, is_inv = is_quota_or_auth_error(r.status_code, r.text[:200])
            if should_fo and cred_id:
                mark_credential_issue(cred_id, f'Groq Whisper HTTP {r.status_code}', is_invalid=is_inv)
        except Exception as exc:
            logger.info('Groq Whisper transcription skipped: %s', exc)
    return []


def fetch_cloudflare_flux_image(org, prompt: str, out_jpg: str, idx: int = 0) -> tuple[str | None, str]:
    """Generate vertical 1080x1920 AI keyframe via Cloudflare Workers AI (`@cf/black-forest-labs/flux-1-schnell`)."""
    if not org:
        return None, ''
    clean_p = re.sub(r'\s+', ' ', prompt or '').strip()[:360]
    if not clean_p:
        return None, ''
    for cred_id, ctok, _ in get_provider_candidates(org, 'cloudflare_ai'):
        acct_id, api_key = _resolve_cloudflare_acct_and_key(ctok)
        if not acct_id or not api_key:
            continue
        try:
            r = requests.post(
                f'https://api.cloudflare.com/client/v4/accounts/{acct_id}/ai/run/@cf/black-forest-labs/flux-1-schnell',
                headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
                json={'prompt': f'{clean_p}, vertical 9:16 composition', 'num_steps': 4, 'seed': 101 + idx},
                timeout=35,
            )
            if r.status_code == 200:
                ctype = (r.headers.get('content-type') or '').lower()
                raw_bytes = None
                if 'application/json' in ctype:
                    b64 = ((r.json() or {}).get('result') or {}).get('image')
                    if b64:
                        raw_bytes = base64.b64decode(b64)
                else:
                    raw_bytes = r.content
                if raw_bytes and len(raw_bytes) > 5000:
                    with Image.open(io.BytesIO(raw_bytes)) as im:
                        im.convert('RGB').resize((1080, 1920), Image.Resampling.LANCZOS).save(out_jpg, 'JPEG', quality=92)
                    if cred_id:
                        record_credential_usage(cred_id, units=120)
                    return out_jpg, 'cloudflare_flux_1'
            should_fo, is_inv = is_quota_or_auth_error(r.status_code, r.text[:200])
            if should_fo and cred_id:
                mark_credential_issue(cred_id, f'Cloudflare FLUX HTTP {r.status_code}', is_invalid=is_inv)
        except Exception as exc:
            logger.info('Cloudflare FLUX skipped: %s', exc)
    return None, ''


def fetch_freesound_audio_clip(org, query: str, out_mp3: str, *, is_music: bool = False) -> tuple[str | None, str]:
    """
    Fetch royalty-free SFX whoosh/riser or ambient beat from Freesound API v2 across pooled keys.
    Caches downloaded preview MP3 locally in temp storage to conserve daily quota.
    """
    if not org:
        return None, ''
    cands = get_provider_candidates(org, 'freesound')
    if not cands:
        return None, ''

    cache_dir = os.path.join(tempfile.gettempdir(), 'socialsync_freesound_cache')
    os.makedirs(cache_dir, exist_ok=True)
    slug = hashlib.sha256(f'{query}:{is_music}'.encode()).hexdigest()[:14]
    cached_mp3 = os.path.join(cache_dir, f'{slug}.mp3')
    if os.path.exists(cached_mp3) and os.path.getsize(cached_mp3) > 4096:
        with open(cached_mp3, 'rb') as src, open(out_mp3, 'wb') as dst:
            dst.write(src.read())
        return out_mp3, 'freesound_music' if is_music else 'freesound_sfx'

    dur_filter = 'duration:[20 TO 150]' if is_music else 'duration:[0.3 TO 2.2]'
    for cred_id, ftok, _ in cands:
        try:
            r = requests.get(
                'https://freesound.org/apiv2/search/text/',
                params={
                    'query': query,
                    'filter': f'{dur_filter} license:"Creative Commons 0"',
                    'fields': 'id,name,duration,previews',
                    'sort': 'downloads_desc',
                    'page_size': 5,
                    'token': ftok,
                },
                timeout=12,
            )
            if r.status_code != 200:
                should_fo, is_inv = is_quota_or_auth_error(r.status_code, r.text[:200])
                if should_fo and cred_id:
                    mark_credential_issue(cred_id, f'Freesound HTTP {r.status_code}', is_invalid=is_inv)
                continue
            results = (r.json() or {}).get('results') or []
            if not results and not is_music:
                r2 = requests.get(
                    'https://freesound.org/apiv2/search/text/',
                    params={'query': query, 'filter': dur_filter, 'fields': 'id,name,duration,previews', 'page_size': 3, 'token': ftok},
                    timeout=10,
                )
                if r2.status_code == 200:
                    results = (r2.json() or {}).get('results') or []
            for item in results:
                prev = (item.get('previews') or {})
                mp3_url = prev.get('preview-hq-mp3') or prev.get('preview-lq-mp3')
                if not mp3_url:
                    continue
                ar = requests.get(mp3_url, headers={'User-Agent': img_sources.UA}, timeout=20)
                if ar.status_code == 200 and len(ar.content) > 4096:
                    with open(cached_mp3, 'wb') as cf:
                        cf.write(ar.content)
                    with open(out_mp3, 'wb') as of:
                        of.write(ar.content)
                    if cred_id:
                        record_credential_usage(cred_id, units=1)
                    return out_mp3, 'freesound_music' if is_music else 'freesound_sfx'
        except Exception as exc:
            logger.info('Freesound fetch skipped: %s', exc)
    return None, ''


def sarvam_tts_audio(org, text: str, out_mp3: str, voice: str = 'sarvam_anushka', ffmpeg_exe: str | None = None) -> tuple[bool, str]:
    """Generate Indian-English / Tamil / Hindi natural speech via Sarvam AI `bulbul:v2`."""
    if not org or not text.strip():
        return False, ''
    cands = get_provider_candidates(org, 'sarvam')
    if not cands:
        return False, ''
    speaker, lang = SARVAM_VOICE_MAP.get(voice, ('anushka', 'en-IN'))
    for cred_id, stok, _ in cands:
        try:
            r = requests.post(
                'https://api.sarvam.ai/text-to-speech',
                headers={'api-subscription-key': stok, 'Content-Type': 'application/json'},
                json={
                    'inputs': [text[:490]],
                    'target_language_code': lang,
                    'speaker': speaker,
                    'model': 'bulbul:v2',
                    'pitch': 0.0,
                    'pace': 1.05,
                    'loudness': 1.2,
                    'enable_preprocessing': True,
                },
                timeout=30,
            )
            if r.status_code == 200:
                audios = (r.json() or {}).get('audios') or []
                if audios:
                    raw_wav = base64.b64decode(audios[0])
                    wav_tmp = f'{out_mp3}.wav'
                    with open(wav_tmp, 'wb') as wf:
                        wf.write(raw_wav)
                    if ffmpeg_exe:
                        proc = subprocess.run(
                            [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-i', wav_tmp, '-c:a', 'libmp3lame', '-b:a', '128k', out_mp3],
                            capture_output=True,
                            timeout=25,
                        )
                        try:
                            os.remove(wav_tmp)
                        except OSError:
                            pass
                        if proc.returncode == 0 and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 256:
                            if cred_id:
                                record_credential_usage(cred_id, units=len(text))
                            return True, 'sarvam_tts'
                    else:
                        with open(out_mp3, 'wb') as mf:
                            mf.write(raw_wav)
                        if cred_id:
                            record_credential_usage(cred_id, units=len(text))
                        return True, 'sarvam_tts'
                continue
            should_fo, is_inv = is_quota_or_auth_error(r.status_code, r.text[:200])
            if should_fo and cred_id:
                mark_credential_issue(cred_id, f'Sarvam HTTP {r.status_code}', is_invalid=is_inv)
        except Exception as exc:
            logger.info('Sarvam TTS skipped: %s', exc)
    return False, ''


def kokoro_hf_tts_audio(org, text: str, out_mp3: str, voice: str = 'kokoro_adam', ffmpeg_exe: str | None = None) -> tuple[bool, str]:
    """Generate natural human speech via Hugging Face `hexgrad/Kokoro-TTS` ZeroGPU Space ($0)."""
    if not text.strip() or not ffmpeg_exe:
        return False, ''
    from .reel_generator import _gradio_call_with_failover, _gradio_headers

    hf_cands = get_hf_candidates(org) if org else []
    kokoro_voice = KOKORO_VOICE_MAP.get(voice, 'am_adam')
    for host, endpoint, payload in (
        ('https://hexgrad-kokoro-tts.hf.space', '/generate_first', {'text': text[:480], 'voice': kokoro_voice, 'speed': 1.06}),
        ('https://hexgrad-kokoro-tts.hf.space', '/predict', {'text': text[:480], 'voice': kokoro_voice, 'speed': 1.06}),
    ):
        try:
            media_url, used_tok, _ = _gradio_call_with_failover(
                host,
                endpoint,
                payload,
                hf_candidates=hf_cands,
                timeout_sec=30,
                gpu_cost_sec=2,
            )
            if media_url:
                ar = requests.get(media_url, headers=_gradio_headers(used_tok, media_url), timeout=20)
                if ar.status_code == 200 and len(ar.content) > 2048:
                    wav_tmp = f'{out_mp3}.kokoro.wav'
                    with open(wav_tmp, 'wb') as wf:
                        wf.write(ar.content)
                    proc = subprocess.run(
                        [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-i', wav_tmp, '-c:a', 'libmp3lame', '-b:a', '128k', out_mp3],
                        capture_output=True,
                        timeout=25,
                    )
                    try:
                        os.remove(wav_tmp)
                    except OSError:
                        pass
                    if proc.returncode == 0 and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 256:
                        return True, 'kokoro_hf_tts'
        except Exception as exc:
            logger.info('Kokoro HF TTS (%s) skipped: %s', endpoint, exc)
    return False, ''


def animate_liveportrait_hf(org, face_img_path: str, out_mp4: str, hf_candidates: list | None = None, scene_idx: int = 0) -> tuple[str | None, str]:
    """
    Subtly animate a selected Google Photos person portrait via Hugging Face ZeroGPU
    (`KwaiVGI/LivePortrait`) so opening/CTA scenes have lifelike facial expression & blinking.
    """
    if not face_img_path or not os.path.exists(face_img_path):
        return None, ''
    from .reel_generator import _gradio_call_with_failover, _gradio_headers

    cands = hf_candidates if hf_candidates is not None else (get_hf_candidates(org) if org else [])
    try:
        media_url, used_tok, _ = _gradio_call_with_failover(
            'https://kwaivgi-liveportrait.hf.space',
            '/gpu_wrapped_execute_video',
            {'flag_relative_motion': True, 'flag_do_crop': True, 'flag_pasteback': True},
            upload_image_path=face_img_path,
            upload_param_name='source_image_input',
            hf_candidates=cands,
            scene_idx=scene_idx,
            timeout_sec=55,
            gpu_cost_sec=12,
        )
        if media_url:
            vr = requests.get(media_url, headers=_gradio_headers(used_tok, media_url), timeout=35)
            if vr.status_code == 200 and len(vr.content) > 20_000 and b'ftyp' in vr.content[:64]:
                with open(out_mp4, 'wb') as out:
                    out.write(vr.content)
                return out_mp4, 'hf_liveportrait'
    except Exception as exc:
        logger.info('HF LivePortrait skipped cleanly: %s', exc)
    return None, ''


def fetch_youtube_viral_trends(org, *, query: str = '', region_code: str = 'IN', max_results: int = 8) -> list[dict]:
    """
    Pull live high-velocity YouTube videos/Shorts from YouTube Data API v3 (`youtube` pool credentials)
    preserving the strict "No source link, no topic" contract.
    """
    if not org:
        return []
    cands = get_provider_candidates(org, 'youtube')
    if not cands:
        return []

    for cred_id, ykey, _ in cands:
        try:
            items: list[dict] = []
            if query.strip():
                sr = requests.get(
                    'https://www.googleapis.com/youtube/v3/search',
                    params={
                        'part': 'snippet',
                        'q': f'{query.strip()} shorts OR tech',
                        'type': 'video',
                        'order': 'viewCount',
                        'regionCode': region_code,
                        'maxResults': min(12, max_results),
                        'key': ykey,
                    },
                    timeout=10,
                )
                if sr.status_code != 200:
                    should_fo, is_inv = is_quota_or_auth_error(sr.status_code, sr.text[:200])
                    if should_fo and cred_id:
                        mark_credential_issue(cred_id, f'YouTube HTTP {sr.status_code}', is_invalid=is_inv)
                    continue
                vid_ids = [((x.get('id') or {}).get('videoId') or '') for x in (sr.json() or {}).get('items') or []]
                vid_ids = [v for v in vid_ids if v]
                if vid_ids:
                    vr = requests.get(
                        'https://www.googleapis.com/youtube/v3/videos',
                        params={'part': 'snippet,statistics', 'id': ','.join(vid_ids[:10]), 'key': ykey},
                        timeout=10,
                    )
                    items = (vr.json() or {}).get('items') or [] if vr.status_code == 200 else []
            else:
                vr = requests.get(
                    'https://www.googleapis.com/youtube/v3/videos',
                    params={
                        'part': 'snippet,statistics',
                        'chart': 'mostPopular',
                        'regionCode': region_code,
                        'maxResults': min(12, max_results),
                        'key': ykey,
                    },
                    timeout=10,
                )
                if vr.status_code != 200:
                    should_fo, is_inv = is_quota_or_auth_error(vr.status_code, vr.text[:200])
                    if should_fo and cred_id:
                        mark_credential_issue(cred_id, f'YouTube HTTP {vr.status_code}', is_invalid=is_inv)
                    continue
                items = (vr.json() or {}).get('items') or []

            out = []
            for v in items:
                vid = (v.get('id') or '') if isinstance(v.get('id'), str) else ((v.get('id') or {}).get('videoId') or '')
                snip = v.get('snippet') or {}
                stats = v.get('statistics') or {}
                title = (snip.get('title') or '').strip()
                if not vid or not title:
                    continue
                views = int(stats.get('viewCount') or 0)
                likes = int(stats.get('likeCount') or 0)
                link = f'https://www.youtube.com/watch?v={vid}'
                out.append({
                    'title': title,
                    'link': link,
                    'summary': f"{snip.get('channelTitle') or 'YouTube'} · {views:,} views · {likes:,} likes. {(snip.get('description') or '')[:300]}".strip(),
                    'source': f"YouTube ({snip.get('channelTitle') or 'Trending'})",
                    'category': 'youtube',
                    'published': 0.0,
                    'tech_points': min(150, max(10, views // 5000)),
                })
            if out and cred_id:
                record_credential_usage(cred_id, units=100)
            return out
        except Exception as exc:
            logger.info('YouTube Data v3 trends skipped: %s', exc)
    return []
