"""
Draws branded post images with Pillow (no paid image API needed).

Three slide types, matching the "Bytes News" carousel style:
  cover    - photo background, dark fade at the bottom, brand pill (logo + name) top-left,
             coloured source tag, big headline with one highlighted word
  takeaway - same layout with a "KEY TAKEAWAY" tag and a short sentence
  outro    - dark "FOLLOW US / FOR MORE UPDATES" card with the logo and brand name
"""
from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

FONTS_DIR = Path(__file__).resolve().parent / 'fonts'

SIZES = {
    '4:5': (1080, 1350),
    '1:1': (1080, 1080),
}


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = FONTS_DIR / f'{name}.ttf'
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:  # pragma: no cover - fonts ship with the app
        return ImageFont.load_default()


def hex_to_rgb(value: str, fallback=(255, 90, 31)):
    value = (value or '').strip().lstrip('#')
    if len(value) == 3:
        value = ''.join(c * 2 for c in value)
    if not re.fullmatch(r'[0-9a-fA-F]{6}', value or ''):
        return fallback
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


@dataclass
class Brand:
    name: str = 'BYTES NEWS'
    logo: Image.Image | None = None
    accent: tuple = (255, 90, 31)        # tag + highlighted word
    color2: tuple = (139, 195, 74)       # "FOR MORE"
    color3: tuple = (79, 125, 243)       # "UPDATES"
    follow_title: str = 'FOLLOW US'
    follow_sub_1: str = 'FOR MORE'
    follow_sub_2: str = 'UPDATES'
    handle: str = ''
    website: str = ''
    watermark: str = ''        # small text bottom-right, e.g. "vennila@developer"
    tag_style: str = 'line'    # 'line' = thin colour line + small text, 'filled' = coloured box
    extra: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- helpers

def load_image(data: bytes | None) -> Image.Image | None:
    if not data:
        return None
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
        return img.convert('RGBA') if img.mode in ('RGBA', 'LA', 'P') else img.convert('RGB')
    except Exception:  # noqa: BLE001 - a broken image just means "no background"
        return None


def cover_crop(img: Image.Image, w: int, h: int) -> Image.Image:
    """Fill w x h. Small photos are enlarged with a high-quality filter and gently sharpened."""
    img = img.convert('RGB')
    scale = max(w / img.width, h / img.height)
    out = ImageOps.fit(img, (w, h), method=Image.LANCZOS, centering=(0.5, 0.42))
    if scale > 1.05:   # photo was smaller than the post: restore edge crispness lost when enlarging
        amount = int(min(110, 45 + (scale - 1) * 40))
        out = out.filter(ImageFilter.UnsharpMask(radius=1.4, percent=amount, threshold=2))
    return out


def fit_photo(img: Image.Image, w: int, h: int) -> Image.Image:
    """
    Fill w x h without cutting off important parts.
    If the photo's shape is close to the post's, crop it to fill (cover_crop).
    If it is much wider (e.g. a landscape banner with text on it), show the WHOLE photo across the
    width and fill the space above/below with a blurred, darker copy of the same photo.
    """
    img = img.convert('RGB')
    src_ratio = img.width / img.height
    dst_ratio = w / h
    if src_ratio <= dst_ratio * 1.35:
        return cover_crop(img, w, h)
    # blurred backdrop
    back = ImageOps.fit(img, (w, h), method=Image.LANCZOS).filter(ImageFilter.GaussianBlur(38))
    back = Image.blend(back, Image.new('RGB', (w, h), (8, 9, 14)), 0.45)
    # whole photo, full width (allow a little side crop for very wide photos)
    target_w = w if src_ratio < dst_ratio * 2.6 else int(w * 1.12)
    fg = img.resize((target_w, max(1, int(target_w / src_ratio))), Image.LANCZOS)
    if target_w / img.width > 1.05:
        fg = fg.filter(ImageFilter.UnsharpMask(radius=1.4, percent=70, threshold=2))
    x = (w - fg.width) // 2
    y = int(h * 0.40) - fg.height // 2          # a bit above centre, leaving room for the headline
    y = max(int(h * 0.10), y)
    shadow = Image.new('L', (w, h), 0)
    ImageDraw.Draw(shadow).rectangle((x, y + 10, x + fg.width, y + fg.height + 18), fill=150)
    back.paste(Image.new('RGB', (w, h), (0, 0, 0)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(18)))
    back.paste(fg, (x, y))
    return back


