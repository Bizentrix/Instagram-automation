"""
Next-Level Open-Source & Free Multi-Engine 60-120s AI Storytelling Reel Generator:
  1. Multi-LLM Storyboard & Character Continuity Bible:
       - Google Gemini (`GEMINI_API_KEY`)
       - Hugging Face Open-Source LLMs (`Qwen2.5-72B-Instruct`, `Llama-3.3-70B-Instruct` via `HF_TOKEN`)
       - Pollinations Free Open-Source LLM (`text.pollinations.ai`, zero API key needed)
       - Enriched 4-style storytelling fallback (`pixar_story`, `cinematic_doc`, `anime_studio`, `tech_modern`)
  2. Neural Voiceover (`edge-tts`) with word-level `WordBoundary` timing + event-loop-safe async runner.
  3. Multi-Engine Open-Source Visual & Animated Video Cascade:
       - Hugging Face Open-Source Video API (`Wan2.2-TI2V-5B`, `LTX-Video`, `Wan2.1-T2V-14B`, `CogVideoX-5b`, `Mochi-1`)
       - Hugging Face Free ZeroGPU Video Spaces (`Wan 2.2 AOTI Faster`, `Wan 2.2 14B Lightning`, `Wan 2.2 Upsampler`, `Wan 2.1 Fast`)
       - Hugging Face Free ZeroGPU Image Spaces (`Z-Image-Turbo 9:16`, `FLUX.1-schnell`)
       - Gemini Imagen 3 / 4 & Gemini Flash Image
       - AI Horde Open-Source Community GPU Cluster (`stablehorde.net`, free anonymous access)
       - Pollinations Free Open-Source Image Engine (`sana`, zero API key)
       - Pexels HD Vertical Stock (`PEXELS_API_KEY`), Pixabay Video (`PIXABAY_API_KEY`), Wikimedia Commons Open CC Video
       - Seamless ping-pong temporal extension for 4-5s AI video clips across 7-10s narration beats
  4. Cinema Post-Production:
       - Calm 3-4 word phrase subtitles (`Lora-Regular`, single power-word gold `#F5B749` accent) in the lower-third safe zone
       - Smooth `xfade` + `acrossfade` scene transitions
       - Procedural evolving 4-chord ambient felt-pad music score (`Am9 -> Fmaj7 -> Cmaj9 -> G6`) mixed under voice (`-14 LUFS`)
       - S3 & local storage compatible via `is_s3_storage_active()`.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from google.genai import types
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from apps.accounts.models import BrandVoiceSettings
from apps.accounts.security_utils import is_s3_storage_active
from apps.ai_assistant.gemini_service import FLASH_MODELS, _gemini_configured, get_gemini_client
from apps.ai_images import sources as img_sources
from apps.content.media_processing import process_video_file, resolve_ffmpeg_binary
from apps.content.models import MediaAsset
from .dark_ui_renderer import (
    render_2d_creator_avatar_png,
    render_dark_ui_ae_scene_mp4,
    render_dark_ui_card_png,
    render_dark_ui_grid_bg,
    render_dark_ui_subtitle_png,
)
from .provider_pool import (
    get_hf_candidates,
    get_provider_candidates,
    is_quota_or_auth_error,
    mark_credential_issue,
    gemini_candidates,
    record_credential_usage,
)

logger = logging.getLogger(__name__)

FONTS_DIR = Path(__file__).resolve().parent.parent / 'ai_images' / 'fonts'

AVAILABLE_VOICES = [
    {'id': 'eleven_adam', 'label': '★ ElevenLabs Adam (Viral Creator Male · Uses ElevenLabs API)'},
    {'id': 'eleven_rachel', 'label': '★ ElevenLabs Rachel (Crisp Storytelling Female · Uses ElevenLabs API)'},
    {'id': 'eleven_josh', 'label': '★ ElevenLabs Josh (Energetic Tech Explainer · Uses ElevenLabs API)'},
    {'id': 'eleven_bella', 'label': '★ ElevenLabs Bella (Warm Narrative Female · Uses ElevenLabs API)'},
    {'id': 'eleven_charlie', 'label': '★ ElevenLabs Charlie (Casual Conversational · Uses ElevenLabs API)'},
    {'id': 'kokoro_adam', 'label': '★ Kokoro-82M Adam (Natural Studio Male · Free HF Space)'},
    {'id': 'kokoro_bella', 'label': '★ Kokoro-82M Bella (Warm Storytelling Female · Free HF Space)'},
    {'id': 'sarvam_anushka', 'label': '★ Sarvam Anushka (Indian English · Uses Sarvam AI)'},
    {'id': 'sarvam_abhilash', 'label': '★ Sarvam Abhilash (Indian English Male · Uses Sarvam AI)'},
    {'id': 'sarvam_vidya', 'label': '★ Sarvam Vidya (Tamil Natural · Uses Sarvam AI)'},
    {'id': 'en-US-AndrewNeural', 'label': 'Andrew (Auto-Upgrades to ElevenLabs if linked · Free Edge-TTS fallback)'},
    {'id': 'en-IN-PrabhatNeural', 'label': 'Prabhat (India Male · Storytelling & Tech)'},
    {'id': 'en-IN-NeerjaNeural', 'label': 'Neerja (India Female · Warm Narrative)'},
    {'id': 'en-US-AvaNeural', 'label': 'Ava (US Female · Crisp & Clear)'},
    {'id': 'en-GB-RyanNeural', 'label': 'Ryan (UK Male · Documentary)'},
    {'id': 'en-US-BrianNeural', 'label': 'Brian (US Male · Deep Cinema Voice)'},
    {'id': 'en-US-EmmaNeural', 'label': 'Emma (US Female · Expressive Story)'},
]

# Pre-built public ElevenLabs voice IDs mapped smoothly from UI voice selections
ELEVENLABS_VOICE_IDS = {
    'eleven_adam': 'pNInz6obpgDQGcFmaJgB',
    'eleven_rachel': '21m00Tcm4TlvDq8ikWAM',
    'eleven_josh': 'TxGEqnHWrfWFTfGW9XjX',
    'eleven_bella': 'EXAVITQu4vr4xnSDxMaL',
    'eleven_charlie': 'IKne3meq5aSn9XLyUdCD',
    'kokoro_adam': 'pNInz6obpgDQGcFmaJgB',
    'kokoro_bella': 'EXAVITQu4vr4xnSDxMaL',
    'sarvam_anushka': '21m00Tcm4TlvDq8ikWAM',
    'sarvam_abhilash': 'pNInz6obpgDQGcFmaJgB',
    'sarvam_vidya': 'EXAVITQu4vr4xnSDxMaL',
    'en-US-AndrewNeural': 'pNInz6obpgDQGcFmaJgB',
    'en-IN-PrabhatNeural': 'TxGEqnHWrfWFTfGW9XjX',
    'en-IN-NeerjaNeural': '21m00Tcm4TlvDq8ikWAM',
    'en-US-AvaNeural': 'EXAVITQu4vr4xnSDxMaL',
    'en-GB-RyanNeural': 'IKne3meq5aSn9XLyUdCD',
    'en-US-BrianNeural': 'pNInz6obpgDQGcFmaJgB',
    'en-US-EmmaNeural': '21m00Tcm4TlvDq8ikWAM',
}

STYLE_PRESETS = {
    'pixar_story': (
        '3D Pixar Disney animation studio movie still aesthetic: expressive characters with soulful eyes, '
        'rich atmospheric environments, warm golden-hour cinema lighting, shallow depth of field, vertical 9:16, ZERO text.'
    ),
    'cinematic_doc': (
        '35mm IMAX anamorphic live-action cinema still: dramatic volumetric light, realistic skin textures, '
        'teal-and-amber film grading, vertical 9:16 framing, ZERO text or watermarks.'
    ),
    'anime_studio': (
        'Makoto Shinkai and Studio Ghibli anime cinema frame: luminous dramatic clouds, glowing rim lighting, '
        'detailed painterly backgrounds, emotional anime protagonist, vertical 9:16, ZERO text.'
    ),
    'tech_modern': (
        'Ultra-crisp futuristic technology documentary vertical 9:16 cinematography: sleek studio lighting, '
        'glowing holographic interfaces, deep obsidian and electric cobalt palette, ZERO text.'
    ),
    'dark_ui_avatar': (
        'Dark engineering grid (#0D0F0C) UI motion-graphics explainer style with frosted glass cards, '
        'neon acid-lime (#B8F500) highlights, mobile/code mockups, persistent bottom-right 2D creator avatar, '
        'and bold geometric sans kinetic subtitles with Figma-style lime bounding boxes.'
    ),
    'hybrid_director': (
        'High-retention Hybrid Montage Director alternating fullscreen Google Photos portraits and raw video clips '
        'on Hook/CTA beats with sleek Dark Tech UI After Effects explainer cards and B-roll transitions.'
    ),
    'talking_avatar': (
        'Realistic Talking Creator Twin Reel featuring your captured camera face, voice clone/twin audio, '
        'eye contact framing, natural talking-head motion, and bold animated lower-third subtitles.'
    ),
}

TRANSITION_TYPES = ('fade', 'dissolve', 'smoothleft', 'smoothup')
CAMERA_MOVES = ('push_in', 'pan_right', 'pull_out', 'tilt_up', 'pan_left')


def _detect_portrait_focus(im_up: Image.Image) -> tuple[float, float]:
    """Locate warm skin-tone centroid in a small YCbCr proxy so portrait crops lock onto faces without OpenCV."""
    try:
        small = im_up.copy()
        small.thumbnail((96, 96))
        ycbcr = small.convert('YCbCr')
        sw, sh = ycbcr.size
        px = ycbcr.load()
        sx, sy, cnt = 0.0, 0.0, 0
        for y in range(sh):
            for x in range(sw):
                yy, cb, cr = px[x, y]
                if yy > 45 and 77 <= cb <= 127 and 133 <= cr <= 173:
                    sx += x
                    sy += y
                    cnt += 1
        if cnt >= max(8, int(sw * sh * 0.015)):
            cx = max(0.25, min(0.75, (sx / cnt) / max(1, sw)))
            cy = max(0.18, min(0.65, ((sy / cnt) / max(1, sh)) * 0.92))
            return cx, cy
    except Exception:
        pass
    return (0.5, 0.30)


def _clamp_narration_words(text: str, max_words: int) -> str:
    words = [w for w in re.split(r'\s+', (text or '').strip()) if w]
    if len(words) <= max_words:
        return ' '.join(words)
    trimmed = ' '.join(words[:max_words]).rstrip(',;:-')
    if trimmed and trimmed[-1] not in '.!?':
        trimmed += '.'
    return trimmed


def _load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = FONTS_DIR / name
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return ImageFont.load_default()


def _probe_duration(ffmpeg_exe: str, path: str) -> float:
    proc = subprocess.run([ffmpeg_exe, '-hide_banner', '-i', path], capture_output=True, text=True, timeout=20)
    m = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', proc.stderr or '')
    if not m:
        return 0.0
    h, mi, se = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(se)


def _run_async_safe(coro):
    """Run an async coroutine cleanly whether or not the current thread already runs an event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result(timeout=90)


def _extract_json_block(txt: str) -> dict | None:
    cleaned = (txt or '').strip()
    if not cleaned:
        return None
    if cleaned.startswith('```'):
        cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned)
        cleaned = re.sub(r'\s*```$', '', cleaned)
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except ValueError:
        m = re.search(r'\{[\s\S]*\}', cleaned)
        if m:
            try:
                data = json.loads(m.group(0))
                return data if isinstance(data, dict) else None
            except ValueError:
                return None
    return None


def _llm_pollinations_storyboard(prompt: str) -> tuple[dict | None, str]:
    """Free zero-key Open-Source LLM router via Pollinations Text API (`openai-fast`)."""
    for attempt_wait, model in ((0, 'openai-fast'), (9, 'openai-fast'), (2, 'mistral')):
        if attempt_wait:
            time.sleep(attempt_wait)
        try:
            resp = requests.post(
                'https://text.pollinations.ai/openai',
                json={
                    'model': model,
                    'messages': [
                        {'role': 'system', 'content': 'Return ONLY strict valid JSON with no markdown commentary.'},
                        {'role': 'user', 'content': prompt},
                    ],
                    'temperature': 0.7,
                },
                headers={'Content-Type': 'application/json', 'User-Agent': img_sources.UA},
                timeout=35,
            )
            if resp.status_code == 200:
                payload = resp.json()
                txt = (((payload.get('choices') or [{}])[0].get('message') or {}).get('content') or '')
                parsed = _extract_json_block(txt)
                if parsed and len(parsed.get('scenes') or []) >= 4:
                    return parsed, f'pollinations_{model}'
        except Exception as exc:
            logger.info('Pollinations LLM (%s) skipped: %s', model, exc)
    return None, ''


# Current Claude models (Dec 2026). Retired IDs return 404 not_found_error.
CLAUDE_STORYBOARD_MODELS = ('claude-sonnet-5-5', 'claude-haiku-5-5', 'claude-opus-5-5')


def _llm_claude_storyboard(prompt: str, api_key: str) -> tuple[dict | None, str, int | None, str]:
    """Anthropic Claude Messages API storyboard planner (Sonnet 5.5 -> Haiku 5.5 -> Opus 5.5)."""
    if not api_key:
        return None, '', None, 'missing key'
    last_code, last_msg = None, ''
    headers = {
        'x-api-key': api_key,
        'anthropic-version': '2023-06-01',
        'Content-Type': 'application/json',
    }
    for model_id in CLAUDE_STORYBOARD_MODELS:
        try:
            r = requests.post(
                'https://api.anthropic.com/v1/messages',
                headers=headers,
                json={
                    'model': model_id,
                    'max_tokens': 4000,
                    # Thinking is adaptive by default on these models; low effort keeps a
                    # storyboard fast and cheap.
                    'output_config': {'effort': 'low'},
                    'system': 'Return ONLY strict valid JSON with no markdown commentary.',
                    'messages': [{'role': 'user', 'content': prompt}],
                },
                timeout=60,
            )
            if r.status_code == 200:
                body = r.json() or {}
                if body.get('stop_reason') == 'refusal':
                    last_code, last_msg = 200, 'refusal'
                    continue
                blocks = body.get('content') or []
                txt = ''.join(b.get('text', '') for b in blocks
                              if isinstance(b, dict) and b.get('type') == 'text')
                parsed = _extract_json_block(txt)
                if parsed and len(parsed.get('scenes') or []) >= 4:
                    return parsed, f'claude_{model_id}', 200, ''
                continue
            last_code, last_msg = r.status_code, r.text[:200]
            if r.status_code == 404:
                # Model retired or not enabled for this key: a configuration problem,
                # not a bad key. Log it and try the next model.
                logger.warning('Claude model %s is not available (404); check CLAUDE_STORYBOARD_MODELS.', model_id)
                continue
            if r.status_code in (401, 402, 403, 429):
                return None, '', last_code, last_msg
        except Exception as exc:
            last_msg = str(exc)[:180]
            logger.info('Claude storyboard (%s) skipped: %s', model_id, exc)
    return None, '', last_code, last_msg


def _llm_hf_storyboard(prompt: str, hf_token: str) -> tuple[dict | None, str]:
    """Open-source Hugging Face LLMs (`Qwen2.5-72B` / `Llama-3.3-70B`) via HF router HTTP API + optional SDK."""
    if not hf_token:
        return None, ''
    # Direct OpenAI-compatible router endpoint (works cleanly without huggingface_hub version quirks)
    for model_id in ('Qwen/Qwen2.5-72B-Instruct', 'meta-llama/Llama-3.3-70B-Instruct', 'Qwen/Qwen2.5-7B-Instruct'):
        try:
            r = requests.post(
                'https://router.huggingface.co/v1/chat/completions',
                headers={'Authorization': f'Bearer {hf_token}', 'Content-Type': 'application/json'},
                json={
                    'model': model_id,
                    'messages': [
                        {'role': 'system', 'content': 'Return ONLY strict valid JSON.'},
                        {'role': 'user', 'content': prompt},
                    ],
                    'max_tokens': 2400,
                    'temperature': 0.7,
                },
                timeout=35,
            )
            if r.status_code == 200:
                txt = (((r.json().get('choices') or [{}])[0].get('message') or {}).get('content') or '')
                parsed = _extract_json_block(txt)
                if parsed and len(parsed.get('scenes') or []) >= 4:
                    return parsed, f'hf_{model_id.split("/")[-1]}'
        except Exception as exc:
            logger.info('HF router LLM (%s) skipped: %s', model_id, exc)
    return None, ''


def _build_episode_continuity_context(series, episode_number: int | None) -> tuple[str, str, str]:
    """Return (continuity_prompt_block, locked_character_sheet, prev_cliffhanger) for episodic storytelling."""
    if not series:
        return '', '', ''
    ep_num = int(episode_number or (series.episodes.count() + 1))
    prior_eps = list(
        series.episodes.filter(status='completed').order_by('episode_number', 'id')
    )[-3:]
    locked_char = (series.character_sheet or '').strip()
    prev_cliff = (series.last_cliffhanger or '').strip()
    history_lines = []
    for p in prior_eps:
        n = p.episode_number or '?'
        recap = (p.episode_recap or p.topic_prompt or '')[:180]
        hook = (p.cliffhanger_hook or '')[:140]
        history_lines.append(f"- Episode {n} ({p.topic_prompt[:80]}): {recap}" + (f" | Ended with: {hook}" if hook else ""))
        if not prev_cliff and hook:
            prev_cliff = hook
    if ep_num <= 1 and not history_lines:
        block = (
            f"\nEPISODIC SERIES MODE: Series \"{series.title}\" — EPISODE 1.\n"
            f"Premise: {series.premise or 'Multi-part serialized creator story.'}\n"
            + (f"Locked Hero Character Sheet (MUST keep identical): {locked_char}\n" if locked_char else "")
            + "Set up a memorable ending cliffhanger (`cliffhanger_hook`) to lead directly into Episode 2.\n"
        )
    else:
        hist_txt = "\n".join(history_lines) if history_lines else f"- Previous beat ended with: {prev_cliff}"
        block = (
            f"\nEPISODIC SERIES MODE: Series \"{series.title}\" — EPISODE {ep_num}.\n"
            f"Premise: {series.premise or 'Continuation of the ongoing serialized story.'}\n"
            f"MUST CONTINUE DIRECTLY FROM PREVIOUS EPISODES:\n{hist_txt}\n"
            + (f"Locked Hero Character Sheet (MUST look identical to Episode 1): {locked_char}\n" if locked_char else "")
            + "Scene 1 MUST smoothly pick up from the previous episode's cliffhanger (`episode_recap`), advance the story, and the final scene MUST end with a compelling `cliffhanger_hook` for Episode "
            + f"{ep_num + 1}.\n"
        )
    return block, locked_char, prev_cliff


def _parse_explicit_scene_script(raw_text: str) -> list[str]:
    """Extract clean ordered narration lines when creator supplied `Scene 1: ...` or multi-line beats."""
    lines = []
    for ln in (raw_text or '').splitlines():
        cleaned = re.sub(r'^\s*(?:scene|beat|step)?\s*\d+\s*[\.\):\-–]+\s*', '', ln, flags=re.I).strip()
        if cleaned and len(cleaned.split()) >= 4:
            lines.append(cleaned)
    return lines if len(lines) >= 6 else []


