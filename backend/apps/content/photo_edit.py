"""
Instagram-style photo edits: filters + adjustments, applied with Pillow.

The web page shows a live preview with the SAME numbers (see frontend/src/components/composer/photoFilters.js),
so what you see is what gets posted:
  brightness / contrast / saturation  -> multiply (like CSS brightness() / contrast() / saturate())
  temperature, tint, fade             -> blend a solid colour on top at a small opacity
  vignette                            -> dark radial edge
All sliders run -100..100 (fade and vignette 0..100), like Instagram.
"""
from __future__ import annotations

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

# keep in sync with photoFilters.js
PRESETS = {
    'original':  {},
    'clarendon': {'contrast': 20, 'saturation': 35, 'temperature': -8},
    'gingham':   {'brightness': 5, 'contrast': -10, 'saturation': -10, 'fade': 18},
    'moon':      {'saturation': -100, 'contrast': 15, 'brightness': 5},
    'lark':      {'brightness': 10, 'saturation': -10, 'temperature': -10},
    'reyes':     {'brightness': 10, 'contrast': -15, 'saturation': -20, 'fade': 22, 'temperature': 10},
    'juno':      {'contrast': 15, 'saturation': 30, 'temperature': 12},
    'slumber':   {'brightness': -5, 'saturation': -25, 'fade': 12, 'temperature': 18},
    'crema':     {'contrast': -5, 'saturation': -15, 'fade': 10, 'temperature': 10},
    'ludwig':    {'contrast': 8, 'saturation': -10, 'vignette': 20},
    'aden':      {'brightness': 5, 'contrast': -10, 'saturation': -15, 'fade': 10, 'tint': [255, 170, 200, 0.08]},
    'perpetua':  {'saturation': 5, 'tint': [80, 200, 170, 0.08], 'fade': 6},
}
ADJUSTMENTS = ('brightness', 'contrast', 'saturation', 'fade', 'temperature', 'vignette')
WARM = (255, 160, 40)
COOL = (40, 130, 255)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def combined_settings(edits: dict | None) -> dict:
    """Preset values + slider values, clamped."""
    edits = edits or {}
    preset = PRESETS.get(str(edits.get('filter') or 'original').lower(), {})
    out = {}
    for key in ADJUSTMENTS:
        try:
            extra = float(edits.get(key) or 0)
        except (TypeError, ValueError):
            extra = 0
        lo = 0 if key in ('fade', 'vignette') else -100
        out[key] = _clamp(float(preset.get(key, 0)) + extra, lo, 100)
    out['tint'] = preset.get('tint')
    return out


def is_noop(edits: dict | None) -> bool:
    s = combined_settings(edits)
    return not s.get('tint') and all(abs(s[k]) < 0.01 for k in ADJUSTMENTS)


def _blend_colour(img: Image.Image, rgb, alpha: float) -> Image.Image:
    if alpha <= 0:
        return img
    return Image.blend(img, Image.new('RGB', img.size, tuple(int(c) for c in rgb)), _clamp(alpha, 0, 1))


def _vignette(img: Image.Image, amount: float) -> Image.Image:
    if amount <= 0:
        return img
    w, h = img.size
    mask = Image.new('L', (w, h), 0)
    d = ImageDraw.Draw(mask)
    # bright centre ellipse, blurred -> smooth dark edges (matches CSS radial-gradient closely)
    inset_x, inset_y = int(w * 0.12), int(h * 0.12)
    d.ellipse((inset_x, inset_y, w - inset_x, h - inset_y), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(w, h) * 0.12))
    dark = Image.new('RGB', (w, h), (0, 0, 0))
    edge = ImageChops.invert(mask).point(lambda p: int(p * _clamp(amount / 100 * 0.75, 0, 1)))
    out = img.copy()
    out.paste(dark, (0, 0), edge)
    return out


