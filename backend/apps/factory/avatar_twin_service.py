"""
AI Creator Twin Service (Camera Face Capture + Voice Cloning + Lip-Sync Realistic Talking Avatar):
  1. Extract upright face portrait + clean speech sample WAV from a recorded webcam video or uploaded clip.
  2. Optionally clone voice via ElevenLabs Instant Voice Cloning (when plan supports IVC; never upgrades/bills)
     OR keep audio sample for $0 Zero-Shot Voice Cloning (F5-TTS / Chatterbox via Hugging Face Spaces).
  3. Generate realistic lip-synced talking-head video clips driving the creator's captured face with
     exact narration audio across HF ZeroGPU Spaces (`SadTalker` / `EchoMimic` / `Hallo2`) -> LivePortrait fallback.
"""
from __future__ import annotations

import logging
import os
import subprocess
import tempfile
import uuid

from PIL import Image, ImageFilter, ImageOps
import requests
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from apps.content.media_processing import resolve_ffmpeg_binary
from apps.content.models import MediaAsset

from .models import CreatorAvatar
from .provider_pool import (
    get_hf_candidates,
    get_provider_candidates,
    is_quota_or_auth_error,
    mark_credential_issue,
    record_credential_usage,
)
from .video_pipeline import _download_asset_to_tmp, _probe_duration, _probe_has_audio

logger = logging.getLogger(__name__)

# Open-source audio-driven talking-head Spaces on Hugging Face ($0 ZeroGPU)
TALKING_AVATAR_SPACES = (
    ('hf_sadtalker', 'https://vinthony-sadtalker.hf.space', '/predict', 'source_image', 'driven_audio', {'preprocess': 'crop', 'still_mode': True, 'enhancer': 'gfpgan'}),
    ('hf_echomimic', 'https://badtobest-echomimic.hf.space', '/predict', 'image', 'audio', {'pose_mode': 'normal', 'steps': 15}),
    ('hf_hallo2', 'https://fudan-generative-ai-hallo2.hf.space', '/predict', 'source_image', 'driving_audio', {'pose_weight': 1.0, 'face_weight': 1.0, 'lip_weight': 1.2}),
)

ZERO_SHOT_VOICE_SPACES = (
    ('hf_f5_tts', 'https://swivid-f5-tts.hf.space', '/basic_tts'),
)