def plan_60s_reel_storyboard(
    org,
    topic_prompt: str,
    *,
    target_seconds: int = 65,
    custom_script: str = '',
    style: str = 'pixar_story',
    series=None,
    episode_number: int | None = None,
) -> dict:
    """
    Create a fast-cut 14-24 scene storytelling storyboard (~4.5s per visual beat) with locked
    character bible & optional Episode 1 -> Episode N continuity via multi-LLM cascade.
    """
    topic_clean = (topic_prompt or '').strip() or 'A quiet comeback story of consistency changing everything'
    voice_cfg = BrandVoiceSettings.objects.filter(organization=org).first()
    tone = getattr(voice_cfg, 'tone', '') or 'Warm, emotional, human-first cinematic storytelling'
    is_ae_mode = style in ('dark_ui_avatar', 'hybrid_director')
    if target_seconds <= 35:
        scene_count = 7
    elif target_seconds <= 50:
        scene_count = 9
    elif is_ae_mode:
        scene_count = 12 if target_seconds <= 75 else (16 if target_seconds <= 100 else 20)
    else:
        scene_count = 14 if target_seconds <= 75 else (19 if target_seconds <= 100 else 24)
    max_words_scene = 10 if target_seconds <= 35 else (12 if target_seconds <= 50 else 15)
    words_target = max(60, min(280, scene_count * (max_words_scene - 1)))
    visual_style_instruction = STYLE_PRESETS.get(style) or STYLE_PRESETS['pixar_story']

    ep_block, locked_char, prev_cliff = _build_episode_continuity_context(series, episode_number)
    ep_num = int(episode_number or (series.episodes.count() + 1)) if series else None
    explicit_lines = _parse_explicit_scene_script(custom_script) or _parse_explicit_scene_script(topic_clean)
    if explicit_lines:
        scene_count = len(explicit_lines[:24])
    script_hint = f"\nAdapt or include the creator's script notes below:\n{custom_script[:1500]}\n" if custom_script.strip() else ""
    dark_ui_hint = (
        f"\nIMPORTANT FOR DYNAMIC UI / HYBRID STYLE: Write ultra-punchy <= {max_words_scene} spoken word creator beats per scene "
        "(zero filler — fast visual cuts). Give EVERY scene a crisp 2-4 word `editorial_title`.\n"
        if is_ae_mode
        else ""
    )
    beat_words_hint = f"<= {max_words_scene} tight spoken words (~4s per cut)"
    prompt = f"""Create a vivid, deeply engaging {target_seconds}-second vertical Instagram Reel animated story (~{words_target} spoken words total, split into {scene_count} distinct fast-paced visual scenes of {beat_words_hint}!).
TOPIC / STORY: {topic_clean}
TONE: {tone}
VISUAL STYLE: {visual_style_instruction}
{dark_ui_hint}{ep_block}{script_hint}
Storytelling pacing & continuity rules:
- Define `character_sheet` first (exact age, face, hair, signature outfit, lighting palette) so the protagonist looks identical across all {scene_count} scenes (and across episodes if in a series!).
- Scene 1: Vivid opening visual hook / pickup (10-14 spoken words).
- Scenes 2-{scene_count - 1}: Continuous narrative progression — close-ups, over-the-shoulder shots, environment shifts, conflict, turning point, breakthrough (10-14 words each, every scene must show a NEW camera angle or setting!).
- Scene {scene_count}: Emotional payoff or serialized cliffhanger leading into the next episode.

For `editorial_title`: only on 3-4 major chapter beats include a short 3-6 word serif beat title with `*asterisks*` around 1-2 highlight words (e.g. "Episode {ep_num or 1}: *The spark.*" or "It wasn't luck."). Use "" on most scenes so animations stay uncluttered.

Return STRICT JSON:
{{
  "title": "Short story/episode title",
  "character_sheet": "Concise visual identity of protagonist & signature outfit repeated across scenes",
  "episode_recap": "1-sentence summary of what happens in this episode for the next episode's memory",
  "cliffhanger_hook": "1-sentence intriguing ending hook leading into the next episode",
  "caption": "Heartfelt Instagram Reel caption with relatable takeaway and 5 hashtags",
  "scenes": [
    {{
      "narration": "Crisp 10-14 spoken words for this 4.5s visual beat",
      "editorial_title": "",
      "visual_prompt": "Detailed vertical 9:16 visual shot matching VISUAL STYLE and character_sheet",
      "motion_prompt": "Specific character & camera action (e.g. protagonist turns head toward glowing screen, rain streaks down glass, camera slowly pushes in)",
      "pexels_query": "2-3 word stock video fallback query"
    }}
  ]
}}"""

    def _finalize_board(raw_data: dict, generator_name: str) -> dict | None:
        scenes = [s for s in (raw_data.get('scenes') or []) if isinstance(s, dict) and s.get('narration')]
        if len(scenes) < 6:
            return None
        char_sheet = locked_char or str(raw_data.get('character_sheet') or '').strip()
        for sc in scenes:
            if target_seconds <= 50:
                sc['narration'] = _clamp_narration_words(sc.get('narration') or '', max_words_scene + 2)
            if char_sheet and char_sheet[:24].lower() not in (sc.get('visual_prompt') or '').lower():
                sc['visual_prompt'] = f"{char_sheet}. {sc.get('visual_prompt', '')}".strip()
        title_str = (raw_data.get('title') or topic_clean)[:180]
        if series and ep_num and f'ep' not in title_str.lower():
            title_str = f"{series.title[:60]} · Ep {ep_num}: {title_str}"[:180]
        return {
            'title': title_str,
            'character_sheet': char_sheet,
            'episode_recap': str(raw_data.get('episode_recap') or topic_clean)[:350],
            'cliffhanger_hook': str(raw_data.get('cliffhanger_hook') or '')[:300],
            'caption': (raw_data.get('caption') or f"{topic_clean}\n\n#Storytelling #Series #LevelUp #Reels").strip(),
            'scenes': scenes[:scene_count],
            'generator': generator_name,
        }

    if explicit_lines:
        char_id = locked_char or f'{visual_style_instruction}, expressive tech founder & DevOps engineer'
        shot_angles = (
            'close-up direct eye-contact hero portrait with rim lighting',
            'warm candid indoor study & laptop portrait',
            'confident blazer editorial medium portrait',
            'dynamic wide builder & server workspace motion',
            'sleek technology engineering dark-grid showcase',
            'golden-hour city skyline silhouette portrait',
            'fast-paced hands-on product coding movement',
            'cinematic horizon pull-out inspirational shot',
            'confident front-facing closing creator portrait',
        )
        short_label = ' '.join(re.split(r'\s+', topic_clean)[:5]).strip(' .,:;-') or 'Creator Story'
        scenes = []
        for si, line in enumerate(explicit_lines[:24]):
            ed_t = ''
            if si == 0:
                ed_t = f"*{short_label[:24]}*"
            elif si == 2:
                ed_t = "*WorldSkills · India*" if 'abudhabi' in line.lower() or 'abu dhabi' in line.lower() or 'worldskills' in line.lower() else "*Chapter 01*"
            elif si == len(explicit_lines[:24]) - 1:
                ed_t = "*Follow Next*"
            scenes.append({
                'narration': line,
                'editorial_title': ed_t,
                'visual_prompt': f'{char_id}, {shot_angles[si % len(shot_angles)]}, visual context: {line}',
                'motion_prompt': 'smooth natural cinema camera push-in, crisp lighting, subtle head/eye motion',
                'pexels_query': 'tech founder laptop city',
            })
        return {
            'title': (topic_clean.splitlines()[0] or 'Creator Story Reel')[:180],
            'character_sheet': char_id,
            'episode_recap': topic_clean[:350],
            'cliffhanger_hook': explicit_lines[-1][:300],
            'caption': f"{topic_clean[:220]}\n\n#LevelUpWithHarsha #BuildInPublic #AIFounder #DevOps #Reels",
            'scenes': scenes,
            'generator': 'creator_approved_script',
        }

    # 1. Anthropic Claude API (rotates across connected `anthropic` pool accounts)
    claude_cands = get_provider_candidates(org, 'anthropic') if org else []
    for cred_id, ctok, _ in claude_cands:
        cdata, cgen, ccode, cmsg = _llm_claude_storyboard(prompt, ctok)
        if cdata:
            finalized = _finalize_board(cdata, cgen)
            if finalized:
                if cred_id:
                    record_credential_usage(cred_id, units=1)
                return finalized
        should_fo, is_inv = is_quota_or_auth_error(ccode, cmsg)
        if should_fo and cred_id:
            mark_credential_issue(cred_id, cmsg or f'Claude HTTP {ccode}', is_invalid=is_inv)

    # 2. Google Gemini API (pooled `gemini` workspace keys first, then `.env` fallback)
    gemini_cands = gemini_candidates(org, _gemini_configured)
    for cred_id, gtok, _ in gemini_cands:
        try:
            from google import genai as _genai
            client = _genai.Client(api_key=gtok) if gtok else get_gemini_client()
            for model_name in FLASH_MODELS:
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(response_mime_type='application/json'),
                    )
                    data = _extract_json_block(getattr(resp, 'text', '') or '')
                    if data:
                        finalized = _finalize_board(data, model_name)
                        if finalized:
                            if cred_id:
                                record_credential_usage(cred_id, units=1)
                            return finalized
                except Exception as exc:
                    err_s = str(exc)
                    logger.info('Gemini storyboard failed on %s: %s', model_name, err_s)
                    should_fo, is_inv = is_quota_or_auth_error(None, err_s)
                    if should_fo and cred_id:
                        mark_credential_issue(cred_id, err_s[:220], is_invalid=is_inv)
                        break
        except Exception as exc:
            logger.info('Gemini client init skipped: %s', exc)

    # 2b. Zero-Cost LLM Pool (`groq` -> `openrouter` `:free` -> `cloudflare_ai`)
    if org and not _is_testing_env():
        from .ai_tools_service import llm_pool_json
        pool_data, pool_eng = llm_pool_json(
            org,
            prompt,
            validator=lambda d: len(d.get('scenes') or []) >= 4,
        )
        if pool_data:
            finalized = _finalize_board(pool_data, pool_eng)
            if finalized:
                return finalized

    # 3. Hugging Face Open-Source LLM (rotates across connected HF accounts)
    hf_cands = get_hf_candidates(org) if org else []
    for cred_id, hf_tok, _ in hf_cands:
        hf_data, hf_gen = _llm_hf_storyboard(prompt, hf_tok)
        if hf_data:
            finalized = _finalize_board(hf_data, hf_gen)
            if finalized:
                return finalized

    # 3. Pollinations Free Open-Source LLM (No API key needed!)
    if not getattr(settings, 'TESTING', False) and 'test' not in sys.argv:
        poll_data, poll_gen = _llm_pollinations_storyboard(prompt)
        if poll_data:
            finalized = _finalize_board(poll_data, poll_gen)
            if finalized:
                return finalized

    # 4. Structured 24-beat topic-smart storytelling fallback (~4.5s per visual cut + episode continuity)
    px = visual_style_instruction
    topic_words = [w for w in re.split(r'\s+', topic_clean) if w]
    short_topic = ' '.join(topic_words[:7]).strip(' .,:;-') or 'this silent journey'
    low_topic = topic_clean.lower()

    if any(k in low_topic for k in ('hosur', 'startup', 'tech', 'it ', 'it industry', 'saas', 'founder', 'developer', 'ecosystem', 'silicon')):
        place_tag = 'Hosur' if 'hosur' in low_topic else short_topic
        brand_tag = 'StartupHosur' if ('startuphosur' in low_topic or 'startup hosur' in low_topic) else 'local tech builders'
        if locked_char:
            char_prefix = f'{px}, {locked_char}' if px[:18].lower() not in locked_char.lower() else locked_char
        else:
            char_prefix = f'{px}, energetic young Indian software founder wearing smart olive jacket and glasses'

        opening_narration = (
            f"Episode {ep_num} picks up right across {place_tag}'s skyline as {brand_tag} spark a bold new IT wave."
            if (series and ep_num and ep_num > 1)
            else f"Everyone talks about overcrowded tech capitals, while {place_tag} is quietly building India's next viral IT powerhouse."
        )
        opening_title = f"Episode {ep_num}: *{place_tag} Rising.*" if (series and ep_num) else f"*{place_tag}'s* Quiet Boom."
        cliff_narration = (
            f"Right as investors dial into {brand_tag}, a midnight launch alert lights up Episode {ep_num + 1}."
            if (series and ep_num)
            else f"Follow this movement around {brand_tag} and share it with a builder watching the future unfold."
        )
        cliff_hook = (
            f"Global founders noticed {place_tag}'s IT ecosystem — next comes Episode {ep_num + 1}."
            if (series and ep_num)
            else f"{brand_tag} is proving world-class IT products start right from {place_tag}."
        )
        scenes = [
            {
                'narration': opening_narration,
                'editorial_title': opening_title,
                'visual_prompt': f'{char_prefix}, aerial golden sunrise over lush green hills meeting sleek futuristic glass IT parks in {place_tag}',
                'motion_prompt': 'cinematic drone push forward over misty green hills and glowing tech campus',
                'pexels_query': 'tech city sunrise hills',
            },
            {
                'narration': "Just twenty minutes from Electronic City, founders trade three-hour traffic jams for deep uninterrupted focus.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, smooth expressway flowing beside misty green eucalyptus trees toward modern illuminated software towers',
                'motion_prompt': 'fast sleek camera glide along sunny highway toward glass skyscrapers',
                'pexels_query': 'highway modern city sunrise',
            },
            {
                'narration': "Cool mountain-breeze mornings fuel marathon coding sprints without exhausting city burn rates.",
                'editorial_title': 'Zero *Gridlock.*',
                'visual_prompt': f'{char_prefix}, smiling developer sipping warm filter coffee beside open terrace looking over cool misty valley with glowing laptop',
                'motion_prompt': 'steaming coffee and breeze moving leaves, hero turns warmly toward laptop',
                'pexels_query': 'developer laptop morning coffee',
            },
            {
                'narration': f"Look closer at {place_tag}: world-class manufacturing giants stand shoulder-to-shoulder with cutting-edge AI engineers.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, high-tech EV robotics facility seamlessly merging with holographic software dashboards and glowing circuit lines',
                'motion_prompt': 'robotic arms gliding precisely beside luminous holographic UI panels',
                'pexels_query': 'robotics technology futuristic lab',
            },
            {
                'narration': "Inside thriving SIPCOT hubs and cozy neighborhood studios, young teams ship SaaS products to global clients daily.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, bright modern glass startup loft filled with energetic engineers collaborating around dual curved monitors',
                'motion_prompt': 'dynamic camera pan past glowing monitors and lively team discussion',
                'pexels_query': 'software engineers office team',
            },
            {
                'narration': "When you slash infrastructure costs in half, startups can invest twice as deeply in bold product experiments.",
                'editorial_title': '2× *Runway.*',
                'visual_prompt': f'{char_prefix}, confident founder pointing at upward rising holographic growth charts in moody emerald studio lighting',
                'motion_prompt': 'glowing growth graphs animate upward smoothly while founder smiles',
                'pexels_query': 'analytics chart startup screen',
            },
            {
                'narration': f"That exact spark gave birth to {brand_tag} — turning quiet individual builders into an unstoppable startup family.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, packed evening startup demo night inside warm auditorium with founders pitching on stage',
                'motion_prompt': 'warm stage spotlight sweeping across clapping audience and smiling speaker',
                'pexels_query': 'startup pitch stage conference',
            },
            {
                'narration': "Fresh engineering talent from local campuses no longer has to abandon home just to build world-changing software.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, excited college students unboxing laptops together on sunlit tree-shaded university courtyard',
                'motion_prompt': 'happy students opening laptops and pointing enthusiastically at code',
                'pexels_query': 'students coding campus laptops',
            },
            {
                'narration': "From AI agents to electric mobility cloud stacks, complex systems are being architected right here at midnight.",
                'editorial_title': 'Built at *11 PM.*',
                'visual_prompt': f'{char_prefix}, close-up of sparkling eyes reflecting crisp lines of futuristic code illuminated in amber and teal light',
                'motion_prompt': 'typing fingers blur cleanly, code light reflects across glasses and face',
                'pexels_query': 'coding night dark screen',
            },
            {
                'narration': "Investors who once ignored tier-two hubs are suddenly booking morning drives down to see these products live.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, crisp architectural glass boardroom overlooking green hills as prototype tablet glows between mentors',
                'motion_prompt': 'camera pushes smoothly toward glowing tablet prototype on oak table',
                'pexels_query': 'tech meeting glass room',
            },
            {
                'narration': "Global SaaS deployments, clean energy data clouds, and automation agencies now carry a proud local signature.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, cinematic earth globe hologram lighting up glowing connection arcs stretching out from South India',
                'motion_prompt': 'luminous data arcs pulse outward smoothly across night horizon',
                'pexels_query': 'global network technology map',
            },
            {
                'narration': "This isn't hype or temporary noise — every new IT park and founder meetup multiplies the momentum.",
                'editorial_title': f'The *{place_tag}* Era.',
                'visual_prompt': f'{char_prefix}, sleek sunlit tech park promenade with founders walking cheerfully past fountains and solar glass',
                'motion_prompt': 'smooth forward tracking shot past vibrant campus and smiling creators',
                'pexels_query': 'modern tech campus walking',
            },
            {
                'narration': "The next iconic Indian software brand doesn't need crowded metros when focus, talent, and hunger live right here.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, heroic portrait standing on open evening balcony looking out at sparkling hillside IT city lights',
                'motion_prompt': 'wind ripples jacket subtly as hero turns toward glowing evening skyline',
                'pexels_query': 'evening skyline portrait city',
            },
            {
                'narration': cliff_narration,
                'editorial_title': 'To be *continued...*' if (series and ep_num) else 'Join *the wave.*',
                'visual_prompt': f'{char_prefix}, dramatic golden-hour close-up holding glowing smartphone launching a brand-new product to the world',
                'motion_prompt': 'golden rays flare behind smiling founder as camera orbits smoothly',
                'pexels_query': 'founder sunset celebration phone',
            },
        ]
        # Repeat/expand cleanly with distinct angles if 19 or 24 scenes requested
        while len(scenes) < scene_count:
            extra_idx = len(scenes)
            scenes.insert(
                -1,
                {
                    'narration': f"Every sprint, hackathon, and midnight deployment pushes {place_tag}'s IT revolution one giant leap forward.",
                    'editorial_title': '',
                    'visual_prompt': f'{char_prefix}, vibrant hackathon studio scene #{extra_idx} with glowing monitors and enthusiastic builders',
                    'motion_prompt': 'smooth dolly glide past energized creators sketching architectures on glass wall',
                    'pexels_query': 'hackathon developers studio',
                },
            )
    else:
        if locked_char:
            char_prefix = f'{px}, {locked_char}' if px[:18].lower() not in locked_char.lower() else locked_char
        else:
            char_prefix = f'{px}, relatable young hero protagonist in warm olive jacket with expressive eyes'
        opening_narration = (
            f"Previously we stood at a crossroads — now in Episode {ep_num}, {short_topic} unfolds."
            if (series and ep_num and ep_num > 1)
            else f"Sometimes everything changes quietly before anyone sees what is happening inside {short_topic}."
        )
        opening_title = f"Episode {ep_num}: *New chapter.*" if (series and ep_num) else ''
        cliff_narration = (
            f"Just when everything seemed settled, a midnight signal lit up the dark — setting up Episode {ep_num + 1}."
            if (series and ep_num)
            else "If you are in that quiet chapter right now, keep going. Share this with someone today."
        )
        cliff_hook = (
            f"An unexpected call changed everything at dawn — leading straight into Episode {ep_num + 1}."
            if (series and ep_num)
            else "A quiet daily habit unlocked a completely new chapter."
        )

        scenes = [
            {
                'narration': opening_narration,
                'editorial_title': opening_title,
                'visual_prompt': f'{char_prefix}, wide shot looking thoughtfully out of a dimly lit bedroom window as rain falls softly',
                'motion_prompt': 'subtle head turn and gentle blink, soft window rain streaks, slow camera push in',
                'pexels_query': 'person window rain',
            },
            {
                'narration': "Every quiet morning starts long before the city wakes up, with only doubts echoing in the silence.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, close-up checking glowing wristwatch in cool pre-dawn blue bedroom light',
                'motion_prompt': 'fingers tap softly on desk, eyes narrow with quiet determination, slow focus pull',
                'pexels_query': 'morning alarm bedroom',
            },
            {
                'narration': "You look in the mirror wondering why months of unseen effort still feel invisible to everyone else.",
                'editorial_title': 'The *silent* struggle.',
                'visual_prompt': f'{char_prefix}, intimate mirror reflection under soft warm bathroom bulb light, deep thoughtful expression',
                'motion_prompt': 'breathes deeply looking into mirror, subtle eye movement, gentle zoom in',
                'pexels_query': 'person looking mirror',
            },
            {
                'narration': "On a cluttered wooden desk, half-finished sketches and cold tea tell the story nobody applauds.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, over-the-shoulder angle leaning over glowing laptop screen and handwritten notes at night',
                'motion_prompt': 'hands typing steadily, soft warm desk lamp flicker, gentle camera pan',
                'pexels_query': 'late night laptop desk',
            },
            {
                'narration': "Outside, crowded streets rush past with noisy certainty while you keep walking steadily toward a quiet dream.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, medium tracking shot walking through golden-hour busy city crosswalk with glowing lanterns',
                'motion_prompt': 'character walks smoothly forward through blurred city crowd lights',
                'pexels_query': 'busy city street',
            },
            {
                'narration': "A passing train reflects your tired eyes in the glass, reminding you how far you have already traveled.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, moody subway window shot with warm neon reflections gliding across hero face',
                'motion_prompt': 'passing city lights sweep softly across window reflection, subtle head nod',
                'pexels_query': 'train window night lights',
            },
            {
                'narration': "There are evenings when closing the notebook feels easier than writing one more imperfect page.",
                'editorial_title': 'Heavy *doubt.*',
                'visual_prompt': f'{char_prefix}, low-angle side profile resting chin on hand beside flickering candle and closed journal',
                'motion_prompt': 'subtle exhale and gentle blink, warm candlelight shimmer',
                'pexels_query': 'person tired studying',
            },
            {
                'narration': "Then a trusted friend looks across the table and reminds you why you started before anyone cared.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, cozy cafe corner conversation across two steaming cups with warm amber bokeh',
                'motion_prompt': 'warm subtle nod while listening attentively, coffee steam drifting upward',
                'pexels_query': 'friends coffee cafe',
            },
            {
                'narration': "Back in your room at midnight, a single breakthrough line sparks on the screen in golden light.",
                'editorial_title': "The *turning point.*",
                'visual_prompt': f'{char_prefix}, dramatic close-up illuminated by glowing screen light, eyes widening with sudden clarity',
                'motion_prompt': 'eyes light up with excitement, slow dramatic push in on face',
                'pexels_query': 'night workspace breakthrough',
            },
            {
                'narration': "Suddenly the chaos untangles — one clear decision replaces weeks of hesitation and noise.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, dynamic angled shot pinning crisp glowing sticky notes onto a dark studio corkboard',
                'motion_prompt': 'confident hand movement arranging cards on board, crisp cinema focus',
                'pexels_query': 'creative studio planning',
            },
            {
                'narration': f"Small daily rituals around {short_topic} stop feeling forced and start building quiet momentum.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, serene montage frame watering a tiny desk plant under warm morning sunbeams',
                'motion_prompt': 'sunlight beams drift across leaves as hero smiles gently',
                'pexels_query': 'morning sunlight window',
            },
            {
                'narration': "Storm clouds roll away as golden sunrise light floods across the rooftop above the sleeping town.",
                'editorial_title': 'Small steps *compounded.*',
                'visual_prompt': f'{char_prefix}, sweeping rooftop wide shot standing in warm sunrise breeze overlooking misty golden rooftops',
                'motion_prompt': 'hair and jacket sway softly in morning wind, clouds glide brightly',
                'pexels_query': 'sunrise rooftop city',
            },
            {
                'narration': "Pages fill cleanly, melodies align, and what once felt impossible begins taking unmistakable shape.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, bright sunlit workshop desk crafting with confident posture, golden dust motes floating',
                'motion_prompt': 'smooth camera arc around creative desk bathed in golden particles',
                'pexels_query': 'warm sunlit studio',
            },
            {
                'narration': "Even on ordinary afternoons along tree-lined paths, calm confidence walks softly beside you.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, joyful walk down sunlit green tree-lined park avenue with glowing leaves overhead',
                'motion_prompt': 'relaxed stride forward, golden dappled leaf shadows dancing',
                'pexels_query': 'sunlit garden walk',
            },
            {
                'narration': "Then the first notification arrives — strangers miles away found hope in what you built alone.",
                'editorial_title': 'First *proof.*',
                'visual_prompt': f'{char_prefix}, warm close-up holding glowing phone outdoors at dusk, gentle disbelieving smile',
                'motion_prompt': 'warm phone glow on smiling face, soft evening bokeh twinkling',
                'pexels_query': 'person smiling phone dusk',
            },
            {
                'narration': "Soon doors you once knocked on quietly swing wide open before you even say a word.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, stepping confidently through grand sunlit wooden double doors into a warm hall',
                'motion_prompt': 'steady forward camera dolly as golden light pours through doorway',
                'pexels_query': 'opening bright doorway',
            },
            {
                'narration': "Around a warm evening table, laughter replaces every silent hour you wondered if it mattered.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, warm rooftop string-light dinner surrounded by smiling teammates raising glasses',
                'motion_prompt': 'warm genuine laughter and gently swaying string lights overhead',
                'pexels_query': 'rooftop friends warm lights',
            },
            {
                'narration': "People call it overnight luck — only you remember the quiet rain outside that bedroom window.",
                'editorial_title': 'Proof over *promises.*',
                'visual_prompt': f'{char_prefix}, artistic split reflection in calm rain puddle showing warm lanterns above street',
                'motion_prompt': 'gentle ripples across golden street reflection, slow upward tilt',
                'pexels_query': 'rain puddle city reflection',
            },
            {
                'narration': "Every honest hour spent crafting in the dark became the foundation supporting everything today.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, peaceful coastal cliff overlooking glowing ocean horizon at golden hour',
                'motion_prompt': 'ocean waves shimmer below while hero gazes peacefully toward horizon',
                'pexels_query': 'ocean cliff sunrise',
            },
            {
                'narration': "You straighten your jacket, take a deep calm breath, and realize the journey has barely started.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, heroic low-angle portrait adjusting jacket collar against crisp twilight skyline',
                'motion_prompt': 'subtle confident nod, twilight city lights glowing softly behind',
                'pexels_query': 'twilight skyline portrait',
            },
            {
                'narration': "Because mastery belongs to whoever keeps showing up cleanly long after the initial excitement fades.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, peaceful library lantern aisle lined with timeless glowing leather notebooks',
                'motion_prompt': 'slow atmospheric glide through warm sunlit dust motes',
                'pexels_query': 'warm library lights',
            },
            {
                'narration': "Somewhere across the city, someone else is looking out their rainy window tonight — just like you.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, silhouette overlooking glowing twilight city bridges from quiet high balcony',
                'motion_prompt': 'slow pull-out camera reveal showing glowing city skyline',
                'pexels_query': 'city skyline dusk balcony',
            },
            {
                'narration': "And every small step you take tomorrow quietly invites them to begin their own story too.",
                'editorial_title': '',
                'visual_prompt': f'{char_prefix}, radiant sunrise beaming over open calm valley while protagonist smiles warmly',
                'motion_prompt': 'warm golden rays blossom gently across sky and face',
                'pexels_query': 'sunrise valley hopeful',
            },
            {
                'narration': cliff_narration,
                'editorial_title': 'To be *continued...*' if (series and ep_num) else 'Your chapter *is turning.*',
                'visual_prompt': f'{char_prefix}, dramatic close-up bathed in warm dawn light as a glowing notification appears in hand',
                'motion_prompt': 'eyes widen slightly with intrigue, warm golden glow intensifying smoothly',
                'pexels_query': 'dramatic sunrise close up',
            },
        ]
    if len(scenes) > scene_count:
        # Keep opening hook, evenly spaced middle story beats, and ending cliffhanger/CTA
        keep_idx = [0] + [int(round(i * (len(scenes) - 2) / max(1, scene_count - 2))) for i in range(1, scene_count - 1)] + [len(scenes) - 1]
        dedup_idx = []
        for idx_k in keep_idx:
            while idx_k in dedup_idx and idx_k + 1 < len(scenes):
                idx_k += 1
            if idx_k not in dedup_idx:
                dedup_idx.append(idx_k)
        scenes = [scenes[i] for i in sorted(dedup_idx)[:scene_count]]

    if is_ae_mode and not custom_script.strip():
        for sc in scenes:
            wds = (sc.get('narration') or '').split()
            if len(wds) > 12:
                sc['narration'] = ' '.join(wds[:11]).rstrip(',;:-') + '.'
            if not (sc.get('editorial_title') or '').strip():
                sc['editorial_title'] = ' '.join((sc.get('narration') or '').split()[:3]).strip(' .,!?:;')

    return {
        'title': (f"{series.title[:60]} · Ep {ep_num}: {topic_clean[:90]}" if (series and ep_num) else topic_clean)[:180],
        'character_sheet': char_prefix,
        'episode_recap': f"Episode {ep_num or 1}: {topic_clean[:180]}",
        'cliffhanger_hook': cliff_hook,
        'caption': f"{topic_clean}\n\nThe hardest chapters are the ones nobody sees — until quiet consistency changes everything.\n\n#Storytelling #Series #Consistency #LevelUp #Reels",
        'scenes': scenes,
        'generator': 'pixar_storyboard',
    }


