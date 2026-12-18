"""
Pro 60-90s Narrated Storytelling AI Reel Generator (matching Sample-Abaa.mp4 style):
  1. Storyboard: 8-scene emotional 3D Pixar-style storytelling or tech breakdown via Gemini.
  2. Neural Voiceover + timed sentence/phrase cues via `edge-tts`.
  3. Scene Visuals & Animation Priority:
       - Gemini Imagen 3 / Gemini 2.5 Flash Image (`GEMINI_API_KEY`) for rich 3D Pixar keyframes
       - Hugging Face (`HF_TOKEN`): `FLUX.1-schnell` + `Wan2.2-I2V` (`image_to_video` / `text_to_video`)
       - Pexels HD Vertical Stock Video (`PEXELS_API_KEY`)
       - Pollinations Flux (`720x1280` -> `1080x1920`) / rich editorial canvas + FFmpeg Ken Burns motion
  4. Sample-Abaa Editorial Typography:
       - Top-left `Lora-Regular` white + `Lora-Italic` warm gold (`#F5B749`) beat title
       - Center-lower translucent dark pill with crisp `Lora-Regular` white subtitles
       - Soft warm ambient background chord pad mixed under voiceover (`loudnorm -14 LUFS`), saved to S3.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import os
import re
import subprocess
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from google.genai import types
from PIL import Image, ImageDraw, ImageFont

from apps.accounts.models import BrandVoiceSettings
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
]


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


def plan_60s_reel_storyboard(
    org,
    topic_prompt: str,
    *,
    target_seconds: int = 65,
    custom_script: str = '',
    style: str = 'pixar_story',
) -> dict:
    """Create an 8-scene ~65-90s vertical storytelling storyboard matching Sample-Abaa.mp4 pacing."""
    topic_clean = (topic_prompt or '').strip() or 'A quiet comeback story of consistency changing everything'
    voice_cfg = BrandVoiceSettings.objects.filter(organization=org).first()
    tone = getattr(voice_cfg, 'tone', '') or 'Warm, emotional, human-first cinematic storytelling'
    scene_count = 8 if target_seconds <= 75 else 10
    words_target = max(130, min(220, int(target_seconds * 2.4)))
    is_pixar = (style != 'tech_modern')

    visual_style_instruction = (
        '3D Pixar Disney animation studio movie still aesthetic: expressive characters in rich atmospheric environments, '
        'warm cinema lighting, shallow depth of field, vertical 9:16 framing, ZERO text or letters inside the image.'
        if is_pixar
        else 'Ultra-crisp modern tech documentary vertical 9:16 cinematography, moody neon studio lighting, ZERO text.'
    )

    if _gemini_configured():
        script_hint = f"\nAdapt or include the creator's script notes below:\n{custom_script[:1500]}\n" if custom_script.strip() else ""
        prompt = f"""Create an emotional, deeply engaging {target_seconds}-second vertical Instagram Reel storyboard (~{words_target} spoken words total, {scene_count} scenes).
TOPIC / STORY: {topic_clean}
TONE: {tone}
VISUAL STYLE: {visual_style_instruction}
{script_hint}
Story arc:
- Scene 1: Emotional / visual hook introducing a relatable human tension (<14 words)
- Scenes 2-{scene_count - 1}: Deep narrative progression showing struggle -> turning point -> breakthrough -> quiet proof (18-24 spoken words each)
- Scene {scene_count}: Heartfelt closing insight + memorable sign-off / share CTA

For `editorial_title`: on about half of the key scenes (especially turning points), include a short 3-7 word serif chapter title with `*asterisks*` around the 2-3 emotional highlight words (e.g. "Ten *long* years." or "It wasn't luck. *It was the turning point.*"). Leave `editorial_title` as "" on regular dialogue beats so scenes breathe visually.

