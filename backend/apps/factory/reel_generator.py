"""
Next-Level Open-Source & Free Multi-Engine 60-120s AI Storytelling Reel Generator:
  1. Multi-LLM Storyboard & Character Continuity Bible:
       - Google Gemini (`GEMINI_API_KEY`)
       - Hugging Face Open-Source LLMs (`Qwen2.5-72B-Instruct`, `Llama-3.3-70B-Instruct` via `HF_TOKEN`)
       - Pollinations Free Open-Source LLM (`text.pollinations.ai`, zero API key needed)
       - Enriched 4-style storytelling fallback (`pixar_story`, `cinematic_doc`, `anime_studio`, `tech_modern`)
  2. Neural Voiceover (`edge-tts`) with word-level `WordBoundary` timing + event-loop-safe async runner.
  3. Multi-Engine Open-Source Visual & Motion Cascade:
       - Hugging Face Open-Source Video (`Wan2.2-TI2V-5B`, `LTX-Video`, `Wan2.1-T2V-14B`, `CogVideoX-5b`, `Mochi-1`)
       - Hugging Face I2V (`Wan2.2-I2V-A14B`, `Wan2.2-TI2V-5B`) animating high-res keyframes
       - Gemini Imagen 3 / 4 & Gemini Flash Image
       - AI Horde Open-Source Community GPU Cluster (`stablehorde.net`, free anonymous access)
       - Pollinations Free Open-Source Flux Stack (`flux`, `flux-realism`, `flux-3d`, `turbo`, no key required)
       - Pexels HD Vertical Stock (`PEXELS_API_KEY`), Pixabay Video (`PIXABAY_API_KEY`), Wikimedia Commons Open CC Video
       - Procedural atmospheric gradient canvas + varied 2.5D camera choreography (`push_in`, `pull_out`, `pan`, `tilt`)
  4. Cinema Post-Production:
       - Active word-highlighted gold (`#F5B749`) karaoke captions on translucent frosted dark pill (`Lora-Regular`)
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
from PIL import Image, ImageDraw, ImageFont

from apps.accounts.models import BrandVoiceSettings
from apps.accounts.security_utils import is_s3_storage_active
from apps.ai_assistant.gemini_service import FLASH_MODELS, _gemini_configured, get_gemini_client
from apps.ai_images import sources as img_sources
from apps.content.media_processing import process_video_file, resolve_ffmpeg_binary
from apps.content.models import MediaAsset

logger = logging.getLogger(__name__)

FONTS_DIR = Path(__file__).resolve().parent.parent / 'ai_images' / 'fonts'

AVAILABLE_VOICES = [
    {'id': 'en-US-AndrewNeural', 'label': 'Andrew (US Male · Warm Storytelling)'},
    {'id': 'en-IN-PrabhatNeural', 'label': 'Prabhat (India Male · Storytelling & Tech)'},
    {'id': 'en-IN-NeerjaNeural', 'label': 'Neerja (India Female · Warm Narrative)'},
    {'id': 'en-US-AvaNeural', 'label': 'Ava (US Female · Crisp & Clear)'},
    {'id': 'en-GB-RyanNeural', 'label': 'Ryan (UK Male · Documentary)'},
    {'id': 'en-US-BrianNeural', 'label': 'Brian (US Male · Deep Cinema Voice)'},
    {'id': 'en-US-EmmaNeural', 'label': 'Emma (US Female · Expressive Story)'},
]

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
}

TRANSITION_TYPES = ('fade', 'dissolve', 'smoothleft', 'smoothup')
CAMERA_MOVES = ('push_in', 'pan_right', 'pull_out', 'tilt_up', 'pan_left')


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
    """Free zero-key Open-Source LLM router via Pollinations Text API."""
    for model in ('openai', 'mistral'):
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


def _llm_hf_storyboard(prompt: str, hf_token: str) -> tuple[dict | None, str]:
    """Open-source Hugging Face LLMs (Qwen2.5-72B / Llama-3.3-70B) for storyboard scripting."""
    if not hf_token:
        return None, ''
    try:
        from huggingface_hub import InferenceClient
        client = InferenceClient(provider='auto', api_key=hf_token)
        for model_id in ('Qwen/Qwen2.5-72B-Instruct', 'meta-llama/Llama-3.3-70B-Instruct', 'mistralai/Mixtral-8x7B-Instruct-v0.1'):
            try:
                out = client.chat_completion(
                    model=model_id,
                    messages=[
                        {'role': 'system', 'content': 'Return ONLY strict valid JSON.'},
                        {'role': 'user', 'content': prompt},
                    ],
                    max_tokens=2000,
                )
                txt = ((out.choices[0].message.content) if out and out.choices else '') or ''
                parsed = _extract_json_block(txt)
                if parsed and len(parsed.get('scenes') or []) >= 4:
                    return parsed, f'hf_{model_id.split("/")[-1]}'
            except Exception as exc:
                logger.info('HF LLM (%s) skipped: %s', model_id, exc)
    except Exception as exc:
        logger.info('HF chat client failed: %s', exc)
    return None, ''


def plan_60s_reel_storyboard(
    org,
    topic_prompt: str,
    *,
    target_seconds: int = 65,
    custom_script: str = '',
    style: str = 'pixar_story',
) -> dict:
    """Create an 8-10 scene storytelling storyboard with consistent character bible via multi-LLM cascade."""
    topic_clean = (topic_prompt or '').strip() or 'A quiet comeback story of consistency changing everything'
    voice_cfg = BrandVoiceSettings.objects.filter(organization=org).first()
    tone = getattr(voice_cfg, 'tone', '') or 'Warm, emotional, human-first cinematic storytelling'
    scene_count = 8 if target_seconds <= 75 else 10
    words_target = max(130, min(220, int(target_seconds * 2.4)))
    visual_style_instruction = STYLE_PRESETS.get(style) or STYLE_PRESETS['pixar_story']

    script_hint = f"\nAdapt or include the creator's script notes below:\n{custom_script[:1500]}\n" if custom_script.strip() else ""
    prompt = f"""Create an emotional, deeply engaging {target_seconds}-second vertical Instagram Reel storyboard (~{words_target} spoken words total, {scene_count} scenes).