async def _edge_tts_synthesize_scene(text: str, voice: str, out_mp3: str, rate: str = '-4%') -> list[dict]:
    import edge_tts
    comm = edge_tts.Communicate(text, voice=voice, rate=rate)
    words = []
    with open(out_mp3, 'wb') as f:
        async for chunk in comm.stream():
            if chunk['type'] == 'audio':
                f.write(chunk['data'])
            elif chunk['type'] == 'WordBoundary':
                start_s = float(chunk.get('offset', 0)) / 10_000_000.0
                dur_s = float(chunk.get('duration', 0)) / 10_000_000.0
                wtext = (chunk.get('text') or '').strip()
                if wtext:
                    words.append({'word': wtext, 'start': start_s, 'end': start_s + max(0.08, dur_s)})
    return words


def _build_karaoke_subtitle_events(
    words: list[dict],
    fallback_text: str,
    dur: float,
    chunk_size: int = 4,
) -> list[dict]:
    """
    Build clean, uncluttered 1-4 word phrase subtitles (one steady card per phrase,
    highlighting the single most expressive keyword) so subtitles stay readable
    and never crowd the screen.
    """
    if not words:
        toks = (fallback_text or '').split()
        if not toks:
            return []
        step_dur = dur / max(1, len(toks))
        words = [
            {'word': w, 'start': round(i * step_dur, 2), 'end': round((i + 1) * step_dur, 2)}
            for i, w in enumerate(toks)
        ]

    events = []
    chunk_size = max(1, min(6, int(chunk_size or 4)))
    n_words = len(words)
    for idx in range(0, n_words, chunk_size):
        slice_w = words[idx:idx + chunk_size]
        phrase_tokens = [w['word'] for w in slice_w]
        st = round(slice_w[0]['start'], 2)
        if idx + chunk_size < n_words:
            en = round(max(slice_w[-1]['end'], words[idx + chunk_size]['start']), 2)
        else:
            en = round(max(slice_w[-1]['end'] + 0.15, st + 0.6), 2)
        if en <= st:
            en = round(st + 0.6, 2)
        # Pick the longest expressive word in the phrase for emphasis
        best_idx = max(
            range(len(phrase_tokens)),
            key=lambda i: len(re.sub(r'[^A-Za-z0-9]', '', phrase_tokens[i])),
        )
        events.append({
            'words': phrase_tokens,
            'active_idx': best_idx,
            'start': st,
            'end': en,
        })
    return events


def _elevenlabs_tts_with_timestamps(text: str, voice: str, out_mp3: str, org) -> tuple[list[dict] | None, str]:
    """
    Generate studio-grade narration via ElevenLabs `/with-timestamps` across all active connected accounts,
    returning exact word boundaries + engine tag (`elevenlabs`). Automatically fails over on quota/auth errors.
    """
    cands = get_provider_candidates(org, 'elevenlabs') if org else []
    if not cands:
        return None, ''
    vid = ELEVENLABS_VOICE_IDS.get(voice, ELEVENLABS_VOICE_IDS['eleven_adam'])
    url = f'https://api.elevenlabs.io/v1/text-to-speech/{vid}/with-timestamps'
    payload = {
        'text': text,
        'model_id': 'eleven_multilingual_v2',
        'voice_settings': {
            'stability': 0.42,
            'similarity_boost': 0.78,
            'style': 0.35,
            'use_speaker_boost': True,
        },
    }
    for cred_id, api_key, _acct in cands:
        try:
            resp = requests.post(
                url,
                headers={'xi-api-key': api_key, 'Content-Type': 'application/json'},
                json=payload,
                timeout=35,
            )
            if resp.status_code != 200:
                should_failover, is_inv = is_quota_or_auth_error(resp.status_code, resp.text)
                if should_failover:
                    mark_credential_issue(cred_id, f'ElevenLabs HTTP {resp.status_code}', is_invalid=is_inv, cooldown_hours=12)
                continue
            data = resp.json() or {}
            b64 = data.get('audio_base64')
            if not b64:
                continue
            with open(out_mp3, 'wb') as f:
                f.write(base64.b64decode(b64))
            align = data.get('alignment') or {}
            chars = align.get('characters') or []
            starts = align.get('character_start_times_seconds') or []
            ends = align.get('character_end_times_seconds') or []
            words = []
            cur_w, cur_st, cur_en = [], None, 0.0
            for ch, st, en in zip(chars, starts, ends):
                if ch.isspace():
                    if cur_w:
                        words.append({'word': ''.join(cur_w), 'start': float(cur_st or 0.0), 'end': float(cur_en)})
                        cur_w, cur_st = [], None
                else:
                    if cur_st is None:
                        cur_st = st
                    cur_w.append(ch)
                    cur_en = max(float(en), float(cur_st) + 0.05)
            if cur_w:
                words.append({'word': ''.join(cur_w), 'start': float(cur_st or 0.0), 'end': float(cur_en)})
            record_credential_usage(cred_id, units=len(text))
            return words, 'elevenlabs'
        except Exception as exc:
            logger.info('ElevenLabs TTS attempt skipped: %s', exc)
    return None, ''


def synthesize_scene_audio(
    text: str,
    voice: str,
    out_mp3: str,
    ffmpeg_exe: str,
    chunk_size: int = 4,
    org=None,
    rate: str = '-4%',
    avatar=None,
) -> tuple[float, list[dict], str]:
    """Generate Cloned Twin / ElevenLabs / Sarvam AI / Kokoro-82M / Edge-TTS narration + subtitle cues."""
    words = None
    voice_engine = 'edge_tts'
    v_str = str(voice or '')

    if org and not _is_testing_env():
        if avatar is not None:
            from .avatar_twin_service import synthesize_twin_voice
            tw_words, tw_eng = synthesize_twin_voice(org, avatar, text, out_mp3, ffmpeg_exe)
            if tw_words is not None and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 256:
                words = tw_words
                voice_engine = tw_eng
        if words is None and v_str.startswith('sarvam_'):
            from .ai_tools_service import sarvam_tts_audio
            ok_sv, sv_eng = sarvam_tts_audio(org, text, out_mp3, voice=v_str, ffmpeg_exe=ffmpeg_exe)
            if ok_sv:
                words = []
                voice_engine = sv_eng
        if words is None and v_str.startswith('kokoro_'):
            from .ai_tools_service import kokoro_hf_tts_audio
            ok_ko, ko_eng = kokoro_hf_tts_audio(org, text, out_mp3, voice=v_str, ffmpeg_exe=ffmpeg_exe)
            if ok_ko:
                words = []
                voice_engine = ko_eng
        if words is None:
            el_words, el_used = _elevenlabs_tts_with_timestamps(text, voice, out_mp3, org)
            if el_words is not None and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 256:
                words = el_words
                voice_engine = el_used
        if words is None:
            from .ai_tools_service import sarvam_tts_audio
            ok_sv, sv_eng = sarvam_tts_audio(org, text, out_mp3, voice='sarvam_anushka', ffmpeg_exe=ffmpeg_exe)
            if ok_sv:
                words = []
                voice_engine = sv_eng

    if words is None:
        try:
            edge_voice = voice if ('-' in v_str) else 'en-US-AndrewNeural'
            words = _run_async_safe(_edge_tts_synthesize_scene(text, edge_voice, out_mp3, rate=rate)) or []
            voice_engine = 'edge_tts'
        except Exception as exc:
            logger.warning('edge-tts failed, using fallback silence: %s', exc)
            words = []

    if org and not _is_testing_env() and words == [] and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 256:
        try:
            from .ai_tools_service import transcribe_audio_with_groq_whisper
            w_words = transcribe_audio_with_groq_whisper(org, out_mp3)
            if w_words:
                words = w_words
        except Exception:
            pass

    if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 256:
        dur = _probe_duration(ffmpeg_exe, out_mp3)
        if dur <= 0.2:
            dur = max(4.5, len(text.split()) / 2.3)
    else:
        dur = max(5.5, len(text.split()) / 2.3)
        subprocess.run(
            [
                ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error',
                '-f', 'lavfi', '-t', f'{dur:.2f}', '-i', 'anullsrc=r=44100:cl=stereo',
                '-c:a', 'libmp3lame', '-b:a', '128k', out_mp3,
            ],
            capture_output=True,
            timeout=30,
        )

    events = _build_karaoke_subtitle_events(words, text, dur, chunk_size=chunk_size)
    return dur, events, voice_engine


_GEMINI_MODEL_CACHE: dict[str, tuple[float, list[str]]] = {}


def _gemini_models_for(client, cache_key: str) -> list[str]:
    """Model names this key can use (cached 1h). Empty list if listing fails."""
    hit = _GEMINI_MODEL_CACHE.get(cache_key)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    names: list[str] = []
    try:
        for m in client.models.list():
            nm = (getattr(m, 'name', '') or '').split('/')[-1]
            if nm:
                names.append(nm)
    except Exception as exc:  # noqa: BLE001
        logger.info('Gemini model listing failed: %s', exc)
    _GEMINI_MODEL_CACHE[cache_key] = (time.time(), names)
    return names


