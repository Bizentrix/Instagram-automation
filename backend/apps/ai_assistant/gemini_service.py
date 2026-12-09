import concurrent.futures
import json
import mimetypes
import os
from pathlib import Path
import time

from django.conf import settings
from django.core.files.storage import default_storage
from google import genai
from google.genai import errors, types

_LAST_GEMINI_FAILURE = 0
_CIRCUIT_COOLDOWN_SECONDS = 60
_GEMINI_TIMEOUT_SECONDS = 2.5


class GeminiConfigError(Exception):
    """Raised when GEMINI_API_KEY is missing or invalid."""


class GeminiRateLimitError(Exception):
    """Raised when Gemini API returns a quota / 429 rate-limit error."""


class GeminiServiceError(Exception):
    """Raised when Gemini API fails or returns unparseable output."""


def _gemini_configured() -> bool:
    """True when Gemini should be used. Without a key we use the built-in local AI (unless disabled)."""
    api_key = getattr(settings, 'GEMINI_API_KEY', None)
    if api_key is None:
        api_key = os.getenv('GEMINI_API_KEY', '')
    api_key = str(api_key).strip()
    if not getattr(settings, 'AI_LOCAL_FALLBACK', True):
        return bool(api_key and not api_key.startswith('your_'))
    return bool(api_key and not api_key.startswith('your_'))


def get_gemini_client():
    api_key = getattr(settings, 'GEMINI_API_KEY', None)
    if api_key is None:
        api_key = os.getenv('GEMINI_API_KEY', '')
    api_key = str(api_key).strip()
    if not api_key or api_key.startswith('your_'):
        raise GeminiConfigError(
            'GEMINI_API_KEY is not configured in backend/.env. Set a valid Google Gemini API key to generate AI captions.'
        )
    return genai.Client(api_key=api_key)


FLASH_MODELS = [
    os.getenv('GEMINI_MODEL', '').strip() or 'gemini-2.5-flash',
    'gemini-2.0-flash',
]
# Remove duplicates while preserving priority order
FLASH_MODELS = list(dict.fromkeys([m for m in FLASH_MODELS if m]))


def _fast_config(config=None):
    """Turn off 'thinking' so captions/replies come back in ~2s instead of ~60s."""
    try:
        tc = types.ThinkingConfig(thinking_budget=0)
        if config is None:
            return types.GenerateContentConfig(thinking_config=tc)
        if getattr(config, 'thinking_config', None) is None:
            config.thinking_config = tc
    except Exception:
        pass
    return config


def _shrink_image_part(part):
    """Downscale large images to 768px JPEG so uploads to Gemini are small and fast."""
    try:
        import io
        from PIL import Image
        blob = getattr(part, 'inline_data', None)
        if not blob or not (blob.mime_type or '').startswith('image/'):
            return part
        im = Image.open(io.BytesIO(blob.data))
        if max(im.size) <= 768 and len(blob.data) < 300_000:
            return part
        im = im.convert('RGB')
        im.thumbnail((768, 768))
        buf = io.BytesIO()
        im.save(buf, format='JPEG', quality=82)
        return types.Part.from_bytes(data=buf.getvalue(), mime_type='image/jpeg')
    except Exception:
        return part


def _call_gemini_with_fallback(client, contents, config=None):
    global _LAST_GEMINI_FAILURE
    now = time.time()
    if getattr(settings, 'AI_LOCAL_FALLBACK', True):
        if now - _LAST_GEMINI_FAILURE < _CIRCUIT_COOLDOWN_SECONDS:
            raise GeminiServiceError('Gemini API is temporarily cooling down after recent outage. Using fast built-in engine.')

    config = _fast_config(config)
    if isinstance(contents, list):
        contents = [_shrink_image_part(c) if not isinstance(c, str) else c for c in contents]

    def _execute():
        for model_name in FLASH_MODELS:
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:
                msg = str(exc).lower()
                if '404' in msg or '503' in msg or '504' in msg or 'unavailable' in msg or 'not_found' in msg:
                    continue
                raise exc
        raise GeminiServiceError('All Gemini candidate models returned unavailable.')

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(_execute)
            return future.result(timeout=_GEMINI_TIMEOUT_SECONDS)
    except concurrent.futures.TimeoutError:
        _LAST_GEMINI_FAILURE = time.time()
        raise GeminiServiceError(f'Gemini call exceeded {_GEMINI_TIMEOUT_SECONDS}s deadline.')
    except Exception as exc:
        _LAST_GEMINI_FAILURE = time.time()
        raise exc