def apply_edits(img: Image.Image, edits: dict | None) -> Image.Image:
    s = combined_settings(edits)
    img = img.convert('RGB')
    if s['brightness']:
        img = ImageEnhance.Brightness(img).enhance(1 + s['brightness'] / 100 * 0.5)
    if s['contrast']:
        img = ImageEnhance.Contrast(img).enhance(1 + s['contrast'] / 100 * 0.5)
    if s['saturation']:
        img = ImageEnhance.Color(img).enhance(max(0.0, 1 + s['saturation'] / 100))
    if s['temperature']:
        img = _blend_colour(img, WARM if s['temperature'] > 0 else COOL, abs(s['temperature']) / 100 * 0.18)
    if s.get('tint'):
        r, g, b, a = s['tint']
        img = _blend_colour(img, (r, g, b), float(a))
    if s['fade']:
        img = _blend_colour(img, (235, 235, 235), s['fade'] / 100 * 0.3)
    if s['vignette']:
        img = _vignette(img, s['vignette'])
    return img


# ---------------------------------------------------------------- text + overlays (drawn last, on top)
from pathlib import Path

_FONT_DIR = Path(__file__).resolve().parent.parent / 'ai_images' / 'fonts'
TEXT_FONTS = {'classic': 'Poppins-Medium', 'strong': 'Poppins-Bold', 'serif': 'Lora-Bold', 'modern': 'Outfit-Bold'}


def _font(style: str, px: int):
    from PIL import ImageFont
    name = TEXT_FONTS.get(style, 'Poppins-Bold')
    try:
        return ImageFont.truetype(str(_FONT_DIR / f'{name}.ttf'), max(8, px))
    except OSError:
        return ImageFont.load_default()


def _hex(value, fallback=(255, 255, 255)):
    v = str(value or '').lstrip('#')
    if len(v) == 3:
        v = ''.join(c * 2 for c in v)
    try:
        return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return fallback


EMOJI_FONT_PATHS = [
    'C:/Windows/Fonts/seguiemj.ttf',                              # Windows
    '/System/Library/Fonts/Apple Color Emoji.ttc',                # macOS
    '/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf',          # Linux
    '/usr/share/fonts/noto/NotoColorEmoji.ttf',
]


def _emoji_font(px: int):
    from PIL import ImageFont
    import os
    for path in EMOJI_FONT_PATHS:
        if os.path.exists(path):
            for size in (px, 109):          # Noto Color Emoji only opens at 109 px
                try:
                    return ImageFont.truetype(path, size), size
                except OSError:
                    continue
    return None, 0


def _is_emoji(ch: str) -> bool:
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or o in (0x2B50, 0x2B55, 0x2764, 0x203C, 0x2049) or 0xFE00 <= o <= 0xFE0F or o == 0x200D


def _runs(line: str):
    """Split a line into (is_emoji, text) pieces."""
    out = []
    for ch in line:
        e = _is_emoji(ch)
        if out and out[-1][0] == e:
            out[-1][1] += ch
        else:
            out.append([e, ch])
    return out