def _hsv(rgb):
    import colorsys
    return colorsys.rgb_to_hsv(*(c / 255 for c in rgb))


def _from_hsv(h, s, v):
    import colorsys
    return tuple(int(round(c * 255)) for c in colorsys.hsv_to_rgb(h % 1.0, max(0, min(1, s)), max(0, min(1, v))))


def palette_from_logo(logo: Image.Image | None):
    """
    Pick 3 brand colours from the logo: accent (tag + highlighted word), color2, color3.
    Ignores transparent, white, black and grey pixels. Returns None when the logo has no colour.
    """
    if logo is None:
        return None
    img = logo.convert('RGBA')
    img.thumbnail((160, 160))
    counts = {}
    for r_, g_, b_, a_ in img.getdata():
        if a_ < 160:
            continue
        h, s_, v = _hsv((r_, g_, b_))
        if s_ < 0.28 or v < 0.22:
            continue
        key = (int(h * 24) % 24)              # 15-degree hue buckets
        bucket = counts.setdefault(key, [0, 0.0, 0.0, 0.0])
        bucket[0] += 1
        bucket[1] += h
        bucket[2] += s_
        bucket[3] += v
    if not counts:
        return None
    ranked = sorted(counts.items(), key=lambda kv: kv[1][0], reverse=True)
    colours = []
    for key, (n, hs, ss, vs) in ranked:
        h, s_, v = hs / n, ss / n, vs / n
        # keep colours bright enough to read on a dark photo
        colours.append((h, max(s_, 0.62), max(v, 0.82)))
    main = colours[0]
    accent = _from_hsv(*main)
    other = next((c for c in colours[1:] if min(abs(c[0] - main[0]), 1 - abs(c[0] - main[0])) > 0.08), None)
    if other is None:
        other = ((main[0] + 0.5) % 1.0, main[1], main[2])   # complementary when the logo has one colour
    color3 = _from_hsv(*other)
    color2 = _from_hsv(main[0] + 0.04, main[1] * 0.85, min(1.0, main[2] + 0.05))
    return accent, color2, color3


def rgb_to_hex(rgb) -> str:
    return '#{:02X}{:02X}{:02X}'.format(*rgb)


def brand_background(w: int, h: int, brand: Brand, seed: int = 0) -> Image.Image:
    """Dark gradient with soft colour glows - used when there is no photo."""
    base = Image.new('RGB', (w, h), (12, 14, 22))
    glow = Image.new('RGB', (w, h), (0, 0, 0))
    d = ImageDraw.Draw(glow)
    spots = [
        (int(w * (0.15 + 0.1 * (seed % 3))), int(h * 0.25), brand.color3),
        (int(w * 0.85), int(h * (0.55 + 0.05 * (seed % 2))), brand.accent),
        (int(w * 0.35), int(h * 0.9), brand.color2),
    ]
    for cx, cy, col in spots:
        r = int(w * 0.45)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=tuple(int(c * 0.55) for c in col))
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    out = Image.blend(base, glow, 0.85).convert('RGBA')
    # very faint grid for texture
    grid = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    step = 72
    for x in range(0, w, step):
        gd.line((x, 0, x, h), fill=(255, 255, 255, 10), width=1)
    for y in range(0, h, step):
        gd.line((0, y, w, y), fill=(255, 255, 255, 10), width=1)
    out.alpha_composite(grid)
    out = out.convert('RGB')
    return out