def _strip_code_fence(text):
    clean = (text or '').strip()
    if clean.startswith('```json'):
        clean = clean[7:]
    elif clean.startswith('```'):
        clean = clean[3:]
    if clean.endswith('```'):
        clean = clean[:-3]
    return clean.strip()


def _is_rate_limit_error(exc):
    code = getattr(exc, 'code', None) or getattr(exc, 'status_code', None)
    if code == 429:
        return True
    msg = str(exc).lower()
    return any(tok in msg for tok in ('429', 'resource_exhausted', 'rate limit', 'quota exceeded', 'too many requests'))


def _read_storage_url_bytes(url_or_path, max_bytes=4 * 1024 * 1024):
    """Safely read image/frame bytes from local MEDIA_ROOT or configured storage without SSRF."""
    if not url_or_path:
        return None, None

    raw = str(url_or_path).strip()
    media_url = getattr(settings, 'MEDIA_URL', '/media/')
    rel_path = ''
    if raw.startswith(media_url):
        rel_path = raw[len(media_url):].lstrip('/')
    elif raw.startswith('/') and f'/{media_url.strip("/")}/' in raw:
        rel_path = raw.split(f'/{media_url.strip("/")}/', 1)[1].lstrip('/')
    elif '://' not in raw:
        rel_path = raw.lstrip('/')

    if not rel_path or '..' in Path(rel_path).parts:
        return None, None

    media_root = Path(settings.MEDIA_ROOT).resolve()
    candidate = (media_root / rel_path).resolve()
    if candidate.is_file() and (media_root in candidate.parents or candidate == media_root):
        mime = mimetypes.guess_type(str(candidate))[0] or 'image/jpeg'
        data = candidate.read_bytes()[:max_bytes]
        return data, mime

    try:
        if default_storage.exists(rel_path):
            with default_storage.open(rel_path, 'rb') as fp:
                data = fp.read(max_bytes)
            mime = mimetypes.guess_type(rel_path)[0] or 'image/jpeg'
            return data, mime
    except Exception:
        pass
    return None, None


def collect_media_parts(media_asset=None, media_url='', direct_file=None):
    """Build Gemini multimodal image/frame Parts from a MediaAsset, local media URL, or uploaded file."""
    parts = []
    if direct_file is not None:
        raw = direct_file.read(4 * 1024 * 1024)
        mime = (getattr(direct_file, 'content_type', '') or 'image/jpeg').split(';')[0].strip()
        if raw and mime.startswith('image/'):
            parts.append(types.Part.from_bytes(data=raw, mime_type=mime))
        return parts

    if media_asset is not None:
        if media_asset.file_type == 'video':
            frame_urls = list(media_asset.frames or [])[:3]
            for furl in frame_urls:
                raw, mime = _read_storage_url_bytes(furl)
                if raw and mime and mime.startswith('image/'):
                    parts.append(types.Part.from_bytes(data=raw, mime_type=mime))
            if not parts and media_asset.thumbnail:
                raw, mime = _read_storage_url_bytes(media_asset.thumbnail.name)
                if raw:
                    parts.append(types.Part.from_bytes(data=raw, mime_type=mime or 'image/jpeg'))
        else:
            raw, mime = None, None
            if media_asset.file:
                try:
                    with media_asset.file.open('rb') as fp:
                        raw = fp.read(4 * 1024 * 1024)
                    mime = media_asset.mime_type or mimetypes.guess_type(media_asset.filename)[0] or 'image/jpeg'
                except Exception:
                    raw, mime = _read_storage_url_bytes(media_asset.file.url)
            if raw and mime and mime.startswith('image/'):
                parts.append(types.Part.from_bytes(data=raw, mime_type=mime))
        return parts[:5]


def _handle_gemini_exception(exc, default_message='Gemini API request failed.'):
    if isinstance(exc, GeminiServiceError) or isinstance(exc, GeminiRateLimitError) or isinstance(exc, GeminiConfigError):
        raise exc
    if isinstance(exc, json.JSONDecodeError):
        raise GeminiServiceError('Gemini returned an unexpected response format. Please try again.') from exc
    if isinstance(exc, errors.APIError):
        if _is_rate_limit_error(exc):
            raise GeminiRateLimitError('Gemini API rate limit exceeded. Please wait a moment and try again.') from exc
        raise GeminiServiceError(f"Gemini API error: {exc}") from exc
    if _is_rate_limit_error(exc):
        raise GeminiRateLimitError('Gemini API rate limit exceeded. Please wait a moment and try again.') from exc
    raise GeminiServiceError(f"{default_message}: {exc}") from exc


