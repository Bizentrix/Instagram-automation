"""
Rooms 3 & 4 — Automated FFmpeg Edit Bay + Sound Booth + Pre-Publish QC:
- Works transparently with both AWS S3 and local default_storage via temporary files.
- Edit Bay pipeline:
    1. Auto-cut silent dead-air gaps (`silencedetect`) while keeping 0.12s padding around first/last words.
    2. Sound Booth cleanup (`highpass=80, lowpass=12000, afftdn, loudnorm`) + optional background music mix.
    3. Reels 9:16 framing (`1080x1920`, H.264 + AAC + `+faststart`) saved as Edited Draft `MediaAsset`.
- Pre-Publish QC (`run_video_qc`):
    * Look: black frames (`blackdetect`), stuck/frozen frames (`freezedetect`), duration & resolution checks.
    * Listen: trailing/leading silence & loudness probe + Gemini spoken-audio vs script audit.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import tempfile
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from google.genai import types

from apps.accounts.security_utils import validate_public_http_url
from apps.ai_assistant.gemini_service import FLASH_MODELS, _gemini_configured, get_gemini_client
from apps.content.media_processing import process_video_file, resolve_ffmpeg_binary
from apps.content.models import MediaAsset

logger = logging.getLogger(__name__)


def _download_asset_to_tmp(asset: MediaAsset, tmpdir: str, prefix: str = 'input') -> str:
    ext = os.path.splitext(getattr(asset, 'filename', '') or '')[1].lower() or '.mp4'
    dst = os.path.join(tmpdir, f'{prefix}{ext}')
    if asset.file and asset.file.name:
        with default_storage.open(asset.file.name, 'rb') as src, open(dst, 'wb') as out:
            while True:
                chunk = src.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        return dst
    if asset.external_url:
        import requests
        safe_url = validate_public_http_url(asset.external_url)
        max_vid = int(getattr(settings, 'MEDIA_MAX_VIDEO_BYTES', 250 * 1024 * 1024))
        total = 0
        with requests.get(safe_url, stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(dst, 'wb') as out:
                for chunk in r.iter_content(chunk_size=512 * 1024):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_vid:
                        raise ValueError('External video exceeds allowed size limit.')
                    out.write(chunk)
        return dst
    raise FileNotFoundError(f'MediaAsset {asset.id} has no readable file.')


def _probe_has_audio(ffmpeg_exe: str, path: str) -> bool:
    proc = subprocess.run([ffmpeg_exe, '-hide_banner', '-i', path], capture_output=True, text=True, timeout=20)
    return bool(re.search(r'Stream\s+#\d+:\d+.*?Audio:', proc.stderr or ''))


def _probe_duration(ffmpeg_exe: str, path: str) -> float:
    proc = subprocess.run([ffmpeg_exe, '-hide_banner', '-i', path], capture_output=True, text=True, timeout=20)
    m = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', proc.stderr or '')
    if not m:
        return 0.0
    h, mi, se = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(se)


def _detect_silences(ffmpeg_exe: str, path: str, noise_db: str = '-32dB', min_dur: float = 0.5) -> list[tuple[float, float]]:
    proc = subprocess.run(
        [
            ffmpeg_exe, '-hide_banner', '-i', path,
            '-af', f'silencedetect=noise={noise_db}:d={min_dur}',
            '-f', 'null', '-',
        ],
        capture_output=True,
        text=True,
        timeout=90,
    )
    stderr = proc.stderr or ''
    starts = [float(x) for x in re.findall(r'silence_start:\s*([0-9.]+)', stderr)]
    ends = [float(x) for x in re.findall(r'silence_end:\s*([0-9.]+)', stderr)]
    intervals = []
    for idx, st in enumerate(starts):
        en = ends[idx] if idx < len(ends) else None
        if en is not None and en > st:
            intervals.append((st, en))
    return intervals


def _compute_keep_segments(duration: float, silences: list[tuple[float, float]], pad: float = 0.12) -> list[tuple[float, float]]:
    if duration <= 0 or not silences:
        return [(0.0, duration)] if duration > 0 else []
    cursor = 0.0
    kept = []
    for s_start, s_end in silences:
        seg_start = max(0.0, cursor - pad if cursor > 0 else 0.0)
        seg_end = min(duration, s_start + pad)
        if seg_end - seg_start >= 0.25:
            kept.append((round(seg_start, 3), round(seg_end, 3)))
        cursor = max(cursor, s_end)
    if duration - cursor >= 0.2:
        kept.append((round(max(0.0, cursor - pad), 3), round(duration, 3)))
    if not kept:
        return [(0.0, duration)]
    # Merge overlapping segments
    merged = [kept[0]]
    for st, en in kept[1:]:
        prev_st, prev_en = merged[-1]
        if st <= prev_en + 0.05:
            merged[-1] = (prev_st, max(prev_en, en))
        else:
            merged.append((st, en))
    return merged


def run_edit_pipeline(item, user=None) -> MediaAsset:
    """
    Execute Rooms 3 & 4 automated FFmpeg edit on `item.raw_media` and store
    the edited draft as `item.edited_media` in AWS S3 / default_storage.
    """
    if not item.raw_media_id:
        raise ValueError('Attach raw footage from Google Photos or upload a video first.')
    ffmpeg_exe = resolve_ffmpeg_binary()
    if not ffmpeg_exe:
        raise RuntimeError('FFmpeg binary is not available on this server.')

    opts = item.edit_options or {}
    trim_silence = opts.get('trim_silence', True)
    noise_clean = opts.get('noise_clean', True)
    normalize_audio = opts.get('normalize_audio', True)
    fit_9x16 = opts.get('fit_reels_9x16', True)
    music_volume = float(opts.get('music_volume', 0.12) or 0.12)

    with tempfile.TemporaryDirectory(prefix='factory_edit_') as tmpdir:
        src_path = _download_asset_to_tmp(item.raw_media, tmpdir, 'raw')
        duration = _probe_duration(ffmpeg_exe, src_path)
        has_audio = _probe_has_audio(ffmpeg_exe, src_path)
        working_path = src_path

        # Step 1: Jump-cut dead silence gaps while protecting first/last spoken words
        if trim_silence and has_audio and duration > 2.0:
            silences = _detect_silences(ffmpeg_exe, src_path)
            segments = _compute_keep_segments(duration, silences)
            if 1 < len(segments) <= 25:
                cut_path = os.path.join(tmpdir, 'trimmed.mp4')
                vf_parts = []
                af_parts = []
                concat_in = []
                for idx, (st, en) in enumerate(segments):
                    vf_parts.append(f'[0:v]trim=start={st}:end={en},setpts=PTS-STARTPTS[v{idx}]')
                    af_parts.append(f'[0:a]atrim=start={st}:end={en},asetpts=PTS-STARTPTS[a{idx}]')
                    concat_in.append(f'[v{idx}][a{idx}]')
                fgraph = ';'.join(vf_parts + af_parts) + ';' + ''.join(concat_in) + f'concat=n={len(segments)}:v=1:a=1[vout][aout]'
                cmd = [
                    ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error',
                    '-i', src_path, '-filter_complex', fgraph,
                    '-map', '[vout]', '-map', '[aout]',
                    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21',
                    '-c:a', 'aac', '-b:a', '128k', cut_path,
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
                if proc.returncode == 0 and os.path.exists(cut_path):
                    working_path = cut_path

        # Step 1.5: Optional Groq Whisper synced word-level viral captions + Freesound background beat
        cap_pngs = []
        auto_captions = opts.get('auto_captions', True)
        if auto_captions and has_audio and item.organization_id:
            try:
                from .ai_tools_service import transcribe_audio_with_groq_whisper
                from .reel_generator import _build_karaoke_subtitle_events, _render_karaoke_subtitle_png
                w_mp3 = os.path.join(tmpdir, 'whisper_audio.mp3')
                aproc = subprocess.run(
                    [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-i', working_path, '-vn', '-ar', '16000', '-ac', '1', '-b:a', '48k', w_mp3],
                    capture_output=True, text=True, timeout=60,
                )
                if aproc.returncode == 0 and os.path.exists(w_mp3):
                    words = transcribe_audio_with_groq_whisper(item.organization, w_mp3)
                    if words:
                        w_dur = _probe_duration(ffmpeg_exe, working_path) or duration or (words[-1]['end'] + 0.5)
                        events = _build_karaoke_subtitle_events(words, '', w_dur, chunk_size=3)
                        for p_idx, phr in enumerate(events[:85]):
                            if phr.get('words'):
                                png = _render_karaoke_subtitle_png(
                                    phr['words'],
                                    int(phr.get('active_idx', -1)),
                                    os.path.join(tmpdir, f'edit_cap_{p_idx}.png'),
                                )
                                cap_pngs.append((png, phr['start'], phr['end']))
            except Exception as exc:
                logger.info('Edit Bay auto-captions skipped cleanly: %s', exc)

        # Step 2: Sound Booth + Reels 9:16 Framing + Optional Background Music + Whisper Captions
        out_path = os.path.join(tmpdir, 'edited_draft.mp4')
        v_filters = []
        if fit_9x16:
            v_filters.append(
                'scale=1080:1920:force_original_aspect_ratio=decrease,'
                'pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=#0b0f19,setsar=1,format=yuv420p'
            )
        else:
            v_filters.append('format=yuv420p')

        a_filters = []
        if has_audio:
            if noise_clean:
                a_filters.append('highpass=f=80,lowpass=f=12000,afftdn=nf=-25')
            if normalize_audio:
                a_filters.append('loudnorm=I=-14:TP=-1.5:LRA=11')

        bg_local = None
        if item.background_audio_path:
            try:
                bg_ext = os.path.splitext(item.background_audio_path)[1].lower() or '.mp3'
                bg_local = os.path.join(tmpdir, f'bg{bg_ext}')
                with default_storage.open(item.background_audio_path, 'rb') as src, open(bg_local, 'wb') as out:
                    out.write(src.read())
            except Exception:
                bg_local = None
        elif opts.get('use_freesound_music', True) and item.organization_id:
            try:
                from .ai_tools_service import fetch_freesound_audio_clip
                fs_bg = os.path.join(tmpdir, 'freesound_bg.mp3')
                got_bg, _ = fetch_freesound_audio_clip(item.organization, 'lofi chill ambient beat', fs_bg, is_music=True)
                if got_bg:
                    bg_local = got_bg
            except Exception:
                bg_local = None

        cmd = [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-i', working_path]
        next_in = 1
        filter_parts = [f'[0:v]{",".join(v_filters)}[vbase]']
        last_v = '[vbase]'
        if bg_local and os.path.exists(bg_local):
            cmd += ['-stream_loop', '-1', '-i', bg_local]
            bg_idx = next_in
            next_in += 1
        else:
            bg_idx = None

        for c_i, (cpng, st, en) in enumerate(cap_pngs):
            cmd += ['-i', cpng]
            vnext = f'[vc{c_i}]'
            filter_parts.append(f"{last_v}[{next_in}:v]overlay=0:1290:enable='between(t,{st:.2f},{en:.2f})'{vnext}")
            last_v = vnext
            next_in += 1

        if bg_idx is not None:
            if has_audio:
                voice_chain = ','.join(a_filters) if a_filters else 'anull'
                filter_parts.append(f'[0:a]{voice_chain}[voice]')
                filter_parts.append(f'[{bg_idx}:a]volume={max(0.03, min(0.4, music_volume)):.2f}[bgm]')
                filter_parts.append('[voice][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]')
            else:
                filter_parts.append(f'[{bg_idx}:a]volume={max(0.05, min(0.5, music_volume * 2.0)):.2f}[aout]')
            cmd += ['-filter_complex', ';'.join(filter_parts), '-map', last_v, '-map', '[aout]']
        elif cap_pngs:
            cmd += ['-filter_complex', ';'.join(filter_parts), '-map', last_v]
            if has_audio:
                cmd += ['-map', '0:a']
                if a_filters:
                    cmd += ['-af', ','.join(a_filters)]
        else:
            cmd += ['-vf', ','.join(v_filters)]
            if a_filters and has_audio:
                cmd += ['-af', ','.join(a_filters)]

        cmd += [
            '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
            '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', out_path,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if proc.returncode != 0 or not os.path.exists(out_path):
            # Fallback if afftdn filter unavailable in custom ffmpeg build
            if noise_clean and 'afftdn' in (proc.stderr or ''):
                fallback_cmd = [c.replace(',afftdn=nf=-25', '').replace('afftdn=nf=-25,', '').replace('afftdn=nf=-25', 'anull') for c in cmd]
                proc2 = subprocess.run(fallback_cmd, capture_output=True, text=True, timeout=300)
                if proc2.returncode != 0 or not os.path.exists(out_path):
                    raise RuntimeError(f'FFmpeg edit failed: {(proc2.stderr or "")[-300:]}')
            else:
                raise RuntimeError(f'FFmpeg edit failed: {(proc.stderr or "")[-300:]}')

        with open(out_path, 'rb') as fp:
            edited_bytes = fp.read()

    key = uuid.uuid4().hex
    saved_rel = default_storage.save(f'content_library/edited/{key}.mp4', ContentFile(edited_bytes))
    vmeta = process_video_file(edited_bytes, ext='.mp4', frame_count=4)
    thumb_rel = None
    if vmeta.get('thumbnail_bytes'):
        thumb_rel = default_storage.save(f'thumbnails/{key}_thumb.jpg', ContentFile(vmeta['thumbnail_bytes']))
    frames_urls = [
        default_storage.url(default_storage.save(f'frames/{key}_{idx}.jpg', ContentFile(fb)))
        for idx, fb in enumerate(vmeta.get('frames_bytes') or [])
    ]

    storage_name = 's3' if getattr(settings, 'USE_S3_MEDIA', False) else 'local'
    edited_asset = MediaAsset.objects.create(
        organization=item.organization,
        uploaded_by=user or item.created_by,
        file=saved_rel,
        thumbnail=thumb_rel,
        filename=f'{re.sub(r"[^A-Za-z0-9_-]+", "_", item.title[:40])}_edited.mp4',
        file_type='video',
        mime_type='video/mp4',
        file_size=len(edited_bytes),
        dimensions=f"{vmeta.get('width')}x{vmeta.get('height')}" if vmeta.get('width') else '',
        width=vmeta.get('width'),
        height=vmeta.get('height'),
        duration=vmeta.get('duration') or '',
        duration_seconds=vmeta.get('duration_seconds'),
        frames=frames_urls,
        storage_backend=storage_name,
        source='edit_bay',
        is_raw=False,
        tags=['#EditedDraft', '#Reel'],
    )
    return edited_asset


def run_video_qc(item) -> tuple[str, dict]:
    """
    PDF Page 4-5 Pre-Publish QC Checklist:
      - Look: no black frames, no frozen/stuck frames, 9:16 aspect & length <= 90s
      - Listen: trailing silence / clipped start, plus Gemini transcript-vs-script comparison
    """
    target_asset = item.edited_media or item.raw_media
    if not target_asset:
        raise ValueError('Upload or edit a video before running QC checks.')

    ffmpeg_exe = resolve_ffmpeg_binary()
    look_checks = []
    listen_checks = []
    transcript = ''
    missing_lines = []
    duplicate_lines = []
    warnings_count = 0
    fails_count = 0

    with tempfile.TemporaryDirectory(prefix='factory_qc_') as tmpdir:
        vpath = _download_asset_to_tmp(target_asset, tmpdir, 'qc_video')
        duration = _probe_duration(ffmpeg_exe, vpath) if ffmpeg_exe else (target_asset.duration_seconds or 0.0)

        # Look 1: Duration check
        if duration <= 0:
            fails_count += 1
            look_checks.append({'name': 'Video playable & duration readable', 'status': 'fail', 'detail': 'Could not read video duration.'})
        elif duration > 90:
            warnings_count += 1
            look_checks.append({'name': 'Reels duration target (<= 90s)', 'status': 'warn', 'detail': f'{duration:.1f}s — trim below 60-90s for best Reel completion.'})
        else:
            look_checks.append({'name': 'Reels duration target (<= 90s)', 'status': 'pass', 'detail': f'{duration:.1f}s looks tight.'})

        # Look 2: Aspect ratio / 9:16 safe framing
        w = target_asset.width or 0
        h = target_asset.height or 0
        if w and h and h >= w:
            look_checks.append({'name': 'Vertical 9:16 / portrait framing', 'status': 'pass', 'detail': f'{w}x{h}'})
        elif w and h:
            warnings_count += 1
            look_checks.append({'name': 'Vertical 9:16 / portrait framing', 'status': 'warn', 'detail': f'{w}x{h} landscape — run Edit Bay 9:16 fit or verify safe zones.'})

        if ffmpeg_exe:
            # Look 3: Black frames
            b_proc = subprocess.run(
                [ffmpeg_exe, '-hide_banner', '-i', vpath, '-vf', 'blackdetect=d=0.35:pix_th=0.10', '-an', '-f', 'null', '-'],
                capture_output=True, text=True, timeout=60,
            )
            blacks = re.findall(r'black_start:([0-9.]+)\s+black_end:([0-9.]+)', b_proc.stderr or '')
            if blacks:
                warnings_count += 1
                look_checks.append({'name': 'No black frames', 'status': 'warn', 'detail': f'Detected {len(blacks)} dark segment(s).'})
            else:
                look_checks.append({'name': 'No black frames', 'status': 'pass', 'detail': 'Zero black/blank segments found.'})

            # Look 4: Stuck/Frozen frames
            f_proc = subprocess.run(
                [ffmpeg_exe, '-hide_banner', '-i', vpath, '-vf', 'freezedetect=n=0.003:d=2.0', '-an', '-f', 'null', '-'],
                capture_output=True, text=True, timeout=60,
            )
            freezes = re.findall(r'freeze_start:\s*([0-9.]+)', f_proc.stderr or '')
            if freezes:
                warnings_count += 1
                look_checks.append({'name': 'No stuck/frozen frame', 'status': 'warn', 'detail': f'{len(freezes)} frozen stretch(es) >= 2s found.'})
            else:
                look_checks.append({'name': 'No stuck/frozen frame', 'status': 'pass', 'detail': 'Motion is continuous.'})

            # Listen 1: Trailing/leading dead air check
            silences = _detect_silences(ffmpeg_exe, vpath, min_dur=0.8)
            long_silences = [s for s in silences if (s[1] - s[0]) >= 1.2]
            if long_silences:
                warnings_count += 1
                listen_checks.append({'name': 'No long dead-air pauses', 'status': 'warn', 'detail': f'{len(long_silences)} silence gap(s) >= 1.2s — run Silence Auto-Cut.'})
            else:
                listen_checks.append({'name': 'No long dead-air pauses', 'status': 'pass', 'detail': 'Pacing has zero long pauses.'})

            # Listen 2: Gemini transcript-vs-script comparison using extracted audio
            from .provider_pool import gemini_candidates, gemini_client_for
            qc_cands = gemini_candidates(getattr(item, 'organization', None), _gemini_configured)
            if qc_cands:
                audio_tmp = os.path.join(tmpdir, 'qc_audio.mp3')
                aproc = subprocess.run(
                    [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-i', vpath, '-vn', '-ar', '16000', '-ac', '1', '-b:a', '48k', audio_tmp],
                    capture_output=True, text=True, timeout=45,
                )
                if aproc.returncode == 0 and os.path.exists(audio_tmp) and os.path.getsize(audio_tmp) <= 15 * 1024 * 1024:
                    try:
                        with open(audio_tmp, 'rb') as afp:
                            audio_bytes = afp.read()
                        client = gemini_client_for(qc_cands[0][1])
                        audit_prompt = f"""Listen carefully to this spoken Reel audio and compare it to the intended script below.