def _best_portrait_crop(im_up: Image.Image) -> Image.Image:
    from .reel_generator import _detect_portrait_focus
    iw, ih = im_up.size
    if iw > ih * 1.15:
        bg = ImageOps.fit(im_up, (1080, 1920), method=Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=28))
        fg_w = 1000
        fg_h = max(320, int(round(ih * (fg_w / max(1, iw)))))
        fg = im_up.resize((fg_w, fg_h), Image.Resampling.LANCZOS)
        bg.paste(fg, ((1080 - fg_w) // 2, max(260, (1620 - fg_h) // 2)))
        return bg
    focus = _detect_portrait_focus(im_up)
    return ImageOps.fit(im_up, (1080, 1920), method=Image.Resampling.LANCZOS, centering=focus)


def _score_skin_frame(img_path: str) -> float:
    try:
        with Image.open(img_path) as im:
            small = ImageOps.exif_transpose(im).convert('YCbCr')
            small.thumbnail((96, 96))
            px = small.load()
            w, h = small.size
            cnt = 0
            for y in range(h):
                for x in range(w):
                    yy, cb, cr = px[x, y]
                    if yy > 50 and 77 <= cb <= 127 and 133 <= cr <= 173:
                        cnt += 1
            return cnt / max(1, w * h)
    except Exception:
        return 0.0


def build_creator_avatar_from_media(
    org,
    user,
    *,
    name: str,
    role_title: str = '',
    source_video: MediaAsset | None = None,
    face_image: MediaAsset | None = None,
    try_elevenlabs_clone: bool = True,
) -> CreatorAvatar:
    """
    Build a persistent Creator Digital Twin (`Harsha`) from a camera-recorded or uploaded
    video/photo: extracts an upright portrait `MediaAsset`, cleans a voice sample WAV,
    and registers an ElevenLabs Instant Voice Clone (if supported on account) or `$0` F5-TTS twin.
    """
    clean_name = (name or 'Creator').strip()[:120] or 'Creator'
    clean_role = (role_title or 'Founder & Creator').strip()[:120]
    ffmpeg_exe = resolve_ffmpeg_binary()

    extracted_face_asset = face_image
    voice_rel_path = ''
    el_voice_id = ''
    clone_engine = 'f5_tts_zero_shot'
    notes: list[str] = []

    with tempfile.TemporaryDirectory(prefix='creator_twin_') as tmpdir:
        wav_sample = os.path.join(tmpdir, 'voice_sample.wav')

        if source_video and ffmpeg_exe:
            try:
                vid_local = _download_asset_to_tmp(source_video, tmpdir, 'twin_cam')
                dur = max(2.0, _probe_duration(ffmpeg_exe, vid_local) or 8.0)

                # 1. Capture cleanest front-facing portrait frame from the camera video
                if not extracted_face_asset:
                    candidates = []
                    for i, ts in enumerate((min(1.0, dur * 0.2), dur * 0.45, dur * 0.7)):
                        fpath = os.path.join(tmpdir, f'frame_{i}.jpg')
                        proc = subprocess.run(
                            [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-ss', f'{ts:.2f}', '-i', vid_local, '-vframes', '1', '-q:v', '2', fpath],
                            capture_output=True, timeout=25,
                        )
                        if proc.returncode == 0 and os.path.exists(fpath) and os.path.getsize(fpath) > 2000:
                            candidates.append((_score_skin_frame(fpath), fpath))
                    if candidates:
                        candidates.sort(key=lambda x: x[0], reverse=True)
                        best_frame = candidates[0][1]
                        out_face = os.path.join(tmpdir, 'face_portrait.jpg')
                        with Image.open(best_frame) as im0:
                            im_up = ImageOps.exif_transpose(im0).convert('RGB')
                            _best_portrait_crop(im_up).save(out_face, 'JPEG', quality=93)
                        with open(out_face, 'rb') as fp:
                            face_bytes = fp.read()
                        fkey = uuid.uuid4().hex
                        frel = default_storage.save(f'content_library/twin_faces/{fkey}.jpg', ContentFile(face_bytes))
                        extracted_face_asset = MediaAsset.objects.create(
                            organization=org,
                            uploaded_by=user,
                            file=frel,
                            thumbnail=frel,
                            filename=f"{clean_name.lower().replace(' ', '_')}_twin_face.jpg",
                            file_type='image',
                            mime_type='image/jpeg',
                            file_size=len(face_bytes),
                            dimensions='1080x1920',
                            width=1080,
                            height=1920,
                            source='creator_twin',
                            is_raw=False,
                            tags=['#CreatorTwin', '#FaceAvatar', f'#{clean_name.replace(" ", "")}'],
                        )
                        notes.append('Face captured')

                # 2. Extract denoised speech clip for voice cloning
                if _probe_has_audio(ffmpeg_exe, vid_local):
                    aproc = subprocess.run(
                        [
                            ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error',
                            '-i', vid_local, '-t', '28', '-vn',
                            '-af', 'highpass=f=80,lowpass=f=12000,loudnorm=I=-14:TP=-1.5:LRA=11',
                            '-ar', '22050', '-ac', '1', wav_sample,
                        ],
                        capture_output=True, timeout=35,
                    )
                    if aproc.returncode == 0 and os.path.exists(wav_sample) and os.path.getsize(wav_sample) > 4096:
                        with open(wav_sample, 'rb') as wf:
                            wav_bytes = wf.read()
                        vkey = uuid.uuid4().hex
                        voice_rel_path = default_storage.save(f'content_library/twin_voices/{vkey}.wav', ContentFile(wav_bytes))
                        notes.append('Voice sample extracted')
            except Exception as exc:
                logger.info('Creator Twin media extraction skipped cleanly: %s', exc)
                notes.append('Ready with photo reference')

        # 3. Try ElevenLabs Instant Voice Cloning (non-destructive: skips safely on Free tier)
        if try_elevenlabs_clone and os.path.exists(wav_sample) and os.path.getsize(wav_sample) > 4096:
            cands = get_provider_candidates(org, 'elevenlabs')
            for cred_id, el_key, _ in cands:
                try:
                    with open(wav_sample, 'rb') as fp:
                        r = requests.post(
                            'https://api.elevenlabs.io/v1/voices/add',
                            headers={'xi-api-key': el_key},
                            data={
                                'name': f'{clean_name} Twin',
                                'description': f'SocialSync Creator Digital Twin ({clean_role})',
                            },
                            files={'files': ('voice_sample.wav', fp, 'audio/wav')},
                            timeout=30,
                        )
                    if r.status_code in (200, 201):
                        el_voice_id = str((r.json() or {}).get('voice_id') or '').strip()
                        if el_voice_id:
                            clone_engine = 'elevenlabs_clone'
                            notes.append('ElevenLabs Voice Cloned')
                            record_credential_usage(cred_id, units=50)
                            break
                    elif r.status_code in (401, 402, 403):
                        notes.append('ElevenLabs Free plan (no IVC) — using $0 F5-TTS Zero-Shot + Studio voices')
                        break
                except Exception as exc:
                    logger.info('ElevenLabs voice clone check skipped cleanly: %s', exc)

    if not notes:
        notes.append('Digital Twin Ready')

    return CreatorAvatar.objects.create(
        organization=org,
        created_by=user,
        name=clean_name,
        role_title=clean_role,
        source_video=source_video,
        face_image=extracted_face_asset,
        voice_sample_path=voice_rel_path,
        elevenlabs_voice_id=el_voice_id,
        voice_clone_engine=clone_engine,
        status_note=' · '.join(notes)[:250],
    )


def synthesize_twin_voice(org, avatar: CreatorAvatar | None, text: str, out_mp3: str, ffmpeg_exe: str) -> tuple[list[dict] | None, str]:
    """
    Speak `text` using the Twin's cloned voice (`elevenlabs_voice_id` -> HF F5-TTS Zero-Shot with
    `avatar.voice_sample_path`), returning `(word_timestamps_or_empty, engine_tag)`.
    """
    if not avatar or not text.strip():
        return None, ''

    # 1. ElevenLabs cloned voice ID (exact word timestamps)
    if avatar.elevenlabs_voice_id:
        from .reel_generator import _elevenlabs_tts_with_timestamps
        import base64
        cands = get_provider_candidates(org, 'elevenlabs') if org else []
        url = f'https://api.elevenlabs.io/v1/text-to-speech/{avatar.elevenlabs_voice_id}/with-timestamps'
        for cred_id, api_key, _ in cands:
            try:
                r = requests.post(
                    url,
                    headers={'xi-api-key': api_key, 'Content-Type': 'application/json'},
                    json={
                        'text': text,
                        'model_id': 'eleven_multilingual_v2',
                        'voice_settings': {'stability': 0.45, 'similarity_boost': 0.82, 'style': 0.30},
                    },
                    timeout=35,
                )
                if r.status_code == 200 and (r.json() or {}).get('audio_base64'):
                    data = r.json()
                    with open(out_mp3, 'wb') as f:
                        f.write(base64.b64decode(data['audio_base64']))
                    align = data.get('alignment') or {}
                    chars = align.get('characters') or []
                    starts = align.get('character_start_times_seconds') or []
                    ends = align.get('character_end_times_seconds') or []
                    words, cur_w, cur_st, cur_en = [], [], None, 0.0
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
                    if cred_id:
                        record_credential_usage(cred_id, units=len(text))
                    return words, f'elevenlabs_twin:{avatar.name}'
                should_fo, is_inv = is_quota_or_auth_error(r.status_code, r.text)
                if should_fo and cred_id:
                    mark_credential_issue(cred_id, f'ElevenLabs HTTP {r.status_code}', is_invalid=is_inv, cooldown_hours=12)
            except Exception as exc:
                logger.info('ElevenLabs Twin voice skipped cleanly: %s', exc)

    # 2. Free $0 Zero-Shot Voice Clone via Hugging Face F5-TTS Space using captured voice_sample_path
    # Never call default_storage.exists() outside try: (S3 HeadObject returns 403 if ListBucket is restricted)
    if avatar.voice_sample_path:
        from .reel_generator import _gradio_call_with_failover, _gradio_headers
        hf_cands = get_hf_candidates(org) if org else []
        try:
            with tempfile.TemporaryDirectory(prefix='f5_ref_') as tdir:
                ref_wav = os.path.join(tdir, 'ref.wav')
                with default_storage.open(avatar.voice_sample_path, 'rb') as src, open(ref_wav, 'wb') as dst:
                    dst.write(src.read())
                if not os.path.exists(ref_wav) or os.path.getsize(ref_wav) < 1024:
                    raise FileNotFoundError('Empty voice sample')
                for eng_tag, host, endpoint in ZERO_SHOT_VOICE_SPACES:
                    media_url, used_tok, _ = _gradio_call_with_failover(
                        host,
                        endpoint,
                        {
                            'ref_text_input': '',
                            'gen_text_input': text[:420],
                            'remove_silence': True,
                            'cross_fade_duration_slider': 0.15,
                            'speed_slider': 1.02,
                        },
                        upload_image_path=ref_wav,
                        upload_param_name='ref_audio_input',
                        hf_candidates=hf_cands,
                        timeout_sec=35,
                        gpu_cost_sec=4,
                    )
                    if media_url:
                        ar = requests.get(media_url, headers=_gradio_headers(used_tok, media_url), timeout=20)
                        if ar.status_code == 200 and len(ar.content) > 2048:
                            raw_f5 = os.path.join(tdir, 'out.wav')
                            with open(raw_f5, 'wb') as f:
                                f.write(ar.content)
                            proc = subprocess.run(
                                [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-i', raw_f5, '-c:a', 'libmp3lame', '-b:a', '128k', out_mp3],
                                capture_output=True, timeout=25,
                            )
                            if proc.returncode == 0 and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 256:
                                return [], f'{eng_tag}_twin'
        except Exception as exc:
            logger.info('F5-TTS zero-shot clone skipped cleanly: %s', exc)

    return None, ''


def _gradio_upload_file(host: str, file_path: str, *, hf_token: str = '') -> dict | None:
    """Upload a local image/audio file cleanly to a Gradio Space `/gradio_api/upload` endpoint."""
    from .reel_generator import _gradio_headers
    if not file_path or not os.path.exists(file_path):
        return None
    low = file_path.lower()
    mime = 'audio/mpeg' if low.endswith('.mp3') else ('audio/wav' if low.endswith('.wav') else 'image/jpeg')
    with open(file_path, 'rb') as fp:
        up = requests.post(
            f'{host}/gradio_api/upload',
            headers=_gradio_headers(hf_token, host),
            files={'files': (os.path.basename(file_path), fp.read(), mime)},
            timeout=20,
        )
    if up.status_code != 200:
        return None
    paths = up.json() or []
    if not paths:
        return None
    return {'path': paths[0], 'meta': {'_type': 'gradio.FileData'}}


def generate_lipsync_talking_avatar_video(
    org,
    face_img_path: str,
    audio_mp3: str,
    out_mp4: str,
    *,
    hf_candidates: list | None = None,
    scene_idx: int = 0,
) -> tuple[str | None, str]:
    """
    Drive a captured creator face photo (`face_img_path`) with spoken scene audio (`audio_mp3`)
    to generate a realistic talking-head lip-sync video clip across $0 Hugging Face Spaces
    (`SadTalker` -> `EchoMimic` -> `Hallo2`), falling back cleanly if GPU quota rests.
    """
    if not face_img_path or not os.path.exists(face_img_path) or not audio_mp3 or not os.path.exists(audio_mp3):
        return None, ''
    from .reel_generator import _extract_gradio_media_url, _gradio_headers

    cands = hf_candidates if hf_candidates is not None else (get_hf_candidates(org) if org else [])
    ordered = list(cands) + [(None, '', 'anonymous')]

    for eng_name, host, endpoint, img_key, aud_key, extra in TALKING_AVATAR_SPACES:
        for cred_id, tok, _ in ordered:
            try:
                img_file = _gradio_upload_file(host, face_img_path, hf_token=tok)
                aud_file = _gradio_upload_file(host, audio_mp3, hf_token=tok)
                if not img_file or not aud_file:
                    continue
                payload = {'data': None}
                # Gradio 4 `/call/<fn>` or `/api/predict` named args lookup
                info_r = requests.get(f'{host}/gradio_api/info', headers=_gradio_headers(tok, host), timeout=10)
                if info_r.status_code != 200:
                    info_r = requests.get(f'{host}/info', headers=_gradio_headers(tok, host), timeout=10)
                named_endpoints = (info_r.json() or {}).get('named_endpoints') or {} if info_r.status_code == 200 else {}
                ep_spec = named_endpoints.get(endpoint) or {}
                params = ep_spec.get('parameters') or []
                if not params:
                    continue
                overrides = {img_key: img_file, aud_key: aud_file, **extra}
                data_vec = []
                for p in params:
                    pname = p.get('parameter_name') or p.get('label') or ''
                    if pname in overrides:
                        data_vec.append(overrides[pname])
                    elif p.get('parameter_has_default'):
                        data_vec.append(p.get('parameter_default'))
                    else:
                        data_vec.append(None)

                sub = requests.post(
                    f'{host}/gradio_api/call{endpoint}',
                    headers={**_gradio_headers(tok, host), 'Content-Type': 'application/json'},
                    json={'data': data_vec},
                    timeout=18,
                )
                if sub.status_code in (401, 402, 429):
                    should_fo, is_inv = is_quota_or_auth_error(sub.status_code, sub.text)
                    if cred_id and should_fo:
                        mark_credential_issue(cred_id, sub.text[:180], is_invalid=is_inv)
                    continue
                event_id = (sub.json() or {}).get('event_id') if sub.status_code == 200 else None
                if not event_id:
                    continue
                stream_r = requests.get(
                    f'{host}/gradio_api/call{endpoint}/{event_id}',
                    headers=_gradio_headers(tok, host),
                    timeout=65,
                )
                if stream_r.status_code != 200:
                    continue
                # Extract `.mp4` media URL cleanly from SSE payload
                import json, re
                m = re.findall(r'https?://[^\s"\'<>]+?\.mp4', stream_r.text)
                if not m:
                    for line in stream_r.text.splitlines():
                        if '"url"' in line:
                            try:
                                parsed = json.loads(line.replace('data:', '').strip())
                                if isinstance(parsed, list):
                                    for item in parsed:
                                        if isinstance(item, dict) and item.get('url'):
                                            m.append(item['url'])
                            except Exception:
                                pass
                if m:
                    vr = requests.get(m[0], headers=_gradio_headers(tok, m[0]), timeout=35)
                    if vr.status_code == 200 and len(vr.content) > 20_000 and b'ftyp' in vr.content[:64]:
                        with open(out_mp4, 'wb') as out:
                            out.write(vr.content)
                        if cred_id:
                            record_credential_usage(cred_id, gpu_sec=18)
                        return out_mp4, eng_name
            except Exception as exc:
                logger.info('Talking Avatar Space (%s) skipped cleanly: %s', eng_name, exc)

    return None, ''