def _normalize_insight_items(raw_items, *, default_category='content'):
    normalized = []
    if not isinstance(raw_items, list):
        return normalized
    for item in raw_items:
        if isinstance(item, str):
            text = item.strip()
            if text:
                normalized.append({
                    'title': text[:80],
                    'desc': text,
                    'delta': '',
                    'category': default_category,
                    'impact': 'high',
                })
            continue
        if not isinstance(item, dict):
            continue
        title = (item.get('title') or '').strip()
        desc = (item.get('desc') or item.get('description') or '').strip()
        if not title and not desc:
            continue
        cat_raw = (item.get('category') or default_category).strip().lower()
        category = 'timing' if 'time' in cat_raw or 'timing' in cat_raw or 'cadence' in cat_raw else 'content'
        imp_raw = (item.get('impact') or item.get('priority') or 'high').strip().lower()
        impact = 'high' if 'high' in imp_raw else 'medium'
        normalized.append({
            'title': title or desc[:72],
            'desc': desc or title,
            'delta': str(item.get('delta') or '').strip(),
            'category': category,
            'impact': impact,
        })
    return normalized


def _normalize_recommendations(raw_recs):
    normalized = []
    if not isinstance(raw_recs, list):
        return normalized
    for item in raw_recs:
        if isinstance(item, str):
            text = item.strip()
            if text:
                normalized.append({
                    'title': text[:80],
                    'desc': text,
                    'priority': 'high',
                    'impact': 'high',
                    'category': 'content',
                })
            continue
        if not isinstance(item, dict):
            continue
        title = (item.get('title') or item.get('action') or '').strip()
        desc = (item.get('desc') or item.get('description') or item.get('rationale') or '').strip()
        if not title and not desc:
            continue
        prio_raw = (item.get('priority') or item.get('impact') or 'high').strip().lower()
        priority = 'high' if 'high' in prio_raw else 'medium'
        cat_raw = (item.get('category') or 'content').strip().lower()
        category = 'timing' if 'time' in cat_raw or 'timing' in cat_raw or 'cadence' in cat_raw else 'content'
        normalized.append({
            'title': title or desc[:80],
            'desc': desc or title,
            'priority': priority,
            'impact': priority,
            'category': category,
        })
    return normalized


def _normalize_content_ideas(raw_ideas):
    normalized = []
    if not isinstance(raw_ideas, list):
        return normalized
    for idx, item in enumerate(raw_ideas, start=1):
        if not isinstance(item, dict):
            continue
        title = (item.get('title') or '').strip()
        hook = (item.get('hook') or item.get('caption_draft') or '').strip()
        if not title and not hook:
            continue
        imp_raw = (item.get('impact') or 'High').strip().lower()
        cat_raw = (item.get('category') or 'Content Strategy').strip()
        normalized.append({
            'id': item.get('id') or idx,
            'title': title or f'Content Idea #{idx}',
            'format': (item.get('format') or 'Reel (9:16 • 30s)').strip(),
            'hook': hook or title,
            'caption_draft': (item.get('caption_draft') or hook or title).strip(),
            'expectedLift': (item.get('expectedLift') or item.get('expected_lift') or item.get('predicted_reach') or 'Estimated Lift').strip(),
            'category': cat_raw,
            'impact': 'high' if 'high' in imp_raw else 'medium',
        })
    return normalized

    if media_url:
        raw, mime = _read_storage_url_bytes(media_url)
        if raw and mime and mime.startswith('image/'):
            parts.append(types.Part.from_bytes(data=raw, mime_type=mime))

    return parts[:5]


def _handle_gemini_exception(exc, default_message='Gemini API request failed.'):
    if isinstance(exc, GeminiServiceError) or isinstance(exc, GeminiRateLimitError) or isinstance(exc, GeminiConfigError):
        raise exc
    if isinstance(exc, json.JSONDecodeError):
        raise GeminiServiceError('Gemini returned an unexpected response format. Please try again.') from exc
    if isinstance(exc, errors.APIError):
        if _is_rate_limit_error(exc):
            raise GeminiRateLimitError('Gemini API rate limit exceeded. Please wait a moment and try again.') from exc
        raise GeminiServiceError(f"Gemini API error: {exc}") from exc
    if _is_rate_limit_error(exc):
        raise GeminiRateLimitError('Gemini API rate limit exceeded. Please wait a moment and try again.') from exc
    raise GeminiServiceError(f"{default_message}: {exc}") from exc