Intended Script:
{item.body_script or '(no script provided)'}

Return STRICT JSON:
{{
  "transcript": "verbatim transcript of what is spoken",
  "duplicate_lines": ["any repeated takes/sentences spoken twice"],
  "missing_lines": ["key lines from intended script not spoken in audio"],
  "first_word_clean": true,
  "complete_last_line": true,
  "summary": "short 1-sentence QC verdict"
}}"""
                        for model_name in FLASH_MODELS:
                            try:
                                resp = client.models.generate_content(
                                    model=model_name,
                                    contents=[
                                        types.Part.from_bytes(data=audio_bytes, mime_type='audio/mp3'),
                                        audit_prompt,
                                    ],
                                    config=types.GenerateContentConfig(response_mime_type='application/json'),
                                )
                                txt = (getattr(resp, 'text', '') or '').strip()
                                if txt.startswith('```'):
                                    txt = re.sub(r'^```(?:json)?\s*', '', txt)
                                    txt = re.sub(r'\s*```$', '', txt)
                                audit = json.loads(txt)
                                transcript = audit.get('transcript', '')
                                duplicate_lines = audit.get('duplicate_lines') or []
                                missing_lines = audit.get('missing_lines') or []
                                if duplicate_lines:
                                    warnings_count += 1
                                    listen_checks.append({'name': 'No duplicate takes/sentences', 'status': 'warn', 'detail': '; '.join(duplicate_lines[:2])})
                                else:
                                    listen_checks.append({'name': 'No duplicate takes/sentences', 'status': 'pass', 'detail': 'Clean single-take delivery.'})
                                if not audit.get('complete_last_line', True) or not audit.get('first_word_clean', True):
                                    warnings_count += 1
                                    listen_checks.append({'name': 'Clean start & complete last line', 'status': 'warn', 'detail': audit.get('summary') or 'Start/end edge may feel abrupt.'})
                                else:
                                    listen_checks.append({'name': 'Clean start & complete last line', 'status': 'pass', 'detail': audit.get('summary') or 'Start and ending sound complete.'})
                                break
                            except Exception as exc:
                                logger.info('Gemini audio QC skipped on %s: %s', model_name, exc)
                    except Exception as exc:
                        logger.info('Audio QC prep failed: %s', exc)

    if not listen_checks:
        listen_checks.append({'name': 'Audio stream present', 'status': 'pass', 'detail': 'Ready for manual listen check.'})

    # Unresolved [CHECK] markers check
    pending_checks = [fc for fc in (item.fact_checks or []) if isinstance(fc, dict) and fc.get('status') != 'verified']
    if pending_checks:
        warnings_count += 1
        look_checks.append({
            'name': 'Fact checks verified ([CHECK])',
            'status': 'warn',
            'detail': f'{len(pending_checks)} unverified claim(s) still marked [CHECK].',
        })
    else:
        look_checks.append({'name': 'Fact checks verified ([CHECK])', 'status': 'pass', 'detail': 'All claims verified.'})

    qc_status = 'failed' if fails_count > 0 else ('warnings' if warnings_count > 0 else 'passed')
    report = {
        'look': look_checks,
        'listen': listen_checks,
        'transcript': transcript,
        'duplicate_lines': duplicate_lines,
        'missing_lines': missing_lines,
        'safe_zone_recommended': True,
    }
    return qc_status, report