TOPIC / STORY: {topic_clean}
TONE: {tone}
VISUAL STYLE: {visual_style_instruction}
{script_hint}
Story arc:
- Define a `character_sheet` first (age, hair, outfit, lighting palette) so the protagonist looks consistent across ALL scenes.
- Scene 1: Emotional / visual hook introducing a relatable human tension (<14 words)
- Scenes 2-{scene_count - 1}: Deep narrative progression showing struggle -> turning point -> breakthrough -> quiet proof (18-24 spoken words each)
- Scene {scene_count}: Heartfelt closing insight + memorable sign-off / share CTA

For `editorial_title`: on about half of the key scenes (especially turning points), include a short 3-7 word serif chapter title with `*asterisks*` around 2-3 emotional highlight words (e.g. "Ten *long* years." or "It wasn't luck. *It was the turning point.*"). Leave `editorial_title` as "" on regular dialogue beats so scenes breathe visually.

Return STRICT JSON:
{{
  "title": "Short story title",
  "character_sheet": "Concise visual identity of main character & color mood repeated across scenes",
  "caption": "Heartfelt Instagram Reel caption with relatable takeaway and 5 hashtags",
  "scenes": [
    {{
      "narration": "Warm spoken sentence(s) for this scene (no bracket tags or emojis)",
      "editorial_title": "Optional *highlighted* serif beat title or empty string",
      "visual_prompt": "Detailed visual scene prompt matching VISUAL STYLE and character_sheet",
      "motion_prompt": "Subtle natural movement prompt (e.g. character looks up slowly, gentle breeze, slow camera push in)",
      "pexels_query": "2-3 word stock video fallback query"
    }}
  ]
}}"""

    # 1. Google Gemini
    if _gemini_configured():
        client = get_gemini_client()
        for model_name in FLASH_MODELS:
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type='application/json'),
                )
                data = _extract_json_block(getattr(resp, 'text', '') or '')
                if data:
                    scenes = [s for s in (data.get('scenes') or []) if isinstance(s, dict) and s.get('narration')]
                    if len(scenes) >= 4:
                        char_sheet = str(data.get('character_sheet') or '').strip()
                        for sc in scenes:
                            if char_sheet and char_sheet[:25].lower() not in (sc.get('visual_prompt') or '').lower():
                                sc['visual_prompt'] = f"{char_sheet}. {sc.get('visual_prompt', '')}".strip()
                        return {
                            'title': (data.get('title') or topic_clean)[:180],
                            'character_sheet': char_sheet,
                            'caption': (data.get('caption') or f"{topic_clean}\n\n#Storytelling #LevelUp #Motivation #Reels").strip(),
                            'scenes': scenes[:10],
                            'generator': model_name,
                        }
            except Exception as exc:
                logger.info('Gemini storyboard failed on %s: %s', model_name, exc)

    # 2. Hugging Face Open-Source LLM (Qwen 72B / Llama 70B)
    hf_tok = org.get_hf_token() if org else ''
    hf_data, hf_gen = _llm_hf_storyboard(prompt, hf_tok)
    if hf_data:
        scenes = [s for s in (hf_data.get('scenes') or []) if isinstance(s, dict) and s.get('narration')]
        if len(scenes) >= 4:
            char_sheet = str(hf_data.get('character_sheet') or '').strip()
            for sc in scenes:
                if char_sheet:
                    sc['visual_prompt'] = f"{char_sheet}. {sc.get('visual_prompt', '')}".strip()
            return {
                'title': (hf_data.get('title') or topic_clean)[:180],
                'character_sheet': char_sheet,
                'caption': (hf_data.get('caption') or f"{topic_clean}\n\n#Storytelling #LevelUp #Reels").strip(),
                'scenes': scenes[:10],
                'generator': hf_gen,
            }

    # 3. Pollinations Free Open-Source LLM (No API key needed!)
    if not getattr(settings, 'TESTING', False) and 'test' not in sys.argv:
        poll_data, poll_gen = _llm_pollinations_storyboard(prompt)
        if poll_data:
            scenes = [s for s in (poll_data.get('scenes') or []) if isinstance(s, dict) and s.get('narration')]
            if len(scenes) >= 4:
                char_sheet = str(poll_data.get('character_sheet') or '').strip()
                for sc in scenes:
                    if char_sheet:
                        sc['visual_prompt'] = f"{char_sheet}. {sc.get('visual_prompt', '')}".strip()
                return {
                    'title': (poll_data.get('title') or topic_clean)[:180],
                    'character_sheet': char_sheet,
                    'caption': (poll_data.get('caption') or f"{topic_clean}\n\n#Storytelling #Consistency #Reels").strip(),
                    'scenes': scenes[:10],
                    'generator': poll_gen,
                }

    # 4. Structured 8-scene emotional storytelling fallback
    px = visual_style_instruction
    scenes = [
        {
            'narration': f"Sometimes life changes quietly before anyone around you even notices what is happening inside with {topic_clean}.",
            'editorial_title': '',
            'visual_prompt': f'{px}, young dreamer looking thoughtfully out of a dimly lit bedroom window on a rainy evening',
            'motion_prompt': 'subtle head turn and gentle blink, soft window rain light, slow camera push in',
            'pexels_query': 'person window rain thoughtful',
        },
        {
            'narration': "In the beginning, you look in the mirror every morning wondering why your hard work feels invisible to everyone else.",
            'editorial_title': 'The *silent* struggle.',
            'visual_prompt': f'{px}, young person looking anxiously into a warm bathroom mirror under soft morning light',
            'motion_prompt': 'breathes deeply looking in mirror, subtle eye movement, gentle zoom in',
            'pexels_query': 'person looking mirror worried',
        },
        {
            'narration': "You carry the weight through crowded streets, noise, and endless expectations, smiling on the outside while fighting doubt inside.",
            'editorial_title': '',
            'visual_prompt': f'{px}, protagonist walking through busy golden-hour city street with warm lanterns and motion blur',
            'motion_prompt': 'character walks forward, subtle bustling street background motion',
            'pexels_query': 'busy city street walking',
        },
        {
            'narration': "Year after year passes by, and the hardest battles are always the ones nobody else can see on the surface.",
            'editorial_title': 'Years of *quiet* doubt.',
            'visual_prompt': f'{px}, earnest creator sitting in a calm warm studio room across from a wise mentor holding notes',
            'motion_prompt': 'gentle nod while listening carefully, soft depth of field',
            'pexels_query': 'mentor conversation office',
        },
        {
            'narration': "Then late one night, exhausted on the edge of the bed, you finally decide that tomorrow cannot look like yesterday.",
            'editorial_title': "It wasn't weakness. *It was the turning point.*",
            'visual_prompt': f'{px}, determined protagonist sitting by moonlight streaming through curtains, calm resolved expression',
            'motion_prompt': 'character lifts head slowly toward moonlight, warm hopeful light shift',
            'pexels_query': 'night bedroom moonlight calm',
        },
        {
            'narration': "That was the moment everything shifted — not from one giant miracle, but from showing up with quiet consistency every single day.",
            'editorial_title': '',
            'visual_prompt': f'{px}, serene mentor smiling warmly along a sunlit green tree-lined garden path in morning golden hour',
            'motion_prompt': 'warm gentle smile and sunlit leaves swaying softly, slow push in',
            'pexels_query': 'sunlit garden morning walk',
        },
        {
            'narration': f"Soon the small systems you built around {topic_clean} start compounding, turning hesitation into calm, unmistakable confidence.",
            'editorial_title': 'Small steps *compounded.*',
            'visual_prompt': f'{px}, smiling confident protagonist standing in warm sunlit studio looking at flourishing creative work',
            'motion_prompt': 'warm confident smile, golden window light glowing softly',
            'pexels_query': 'warm sunlit creative studio',
        },
        {
            'narration': "If you are in the middle of that quiet chapter right now, keep going. Share this with someone who needs that reminder today.",
            'editorial_title': 'Your chapter *is turning.*',
            'visual_prompt': f'{px}, warm golden sunrise over a peaceful balcony with protagonist looking ahead hopefully',
            'motion_prompt': 'warm sunrise glow, character smiles peacefully into morning light',
            'pexels_query': 'sunrise balcony hopeful',
        },
    ]
    return {
        'title': topic_clean[:180],
        'character_sheet': px,
        'caption': f"{topic_clean}\n\nThe hardest chapters are the ones nobody sees — until quiet consistency changes everything.\n\n#Storytelling #Consistency #LevelUp #Mindset #Reels",
        'scenes': scenes,
        'generator': 'pixar_storyboard',
    }


async def _edge_tts_synthesize_scene(text: str, voice: str, out_mp3: str) -> list[dict]:
    import edge_tts
    comm = edge_tts.Communicate(text, voice=voice, rate='-4%')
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


def _build_karaoke_subtitle_events(words: list[dict], fallback_text: str, dur: float) -> list[dict]:
    """
    Build active-word karaoke subtitle events:
      each phrase displays 4-6 words and steps the active highlight (`active_idx`) cleanly
      across words so captions feel dynamic and crisp like viral storytelling reels.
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
    chunk_size = 5
    for idx in range(0, len(words), chunk_size):
        slice_w = words[idx:idx + chunk_size]
        phrase_tokens = [w['word'] for w in slice_w]
        for local_i, w in enumerate(slice_w):
            st = round(w['start'], 2)
            en = round(slice_w[local_i + 1]['start'] if local_i + 1 < len(slice_w) else max(w['end'], st + 0.35), 2)
            if en <= st:
                en = round(st + 0.2, 2)
            events.append({
                'words': phrase_tokens,
                'active_idx': local_i,
                'start': st,
                'end': en,
            })
    return events