def _normalize_insight_items(raw_items, *, default_category='content'):
    normalized = []
    if not isinstance(raw_items, list):
        return normalized
    for item in raw_items:
        if isinstance(item, str):
            text = item.strip()
            if text:
                normalized.append({
                    'title': text[:80],
                    'desc': text,
                    'delta': '',
                    'category': default_category,
                    'impact': 'high',
                })
            continue
        if not isinstance(item, dict):
            continue
        title = (item.get('title') or '').strip()
        desc = (item.get('desc') or item.get('description') or '').strip()
        if not title and not desc:
            continue
        cat_raw = (item.get('category') or default_category).strip().lower()
        category = 'timing' if 'time' in cat_raw or 'timing' in cat_raw or 'cadence' in cat_raw else 'content'
        imp_raw = (item.get('impact') or item.get('priority') or 'high').strip().lower()
        impact = 'high' if 'high' in imp_raw else 'medium'
        normalized.append({
            'title': title or desc[:72],
            'desc': desc or title,
            'delta': str(item.get('delta') or '').strip(),
            'category': category,
            'impact': impact,
        })
    return normalized


def _normalize_recommendations(raw_recs):
    normalized = []
    if not isinstance(raw_recs, list):
        return normalized
    for item in raw_recs:
        if isinstance(item, str):
            text = item.strip()
            if text:
                normalized.append({
                    'title': text[:80],
                    'desc': text,
                    'priority': 'high',
                    'impact': 'high',
                    'category': 'content',
                })
            continue
        if not isinstance(item, dict):
            continue
        title = (item.get('title') or item.get('action') or '').strip()
        desc = (item.get('desc') or item.get('description') or item.get('rationale') or '').strip()
        if not title and not desc:
            continue
        prio_raw = (item.get('priority') or item.get('impact') or 'high').strip().lower()
        priority = 'high' if 'high' in prio_raw else 'medium'
        cat_raw = (item.get('category') or 'content').strip().lower()
        category = 'timing' if 'time' in cat_raw or 'timing' in cat_raw or 'cadence' in cat_raw else 'content'
        normalized.append({
            'title': title or desc[:80],
            'desc': desc or title,
            'priority': priority,
            'impact': priority,
            'category': category,
        })
    return normalized


def _normalize_content_ideas(raw_ideas):
    normalized = []
    if not isinstance(raw_ideas, list):
        return normalized
    for idx, item in enumerate(raw_ideas, start=1):
        if not isinstance(item, dict):
            continue
        title = (item.get('title') or '').strip()
        hook = (item.get('hook') or item.get('caption_draft') or '').strip()
        if not title and not hook:
            continue
        imp_raw = (item.get('impact') or 'High').strip().lower()
        cat_raw = (item.get('category') or 'Content Strategy').strip()
        normalized.append({
            'id': item.get('id') or idx,
            'title': title or f'Content Idea #{idx}',
            'format': (item.get('format') or 'Reel (9:16 • 30s)').strip(),
            'hook': hook or title,
            'caption_draft': (item.get('caption_draft') or hook or title).strip(),
            'expectedLift': (item.get('expectedLift') or item.get('expected_lift') or item.get('predicted_reach') or 'Estimated Lift').strip(),
            'category': cat_raw,
            'impact': 'high' if 'high' in imp_raw else 'medium',
        })
    return normalized


