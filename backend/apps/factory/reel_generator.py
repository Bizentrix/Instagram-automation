"""
Pro 60-Second AI Reel Generator:
  1. Storyboard (~60s, 7 scenes, ~150 spoken words) via Gemini (`google-genai`)
  2. Natural AI Voiceover + word/phrase timestamps via `edge-tts`
  3. Scene visual clips (~7-9s each) via:
       - Hugging Face Inference Providers (`HF_TOKEN`: Wan2.2 / LTX-Video T2V, or FLUX.1-schnell T2I + motion)
       - Pexels Vertical HD Video B-Roll (`PEXELS_API_KEY`)
       - Pollinations AI + Branded Pillow cards + smooth FFmpeg `zoompan` Ken Burns motion (always works)
  4. Burn bold Reels-safe subtitles (Pillow RGBA PNGs + FFmpeg overlay) & loudnorm `-14 LUFS`, saved to AWS S3.
"""
from __future__ import annotations

import asyncio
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
    {'id': 'en-US-AndrewNeural', 'label': 'Andrew (US Male · Natural & Engaging)'},
    {'id': 'en-US-AvaNeural', 'label': 'Ava (US Female · Crisp & Clear)'},
    {'id': 'en-IN-PrabhatNeural', 'label': 'Prabhat (India Male · Tech & Business)'},
    {'id': 'en-IN-NeerjaNeural', 'label': 'Neerja (India Female · Warm & Clear)'},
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