def synthesize_scene_audio(text: str, voice: str, out_mp3: str, ffmpeg_exe: str) -> tuple[float, list[dict]]:
    """Generate neural storytelling TTS audio and word-timed karaoke subtitle cues."""
    words = []
    try:
        words = _run_async_safe(_edge_tts_synthesize_scene(text, voice, out_mp3)) or []
    except Exception as exc:
        logger.warning('edge-tts failed, using fallback silence: %s', exc)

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

    events = _build_karaoke_subtitle_events(words, text, dur)
    return dur, events


def _fetch_gemini_image(prompt: str, tmpdir: str, idx: int) -> str | None:
    """Google Gemini Imagen 3/4 & Flash Image generator."""
    if not _gemini_configured():
        return None
    client = get_gemini_client()

    for im_model in ('imagen-3.0-generate-002', 'imagen-4.0-fast-generate-001'):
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
                return out
        except Exception as exc:
            logger.info('Gemini Imagen (%s) unavailable: %s', im_model, exc)

    for g_model in ('gemini-2.5-flash-image', 'gemini-2.0-flash-exp-image-generation'):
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
                        return out
        except Exception as exc:
            logger.info('Gemini Flash Image (%s) unavailable: %s', g_model, exc)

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
            timeout=15,
        )
        if submit.status_code not in (200, 202):
            return None
        gen_id = (submit.json() or {}).get('id')
        if not gen_id:
            return None
        for _ in range(18):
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
    """Free Open-Source Pollinations Flux stack (`flux`, `flux-realism`, `flux-3d`, `turbo`) with zero API key."""
    clean_p = re.sub(r'\s+', ' ', prompt or '').strip()[:320]
    if not clean_p:
        return None, ''
    for pmodel in ('flux', 'flux-realism', 'flux-3d', 'turbo'):
        try:
            url = (
                f'https://image.pollinations.ai/prompt/{quote(clean_p)}'
                f'?width=720&height=1280&nologo=true&enhance=true&model={pmodel}&seed={200 + idx}'
            )
            r = requests.get(url, timeout=30, headers={'User-Agent': img_sources.UA})
            if r.status_code == 200 and r.content and len(r.content) > 5000:
                with Image.open(io.BytesIO(r.content)) as im:
                    rgb = im.convert('RGB').resize((1080, 1920), Image.Resampling.LANCZOS)
                    rgb.save(out_jpg, 'JPEG', quality=92)
                    return out_jpg, f'pollinations_{pmodel}'
        except Exception as exc:
            logger.info('Pollinations (%s) skipped: %s', pmodel, exc)
    return None, ''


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


