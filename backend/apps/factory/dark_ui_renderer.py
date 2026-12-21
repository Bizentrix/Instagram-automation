"""
30fps Keyframed After Effects Motion-Graphics Engine for the `dark_ui_avatar` Viral IG Explainer Style:
  - Parallax moving Dark Engineering Grid canvas (`#0D0F0C`) with radial acid-lime spotlight
  - 6 genuine keyframed After Effects UI motion compositions (`ease_out_back` springs, staggered pill/tile
    reveals, sweeping Bezier cursor clicks, un-fanning 3D decks, sweeping KPI rings, ticking counters,
    scrolling iPhone feed, rising benchmark bars, and traveling energy orbs)
  - Audio-amplitude-synced, blinking, breathing, gesturing articulated 2D creator cartoon avatar
  - Spring-popped Figma Neon Acid-Lime (`#B8F500`) kinetic word-box subtitles
  - Procedural UI Whoosh & Pop/Click SFX synthesized cleanly per scene cut
"""
from __future__ import annotations

import math
import os
import re
import struct
import subprocess
import wave
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

FONTS_DIR = Path(__file__).resolve().parent.parent / 'ai_images' / 'fonts'

BG_TOP = (13, 15, 12)
BG_BOTTOM = (20, 24, 18)
GRID_MINOR = (28, 34, 26)
GRID_MAJOR = (42, 52, 38)
LIME = (184, 245, 0, 255)
LIME_SOFT = (184, 245, 0, 32)
GLASS_FILL = (22, 26, 21, 232)
GLASS_CARD_DIM = (26, 31, 25, 214)
GLASS_BORDER = (62, 74, 58, 210)
TEXT_WHITE = (255, 255, 255, 255)
TEXT_MUTED = (165, 174, 162, 245)
TEXT_DARK = (14, 18, 13, 255)

STOPWORDS = {
    'this', 'that', 'with', 'from', 'into', 'about', 'while', 'when', 'where',
    'your', 'their', 'these', 'those', 'they', 'them', 'just', 'very', 'more',
    'here', 'over', 'also', 'than', 'then', 'only', 'every', 'still', 'most',
    'being', 'make', 'made', 'much', 'many', 'such', 'have', 'been', 'will',
    'without', 'right', 'because', 'turns', 'turning', 'inside', 'around',
    'what', 'why', 'how', 'wins', 'win',
}


def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def _sub_t(t: float, t0: float, t1: float) -> float:
    if t1 <= t0:
        return 1.0 if t >= t0 else 0.0
    return _clamp01((t - t0) / (t1 - t0))


def _ease_out_cubic(p: float) -> float:
    p = _clamp01(p)
    return 1.0 - (1.0 - p) ** 3


def _ease_in_out_cubic(p: float) -> float:
    p = _clamp01(p)
    return 4 * p * p * p if p < 0.5 else 1 - ((-2 * p + 2) ** 3) / 2


def _ease_out_back(p: float, s: float = 1.65) -> float:
    p = _clamp01(p)
    return 1.0 + (s + 1.0) * ((p - 1.0) ** 3) + s * ((p - 1.0) ** 2)


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(str(FONTS_DIR / name), size)
    except OSError:
        return ImageFont.load_default()


def _fit_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> str:
    txt = (text or '').strip()
    if not txt or draw.textbbox((0, 0), txt, font=font)[2] <= max_w:
        return txt
    core = txt[:-1].rstrip()
    while core and draw.textbbox((0, 0), f'{core}...', font=font)[2] > max_w:
        core = core[:-1].rstrip()
    return f'{core}...' if core else ''


def extract_dark_ui_card_meta(scene: dict, topic: str, org_name: str, scene_idx: int) -> dict:
    """Derive crisp headline, UI slug, chips, KPI stat, and stamp cleanly from topic + scene."""
    raw_ed = re.sub(r'\*', '', (scene.get('editorial_title') or '').strip())
    narration = (scene.get('narration') or '').strip()
    raw_topic = (topic or org_name or 'ai.workflow').strip()

    tokens = []
    seen = set()
    for word in re.findall(r'[A-Za-z0-9][A-Za-z0-9+\-]*', f'{raw_ed} {narration} {raw_topic}'):
        lw = word.lower()
        if len(lw) >= 3 and lw not in STOPWORDS and lw not in seen:
            seen.add(lw)
            tokens.append(word[:14])

    headline = raw_ed or ' '.join(narration.split()[:4]).strip(' .,!?:;') or 'System Architecture'
    if len(headline) > 28:
        headline = ' '.join(headline.split()[:4])

    slug_base = (tokens[0] if tokens else 'system').lower()
    slug_names = [
        f'/{slug_base}.skills',
        f'{slug_base}/analytics',
        'hooks.json',
        f'@{slug_base}.dev',
        'outliers.v2',
        'workflow.pipeline',
    ]

    num_match = re.search(r'(\d+(?:\.\d+)?)\s*(%|x|X|min|hr|K|M|\+)', f'{raw_ed} {narration}')
    benchmarks = [('96', '%'), ('3.4', 'x'), ('340', '%'), ('2.8', 'x'), ('99', '%'), ('24', 'h')]
    if num_match:
        m_val, m_suf = num_match.group(1), num_match.group(2)
    else:
        m_val, m_suf = benchmarks[scene_idx % len(benchmarks)]

    stamps = ['VIRAL', 'ACTIVE', 'PLANNED', 'SYNCED', 'READY', 'SCALE']
    chips = [f'/{t.lower()}' for t in tokens[:9]]
    defaults = ['/hooks', '/script', '/growth', '/ai-core', '/speed', '/scale', '/data', '/reach', '/deploy']
    for d in defaults:
        if len(chips) >= 9:
            break
        if d not in chips:
            chips.append(d)

    sub_copy = narration[:46].strip()
    if len(narration) > 46:
        sub_copy = sub_copy.rsplit(' ', 1)[0] + '...'

    return {
        'slug': slug_names[scene_idx % len(slug_names)],
        'headline': headline,
        'sub_copy': sub_copy or 'Automated motion architecture',
        'metric_val': float(m_val),
        'metric_is_int': '.' not in m_val,
        'metric_suf': m_suf,
        'metric': f'{m_val}{m_suf}',
        'stamp': stamps[scene_idx % len(stamps)],
        'chips': chips[:9],
    }


def render_dark_ui_grid_bg(out_png: str, scene_idx: int) -> str:
    """1080x1920 matte dark engineering grid canvas (kept cleanly for preview/static export compatibility)."""
    tile = _build_grid_tile(1080, 1920, cell=64, scene_idx=scene_idx)
    crop = tile.crop((0, 0, 1080, 1920))
    crop.save(out_png, 'PNG')
    return out_png


def _build_grid_tile(W: int, H: int, cell: int, scene_idx: int) -> Image.Image:
    """Build tileable (W + cell*4, H + cell*4) engineering grid for smooth diagonal parallax panning."""
    tw, th = W + cell * 4, H + cell * 4
    img = Image.new('RGBA', (tw, th), (*BG_TOP, 255))
    draw = ImageDraw.Draw(img, 'RGBA')

    for idx_x, x in enumerate(range(0, tw + 1, cell)):
        col = GRID_MAJOR if idx_x % 4 == 0 else GRID_MINOR
        draw.line([(x, 0), (x, th)], fill=(*col, 255), width=2 if idx_x % 4 == 0 else 1)
    for idx_y, y in enumerate(range(0, th + 1, cell)):
        col = GRID_MAJOR if idx_y % 4 == 0 else GRID_MINOR
        draw.line([(0, y), (tw, y)], fill=(*col, 255), width=2 if idx_y % 4 == 0 else 1)

    for x in range(0, tw + 1, cell * 4):
        for y in range(0, th + 1, cell * 4):
            draw.line([(x - 5, y), (x + 5, y)], fill=(184, 245, 0, 75), width=2)
            draw.line([(x, y - 5), (x, y + 5)], fill=(184, 245, 0, 75), width=2)
    return img.convert('RGB')