def _pick_gemini_image_models(client, cache_key: str) -> tuple[list[str], list[str]]:
    """(imagen_models, flash_image_models): live models first, newest/fastest preferred."""
    names = _gemini_models_for(client, cache_key)
    def _ver(n: str) -> float:
        m = re.match(r'imagen-(\d+(?:\.\d+)?)', n)
        return float(m.group(1)) if m else 0.0

    # Newest version first; within a version the cheaper "fast" variant first.
    imagen = sorted((n for n in names if n.startswith('imagen-') and 'generate' in n),
                    key=lambda n: (_ver(n), 'fast' in n), reverse=True)
    flash = sorted((n for n in names if n.startswith('gemini-') and 'image' in n and 'embedding' not in n),
                   reverse=True)
    if not names:  # listing failed: fall back to known-current IDs
        imagen = ['imagen-4.0-fast-generate-001', 'imagen-4.0-generate-001']
        flash = ['gemini-2.5-flash-image']
    return imagen[:2], flash[:2]


def _pick_gemini_video_models(client, cache_key: str) -> list[str]:
    """Veo model IDs this key can use (live list preferred: veo-3.1-fast > veo-3.1 > veo-3.0 > veo-2.0)."""
    names = _gemini_models_for(client, cache_key)

    def _score(n: str) -> tuple[float, int]:
        m = re.match(r'veo-(\d+(?:\.\d+)?)', n)
        ver = float(m.group(1)) if m else 0.0
        fast = 1 if 'fast' in n else 0
        return (ver, fast)

    veos = sorted((n for n in names if n.startswith('veo-') and ('generate' in n or 'preview' in n)), key=_score, reverse=True)
    if not veos:
        veos = ['veo-3.1-fast-generate-preview', 'veo-3.0-fast-generate-001', 'veo-2.0-generate-001']
    return veos[:2]


def _fetch_gemini_video(
    visual_prompt: str,
    motion_prompt: str,
    ref_img_path: str | None,
    tmpdir: str,
    idx: int,
    org=None,
) -> tuple[str | None, str]:
    """
    Google Gemini Veo AI Video generation (`veo-3.1-fast` / `veo-3.0` / `veo-2.0`) using pooled `gemini` keys.
    Supports Image-to-Video when `ref_img_path` (selected People Photo or keyframe) is supplied.
    Never cools down a key simply for lacking Veo billing (`403`/`404`/not enabled).
    """
    cands = gemini_candidates(org, _gemini_configured)
    if not cands:
        return None, ''

    prompt_txt = f"{visual_prompt}. {motion_prompt}".strip('. ')
    from google import genai as _genai
    import hashlib as _hashlib

    for cred_id, gtok, acct_lbl in cands:
        try:
            client = _genai.Client(api_key=gtok) if gtok else get_gemini_client()
        except Exception:
            continue

        cache_key = _hashlib.sha256((gtok or 'env').encode()).hexdigest()[:16]
        veo_models = _pick_gemini_video_models(client, cache_key)
        img_obj = None
        if ref_img_path and os.path.exists(ref_img_path):
            try:
                img_obj = types.Image.from_file(location=ref_img_path)
            except Exception:
                img_obj = None

        for vmodel in veo_models:
            try:
                cfg = types.GenerateVideosConfig(aspect_ratio='9:16', duration_seconds=6)
                op = client.models.generate_videos(
                    model=vmodel,
                    prompt=prompt_txt,
                    image=img_obj,
                    config=cfg,
                )
                for _ in range(18):
                    if getattr(op, 'done', False):
                        break
                    time.sleep(5)
                    op = client.operations.get(op)
                resp = getattr(op, 'response', None) or getattr(op, 'result', None)
                gen_vids = getattr(resp, 'generated_videos', None) or []
                if gen_vids and getattr(gen_vids[0], 'video', None):
                    out_mp4 = os.path.join(tmpdir, f'veo_{idx}.mp4')
                    raw_bytes = client.files.download(file=gen_vids[0].video, destination=out_mp4)
                    if not os.path.exists(out_mp4) and isinstance(raw_bytes, (bytes, bytearray)) and len(raw_bytes) > 10_000:
                        with open(out_mp4, 'wb') as vf:
                            vf.write(raw_bytes)
                    if os.path.exists(out_mp4) and os.path.getsize(out_mp4) > 10_000:
                        if cred_id:
                            record_credential_usage(cred_id, units=1)
                        tag = 'gemini_veo_i2v' if img_obj else 'gemini_veo'
                        return out_mp4, (f'{tag}@{acct_lbl}' if acct_lbl not in ('gemini', 'env_gemini') else tag)
            except Exception as exc:
                err_s = str(exc)
                low = err_s.lower()
                logger.info('Gemini Veo (%s) unavailable: %s', vmodel, err_s[:180])
                # Free-tier / unbilled keys return billing/permission/not-found for Veo -> do NOT cool down key!
                if any(k in low for k in ('billing', 'not enabled', 'permission', 'not found', '403', '404', 'unsupported')):
                    continue
                if '429' in low or 'resource_exhausted' in low or 'quota' in low:
                    if cred_id:
                        mark_credential_issue(cred_id, err_s[:220], is_invalid=False)
                    break
                if '401' in low or 'api key not valid' in low:
                    if cred_id:
                        mark_credential_issue(cred_id, err_s[:220], is_invalid=True)
                    break
    return None, ''


def _fetch_gemini_image(prompt: str, tmpdir: str, idx: int, org=None) -> str | None:
    """Google Gemini Imagen 3/4 & Flash Image generator using pooled `gemini` keys or `.env` fallback."""
    cands = gemini_candidates(org, _gemini_configured)
    if not cands:
        return None

    from google import genai as _genai
    for cred_id, gtok, _ in cands:
        try:
            client = _genai.Client(api_key=gtok) if gtok else get_gemini_client()
        except Exception:
            continue

        import hashlib as _hashlib
        cache_key = _hashlib.sha256((gtok or 'env').encode()).hexdigest()[:16]
        imagen_models, flash_image_models = _pick_gemini_image_models(client, cache_key)
        for im_model in imagen_models:
            try:
                res = client.models.generate_images(
                    model=im_model,
                    prompt=prompt,
                    config=types.GenerateImagesConfig(number_of_images=1, aspect_ratio='9:16'),
                )
                gen = (getattr(res, 'generated_images', None) or [])
                if gen and getattr(gen[0], 'image', None) and getattr(gen[0].image, 'image_bytes', None):
                    out = os.path.join(tmpdir, f'gemini_im_{idx}.jpg')
                    with Image.open(io.BytesIO(gen[0].image.image_bytes)) as im:
                        im.convert('RGB').resize((1080, 1920), Image.Resampling.LANCZOS).save(out, 'JPEG', quality=92)
                    if cred_id:
                        record_credential_usage(cred_id, units=1)
                    return out
            except Exception as exc:
                logger.info('Gemini Imagen (%s) unavailable: %s', im_model, exc)

        for g_model in flash_image_models:
            try:
                resp = client.models.generate_content(
                    model=g_model,
                    contents=f'Generate a vertical 9:16 image: {prompt}',
                    config=types.GenerateContentConfig(response_modalities=['IMAGE']),
                )
                for cand in getattr(resp, 'candidates', None) or []:
                    for part in getattr(getattr(cand, 'content', None), 'parts', None) or []:
                        inline = getattr(part, 'inline_data', None)
                        if inline and getattr(inline, 'data', None):
                            raw = inline.data if isinstance(inline.data, (bytes, bytearray)) else base64.b64decode(inline.data)
                            out = os.path.join(tmpdir, f'gemini_flash_{idx}.jpg')
                            with Image.open(io.BytesIO(raw)) as im:
                                im.convert('RGB').resize((1080, 1920), Image.Resampling.LANCZOS).save(out, 'JPEG', quality=92)
                            if cred_id:
                                record_credential_usage(cred_id, units=1)
                            return out
            except Exception as exc:
                err_s = str(exc)
                logger.info('Gemini Flash Image (%s) unavailable: %s', g_model, err_s)
                should_fo, is_inv = is_quota_or_auth_error(None, err_s)
                if should_fo and cred_id:
                    mark_credential_issue(cred_id, err_s[:220], is_invalid=is_inv)
                    break

    return None


def _animate_image_with_hf(img_path: str, motion_prompt: str, hf_token: str, tmpdir: str, idx: int) -> str | None:
    """Open-source HF Image-to-Video (Wan2.2-I2V / LTX-Video / SVD) animation."""
    if not hf_token or not img_path or not os.path.exists(img_path):
        return None
    try:
        from huggingface_hub import InferenceClient
        client = InferenceClient(provider='auto', api_key=hf_token)
        with open(img_path, 'rb') as fp:
            img_bytes = fp.read()
        for i2v_model in (
            'Wan-AI/Wan2.2-I2V-A14B',
            'Wan-AI/Wan2.2-TI2V-5B',
            'Lightricks/LTX-Video',
            'stabilityai/stable-video-diffusion-img2vid-xt',
        ):
            try:
                vbytes = client.image_to_video(
                    img_bytes,
                    model=i2v_model,
                    prompt=motion_prompt or 'subtle natural character animation, soft cinema lighting',
                )
                if vbytes and len(vbytes) > 5000:
                    vp = os.path.join(tmpdir, f'hf_i2v_{idx}.mp4')
                    with open(vp, 'wb') as out:
                        out.write(vbytes)
                    return vp
            except Exception as exc:
                logger.info('HF image_to_video (%s) skipped: %s', i2v_model, exc)
    except Exception as exc:
        logger.info('HF I2V client setup failed: %s', exc)
    return None


def _fetch_hf_video_or_image(prompt: str, motion_prompt: str, hf_token: str, tmpdir: str, idx: int) -> tuple[str | None, str | None, str]:
    """Open-source Hugging Face Video (Wan2.2, LTX-Video, CogVideoX, Mochi, HunyuanVideo) + FLUX/SDXL."""
    if not hf_token:
        return None, None, ''
    from huggingface_hub import InferenceClient

    client = InferenceClient(provider='auto', api_key=hf_token)
    for model_id in (
        'Wan-AI/Wan2.2-TI2V-5B',
        'Lightricks/LTX-Video',
        'Wan-AI/Wan2.1-T2V-14B',
        'zai-org/CogVideoX-5b',
        'genmo/mochi-1-preview',
        'tencent/HunyuanVideo',
    ):
        try:
            vbytes = client.text_to_video(prompt=prompt, model=model_id)
            if vbytes and len(vbytes) > 5000:
                vp = os.path.join(tmpdir, f'hf_vid_{idx}.mp4')
                with open(vp, 'wb') as f:
                    f.write(vbytes)
                return vp, None, f'hf_{model_id.split("/")[-1]}'
        except Exception as exc:
            logger.info('HF text_to_video (%s) skipped: %s', model_id, exc)

    for img_model in (
        'black-forest-labs/FLUX.1-schnell',
        'black-forest-labs/FLUX.1-dev',
        'ByteDance/SDXL-Lightning',
        'playgroundai/playground-v2.5-1024px-aesthetic',
        'stabilityai/stable-diffusion-3.5-large',
    ):
        try:
            pil_img = client.text_to_image(prompt=prompt, model=img_model)
            if pil_img is not None:
                ip = os.path.join(tmpdir, f'hf_img_{idx}.jpg')
                pil_img.convert('RGB').resize((1080, 1920), Image.Resampling.LANCZOS).save(ip, 'JPEG', quality=92)
                anim = _animate_image_with_hf(ip, motion_prompt, hf_token, tmpdir, idx)
                if anim:
                    return anim, ip, 'hf_flux_i2v'
                return None, ip, f'hf_{img_model.split("/")[-1]}'
        except Exception as exc:
            logger.info('HF text_to_image (%s) skipped: %s', img_model, exc)

    return None, None, ''


_GRADIO_INFO_CACHE: dict[str, dict] = {}
_GRADIO_INFO_LOCK = threading.Lock()
_POLLINATIONS_IMG_LOCK = threading.Lock()
_LAST_POLLINATIONS_AT = {'ts': 0.0}

HF_IMAGE_SPACES = (
    ('hf_z_image_turbo', 'https://tongyi-mai-z-image-turbo.hf.space', '/generate', {'resolution': '720x1280 ( 9:16 )', 'steps': 8}),
    ('hf_flux_schnell', 'https://black-forest-labs-flux-1-schnell.hf.space', '/infer', {'width': 720, 'height': 1280, 'num_inference_steps': 4, 'randomize_seed': True}),
)

# Multi-Model AI Video Fleet + Native Gradio MCP endpoints (`/gradio_api/mcp/schema`)
HF_VIDEO_SPACES = (
    ('hf_wan2_2_aoti', 'https://zerogpu-aoti-wan2-2-fp8da-aoti-faster.hf.space', '/generate_video', 'input_image', {'steps': 6, 'duration_seconds': 4.5, 'randomize_seed': True}),
    ('hf_hunyuan_video_1_5', 'https://multimodalart-hunyuan-video-1-5.hf.space', '/generate', 'input_image', {'steps': 12}),
    ('hf_wan2_2_lightning', 'https://ast-1320-wan-2-2-14b-image-to-video-lightning.hf.space', '/generate_video', 'input_image', {'steps': 6, 'duration_seconds': 4.5}),
    ('hf_pyramid_flow', 'https://pyramid-flow-pyramid-flow.hf.space', '/generate_video', 'image', {'duration': 3, 'frames_per_second': 24}),
    ('hf_wan2_2_upsampler', 'https://upsampler-wan-2-2-14b-image-to-video.hf.space', '/generate_video', 'input_image', {'steps': 6, 'duration_seconds': 4.5, 'randomize_seed': True}),
    ('hf_wan2_2_preview', 'https://r3gm-wan2-2-fp8da-aoti-preview.hf.space', '/generate_video', 'input_image', {'steps': 6, 'duration_seconds': 4.5, 'randomize_seed': True}),
    ('hf_wan2_1_fast', 'https://multimodalart-wan2-1-fast.hf.space', '/generate_video', 'input_image', {'width': 512, 'height': 896, 'duration_seconds': 3.5}),
)

HF_T2V_SPACES = (
    ('hf_cogvideox_2b', 'https://zai-org-cogvideox-2b-space.hf.space', '/generate', {'num_inference_steps': 30}),
)


def _is_hf_host(url: str) -> bool:
    """Only Hugging Face's own hosts may receive the HF token."""
    from urllib.parse import urlparse
    try:
        parsed = urlparse(url or '')
    except ValueError:
        return False
    host = (parsed.hostname or '').lower()
    if parsed.scheme != 'https' or not host:
        return False
    return host.endswith('.hf.space') or host == 'huggingface.co' or host.endswith('.huggingface.co')


def _gradio_headers(hf_token: str = '', url: str = '') -> dict[str, str]:
    """Request headers for a Space call. The token is attached only when `url` is an HF host:
    a Space can return a media URL on any server, which must never see the token."""
    headers = {'User-Agent': img_sources.UA}
    if (hf_token or '').strip() and _is_hf_host(url):
        headers['Authorization'] = f'Bearer {hf_token.strip()}'
    return headers


def _get_gradio_endpoint_params(host: str, endpoint: str, hf_token: str = '') -> list[dict]:
    cache_key = f'{host}{endpoint}'
    with _GRADIO_INFO_LOCK:
        cached = _GRADIO_INFO_CACHE.get(cache_key)
    if cached is not None:
        return cached
    info_resp = requests.get(f'{host}/gradio_api/info', headers=_gradio_headers(hf_token, host), timeout=12)
    if info_resp.status_code != 200:
        return []
    info = info_resp.json() or {}
    params = ((info.get('named_endpoints') or {}).get(endpoint) or {}).get('parameters') or []
    with _GRADIO_INFO_LOCK:
        _GRADIO_INFO_CACHE[cache_key] = params
    return params


def _extract_gradio_media_url(obj, host: str) -> str | None:
    """Recursively find the returned image/video URL or file path inside Gradio SSE output."""
    if isinstance(obj, dict):
        if isinstance(obj.get('video'), dict):
            nested = _extract_gradio_media_url(obj['video'], host)
            if nested:
                return nested
        if isinstance(obj.get('image'), dict):
            nested = _extract_gradio_media_url(obj['image'], host)
            if nested:
                return nested
        url = obj.get('url')
        if isinstance(url, str) and url.startswith('http'):
            return url
        path = obj.get('path')
        if isinstance(path, str) and path:
            return f'{host}/gradio_api/file={path}'
        for v in obj.values():
            nested = _extract_gradio_media_url(v, host)
            if nested:
                return nested
    elif isinstance(obj, list):
        for item in obj:
            nested = _extract_gradio_media_url(item, host)
            if nested:
                return nested
    elif isinstance(obj, str) and obj.startswith('http'):
        return obj
    return None


def _gradio_space_predict(
    host: str,
    endpoint: str,
    overrides: dict,
    *,
    upload_image_path: str | None = None,
    upload_param_name: str = 'input_image',
    hf_token: str = '',
    timeout_sec: int = 130,
) -> tuple[str | None, int | None, str]:
    """
    Invoke a public Hugging Face ZeroGPU Gradio Space asynchronously via SSE.
    Returns `(media_url, http_status, error_message)` so multi-account failover
    can distinguish quota/auth errors from transient network issues.
    """
    headers = _gradio_headers(hf_token, host)
    params = _get_gradio_endpoint_params(host, endpoint, hf_token=hf_token)
    if not params:
        return None, None, 'endpoint_info_unavailable'

    uploaded_ref = None
    if upload_image_path and os.path.exists(upload_image_path):
        with open(upload_image_path, 'rb') as fp:
            up = requests.post(
                f'{host}/gradio_api/upload',
                headers=headers,
                files={'files': (os.path.basename(upload_image_path), fp.read(), 'image/jpeg')},
                timeout=20,
            )
        if up.status_code != 200:
            return None, up.status_code, (up.text or '')[:200]
        paths = up.json() or []
        if not paths:
            return None, 200, 'upload_empty'
        uploaded_ref = {'path': paths[0], 'meta': {'_type': 'gradio.FileData'}}

    payload_data = []
    for p in params:
        pname = p.get('parameter_name') or p.get('label') or ''
        if uploaded_ref is not None and pname == upload_param_name:
            payload_data.append(uploaded_ref)
        elif pname in overrides:
            payload_data.append(overrides[pname])
        else:
            payload_data.append(p.get('parameter_default'))

    call_resp = requests.post(
        f'{host}/gradio_api/call{endpoint}',
        headers={**headers, 'Content-Type': 'application/json'},
        json={'data': payload_data},
        timeout=20,
    )
    if call_resp.status_code != 200:
        return None, call_resp.status_code, (call_resp.text or '')[:240]
    event_id = (call_resp.json() or {}).get('event_id')
    if not event_id:
        return None, 200, 'missing_event_id'

    stream = requests.get(
        f'{host}/gradio_api/call{endpoint}/{event_id}',
        headers=headers,
        stream=True,
        timeout=timeout_sec,
    )
    if stream.status_code != 200:
        return None, stream.status_code, (stream.text or '')[:240]
    last_event = ''
    for line in stream.iter_lines(decode_unicode=True):
        if not line:
            continue
        if line.startswith('event:'):
            last_event = line[6:].strip()
        elif line.startswith('data:'):
            raw_data = line[5:].strip()
            if last_event == 'error':
                return None, 429 if 'quota' in raw_data.lower() else None, raw_data[:260]
            if last_event == 'complete':
                parsed = json.loads(raw_data)
                return _extract_gradio_media_url(parsed, host), 200, ''
    return None, None, 'sse_closed'