def _fetch_pixabay_video(query: str, tmpdir: str, idx: int) -> str | None:
    """Optional free Pixabay HD stock videos (`PIXABAY_API_KEY`)."""
    pix_key = (os.getenv('PIXABAY_API_KEY') or '').strip()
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
        logger.info('Pixabay fetch skipped: %s', exc)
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


def _render_fallback_scene_image(scene: dict, out_jpg: str, idx: int, org_name: str = '') -> tuple[str, str]:
    """Rich atmospheric cinema gradient canvas when remote generators are offline."""
    palettes = [
        ((16, 22, 34), (42, 62, 92)),
        ((24, 20, 32), (68, 48, 84)),
        ((14, 28, 30), (36, 68, 66)),
        ((28, 22, 18), (82, 54, 34)),
    ]
    c1, c2 = palettes[idx % len(palettes)]
    img = Image.new('RGB', (1080, 1920), c1)
    draw = ImageDraw.Draw(img)
    for y in range(0, 1920, 8):
        t = y / 1920.0
        col = tuple(int(c1[k] * (1 - t) + c2[k] * t) for k in range(3))
        draw.rectangle([0, y, 1080, y + 8], fill=col)
    img.save(out_jpg, 'JPEG', quality=90)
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
    Center-lower frosted dark pill with Lora-Regular typography and live gold (#F5B749) active-word emphasis.
    """
    img = Image.new('RGBA', (1080, 260), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _load_font('Lora-Regular.ttf', 44)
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
    line_h = 56
    box_w = max_tw + 56
    box_h = len(lines) * line_h + 28
    bx = (1080 - box_w) // 2
    by = 78
    draw.rounded_rectangle([bx, by, bx + box_w, by + box_h], radius=16, fill=(14, 15, 22, 165))

    y = by + 13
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
        f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        f"zoompan=z='{z}':d={d}:x='{x}':y='{y}':s=1080x1920:fps={fps},"
        f"eq=contrast=1.05:saturation=1.10,vignette=PI/7,setsar=1,format=yuv420p"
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
) -> tuple[str, str]:
    vid_src = None
    img_src = None
    used = ''
    vprompt = scene.get('visual_prompt') or scene.get('narration', '')
    mprompt = scene.get('motion_prompt') or ''
    pquery = scene.get('pexels_query') or 'person city'

    # 1. Hugging Face Open-Source Video / FLUX / CogVideoX / LTX-Video / Wan2.2
    if provider in ('huggingface', 'auto') and hf_token:
        vid_src, img_src, used = _fetch_hf_video_or_image(vprompt, mprompt, hf_token, tmpdir, scene_idx)

    # 2. Gemini Imagen 3/4 + Flash Image (optionally animated via HF I2V)
    if not vid_src and not img_src and provider in ('auto', 'huggingface'):
        img_src = _fetch_gemini_image(vprompt, tmpdir, scene_idx)
        if img_src:
            used = 'gemini_imagen'
            if hf_token:
                anim = _animate_image_with_hf(img_src, mprompt, hf_token, tmpdir, scene_idx)
                if anim:
                    vid_src = anim
                    used = 'gemini_hf_i2v'

    # 3. Stock Video APIs (Pexels -> Pixabay -> Wikimedia Commons Open-Source Video)
    if not vid_src and not img_src and provider in ('pexels', 'auto') and pexels_key:
        vid_src = _fetch_pexels_vertical_video(pquery, pexels_key, tmpdir, scene_idx)
        if vid_src:
            used = 'pexels_video'

    if not vid_src and not img_src and provider in ('pexels', 'auto'):
        vid_src = _fetch_pixabay_video(pquery, tmpdir, scene_idx)
        if vid_src:
            used = 'pixabay_video'

    # 4. Free No-Key Open-Source Pollinations Flux Stack (flux / flux-realism / flux-3d)
    if not vid_src and not img_src and provider in ('pollinations_flux', 'auto'):
        img_src, pused = _fetch_pollinations_flux_image(
            vprompt, os.path.join(tmpdir, f'poll_{scene_idx}.jpg'), scene_idx
        )
        if img_src:
            used = pused

    # 5. Crowdsourced Open-Source AI Horde GPUs (free anonymous access)
    if not vid_src and not img_src and provider in ('ai_horde', 'auto'):
        img_src = _fetch_ai_horde_image(vprompt, tmpdir, scene_idx)
        if img_src:
            used = 'ai_horde_open'

    # 6. Wikimedia Commons Open-Source CC Video Search (zero API key!)
    if not vid_src and not img_src and provider in ('wikimedia', 'auto'):
        vid_src = _fetch_wikimedia_open_video(pquery, tmpdir, scene_idx)
        if vid_src:
            used = 'wikimedia_cc_video'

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
                int(phr.get('active_idx', 0)),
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

    cmd = [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error']
    if vid_src:
        cmd += ['-stream_loop', '-1', '-t', f'{duration:.2f}', '-i', vid_src]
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
        filter_parts.append(f"{last_label}[{next_in_idx}:v]overlay=0:220:shortest=1{next_label}")
        last_label = next_label
        next_in_idx += 1

    # Cap total per-scene overlay inputs for fast FFmpeg filtergraphs
    for idx, (png, st, en) in enumerate(cap_pngs[:40]):
        cmd += ['-loop', '1', '-t', f'{duration:.2f}', '-i', png]
        next_label = f'[vc_{scene_idx}_{idx}]'
        filter_parts.append(
            f"{last_label}[{next_in_idx}:v]overlay=0:1040:enable='between(t,{st:.2f},{en:.2f})':shortest=1{next_label}"
        )
        last_label = next_label
        next_in_idx += 1

    cmd += [
        '-filter_complex', ';'.join(filter_parts),
        '-map', last_label, '-map', '1:a',
        '-t', f'{duration:.2f}',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
        '-c:a', 'aac', '-b:a', '128k', '-ar', '44100', '-ac', '2',
        out_clip,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    if proc.returncode != 0 or not os.path.exists(out_clip):
        raise RuntimeError(f'Scene {scene_idx} FFmpeg error: {(proc.stderr or "")[-300:]}')
    return out_clip, used


def _assemble_with_xfade(ffmpeg_exe: str, clips: list[str], clip_durs: list[float], out_mp4: str) -> bool:
    """Stitch scene clips with smooth 0.35s cross-dissolve video + audio transitions."""
    if len(clips) < 2 or min(clip_durs) < 1.2:
        return False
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
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return proc.returncode == 0 and os.path.exists(out_mp4)


def generate_60s_reel_job(job) -> MediaAsset:
    """Execute full Open-Source Multi-Engine 60-120s storytelling Reel render and save to S3 + MediaAsset."""
    ffmpeg_exe = resolve_ffmpeg_binary()
    if not ffmpeg_exe:
        raise RuntimeError('FFmpeg binary is not available on this server.')

    org = job.organization
    hf_token = org.get_hf_token()
    pexels_key = org.get_pexels_api_key()
    style = getattr(job, 'style', 'pixar_story') or 'pixar_story'

    job.status = 'scripting'
    job.progress_pct = 15
    job.step_label = 'Writing 8-scene storytelling script & character bible...'
    job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

    custom_script = job.pipeline_item.body_script if job.pipeline_item_id else ''
    board = plan_60s_reel_storyboard(
        org,
        job.topic_prompt,
        target_seconds=job.target_seconds or 65,
        custom_script=custom_script,
        style=style,
    )
    scenes = board['scenes']
    job.storyboard = board
    job.save(update_fields=['storyboard', 'updated_at'])

    with tempfile.TemporaryDirectory(prefix='pro_reel_story_') as tmpdir:
        job.status = 'voicing'
        job.progress_pct = 35
        job.step_label = f'Recording neural storytelling voiceover & karaoke cues ({job.voice})...'
        job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

        scene_audio = []
        for idx, sc in enumerate(scenes):
            amp3 = os.path.join(tmpdir, f'voice_{idx}.mp3')
            dur, phrases = synthesize_scene_audio(sc['narration'], job.voice, amp3, ffmpeg_exe)
            scene_audio.append((dur, phrases, amp3))

        job.status = 'rendering_scenes'
        job.progress_pct = 58
        job.step_label = f'Generating {len(scenes)} animated vertical scenes across open-source AI engines...'
        job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

        def _render_one(idx):
            dur, phrases, amp3 = scene_audio[idx]
            return _render_scene_video_with_captions(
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
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            rendered = list(pool.map(_render_one, range(len(scenes))))

        clips = [c for c, _ in rendered]
        providers_used = sorted({u for _, u in rendered})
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
        bgm_wav = _generate_dynamic_ambient_wav(actual_dur + 1.0, os.path.join(tmpdir, 'ambient_score.wav'))
        final_mp4 = os.path.join(tmpdir, 'final_story_reel.mp4')
        p2 = subprocess.run(
            [
                ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error',
                '-i', raw_concat,
                '-i', bgm_wav,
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
    job.step_label = f'Ready ({vmeta.get("duration") or "65s"}, engines: {", ".join(providers_used)})'
    job.save(update_fields=['storyboard', 'output_media', 'status', 'progress_pct', 'step_label', 'updated_at'])

    if job.pipeline_item_id:
        pitem = job.pipeline_item
        pitem.edited_media = asset
        if not pitem.caption:
            pitem.caption = board.get('caption') or ''
        pitem.status = 'edited'
        pitem.save(update_fields=['edited_media', 'caption', 'status', 'updated_at'])

    return asset