def plan_60s_reel_storyboard(org, topic_prompt: str, *, target_seconds: int = 60, custom_script: str = '') -> dict:
    """Create a 7-scene ~60-second Reel storyboard with ~145-165 spoken words + caption + visual prompts."""
    topic_clean = (topic_prompt or '').strip() or 'Top AI & Automation Tools Saving Creators Hours Every Week'
    voice_cfg = BrandVoiceSettings.objects.filter(organization=org).first()
    tone = getattr(voice_cfg, 'tone', '') or 'Punchy, modern, practical'
    words_target = max(110, min(180, int(target_seconds * 2.5)))

    if _gemini_configured():
        script_hint = f"\nUser-provided script / key points to adapt cleanly:\n{custom_script[:1500]}\n" if custom_script.strip() else ""
        prompt = f"""Create a 60-second vertical Instagram Reel video storyboard (~{words_target} spoken words total).
TOPIC: {topic_clean}
BRAND TONE: {tone}
{script_hint}
Return STRICT JSON with 7 scenes that flow like a compelling 60-second viral tech/growth Reel:
- Scene 1: 3-second scroll-stopping hook (<12 words)
- Scenes 2-6: Crisp story arc, real concrete details/takeaways (20-26 spoken words each)
- Scene 7: Sharp closing takeaway + save/share CTA (~18 words)

Schema:
{{
  "title": "Short Reel title",
  "caption": "Engaging Instagram Reel caption with CTA and 5 hashtags",
  "scenes": [
    {{
      "narration": "Exact spoken words for this scene (no bracket tags or emojis)",
      "caption_highlight": "3-5 WORD SCREEN BANNER",
      "visual_prompt": "Cinematic vertical 9:16 video description, dramatic studio lighting, ultra detailed, photorealistic",
      "pexels_query": "2-3 word stock video search query"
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
                        'caption': (data.get('caption') or f"{topic_clean}\n\n#AI #TechReels #LevelUp #Automation").strip(),
                        'scenes': scenes[:8],
                        'generator': model_name,
                    }
            except Exception as exc:
                logger.info('Gemini storyboard failed on %s: %s', model_name, exc)

    # Deterministic 7-scene ~60-second structured storyboard fallback (~150 spoken words)
    scenes = [
        {
            'narration': f"Most people are still sleeping on {topic_clean}, and it is costing them hours every single week.",
            'caption_highlight': 'STOP WASTING HOURS',
            'visual_prompt': f'Futuristic cinematic dark studio desk with glowing holographic analytics around {topic_clean}, moody neon lighting, 9:16 vertical',
            'pexels_query': 'person working laptop dark',
        },
        {
            'narration': f"Here is what actually changed recently with {topic_clean}, and why smart creators are shifting their entire workflow right now.",
            'caption_highlight': 'WHAT CHANGED NOW',
            'visual_prompt': f'Close up cinematic shot of sleek smartphone and futuristic interface visualizing {topic_clean}, crisp depth of field',
            'pexels_query': 'technology interface screen',
        },
        {
            'narration': "First, instead of doing repetitive tasks manually step by step, automation pipelines connect your research, scripting, and publishing together automatically.",
            'caption_highlight': 'STEP 1: AUTOMATE INPUTS',
            'visual_prompt': 'Glowing digital nodes connecting in a dark futuristic AI neural network, blue and emerald accents, vertical cinema look',
            'pexels_query': 'digital network abstract',
        },
        {
            'narration': "Second, the biggest mistake people make is focusing on volume over retention. A tight three second hook plus clear visuals beats ten rushed posts.",
            'caption_highlight': 'STEP 2: WIN FIRST 3 SECONDS',
            'visual_prompt': 'Creator filming vertical video in sleek dark studio setup with soft rim lighting and camera lens',
            'pexels_query': 'creator filming camera studio',
        },
        {
            'narration': "Third, always track how each Reel performs against your own rolling average, not random viral vanity numbers across the internet.",
            'caption_highlight': 'STEP 3: TRACK YOUR BASELINE',
            'visual_prompt': 'Clean glowing growth chart rising upward on dark glass display, modern fintech style',
            'pexels_query': 'analytics chart growth',
        },
        {
            'narration': "When you combine real insights with consistent daily systems, your reach compounds week after week without burning out on editing.",
            'caption_highlight': 'COMPOUND YOUR REACH',
            'visual_prompt': 'Modern entrepreneur smiling watching sleek dashboard metrics rise in modern city office at sunset',
            'pexels_query': 'modern office entrepreneur',
        },
        {
            'narration': "Save this Reel so you can test this system this week, and share it with someone building online right now.",
            'caption_highlight': 'SAVE & BUILD THIS',
            'visual_prompt': 'Minimal cinematic dark backdrop with glowing save bookmark emblem and subtle light rays',
            'pexels_query': 'smartphone social media scroll',
        },
    ]
    return {
        'title': topic_clean[:180],
        'caption': f"{topic_clean}\n\nSave this 60-second breakdown for your next sprint and share it with someone building right now.\n\n#LevelUp #AI #Automation #TechReels #CreatorWorkflow",
        'scenes': scenes,
        'generator': 'structured_storyboard',
    }


async def _edge_tts_synthesize_scene(text: str, voice: str, out_mp3: str) -> list[dict]:
    import edge_tts
    comm = edge_tts.Communicate(text, voice=voice)
    words = []
    with open(out_mp3, 'wb') as f:
        async for chunk in comm.stream():
            if chunk['type'] == 'audio':
                f.write(chunk['data'])
            elif chunk['type'] == 'WordBoundary':
                # edge-tts ticks are in 100-nanosecond units (1e-7s)
                start_s = float(chunk.get('offset', 0)) / 10_000_000.0
                dur_s = float(chunk.get('duration', 0)) / 10_000_000.0
                wtext = (chunk.get('text') or '').strip()
                if wtext:
                    words.append({'word': wtext, 'start': start_s, 'end': start_s + max(0.08, dur_s)})
    return words


def synthesize_scene_audio(text: str, voice: str, out_mp3: str, ffmpeg_exe: str) -> tuple[float, list[dict]]:
    """Generate neural TTS audio for a single scene and return (duration_sec, phrase_cues)."""
    words = []
    try:
        words = asyncio.run(_edge_tts_synthesize_scene(text, voice, out_mp3))
    except Exception as exc:
        logger.warning('edge-tts failed, falling back to estimated silent audio: %s', exc)

    if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 256:
        dur = _probe_duration(ffmpeg_exe, out_mp3)
        if dur <= 0.2:
            dur = max(4.0, len(text.split()) / 2.4)
    else:
        dur = max(5.0, len(text.split()) / 2.4)
        subprocess.run(
            [
                ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error',
                '-f', 'lavfi', '-t', f'{dur:.2f}', '-i', 'anullsrc=r=44100:cl=stereo',
                '-c:a', 'libmp3lame', '-b:a', '128k', out_mp3,
            ],
            capture_output=True,
            timeout=30,
        )

    # Group words into punchy 3-4 word caption phrases
    phrases = []
    if words:
        chunk_size = 3
        for idx in range(0, len(words), chunk_size):
            slice_w = words[idx:idx + chunk_size]
            phrases.append({
                'text': ' '.join(w['word'] for w in slice_w),
                'start': round(slice_w[0]['start'], 2),
                'end': round(max(slice_w[-1]['end'], slice_w[0]['start'] + 0.45), 2),
            })
    else:
        # Uniform split fallback if no WordBoundary metadata returned
        toks = text.split()
        step = max(1, len(toks) // 3)
        groups = [' '.join(toks[i:i + step]) for i in range(0, len(toks), step)]
        per = dur / max(1, len(groups))
        for i, g in enumerate(groups):
            phrases.append({'text': g, 'start': round(i * per, 2), 'end': round((i + 1) * per, 2)})

    return dur, phrases


def _fetch_hf_video_or_image(prompt: str, hf_token: str, tmpdir: str, idx: int) -> tuple[str | None, str | None]:
    """
    Try Hugging Face text_to_video (`Wan-AI/Wan2.2-TI2V-5B`, `Lightricks/LTX-Video`),
    falling back to Hugging Face text_to_image (`black-forest-labs/FLUX.1-schnell`).
    Returns (video_path, image_path).
    """
    if not hf_token:
        return None, None
    from huggingface_hub import InferenceClient

    client = InferenceClient(provider='auto', api_key=hf_token)
    for model_id in ('Wan-AI/Wan2.2-TI2V-5B', 'Lightricks/LTX-Video', 'Wan-AI/Wan2.1-T2V-14B'):
        try:
            vbytes = client.text_to_video(prompt=prompt, model=model_id)
            if vbytes and len(vbytes) > 5000:
                vp = os.path.join(tmpdir, f'hf_vid_{idx}.mp4')
                with open(vp, 'wb') as f:
                    f.write(vbytes)
                return vp, None
        except Exception as exc:
            logger.info('HF text_to_video (%s) skipped: %s', model_id, exc)

    for img_model in ('black-forest-labs/FLUX.1-schnell', 'stabilityai/stable-diffusion-xl-base-1.0'):
        try:
            pil_img = client.text_to_image(prompt=prompt, model=img_model)
            if pil_img is not None:
                ip = os.path.join(tmpdir, f'hf_img_{idx}.jpg')
                pil_img.convert('RGB').save(ip, 'JPEG', quality=92)
                return None, ip
        except Exception as exc:
            logger.info('HF text_to_image (%s) skipped: %s', img_model, exc)

    return None, None


def _fetch_pexels_vertical_video(query: str, pexels_key: str, tmpdir: str, idx: int) -> str | None:
    if not pexels_key:
        return None
    try:
        resp = requests.get(
            'https://api.pexels.com/videos/search',
            headers={'Authorization': pexels_key},
            params={'query': query or 'technology abstract', 'orientation': 'portrait', 'per_page': 4},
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


def _render_fallback_scene_image(scene: dict, out_jpg: str, idx: int, org_name: str = '') -> str:
    """Try Pollinations AI art first; always falls back to a crisp editorial dark gradient image."""
    bg_bytes = None
    try:
        bg_bytes = img_sources.ai_background(scene.get('visual_prompt') or scene.get('narration', ''), 1080, 1920)
    except Exception:
        bg_bytes = None

    if bg_bytes:
        try:
            with Image.open(io.BytesIO(bg_bytes)) as im:
                rgb = im.convert('RGB').resize((1080, 1920), Image.Resampling.LANCZOS)
                # Subtle dark readability scrim top & bottom
                overlay = Image.new('RGBA', (1080, 1920), (8, 12, 24, 95))
                composed = Image.alpha_composite(rgb.convert('RGBA'), overlay).convert('RGB')
                composed.save(out_jpg, 'JPEG', quality=92)
                return out_jpg
        except Exception:
            pass

    # Stylish high-contrast dark gradient editorial canvas
    palettes = [
        ((15, 23, 42), (30, 58, 138)),
        ((24, 24, 27), (126, 34, 206)),
        ((6, 78, 59), (15, 23, 42)),
        ((88, 28, 135), (15, 23, 42)),
    ]
    c1, c2 = palettes[idx % len(palettes)]
    img = Image.new('RGB', (1080, 1920), c1)
    draw = ImageDraw.Draw(img)
    for y in range(0, 1920, 8):
        t = y / 1920.0
        col = tuple(int(c1[k] * (1 - t) + c2[k] * t) for k in range(3))
        draw.rectangle([0, y, 1080, y + 8], fill=col)

    font_big = _load_font('Poppins-Bold.ttf', 56)
    banner = (scene.get('caption_highlight') or f'SCENE {idx + 1}').upper()
    bbox = draw.textbbox((0, 0), banner, font=font_big)
    tw = bbox[2] - bbox[0]
    x = max(80, (1080 - tw) // 2)
    draw.text((x, 520), banner, font=font_big, fill=(255, 214, 10))
    if org_name:
        font_sm = _load_font('Outfit-Bold.ttf', 34)
        draw.text((90, 180), org_name.upper()[:28], font=font_sm, fill=(203, 213, 225))
    img.save(out_jpg, 'JPEG', quality=92)
    return out_jpg


def _render_caption_png(text: str, out_png: str) -> str:
    """Render bold Instagram-safe Reels subtitle pill PNG (transparent 1080x260 overlay)."""
    img = Image.new('RGBA', (1080, 260), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _load_font('Poppins-Bold.ttf', 54)
    words = (text or '').upper().strip().split()
    lines = []
    if len(words) <= 3:
        lines = [' '.join(words)]
    else:
        mid = len(words) // 2
        lines = [' '.join(words[:mid]), ' '.join(words[mid:])]

    y = 40 if len(lines) == 2 else 85
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        x = max(70, (1080 - tw) // 2)
        pad_x, pad_y = 26, 14
        draw.rounded_rectangle(
            [x - pad_x, y - pad_y, x + tw + pad_x, y + th + pad_y],
            radius=22,
            fill=(10, 14, 24, 215),
            outline=(250, 204, 21, 220),
            width=3,
        )
        # Draw subtle shadow + crisp white/yellow caption
        draw.text((x + 2, y + 2), line, font=font, fill=(0, 0, 0, 220))
        draw.text((x, y), line, font=font, fill=(255, 255, 255, 255))
        y += th + 34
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
    """
    Build a 1080x1920 @ 30fps MP4 clip for one scene, using:
      HF text-to-video / Pexels HD vertical video / HF FLUX + Ken Burns motion / Pollinations + Ken Burns,
    and burn timed Reels-safe captions via Pillow RGBA PNG overlays!
    Returns (clip_mp4_path, visual_source_used).
    """
    vid_src = None
    img_src = None
    used = 'ken_burns_ai'

    if provider in ('huggingface', 'auto') and hf_token:
        vid_src, img_src = _fetch_hf_video_or_image(scene.get('visual_prompt') or scene.get('narration', ''), hf_token, tmpdir, scene_idx)
        if vid_src:
            used = 'huggingface_video'
        elif img_src:
            used = 'huggingface_flux'

    if not vid_src and not img_src and provider in ('pexels', 'auto') and pexels_key:
        vid_src = _fetch_pexels_vertical_video(scene.get('pexels_query') or 'technology', pexels_key, tmpdir, scene_idx)
        if vid_src:
            used = 'pexels_video'

    if not vid_src and not img_src:
        img_src = _render_fallback_scene_image(scene, os.path.join(tmpdir, f'scene_{scene_idx}.jpg'), scene_idx, org_name=org_name)

    # Render caption PNGs
    cap_pngs = []
    for p_idx, phr in enumerate(phrases):
        if phr.get('text'):
            png = _render_caption_png(phr['text'], os.path.join(tmpdir, f'cap_{scene_idx}_{p_idx}.png'))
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
        # Smooth Ken Burns zoompan alternating zoom-in & slight zoom-out
        z_expr = "min(zoom+0.0012,1.15)" if scene_idx % 2 == 0 else "if(eq(on,1),1.15,max(1.0,zoom-0.0010))"
        base_filter = (
            f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
            f"zoompan=z='{z_expr}':d={total_frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps={fps},"
            f"setsar=1,format=yuv420p[v0]"
        )

    cmd += ['-i', audio_mp3]
    for png, _, _ in cap_pngs:
        cmd += ['-loop', '1', '-t', f'{duration:.2f}', '-i', png]

    filter_parts = [base_filter]
    last_label = '[v0]'
    for idx, (_, st, en) in enumerate(cap_pngs):
        in_idx = idx + 2
        next_label = f'[v{idx + 1}]'
        # Place caption neatly in IG safe zone (y = 1280 / 1920)
        filter_parts.append(
            f"{last_label}[{in_idx}:v]overlay=0:1280:enable='between(t,{st:.2f},{en:.2f})':shortest=1{next_label}"
        )
        last_label = next_label

    cmd += [
        '-filter_complex', ';'.join(filter_parts),
        '-map', last_label, '-map', '1:a',
        '-t', f'{duration:.2f}',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21',
        '-c:a', 'aac', '-b:a', '128k', '-ar', '44100', '-ac', '2',
        out_clip,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    if proc.returncode != 0 or not os.path.exists(out_clip):
        raise RuntimeError(f'Scene {scene_idx} FFmpeg error: {(proc.stderr or "")[-300:]}')
    return out_clip, used


def generate_60s_reel_job(job) -> MediaAsset:
    """Execute full 60-second Reel generation for `VideoRenderJob` and persist to S3 + MediaAsset."""
    ffmpeg_exe = resolve_ffmpeg_binary()
    if not ffmpeg_exe:
        raise RuntimeError('FFmpeg binary is not available on this server.')

    org = job.organization
    hf_token = org.get_hf_token()
    pexels_key = org.get_pexels_api_key()

    # Step 1: Storyboard
    job.status = 'scripting'
    job.progress_pct = 15
    job.step_label = 'Writing 60s 7-scene storyboard with Gemini...'
    job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

    custom_script = job.pipeline_item.body_script if job.pipeline_item_id else ''
    board = plan_60s_reel_storyboard(
        org,
        job.topic_prompt,
        target_seconds=job.target_seconds or 60,
        custom_script=custom_script,
    )
    scenes = board['scenes']
    job.storyboard = board
    job.save(update_fields=['storyboard', 'updated_at'])

    with tempfile.TemporaryDirectory(prefix='pro_reel_60s_') as tmpdir:
        # Step 2: Voiceover per scene
        job.status = 'voicing'
        job.progress_pct = 35
        job.step_label = f'Recording voiceover ({job.voice}) & syncing captions...'
        job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

        scene_audio = []
        for idx, sc in enumerate(scenes):
            amp3 = os.path.join(tmpdir, f'voice_{idx}.mp3')
            dur, phrases = synthesize_scene_audio(sc['narration'], job.voice, amp3, ffmpeg_exe)
            scene_audio.append((dur, phrases, amp3))

        # Step 3: Render each scene clip in parallel (max 3 workers to protect server RAM)
        job.status = 'rendering_scenes'
        job.progress_pct = 60
        job.step_label = f'Rendering {len(scenes)} vertical 1080x1920 motion scenes...'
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

        # Step 4: Concatenate + Loudness Normalize + Faststart
        job.status = 'assembling'
        job.progress_pct = 88
        job.step_label = 'Stitching 60s Reel & normalizing audio (-14 LUFS)...'
        job.save(update_fields=['status', 'progress_pct', 'step_label', 'updated_at'])

        concat_txt = os.path.join(tmpdir, 'concat.txt')
        with open(concat_txt, 'w', encoding='utf-8') as cf:
            for cp in clips:
                cf.write(f"file '{cp}'\n")

        final_mp4 = os.path.join(tmpdir, 'final_60s_reel.mp4')
        proc = subprocess.run(
            [
                ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error',
                '-f', 'concat', '-safe', '0', '-i', concat_txt,
                '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11',
                '-c:v', 'copy', '-c:a', 'aac', '-b:a', '128k',
                '-movflags', '+faststart',
                final_mp4,
            ],
            capture_output=True,
            text=True,
            timeout=240,
        )
        if proc.returncode != 0 or not os.path.exists(final_mp4):
            raise RuntimeError(f'Final concat failed: {(proc.stderr or "")[-300:]}')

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
    slug = re.sub(r'[^A-Za-z0-9_-]+', '_', (board['title'] or 'pro_reel')[:36]).strip('_') or 'pro_reel'
    asset = MediaAsset.objects.create(
        organization=org,
        uploaded_by=job.created_by,
        file=saved_rel,
        thumbnail=thumb_rel,
        filename=f'{slug}_60s_reel.mp4',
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
        tags=['#AIReel', '#60sReel', *[f'#{p}' for p in providers_used]],
    )

    board['providers_used'] = providers_used
    job.storyboard = board
    job.output_media = asset
    job.status = 'completed'
    job.progress_pct = 100
    job.step_label = f'Ready ({vmeta.get("duration") or "60s"}, providers: {", ".join(providers_used)})'
    job.save(update_fields=['storyboard', 'output_media', 'status', 'progress_pct', 'step_label', 'updated_at'])

    if job.pipeline_item_id:
        pitem = job.pipeline_item
        pitem.edited_media = asset
        if not pitem.caption:
            pitem.caption = board.get('caption') or ''
        pitem.status = 'edited'
        pitem.save(update_fields=['edited_media', 'caption', 'status', 'updated_at'])

    return asset