Return STRICT JSON:
{{
  "title": "Short story title",
  "caption": "Heartfelt Instagram Reel caption with relatable takeaway and 5 hashtags",
  "scenes": [
    {{
      "narration": "Warm spoken sentence(s) for this scene (no bracket tags or emojis)",
      "editorial_title": "Optional *highlighted* serif beat title or empty string",
      "visual_prompt": "Detailed {visual_style_instruction} prompt describing character, setting, clothing, lighting, expression",
      "motion_prompt": "Subtle natural movement prompt (e.g. character looks up slowly, gentle breeze, soft camera push in)",
      "pexels_query": "2-3 word stock video fallback query"
    }}
  ]
}}"""
        client = get_gemini_client()
        for model_name in FLASH_MODELS:
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type='application/json'),
                )
                txt = (getattr(resp, 'text', '') or '').strip()
                if txt.startswith('```'):
                    txt = re.sub(r'^```(?:json)?\s*', '', txt)
                    txt = re.sub(r'\s*```$', '', txt)
                data = json.loads(txt)
                scenes = [s for s in (data.get('scenes') or []) if isinstance(s, dict) and s.get('narration')]
                if len(scenes) >= 4:
                    return {
                        'title': (data.get('title') or topic_clean)[:180],
                        'caption': (data.get('caption') or f"{topic_clean}\n\n#Storytelling #LevelUp #Motivation #Reels").strip(),
                        'scenes': scenes[:10],
                        'generator': model_name,
                    }
            except Exception as exc:
                logger.info('Gemini storyboard failed on %s: %s', model_name, exc)

    # Structured 8-scene emotional 3D Pixar storytelling fallback (~160 spoken words)
    px = '3D Pixar Disney animation movie still, expressive South Asian character, cinematic warm lighting, shallow depth of field, vertical 9:16, no text, no watermark'
    scenes = [
        {
            'narration': f"Sometimes life changes quietly before anyone around you even notices what is happening inside with {topic_clean}.",
            'editorial_title': '',
            'visual_prompt': f'{px}, young boy looking thoughtfully out of a dimly lit bedroom window on a rainy evening',
            'motion_prompt': 'subtle head turn and gentle blink, soft window rain light, slow camera push in',
            'pexels_query': 'person window rain thoughtful',
        },
        {
            'narration': "In the beginning, you look in the mirror every morning wondering why your hard work feels invisible to everyone else.",
            'editorial_title': 'The *silent* struggle.',
            'visual_prompt': f'{px}, young bearded man in grey shirt looking anxiously into a bathroom mirror under soft light',
            'motion_prompt': 'man breathes deeply looking in mirror, subtle eye movement, gentle zoom in',
            'pexels_query': 'man looking mirror worried',
        },
        {
            'narration': "You carry the weight through crowded streets, noise, and endless expectations, smiling on the outside while fighting doubt inside.",
            'editorial_title': '',
            'visual_prompt': f'{px}, young bearded man wiping his forehead walking through busy sunlit Indian city street with auto rickshaws',
            'motion_prompt': 'character walks slightly forward wiping forehead, subtle street background motion',
            'pexels_query': 'busy city street walking',
        },
        {
            'narration': "Year after year passes by, and the hardest battles are always the ones nobody else can see on the surface.",
            'editorial_title': 'Years of *quiet* doubt.',
            'visual_prompt': f'{px}, earnest man sitting in a calm office room across from a wise mentor holding notes',
            'motion_prompt': 'gentle nod and hand gesture while listening carefully, soft studio depth',
            'pexels_query': 'mentor conversation office',
        },
        {
            'narration': "Then late one night, exhausted on the edge of the bed, you finally decide that tomorrow cannot look like yesterday.",
            'editorial_title': "It wasn't weakness. *It was the beginning of change.*",
            'visual_prompt': f'{px}, young man sitting on bed at night with moonlight streaming through curtains, calm determined look',
            'motion_prompt': 'character lifts head slowly toward moonlight, warm hopeful light shift',
            'pexels_query': 'night bedroom moonlight calm',
        },
        {
            'narration': "That was the moment everything shifted — not from one giant miracle, but from showing up with quiet consistency every single day.",
            'editorial_title': '',
            'visual_prompt': f'{px}, serene elder woman smiling warmly along a sunlit green tree-lined garden path in morning golden hour',
            'motion_prompt': 'warm gentle smile and sunlit leaves swaying softly, slow push in',
            'pexels_query': 'sunlit garden morning walk',
        },
        {
            'narration': f"Soon the small systems you built around {topic_clean} start compounding, turning hesitation into calm, unmistakable confidence.",
            'editorial_title': 'Small steps *compounded.*',
            'visual_prompt': f'{px}, smiling confident young woman wearing glasses in saree standing in warm sunlit living room',
            'motion_prompt': 'warm confident smile, golden window light glowing softly',
            'pexels_query': 'warm sunlit living room portrait',
        },
        {
            'narration': "If you are in the middle of that quiet chapter right now, keep going. Share this with someone who needs that reminder today.",
            'editorial_title': 'Your chapter *is turning.*',
            'visual_prompt': f'{px}, warm golden sunrise over a peaceful neighborhood balcony with smiling protagonist looking ahead hopefully',
            'motion_prompt': 'warm sunrise glow, character smiles peacefully into morning light',
            'pexels_query': 'sunrise balcony hopeful',
        },
    ]
    return {
        'title': topic_clean[:180],
        'caption': f"{topic_clean}\n\nThe hardest chapters are the ones nobody sees — until quiet consistency changes everything.\n\nShare this with someone building through a quiet season.\n\n#Storytelling #Consistency #LevelUp #Mindset #Reels",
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


def synthesize_scene_audio(text: str, voice: str, out_mp3: str, ffmpeg_exe: str) -> tuple[float, list[dict]]:
    """Generate neural storytelling TTS audio and grouped 5-7 word sentence subtitle cues."""
    words = []
    try:
        words = asyncio.run(_edge_tts_synthesize_scene(text, voice, out_mp3))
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

    # Sample-Abaa style uses natural 5-7 word conversational subtitle phrases rather than 3-word ALL CAPS
    phrases = []
    if words:
        chunk_size = 6
        for idx in range(0, len(words), chunk_size):
            slice_w = words[idx:idx + chunk_size]
            phrases.append({
                'text': ' '.join(w['word'] for w in slice_w),
                'start': round(slice_w[0]['start'], 2),
                'end': round(max(slice_w[-1]['end'], slice_w[0]['start'] + 0.65), 2),
            })
    else:
        toks = text.split()
        step = max(4, len(toks) // 2)
        groups = [' '.join(toks[i:i + step]) for i in range(0, len(toks), step)]
        per = dur / max(1, len(groups))
        for i, g in enumerate(groups):
            phrases.append({'text': g, 'start': round(i * per, 2), 'end': round((i + 1) * per, 2)})

    return dur, phrases


def _fetch_gemini_image(prompt: str, tmpdir: str, idx: int) -> str | None:
    """Try Google Gemini / Imagen (`GEMINI_API_KEY`) to render 3D Pixar vertical stills."""
    if not _gemini_configured():
        return None
    client = get_gemini_client()

    # 1. Try Imagen 3 / 4 via generate_images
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
                    im.convert('RGB').save(out, 'JPEG', quality=92)
                return out
        except Exception as exc:
            logger.info('Gemini Imagen (%s) unavailable: %s', im_model, exc)

    # 2. Try native Gemini Image generation (`gemini-2.5-flash-image` / `gemini-2.0-flash-exp-image-generation`)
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
                            im.convert('RGB').save(out, 'JPEG', quality=92)
                        return out
        except Exception as exc:
            logger.info('Gemini Flash Image (%s) unavailable: %s', g_model, exc)

    return None


def _animate_image_with_hf(img_path: str, motion_prompt: str, hf_token: str, tmpdir: str, idx: int) -> str | None:
    """Use Hugging Face Image-to-Video (`Wan2.2-I2V`) to animate a 3D Pixar still so characters move naturally."""
    if not hf_token or not img_path or not os.path.exists(img_path):
        return None
    try:
        from huggingface_hub import InferenceClient
        client = InferenceClient(provider='auto', api_key=hf_token)
        with open(img_path, 'rb') as fp:
            img_bytes = fp.read()
        for i2v_model in ('Wan-AI/Wan2.2-I2V-A14B', 'Wan-AI/Wan2.2-TI2V-5B'):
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
    if not hf_token:
        return None, None, ''
    from huggingface_hub import InferenceClient

    client = InferenceClient(provider='auto', api_key=hf_token)
    for model_id in ('Wan-AI/Wan2.2-TI2V-5B', 'Lightricks/LTX-Video', 'Wan-AI/Wan2.1-T2V-14B'):
        try:
            vbytes = client.text_to_video(prompt=prompt, model=model_id)
            if vbytes and len(vbytes) > 5000:
                vp = os.path.join(tmpdir, f'hf_vid_{idx}.mp4')
                with open(vp, 'wb') as f:
                    f.write(vbytes)
                return vp, None, 'huggingface_video'
        except Exception as exc:
            logger.info('HF text_to_video (%s) skipped: %s', model_id, exc)

    for img_model in ('black-forest-labs/FLUX.1-schnell', 'stabilityai/stable-diffusion-xl-base-1.0'):
        try:
            pil_img = client.text_to_image(prompt=prompt, model=img_model)
            if pil_img is not None:
                ip = os.path.join(tmpdir, f'hf_img_{idx}.jpg')
                pil_img.convert('RGB').save(ip, 'JPEG', quality=92)
                anim = _animate_image_with_hf(ip, motion_prompt, hf_token, tmpdir, idx)
                if anim:
                    return anim, ip, 'huggingface_flux_i2v'
                return None, ip, 'huggingface_flux'
        except Exception as exc:
            logger.info('HF text_to_image (%s) skipped: %s', img_model, exc)

    return None, None, ''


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


def _render_fallback_scene_image(scene: dict, out_jpg: str, idx: int, org_name: str = '') -> tuple[str, str]:
    """Try Pollinations (`720x1280` scaled to `1080x1920`), else draw atmospheric editorial scene."""
    bg_bytes = None
    try:
        prompt = re.sub(r'\s+', ' ', scene.get('visual_prompt') or '').strip()[:300]
        if prompt:
            url = f'https://image.pollinations.ai/prompt/{requests.utils.quote(prompt)}?width=720&height=1280&nologo=true&model=flux&seed={100 + idx}'
            r = requests.get(url, timeout=30, headers={'User-Agent': img_sources.UA})
            if r.status_code == 200 and r.content and len(r.content) > 5000:
                bg_bytes = r.content
    except Exception:
        bg_bytes = None

    if bg_bytes:
        try:
            with Image.open(io.BytesIO(bg_bytes)) as im:
                rgb = im.convert('RGB').resize((1080, 1920), Image.Resampling.LANCZOS)
                rgb.save(out_jpg, 'JPEG', quality=92)
                return out_jpg, 'pollinations_flux'
        except Exception:
            pass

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
    """
    Match Sample-Abaa.mp4 top-left editorial serif chapter heading:
      Lora-Regular white + Lora-Italic warm amber (#F5B749) for *italicized* spans + thin gold accent bar.
    """
    img = Image.new('RGBA', (1080, 420), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font_reg = _load_font('Lora-Regular.ttf', 62)
    font_ital = _load_font('Lora-Italic.ttf', 64)

    # Parse *italic* segments into word tokens
    parts = re.split(r'(\*[^*]+\*)', (editorial_title or '').strip())
    tokens = []
    for part in parts:
        if not part:
            continue
        is_emph = part.startswith('*') and part.endswith('*') and len(part) > 2
        clean = part[1:-1] if is_emph else part
        for w in clean.split():
            tokens.append((w, is_emph))

    # Wrap tokens into lines fitting max 860px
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


def _render_abaa_subtitle_png(text: str, out_png: str) -> str:
    """
    Match Sample-Abaa.mp4 center-lower translucent subtitle pill:
      Soft dark translucent rounded pill (`rgba(14,15,20,152)`), clean white Lora-Regular serif text, NO bright borders.
    """
    img = Image.new('RGBA', (1080, 260), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _load_font('Lora-Regular.ttf', 42)
    words = (text or '').strip().split()
    lines = []
    cur = []
    for w in words:
        cand = ' '.join(cur + [w])
        if cur and draw.textbbox((0, 0), cand, font=font)[2] > 780:
            lines.append(' '.join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(' '.join(cur))
    lines = lines[:2]

    if not lines:
        img.save(out_png, 'PNG')
        return out_png

    line_widths = [draw.textbbox((0, 0), ln, font=font)[2] for ln in lines]
    max_tw = max(line_widths)
    line_h = 54
    box_w = max_tw + 52
    box_h = len(lines) * line_h + 26
    bx = (1080 - box_w) // 2
    by = 80
    draw.rounded_rectangle([bx, by, bx + box_w, by + box_h], radius=14, fill=(14, 15, 22, 152))

    y = by + 12
    for idx_l, ln in enumerate(lines):
        lx = (1080 - line_widths[idx_l]) // 2
        draw.text((lx + 1, y + 2), ln, font=font, fill=(0, 0, 0, 140))
        draw.text((lx, y), ln, font=font, fill=(255, 255, 255, 255))
        y += line_h
    img.save(out_png, 'PNG')
    return out_png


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

    # 1. Hugging Face explicit or Auto with HF token
    if provider in ('huggingface', 'auto') and hf_token:
        vid_src, img_src, used = _fetch_hf_video_or_image(
            scene.get('visual_prompt') or scene.get('narration', ''),
            scene.get('motion_prompt') or '',
            hf_token,
            tmpdir,
            scene_idx,
        )

    # 2. Gemini Imagen / Flash Image (uses configured GEMINI_API_KEY; animates with HF I2V if HF_TOKEN set)
    if not vid_src and not img_src and provider != 'pexels':
        img_src = _fetch_gemini_image(scene.get('visual_prompt') or scene.get('narration', ''), tmpdir, scene_idx)
        if img_src:
            used = 'gemini_imagen'
            if hf_token:
                anim = _animate_image_with_hf(img_src, scene.get('motion_prompt') or '', hf_token, tmpdir, scene_idx)
                if anim:
                    vid_src = anim
                    used = 'gemini_imagen_hf_i2v'

    # 3. Pexels Vertical HD Stock
    if not vid_src and not img_src and provider in ('pexels', 'auto') and pexels_key:
        vid_src = _fetch_pexels_vertical_video(scene.get('pexels_query') or 'person', pexels_key, tmpdir, scene_idx)
        if vid_src:
            used = 'pexels_video'

    # 4. Pollinations / Editorial canvas fallback
    if not vid_src and not img_src:
        img_src, used = _render_fallback_scene_image(scene, os.path.join(tmpdir, f'scene_{scene_idx}.jpg'), scene_idx, org_name=org_name)

    title_png = None
    ed_title = (scene.get('editorial_title') or '').strip()
    if ed_title:
        title_png = _render_abaa_title_png(ed_title, os.path.join(tmpdir, f'title_{scene_idx}.png'))

    cap_pngs = []
    for p_idx, phr in enumerate(phrases):
        if phr.get('text'):
            png = _render_abaa_subtitle_png(phr['text'], os.path.join(tmpdir, f'cap_{scene_idx}_{p_idx}.png'))
            cap_pngs.append((png, phr['start'], phr['end']))

    out_clip = os.path.join(tmpdir, f'clip_{scene_idx}.mp4')
    fps = 30
    total_frames = max(30, int(round(duration * fps)))

    cmd = [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error']
    if vid_src:
        cmd += ['-stream_loop', '-1', '-t', f'{duration:.2f}', '-i', vid_src]
        base_filter = '[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p[v0]'
    else:
        cmd += ['-loop', '1', '-t', f'{duration:.2f}', '-i', img_src]
        z_expr = "min(zoom+0.0009,1.12)" if scene_idx % 2 == 0 else "if(eq(on,1),1.12,max(1.0,zoom-0.0008))"
        base_filter = (
            f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
            f"zoompan=z='{z_expr}':d={total_frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps={fps},"
            f"setsar=1,format=yuv420p[v0]"
        )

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

    for idx, (png, st, en) in enumerate(cap_pngs):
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


def generate_60s_reel_job(job) -> MediaAsset:
    """Execute full Sample-Abaa-style 60-90s storytelling Reel render and save to S3 + MediaAsset."""
    ffmpeg_exe = resolve_ffmpeg_binary()
    if not ffmpeg_exe:
        raise RuntimeError('FFmpeg binary is not available on this server.')

    org = job.organization
    hf_token = org.get_hf_token()
    pexels_key = org.get_pexels_api_key()
    style = getattr(job, 'style', 'pixar_story') or 'pixar_story'

    job.status = 'scripting'
    job.progress_pct = 15
    job.step_label = 'Writing 8-scene storytelling script with Gemini...'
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
        job.step_label = f'Recording warm storytelling voiceover ({job.voice})...'
        job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

        scene_audio = []
        for idx, sc in enumerate(scenes):
            amp3 = os.path.join(tmpdir, f'voice_{idx}.mp3')
            dur, phrases = synthesize_scene_audio(sc['narration'], job.voice, amp3, ffmpeg_exe)
            scene_audio.append((dur, phrases, amp3))

        job.status = 'rendering_scenes'
        job.progress_pct = 60
        job.step_label = f'Generating {len(scenes)} 3D animated vertical scenes & subtitles...'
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
        total_dur = max(10.0, sum(d for d, _, _ in scene_audio))

        job.status = 'assembling'
        job.progress_pct = 88
        job.step_label = 'Mixing emotional ambient score & normalizing (-14 LUFS)...'
        job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

        concat_txt = os.path.join(tmpdir, 'concat.txt')
        with open(concat_txt, 'w', encoding='utf-8') as cf:
            for cp in clips:
                cf.write(f"file '{cp}'\n")

        # Soft warm ambient music chord pad (C-major 9th / gentle warm pad lowpassed)
        raw_concat = os.path.join(tmpdir, 'raw_concat.mp4')
        p1 = subprocess.run(
            [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', concat_txt, '-c', 'copy', raw_concat],
            capture_output=True, text=True, timeout=180,
        )
        if p1.returncode != 0 or not os.path.exists(raw_concat):
            raise RuntimeError(f'Concat failed: {(p1.stderr or "")[-300:]}')

        final_mp4 = os.path.join(tmpdir, 'final_story_reel.mp4')
        ambient_expr = "aevalsrc=0.04*(sin(2*PI*220*t)+0.7*sin(2*PI*277.18*t)+0.6*sin(2*PI*329.63*t)+0.5*sin(2*PI*415.30*t)):s=44100:d={dur:.2f}".format(dur=total_dur)
        p2 = subprocess.run(
            [
                ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error',
                '-i', raw_concat,
                '-f', 'lavfi', '-i', ambient_expr,
                '-filter_complex',
                '[0:a]loudnorm=I=-14:TP=-1.5:LRA=11[voice];'
                '[1:a]lowpass=f=700,volume=0.08[pad];'
                '[voice][pad]amix=inputs=2:duration=first:dropout_transition=3[aout]',
                '-map', '0:v', '-map', '[aout]',
                '-c:v', 'copy', '-c:a', 'aac', '-b:a', '128k',
                '-movflags', '+faststart',
                final_mp4,
            ],
            capture_output=True, text=True, timeout=240,
        )
        if p2.returncode != 0 or not os.path.exists(final_mp4):
            # Fallback normalize without ambient pad if aevalsrc disabled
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

    storage_name = 's3' if getattr(settings, 'USE_S3_MEDIA', False) else 'local'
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
        tags=['#AIReel', '#Storytelling', *[f'#{p}' for p in providers_used]],
    )

    board['providers_used'] = providers_used
    job.storyboard = board
    job.output_media = asset
    job.status = 'completed'
    job.progress_pct = 100
    job.step_label = f'Ready ({vmeta.get("duration") or "65s"}, visuals: {", ".join(providers_used)})'
    job.save(update_fields=['storyboard', 'output_media', 'status', 'progress_pct', 'step_label', 'updated_at'])

    if job.pipeline_item_id:
        pitem = job.pipeline_item
        pitem.edited_media = asset
        if not pitem.caption:
            pitem.caption = board.get('caption') or ''
        pitem.status = 'edited'
        pitem.save(update_fields=['edited_media', 'caption', 'status', 'updated_at'])

    return asset