def _make_lime_stamp_sprite(label: str) -> Image.Image:
    stamp = Image.new('RGBA', (240, 84), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp, 'RGBA')
    fnt = _font('Outfit-Bold.ttf', 30)
    sd.rounded_rectangle([10, 12, 230, 72], radius=16, fill=LIME, outline=(12, 16, 11, 255), width=3)
    tw = sd.textbbox((0, 0), label, font=fnt)[2]
    sd.text(((240 - tw) // 2, 23), label, font=fnt, fill=TEXT_DARK)
    return stamp.rotate(-10, resample=Image.Resampling.BICUBIC, expand=True)


def _make_cursor_sprite() -> Image.Image:
    cur = Image.new('RGBA', (44, 48), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cur, 'RGBA')
    pts = [(4, 4), (4, 36), (14, 27), (22, 42), (28, 39), (20, 24), (34, 24)]
    cd.polygon(pts, fill=TEXT_WHITE, outline=(14, 16, 13, 255), width=3)
    return cur


def _draw_tilted_stamp(canvas: Image.Image, label: str, x: int, y: int) -> None:
    rot = _make_lime_stamp_sprite(label)
    canvas.alpha_composite(rot, (x, y))


def _paste_scaled(canvas: Image.Image, sprite: Image.Image, cx: int, cy: int, scale: float) -> None:
    """Paste sprite centered at (cx, cy) with smooth bilinear scaling."""
    if scale <= 0.04:
        return
    if abs(scale - 1.0) < 0.01:
        canvas.paste(sprite, (cx - sprite.width // 2, cy - sprite.height // 2), sprite)
        return
    nw = max(2, int(sprite.width * scale))
    nh = max(2, int(sprite.height * scale))
    resized = sprite.resize((nw, nh), Image.Resampling.BILINEAR)
    canvas.paste(resized, (cx - nw // 2, cy - nh // 2), resized)


def render_dark_ui_card_png(scene: dict, topic: str, org_name: str, scene_idx: int, out_png: str) -> str:
    """Static high-res (960x1040) frosted glass card render (used for previews & fallback thumbnails)."""
    W, H = 960, 1040
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    _draw_card_at_time(img, scene, topic, org_name, scene_idx, t=2.0, duration=4.0, w_scale=960 / 640.0)
    img.save(out_png, 'PNG')
    return out_png


def _draw_card_at_time(
    canvas: Image.Image,
    scene: dict,
    topic: str,
    org_name: str,
    scene_idx: int,
    t: float,
    duration: float,
    w_scale: float = 1.0,
) -> None:
    """Draw animated UI card cleanly onto `canvas` using keyframed After Effects timelines."""
    # Standalone static render helper (used by render_dark_ui_card_png)
    spr = build_card_compositor(scene, topic, org_name, scene_idx, duration)(t)
    if w_scale != 1.0:
        spr = spr.resize((canvas.width, canvas.height), Image.Resampling.BILINEAR)
    canvas.alpha_composite(spr, (0, 0))


def build_card_compositor(scene: dict, topic: str, org_name: str, scene_idx: int, duration: float):
    """
    Build a fast per-frame AE card sprite renderer `(t_sec) -> RGBA(640, 680)` using cached static shapes
    plus dynamic keyframed springs, sweeping arcs, scrolling viewports, cursor motion & stamp slam.
    """
    CW, CH = 640, 680
    meta = extract_dark_ui_card_meta(scene, topic, org_name, scene_idx)
    f_title = _font('Outfit-Bold.ttf', 28)
    f_head = _font('Poppins-Bold.ttf', 20)
    f_body = _font('Poppins-Medium.ttf', 15)
    f_mono = _font('Poppins-Bold.ttf', 13)
    f_metric = _font('Outfit-Bold.ttf', 48)
    mode = scene_idx % 6

    stamp_spr = _make_lime_stamp_sprite(meta['stamp'])
    cursor_spr = _make_cursor_sprite()

    if mode == 0:
        # Mode 0: Staggered 3x3 Skill Modules Grid + Animated Cursor Click + Stamp Slam
        base = Image.new('RGBA', (CW, CH), (0, 0, 0, 0))
        bd = ImageDraw.Draw(base, 'RGBA')
        bd.rounded_rectangle([24, 58, 616, 634], radius=24, fill=GLASS_FILL, outline=GLASS_BORDER, width=2)
        for i, col in enumerate(((255, 95, 86, 220), (255, 189, 46, 220), (39, 201, 63, 220))):
            bd.ellipse([48 + i * 16, 80, 58 + i * 16, 90], fill=col)
        bd.text((110, 77), meta['slug'], font=f_mono, fill=TEXT_MUTED)
        bd.line([(24, 108), (616, 108)], fill=GLASS_BORDER, width=1)
        bd.text((48, 126), _fit_text(bd, meta['headline'], f_title, 540), font=f_title, fill=TEXT_WHITE)
        bd.text((48, 162), _fit_text(bd, meta['sub_copy'], f_body, 540), font=f_body, fill=TEXT_MUTED)

        # Pre-render the 9 module pill sprites cleanly
        pills = []
        for pi in range(9):
            ps_off = Image.new('RGBA', (174, 114), (0, 0, 0, 0))
            pd = ImageDraw.Draw(ps_off, 'RGBA')
            pd.rounded_rectangle([2, 2, 172, 112], radius=16, fill=(34, 41, 32, 240), outline=(76, 90, 72, 200), width=2)
            pd.ellipse([16, 16, 34, 34], outline=LIME, width=2)
            pd.text((16, 60), _fit_text(pd, meta['chips'][pi], f_head, 142), font=f_head, fill=TEXT_WHITE)

            ps_on = Image.new('RGBA', (174, 114), (0, 0, 0, 0))
            pdo = ImageDraw.Draw(ps_on, 'RGBA')
            pdo.rounded_rectangle([2, 2, 172, 112], radius=16, fill=LIME, outline=LIME, width=2)
            pdo.ellipse([16, 16, 34, 34], outline=TEXT_DARK, width=2)
            pdo.ellipse([21, 21, 29, 29], fill=TEXT_DARK)
            pdo.text((16, 60), _fit_text(pdo, meta['chips'][pi], f_head, 142), font=f_head, fill=TEXT_DARK)
            pills.append((ps_off, ps_on))

        def _render_m0(t: float) -> Image.Image:
            fr = Image.new('RGBA', (CW, CH), (0, 0, 0, 0))
            win_sc = 0.84 + 0.16 * _ease_out_back(_sub_t(t, 0.0, 0.32))
            _paste_scaled(fr, base, CW // 2, CH // 2, win_sc)
            if t < 0.10:
                return fr
            idx_c = 0
            for r in range(3):
                for c in range(3):
                    t_start = 0.12 + idx_c * 0.055
                    p_pill = _sub_t(t, t_start, t_start + 0.24)
                    if p_pill > 0.0:
                        cx = 48 + c * 184 + 87
                        cy = 204 + r * 136 + 57
                        is_center = idx_c == 4
                        clicked = is_center and t >= 1.15
                        sc = _ease_out_back(p_pill)
                        if clicked:
                            bounce = math.sin(min(1.0, (t - 1.15) / 0.25) * math.pi) * 0.08
                            sc = 1.0 - bounce
                        spr_use = pills[idx_c][1] if clicked else pills[idx_c][0]
                        _paste_scaled(fr, spr_use, cx, cy, sc)
                    idx_c += 1

            # Animated vector cursor sweeping from corner -> center module & clicking
            if 0.55 <= t <= 1.65:
                cp = _ease_in_out_cubic(_sub_t(t, 0.55, 1.12))
                cur_x = int(530 + (320 - 530) * cp)
                cur_y = int(580 + (408 - 580) * cp)
                if 1.12 <= t <= 1.28:
                    # Click ripple halo
                    rp = _sub_t(t, 1.12, 1.32)
                    rad = int(12 + 34 * rp)
                    alpha = int(180 * (1.0 - rp))
                    ImageDraw.Draw(fr, 'RGBA').ellipse([320 - rad, 400 - rad, 320 + rad, 400 + rad], outline=(184, 245, 0, alpha), width=3)
                fr.paste(cursor_spr, (cur_x, cur_y), cursor_spr)

            # Stamp slam from large overshoot -> settled corner
            if t >= 1.32:
                sp = _sub_t(t, 1.32, 1.64)
                s_sc = 2.3 - 1.3 * _ease_out_back(sp)
                _paste_scaled(fr, stamp_spr, 515, 76, max(0.85, s_sc))
            return fr

        return _render_m0

    if mode == 1:
        # Mode 1: Dynamic Un-Fanning 3-Card Deck + Sweeping KPI Ring + Live Counting Number + Filling Bars
        side_card = Image.new('RGBA', (320, 470), (0, 0, 0, 0))
        ImageDraw.Draw(side_card, 'RGBA').rounded_rectangle([4, 4, 316, 466], radius=22, fill=GLASS_CARD_DIM, outline=GLASS_BORDER, width=2)
        side_l = side_card.rotate(8, resample=Image.Resampling.BICUBIC, expand=True)
        side_r = side_card.rotate(-8, resample=Image.Resampling.BICUBIC, expand=True)

        hero = Image.new('RGBA', (440, 560), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hero, 'RGBA')
        hd.rounded_rectangle([4, 4, 436, 556], radius=26, fill=GLASS_FILL, outline=LIME, width=3)
        hd.rounded_rectangle([32, 32, 130, 62], radius=15, fill=LIME)
        hd.text((48, 39), f'#{scene_idx + 1:02d} PICK', font=f_mono, fill=TEXT_DARK)
        hd.text((32, 82), _fit_text(hd, meta['headline'], f_title, 375), font=f_title, fill=TEXT_WHITE)
        hd.text((32, 118), _fit_text(hd, meta['sub_copy'], f_body, 375), font=f_body, fill=TEXT_MUTED)
        for bi in range(3):
            by = 328 + bi * 70
            hd.text((32, by), meta['chips'][bi].upper(), font=f_mono, fill=TEXT_WHITE)
            hd.rounded_rectangle([32, by + 24, 404, by + 44], radius=10, fill=(38, 46, 36, 240))

        def _render_m1(t: float) -> Image.Image:
            fr = Image.new('RGBA', (CW, CH), (0, 0, 0, 0))
            fan_p = _ease_out_back(_sub_t(t, 0.12, 0.52))
            if fan_p > 0.02:
                off = int(128 * fan_p)
                fr.paste(side_l, (CW // 2 - side_l.width // 2 - off, 112), side_l)
                fr.paste(side_r, (CW // 2 - side_r.width // 2 + off, 112), side_r)

            h_sc = 0.78 + 0.22 * _ease_out_back(_sub_t(t, 0.0, 0.34))
            hero_dyn = hero.copy()
            d2 = ImageDraw.Draw(hero_dyn, 'RGBA')

            # Animated KPI count-up + radial ring sweep
            kp = _ease_out_cubic(_sub_t(t, 0.30, 1.30))
            cur_val = meta['metric_val'] * kp
            lbl_val = f'{int(round(cur_val))}{meta["metric_suf"]}' if meta['metric_is_int'] else f'{cur_val:.1f}{meta["metric_suf"]}'
            d2.text((32, 185), lbl_val, font=f_metric, fill=LIME)
            d2.arc([302, 172, 402, 272], start=0, end=360, fill=(52, 62, 50, 210), width=9)
            d2.arc([302, 172, 402, 272], start=-90, end=-90 + int(305 * kp), fill=LIME, width=9)

            # Staggered animated progress bar fills
            for bi, target_pct in enumerate((0.92, 0.78, 0.85)):
                bp = _ease_out_cubic(_sub_t(t, 0.42 + bi * 0.14, 1.15 + bi * 0.14))
                by = 328 + bi * 70
                fill_w = max(12, int(372 * target_pct * bp))
                if bp > 0.01:
                    d2.rounded_rectangle([32, by + 24, 32 + fill_w, by + 44], radius=10, fill=LIME if bi == 0 else (130, 195, 50, 230))

            _paste_scaled(fr, hero_dyn, CW // 2, 340, h_sc)
            return fr

        return _render_m1

    if mode == 2:
        # Mode 2: hooks.json Tile Matrix — Rows Wave-In & Selected Cells Light Up Sequentially
        win = Image.new('RGBA', (CW, CH), (0, 0, 0, 0))
        wd = ImageDraw.Draw(win, 'RGBA')
        wd.rounded_rectangle([24, 58, 616, 634], radius=24, fill=GLASS_FILL, outline=GLASS_BORDER, width=2)
        wd.text((52, 80), meta['slug'], font=f_head, fill=TEXT_WHITE)
        wd.line([(24, 122), (616, 122)], fill=GLASS_BORDER, width=1)
        wd.text((52, 138), _fit_text(wd, meta['headline'], f_title, 536), font=f_title, fill=LIME)

        lit_order = [1, 6, 10, (scene_idx * 3 + 5) % 16, 14]
        tiles = []
        for ci in range(16):
            t_off = Image.new('RGBA', (126, 90), (0, 0, 0, 0))
            tdo = ImageDraw.Draw(t_off, 'RGBA')
            tdo.rounded_rectangle([2, 2, 124, 88], radius=14, fill=(32, 38, 30, 240), outline=(66, 78, 62, 190), width=2)
            tdo.text((14, 12), f'#{ci + 1:02d}', font=f_head, fill=LIME)
            tdo.text((14, 48), meta['chips'][ci % len(meta['chips'])].replace('/', '')[:8], font=f_body, fill=TEXT_MUTED)

            t_lit = Image.new('RGBA', (126, 90), (0, 0, 0, 0))
            tdl = ImageDraw.Draw(t_lit, 'RGBA')
            tdl.rounded_rectangle([2, 2, 124, 88], radius=14, fill=LIME, outline=LIME, width=2)
            tdl.text((14, 12), f'#{ci + 1:02d}', font=f_head, fill=TEXT_DARK)
            tdl.text((14, 48), meta['chips'][ci % len(meta['chips'])].replace('/', '')[:8], font=f_body, fill=TEXT_DARK)
            tiles.append((t_off, t_lit))

        def _render_m2(t: float) -> Image.Image:
            fr = Image.new('RGBA', (CW, CH), (0, 0, 0, 0))
            sc = 0.85 + 0.15 * _ease_out_back(_sub_t(t, 0.0, 0.30))
            wcopy = win.copy()
            d2 = ImageDraw.Draw(wcopy, 'RGBA')
            cnt = min(16, max(1, int(1 + 15 * _ease_out_cubic(_sub_t(t, 0.15, 1.4)))))
            d2.rounded_rectangle([444, 76, 594, 108], radius=16, fill=LIME_SOFT, outline=LIME, width=2)
            d2.text((462, 83), f'{cnt:02d} / 16 SYNCED', font=f_mono, fill=LIME)
            _paste_scaled(fr, wcopy, CW // 2, CH // 2, sc)

            for r in range(4):
                for c in range(4):
                    ci = r * 4 + c
                    p_tile = _sub_t(t, 0.10 + ci * 0.032, 0.30 + ci * 0.032)
                    if p_tile <= 0.0:
                        continue
                    lit_idx = lit_order.index(ci) if ci in lit_order else -1
                    is_lit = lit_idx >= 0 and t >= (0.65 + lit_idx * 0.22)
                    tsc = _ease_out_back(p_tile)
                    if is_lit and t < (0.65 + lit_idx * 0.22 + 0.20):
                        tsc = 1.0 + 0.10 * math.sin(((t - (0.65 + lit_idx * 0.22)) / 0.20) * math.pi)
                    cx = 52 + c * 136 + 63
                    cy = 198 + r * 102 + 45
                    _paste_scaled(fr, tiles[ci][1] if is_lit else tiles[ci][0], cx, cy, tsc)
            return fr

        return _render_m2

    if mode == 3:
        # Mode 3: Spring Slide-Up iPhone + Live Scrolling Content Viewport + Dynamic Highlight Box
        shell = Image.new('RGBA', (356, 624), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shell, 'RGBA')
        sd.rounded_rectangle([4, 4, 352, 620], radius=44, fill=(14, 17, 14, 250), outline=(88, 100, 84, 240), width=4)
        sd.rounded_rectangle([16, 16, 340, 608], radius=34, fill=(20, 24, 19, 255))
        sd.rounded_rectangle([136, 28, 220, 46], radius=9, fill=(6, 8, 6, 255))
        sd.ellipse([36, 74, 82, 120], fill=LIME, outline=TEXT_WHITE, width=2)
        sd.text((46, 85), (org_name or 'AI')[:2].upper(), font=f_head, fill=TEXT_DARK)
        sd.text((94, 78), _fit_text(sd, meta['slug'], f_head, 220), font=f_head, fill=TEXT_WHITE)
        sd.text((94, 104), 'Verified Creator Stack', font=f_body, fill=LIME)

        # Scrollable inner viewport canvas (height 420 -> scrolled cleanly inside 230px window!)
        feed = Image.new('RGBA', (292, 420), (20, 24, 19, 255))
        fd = ImageDraw.Draw(feed, 'RGBA')
        for ri in range(4):
            for ci in range(3):
                tx = ci * 98
                ty = ri * 102
                hl = (ri in (0, 1) and ci == 1)
                fd.rounded_rectangle([tx, ty, tx + 90, ty + 92], radius=12, fill=(34, 42, 32, 245), outline=LIME if hl else GLASS_BORDER, width=2 if hl else 1)
                fd.text((tx + 10, ty + 62), meta['chips'][(ri * 3 + ci) % len(meta['chips'])][:7], font=f_mono, fill=LIME if hl else TEXT_MUTED)

        badge = Image.new('RGBA', (168, 52), (0, 0, 0, 0))
        ImageDraw.Draw(badge, 'RGBA').rounded_rectangle([2, 2, 166, 50], radius=24, fill=LIME, outline=TEXT_DARK, width=2)
        ImageDraw.Draw(badge, 'RGBA').text((20, 14), f'{meta["metric"]} REACH', font=f_mono, fill=TEXT_DARK)

        def _render_m3(t: float) -> Image.Image:
            fr = Image.new('RGBA', (CW, CH), (0, 0, 0, 0))
            sp = _ease_out_back(_sub_t(t, 0.0, 0.42))
            phone = shell.copy()
            pd = ImageDraw.Draw(phone, 'RGBA')

            # Animated Figma highlight box drawing open left -> right around bio banner
            box_p = _ease_out_cubic(_sub_t(t, 0.28, 0.72))
            if box_p > 0.02:
                bw = int(288 * box_p)
                pd.rounded_rectangle([34, 142, 34 + bw, 254], radius=14, fill=LIME_SOFT, outline=LIME, width=2)
                if box_p > 0.65:
                    pd.text((48, 158), _fit_text(pd, meta['headline'], f_title, 260), font=f_title, fill=TEXT_WHITE)
                    pd.text((48, 198), _fit_text(pd, meta['sub_copy'], f_body, 260), font=f_body, fill=LIME)

            # Live smooth feed scroll inside clipped phone screen window
            scroll_y = int(min(180, max(0.0, (t - 0.35) * 48)))
            cropped_feed = feed.crop((0, scroll_y, 292, scroll_y + 230))
            phone.paste(cropped_feed, (32, 354))

            cx = CW // 2
            cy = int(CH // 2 + 120 * (1.0 - sp))
            _paste_scaled(fr, phone, cx, cy, 0.88 + 0.12 * sp)

            if t >= 0.75:
                bp = _ease_out_back(_sub_t(t, 0.75, 1.05))
                _paste_scaled(fr, badge, 495, 118, bp)
            return fr

        return _render_m3

    if mode == 4:
        # Mode 4: Outlier Analytics Bars — Threshold Wipe + Spring-Growing Columns + Floating Metric Pop
        win = Image.new('RGBA', (CW, CH), (0, 0, 0, 0))
        wd = ImageDraw.Draw(win, 'RGBA')
        wd.rounded_rectangle([28, 58, 612, 622], radius=24, fill=GLASS_FILL, outline=GLASS_BORDER, width=2)
        wd.text((58, 84), 'OUTLIER BENCHMARK', font=f_mono, fill=LIME)
        wd.text((58, 112), _fit_text(wd, meta['headline'], f_title, 520), font=f_title, fill=TEXT_WHITE)
        wd.line([(58, 152), (582, 152)], fill=GLASS_BORDER, width=1)

        pill = Image.new('RGBA', (110, 44), (0, 0, 0, 0))
        ImageDraw.Draw(pill, 'RGBA').rounded_rectangle([2, 2, 108, 42], radius=20, fill=TEXT_WHITE)
        ImageDraw.Draw(pill, 'RGBA').text((22, 10), meta['metric'], font=f_head, fill=TEXT_DARK)

        bar_heights = [140, 185, 162, 360, 198]
        base_y = 556

        def _render_m4(t: float) -> Image.Image:
            fr = Image.new('RGBA', (CW, CH), (0, 0, 0, 0))
            w_sc = 0.85 + 0.15 * _ease_out_back(_sub_t(t, 0.0, 0.30))
            wcopy = win.copy()
            d2 = ImageDraw.Draw(wcopy, 'RGBA')

            # Threshold line wipes left -> right
            lp = _ease_out_cubic(_sub_t(t, 0.22, 0.62))
            max_x = int(58 + 520 * lp)
            for dx in range(58, max_x, 18):
                d2.line([(dx, 306), (min(max_x, dx + 9), 306)], fill=(184, 245, 0, 150), width=2)

            # Bars grow cleanly upward with staggered spring easing
            for bi, bh in enumerate(bar_heights):
                bp = _ease_out_back(_sub_t(t, 0.30 + bi * 0.10, 0.90 + bi * 0.10), s=1.35)
                bx = 68 + bi * 106
                is_hero = bi == 3
                cur_h = max(8, int(bh * bp))
                if bp > 0.02:
                    d2.rounded_rectangle(
                        [bx, base_y - cur_h, bx + 78, base_y],
                        radius=14,
                        fill=LIME if is_hero else (46, 54, 44, 240),
                        outline=LIME if is_hero else (76, 90, 72, 180),
                        width=2,
                    )
                d2.text((bx + 8, base_y + 12), meta['chips'][bi][:7], font=f_mono, fill=LIME if is_hero else TEXT_MUTED)

            _paste_scaled(fr, wcopy, CW // 2, CH // 2, w_sc)
            if t >= 0.85:
                pp = _ease_out_back(_sub_t(t, 0.85, 1.15))
                _paste_scaled(fr, pill, 425, 174, pp)
            return fr

        return _render_m4

    # Mode 5: Workflow Nodes — Sequential Slide-In + Glowing Traveling Signal Orbs
    win = Image.new('RGBA', (CW, CH), (0, 0, 0, 0))
    wd = ImageDraw.Draw(win, 'RGBA')
    wd.rounded_rectangle([32, 58, 608, 634], radius=24, fill=GLASS_FILL, outline=GLASS_BORDER, width=2)
    wd.text((64, 84), meta['slug'], font=f_mono, fill=LIME)
    wd.text((64, 112), _fit_text(wd, meta['headline'], f_title, 510), font=f_title, fill=TEXT_WHITE)

    steps = [
        ('01 // INPUT SIGNAL', meta['chips'][0]),
        ('02 // AI ENGINE', meta['headline']),
        ('03 // VIRAL DEPLOY', meta['sub_copy']),
    ]
    node_sprites = []
    for si, (tag, txt) in enumerate(steps):
        n_off = Image.new('RGBA', (496, 102), (0, 0, 0, 0))
        ndo = ImageDraw.Draw(n_off, 'RGBA')
        ndo.rounded_rectangle([2, 2, 494, 100], radius=18, fill=(32, 38, 30, 240), outline=GLASS_BORDER, width=2)
        ndo.text((24, 16), tag, font=f_mono, fill=LIME)
        ndo.text((24, 46), _fit_text(ndo, txt, f_head, 444), font=f_head, fill=TEXT_WHITE)

        n_lit = Image.new('RGBA', (496, 102), (0, 0, 0, 0))
        ndl = ImageDraw.Draw(n_lit, 'RGBA')
        ndl.rounded_rectangle([2, 2, 494, 100], radius=18, fill=LIME, outline=LIME, width=2)
        ndl.text((24, 16), tag, font=f_mono, fill=TEXT_DARK)
        ndl.text((24, 46), _fit_text(ndl, txt, f_head, 444), font=f_head, fill=TEXT_DARK)
        node_sprites.append((n_off, n_lit))

    def _render_m5(t: float) -> Image.Image:
        fr = Image.new('RGBA', (CW, CH), (0, 0, 0, 0))
        w_sc = 0.85 + 0.15 * _ease_out_back(_sub_t(t, 0.0, 0.30))
        _paste_scaled(fr, win, CW // 2, CH // 2, w_sc)
        d2 = ImageDraw.Draw(fr, 'RGBA')

        for si in range(3):
            sy = 216 + si * 150
            if si < 2 and t >= 0.25 + si * 0.45:
                d2.line([(CW // 2, sy + 51), (CW // 2, sy + 148)], fill=GLASS_BORDER, width=4)
                # Traveling glowing acid-lime pulse orb down pipe
                op = _sub_t(t, 0.35 + si * 0.45, 0.75 + si * 0.45)
                if 0.0 < op < 1.0:
                    oy = int((sy + 52) + op * 96)
                    d2.ellipse([CW // 2 - 9, oy - 9, CW // 2 + 9, oy + 9], fill=LIME)

            np = _ease_out_back(_sub_t(t, 0.10 + si * 0.20, 0.38 + si * 0.20))
            if np > 0.02:
                is_lit = (si == 1 and t >= 0.70) or (si == 2 and t >= 1.15)
                _paste_scaled(fr, node_sprites[si][1] if is_lit else node_sprites[si][0], CW // 2, sy, np)

        if t >= 1.30:
            sp = _sub_t(t, 1.30, 1.60)
            _paste_scaled(fr, stamp_spr, 510, 78, max(0.85, 2.2 - 1.2 * _ease_out_back(sp)))
        return fr

    return _render_m5


def _shift_mask(alpha: Image.Image, dx: int, dy: int) -> Image.Image:
    """Shift an L-mode alpha mask without wrapping pixels across edges."""
    shifted = Image.new('L', alpha.size, 0)
    shifted.paste(alpha, (dx, dy))
    return shifted


def _apply_3d_volume(
    sprite: Image.Image,
    key_shift: tuple[int, int] = (-18, -22),
    rim_shift: tuple[int, int] = (10, 6),
    rim_color: tuple[int, int, int, int] = (184, 245, 0, 140),
    blur_radius: float = 16.0,
) -> Image.Image:
    """
    Clip soft 3D key-light gradients, core shadows, and neon studio rim lighting
    inside an RGBA sprite's exact alpha silhouette.
    """
    w, h = sprite.size
    alpha = sprite.getchannel('A')
    out = sprite.copy()

    # Soft bottom-right ambient shadow opposite upper-left studio key light
    shadow_src = Image.new('RGBA', (w, h), (10, 14, 22, 110))
    shifted_alpha = _shift_mask(alpha, -key_shift[0], -key_shift[1])
    inv_alpha = ImageChops.subtract(alpha, shifted_alpha)
    shadow_mask = inv_alpha.filter(ImageFilter.GaussianBlur(blur_radius * 0.7))
    shadow_layer = Image.composite(shadow_src, Image.new('RGBA', (w, h), (0, 0, 0, 0)), shadow_mask)
    shadow_layer.putalpha(ImageChops.multiply(shadow_layer.getchannel('A'), alpha))
    out = Image.alpha_composite(out, shadow_layer)

    # Soft upper-left key-light specular lift
    hi_src = Image.new('RGBA', (w, h), (255, 250, 242, 62))
    hi_shifted = _shift_mask(alpha, key_shift[0] // 2, key_shift[1] // 2)
    hi_edge = ImageChops.subtract(alpha, hi_shifted).filter(ImageFilter.GaussianBlur(blur_radius))
    hi_layer = Image.composite(hi_src, Image.new('RGBA', (w, h), (0, 0, 0, 0)), hi_edge)
    hi_layer.putalpha(ImageChops.multiply(hi_layer.getchannel('A'), alpha))
    out = Image.alpha_composite(out, hi_layer)

    # Sharp studio rim-light accent along right edge only (avoids lighting flat bottom cutoffs)
    rim_src = Image.new('RGBA', (w, h), rim_color)
    rim_shifted = _shift_mask(alpha, -abs(rim_shift[0]), 0)
    rim_mask = ImageChops.subtract(alpha, rim_shifted).filter(ImageFilter.GaussianBlur(max(2.0, blur_radius * 0.25)))
    rim_layer = Image.composite(rim_src, Image.new('RGBA', (w, h), (0, 0, 0, 0)), rim_mask)
    rim_layer.putalpha(ImageChops.multiply(rim_layer.getchannel('A'), alpha))
    return Image.alpha_composite(out, rim_layer)


def _build_avatar_parts(scene_idx: int) -> dict:
    """
    Build 2x-supersampled 3D-shaded stylized tech creator avatar parts (`310x410` target):
      - `torso`: volumetric hoodie with 3D folds, zipper speculars & studio rim glow
      - `heads`: 6 cached `(blink, mouth_lvl 0..2)` volumetric-lit heads w/ LED headphones
      - `arm`: articulated 3D-shaded gesture arm/hand sprite (4 poses)
    """
    skin = (224, 170, 136, 255)
    skin_shadow = (176, 118, 90, 255)
    skin_hi = (252, 214, 188, 120)
    blush = (232, 112, 102, 58)
    hair = (22, 26, 36, 255)
    hair_hi = (78, 94, 124, 125)
    hoodie = (26, 31, 40, 255)
    hoodie_hi = (48, 56, 72, 255)
    headset_metal = (44, 50, 62, 255)
    headset_cushion = (20, 23, 30, 255)
    cyan_rim = (56, 189, 248, 135)
    outline = (14, 18, 26, 210)

    # 1. 3D Torso & Hoodie Volume (620x460 -> 310x230)
    aura = Image.new('RGBA', (620, 460), (0, 0, 0, 0))
    ad_bg = ImageDraw.Draw(aura, 'RGBA')
    ad_bg.ellipse([90, 30, 550, 430], fill=(184, 245, 0, 38))
    ad_bg.ellipse([160, 80, 580, 440], fill=(56, 189, 248, 28))
    aura = aura.filter(ImageFilter.GaussianBlur(28))

    torso_fg = Image.new('RGBA', (620, 460), (0, 0, 0, 0))
    td = ImageDraw.Draw(torso_fg, 'RGBA')
    td.pieslice([48, 106, 592, 680], start=180, end=360, fill=hoodie)
    # Soft chest illumination + sculpted shoulder folds
    td.pieslice([92, 136, 520, 600], start=185, end=345, fill=hoodie_hi)
    td.rounded_rectangle([188, 66, 462, 186], radius=56, fill=hoodie_hi)
    td.rounded_rectangle([212, 84, 438, 174], radius=44, fill=(32, 38, 48, 255))
    # Seamless neck column (shaded by top-to-bottom AO inside collar)
    td.rounded_rectangle([280, -10, 370, 140], radius=38, fill=skin)
    neck_sh = Image.new('RGBA', (620, 460), (0, 0, 0, 0))
    ImageDraw.Draw(neck_sh, 'RGBA').ellipse([272, -16, 378, 72], fill=(120, 74, 52, 135))
    torso_fg = Image.alpha_composite(torso_fg, neck_sh.filter(ImageFilter.GaussianBlur(12)))
    td = ImageDraw.Draw(torso_fg, 'RGBA')
    # Center tech zipper & glowing aglets
    td.line([(325, 168), (325, 456)], fill=(18, 22, 28, 245), width=8)
    td.rounded_rectangle([317, 184, 333, 212], radius=5, fill=LIME)
    td.line([(286, 166), (274, 316)], fill=(205, 214, 210, 235), width=8)
    td.line([(364, 166), (376, 308)], fill=(205, 214, 210, 235), width=8)
    td.rounded_rectangle([264, 306, 284, 336], radius=7, fill=LIME)
    td.rounded_rectangle([366, 298, 386, 328], radius=7, fill=LIME)
    torso_fg = _apply_3d_volume(torso_fg, key_shift=(-22, -24), rim_color=(184, 245, 0, 130), blur_radius=18.0)
    torso = Image.alpha_composite(aura, torso_fg).resize((310, 230), Image.Resampling.LANCZOS)

    # 2. 3D Stylized Head Sprites w/ Volumetric Skin, Eyes, Brows & Studio Headset (420x440 -> 210x220)
    heads = {}
    for blink in (False, True):
        for mouth_lvl in (0, 1, 2):
            hd = Image.new('RGBA', (420, 440), (0, 0, 0, 0))
            d = ImageDraw.Draw(hd, 'RGBA')

            # Back headband arch
            d.arc([64, 22, 356, 260], start=178, end=362, fill=headset_metal, width=22)
            d.arc([74, 28, 346, 246], start=192, end=330, fill=(115, 130, 155, 160), width=7)

            # Ears (tucked cleanly behind studio earcups)
            d.ellipse([76, 186, 124, 268], fill=skin_shadow)
            d.ellipse([296, 186, 344, 268], fill=skin_shadow)

            # Base volumetric face sphere
            d.rounded_rectangle([96, 52, 324, 378], radius=112, fill=skin)

            # Soft blurred subsurface shading layer clipped smoothly onto head
            shade = Image.new('RGBA', (420, 440), (0, 0, 0, 0))
            sd = ImageDraw.Draw(shade, 'RGBA')
            sd.ellipse([112, 72, 266, 222], fill=skin_hi)  # Forehead/upper cheek key highlight
            sd.ellipse([114, 226, 178, 276], fill=blush)   # Warm left cheek subsurface
            sd.ellipse([242, 226, 306, 276], fill=blush)   # Warm right cheek subsurface
            sd.chord([96, 210, 324, 384], start=12, end=168, fill=(150, 96, 72, 95))
            sd.ellipse([196, 206, 222, 260], fill=(255, 226, 204, 115))
            sd.ellipse([184, 316, 236, 342], fill=(154, 100, 76, 70))  # Soft 3D chin shadow
            shade = shade.filter(ImageFilter.GaussianBlur(14))
            shade.putalpha(ImageChops.multiply(shade.getchannel('A'), hd.getchannel('A')))
            hd = Image.alpha_composite(hd, shade)

            # Sculpted 3D stylized wavy hair crown + groomed beard stubble
            hair_layer = Image.new('RGBA', (420, 440), (0, 0, 0, 0))
            hdr = ImageDraw.Draw(hair_layer, 'RGBA')
            hdr.chord([84, 14, 336, 198], start=170, end=375, fill=hair)
            hdr.pieslice([104, 48, 250, 148], start=15, end=185, fill=hair)  # Curved front fringe sweep
            hdr.pieslice([184, 40, 320, 142], start=5, end=175, fill=hair)
            hdr.chord([96, 202, 324, 380], start=8, end=172, fill=hair)
            hdr.rounded_rectangle([96, 130, 118, 264], radius=10, fill=hair)
            hdr.rounded_rectangle([302, 130, 324, 264], radius=10, fill=hair)
            hdr.arc([132, 34, 276, 108], start=198, end=330, fill=hair_hi, width=10)
            hair_layer = _apply_3d_volume(hair_layer, key_shift=(-10, -10), rim_color=cyan_rim, blur_radius=8.0)
            hd = Image.alpha_composite(hd, hair_layer)

            # Clean beard mouth-window cutout
            d = ImageDraw.Draw(hd, 'RGBA')
            d.rounded_rectangle([150, 266, 270, 326], radius=26, fill=skin)

            # Expressive 3D eyebrows (lift dynamically on wide open speech)
            brow_lift = -5 if mouth_lvl == 2 else (-2 if mouth_lvl == 1 else 0)
            d.arc([136, 148 + brow_lift, 194, 184 + brow_lift], start=195, end=345, fill=hair, width=9)
            d.arc([226, 148 + brow_lift, 284, 184 + brow_lift], start=195, end=345, fill=hair, width=9)

            # Volumetric glossy 3D eyes with dual catchlights
            for ex in (166, 254):
                if blink:
                    d.arc([ex - 20, 186, ex + 20, 208], start=10, end=170, fill=outline, width=6)
                else:
                    d.ellipse([ex - 22, 174, ex + 22, 214], fill=(246, 248, 252, 255), outline=(65, 48, 42, 160), width=3)
                    d.chord([ex - 22, 174, ex + 22, 196], start=180, end=360, fill=(195, 198, 212, 150))
                    d.ellipse([ex - 12, 180, ex + 12, 208], fill=(42, 34, 48, 255))
                    d.ellipse([ex - 7, 185, ex + 7, 203], fill=(16, 18, 24, 255))
                    d.ellipse([ex - 6, 181, ex + 1, 190], fill=(255, 255, 255, 255))
                    d.ellipse([ex + 3, 195, ex + 8, 200], fill=(184, 245, 0, 210))

            # Subtle 3D sculpted nose tip
            d.arc([198, 206, 224, 254], start=255, end=80, fill=(148, 94, 70, 190), width=5)

            # Audio-reactive 3D mouth visemes
            if mouth_lvl == 0:
                d.arc([182, 280, 238, 308], start=12, end=168, fill=(122, 54, 52, 240), width=6)
            elif mouth_lvl == 1:
                d.chord([178, 274, 242, 316], start=0, end=180, fill=(116, 28, 38, 255), outline=(146, 68, 66, 210), width=4)
                d.rounded_rectangle([190, 286, 230, 296], radius=4, fill=(250, 250, 255, 255))
            else:
                d.ellipse([176, 272, 244, 326], fill=(104, 22, 32, 255), outline=(146, 68, 66, 210), width=4)
                d.rounded_rectangle([188, 280, 232, 292], radius=4, fill=(250, 250, 255, 255))
                d.chord([190, 304, 230, 326], start=180, end=360, fill=(214, 92, 98, 240))

            # Left & Right 3D Studio Earcups with Neon Acid-Lime LED Ring
            for cx_l, cx_r, led_side in ((52, 106, True), (314, 368, False)):
                d.rounded_rectangle([cx_l, 168, cx_r, 274], radius=24, fill=headset_cushion)
                outer_l = cx_l - 8 if led_side else cx_l + 6
                outer_r = cx_r - 12 if led_side else cx_r + 8
                d.rounded_rectangle([outer_l, 178, outer_r, 264], radius=20, fill=headset_metal, outline=(95, 108, 128, 200), width=3)
                ring_x = outer_l + 7 if led_side else outer_l + 9
                d.arc([ring_x, 192, ring_x + 28, 250], start=0, end=360, fill=LIME, width=4)

            hd = _apply_3d_volume(hd, key_shift=(-14, -18), rim_color=(184, 245, 0, 120), blur_radius=12.0)
            heads[(blink, mouth_lvl)] = hd.resize((210, 220), Image.Resampling.LANCZOS)

    # 3. Articulated 3D-Shaded Forearm/Hand Gesture Sprite (260x340 -> 130x170)
    arm = Image.new('RGBA', (260, 340), (0, 0, 0, 0))
    ad = ImageDraw.Draw(arm, 'RGBA')
    pose = scene_idx % 4
    if pose == 0:
        # Open 4-finger presenter wave / explainer palm
        ad.line([(168, 315), (108, 162)], fill=hoodie_hi, width=56)
        ad.line([(158, 302), (102, 166)], fill=(78, 92, 114, 150), width=20)
        ad.rounded_rectangle([62, 100, 140, 180], radius=26, fill=skin)
        for fx in (67, 86, 105, 123):
            ad.rounded_rectangle([fx, 36, fx + 15, 112], radius=7, fill=skin)
        ad.rounded_rectangle([42, 118, 82, 142], radius=10, fill=skin)
    elif pose == 1:
        # Holographic UI tap w/ glowing lime target rings
        ad.line([(166, 315), (112, 170)], fill=hoodie_hi, width=56)
        ad.line([(156, 302), (106, 174)], fill=(78, 92, 114, 150), width=20)
        ad.ellipse([66, 112, 144, 188], fill=skin)
        ad.rounded_rectangle([70, 44, 94, 130], radius=12, fill=skin)  # Index finger clearly on left side
        ad.rounded_rectangle([98, 96, 120, 140], radius=10, fill=skin_shadow)
        ad.rounded_rectangle([122, 102, 142, 142], radius=10, fill=skin_shadow)
        ad.ellipse([54, 22, 110, 78], outline=LIME, width=4)
    elif pose == 2:
        # Precision two-finger code gesture
        ad.line([(155, 315), (138, 170)], fill=hoodie_hi, width=54)
        ad.line([(146, 304), (130, 175)], fill=(78, 92, 114, 150), width=18)
        ad.rounded_rectangle([96, 104, 172, 172], radius=22, fill=skin)
        ad.rounded_rectangle([104, 52, 126, 118], radius=10, fill=skin)
        ad.rounded_rectangle([130, 48, 152, 118], radius=10, fill=skin)
    else:
        # Expressive presenter gesture with neon cyber arc
        ad.line([(175, 315), (84, 195)], fill=hoodie_hi, width=56)
        ad.line([(164, 302), (78, 198)], fill=(78, 92, 114, 150), width=20)
        ad.ellipse([42, 128, 132, 212], fill=skin)
        ad.arc([22, 110, 74, 172], start=110, end=270, fill=LIME, width=5)
    arm = _apply_3d_volume(arm, key_shift=(-12, -14), rim_color=(184, 245, 0, 115), blur_radius=10.0)
    arm_spr = arm.resize((130, 170), Image.Resampling.LANCZOS)

    return {'torso': torso, 'heads': heads, 'arm': arm_spr}


def render_2d_creator_avatar_png(scene_idx: int, speaking: bool, out_png: str) -> str:
    """Backward-compatible single composite avatar PNG helper (`450x600`)."""
    parts = _build_avatar_parts(scene_idx)
    canvas = Image.new('RGBA', (310, 410), (0, 0, 0, 0))
    canvas.alpha_composite(parts['torso'], (0, 180))
    canvas.alpha_composite(parts['heads'][(False, 1 if speaking else 0)], (55, 8))
    canvas.alpha_composite(parts['arm'], (0, 122))
    canvas.resize((450, 600), Image.Resampling.LANCZOS).save(out_png, 'PNG')
    return out_png


def render_dark_ui_subtitle_png(words: list[str], active_idx: int, out_png: str) -> str:
    """
    Mid-lower-left kinetic bold sans subtitles (1-3 words, NO pill backdrop) with
    bright Neon Acid-Lime (#B8F500) Figma bounding box & corner anchors around the keyword.
    """
    img = Image.new('RGBA', (700, 260), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img, 'RGBA')
    font = _font('Outfit-Bold.ttf', 54)
    space_w = draw.textbbox((0, 0), ' ', font=font)[2]

    lines = []
    cur = []
    cur_w = 0
    for idx, w in enumerate(words):
        w_px = draw.textbbox((0, 0), w, font=font)[2]
        if cur and cur_w + space_w + w_px > 540:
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

    y = 38
    line_h = 86
    for ln in lines:
        x = 24
        for w, is_active, w_px in ln:
            if is_active:
                pad_x, pad_y = 12, 8
                bx0, by0, bx1, by1 = x - pad_x + 8, y - pad_y, x + w_px + pad_x + 8, y + 60 + pad_y
                draw.rectangle([bx0, by0, bx1, by1], fill=(184, 245, 0, 26), outline=LIME, width=3)
                for cx, cy in ((bx0, by0), (bx1, by0), (bx0, by1), (bx1, by1)):
                    draw.rectangle([cx - 5, cy - 5, cx + 5, cy + 5], fill=LIME)
                text_x = x + 8
                advance = w_px + space_w + 22
            else:
                text_x = x
                advance = w_px + space_w + 4
            col = TEXT_WHITE if is_active else (196, 204, 194, 235)
            draw.text((text_x + 2, y + 3), w, font=font, fill=(0, 0, 0, 175))
            draw.text((text_x, y), w, font=font, fill=col)
            x += advance
        y += line_h

    img.save(out_png, 'PNG')
    return out_png


def _extract_voice_envelope(audio_mp3: str, ffmpeg_exe: str, total_frames: int, fps: int = 30) -> list[float]:
    """Decode voice track into per-frame normalized speech energy [0..1] for syllable lip-sync."""
    if audio_mp3 and os.path.exists(audio_mp3) and os.path.getsize(audio_mp3) > 256:
        try:
            proc = subprocess.run(
                [ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error', '-i', audio_mp3, '-f', 's16le', '-ac', '1', '-ar', str(fps), 'pipe:1'],
                capture_output=True,
                timeout=20,
            )
            if proc.returncode == 0 and len(proc.stdout) >= 4:
                n_samp = len(proc.stdout) // 2
                raw = struct.unpack(f'<{n_samp}h', proc.stdout[:n_samp * 2])
                peak = max(1200, max(abs(v) for v in raw))
                env = []
                for f in range(total_frames):
                    i0 = max(0, f - 1)
                    i1 = min(n_samp, f + 2)
                    seg = raw[i0:i1] or (0,)
                    val = max(abs(x) for x in seg) / peak
                    env.append(min(1.0, val))
                return env
        except Exception:
            pass
    # Rhythmic fallback envelope when synthetic test silence is passed
    return [0.5 * (1.0 + math.sin(f * 0.45)) for f in range(total_frames)]


def generate_ui_sfx_wav(duration: float, pop_times: list[float], out_wav: str) -> str:
    """Synthesize subtle After Effects transition whoosh + UI click/stamp pop SFX WAV cleanly in Python."""
    sr = 22050
    n_samples = max(sr, int(round(duration * sr)))
    buf = [0.0] * n_samples
    two_pi = 2.0 * math.pi

    # Opening whip-whoosh sweep (0.00s -> 0.24s)
    whoosh_n = min(n_samples, int(0.24 * sr))
    for i in range(whoosh_n):
        t = i / sr
        env = math.sin(math.pi * (i / max(1, whoosh_n))) ** 1.3
        freq = 95.0 + 360.0 * math.sin(math.pi * (i / max(1, whoosh_n)))
        noise = math.sin(i * 1.93) * math.cos(i * 0.71) * 0.35
        buf[i] += env * 0.16 * (0.65 * math.sin(two_pi * freq * t) + noise)

    # Tactile UI pop/thud markers synced to stamp slam & cursor clicks
    for pt in pop_times:
        start_i = int(round(pt * sr))
        pop_n = int(0.08 * sr)
        for k in range(pop_n):
            idx = start_i + k
            if 0 <= idx < n_samples:
                t = k / sr
                env = math.exp(-t * 48.0)
                f = 520.0 * math.exp(-t * 14.0) + 140.0
                buf[idx] += env * 0.22 * math.sin(two_pi * f * t)

    pcm = bytearray()
    for s in buf:
        v = max(-32767, min(32767, int(s * 32767)))
        pcm += struct.pack('<hh', v, v)
    with wave.open(out_wav, 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(pcm))
    return out_wav


def _build_portrait_medallion(photo_path: str, person_label: str = '') -> Image.Image | None:
    """Create circular Neon Acid-Lime framed subject photo medallion from selected Google Photos person photo."""
    if not photo_path or not os.path.exists(photo_path):
        return None
    try:
        size = 132
        with Image.open(photo_path) as im:
            rgb = im.convert('RGB')
            w, h = rgb.size
            side = min(w, h)
            left = (w - side) // 2
            top = max(0, (h - side) // 4)  # top-weighted crop to frame human faces cleanly
            crop = rgb.crop((left, top, left + side, top + side)).resize((size, size), Image.Resampling.LANCZOS)
        mask = Image.new('L', (size, size), 0)
        ImageDraw.Draw(mask).ellipse([4, 4, size - 4, size - 4], fill=255)
        badge_h = size + (30 if person_label else 8)
        badge = Image.new('RGBA', (max(size, 170), badge_h), (0, 0, 0, 0))
        bx = (badge.width - size) // 2
        bd = ImageDraw.Draw(badge, 'RGBA')
        bd.ellipse([bx, 0, bx + size, size], fill=(14, 18, 13, 240), outline=LIME, width=4)
        badge.paste(crop, (bx, 0), mask)
        if person_label:
            f_tag = _font('Poppins-Bold.ttf', 13)
            lbl = _fit_text(bd, person_label.strip(), f_tag, 156)
            bd.rounded_rectangle([6, size - 10, badge.width - 6, badge_h - 2], radius=12, fill=LIME, outline=TEXT_DARK, width=2)
            tw = bd.textbbox((0, 0), lbl, font=f_tag)[2]
            bd.text(((badge.width - tw) // 2, size - 6), lbl, font=f_tag, fill=TEXT_DARK)
        return badge
    except Exception:
        return None


def render_dark_ui_ae_scene_mp4(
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
    out_clip: str,
    ref_photo_path: str = '',
    person_label: str = '',
) -> tuple[str, bytes]:
    """
    Render a true 30fps keyframed After Effects scene clip (`1080x1920` via crisp 720x1280 LANCZOS pipe)
    with parallax grid, dynamic UI card timeline, audio-synced blinking/gesturing avatar, spring captions & SFX.
    """
    fps = 30
    total_frames = max(30, int(round(duration * fps)))
    W, H = 720, 1280
    cell = 44

    grid_tile = _build_grid_tile(W, H, cell=cell, scene_idx=scene_idx)
    card_at = build_card_compositor(scene, topic_prompt, org_name, scene_idx, duration)
    av_parts = _build_avatar_parts(scene_idx)
    env = _extract_voice_envelope(audio_mp3, ffmpeg_exe, total_frames, fps=fps)

    # Pre-render subtitle sprites cleanly scaled for 720x1280 stage
    cap_items = []
    for p_idx, phr in enumerate(phrases or []):
        wds = phr.get('words') or (phr.get('text') or '').split()
        if not wds:
            continue
        p_full = os.path.join(tmpdir, f'ae_cap_{scene_idx}_{p_idx}.png')
        render_dark_ui_subtitle_png(wds, int(phr.get('active_idx', 0)), p_full)
        with Image.open(p_full).convert('RGBA') as raw_cap:
            spr = raw_cap.resize((466, 174), Image.Resampling.BILINEAR)
        cap_items.append((spr, float(phr['start']), float(phr['end'])))

    sfx_wav = generate_ui_sfx_wav(duration, [0.42, min(duration - 0.3, 1.25)], os.path.join(tmpdir, f'sfx_{scene_idx}.wav'))

    cmd = [
        ffmpeg_exe, '-y', '-hide_banner', '-loglevel', 'error',
        '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(fps), '-i', 'pipe:0',
        '-i', audio_mp3,
        '-i', sfx_wav,
        '-filter_complex',
        '[0:v]scale=1080:1920:flags=lanczos,setsar=1,format=yuv420p[vout];'
        '[1:a]volume=1.0[va];[2:a]volume=0.35[sa];'
        '[va][sa]amix=inputs=2:duration=first:dropout_transition=1[aout]',
        '-map', '[vout]', '-map', '[aout]',
        '-t', f'{duration:.2f}',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19',
        '-c:a', 'aac', '-b:a', '128k', '-ar', '44100', '-ac', '2',
        out_clip,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    # Drain stderr on a thread: if ffmpeg fills the stderr pipe while we block writing
    # frames to stdin, both sides wait forever.
    import threading as _threading
    _stderr_chunks: list[bytes] = []

    def _drain_stderr():
        try:
            for chunk in iter(lambda: proc.stderr.read(4096), b''):
                _stderr_chunks.append(chunk)
                if len(_stderr_chunks) > 64:  # keep only the tail
                    del _stderr_chunks[:32]
        except Exception:
            pass

    _stderr_thread = _threading.Thread(target=_drain_stderr, daemon=True)
    _stderr_thread.start()

    # Eyebrow badge drawn statically into small sprite
    eyebrow = Image.new('RGBA', (320, 34), (0, 0, 0, 0))
    ed = ImageDraw.Draw(eyebrow, 'RGBA')
    ed.ellipse([2, 10, 10, 18], fill=LIME)
    ed.text((18, 4), f'BEAT #{scene_idx + 1:02d}  //  MOTION UI', font=_font('Poppins-Medium.ttf', 15), fill=(184, 245, 0, 210))

    medallion = _build_portrait_medallion(ref_photo_path, person_label=person_label)

    prev_frame_img = None
    mid_preview_idx = max(12, min(total_frames - 2, int(total_frames * 0.45)))

    try:
        for f in range(total_frames):
            t = f / fps
            dx = int(t * 24) % cell
            dy = int(t * 16) % cell
            frame = grid_tile.crop((dx, dy, dx + W, dy + H))

            # Subtle scene entry whip-slide across first 0.14s
            entry_p = _ease_out_cubic(_sub_t(t, 0.0, 0.14))
            whip_y = int((1.0 - entry_p) * 38)

            frame.paste(eyebrow, (46, 72 + whip_y), eyebrow)

            # Animated After Effects UI card stage
            card_spr = card_at(t)
            float_y = int(6 * math.sin(t * 1.9))
            frame.paste(card_spr, (40, 128 + float_y + whip_y), card_spr)

            if medallion is not None and t >= 0.25:
                mp = _ease_out_back(_sub_t(t, 0.25, 0.55))
                _paste_scaled(frame, medallion, 578, 178 + float_y, mp)

            # Articulated, audio-amplitude-synced, blinking 3D-shaded creator avatar at bottom-right
            vol = env[f]
            mouth_lvl = 2 if vol > 0.34 else (1 if vol > 0.10 else 0)
            blink = ((t + scene_idx * 0.4) % 2.7) > 2.58
            breath_y = int(3 * math.sin(t * 2.5))
            arm_y = int(6 * math.sin(t * 3.8 + vol * 1.4))
            head_nod = int(-4 * vol + 2 * math.sin(t * 3.1))
            head_scale = 1.0 + 0.025 * vol
            av_x, av_y = 410, 870 + breath_y
            frame.paste(av_parts['torso'], (av_x, av_y + 180), av_parts['torso'])
            frame.paste(av_parts['arm'], (av_x - 8, av_y + 114 + arm_y), av_parts['arm'])
            _paste_scaled(
                frame,
                av_parts['heads'][(blink, mouth_lvl)],
                av_x + 54 + 105,
                av_y + 118 + head_nod,
                head_scale,
            )

            # Active spring-popped kinetic subtitle beat (mid-lower-left)
            for cap_spr, st, en in cap_items:
                if st <= t <= en:
                    sp = _ease_out_back(_sub_t(t, st, st + 0.13))
                    dy_sub = int((1.0 - _sub_t(t, st, st + 0.13)) * 16)
                    _paste_scaled(frame, cap_spr, 42 + 233, 845 + 87 + dy_sub, sp)
                    break

            if f == mid_preview_idx:
                prev_frame_img = frame.copy()

            proc.stdin.write(frame.tobytes())
    finally:
        if proc.stdin:
            try:
                proc.stdin.close()
            except Exception:
                pass
        try:
            rc = proc.wait(timeout=180)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
            rc = -9
        _stderr_thread.join(timeout=5)
        stderr_out = b''.join(_stderr_chunks).decode('utf-8', errors='replace')
        if rc != 0 or not os.path.exists(out_clip):
            raise RuntimeError(f'AE Dark UI Scene {scene_idx} error: {stderr_out[-300:]}')

    preview_bytes = b''
    if prev_frame_img is not None:
        import io
        buf = io.BytesIO()
        prev_frame_img.resize((360, 640), Image.Resampling.BILINEAR).save(buf, 'JPEG', quality=82)
        preview_bytes = buf.getvalue()
    return out_clip, preview_bytes