def bottom_fade(img: Image.Image, start: float = 0.40, strength: int = 238) -> Image.Image:
    w, h = img.size
    mask = Image.new('L', (1, h), 0)
    s = int(h * start)
    for y in range(h):
        if y >= s:
            t = (y - s) / max(1, h - s)
            mask.putpixel((0, y), int(strength * min(1.0, t ** 0.85 * 1.15)))
    mask = mask.resize((w, h))
    black = Image.new('RGB', (w, h), (6, 7, 10))
    out = img.convert('RGB').copy()
    out.paste(black, (0, 0), mask)
    # light top shade so the brand pill stays readable on bright photos
    top = Image.new('L', (1, h), 0)
    for y in range(int(h * 0.22)):
        top.putpixel((0, y), int(120 * (1 - y / (h * 0.22))))
    out.paste(black, (0, 0), top.resize((w, h)))
    return out


def circle_logo(logo: Image.Image, size: int) -> Image.Image:
    lg = logo.convert('RGBA')
    lg = ImageOps.contain(lg, (int(size * 0.78), int(size * 0.78)), method=Image.LANCZOS)
    disc = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(disc)
    d.ellipse((0, 0, size - 1, size - 1), fill=(14, 16, 24, 255))
    disc.alpha_composite(lg, ((size - lg.width) // 2, (size - lg.height) // 2))
    return disc


def text_width(draw: ImageDraw.ImageDraw, text: str, font) -> int:
    if not text:
        return 0
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0]


def spaced_width(draw, text, font, spacing):
    return sum(text_width(draw, ch, font) for ch in text) + spacing * max(0, len(text) - 1)


def draw_spaced(draw, xy, text, font, fill, spacing):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += text_width(draw, ch, font) + spacing
    return x


def wrap_words(draw, words: list[str], font, max_w: int) -> list[list[str]]:
    lines, cur = [], []
    for wd in words:
        trial = ' '.join(cur + [wd])
        if cur and text_width(draw, trial, font) > max_w:
            lines.append(cur)
            cur = [wd]
        else:
            cur.append(wd)
    if cur:
        lines.append(cur)
    return lines


def _norm(word: str) -> str:
    return re.sub(r'[^\w%$]+', '', word.lower())


def pick_highlight(text: str) -> str:
    """Choose one word to colour, like 'new' or 'purifier' in the example."""
    words = [w for w in re.split(r'\s+', text or '') if w]
    if not words:
        return ''
    strong = {'new', 'first', 'launch', 'launches', 'ai', 'free', 'record', 'biggest', 'breaking',
              'banned', 'billion', 'million', 'official', 'leak', 'leaked', 'finally', 'now', 'top',
              'fastest', 'cheapest', 'cheaper', 'faster', 'best', 'huge', 'massive', 'secret'}
    for w in words:
        if _norm(w) in strong:
            return _norm(w)
    for w in words:
        if re.search(r'\d', w) and len(_norm(w)) >= 2:
            return _norm(w)
    stop = {'the', 'and', 'with', 'that', 'this', 'from', 'your', 'have', 'into', 'about', 'their',
            'will', 'what', 'when', 'which', 'over', 'after', 'before', 'more', 'than', 'they', 'just'}
    cands = [w for w in words if _norm(w) not in stop and len(_norm(w)) > 4]
    if not cands:
        return ''
    return _norm(max(cands, key=lambda w: len(_norm(w))))


def draw_rich_text(draw, words, lines_idx, x, y, font, line_h, color, accent, highlight):
    hl = _norm(highlight) if highlight else ''
    used = False
    for line in lines_idx:
        cx = x
        for k, wd in enumerate(line):
            fill = color
            if hl and not used and _norm(wd) == hl:
                fill = accent
                used = True
            token = wd + (' ' if k < len(line) - 1 else '')
            draw.text((cx, y), token, font=font, fill=fill)
            cx += text_width(draw, token, font)
        y += line_h
    return y


def fit_text(draw, text: str, max_w: int, max_lines: int, sizes=(68, 62, 56, 52, 48, 44, 40, 36)):
    words = text.split()
    for size in sizes:
        f = _font('Poppins-Bold', size)
        lines = wrap_words(draw, words, f, max_w)
        if len(lines) <= max_lines:
            return f, lines, size
    f = _font('Poppins-Bold', sizes[-1])
    lines = wrap_words(draw, words, f, max_w)[:max_lines]
    if lines:
        lines[-1] = lines[-1][:-1] + [lines[-1][-1].rstrip('.,;:') + '…'] if lines[-1] else lines[-1]
    return f, lines, sizes[-1]


def draw_brand_pill(img: Image.Image, brand: Brand, x: int = 40, y: int = 40):
    d = ImageDraw.Draw(img, 'RGBA')
    f = _font('Poppins-Bold', 28)
    name = (brand.name or '').upper()[:28]
    logo_sz = 58
    has_logo = brand.logo is not None
    w = 24 + (logo_sz + 14 if has_logo else 0) + text_width(d, name, f) + 28
    h = logo_sz + 16
    d.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, fill=(18, 20, 30, 215),
                        outline=brand.accent + (230,), width=3)
    cx = x + 12
    if has_logo:
        img.paste(circle_logo(brand.logo, logo_sz), (cx, y + 8), circle_logo(brand.logo, logo_sz))
        cx += logo_sz + 14
    else:
        cx += 12
    th = d.textbbox((0, 0), name, font=f)
    d.text((cx, y + (h - (th[3] - th[1])) // 2 - th[1]), name, font=f, fill=(255, 255, 255))


def draw_tag(draw, x, y, label: str, brand: Brand, arrow=False) -> int:
    if brand.tag_style != 'filled':
        f = _font('Poppins-Medium', 23)
        label = label.upper()[:40] + (' ›' if arrow else '')
        tb = draw.textbbox((0, 0), label, font=f)
        th = tb[3] - tb[1]
        draw.rounded_rectangle((x, y, x + 46, y + 4), radius=2, fill=brand.accent)
        draw.text((x, y + 16 - tb[1]), label, font=f, fill=(225, 228, 236))
        return th + 16
    f = _font('Poppins-Bold', 24)
    label = label.upper()[:40] + (' ›' if arrow else '')
    tw = text_width(draw, label, f)
    tb = draw.textbbox((0, 0), label, font=f)
    th = tb[3] - tb[1]
    pad_x, pad_y = 18, 10
    draw.rounded_rectangle((x, y, x + tw + pad_x * 2, y + th + pad_y * 2), radius=8, fill=brand.accent)
    draw.text((x + pad_x, y + pad_y - tb[1]), label, font=f, fill=(255, 255, 255))
    return th + pad_y * 2


# --------------------------------------------------------------------------- slides

def render_text_slide(size_key: str, brand: Brand, text: str, tag: str, background: bytes | None,
                      highlight: str | None = None, arrow_tag=False, seed=0, page: tuple | None = None) -> Image.Image:
    w, h = SIZES.get(size_key, SIZES['4:5'])
    bg = load_image(background)
    img = fit_photo(bg, w, h) if bg is not None else brand_background(w, h, brand, seed)
    img = bottom_fade(img, start=0.36 if h > w else 0.30)
    img = img.convert('RGBA')
    draw_brand_pill(img, brand)
    d = ImageDraw.Draw(img, 'RGBA')
    margin = 56
    max_w = w - margin * 2
    text = re.sub(r'\s+', ' ', (text or '').strip())
    font, lines, fsize = fit_text(d, text, max_w, 4 if h > w else 3)
    line_h = int(fsize * 1.24)
    bottom_pad = 96 if page else (84 if brand.watermark else 70)
    block_h = line_h * len(lines)
    y_text = h - bottom_pad - block_h
    if tag:
        tag_h = 24 + 20
        draw_tag(d, margin, y_text - tag_h - 22, tag, brand, arrow=arrow_tag)
    hl = highlight if highlight is not None else pick_highlight(text)
    draw_rich_text(d, None, lines, margin, y_text, font, line_h, (255, 255, 255), brand.accent, hl)
    draw_watermark(d, w, h, brand)
    if page and page[1] > 1:
        _draw_dots(d, w, h - 44, page[0], page[1])
    return img.convert('RGB')


def draw_watermark(d, w, h, brand: Brand):
    text = (brand.watermark or '').strip()[:60]
    if not text:
        return
    f = _font('Poppins-Medium', 22)
    tw = text_width(d, text, f)
    tb = d.textbbox((0, 0), text, font=f)
    d.text((w - 40 - tw, h - 30 - (tb[3] - tb[1]) - tb[1]), text, font=f, fill=(255, 255, 255, 190))


def accent_from_photo(data: bytes | None):
    """A bright colour taken from the photo, so each post's highlight matches its picture."""
    img = load_image(data)
    if img is None:
        return None
    img = img.convert('RGB')
    img.thumbnail((120, 120))
    buckets = {}
    for px in img.getdata():
        hh, ss, vv = _hsv(px)
        if ss < 0.35 or vv < 0.30:
            continue
        b = buckets.setdefault(int(hh * 24) % 24, [0, 0.0, 0.0])
        b[0] += 1
        b[1] += hh
        b[2] += ss
    if not buckets:
        return None
    total = sum(b[0] for b in buckets.values())
    key, (n, hs, ss) = max(buckets.items(), key=lambda kv: kv[1][0] * (kv[1][2] / kv[1][0]))
    if n < total * 0.04 and n < 40:
        return None
    return readable_on_dark(_from_hsv(hs / n, max(0.72, ss / n), 0.97))


VIVID = [(255, 107, 53), (0, 200, 255), (124, 77, 255), (0, 230, 118), (255, 64, 129),
         (255, 196, 0), (41, 182, 246), (255, 82, 82), (29, 233, 182), (213, 0, 249)]


def colour_for_text(text: str):
    """A bright colour that stays the same for the same headline but differs between posts."""
    import hashlib
    idx = int(hashlib.md5((text or '').encode('utf-8')).hexdigest(), 16) % len(VIVID)
    return VIVID[idx]


def readable_on_dark(rgb):
    """Lighten colours like deep blue/purple so the highlighted word stays readable on a dark photo."""
    def lum(c):
        r_, g_, b_ = (x / 255 for x in c)
        return 0.2126 * r_ + 0.7152 * g_ + 0.0722 * b_
    h_, s_, v_ = _hsv(rgb)
    out = rgb
    while lum(out) < 0.42 and s_ > 0.25:
        s_ -= 0.06
        out = _from_hsv(h_, s_, max(v_, 0.97))
    return out


def _draw_dots(d, w, y, idx, total):
    gap, r = 22, 6
    start = w // 2 - (gap * (total - 1)) // 2
    for i in range(total):
        cx = start + i * gap
        col = (255, 255, 255, 235) if i == idx else (255, 255, 255, 90)
        d.ellipse((cx - r, y - r, cx + r, y + r), fill=col)


def render_outro(size_key: str, brand: Brand, page: tuple | None = None) -> Image.Image:
    w, h = SIZES.get(size_key, SIZES['4:5'])
    img = Image.new('RGB', (w, h), (4, 5, 8))
    glow = Image.new('RGB', (w, h), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    cy = int(h * 0.44)
    gd.ellipse((w * 0.1, cy - w * 0.38, w * 0.9, cy + w * 0.38), fill=tuple(int(c * 0.20) for c in brand.color3))
    glow = glow.filter(ImageFilter.GaussianBlur(140))
    img = Image.blend(img, glow, 0.9).convert('RGBA')

    if brand.logo is not None:
        big = ImageOps.contain(brand.logo.convert('RGBA'), (int(w * 0.62), int(w * 0.62)), method=Image.LANCZOS)
        alpha = big.split()[-1].point(lambda a: int(a * 0.13))
        big.putalpha(alpha)
        img.alpha_composite(big, ((w - big.width) // 2, cy - big.height // 2 - 10))

    d = ImageDraw.Draw(img, 'RGBA')
    title = (brand.follow_title or 'FOLLOW US').upper()[:18]
    tf_size = 118
    tf = _font('Lora-Bold', tf_size)
    while spaced_width(d, title, tf, 6) > w - 120 and tf_size > 60:
        tf_size -= 6
        tf = _font('Lora-Bold', tf_size)
    tw = spaced_width(d, title, tf, 6)
    ty = cy - 120
    # soft glow behind title
    halo = Image.new('RGBA', img.size, (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo)
    draw_spaced(hd, ((w - tw) // 2, ty), title, tf, (255, 255, 255, 90), 6)
    halo = halo.filter(ImageFilter.GaussianBlur(14))
    img.alpha_composite(halo)
    d = ImageDraw.Draw(img, 'RGBA')
    draw_spaced(d, ((w - tw) // 2, ty), title, tf, (255, 255, 255), 6)

    sf = _font('Poppins-Bold', 40)
    s1 = (brand.follow_sub_1 or '').upper()[:20]
    s2 = (brand.follow_sub_2 or '').upper()[:20]
    w1 = spaced_width(d, s1, sf, 5)
    w2 = spaced_width(d, s2, sf, 5)
    gap = 22 if s1 and s2 else 0
    sx = (w - (w1 + gap + w2)) // 2
    sy = ty + tf_size + 52
    x_end = draw_spaced(d, (sx, sy), s1, sf, brand.color2, 5)
    draw_spaced(d, (x_end + gap - 5, sy), s2, sf, brand.color3, 5)

    # glowing accent line
    ly = sy + 92
    line = Image.new('RGBA', img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(line)
    ld.line((w * 0.3, ly, w * 0.7, ly), fill=brand.color2 + (255,), width=6)
    img.alpha_composite(line.filter(ImageFilter.GaussianBlur(8)))
    d = ImageDraw.Draw(img, 'RGBA')
    d.line((w * 0.36, ly, w * 0.64, ly), fill=brand.color2 + (220,), width=2)

    # brand lockup: ----- [logo] name -----
    by = int(h * 0.70)
    nf = _font('Outfit-Bold', 62)
    name = brand.name or ''
    nw = text_width(d, name, nf)
    logo_sz = 78 if brand.logo is not None else 0
    lock_w = (logo_sz + 18 if logo_sz else 0) + nw
    lx = (w - lock_w) // 2
    if logo_sz:
        lg = ImageOps.contain(brand.logo.convert('RGBA'), (logo_sz, logo_sz), method=Image.LANCZOS)
        img.alpha_composite(lg, (lx, by - lg.height // 2))
        lx += logo_sz + 18
    nb = d.textbbox((0, 0), name, font=nf)
    d.text((lx, by - (nb[3] - nb[1]) // 2 - nb[1]), name, font=nf, fill=(255, 255, 255))
    left_end = (w - lock_w) // 2 - 30
    right_start = (w + lock_w) // 2 + 30
    if left_end > 80:
        d.line((70, by, left_end, by), fill=brand.color3 + (230,), width=3)
        d.line((right_start, by, w - 70, by), fill=brand.color3 + (230,), width=3)

    draw_watermark(d, w, h, brand)
    foot = ' · '.join([x for x in [brand.handle and f"@{brand.handle.lstrip('@')}", brand.website] if x])
    if foot:
        ff = _font('Poppins-Medium', 30)
        fw = text_width(d, foot, ff)
        d.text(((w - fw) // 2, by + 80), foot, font=ff, fill=(200, 204, 216))
    if page and page[1] > 1:
        _draw_dots(d, w, h - 44, page[0], page[1])
    return img.convert('RGB')


def to_jpeg(img: Image.Image, quality=95) -> bytes:
    """High quality JPEG with full colour detail (no chroma subsampling) so text edges stay sharp."""
    buf = io.BytesIO()
    img.convert('RGB').save(buf, 'JPEG', quality=quality, subsampling=0, optimize=True, progressive=True)
    return buf.getvalue()


def blurred_variant(background: bytes | None, shift: int = 1) -> bytes | None:
    """A different-looking crop of the same photo for takeaway slides (fallback when no AI image)."""
    img = load_image(background)
    if img is None:
        return None
    img = img.convert('RGB')
    w, h = img.size
    z = 0.72
    cw, ch = int(w * z), int(h * z)
    ox = int((w - cw) * (0.15 + 0.35 * (shift % 3)))
    oy = int((h - ch) * 0.3)
    crop = img.crop((ox, oy, ox + cw, oy + ch)).filter(ImageFilter.GaussianBlur(1.2))
    buf = io.BytesIO()
    crop.save(buf, 'JPEG', quality=95, subsampling=0)
    return buf.getvalue()