def _gradio_call_with_failover(
    host: str,
    endpoint: str,
    overrides: dict,
    *,
    upload_image_path: str | None = None,
    upload_param_name: str = 'input_image',
    hf_candidates: list[tuple[int | None, str, str]] | None = None,
    scene_idx: int = 0,
    timeout_sec: int = 120,
    gpu_cost_sec: int = 18,
) -> tuple[str | None, str, str]:
    """Try Space prediction across active HF accounts first, failing over on 401/402/429/ZeroGPU quota, then anonymous."""
    pool = list(hf_candidates or [])
    if pool:
        start = scene_idx % len(pool)
        ordered = [pool[(start + i) % len(pool)] for i in range(len(pool))]
    else:
        ordered = []
    # Append anonymous fallback at the end only if no authenticated account succeeded
    ordered.append((None, '', 'anonymous'))

    for cred_id, tok, acct_lbl in ordered:
        res = _gradio_space_predict(
            host,
            endpoint,
            overrides,
            upload_image_path=upload_image_path,
            upload_param_name=upload_param_name,
            hf_token=tok,
            timeout_sec=timeout_sec,
        )
        # Support tests/mocks returning either bare URL string or 3-tuple
        if isinstance(res, tuple):
            media_url, status_code, err_msg = res
        else:
            media_url, status_code, err_msg = res, (200 if res else None), ''

        if media_url:
            if cred_id:
                record_credential_usage(cred_id, gpu_sec=gpu_cost_sec)
            return media_url, tok, acct_lbl

        should_failover, is_invalid = is_quota_or_auth_error(status_code, err_msg)
        if cred_id and should_failover:
            mark_credential_issue(cred_id, err_msg or f'HTTP {status_code}', is_invalid=is_invalid)
            continue
        # Non-quota space error (or anonymous failed): move to next space
        if not should_failover:
            break
    return None, '', ''


def _fetch_hf_space_image(
    prompt: str,
    out_jpg: str,
    idx: int,
    hf_token: str = '',
    hf_candidates: list[tuple[int | None, str, str]] | None = None,
) -> tuple[str | None, str]:
    """Free Hugging Face ZeroGPU Image Spaces (`Z-Image-Turbo 9:16`, `FLUX.1-schnell`) with multi-account failover."""
    clean_p = re.sub(r'\s+', ' ', prompt or '').strip()[:360]
    if not clean_p:
        return None, ''
    cands = hf_candidates if hf_candidates is not None else ([(None, hf_token, 'hf')] if hf_token else [])
    order = [HF_IMAGE_SPACES[(idx + k) % len(HF_IMAGE_SPACES)] for k in range(len(HF_IMAGE_SPACES))]
    for engine_name, host, endpoint, extra in order:
        try:
            overrides = {'prompt': clean_p, 'seed': 100 + idx, **extra}
            media_url, used_tok, _ = _gradio_call_with_failover(
                host,
                endpoint,
                overrides,
                hf_candidates=cands,
                scene_idx=idx,
                timeout_sec=45,
                gpu_cost_sec=4,
            )
            if media_url:
                r = requests.get(media_url, headers=_gradio_headers(used_tok, media_url), timeout=25)
                if r.status_code == 200 and len(r.content) > 5000:
                    with Image.open(io.BytesIO(r.content)) as im:
                        im.convert('RGB').resize((1080, 1920), Image.Resampling.LANCZOS).save(out_jpg, 'JPEG', quality=92)
                        return out_jpg, engine_name
        except Exception as exc:
            logger.info('HF Image Space (%s) skipped: %s', engine_name, exc)
    return None, ''


def _animate_via_hf_video_spaces(
    img_path: str,
    motion_prompt: str,
    visual_prompt: str,
    hf_token: str,
    tmpdir: str,
    idx: int,
    hf_candidates: list[tuple[int | None, str, str]] | None = None,
) -> tuple[str | None, str]:
    """
    Combine & rotate across ALL open-source Hugging Face ZeroGPU video models
    (`Wan 2.2 AOTI`, `Hunyuan-Video 1.5`, `Wan 2.2 Lightning`, `Pyramid-Flow`,
    `Wan 2.2 Upsampler`, `Wan 2.1 Fast`, `Lightricks LTX-Video`, and `CogVideoX-2B`)
    with automatic multi-account quota failover.
    """
    if not img_path or not os.path.exists(img_path):
        return None, ''
    cands = hf_candidates if hf_candidates is not None else ([(None, hf_token, 'hf')] if hf_token else [])
    anim_prompt = re.sub(r'\s+', ' ', f'{motion_prompt or "smooth natural cinema animation, gentle character movement, blinking eyes"}, {visual_prompt[:140]}').strip(' ,')
    order = [HF_VIDEO_SPACES[(idx + k) % len(HF_VIDEO_SPACES)] for k in range(len(HF_VIDEO_SPACES))]
    for engine_name, host, endpoint, img_param, extra in order:
        try:
            overrides = {'prompt': anim_prompt[:280], 'seed': 42 + idx, **extra}
            media_url, used_tok, _ = _gradio_call_with_failover(
                host,
                endpoint,
                overrides,
                upload_image_path=img_path,
                upload_param_name=img_param,
                hf_candidates=cands,
                scene_idx=idx,
                timeout_sec=110,
                gpu_cost_sec=18,
            )
            if media_url:
                vr = requests.get(media_url, headers=_gradio_headers(used_tok, media_url), timeout=45)
                if vr.status_code == 200 and len(vr.content) > 20_000 and b'ftyp' in vr.content[:64]:
                    vp = os.path.join(tmpdir, f'{engine_name}_{idx}.mp4')
                    with open(vp, 'wb') as out:
                        out.write(vr.content)
                    return vp, engine_name
        except Exception as exc:
            logger.info('HF Video Space (%s) skipped: %s', engine_name, exc)

    # Lightricks LTX-Video Distilled I2V Space fallback
    try:
        ltx_host = 'https://lightricks-ltx-video-distilled.hf.space'
        media_url, used_tok, _ = _gradio_call_with_failover(
            ltx_host,
            '/image_to_video',
            {
                'prompt': anim_prompt[:260],
                'height_ui': 896,
                'width_ui': 512,
                'duration_ui': 3,
                'seed_ui': 77 + idx,
                'randomize_seed': True,
            },
            upload_image_path=img_path,
            upload_param_name='input_image_filepath',
            hf_candidates=cands,
            scene_idx=idx,
            timeout_sec=110,
            gpu_cost_sec=18,
        )
        if media_url:
            vr = requests.get(media_url, headers=_gradio_headers(used_tok, media_url), timeout=45)
            if vr.status_code == 200 and len(vr.content) > 20_000 and b'ftyp' in vr.content[:64]:
                vp = os.path.join(tmpdir, f'hf_ltx_space_{idx}.mp4')
                with open(vp, 'wb') as out:
                    out.write(vr.content)
                return vp, 'hf_ltx_video_space'
    except Exception as exc:
        logger.info('HF LTX-Video Space skipped: %s', exc)

    # CogVideoX-2B Text-to-Video Space fallback
    for engine_name, host, endpoint, extra in HF_T2V_SPACES:
        try:
            media_url, used_tok, _ = _gradio_call_with_failover(
                host,
                endpoint,
                {'prompt': anim_prompt[:260], **extra},
                hf_candidates=cands,
                scene_idx=idx,
                timeout_sec=110,
                gpu_cost_sec=20,
            )
            if media_url:
                vr = requests.get(media_url, headers=_gradio_headers(used_tok, media_url), timeout=45)
                if vr.status_code == 200 and len(vr.content) > 20_000 and b'ftyp' in vr.content[:64]:
                    vp = os.path.join(tmpdir, f'{engine_name}_{idx}.mp4')
                    with open(vp, 'wb') as out:
                        out.write(vr.content)
                    return vp, engine_name
        except Exception as exc:
            logger.info('HF T2V Space (%s) skipped: %s', engine_name, exc)

    return None, ''


def _fetch_ai_horde_image(prompt: str, tmpdir: str, idx: int) -> str | None:
    """Crowdsourced Free Open-Source AI Horde GPU cluster (`stablehorde.net`, free anonymous API key)."""
    api_key = (os.getenv('AI_HORDE_API_KEY') or '0000000000').strip()
    headers = {'apikey': api_key, 'Content-Type': 'application/json', 'Client-Agent': 'SocialSync:1.0:open'}
    try:
        submit = requests.post(
            'https://stablehorde.net/api/v2/generate/async',
            headers=headers,
            json={
                'prompt': re.sub(r'\s+', ' ', prompt)[:320],
                'params': {'width': 576, 'height': 1024, 'steps': 18, 'n': 1, 'cfg_scale': 7.0},
                'models': ['FLUX.1 [schnell]', 'SDXL 1.0', 'AlbedoBase XL (SDXL)'],
                'nsfw': False,
                'censor_nsfw': True,
            },
            timeout=12,
        )
        if submit.status_code not in (200, 202):
            return None
        gen_id = (submit.json() or {}).get('id')
        if not gen_id:
            return None
        for _ in range(8):
            time.sleep(2.5)
            chk = requests.get(f'https://stablehorde.net/api/v2/generate/check/{gen_id}', headers=headers, timeout=10).json()
            if chk.get('done'):
                res = requests.get(f'https://stablehorde.net/api/v2/generate/status/{gen_id}', headers=headers, timeout=12).json()
                gens = res.get('generations') or []
                if gens and gens[0].get('img'):
                    img_val = gens[0]['img']
                    if img_val.startswith('http'):
                        raw = requests.get(img_val, timeout=20).content
                    else:
                        raw = base64.b64decode(img_val)
                    out = os.path.join(tmpdir, f'horde_{idx}.jpg')
                    with Image.open(io.BytesIO(raw)) as im:
                        im.convert('RGB').resize((1080, 1920), Image.Resampling.LANCZOS).save(out, 'JPEG', quality=92)
                    return out
                break
            if not chk.get('is_possible', True):
                break
    except Exception as exc:
        logger.info('AI Horde skipped: %s', exc)
    return None


def _fetch_pollinations_flux_image(prompt: str, out_jpg: str, idx: int) -> tuple[str | None, str]:
    """
    Free zero-key Open-Source Pollinations Image engine (`sana`), spaced safely
    across worker threads so parallel scene workers never trigger burst HTTP 429 limits.
    """
    clean_p = re.sub(r'\s+', ' ', prompt or '').strip()[:260]
    if not clean_p:
        return None, ''
    attempts = (('sana', 0), ('sana', 2.0), ('', 2.5))
    for attempt_no, (pmodel, wait_s) in enumerate(attempts):
        if wait_s:
            time.sleep(wait_s)
        try:
            with _POLLINATIONS_IMG_LOCK:
                elapsed = time.time() - _LAST_POLLINATIONS_AT['ts']
                if elapsed < 4.2 and not _is_testing_env():
                    time.sleep(4.2 - elapsed)
                _LAST_POLLINATIONS_AT['ts'] = time.time()
            q_model = f'&model={pmodel}' if pmodel else ''
            seed = 200 + idx + attempt_no * 37
            url = (
                f'https://image.pollinations.ai/prompt/{quote(clean_p)}'
                f'?width=720&height=1280&nologo=true{q_model}&seed={seed}'
            )
            r = requests.get(url, timeout=24, headers={'User-Agent': img_sources.UA})
            if r.status_code == 200 and r.content and len(r.content) > 5000:
                with Image.open(io.BytesIO(r.content)) as im:
                    rgb = im.convert('RGB').resize((1080, 1920), Image.Resampling.LANCZOS)
                    rgb.save(out_jpg, 'JPEG', quality=92)
                    return out_jpg, f'pollinations_{pmodel or "auto"}'
        except Exception as exc:
            logger.info('Pollinations (%s, try %s) skipped: %s', pmodel or 'auto', attempt_no + 1, exc)
    return None, ''


def _is_testing_env() -> bool:
    return bool(getattr(settings, 'TESTING', False) or ('test' in sys.argv))


def _fetch_pexels_vertical_video(query: str, pexels_key: str, tmpdir: str, idx: int) -> str | None:
    if not pexels_key:
        return None
    try:
        resp = requests.get(
            'https://api.pexels.com/videos/search',
            headers={'Authorization': pexels_key},
            params={'query': query or 'city life sunset', 'orientation': 'portrait', 'per_page': 4},
            timeout=15,
        )
        if resp.status_code != 200:
            return None
        videos = (resp.json() or {}).get('videos') or []
        if not videos:
            return None
        chosen = videos[idx % len(videos)]
        files = chosen.get('video_files') or []
        hd = [f for f in files if (f.get('width') or 0) >= 720 and f.get('file_type') == 'video/mp4']
        target = hd[0] if hd else (files[0] if files else None)
        if not target or not target.get('link'):
            return None
        vr = requests.get(target['link'], timeout=45)
        if vr.status_code == 200 and len(vr.content) > 10_000:
            vp = os.path.join(tmpdir, f'pexels_{idx}.mp4')
            with open(vp, 'wb') as f:
                f.write(vr.content)
            return vp
    except Exception as exc:
        logger.info('Pexels fetch skipped: %s', exc)
    return None


# A paid video job was (or may have been) created but did not finish in time.
# Callers must stop trying other endpoints/accounts for this scene so we never pay twice.
PAID_JOB_PENDING = 202
PAID_VIDEO_POLL_SECONDS = 240


def _fetch_fal_ai_video(
    visual_prompt: str,
    motion_prompt: str,
    img_src: str | None,
    fal_key: str,
    tmpdir: str,
    idx: int,
) -> tuple[str | None, str, int | None, str]:
    """Generate real moving 9:16 AI video via fal.ai Queue API (`wan/v2.2-a14b` or `ltx-video`)."""
    if not fal_key:
        return None, '', None, 'missing key'
    headers = {'Authorization': f'Key {fal_key}', 'Content-Type': 'application/json'}
    prompt_txt = f"{visual_prompt}. {motion_prompt}".strip('. ')
    data_uri = None
    if img_src and os.path.exists(img_src):
        try:
            with open(img_src, 'rb') as fp:
                data_uri = 'data:image/jpeg;base64,' + base64.b64encode(fp.read()).decode('ascii')
        except Exception:
            data_uri = None

    endpoints = (
        [
            ('fal-ai/wan/v2.2-a14b/image-to-video', {'image_url': data_uri, 'prompt': prompt_txt, 'aspect_ratio': '9:16', 'resolution': '480p'}, 'fal_wan_22'),
            ('fal-ai/ltx-video/image-to-video', {'image_url': data_uri, 'prompt': prompt_txt}, 'fal_ltx_video'),
        ]
        if data_uri
        else [
            ('fal-ai/wan/v2.2-5b/text-to-video', {'prompt': prompt_txt, 'aspect_ratio': '9:16', 'resolution': '480p'}, 'fal_wan_22'),
            ('fal-ai/ltx-video', {'prompt': prompt_txt, 'aspect_ratio': '9:16'}, 'fal_ltx_video'),
        ]
    )

    last_code, last_msg = None, ''
    for ep, body, eng_name in endpoints:
        try:
            try:
                sub = requests.post(f'https://queue.fal.run/{ep}', headers=headers, json=body, timeout=30)
            except requests.exceptions.ReadTimeout:
                # The paid job may exist even though we got no answer: never submit another.
                return None, '', PAID_JOB_PENDING, 'fal.ai did not confirm the job in time (not resubmitted).'
            if sub.status_code not in (200, 201, 202):
                last_code, last_msg = sub.status_code, sub.text[:200]
                if sub.status_code in (401, 402, 403, 429):
                    return None, '', last_code, last_msg
                continue
            sjson = sub.json() or {}
            status_url = sjson.get('status_url')
            resp_url = sjson.get('response_url')
            video_url = ((sjson.get('video') or {}) if isinstance(sjson.get('video'), dict) else {}).get('url')
            if status_url and not video_url:
                finished = False
                deadline = time.time() + PAID_VIDEO_POLL_SECONDS
                while time.time() < deadline:
                    time.sleep(3)
                    try:
                        st = requests.get(status_url, headers=headers, timeout=12)
                    except requests.RequestException:
                        continue
                    if st.status_code in (200, 202):
                        st_j = st.json() or {}
                        if st_j.get('status') == 'COMPLETED':
                            rr = requests.get(resp_url or status_url, headers=headers, timeout=15)
                            r_j = rr.json() if rr.status_code == 200 else {}
                            video_url = ((r_j.get('video') or {}) if isinstance(r_j.get('video'), dict) else {}).get('url') or r_j.get('video_url')
                            finished = True
                            break
                        if st_j.get('status') in ('FAILED', 'CANCELLED', 'ERROR'):
                            finished = True
                            break
                if not finished:
                    # Still running after the wait: cancel it and stop, rather than paying
                    # for a second job on the next endpoint or account.
                    cancel_url = sjson.get('cancel_url')
                    if cancel_url:
                        try:
                            requests.put(cancel_url, headers=headers, timeout=10)
                        except requests.RequestException:
                            pass
                    return None, '', PAID_JOB_PENDING, f'fal.ai job still running after {PAID_VIDEO_POLL_SECONDS}s (cancelled, not resubmitted).'
            if video_url:
                vr = requests.get(video_url, timeout=45)
                if vr.status_code == 200 and len(vr.content) > 15_000:
                    vp = os.path.join(tmpdir, f'fal_{idx}.mp4')
                    with open(vp, 'wb') as f:
                        f.write(vr.content)
                    return vp, eng_name, 200, ''
        except Exception as exc:
            last_msg = str(exc)[:180]
    return None, '', last_code, last_msg