def draw_texts(img: Image.Image, texts) -> Image.Image:
    """texts: [{text, x, y (centre, 0-1), size (font size as part of width), color, font, bg}]"""
    if not texts:
        return img
    out = img.convert('RGBA')
    W, H = out.size
    for t in list(texts)[:10]:
        text = str(t.get('text') or '').strip()[:200]
        if not text:
            continue
        size = _clamp(float(t.get('size') or 0.07), 0.02, 0.3)
        font = _font(str(t.get('font') or 'strong'), int(size * W))
        layer = Image.new('RGBA', out.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        lines = text.split('\n')
        line_h = int(size * W * 1.2)
        px = int(size * W)
        efont, esize = _emoji_font(px)

        def run_width(is_e, chunk):
            if not is_e:
                return d.textlength(chunk, font=font)
            if efont is None:
                return 0
            return len([c for c in chunk if ord(c) > 0x2000 and not (0xFE00 <= ord(c) <= 0xFE0F) and ord(c) != 0x200D]) * px * 1.1
        widths = [sum(run_width(e, c) for e, c in _runs(line)) for line in lines]
        block_w, block_h = max(widths or [0]), line_h * len(lines)
        cx, cy = _clamp(float(t.get('x', 0.5)), 0, 1) * W, _clamp(float(t.get('y', 0.5)), 0, 1) * H
        top = cy - block_h / 2
        colour = _hex(t.get('color'))
        if t.get('bg'):
            pad_x, pad_y = size * W * 0.5, size * W * 0.25
            dark = sum(colour) / 3 > 140
            box = (0, 0, 0, 150) if dark else (255, 255, 255, 220)
            d.rounded_rectangle((cx - block_w / 2 - pad_x, top - pad_y, cx + block_w / 2 + pad_x, top + block_h + pad_y),
                                radius=int(size * W * 0.35), fill=box)
        shadow = Image.new('RGBA', out.size, (0, 0, 0, 0)) if not t.get('bg') else None
        sd = ImageDraw.Draw(shadow) if shadow is not None else None
        for i, line in enumerate(lines):
            x = cx - widths[i] / 2
            y = top + i * line_h + (line_h - px) / 2 - px * 0.1
            for is_e, chunk in _runs(line):
                w = run_width(is_e, chunk)
                if not is_e:
                    if sd is not None:
                        sd.text((x, y + max(1, px * 0.03)), chunk, font=font, fill=(0, 0, 0, 90))
                    d.text((x, y), chunk, font=font, fill=colour + (255,))
                elif efont is not None:
                    glyphs = Image.new('RGBA', (int(max(1, w / px * esize * 1.2)) + 4, int(esize * 1.3)), (0, 0, 0, 0))
                    try:
                        ImageDraw.Draw(glyphs).text((0, 0), chunk, font=efont, embedded_color=True)
                    except Exception:  # noqa: BLE001
                        glyphs = None
                    if glyphs is not None:
                        bbox = glyphs.getbbox()
                        if bbox:
                            glyphs = glyphs.crop(bbox)
                            scale = px / max(1, glyphs.height)
                            glyphs = glyphs.resize((max(1, int(glyphs.width * scale)), px), Image.LANCZOS)
                            layer.alpha_composite(glyphs, (int(x), int(y + px * 0.12)))
                x += w
        if shadow is not None:
            out = Image.alpha_composite(out, shadow.filter(ImageFilter.GaussianBlur(max(1, px * 0.04))))
        out = Image.alpha_composite(out, layer)
    return out.convert('RGB')


def draw_overlays(img: Image.Image, overlays, load_image) -> Image.Image:
    """overlays: [{media_id, x, y (centre 0-1), w (width as part of photo width), opacity 0-1}];
    load_image(media_id) -> PIL image or None (only the user's own library files)."""
    if not overlays:
        return img
    out = img.convert('RGBA')
    W, H = out.size
    for o in list(overlays)[:6]:
        pic = load_image(o.get('media_id'))
        if pic is None:
            continue
        pic = pic.convert('RGBA')
        ow = int(_clamp(float(o.get('w') or 0.3), 0.05, 1.0) * W)
        oh = max(1, int(ow * pic.height / pic.width))
        pic = pic.resize((ow, oh), Image.LANCZOS)
        op = _clamp(float(o.get('opacity', 1)), 0.05, 1)
        if op < 1:
            pic.putalpha(pic.split()[-1].point(lambda a: int(a * op)))
        cx, cy = _clamp(float(o.get('x', 0.5)), 0, 1) * W, _clamp(float(o.get('y', 0.5)), 0, 1) * H
        layer = Image.new('RGBA', out.size, (0, 0, 0, 0))
        layer.paste(pic, (int(cx - ow / 2), int(cy - oh / 2)), pic)   # may hang over the edge
        out = Image.alpha_composite(out, layer)
    return out.convert('RGB')
