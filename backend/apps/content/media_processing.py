import io
import os
import re
import shutil
import subprocess
import tempfile
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageOps


ALLOWED_IMAGE_MIME = {
    'image/jpeg': '.jpg',
    'image/jpg': '.jpg',
    'image/png': '.png',
    'image/webp': '.webp',
    'image/gif': '.gif',
}
ALLOWED_VIDEO_MIME = {
    'video/mp4': '.mp4',
    'video/quicktime': '.mov',
    'video/webm': '.webm',
    'video/x-m4v': '.m4v',
}
ALLOWED_IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}
ALLOWED_VIDEO_EXT = {'.mp4', '.mov', '.webm', '.m4v'}


def validate_uploaded_media(uploaded_file):
    """
    Validate file MIME type, extension, and size before storing.
    Returns (file_type, mime_type, clean_ext) or raises ValueError.
    """
    if not uploaded_file:
        raise ValueError('No file provided.')

    raw_name = os.path.basename(getattr(uploaded_file, 'name', '') or '')
    ext = os.path.splitext(raw_name)[1].lower()
    mime = (getattr(uploaded_file, 'content_type', '') or '').split(';')[0].strip().lower()
    size = int(getattr(uploaded_file, 'size', 0) or 0)

    if size <= 0:
        raise ValueError('Uploaded file is empty.')

    if mime in ALLOWED_IMAGE_MIME or (not mime and ext in ALLOWED_IMAGE_EXT):
        if ext and ext not in ALLOWED_IMAGE_EXT:
            raise ValueError(f"Unsupported image extension '{ext}'. Allowed: JPG, PNG, WEBP, GIF.")
        max_img = int(getattr(settings, 'MEDIA_MAX_IMAGE_BYTES', 15 * 1024 * 1024))
        if size > max_img:
            raise ValueError(f"Image exceeds maximum size of {max_img // (1024 * 1024)} MB.")
        resolved_ext = ext or ALLOWED_IMAGE_MIME.get(mime, '.jpg')
        resolved_mime = mime or f"image/{resolved_ext.lstrip('.').replace('jpg', 'jpeg')}"
        return 'image', resolved_mime, resolved_ext

    if mime in ALLOWED_VIDEO_MIME or (not mime and ext in ALLOWED_VIDEO_EXT) or (mime == 'application/octet-stream' and ext in ALLOWED_VIDEO_EXT):
        if ext and ext not in ALLOWED_VIDEO_EXT:
            raise ValueError(f"Unsupported video extension '{ext}'. Allowed: MP4, MOV, WEBM, M4V.")
        max_vid = int(getattr(settings, 'MEDIA_MAX_VIDEO_BYTES', 100 * 1024 * 1024))
        if size > max_vid:
            raise ValueError(f"Video exceeds maximum size of {max_vid // (1024 * 1024)} MB.")
        resolved_ext = ext or ALLOWED_VIDEO_MIME.get(mime, '.mp4')
        resolved_mime = mime or 'video/mp4'
        return 'video', resolved_mime, resolved_ext

    raise ValueError('Unsupported file format. Upload a JPG, PNG, WEBP, GIF, MP4, MOV, or WEBM file.')


def resolve_ffmpeg_binary():
    """Return system ffmpeg on PATH or bundled imageio-ffmpeg binary."""
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _probe_video_metadata(ffmpeg_exe, video_path):
    """Inspect duration (seconds) and WxH dimensions via `ffmpeg -i` stderr."""
    proc = subprocess.run(
        [ffmpeg_exe, '-hide_banner', '-i', video_path],
        capture_output=True,
        text=True,
        timeout=20,
    )
    stderr = proc.stderr or ''
    duration_sec = None
    dur_match = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', stderr)
    if dur_match:
        h, m, s = dur_match.groups()
        duration_sec = int(h) * 3600 + int(m) * 60 + float(s)

    width = None
    height = None
    dim_match = re.search(r'Video:.*?,\s*(\d{2,5})x(\d{2,5})', stderr)
    if dim_match:
        width = int(dim_match.group(1))
        height = int(dim_match.group(2))

    return duration_sec, width, height