def _fetch_replicate_video(
    visual_prompt: str,
    motion_prompt: str,
    img_src: str | None,
    rep_tok: str,
    tmpdir: str,
    idx: int,
) -> tuple[str | None, str, int | None, str]:
    """Generate real moving 9:16 AI video via Replicate REST API (`wan-2.2-fast` or `minimax/video-01`)."""
    if not rep_tok:
        return None, '', None, 'missing token'
    headers = {'Authorization': f'Bearer {rep_tok}', 'Content-Type': 'application/json', 'Prefer': 'wait=60'}
    prompt_txt = f"{visual_prompt}. {motion_prompt}".strip('. ')
    data_uri = None
    if img_src and os.path.exists(img_src):
        try:
            with open(img_src, 'rb') as fp:
                data_uri = 'data:image/jpeg;base64,' + base64.b64encode(fp.read()).decode('ascii')
        except Exception:
            data_uri = None

    models = (
        [('wan-video/wan-2.2-i2v-fast', {'image': data_uri, 'prompt': prompt_txt}, 'replicate_wan_22')]
        if data_uri
        else [
            ('wan-video/wan-2.2-t2v-fast', {'prompt': prompt_txt, 'aspect_ratio': '9:16'}, 'replicate_wan_22'),
            # minimax/video-01-live is image-to-video only; video-01 takes a text prompt.
            ('minimax/video-01', {'prompt': prompt_txt}, 'replicate_minimax'),
        ]
    )

    last_code, last_msg = None, ''
    for model_slug, inp, eng_name in models:
        try:
            try:
                pr = requests.post(
                    f'https://api.replicate.com/v1/models/{model_slug}/predictions',
                    headers=headers,
                    json={'input': inp},
                    timeout=75,
                )
            except requests.exceptions.ReadTimeout:
                return None, '', PAID_JOB_PENDING, 'Replicate did not confirm the prediction in time (not resubmitted).'
            if pr.status_code not in (200, 201, 202):
                last_code, last_msg = pr.status_code, pr.text[:200]
                if pr.status_code in (401, 402, 403, 429):
                    return None, '', last_code, last_msg
                continue
            pjson = pr.json() or {}
            get_url = (pjson.get('urls') or {}).get('get')
            output = pjson.get('output')
            status_val = pjson.get('status')
            if status_val not in ('succeeded', 'failed', 'canceled') and get_url:
                deadline = time.time() + PAID_VIDEO_POLL_SECONDS
                while time.time() < deadline:
                    time.sleep(3)
                    try:
                        gr = requests.get(get_url, headers={'Authorization': f'Bearer {rep_tok}'}, timeout=15)
                    except requests.RequestException:
                        continue
                    if gr.status_code == 200:
                        gj = gr.json() or {}
                        output = gj.get('output')
                        status_val = gj.get('status')
                        if status_val in ('succeeded', 'failed', 'canceled'):
                            break
                if status_val not in ('succeeded', 'failed', 'canceled'):
                    cancel_url = (pjson.get('urls') or {}).get('cancel')
                    if cancel_url:
                        try:
                            requests.post(cancel_url, headers={'Authorization': f'Bearer {rep_tok}'}, timeout=10)
                        except requests.RequestException:
                            pass
                    return None, '', PAID_JOB_PENDING, f'Replicate job still running after {PAID_VIDEO_POLL_SECONDS}s (cancelled, not resubmitted).'
            out_url = output[0] if isinstance(output, list) and output else (output if isinstance(output, str) else None)
            if out_url and out_url.startswith('http'):
                vr = requests.get(out_url, timeout=45)
                if vr.status_code == 200 and len(vr.content) > 15_000:
                    vp = os.path.join(tmpdir, f'rep_{idx}.mp4')
                    with open(vp, 'wb') as f:
                        f.write(vr.content)
                    return vp, eng_name, 200, ''
        except Exception as exc:
            last_msg = str(exc)[:180]
    return None, '', last_code, last_msg


def _fetch_pixabay_video(query: str, tmpdir: str, idx: int, pix_key: str = '') -> str | None:
    """Optional free Pixabay HD stock videos (pooled key or `PIXABAY_API_KEY`)."""
    pix_key = (pix_key or os.getenv('PIXABAY_API_KEY') or '').strip()
    if not pix_key:
        return None
    try:
        resp = requests.get(
            'https://pixabay.com/api/videos/',
            params={'key': pix_key, 'q': query or 'nature light', 'per_page': 4, 'safesearch': 'true'},
            timeout=15,
        )
        if resp.status_code != 200:
            return None
        hits = (resp.json() or {}).get('hits') or []
        if not hits:
            return None
        vids = hits[idx % len(hits)].get('videos') or {}
        url = (vids.get('medium') or vids.get('small') or vids.get('large') or {}).get('url')
        if url:
            vr = requests.get(url, timeout=40)
            if vr.status_code == 200 and len(vr.content) > 10_000:
                vp = os.path.join(tmpdir, f'pixabay_{idx}.mp4')
                with open(vp, 'wb') as f:
                    f.write(vr.content)
                return vp
    except Exception as exc:
        from apps.social_accounts.redaction import scrub_secrets
        logger.info('Pixabay fetch skipped: %s', scrub_secrets(exc))
    return None


def _fetch_wikimedia_open_video(query: str, tmpdir: str, idx: int) -> str | None:
    """Free Open-Source Wikimedia Commons Video API (Creative Commons / Public Domain HD videos, no API key)."""
    try:
        resp = requests.get(
            'https://commons.wikimedia.org/w/api.php',
            params={
                'action': 'query',
                'generator': 'search',
                'gsrnamespace': 6,
                'gsrsearch': f'{query or "city timelapse"} filetype:video',
                'gsrlimit': 5,
                'prop': 'videoinfo',
                'viprop': 'url|mime|size',
                'format': 'json',
            },
            headers={'User-Agent': img_sources.UA},
            timeout=15,
        )
        if resp.status_code != 200:
            return None
        pages = ((resp.json() or {}).get('query') or {}).get('pages') or {}
        candidates = []
        for p in pages.values():
            vi = (p.get('videoinfo') or [{}])[0]
            vurl = vi.get('url') or ''
            size = int(vi.get('size') or 0)
            if vurl and 50_000 < size < 35 * 1024 * 1024:
                candidates.append(vurl)
        if not candidates:
            return None
        chosen = candidates[idx % len(candidates)]
        ext = '.webm' if '.webm' in chosen.lower() else '.mp4'
        vr = requests.get(chosen, headers={'User-Agent': img_sources.UA}, timeout=45)
        if vr.status_code == 200 and len(vr.content) > 15_000:
            vp = os.path.join(tmpdir, f'wikimedia_{idx}{ext}')
            with open(vp, 'wb') as f:
                f.write(vr.content)
            return vp
    except Exception as exc:
        logger.info('Wikimedia open video skipped: %s', exc)
    return None


def _fetch_wikimedia_open_image(query: str, out_jpg: str, idx: int) -> str | None:
    """Free Open-Source Wikimedia Commons Bitmap/Photo API (Creative Commons / Public Domain, zero API key)."""
    for q in (query, 'India technology', 'city sunset', 'sunrise landscape'):
        q_clean = re.sub(r'[^A-Za-z0-9 ]+', ' ', q or '').strip()
        if not q_clean:
            continue
        try:
            resp = requests.get(
                'https://commons.wikimedia.org/w/api.php',
                params={
                    'action': 'query',
                    'generator': 'search',
                    'gsrnamespace': 6,
                    'gsrsearch': f'{q_clean} filetype:bitmap',
                    'gsrlimit': 6,
                    'prop': 'imageinfo',
                    'iiprop': 'url|mime|size',
                    'iiurlwidth': 1080,
                    'format': 'json',
                },
                headers={'User-Agent': img_sources.UA},
                timeout=12,
            )
            if resp.status_code != 200:
                continue
            pages = ((resp.json() or {}).get('query') or {}).get('pages') or {}
            urls = []
            for p in pages.values():
                ii = (p.get('imageinfo') or [{}])[0]
                u = ii.get('thumburl') or ii.get('url') or ''
                mime = (ii.get('mime') or '').lower()
                if u and ('jpeg' in mime or 'jpg' in mime or 'png' in mime):
                    urls.append(u)
            if urls:
                chosen = urls[idx % len(urls)]
                ir = requests.get(chosen, headers={'User-Agent': img_sources.UA}, timeout=18)
                if ir.status_code == 200 and len(ir.content) > 8000:
                    with Image.open(io.BytesIO(ir.content)) as im:
                        im.convert('RGB').resize((1080, 1920), Image.Resampling.LANCZOS).save(out_jpg, 'JPEG', quality=92)
                        return out_jpg
        except Exception as exc:
            logger.info('Wikimedia image skipped: %s', exc)
    return None


def _render_fallback_scene_image(scene: dict, out_jpg: str, idx: int, org_name: str = '') -> tuple[str, str]:
    """Editorial dark-grid motion-card canvas fallback so scenes never render blank empty gradients."""
    tmp_bg = out_jpg + '.bg.png'
    tmp_card = out_jpg + '.card.png'
    render_dark_ui_grid_bg(tmp_bg, idx)
    render_dark_ui_card_png(scene, scene.get('editorial_title') or '', org_name, idx, tmp_card)
    with Image.open(tmp_bg).convert('RGBA') as bg, Image.open(tmp_card).convert('RGBA') as card:
        bg.alpha_composite(card, (60, 210))
        bg.convert('RGB').save(out_jpg, 'JPEG', quality=92)
    for fp in (tmp_bg, tmp_card):
        try:
            os.remove(fp)
        except OSError:
            pass
    return out_jpg, 'editorial_canvas'


