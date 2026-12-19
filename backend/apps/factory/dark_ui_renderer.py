"""
Procedural 9:16 Dark Tech Engineering Grid + Neon Acid-Lime UI Motion Cards +
Persistent 2D Cartoon Creator Avatar + Figma Vector-Box Kinetic Subtitle renderer
for the `dark_ui_avatar` Viral IG Explainer Reel style.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS_DIR = Path(__file__).resolve().parent.parent / 'ai_images' / 'fonts'

# Core palette matching @dan.ai.telugu engineering-grid aesthetic
BG_TOP = (13, 15, 12)
BG_BOTTOM = (20, 24, 18)
GRID_MINOR = (28, 34, 26)
GRID_MAJOR = (40, 49, 36)
LIME = (184, 245, 0, 255)
LIME_SOFT = (184, 245, 0, 32)
LIME_GLOW = (184, 245, 0, 52)
GLASS_FILL = (22, 26, 21, 228)
GLASS_CARD_DIM = (26, 31, 25, 210)
GLASS_BORDER = (62, 74, 58, 200)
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

    # Extract meaningful content words for chips & fallback headline
    tokens = []
    seen = set()
    for word in re.findall(r'[A-Za-z0-9][A-Za-z0-9+\-]*', f'{raw_ed} {narration} {raw_topic}'):
        lw = word.lower()
        if len(lw) >= 3 and lw not in STOPWORDS and lw not in seen:
            seen.add(lw)
            tokens.append(word[:15])

    headline = raw_ed or ' '.join(narration.split()[:4]).strip(' .,!?:;') or 'System Architecture'
    if len(headline) > 32:
        headline = ' '.join(headline.split()[:4])

    slug_base = (tokens[0] if tokens else 'system').lower()
    slug_names = [
        f'/{slug_base}.skills',
        'hooks.json',
        f'@{slug_base}.dev',
        f'{slug_base}/analytics',
        'workflow.pipeline',
        'reach_outliers.v2',
    ]

    # Pick explicit number from narration/title if available, otherwise clean benchmark
    num_match = re.search(r'(\d+(?:\.\d+)?\s*(?:%|x|X|min|hr|K|M|\+))', f'{raw_ed} {narration}')
    benchmarks = ['96%', '3.4x', '+340%', '2.8x', '99.2%', '24/7']
    metric = num_match.group(1).replace(' ', '') if num_match else benchmarks[scene_idx % len(benchmarks)]

    stamps = ['VIRAL', 'ACTIVE', 'PLANNED', 'SYNCED', 'READY', 'SCALE']
    chips = [f'/{t.lower()}' for t in tokens[:9]]
    defaults = ['/hooks', '/script', '/growth', '/ai-core', '/speed', '/scale', '/data', '/reach', '/deploy']
    for d in defaults:
        if len(chips) >= 9:
            break
        if d not in chips:
            chips.append(d)

    sub_copy = narration[:54].strip()
    if len(narration) > 54:
        sub_copy = sub_copy.rsplit(' ', 1)[0] + '...'

    return {
        'slug': slug_names[scene_idx % len(slug_names)],
        'headline': headline,
        'sub_copy': sub_copy or 'Optimized workflow architecture',
        'metric': metric,
        'stamp': stamps[scene_idx % len(stamps)],
        'chips': chips[:9],
    }


def render_dark_ui_grid_bg(out_png: str, scene_idx: int) -> str:
    """1080x1920 dark matte engineering grid canvas with subtle neon lime ambient glow."""
    img = Image.new('RGBA', (1080, 1920), (*BG_TOP, 255))
    draw = ImageDraw.Draw(img, 'RGBA')

    # Vertical charcoal gradient
    for y in range(0, 1920, 8):
        t = y / 1920.0
        col = tuple(int(BG_TOP[k] * (1 - t) + BG_BOTTOM[k] * t) for k in range(3)) + (255,)
        draw.rectangle([0, y, 1080, y + 8], fill=col)

    # Minor and major architectural grid lines
    step = 64
    for idx_x, x in enumerate(range(0, 1081, step)):
        col = GRID_MAJOR if idx_x % 4 == 0 else GRID_MINOR
        draw.line([(x, 0), (x, 1920)], fill=(*col, 255), width=2 if idx_x % 4 == 0 else 1)
    for idx_y, y in enumerate(range(0, 1921, step)):
        col = GRID_MAJOR if idx_y % 4 == 0 else GRID_MINOR
        draw.line([(0, y), (1080, y)], fill=(*col, 255), width=2 if idx_y % 4 == 0 else 1)

    # Precision crosshairs on major grid nodes
    for x in range(0, 1081, step * 4):
        for y in range(0, 1921, step * 4):
            draw.line([(x - 7, y), (x + 7, y)], fill=(184, 245, 0, 75), width=2)
            draw.line([(x, y - 7), (x, y + 7)], fill=(184, 245, 0, 75), width=2)

    # Soft radial neon-lime stage backlight & bottom-right avatar rim glow
    glow = Image.new('RGBA', (1080, 1920), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow, 'RGBA')
    cx, cy = 540, 620
    for r, a in ((460, 12), (340, 18), (220, 24)):
        gdraw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(184, 245, 0, a))
    ax, ay = 860, 1660
    for r, a in ((310, 14), (210, 22)):
        gdraw.ellipse([ax - r, ay - r, ax + r, ay + r], fill=(184, 245, 0, a))
    img = Image.alpha_composite(img, glow)

    # Decorative perimeter HUD vector accents shifted subtly per scene
    d2 = ImageDraw.Draw(img, 'RGBA')
    ring_x = 120 + (scene_idx * 47) % 160
    ring_y = 148 + (scene_idx * 23) % 70
    d2.ellipse([ring_x, ring_y, ring_x + 26, ring_y + 26], outline=(184, 245, 0, 110), width=2)
    d2.ellipse([910 - (scene_idx * 31) % 90, 1080, 932 - (scene_idx * 31) % 90, 1102], outline=(255, 255, 255, 70), width=2)

    # Top tiny status eyebrow bar inside safe margin
    mono_sm = _font('Poppins-Medium.ttf', 22)
    d2.ellipse([76, 112, 88, 124], fill=LIME)
    d2.text((100, 103), f'BEAT #{scene_idx + 1:02d}  //  DARK UI ENGINE', font=mono_sm, fill=(184, 245, 0, 195))

    img.convert('RGB').save(out_png, 'PNG')
    return out_png


def _draw_tilted_stamp(canvas: Image.Image, label: str, x: int, y: int) -> None:
    """Draw @dan.ai.telugu style tilted neon-lime PLANNED/VIRAL pill badge."""
    stamp = Image.new('RGBA', (320, 110), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp, 'RGBA')
    fnt = _font('Outfit-Bold.ttf', 40)
    sd.rounded_rectangle([14, 16, 306, 94], radius=22, fill=LIME, outline=(12, 16, 11, 255), width=4)
    tw = sd.textbbox((0, 0), label, font=fnt)[2]
    sd.text(((320 - tw) // 2, 31), label, font=fnt, fill=TEXT_DARK)
    rot = stamp.rotate(-10, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(rot, (x, y))


def render_dark_ui_card_png(scene: dict, topic: str, org_name: str, scene_idx: int, out_png: str) -> str:
    """
    Render crisp 2x supersampled (1920x2080 -> 960x1040) upper-stage frosted glass UI motion card
    rotating cleanly through 6 @dan.ai.telugu archetypes.
    """
    W, H = 1920, 2080
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img, 'RGBA')
    meta = extract_dark_ui_card_meta(scene, topic, org_name, scene_idx)

    f_title = _font('Outfit-Bold.ttf', 74)
    f_head = _font('Poppins-Bold.ttf', 52)
    f_body = _font('Poppins-Medium.ttf', 38)
    f_mono = _font('Poppins-Bold.ttf', 34)
    f_metric = _font('Outfit-Bold.ttf', 132)

    mode = scene_idx % 6

    if mode == 0:
        # Archetype 0: Skill Modules Grid + Tilted Acid-Lime Stamp
        draw.rounded_rectangle([90, 180, 1830, 1840], radius=56, fill=GLASS_FILL, outline=GLASS_BORDER, width=4)
        for i, col in enumerate(((255, 95, 86, 220), (255, 189, 46, 220), (39, 201, 63, 220))):
            draw.ellipse([160 + i * 44, 244, 186 + i * 44, 270], fill=col)
        draw.text((330, 236), meta['slug'], font=f_mono, fill=TEXT_MUTED)
        draw.line([(90, 320), (1830, 320)], fill=GLASS_BORDER, width=2)
        draw.text((160, 370), _fit_text(draw, meta['headline'], f_title, 1520), font=f_title, fill=TEXT_WHITE)
        draw.text((160, 472), _fit_text(draw, meta['sub_copy'], f_body, 1520), font=f_body, fill=TEXT_MUTED)

        # 3x3 frosted skill/module grid with center pill lit in Neon Acid-Lime
        cols_x = [160, 700, 1240]
        rows_y = [600, 960, 1320]
        idx_c = 0
        for r in rows_y:
            for c in cols_x:
                active = idx_c == 4
                fill_c = LIME if active else (34, 41, 32, 235)
                bord_c = LIME if active else (76, 90, 72, 180)
                t_col = TEXT_DARK if active else TEXT_WHITE
                draw.rounded_rectangle([c, r, c + 500, r + 290], radius=38, fill=fill_c, outline=bord_c, width=4)
                draw.ellipse([c + 42, r + 42, c + 88, r + 88], outline=TEXT_DARK if active else LIME, width=5)
                if active:
                    draw.ellipse([c + 56, r + 56, c + 74, r + 74], fill=TEXT_DARK)
                lbl = _fit_text(draw, meta['chips'][idx_c], f_head, 420)
                draw.text((c + 42, r + 150), lbl, font=f_head, fill=t_col)
                idx_c += 1
        _draw_tilted_stamp(img, meta['stamp'], 1310, 74)

    elif mode == 1:
        # Archetype 1: Fanned 3-Card Insights Deck (Background tilted + Foreground Lime-bordered Hero Card)
        back_l = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(back_l, 'RGBA').rounded_rectangle([160, 320, 1080, 1680], radius=52, fill=GLASS_CARD_DIM, outline=GLASS_BORDER, width=4)
        img.alpha_composite(back_l.rotate(7, center=(580, 1050), resample=Image.Resampling.BICUBIC))

        back_r = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(back_r, 'RGBA').rounded_rectangle([840, 320, 1760, 1680], radius=52, fill=GLASS_CARD_DIM, outline=GLASS_BORDER, width=4)
        img.alpha_composite(back_r.rotate(-7, center=(1340, 1050), resample=Image.Resampling.BICUBIC))

        draw = ImageDraw.Draw(img, 'RGBA')
        draw.rounded_rectangle([320, 220, 1600, 1820], radius=58, fill=GLASS_FILL, outline=LIME, width=6)
        draw.rounded_rectangle([400, 300, 650, 382], radius=40, fill=LIME)
        draw.text((442, 319), f"#{scene_idx + 1:02d} PICK", font=f_mono, fill=TEXT_DARK)
        draw.text((400, 440), _fit_text(draw, meta['headline'], f_title, 1120), font=f_title, fill=TEXT_WHITE)
        draw.text((400, 542), _fit_text(draw, meta['sub_copy'], f_body, 1120), font=f_body, fill=TEXT_MUTED)

        # Big glowing KPI number + radial score arc
        draw.text((400, 670), meta['metric'], font=f_metric, fill=LIME)
        draw.arc([1240, 630, 1500, 890], start=0, end=360, fill=(52, 62, 50, 200), width=22)
        draw.arc([1240, 630, 1500, 890], start=-90, end=215, fill=LIME, width=22)

        # 3 crisp score progress rows
        for bi, bar_pct in enumerate((0.92, 0.78, 0.85)):
            by = 1040 + bi * 210
            draw.text((400, by), meta['chips'][bi].upper(), font=f_mono, fill=TEXT_WHITE)
            draw.rounded_rectangle([400, by + 64, 1500, by + 114], radius=24, fill=(38, 46, 36, 235))
            draw.rounded_rectangle([400, by + 64, 400 + int(1100 * bar_pct), by + 114], radius=24, fill=LIME if bi == 0 else (130, 195, 50, 220))

    elif mode == 2:
        # Archetype 2: Dark hooks.json Highlighted 4x4 Matrix
        draw.rounded_rectangle([90, 180, 1830, 1840], radius=56, fill=GLASS_FILL, outline=GLASS_BORDER, width=4)
        draw.text((170, 244), meta['slug'], font=f_head, fill=TEXT_WHITE)
        draw.rounded_rectangle([1320, 232, 1750, 316], radius=42, fill=LIME_SOFT, outline=LIME, width=3)
        draw.text((1370, 253), '16 / 16 SYNCED', font=f_mono, fill=LIME)
        draw.line([(90, 360), (1830, 360)], fill=GLASS_BORDER, width=2)
        draw.text((170, 410), _fit_text(draw, meta['headline'], f_title, 1540), font=f_title, fill=LIME)

        lit_cells = {1, 6, 10, (scene_idx * 3 + 5) % 16}
        cell_i = 0
        for r in range(4):
            for c in range(4):
                x0 = 170 + c * 405
                y0 = 580 + r * 295
                is_lit = cell_i in lit_cells
                draw.rounded_rectangle(
                    [x0, y0, x0 + 365, y0 + 250],
                    radius=34,
                    fill=LIME if is_lit else (32, 38, 30, 235),
                    outline=LIME if is_lit else (66, 78, 62, 180),
                    width=4,
                )
                draw.text((x0 + 34, y0 + 32), f'#{cell_i + 1:02d}', font=f_head, fill=TEXT_DARK if is_lit else LIME)
                chip_txt = meta['chips'][cell_i % len(meta['chips'])].replace('/', '')[:9]
                draw.text((x0 + 34, y0 + 135), chip_txt, font=f_body, fill=TEXT_DARK if is_lit else TEXT_MUTED)
                cell_i += 1

    elif mode == 3:
        # Archetype 3: Sleek Centered Dark iPhone Mockup with Acid-Lime Callout Box
        px0, py0, px1, py1 = 440, 120, 1480, 1920
        draw.rounded_rectangle([px0, py0, px1, py1], radius=120, fill=(14, 17, 14, 248), outline=(88, 100, 84, 235), width=10)
        draw.rounded_rectangle([px0 + 36, py0 + 36, px1 - 36, py1 - 36], radius=92, fill=(20, 24, 19, 255))
        # Dynamic island notch
        draw.rounded_rectangle([830, py0 + 74, 1090, py0 + 128], radius=27, fill=(6, 8, 6, 255))

        # Creator profile row
        draw.ellipse([540, 320, 680, 460], fill=LIME, outline=TEXT_WHITE, width=4)
        draw.text((572, 355), (org_name or 'AI')[:2].upper(), font=f_head, fill=TEXT_DARK)
        draw.text((715, 338), _fit_text(draw, meta['slug'], f_head, 680), font=f_head, fill=TEXT_WHITE)
        draw.text((715, 412), 'Verified Creator Stack', font=f_body, fill=LIME)

        # Figma-highlighted Neon Lime bio/hook box
        draw.rounded_rectangle([540, 520, 1380, 840], radius=34, fill=LIME_SOFT, outline=LIME, width=5)
        draw.rectangle([528, 508, 552, 532], fill=LIME)
        draw.rectangle([1368, 508, 1392, 532], fill=LIME)
        draw.text((585, 570), _fit_text(draw, meta['headline'], f_title, 750), font=f_title, fill=TEXT_WHITE)
        draw.text((585, 675), _fit_text(draw, meta['sub_copy'], f_body, 750), font=f_body, fill=LIME)

        # KPI strip
        for ki, (kl, kv) in enumerate(((meta['metric'], 'IMPACT'), ('24/7', 'ENGINE'), ('#01', 'RANK'))):
            kx = 540 + ki * 290
            draw.rounded_rectangle([kx, 900, kx + 260, 1090], radius=28, fill=(31, 37, 29, 240), outline=GLASS_BORDER, width=2)
            draw.text((kx + 30, 932), kv, font=_font('Poppins-Bold.ttf', 28), fill=TEXT_MUTED)
            draw.text((kx + 30, 985), kl, font=f_head, fill=LIME if ki == 0 else TEXT_WHITE)

        # 3x2 dark gallery feed tiles inside phone
        for ri in range(2):
            for ci in range(3):
                tx = 540 + ci * 290
                ty = 1150 + ri * 310
                hl = (ri == 0 and ci == 1)
                draw.rounded_rectangle([tx, ty, tx + 260, ty + 275], radius=26, fill=(34, 42, 32, 240), outline=LIME if hl else GLASS_BORDER, width=4 if hl else 2)
                draw.text((tx + 24, ty + 185), meta['chips'][(ri * 3 + ci) % len(meta['chips'])][:8], font=_font('Poppins-Bold.ttf', 30), fill=LIME if hl else TEXT_MUTED)

    elif mode == 4:
        # Archetype 4: Outlier Analytics Benchmark Bar Chart
        draw.rounded_rectangle([100, 180, 1820, 1820], radius=56, fill=GLASS_FILL, outline=GLASS_BORDER, width=4)
        draw.text((180, 250), 'OUTLIER BENCHMARK', font=f_mono, fill=LIME)
        draw.text((180, 325), _fit_text(draw, meta['headline'], f_title, 1520), font=f_title, fill=TEXT_WHITE)
        draw.line([(180, 445), (1740, 445)], fill=GLASS_BORDER, width=2)

        # Dashed baseline benchmark line
        for dx in range(180, 1740, 44):
            draw.line([(dx, 920), (dx + 22, 920)], fill=(184, 245, 0, 140), width=4)

        bar_heights = [390, 520, 460, 1080, 560]
        base_y = 1640
        for bi, bh in enumerate(bar_heights):
            bx = 220 + bi * 310
            is_hero = bi == 3
            draw.rounded_rectangle(
                [bx, base_y - bh, bx + 220, base_y],
                radius=34,
                fill=LIME if is_hero else (46, 54, 44, 235),
                outline=LIME if is_hero else (76, 90, 72, 160),
                width=4,
            )
            if is_hero:
                draw.rounded_rectangle([bx - 15, base_y - bh - 125, bx + 235, base_y - bh - 30], radius=45, fill=TEXT_WHITE)
                draw.text((bx + 36, base_y - bh - 104), meta['metric'], font=f_head, fill=TEXT_DARK)
            draw.text((bx + 30, base_y + 32), meta['chips'][bi][:7], font=f_mono, fill=LIME if is_hero else TEXT_MUTED)

    else:
        # Archetype 5: Connected 3-Step Workflow Node Pipeline
        draw.rounded_rectangle([120, 180, 1800, 1840], radius=56, fill=GLASS_FILL, outline=GLASS_BORDER, width=4)
        draw.text((200, 250), meta['slug'], font=f_mono, fill=LIME)
        draw.text((200, 325), _fit_text(draw, meta['headline'], f_title, 1500), font=f_title, fill=TEXT_WHITE)

        steps = [
            ('01 // INPUT SIGNAL', meta['chips'][0], False),
            ('02 // AI ENGINE ACTIVE', meta['headline'], True),
            ('03 // VIRAL DEPLOY', meta['sub_copy'], False),
        ]
        for si, (tag, txt, is_act) in enumerate(steps):
            sy = 510 + si * 430
            if si < 2:
                draw.line([(960, sy + 270), (960, sy + 430)], fill=LIME, width=8)
                draw.polygon([(940, sy + 395), (980, sy + 395), (960, sy + 428)], fill=LIME)
            draw.rounded_rectangle(
                [240, sy, 1680, sy + 275],
                radius=44,
                fill=LIME if is_act else (32, 38, 30, 240),
                outline=LIME if is_act else GLASS_BORDER,
                width=5,
            )
            draw.text((310, sy + 42), tag, font=f_mono, fill=TEXT_DARK if is_act else LIME)
            draw.text((310, sy + 122), _fit_text(draw, txt, f_head, 1280), font=f_head, fill=TEXT_DARK if is_act else TEXT_WHITE)
        _draw_tilted_stamp(img, meta['stamp'], 1280, 90)

    out_im = img.resize((960, 1040), Image.Resampling.LANCZOS)
    out_im.save(out_png, 'PNG')
    return out_png


def render_2d_creator_avatar_png(scene_idx: int, speaking: bool, out_png: str) -> str:
    """
    2x supersampled flat-vector bearded creator cartoon avatar in dark hoodie with
    4 expressive gesture poses and talking mouth lip-sync states.
    """
    W, H = 900, 1200
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, 'RGBA')

    skin = (224, 172, 138, 255)
    skin_shadow = (196, 142, 108, 255)
    hair = (24, 27, 34, 255)
    hoodie = (30, 35, 42, 255)
    hoodie_hi = (45, 52, 62, 255)
    outline = (14, 16, 20, 255)

    # Soft subtle lime rim halo behind shoulders
    for r, a in ((320, 16), (220, 26)):
        d.ellipse([480 - r, 780 - r, 480 + r, 780 + r], fill=(184, 245, 0, a))

    # Hoodie torso + hood collar
    d.pieslice([110, 680, 890, 1520], start=180, end=360, fill=hoodie, outline=outline, width=10)
    d.rounded_rectangle([300, 635, 670, 795], radius=68, fill=hoodie_hi, outline=outline, width=8)
    # Hoodie drawstrings with subtle neon lime tips
    d.line([(425, 760), (415, 960)], fill=(180, 190, 185, 220), width=10)
    d.line([(545, 760), (555, 950)], fill=(180, 190, 185, 220), width=10)
    d.rounded_rectangle([404, 945, 426, 982], radius=8, fill=LIME)
    d.rounded_rectangle([544, 935, 566, 972], radius=8, fill=LIME)

    # Neck
    d.rounded_rectangle([422, 550, 548, 705], radius=45, fill=skin_shadow, outline=outline, width=8)

    # Ears
    d.ellipse([305, 360, 365, 465], fill=skin_shadow, outline=outline, width=7)
    d.ellipse([605, 360, 665, 465], fill=skin_shadow, outline=outline, width=7)

    # Head shape
    d.rounded_rectangle([332, 195, 638, 605], radius=145, fill=skin, outline=outline, width=9)

    # Stylish dark top hair sweep
    d.chord([320, 130, 650, 365], start=170, end=375, fill=hair, outline=outline, width=8)
    d.polygon([(350, 235), (470, 145), (610, 195), (625, 285), (455, 255)], fill=hair)

    # Crisp dark sculpted beard + jaw contour + sideburns
    d.chord([332, 365, 638, 610], start=5, end=175, fill=hair, outline=outline, width=7)
    d.rounded_rectangle([332, 285, 362, 465], radius=12, fill=hair)
    d.rounded_rectangle([608, 285, 638, 465], radius=12, fill=hair)
    d.rounded_rectangle([402, 462, 568, 528], radius=32, fill=skin)

    # Confident dark brows + expressive eyes
    d.arc([388, 308, 458, 355], start=195, end=345, fill=hair, width=10)
    d.arc([508, 308, 578, 355], start=195, end=345, fill=hair, width=10)
    for ex in (425, 542):
        d.ellipse([ex - 26, 344, ex + 26, 390], fill=(255, 255, 255, 255), outline=outline, width=5)
        d.ellipse([ex - 13, 352, ex + 13, 382], fill=(28, 30, 38, 255))
        d.ellipse([ex - 4, 357, ex + 5, 366], fill=(255, 255, 255, 255))

    # Nose bridge
    d.arc([466, 378, 502, 444], start=250, end=85, fill=outline, width=6)

    # Animated lip-sync mouth state
    if speaking:
        d.chord([440, 468, 530, 524], start=0, end=180, fill=(135, 36, 46, 255), outline=outline, width=6)
        d.rectangle([455, 488, 515, 502], fill=(255, 255, 255, 255))
    else:
        d.arc([448, 474, 522, 512], start=10, end=170, fill=outline, width=7)

    # 4 Distinct Hand Gesture Poses
    pose = scene_idx % 4
    if pose == 0:
        # Pointing index upward toward the UI card
        d.line([(295, 845), (210, 625)], fill=hoodie_hi, width=74)
        d.ellipse([160, 545, 260, 650], fill=skin, outline=outline, width=7)
        d.rounded_rectangle([188, 435, 224, 565], radius=18, fill=skin, outline=outline, width=7)
    elif pose == 1:
        # Holding 4 fingers up cleanly (signature explainer beat)
        d.line([(295, 835), (220, 610)], fill=hoodie_hi, width=74)
        d.rounded_rectangle([155, 535, 262, 645], radius=34, fill=skin, outline=outline, width=7)
        for fx in (162, 188, 214, 240):
            d.rounded_rectangle([fx, 445, fx + 22, 548], radius=11, fill=skin, outline=outline, width=6)
    elif pose == 2:
        # Hand touching beard thoughtfully (chin-think)
        d.line([(295, 845), (345, 630)], fill=hoodie_hi, width=72)
        d.rounded_rectangle([325, 535, 422, 625], radius=28, fill=skin, outline=outline, width=7)
        d.rounded_rectangle([365, 478, 396, 560], radius=14, fill=skin, outline=outline, width=6)
    else:
        # Open presenting palm gesturing toward kinetic captions on the left
        d.line([(285, 860), (155, 695)], fill=hoodie_hi, width=74)
        d.ellipse([96, 610, 214, 718], fill=skin, outline=outline, width=7)
        d.arc([78, 592, 140, 668], start=110, end=270, fill=LIME, width=6)

    out_im = img.resize((450, 600), Image.Resampling.LANCZOS)
    out_im.save(out_png, 'PNG')
    return out_png


def render_dark_ui_subtitle_png(words: list[str], active_idx: int, out_png: str) -> str:
    """
    Mid-lower-left kinetic bold sans subtitles (1-3 words, NO pill backdrop) with
    a bright Neon Acid-Lime (#B8F500) Figma bounding box & corner anchors around the keyword.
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
        if cur and cur_w + space_w + w_px > 560:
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
                # Figma-style 4 corner selection anchors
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