def generate_ai_captions(
    topic='',
    tone='Viral Hook',
    platform='Instagram Reel',
    brand_voice='',
    brand_voice_settings=None,
    media_parts=None,
    media_kind='',
    seed=None,
):
    if not _gemini_configured():
        if not getattr(settings, 'AI_LOCAL_FALLBACK', True):
            raise GeminiConfigError(
                'GEMINI_API_KEY is not configured in backend/.env. Set a valid Google Gemini API key to generate AI captions.'
            )
        from .local_ai import local_captions
        return local_captions(topic=topic, tone=tone, platform=platform, brand_voice_settings=brand_voice_settings, media_kind=media_kind, seed=seed)

    # If Gemini is cooling down and local fallback is enabled, fall back instantly without latency
    global _LAST_GEMINI_FAILURE
    if getattr(settings, 'AI_LOCAL_FALLBACK', True) and (time.time() - _LAST_GEMINI_FAILURE < _CIRCUIT_COOLDOWN_SECONDS):
        from .local_ai import local_captions
        return local_captions(topic=topic, tone=tone, platform=platform, brand_voice_settings=brand_voice_settings, media_kind=media_kind, seed=seed)

    try:
        client = get_gemini_client()
    except GeminiConfigError:
        if not getattr(settings, 'AI_LOCAL_FALLBACK', True):
            raise
        from .local_ai import local_captions
        return local_captions(topic=topic, tone=tone, platform=platform, brand_voice_settings=brand_voice_settings, media_kind=media_kind, seed=seed)
    except Exception:
        if not getattr(settings, 'AI_LOCAL_FALLBACK', True):
            raise
        from .local_ai import local_captions
        return local_captions(topic=topic, tone=tone, platform=platform, brand_voice_settings=brand_voice_settings, media_kind=media_kind, seed=seed)

    bvs = brand_voice_settings or {}
    voice_prompt = bvs.get('brand_prompt') or brand_voice or 'Decisive, clear, modern agency voice'
    audience = bvs.get('target_audience') or ''
    cta_style = bvs.get('cta_style') or ''
    emoji_usage = bvs.get('emoji_usage') or 'moderate'
    banned = ', '.join(bvs.get('banned_words') or [])
    default_tags = ' '.join(bvs.get('default_hashtags') or [])

    visual_note = (
        f"You have been provided {len(media_parts)} visual image/video frame(s) of the creative. "
        "Describe specific visual details you observe in the hook and body copy so it directly matches the creative."
        if media_parts
        else "No visual asset was attached; craft copy around the brief below."
    )

    prompt = f"""
You are an expert social media growth strategist and copywriter.
{visual_note}

BrandVoiceSettings:
- Brand Voice Prompt: {voice_prompt}
- Default Voice Tone: {bvs.get('tone') or tone}
- Target Audience: {audience or 'General social audience'}
- CTA Style: {cta_style or 'Engaging conversation or save CTA'}
- Emoji Usage: {emoji_usage}
- Banned Words (NEVER use): {banned or 'None'}
- Preferred Default Hashtags to weave in where relevant: {default_tags or 'None'}

Request Details:
- Platform: {platform}
- Selected Tone: {tone}
- Topic / Brief: {topic or 'Engaging social post highlighting what is shown in the visual.'}

Generate 3 distinct variations tailored to the selected tone and platform.
Return STRICTLY valid JSON (no markdown fences) formatted as:
{{
  "variations": [
    {{
      "tone": "{tone}",
      "viral_score": 94,
      "caption": "Scroll-stopping hook + body + CTA",
      "hashtags": ["#TagOne", "#TagTwo", "#TagThree", "#TagFour"]
    }}
  ]
}}
Every viral_score must be an integer 1-100 and hashtags an array of 4-6 clean hashtags starting with #.
""".strip()

    contents = [prompt]
    if media_parts:
        contents.extend(media_parts)

    try:
        response = _call_gemini_with_fallback(
            client=client,
            contents=contents,
            config=types.GenerateContentConfig(response_mime_type='application/json'),
        )
        raw_text = _strip_code_fence(getattr(response, 'text', '') or '')
        parsed = json.loads(raw_text)
    except Exception as exc:
        if not getattr(settings, 'AI_LOCAL_FALLBACK', True):
            _handle_gemini_exception(exc, 'Gemini caption generation failed')
        from .local_ai import local_captions
        return local_captions(topic=topic, tone=tone, platform=platform, brand_voice_settings=brand_voice_settings, media_kind=media_kind, seed=seed)

    raw_list = parsed.get('variations') if isinstance(parsed, dict) else parsed
    if isinstance(parsed, dict) and not raw_list and parsed.get('caption'):
        raw_list = [parsed]
    if not isinstance(raw_list, list) or not raw_list:
        raise GeminiServiceError('Gemini did not return caption variations.')

    normalized = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        cap = (item.get('caption') or '').strip()
        if not cap:
            continue
        raw_score = item.get('viral_score') or item.get('score') or 88
        try:
            score_val = max(1, min(100, int(raw_score)))
        except (TypeError, ValueError):
            score_val = 88
        tags = item.get('hashtags') or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split() if t.strip()]
        clean_tags = [f"#{str(t).lstrip('#')}" for t in tags if str(t).strip()]
        normalized.append({
            'tone': item.get('tone') or tone,
            'score': score_val,
            'viral_score': score_val,
            'caption': cap,
            'hashtags': clean_tags,
        })

    if not normalized:
        raise GeminiServiceError('Gemini returned empty captions. Please retry.')
    return normalized