def process_image_file(file_bytes):
    """
    Validate real image decoding via Pillow, extract dimensions, and generate a JPEG thumbnail.
    Returns (width, height, thumbnail_bytes).
    """
    with Image.open(io.BytesIO(file_bytes)) as img:
        img.verify()

    with Image.open(io.BytesIO(file_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        width, height = img.size
        thumb = img.convert('RGB')
        thumb.thumbnail((480, 480))
        out = io.BytesIO()
        thumb.save(out, format='JPEG', quality=85)
        return width, height, out.getvalue()


def process_video_file(file_bytes, ext='.mp4', frame_count=4):
    """
    Extract video metadata, 3-5 representative JPEG frames with ffmpeg, and a JPEG thumbnail.
    Returns dict with width, height, duration_seconds, duration, frames_bytes (list[bytes]), thumbnail_bytes.
    """
    frame_count = max(3, min(5, int(frame_count)))
    ffmpeg_exe = resolve_ffmpeg_binary()
    if not ffmpeg_exe:
        raise RuntimeError('ffmpeg binary is not available on the server.')

    with tempfile.TemporaryDirectory() as tmpdir:
        src_path = os.path.join(tmpdir, f'source{ext}')
        with open(src_path, 'wb') as f:
            f.write(file_bytes)

        duration_sec, width, height = _probe_video_metadata(ffmpeg_exe, src_path)
        frames_bytes = []

        if duration_sec and duration_sec > 0.4:
            fractions = [0.15, 0.38, 0.62, 0.85, 0.92][:frame_count]
            timestamps = [round(duration_sec * frac, 2) for frac in fractions]
        else:
            timestamps = [round(0.2 * idx, 2) for idx in range(frame_count)]

        for idx, ts in enumerate(timestamps):
            out_path = os.path.join(tmpdir, f'frame_{idx}.jpg')
            cmd = [
                ffmpeg_exe,
                '-y',
                '-ss', str(ts),
                '-i', src_path,
                '-frames:v', '1',
                '-vf', 'scale=640:-2',
                '-q:v', '3',
                out_path,
            ]
            subprocess.run(cmd, capture_output=True, timeout=20)
            if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                with open(out_path, 'rb') as fp:
                    frames_bytes.append(fp.read())

        if not frames_bytes:
            fallback_pattern = os.path.join(tmpdir, 'fallback_%02d.jpg')
            subprocess.run(
                [ffmpeg_exe, '-y', '-i', src_path, '-frames:v', str(frame_count), '-vf', 'scale=640:-2', '-q:v', '3', fallback_pattern],
                capture_output=True,
                timeout=20,
            )
            for idx in range(1, frame_count + 1):
                candidate = os.path.join(tmpdir, f'fallback_{idx:02d}.jpg')
                if os.path.exists(candidate) and os.path.getsize(candidate) > 0:
                    with open(candidate, 'rb') as fp:
                        frames_bytes.append(fp.read())

        if not frames_bytes:
            raise ValueError('Could not decode video frames from uploaded video file.')

        thumb_bytes = frames_bytes[0]
        try:
            with Image.open(io.BytesIO(frames_bytes[0])) as img:
                t = img.convert('RGB')
                t.thumbnail((480, 480))
                buf = io.BytesIO()
                t.save(buf, format='JPEG', quality=85)
                thumb_bytes = buf.getvalue()
        except Exception:
            pass

        dur_str = ''
        if duration_sec is not None:
            total_secs = int(round(max(0.0, duration_sec)))
            mins, secs = divmod(total_secs, 60)
            dur_str = f"{mins}:{secs:02d}"

        return {
            'width': width,
            'height': height,
            'dimensions': f"{width}x{height}" if (width and height) else '',
            'duration_seconds': round(duration_sec, 2) if duration_sec is not None else None,
            'duration': dur_str,
            'frames_bytes': frames_bytes,
            'thumbnail_bytes': thumb_bytes,
        }


def save_extracted_frames(asset_uuid, frames_bytes):
    """Persist extracted video frames via Django's configured storage and return public URLs."""
    urls = []
    for idx, raw in enumerate(frames_bytes, start=1):
        rel_path = f"video_frames/{asset_uuid}_f{idx}.jpg"
        saved_path = default_storage.save(rel_path, ContentFile(raw))
        urls.append(default_storage.url(saved_path))
    return urls