def _render_abaa_title_png(editorial_title: str, out_png: str) -> str:
    """Top-left serif chapter heading: Lora-Regular white + Lora-Italic gold (#F5B749) + gold bar."""
    img = Image.new('RGBA', (1080, 420), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font_reg = _load_font('Lora-Regular.ttf', 62)
    font_ital = _load_font('Lora-Italic.ttf', 64)

    parts = re.split(r'(\*[^*]+\*)', (editorial_title or '').strip())
    tokens = []
    for part in parts:
        if not part:
            continue
        is_emph = part.startswith('*') and part.endswith('*') and len(part) > 2
        clean = part[1:-1] if is_emph else part
        for w in clean.split():
            tokens.append((w, is_emph))

    lines = []
    cur_line = []
    cur_w = 0
    space_w = draw.textbbox((0, 0), ' ', font=font_reg)[2]
    for word, is_emph in tokens:
        f = font_ital if is_emph else font_reg
        w_px = draw.textbbox((0, 0), word, font=f)[2]
        if cur_line and cur_w + space_w + w_px > 860:
            lines.append(cur_line)
            cur_line = [(word, is_emph)]
            cur_w = w_px
        else:
            cur_line.append((word, is_emph))
            cur_w = (cur_w + space_w + w_px) if cur_line[:-1] else w_px
    if cur_line:
        lines.append(cur_line)

    y = 48
    for line in lines[:3]:
        x = 96
        for word, is_emph in line:
            f = font_ital if is_emph else font_reg
            color = (245, 183, 73, 255) if is_emph else (255, 255, 255, 255)
            draw.text((x + 2, y + 3), word, font=f, fill=(0, 0, 0, 170))
            draw.text((x, y), word, font=f, fill=color)
            x += draw.textbbox((0, 0), word, font=f)[2] + space_w
        y += 78

    if lines:
        draw.rectangle([96, y + 6, 360, y + 9], fill=(245, 183, 73, 190))

    img.save(out_png, 'PNG')
    return out_png


def _render_karaoke_subtitle_png(words: list[str], active_idx: int, out_png: str) -> str:
    """
    Lower-third translucent frosted pill with clean Lora-Regular typography and
    optional single-keyword gold (#F5B749) emphasis (minimal distraction over visuals).
    """
    img = Image.new('RGBA', (1080, 220), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _load_font('Lora-Regular.ttf', 40)
    space_w = draw.textbbox((0, 0), ' ', font=font)[2]

    lines = []
    cur = []
    cur_w = 0
    for idx, w in enumerate(words):
        w_px = draw.textbbox((0, 0), w, font=font)[2]
        if cur and cur_w + space_w + w_px > 780:
            lines.append(cur)
            cur = [(w, idx == active_idx, w_px)]
            cur_w = w_px
        else:
            cur.append((w, idx == active_idx, w_px))
            cur_w = (cur_w + space_w + w_px) if len(cur) > 1 else w_px
    if cur:
        lines.append(cur)
    lines = lines[:2]

    if not lines:
        img.save(out_png, 'PNG')
        return out_png

    line_widths = [
        sum(tok[2] for tok in ln) + space_w * max(0, len(ln) - 1)
        for ln in lines
    ]
    max_tw = max(line_widths)
    line_h = 52
    box_w = max_tw + 52
    box_h = len(lines) * line_h + 24
    bx = (1080 - box_w) // 2
    by = 60
    draw.rounded_rectangle([bx, by, bx + box_w, by + box_h], radius=16, fill=(14, 15, 22, 145))

    y = by + 11
    for idx_l, ln in enumerate(lines):
        lx = (1080 - line_widths[idx_l]) // 2
        for w, is_active, w_px in ln:
            col = (245, 183, 73, 255) if is_active else (255, 255, 255, 255)
            draw.text((lx + 1, y + 2), w, font=font, fill=(0, 0, 0, 150))
            draw.text((lx, y), w, font=font, fill=col)
            lx += w_px + space_w
        y += line_h
    img.save(out_png, 'PNG')
    return out_png


def _render_abaa_subtitle_png(text: str, out_png: str) -> str:
    """Backward-compatible wrapper around karaoke subtitle pill renderer."""
    return _render_karaoke_subtitle_png((text or '').strip().split(), -1, out_png)


def _camera_zoompan_expr(move: str, total_frames: int, fps: int) -> str:
    d = max(30, total_frames)
    if move == 'pull_out':
        z = f"max(1.0,1.14-0.14*(on/{d}))"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif move == 'pan_right':
        z = "1.12"
        x = f"(iw-iw/zoom)*(on/{d})"
        y = "ih/2-(ih/zoom/2)"
    elif move == 'pan_left':
        z = "1.12"
        x = f"(iw-iw/zoom)*(1-on/{d})"
        y = "ih/2-(ih/zoom/2)"
    elif move == 'tilt_up':
        z = "1.12"
        x = "iw/2-(iw/zoom/2)"
        y = f"(ih-ih/zoom)*(1-on/{d})"
    else:  # push_in
        z = f"min(1.14,1.0+0.14*(on/{d}))"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    return (
        f"scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,"
        f"zoompan=z='{z}':d={d}:x='{x}':y='{y}':s=720x1280:fps={min(24, fps)},"
        f"scale=1080:1920:flags=bilinear,eq=contrast=1.05:saturation=1.10,vignette=PI/7,setsar=1,fps={fps},format=yuv420p"
    )


def _generate_dynamic_ambient_wav(duration: float, out_wav: str) -> str:
    """
    Pure-Python evolving 4-bar minor-major ambient felt-pad composer (Am9 -> Fmaj7 -> Cmaj9 -> G6),
    zero external assets needed, smooth envelopes so every Reel gets a warm organic soundtrack.
    """
    sample_rate = 22050
    total_samples = max(sample_rate, int(duration * sample_rate))
    # Chord progression in Hz (warm low/mid registers)
    chords = [
        (220.00, 261.63, 329.63, 493.88),  # Am9
        (174.61, 220.00, 261.63, 329.63),  # Fmaj7
        (261.63, 329.63, 392.00, 587.33),  # Cmaj9
        (196.00, 246.94, 293.66, 329.63),  # G6
    ]
    bar_sec = 4.0
    two_pi = 2.0 * math.pi
    buf = bytearray()
    fade_len = min(sample_rate, total_samples // 6)

    for n in range(total_samples):
        t = n / sample_rate
        bar_idx = int(t // bar_sec) % len(chords)
        bar_t = t % bar_sec
        # Smooth chord pad swell per 4-second bar
        pad_env = math.sin(math.pi * min(1.0, bar_t / bar_sec)) ** 0.65
        notes = chords[bar_idx]
        val = 0.0
        for j, freq in enumerate(notes):
            # Subtle harmonic warmth
            val += (0.34 / (j + 1)) * math.sin(two_pi * freq * t)
            val += 0.08 * math.sin(two_pi * (freq * 0.5) * t)
        val *= pad_env * 0.14
        if n < fade_len:
            val *= n / max(1, fade_len)
        elif n > total_samples - fade_len:
            val *= (total_samples - n) / max(1, fade_len)
        s = max(-32767, min(32767, int(val * 32767)))
        buf += struct.pack('<hh', s, s)

    with wave.open(out_wav, 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))
    return out_wav


def _render_dark_ui_avatar_scene(
    *,
    scene_idx: int,
    scene: dict,
    duration: float,
    phrases: list[dict],
    audio_mp3: str,
    ffmpeg_exe: str,
    tmpdir: str,
    org_name: str,
    topic_prompt: str,
    ref_photo_path: str = '',
    person_label: str = '',
) -> tuple[str, str, bytes]:
    """
    Render genuine 30fps keyframed After Effects motion graphics (`after_effects_dark_ui`):
      - Parallax grid + 6 animated UI compositions + audio-synced avatar + spring word-boxes + UI SFX.
    """
    out_clip = os.path.join(tmpdir, f'clip_{scene_idx}.mp4')
    _, preview_bytes = render_dark_ui_ae_scene_mp4(
        scene_idx=scene_idx,
        scene=scene,
        duration=duration,
        phrases=phrases,
        audio_mp3=audio_mp3,
        ffmpeg_exe=ffmpeg_exe,
        tmpdir=tmpdir,
        org_name=org_name,
        topic_prompt=topic_prompt,
        out_clip=out_clip,
        ref_photo_path=ref_photo_path,
        person_label=person_label,
    )
    return out_clip, 'after_effects_dark_ui', preview_bytes


def _render_scene_video_with_captions(
    *,
    scene_idx: int,
    scene: dict,
    duration: float,
    phrases: list[dict],
    audio_mp3: str,
    hf_token: str,
    pexels_key: str,
    provider: str,
    ffmpeg_exe: str,
    tmpdir: str,
    org_name: str,
    org=None,
    style: str = 'pixar_story',
    topic_prompt: str = '',
    ref_photo_path: str = '',
    person_label: str = '',
    total_scenes: int = 14,
    ref_video_path: str = '',
    video_offset_sec: float = 0.0,
) -> tuple[str, str, bytes]:
    if style == 'dark_ui_avatar':
        return _render_dark_ui_avatar_scene(
            scene_idx=scene_idx,
            scene=scene,
            duration=duration,
            phrases=phrases,
            audio_mp3=audio_mp3,
            ffmpeg_exe=ffmpeg_exe,
            tmpdir=tmpdir,
            org_name=org_name,
            topic_prompt=topic_prompt,
            ref_photo_path=ref_photo_path,
            person_label=person_label,
        )

    is_hybrid = (style == 'hybrid_director')
    if is_hybrid and scene_idx not in (0, max(1, total_scenes - 1)):
        # Alternate Hybrid Director beats:
        #   % 3 == 1 -> raw video clip (if provided) or AI Video / Stock B-roll
        #   % 3 == 2 -> After Effects Dark Tech UI motion card + Person badge
        #   % 3 == 0 -> Selected fullscreen Google Photo / AI visual
        if scene_idx % 3 == 2:
            return _render_dark_ui_avatar_scene(
                scene_idx=scene_idx,
                scene=scene,
                duration=duration,
                phrases=phrases,
                audio_mp3=audio_mp3,
                ffmpeg_exe=ffmpeg_exe,
                tmpdir=tmpdir,
                org_name=org_name,
                topic_prompt=topic_prompt,
                ref_photo_path=ref_photo_path,
                person_label=person_label,
            )

    vid_src = None
    img_src = None
    used = ''
    hf_candidates = get_hf_candidates(org) if org else ([(None, hf_token, 'hf')] if hf_token else [])

    # Audio-driven Realistic Lip-Sync Talking Avatar when `talking_avatar` (or Hybrid Hook when Twin face present)
    if (
        (style == 'talking_avatar' or (is_hybrid and scene_idx == 0))
        and ref_photo_path
        and os.path.exists(ref_photo_path)
        and audio_mp3
        and os.path.exists(audio_mp3)
        and not _is_testing_env()
    ):
        from .avatar_twin_service import generate_lipsync_talking_avatar_video
        ls_mp4, ls_eng = generate_lipsync_talking_avatar_video(
            org,
            ref_photo_path,
            audio_mp3,
            os.path.join(tmpdir, f'lipsync_{scene_idx}.mp4'),
            hf_candidates=hf_candidates,
            scene_idx=scene_idx,
        )
        if ls_mp4:
            vid_src = ls_mp4
            used = ls_eng

    if not vid_src and ref_video_path and os.path.exists(ref_video_path) and (
        scene_idx % 3 == 1
        or (style == 'talking_avatar' and scene_idx % 2 == 1)
        or (is_hybrid and not ref_photo_path)
    ):
        vid_src = ref_video_path
        used = 'google_photos_clip' if style != 'talking_avatar' else 'captured_twin_video'
    vprompt = scene.get('visual_prompt') or scene.get('narration', '')
    if person_label:
        vprompt = f"Featuring {person_label}. {vprompt}"
    mprompt = scene.get('motion_prompt') or ''
    pquery = scene.get('pexels_query') or 'person city'

    fal_candidates = get_provider_candidates(org, 'fal_ai') if org else []
    rep_candidates = get_provider_candidates(org, 'replicate') if org else []
    px_candidates = get_provider_candidates(org, 'pexels') if org else ([(None, pexels_key, 'pexels')] if pexels_key else [])
    pix_candidates = get_provider_candidates(org, 'pixabay') if org else []

    # 0. Google Gemini Veo AI Video (explicit `gemini_veo`, selected People photo hero scenes, or auto hero scenes)
    if not vid_src and provider in ('gemini_veo', 'auto'):
        run_veo = (provider == 'gemini_veo') or bool(ref_photo_path) or (scene_idx % 4 == 0)
        if run_veo:
            vpath, v_eng = _fetch_gemini_video(vprompt, mprompt, ref_photo_path or None, tmpdir, scene_idx, org=org)
            if vpath:
                vid_src = vpath
                used = v_eng

    # 1. Dedicated Cloud AI Video APIs first (fal.ai Wan 2.2 / LTX, Replicate Wan 2.2 / Minimax)
    if not vid_src and provider in ('fal_ai', 'auto') and fal_candidates:
        for cred_id, fkey, acct_lbl in fal_candidates:
            vpath, feng, fcode, fmsg = _fetch_fal_ai_video(vprompt, mprompt, ref_photo_path or None, fkey, tmpdir, scene_idx)
            if vpath:
                vid_src = vpath
                used = f'{feng}@{acct_lbl}' if acct_lbl not in ('fal_ai', 'env_fal_ai') else feng
                if cred_id:
                    record_credential_usage(cred_id, units=1)
                break
            if fcode == PAID_JOB_PENDING:
                break  # a paid job may be running: don't start another
            should_fo, is_inv = is_quota_or_auth_error(fcode, fmsg)
            if should_fo and cred_id:
                mark_credential_issue(cred_id, fmsg or f'fal HTTP {fcode}', is_invalid=is_inv)

    if not vid_src and provider in ('replicate', 'auto') and rep_candidates:
        for cred_id, rtok, acct_lbl in rep_candidates:
            vpath, reng, rcode, rmsg = _fetch_replicate_video(vprompt, mprompt, ref_photo_path or None, rtok, tmpdir, scene_idx)
            if vpath:
                vid_src = vpath
                used = f'{reng}@{acct_lbl}' if acct_lbl not in ('replicate', 'env_replicate') else reng
                if cred_id:
                    record_credential_usage(cred_id, units=1)
                break
            if rcode == PAID_JOB_PENDING:
                break  # a paid job may be running: don't start another
            should_fo, is_inv = is_quota_or_auth_error(rcode, rmsg)
            if should_fo and cred_id:
                mark_credential_issue(cred_id, rmsg or f'Replicate HTTP {rcode}', is_invalid=is_inv)

    # 2. Hugging Face Authenticated Inference API Video / Image (auto-failover across connected HF accounts!)
    if not vid_src and provider in ('huggingface', 'auto') and hf_candidates:
        start = scene_idx % len(hf_candidates)
        for off in range(len(hf_candidates)):
            cred_id, cand_tok, acct_lbl = hf_candidates[(start + off) % len(hf_candidates)]
            vid_src, img_src, used = _fetch_hf_video_or_image(vprompt, mprompt, cand_tok, tmpdir, scene_idx)
            if vid_src or img_src:
                if cred_id:
                    record_credential_usage(cred_id, gpu_sec=20 if vid_src else 6)
                if acct_lbl and acct_lbl not in ('hf', 'env_hf'):
                    used = f'{used}@{acct_lbl}'
                break
            # Check if InferenceClient hit quota; keep trying remaining accounts cleanly

    # 2. Gemini Imagen 3/4 + Flash Image (or People Reference Photo fallback -> animate with LivePortrait / I2V!)
    if not vid_src and not img_src and ref_photo_path and os.path.exists(ref_photo_path):
        if scene_idx == 0 and provider in ('auto', 'huggingface') and not _is_testing_env():
            from .ai_tools_service import animate_liveportrait_hf
            lp_mp4, lp_eng = animate_liveportrait_hf(
                org,
                ref_photo_path,
                os.path.join(tmpdir, f'liveportrait_{scene_idx}.mp4'),
                hf_candidates=hf_candidates,
                scene_idx=scene_idx,
            )
            if lp_mp4:
                vid_src = lp_mp4
                used = lp_eng
        if not vid_src:
            img_src = ref_photo_path
            used = 'google_photos_person'
    if not vid_src and not img_src and provider in ('auto', 'gemini_veo', 'huggingface'):
        img_src = _fetch_gemini_image(vprompt, tmpdir, scene_idx, org=org)
        if img_src:
            used = 'gemini_imagen'
            if hf_candidates:
                start = scene_idx % len(hf_candidates)
                for off in range(len(hf_candidates)):
                    cred_id, cand_tok, _ = hf_candidates[(start + off) % len(hf_candidates)]
                    anim = _animate_image_with_hf(img_src, mprompt, cand_tok, tmpdir, scene_idx)
                    if anim:
                        vid_src = anim
                        used = 'gemini_hf_i2v'
                        if cred_id:
                            record_credential_usage(cred_id, gpu_sec=18)
                        break

    # 3. Stock HD Video APIs when explicit Pexels/Pixabay requested OR pooled keys are connected
    if not vid_src and not img_src and provider in ('pexels', 'auto') and px_candidates:
        for cred_id, pk, _ in px_candidates:
            vid_src = _fetch_pexels_vertical_video(pquery, pk, tmpdir, scene_idx)
            if vid_src:
                used = 'pexels_video'
                if cred_id:
                    record_credential_usage(cred_id, units=1)
                break

    if not vid_src and not img_src and provider in ('pexels', 'auto') and pix_candidates:
        for cred_id, pk, _ in pix_candidates:
            vid_src = _fetch_pixabay_video(pquery, tmpdir, scene_idx, pix_key=pk)
            if vid_src:
                used = 'pixabay_video'
                if cred_id:
                    record_credential_usage(cred_id, units=1)
                break

    # Refresh active candidates in case Inference API marked one into cooldown above
    if org:
        hf_candidates = get_hf_candidates(org)

    # 4. Credit-Optimized Keyframe Generation:
    #    Use ZERO-COST engines (`Pollinations Sana` -> `AI Horde`) FIRST so 100% of connected
    #    Hugging Face ZeroGPU quota is saved exclusively for AI Video Models (`Wan 2.2`, `Hunyuan`, `Pyramid-Flow`, etc.)!
    if not vid_src and not img_src and provider in ('huggingface', 'auto', 'pollinations_flux', 'ai_horde'):
        if provider == 'ai_horde':
            img_src = _fetch_ai_horde_image(vprompt, tmpdir, scene_idx)
            if img_src:
                used = 'ai_horde_open'
        if not img_src:
            img_src, pused = _fetch_pollinations_flux_image(
                vprompt, os.path.join(tmpdir, f'poll_{scene_idx}.jpg'), scene_idx
            )
            if img_src:
                used = pused
        if not img_src and provider != 'ai_horde':
            img_src = _fetch_ai_horde_image(vprompt, tmpdir, scene_idx)
            if img_src:
                used = 'ai_horde_open'
        if not img_src and org and not _is_testing_env():
            from .ai_tools_service import fetch_cloudflare_flux_image
            img_src, cf_used = fetch_cloudflare_flux_image(
                org,
                vprompt,
                os.path.join(tmpdir, f'cf_flux_{scene_idx}.jpg'),
                idx=scene_idx,
            )
            if img_src:
                used = cf_used
        # Use HF Image Spaces only if free keyframe generators were temporarily unreachable
        if not img_src:
            img_src, hs_used = _fetch_hf_space_image(
                vprompt,
                os.path.join(tmpdir, f'hfsp_{scene_idx}.jpg'),
                scene_idx,
                hf_token=hf_token,
                hf_candidates=hf_candidates,
            )
            if img_src:
                used = hs_used

    # 5. Animate EVERY Scene Keyframe into Real Moving AI Video (fal.ai -> Replicate -> HF ZeroGPU Spaces)
    if not vid_src and img_src and provider in ('auto', 'fal_ai', 'replicate', 'huggingface', 'pollinations_flux', 'ai_horde'):
        if fal_candidates and provider in ('auto', 'fal_ai', 'pollinations_flux'):
            for cred_id, fkey, _ in fal_candidates:
                vpath, feng, fcode, fmsg = _fetch_fal_ai_video(vprompt, mprompt, img_src, fkey, tmpdir, scene_idx)
                if vpath:
                    vid_src = vpath
                    used = f'{feng}+{used}' if used else feng
                    if cred_id:
                        record_credential_usage(cred_id, units=1)
                    break
                if fcode == PAID_JOB_PENDING:
                    break  # a paid job may be running: don't start another
                should_fo, is_inv = is_quota_or_auth_error(fcode, fmsg)
                if should_fo and cred_id:
                    mark_credential_issue(cred_id, fmsg or f'fal HTTP {fcode}', is_invalid=is_inv)

    if not vid_src and img_src and rep_candidates and provider in ('auto', 'replicate', 'pollinations_flux'):
        for cred_id, rtok, _ in rep_candidates:
            vpath, reng, rcode, rmsg = _fetch_replicate_video(vprompt, mprompt, img_src, rtok, tmpdir, scene_idx)
            if vpath:
                vid_src = vpath
                used = f'{reng}+{used}' if used else reng
                if cred_id:
                    record_credential_usage(cred_id, units=1)
                break
            if rcode == PAID_JOB_PENDING:
                break  # a paid job may be running: don't start another
            should_fo, is_inv = is_quota_or_auth_error(rcode, rmsg)
            if should_fo and cred_id:
                mark_credential_issue(cred_id, rmsg or f'Replicate HTTP {rcode}', is_invalid=is_inv)

    if org:
        hf_candidates = get_hf_candidates(org)
    if not vid_src and img_src and provider in ('auto', 'huggingface', 'pollinations_flux', 'ai_horde'):
        anim_mp4, anim_engine = _animate_via_hf_video_spaces(
            img_src,
            mprompt,
            vprompt,
            hf_token,
            tmpdir,
            scene_idx,
            hf_candidates=hf_candidates,
        )
        if anim_mp4:
            vid_src = anim_mp4
            used = f'{anim_engine}+{used}' if used else anim_engine

    # 6. Pixabay / Pexels / Wikimedia Commons Open-Source Stock Video fallback if AI video animation unavailable
    if not vid_src and provider in ('pexels', 'auto') and (not img_src or pix_candidates or px_candidates):
        if px_candidates:
            for cred_id, pk, _ in px_candidates:
                vp = _fetch_pexels_vertical_video(pquery, pk, tmpdir, scene_idx)
                if vp:
                    vid_src = vp
                    used = 'pexels_video'
                    if cred_id:
                        record_credential_usage(cred_id, units=1)
                    break
        if not vid_src and pix_candidates:
            for cred_id, pk, _ in pix_candidates:
                vp = _fetch_pixabay_video(pquery, tmpdir, scene_idx, pix_key=pk)
                if vp:
                    vid_src = vp
                    used = 'pixabay_video'
                    if cred_id:
                        record_credential_usage(cred_id, units=1)
                    break
        if not vid_src and not img_src:
            vid_src = _fetch_pixabay_video(pquery, tmpdir, scene_idx)
            if vid_src:
                used = 'pixabay_video'

    if not vid_src and not img_src and provider in ('wikimedia', 'auto'):
        vid_src = _fetch_wikimedia_open_video(pquery, tmpdir, scene_idx)
        if vid_src:
            used = 'wikimedia_cc_video'

    if not vid_src and not img_src and provider in ('wikimedia', 'auto', 'pollinations_flux'):
        wimg = _fetch_wikimedia_open_image(pquery, os.path.join(tmpdir, f'wiki_{scene_idx}.jpg'), scene_idx)
        if wimg:
            img_src = wimg
            used = 'wikimedia_cc_photo'

    # 7. Procedural Cinema Canvas Fallback
    if not vid_src and not img_src:
        img_src, used = _render_fallback_scene_image(scene, os.path.join(tmpdir, f'scene_{scene_idx}.jpg'), scene_idx, org_name=org_name)

    title_png = None
    ed_title = (scene.get('editorial_title') or '').strip()
    if ed_title:
        title_png = _render_abaa_title_png(ed_title, os.path.join(tmpdir, f'title_{scene_idx}.png'))

    cap_pngs = []
    for p_idx, phr in enumerate(phrases or []):
        if phr.get('words'):
            png = _render_karaoke_subtitle_png(
                phr['words'],
                int(phr.get('active_idx', -1)),
                os.path.join(tmpdir, f'cap_{scene_idx}_{p_idx}.png'),
            )
            cap_pngs.append((png, phr['start'], phr['end']))
        elif phr.get('text'):
            png = _render_karaoke_subtitle_png(
                phr['text'].split(),
                -1,
                os.path.join(tmpdir, f'cap_{scene_idx}_{p_idx}.png'),
            )
            cap_pngs.append((png, phr['start'], phr['end']))

    out_clip = os.path.join(tmpdir, f'clip_{scene_idx}.mp4')
    fps = 30
    total_frames = max(30, int(round(duration * fps)))

    # If AI video clip is shorter than narration beat, extend seamlessly via smooth forward-reverse ping-pong
    pingpong_src = None
    if vid_src:
        src_dur = _probe_duration(ffmpeg_exe, vid_src)
        if 0.6 < src_dur < duration - 0.35:
            pp_path = os.path.join(tmpdir, f'pp_{scene_idx}.mp4')
            pp_cmd = [
                ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error',
                '-i', vid_src,
                '-filter_complex',
                '[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,split[vf][vr];'
                '[vr]reverse[vrev];[vf][vrev]concat=n=2:v=1:a=0,format=yuv420p[vpout]',
                '-map', '[vpout]',
                '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '18',
                pp_path,
            ]
            pp_proc = subprocess.run(pp_cmd, capture_output=True, text=True, timeout=120)
            if pp_proc.returncode == 0 and os.path.exists(pp_path) and os.path.getsize(pp_path) > 10_000:
                pingpong_src = pp_path

    cmd = [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error']
    if vid_src:
        clip_in = pingpong_src or vid_src
        if not pingpong_src and video_offset_sec > 0.2 and src_dur > video_offset_sec + 1.5:
            cmd += ['-ss', f'{video_offset_sec:.2f}']
        cmd += ['-stream_loop', '-1', '-t', f'{duration:.2f}', '-i', clip_in]
        base_filter = '[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=contrast=1.05:saturation=1.08,vignette=PI/7,setsar=1,fps=30,format=yuv420p[v0]'
    else:
        cmd += ['-loop', '1', '-t', f'{duration:.2f}', '-i', img_src]
        move = CAMERA_MOVES[scene_idx % len(CAMERA_MOVES)]
        base_filter = f"[0:v]{_camera_zoompan_expr(move, total_frames, fps)}[v0]"

    cmd += ['-i', audio_mp3]
    next_in_idx = 2
    filter_parts = [base_filter]
    last_label = '[v0]'

    if title_png:
        cmd += ['-loop', '1', '-t', f'{duration:.2f}', '-i', title_png]
        next_label = f'[vt{scene_idx}]'
        filter_parts.append(f"{last_label}[{next_in_idx}:v]overlay=0:210:shortest=1{next_label}")
        last_label = next_label
        next_in_idx += 1

    # Clean phrase-by-phrase lower-third subtitles (keeps center visual clear)
    for idx, (png, st, en) in enumerate(cap_pngs[:20]):
        cmd += ['-loop', '1', '-t', f'{duration:.2f}', '-i', png]
        next_label = f'[vc_{scene_idx}_{idx}]'
        filter_parts.append(
            f"{last_label}[{next_in_idx}:v]overlay=0:1380:enable='between(t,{st:.2f},{en:.2f})':shortest=1{next_label}"
        )
        last_label = next_label
        next_in_idx += 1

    # Add smooth cinema dip fade-in/out per scene clip so 14-24 scene concat plays seamlessly
    fade_out_v = max(0.25, duration - 0.16)
    fade_out_a = max(0.25, duration - 0.08)
    filter_parts.append(
        f"{last_label}fade=t=in:st=0:d=0.14,fade=t=out:st={fade_out_v:.2f}:d=0.16[vfinal]"
    )
    filter_parts.append(
        f"[1:a]afade=t=in:st=0:d=0.05,afade=t=out:st={fade_out_a:.2f}:d=0.08[afinal]"
    )

    cmd += [
        '-filter_complex', ';'.join(filter_parts),
        '-map', '[vfinal]', '-map', '[afinal]',
        '-t', f'{duration:.2f}',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
        '-c:a', 'aac', '-b:a', '128k', '-ar', '44100', '-ac', '2',
        out_clip,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=360)
    if proc.returncode != 0 or not os.path.exists(out_clip):
        raise RuntimeError(f'Scene {scene_idx} FFmpeg error: {(proc.stderr or "")[-300:]}')

    # Build lightweight JPEG preview bytes for real-time live rendering filmstrip
    preview_bytes = b''
    try:
        prev_jpg = os.path.join(tmpdir, f'liveprev_{scene_idx}.jpg')
        if img_src and os.path.exists(img_src):
            with Image.open(img_src) as pim:
                buf = io.BytesIO()
                pim.convert('RGB').resize((360, 640), Image.Resampling.BILINEAR).save(buf, 'JPEG', quality=78)
                preview_bytes = buf.getvalue()
        else:
            subprocess.run(
                [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-ss', '0.4', '-i', out_clip, '-vframes', '1', '-vf', 'scale=360:640', prev_jpg],
                capture_output=True, text=True, timeout=20,
            )
            if os.path.exists(prev_jpg):
                with open(prev_jpg, 'rb') as pf:
                    preview_bytes = pf.read()
    except Exception:
        pass
    return out_clip, used, preview_bytes


def _assemble_with_xfade(ffmpeg_exe: str, clips: list[str], clip_durs: list[float], out_mp4: str) -> bool:
    """Stitch scene clips with 0.35s cross-dissolve for <=6 scenes, or fast concat for 7-24 scene stories."""
    if len(clips) < 2 or len(clips) > 6 or min(clip_durs) < 1.2:
        return False
    try:
        fade_d = 0.35
        cmd = [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error']
        for cp in clips:
            cmd += ['-i', cp]
        v_filters = []
        a_filters = []
        prev_v = '[0:v]'
        prev_a = '[0:a]'
        offset = max(0.2, clip_durs[0] - fade_d)
        for i in range(1, len(clips)):
            trans = TRANSITION_TYPES[(i - 1) % len(TRANSITION_TYPES)]
            nv = f'[vx{i}]' if i < len(clips) - 1 else '[vout]'
            na = f'[ax{i}]' if i < len(clips) - 1 else '[aout]'
            v_filters.append(f'{prev_v}[{i}:v]xfade=transition={trans}:duration={fade_d}:offset={offset:.2f}{nv}')
            a_filters.append(f'{prev_a}[{i}:a]acrossfade=d={fade_d}{na}')
            prev_v = nv
            prev_a = na
            offset += max(0.2, clip_durs[i] - fade_d)

        cmd += [
            '-filter_complex', ';'.join(v_filters + a_filters),
            '-map', '[vout]', '-map', '[aout]',
            '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
            '-c:a', 'aac', '-b:a', '128k', '-ar', '44100', '-ac', '2',
            out_mp4,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        return proc.returncode == 0 and os.path.exists(out_mp4)
    except Exception:
        return False


def generate_60s_reel_job(job) -> MediaAsset:
    """Execute full Open-Source Multi-Engine 60-120s storytelling Reel render and save to S3 + MediaAsset."""
    ffmpeg_exe = resolve_ffmpeg_binary()
    if not ffmpeg_exe:
        raise RuntimeError('FFmpeg binary is not available on this server.')

    org = job.organization
    hf_cands = get_hf_candidates(org)
    hf_token = hf_cands[0][1] if hf_cands else org.get_hf_token()
    pexels_key = org.get_pexels_api_key()
    style = getattr(job, 'style', 'pixar_story') or 'pixar_story'
    series = getattr(job, 'series', None)
    ep_num = getattr(job, 'episode_number', None)

    job.status = 'scripting'
    job.progress_pct = 15
    job.step_label = (
        f'Writing Episode {ep_num or 1} multi-scene story & character continuity...'
        if series
        else 'Writing multi-scene storytelling script & character bible...'
    )
    job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

    # Preserve any selected Creator Digital Twin (`avatar`) + Google Photos People/Video refs
    avatar = getattr(job, 'avatar', None)
    prior_board = dict(job.storyboard or {})
    ref_ids = [int(x) for x in (prior_board.get('reference_media_ids') or []) if str(x).isdigit()]
    if avatar:
        if avatar.face_image_id and avatar.face_image_id not in ref_ids:
            ref_ids.insert(0, avatar.face_image_id)
        if avatar.source_video_id and avatar.source_video_id not in ref_ids:
            ref_ids.append(avatar.source_video_id)
    person_label = str(prior_board.get('person_label') or '').strip()
    if avatar and not person_label:
        person_label = f"{avatar.name} · {avatar.role_title}" if avatar.role_title else avatar.name

    custom_script = job.pipeline_item.body_script if job.pipeline_item_id else ''
    effective_topic = f"{person_label}: {job.topic_prompt}" if (person_label and person_label.lower() not in job.topic_prompt.lower()) else job.topic_prompt
    board = plan_60s_reel_storyboard(
        org,
        effective_topic,
        target_seconds=job.target_seconds or 65,
        custom_script=custom_script,
        style=style,
        series=series,
        episode_number=ep_num,
    )
    if ref_ids:
        board['reference_media_ids'] = ref_ids
    if person_label:
        board['person_label'] = person_label
    scenes = board['scenes']
    job.storyboard = board
    job.episode_recap = board.get('episode_recap') or ''
    job.cliffhanger_hook = board.get('cliffhanger_hook') or ''
    job.save(update_fields=['storyboard', 'episode_recap', 'cliffhanger_hook', 'updated_at'])

    if series:
        s_fields = []
        if not series.character_sheet and board.get('character_sheet'):
            series.character_sheet = board['character_sheet']
            s_fields.append('character_sheet')
        if s_fields:
            series.save(update_fields=s_fields + ['updated_at'])

    with tempfile.TemporaryDirectory(prefix='pro_reel_story_') as tmpdir:
        has_eleven = bool(get_provider_candidates(org, 'elevenlabs'))
        job.status = 'voicing'
        job.progress_pct = 35
        job.step_label = (
            f'Recording ElevenLabs Studio voiceover & aligned cues ({job.voice})...'
            if has_eleven
            else f'Recording neural storytelling voiceover & karaoke cues ({job.voice})...'
        )
        job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

        chunk_len = 3 if style == 'dark_ui_avatar' else 4
        voice_rate = '+10%' if style == 'dark_ui_avatar' else '-4%'
        scene_audio = []
        voice_engines = set()
        for idx, sc in enumerate(scenes):
            amp3 = os.path.join(tmpdir, f'voice_{idx}.mp3')
            dur, phrases, v_eng = synthesize_scene_audio(
                sc['narration'],
                job.voice,
                amp3,
                ffmpeg_exe,
                chunk_size=chunk_len,
                org=org,
                rate=voice_rate,
                avatar=avatar,
            )
            voice_engines.add(v_eng)
            scene_audio.append((dur, phrases, amp3))

        job.status = 'rendering_scenes'
        job.progress_pct = 50
        job.step_label = (
            f'Rendering {len(scenes)} Dark Engineering Grid + UI Motion + 2D Avatar beats...'
            if style == 'dark_ui_avatar'
            else f'Generating {len(scenes)} animated AI scenes (fal.ai / Replicate / Wan 2.2 / Pexels / Sana)...'
        )
        job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

        progress_lock = threading.Lock()
        done_scenes = {'count': 0}
        live_previews: list[dict] = []

        ref_photo_paths: list[str] = []
        ref_video_paths: list[tuple[str, float]] = []
        if ref_ids:
            for rk, masset in enumerate(MediaAsset.objects.filter(organization=org, pk__in=ref_ids, file_type='image').order_by('id')):
                if masset.file and masset.file.name:
                    try:
                        rp_raw = os.path.join(tmpdir, f'ref_raw_{rk}')
                        rp = os.path.join(tmpdir, f'ref_person_{rk}.jpg')
                        with default_storage.open(masset.file.name, 'rb') as src, open(rp_raw, 'wb') as dst:
                            dst.write(src.read())
                        if os.path.exists(rp_raw) and os.path.getsize(rp_raw) > 1000:
                            try:
                                with Image.open(rp_raw) as im0:
                                    im_up = ImageOps.exif_transpose(im0).convert('RGB')
                                    iw, ih = im_up.size
                                    if iw > ih * 1.15:
                                        bg = ImageOps.fit(im_up, (1080, 1920), method=Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=28))
                                        fg_w = 1000
                                        fg_h = max(320, int(round(ih * (fg_w / max(1, iw)))))
                                        fg = im_up.resize((fg_w, fg_h), Image.Resampling.LANCZOS)
                                        bg.paste(fg, ((1080 - fg_w) // 2, max(260, (1620 - fg_h) // 2)))
                                        bg.save(rp, 'JPEG', quality=92)
                                    else:
                                        focus = _detect_portrait_focus(im_up)
                                        fitted = ImageOps.fit(im_up, (1080, 1920), method=Image.Resampling.LANCZOS, centering=focus)
                                        fitted.save(rp, 'JPEG', quality=92)
                                ref_photo_paths.append(rp)
                            except Exception:
                                ref_photo_paths.append(rp_raw)
                    except Exception:
                        pass
            for vk, vasset in enumerate(MediaAsset.objects.filter(organization=org, pk__in=ref_ids, file_type='video').order_by('id')):
                if vasset.file and vasset.file.name:
                    try:
                        vext = os.path.splitext(vasset.filename or '')[1].lower() or '.mp4'
                        vp = os.path.join(tmpdir, f'ref_clip_{vk}{vext}')
                        with default_storage.open(vasset.file.name, 'rb') as src, open(vp, 'wb') as dst:
                            dst.write(src.read())
                        if os.path.exists(vp) and os.path.getsize(vp) > 2000:
                            vdur = _probe_duration(ffmpeg_exe, vp) or float(vasset.duration_seconds or 0.0)
                            ref_video_paths.append((vp, vdur))
                    except Exception:
                        pass

        def _render_one(idx):
            dur, phrases, amp3 = scene_audio[idx]
            assigned_ref = ref_photo_paths[idx % len(ref_photo_paths)] if ref_photo_paths else ''
            assigned_vid, v_offset = ('', 0.0)
            if ref_video_paths:
                vp_item, vp_dur = ref_video_paths[(idx // 3) % len(ref_video_paths)]
                assigned_vid = vp_item
                if vp_dur > dur + 2.0:
                    v_offset = ((idx * 2.5) % max(1.0, vp_dur - dur))
            clip_path, eng_used, prev_bytes = _render_scene_video_with_captions(
                scene_idx=idx,
                scene=scenes[idx],
                duration=dur,
                phrases=phrases,
                audio_mp3=amp3,
                hf_token=hf_token,
                pexels_key=pexels_key,
                provider=job.provider or 'auto',
                ffmpeg_exe=ffmpeg_exe,
                tmpdir=tmpdir,
                org_name=org.name,
                org=org,
                style=style,
                topic_prompt=job.topic_prompt,
                ref_photo_path=assigned_ref,
                person_label=person_label,
                total_scenes=len(scenes),
                ref_video_path=assigned_vid,
                video_offset_sec=v_offset,
            )
            prev_url = ''
            if prev_bytes:
                try:
                    prev_rel = default_storage.save(f'frames/live_{job.id}_{idx}.jpg', ContentFile(prev_bytes))
                    prev_url = default_storage.url(prev_rel)
                except Exception:
                    prev_url = ''
            is_ai_video = any(k in (eng_used or '') for k in ('wan', 'hunyuan', 'cogvideo', 'pyramid', 'ltx', 'video', 'i2v', 't2v', 'dark_ui', 'fal_', 'replicate_', 'veo'))
            with progress_lock:
                done_scenes['count'] += 1
                n_done = done_scenes['count']
                if prev_url or scenes[idx].get('narration'):
                    live_previews.append({
                        'scene_idx': idx,
                        'narration': (scenes[idx].get('narration') or '')[:100],
                        'engine': eng_used,
                        'preview_url': prev_url,
                        'is_video': is_ai_video,
                    })
                    live_previews.sort(key=lambda x: x['scene_idx'])
                    board['live_previews'] = list(live_previews)
                    job.storyboard = dict(board)
                pct = 50 + int((n_done / max(1, len(scenes))) * 35)
                job.progress_pct = min(85, pct)
                job.step_label = f'Animated Scene {n_done}/{len(scenes)} ({eng_used})...'[:197]
                try:
                    job.save(update_fields=['storyboard', 'progress_pct', 'step_label', 'updated_at'])
                except Exception:
                    pass
            return clip_path, eng_used

        with ThreadPoolExecutor(max_workers=2) as pool:
            rendered = list(pool.map(_render_one, range(len(scenes))))

        clips = [c for c, _ in rendered]
        providers_used = sorted({u for _, u in rendered} | voice_engines)
        clip_durs = [d for d, _, _ in scene_audio]
        total_dur = max(10.0, sum(clip_durs))

        job.status = 'assembling'
        job.progress_pct = 86
        job.step_label = 'Compositing xfade transitions, evolving ambient score & -14 LUFS mastering...'
        job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

        raw_concat = os.path.join(tmpdir, 'raw_concat.mp4')
        if not _assemble_with_xfade(ffmpeg_exe, clips, clip_durs, raw_concat):
            concat_txt = os.path.join(tmpdir, 'concat.txt')
            with open(concat_txt, 'w', encoding='utf-8') as cf:
                for cp in clips:
                    cf.write(f"file '{cp}'\n")
            p1 = subprocess.run(
                [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', concat_txt, '-c', 'copy', raw_concat],
                capture_output=True, text=True, timeout=180,
            )
            if p1.returncode != 0 or not os.path.exists(raw_concat):
                raise RuntimeError(f'Concat failed: {(p1.stderr or "")[-300:]}')

        actual_dur = _probe_duration(ffmpeg_exe, raw_concat) or total_dur
        bgm_wav = None
        whoosh_sfx = None
        if org and not _is_testing_env():
            from .ai_tools_service import fetch_freesound_audio_clip
            fs_mp3, fs_tag = fetch_freesound_audio_clip(
                org,
                'cinematic ambient lofi beat',
                os.path.join(tmpdir, 'freesound_bgm.mp3'),
                is_music=True,
            )
            if fs_mp3:
                bgm_wav = fs_mp3
                providers_used = sorted(set(providers_used) | {fs_tag})
            sfx_mp3, sfx_tag = fetch_freesound_audio_clip(
                org,
                'soft whoosh transition',
                os.path.join(tmpdir, 'freesound_whoosh.mp3'),
                is_music=False,
            )
            if sfx_mp3:
                whoosh_sfx = sfx_mp3
                providers_used = sorted(set(providers_used) | {sfx_tag})
        if not bgm_wav:
            bgm_wav = _generate_dynamic_ambient_wav(actual_dur + 1.0, os.path.join(tmpdir, 'ambient_score.wav'))
        final_mp4 = os.path.join(tmpdir, 'final_story_reel.mp4')
        audio_cmd = [
            ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error',
            '-i', raw_concat,
            '-stream_loop', '-1', '-i', bgm_wav,
        ]
        # Sidechain-duck ambient/Freesound music cleanly under spoken voiceover + mix scene-cut whoosh SFX when available
        cut_times_ms = []
        acc_t = 0.0
        for d in clip_durs[:-1]:
            acc_t += max(0.5, d - 0.35)
            cut_times_ms.append(int(acc_t * 1000))
        if whoosh_sfx and os.path.exists(whoosh_sfx) and cut_times_ms:
            sfx_idx_start = 2
            sfx_labels = []
            sfx_filters = []
            for wi, delay_ms in enumerate(cut_times_ms[:12]):
                audio_cmd += ['-i', whoosh_sfx]
                in_i = sfx_idx_start + wi
                sfx_filters.append(f'[{in_i}:a]atrim=0:1.2,adelay={delay_ms}|{delay_ms},volume=0.22[ws{wi}]')
                sfx_labels.append(f'[ws{wi}]')
            fgraph = (
                '[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,asplit=2[voice_main][voice_sc];'
                '[1:a]lowpass=f=1200,volume=0.16[pad_raw];'
                '[pad_raw][voice_sc]sidechaincompress=threshold=0.04:ratio=4:attack=25:release=220[pad];'
                + ';'.join(sfx_filters)
                + f';[voice_main][pad]{"".join(sfx_labels)}amix=inputs={2 + len(sfx_labels)}:duration=first:dropout_transition=3[aout]'
            )
            audio_cmd += ['-filter_complex', fgraph]
        else:
            audio_cmd += [
                '-filter_complex',
                '[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,asplit=2[voice_main][voice_sc];'
                '[1:a]lowpass=f=1100,volume=0.16[pad_raw];'
                '[pad_raw][voice_sc]sidechaincompress=threshold=0.04:ratio=4:attack=25:release=220[pad];'
                '[voice_main][pad]amix=inputs=2:duration=first:dropout_transition=3[aout]',
            ]
        audio_cmd += ['-map', '0:v', '-map', '[aout]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', final_mp4]
        p2 = subprocess.run(audio_cmd, capture_output=True, text=True, timeout=240)
        if p2.returncode != 0 or not os.path.exists(final_mp4):
            # Fallback without sidechain/SFX if custom FFmpeg lacks sidechaincompress
            p2 = subprocess.run(
                [
                    ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error',
                    '-i', raw_concat,
                    '-stream_loop', '-1', '-i', bgm_wav,
                    '-filter_complex',
                    '[0:a]loudnorm=I=-14:TP=-1.5:LRA=11[voice];'
                    '[1:a]lowpass=f=850,volume=0.18[pad];'
                    '[voice][pad]amix=inputs=2:duration=first:dropout_transition=3[aout]',
                    '-map', '0:v', '-map', '[aout]',
                    '-c:v', 'copy', '-c:a', 'aac', '-b:a', '128k',
                    '-movflags', '+faststart',
                    final_mp4,
                ],
                capture_output=True, text=True, timeout=240,
            )
        if p2.returncode != 0 or not os.path.exists(final_mp4):
            p3 = subprocess.run(
                [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-i', raw_concat, '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', final_mp4],
                capture_output=True, text=True, timeout=240,
            )
            if p3.returncode != 0 or not os.path.exists(final_mp4):
                raise RuntimeError(f'Final audio assembly failed: {(p3.stderr or "")[-300:]}')

        with open(final_mp4, 'rb') as fp:
            mp4_bytes = fp.read()

    key = uuid.uuid4().hex
    saved_rel = default_storage.save(f'content_library/pro_reels/{key}.mp4', ContentFile(mp4_bytes))
    vmeta = process_video_file(mp4_bytes, ext='.mp4', frame_count=4)
    thumb_rel = None
    if vmeta.get('thumbnail_bytes'):
        thumb_rel = default_storage.save(f'thumbnails/{key}_thumb.jpg', ContentFile(vmeta['thumbnail_bytes']))
    frames_urls = [
        default_storage.url(default_storage.save(f'frames/{key}_{idx}.jpg', ContentFile(fb)))
        for idx, fb in enumerate(vmeta.get('frames_bytes') or [])
    ]

    storage_name = 's3' if is_s3_storage_active() else 'local'
    slug = re.sub(r'[^A-Za-z0-9_-]+', '_', (board['title'] or 'story_reel')[:36]).strip('_') or 'story_reel'
    asset = MediaAsset.objects.create(
        organization=org,
        uploaded_by=job.created_by,
        file=saved_rel,
        thumbnail=thumb_rel,
        filename=f'{slug}_reel.mp4',
        file_type='video',
        mime_type='video/mp4',
        file_size=len(mp4_bytes),
        dimensions=f"{vmeta.get('width')}x{vmeta.get('height')}" if vmeta.get('width') else '1080x1920',
        width=vmeta.get('width') or 1080,
        height=vmeta.get('height') or 1920,
        duration=vmeta.get('duration') or '',
        duration_seconds=vmeta.get('duration_seconds'),
        frames=frames_urls,
        storage_backend=storage_name,
        source='pro_reel',
        is_raw=False,
        tags=['#AIReel', '#OpenSourceAI', *[f'#{p}' for p in providers_used]],
    )

    board['providers_used'] = providers_used
    job.storyboard = board
    job.output_media = asset
    job.status = 'completed'
    job.progress_pct = 100
    engines_short = ', '.join(providers_used[:4]) + (f' +{len(providers_used) - 4}' if len(providers_used) > 4 else '')
    job.step_label = f'Ready ({vmeta.get("duration") or "65s"}, {len(scenes)} scenes · {engines_short})'[:197]
    job.save(update_fields=['storyboard', 'output_media', 'status', 'progress_pct', 'step_label', 'updated_at'])

    if series:
        series_updates = ['updated_at']
        if board.get('cliffhanger_hook'):
            series.last_cliffhanger = board['cliffhanger_hook'][:500]
            series_updates.append('last_cliffhanger')
        series.save(update_fields=series_updates)

    if job.pipeline_item_id:
        pitem = job.pipeline_item
        pitem.edited_media = asset
        if not pitem.caption:
            pitem.caption = board.get('caption') or ''
        pitem.status = 'edited'
        pitem.save(update_fields=['edited_media', 'caption', 'status', 'updated_at'])

    return asset