def generate_comment_reply(
    comment_text,
    brand_voice='',
    brand_voice_settings=None,
    post_title='',
    author_name='',
    sentiment='',
):
    if not _gemini_configured():
        if not getattr(settings, 'AI_LOCAL_FALLBACK', True):
            raise GeminiConfigError(
                'GEMINI_API_KEY is not configured in backend/.env. Set a valid Google Gemini API key to generate AI replies.'
            )
        from .local_ai import local_reply
        return local_reply(comment_text, author_name=author_name, sentiment=sentiment, post_title=post_title)
    client = get_gemini_client()
    bvs = brand_voice_settings or {}
    voice_prompt = bvs.get('brand_prompt') or brand_voice or 'Warm, authoritative, concise and polite'
    tone = bvs.get('tone') or 'Helpful Brand Assistant'
    cta = bvs.get('cta_style') or 'Natural follow-up'
    emoji = bvs.get('emoji_usage') or 'moderate'
    banned = ', '.join(bvs.get('banned_words') or [])

    context_lines = [
        f"Brand Voice: {voice_prompt}",
        f"Tone: {tone}",
        f"CTA Style: {cta}",
        f"Emoji Usage: {emoji}",
        f"Banned Words (never use): {banned or 'None'}",
    ]
    if post_title:
        context_lines.append(f"Post Context: {post_title}")
    if author_name:
        context_lines.append(f"Commenter: {author_name}")
    if sentiment:
        context_lines.append(f"Detected Sentiment: {sentiment}")

    prompt = (
        "You are an automated community assistant for a brand on social media.\n"
        + "\n".join(context_lines)
        + f'\nUser Comment: "{comment_text}"\n\n'
        "Generate a single ready-to-post, natural, on-brand public reply in under 45 words. Return only the reply text."
    )
    try:
        response = _call_gemini_with_fallback(
            client=client,
            contents=prompt,
        )
        reply = (response.text or '').strip().strip('"')
        if not reply:
            raise GeminiServiceError('Gemini returned an empty reply.')
        return reply
    except Exception as exc:
        _handle_gemini_exception(exc, 'Gemini reply generation failed')


def classify_comment_sentiment(comment_text: str) -> str:
    """
    Classify an incoming social media comment via Gemini into one of:
    'positive', 'inquiry', 'spam', 'neutral'.
    """
    clean_text = (comment_text or '').strip()
    if not clean_text:
        return 'neutral'

    if not _gemini_configured():
        if not getattr(settings, 'AI_LOCAL_FALLBACK', True):
            raise GeminiConfigError(
                'GEMINI_API_KEY is not configured in backend/.env. Set a valid Google Gemini API key to classify sentiment.'
            )
        from .local_ai import local_sentiment
        return local_sentiment(clean_text)
    client = get_gemini_client()
    prompt = f"""
Classify the following social media comment into EXACTLY ONE category from:
- positive (praise, compliments, excitement, gratitude)
- inquiry (questions about pricing, specs, plans, how-to, availability, links, or leads)
- spam (crypto/forex scams, promotional spam links like t.me/wa.me, bot solicitation)
- neutral (general remarks, tags, or statements that are neither positive, inquiry, nor spam)

Comment: "{clean_text}"

Return STRICTLY valid JSON (no markdown fences):
{{"sentiment": "positive|inquiry|spam|neutral"}}
""".strip()

    try:
        response = _call_gemini_with_fallback(
            client=client,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type='application/json'),
        )
        raw_text = _strip_code_fence(getattr(response, 'text', '') or '')
        parsed = json.loads(raw_text)
        label = str((parsed or {}).get('sentiment') or 'neutral').strip().lower()
    except Exception as exc:
        _handle_gemini_exception(exc, 'Gemini sentiment classification failed')

    if label in ('positive', 'inquiry', 'spam', 'neutral'):
        return label
    if 'spam' in label or 'scam' in label:
        return 'spam'
    if 'inquir' in label or 'question' in label:
        return 'inquiry'
    if 'pos' in label:
        return 'positive'
    return 'neutral'


def generate_analytics_insights(analytics_context: dict, brand_voice_settings: dict | None = None) -> dict:
    """
    Send aggregated PostgreSQL analytics context to Gemini and return structured JSON containing:
    - positive_momentum
    - bottlenecks
    - recommendations (content strategy recommendations)
    - content_ideas (actionable next-week post ideas)
    """
    if not _gemini_configured():
        if not getattr(settings, 'AI_LOCAL_FALLBACK', True):
            raise GeminiConfigError('GEMINI_API_KEY is not configured.')
        from .local_ai import local_insights
        return local_insights(analytics_context or {})
    client = get_gemini_client()
    bvs = brand_voice_settings or {}
    voice_prompt = bvs.get('brand_prompt') or 'Data-driven modern social strategy voice'
    audience = bvs.get('target_audience') or 'Core brand audience'

    prompt = f"""
You are a senior social media analytics strategist analyzing real performance data for an organization.

Brand Context:
- Brand Voice: {voice_prompt}
- Target Audience: {audience}
- Default Tone: {bvs.get('tone') or 'Engaging'}

Aggregated Analytics Data (JSON):
{json.dumps(analytics_context, indent=2)}

Instructions:
1. Ground every insight strictly in the metrics, post counts, format breakdown, top posts, comments sentiment, and audience peak hours above. Never fabricate fake historical metric percentages; if post_count is 0, clearly note there are zero synced snapshots in this date window and give practical baseline launch recommendations for the connected channel(s).
2. Return STRICTLY valid JSON (no markdown code fences) with this exact structure:
{{
  "positive_momentum": [
    {{
      "title": "Short headline (max 8 words)",
      "desc": "Concrete observation citing the real metrics or channel activity.",
      "delta": "Short metric tag e.g. '+18% engagement' or '3.4% ER'",
      "category": "content|timing",
      "impact": "high|medium"
    }}
  ],
  "bottlenecks": [
    {{
      "title": "Short bottleneck headline",
      "desc": "Specific drop, gap, or missed optimization opportunity supported by the data.",
      "delta": "Short lag indicator e.g. '0 saves' or '-12% reach'",
      "category": "content|timing",
      "impact": "high|medium"
    }}
  ],
  "recommendations": [
    {{
      "title": "Strategic action headline",
      "desc": "Clear, actionable recommendation aligned with Brand Voice and peak slots.",
      "priority": "high|medium",
      "category": "content|timing"
    }}
  ],
  "content_ideas": [
    {{
      "id": 1,
      "title": "Post concept title",
      "format": "Reel (9:16 • 30s) or Carousel (4:5)",
      "hook": "Scroll-stopping opening hook line",
      "caption_draft": "Ready-to-use opening hook + 1 sentence CTA",
      "expectedLift": "Projected outcome e.g. '+25% Reach potential'",
      "category": "Content Strategy",
      "impact": "high|medium"
    }}
  ]
}}
Provide 2-3 items each for positive_momentum, bottlenecks, recommendations, and 3 items for content_ideas.
""".strip()

    try:
        response = _call_gemini_with_fallback(
            client=client,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type='application/json'),
        )
        raw_text = _strip_code_fence(getattr(response, 'text', '') or '')
        parsed = json.loads(raw_text)
    except Exception as exc:
        _handle_gemini_exception(exc, 'Gemini analytics insights request failed')

    if not isinstance(parsed, dict):
        raise GeminiServiceError('Gemini returned an invalid insights payload format.')

    positive_momentum = _normalize_insight_items(
        parsed.get('positive_momentum') or [], default_category='content'
    )
    bottlenecks = _normalize_insight_items(
        parsed.get('bottlenecks') or parsed.get('needs_improvement') or [],
        default_category='timing',
    )
    recommendations = _normalize_recommendations(parsed.get('recommendations') or [])
    content_ideas = _normalize_content_ideas(parsed.get('content_ideas') or [])

    if not positive_momentum and not bottlenecks and not recommendations:
        raise GeminiServiceError('Gemini returned empty insights. Please refresh to retry.')

    return {
        'positive_momentum': positive_momentum,
        'bottlenecks': bottlenecks,
        'recommendations': recommendations,
        'content_ideas': content_ideas,
        'model_used': 'gemini-2.5-flash',
    }
