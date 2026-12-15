"""Build the three part covers for the ChatGPT Windows RAM series.

Part 1 keeps the painted cover and only gains a part tag. Parts 2 and 3 keep
its headline and memory layers, clear the browser window and brush, and draw
a new main object in the same palette: two browser tabs for Part 2 and a
bash terminal running Codex for Part 3.

Usage: python scripts/build_chatgpt_covers.py [output-dir]
"""

from pathlib import Path
import random
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "public" / "covers" / "post-chatgpt-windows-ram-memory-layers.png"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "public" / "covers"

W, H = 1672, 941
SS = 2  # supersampling factor for drawn objects

SANS = r"C:\Windows\Fonts\bahnschrift.ttf"
MONO = r"C:\Windows\Fonts\consola.ttf"
MONO_BOLD = r"C:\Windows\Fonts\consolab.ttf"

# Palette sampled from the painted cover.
PAPER = (238, 221, 202)
PAPER_SHADE = (214, 196, 180)
BUBBLE_USER = (228, 209, 192)
BUBBLE_ASST = (216, 197, 179)
BAR = (150, 133, 125)
AVATAR = (129, 111, 108)
TOPBAR = (92, 77, 74)
RUST = (226, 116, 80)
OLIVE = (172, 133, 96)
GREY = (120, 105, 91)
CREAM = (240, 226, 206)
SCREEN = (30, 23, 26)
DIM = (150, 134, 124)
BASH_USER = (160, 184, 112)
BASH_PATH = (118, 170, 186)

# Left edge of the painted browser window; new objects keep it so the
# headline spacing does not change.
WIN_TL = (738, 92)
WIN_BL = (650, 500)

# The old window and brush sit above this edge; the memory layers sit below.
# Measured from the painted cover where the cream window meets the layers.
STRATA_EDGE = [
    (606, 522), (650, 512), (675, 506), (700, 499), (725, 491), (750, 482),
    (775, 477), (800, 474), (825, 470), (850, 464), (875, 458), (900, 452),
    (925, 445), (950, 438), (975, 429), (1000, 422), (1025, 418), (1050, 409),
    (1075, 407), (1100, 400), (1125, 393), (1150, 389), (1175, 381),
    (1200, 376), (1225, 372), (1250, 370), (1275, 352), (1300, 346),
    (1325, 342), (1350, 345), (1375, 342), (1400, 344), (1450, 347),
    (1500, 349), (1550, 350), (1600, 351), (1672, 352),
]


def font(path, size, variation=None):
    face = ImageFont.truetype(path, size)
    if variation:
        face.set_variation_by_name(variation)
    return face


def s(v):
    """Scale a coordinate or tuple to the supersampled layer."""
    if isinstance(v, (tuple, list)):
        return type(v)(x * SS for x in v)
    return v * SS


# ---------------------------------------------------------------- geometry


def perspective_coeffs(dst, src):
    """PIL PERSPECTIVE coefficients that map dst quad points to src points."""
    rows = []
    rhs = []
    for (x, y), (u, v) in zip(dst, src):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        rhs += [u, v]
    return np.linalg.solve(np.array(rows, float), np.array(rhs, float)).tolist()


def place(flat, quad):
    """Warp a flat RGBA drawing onto quad (TL, TR, BR, BL) at 1x scale."""
    fw, fh = flat.size
    big_quad = [s(p) for p in quad]
    coeffs = perspective_coeffs(big_quad, [(0, 0), (fw, 0), (fw, fh), (0, fh)])
    big = flat.transform((W * SS, H * SS), Image.PERSPECTIVE, coeffs, Image.BICUBIC)
    return big.resize((W, H), Image.LANCZOS)


def map_point(quad, fx, fy, fw, fh):
    """Bilinear position of a flat point inside quad (good enough for pins)."""
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = quad
    u, v = fx / fw, fy / fh
    top = (x0 + (x1 - x0) * u, y0 + (y1 - y0) * u)
    bot = (x3 + (x2 - x3) * u, y3 + (y2 - y3) * u)
    return (top[0] + (bot[0] - top[0]) * v, top[1] + (bot[1] - top[1]) * v)


def quad_from(tl, width_vec, height_vec):
    tr = (tl[0] + width_vec[0], tl[1] + width_vec[1])
    bl = (tl[0] + height_vec[0], tl[1] + height_vec[1])
    br = (tr[0] + height_vec[0], tr[1] + height_vec[1])
    return [tl, tr, br, bl]


def jagged(points, seed, amplitude=4, step=4):
    """Resample a polyline and roughen it so it reads as a torn edge.

    A slow wave gives the tear its shape; fine noise and a few notches
    give it the paper fibre.
    """
    rng = random.Random(seed)
    knots = [rng.uniform(-amplitude, amplitude) for _ in range(64)]

    def wave(x):
        k = x / 46.0
        i = int(k) % 63
        t = k - int(k)
        t = t * t * (3 - 2 * t)
        return knots[i] + (knots[i + 1] - knots[i]) * t

    out = []
    for (xa, ya), (xb, yb) in zip(points, points[1:]):
        n = max(1, int(abs(xb - xa) / step))
        for i in range(n):
            t = i / n
            x = xa + (xb - xa) * t
            y = ya + (yb - ya) * t + wave(x) + rng.uniform(-1.4, 1.4)
            if rng.random() < 0.04:
                y += rng.uniform(2, 5)
            out.append((x, y))
    out.append(points[-1])
    return out


def edge_y(x):
    pts = STRATA_EDGE
    if x <= pts[0][0]:
        return pts[0][1]
    for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
        if xa <= x <= xb:
            return ya + (yb - ya) * (x - xa) / (xb - xa)
    return pts[-1][1]


# ---------------------------------------------------------------- textures


def tile_patch(src, box, seed):
    """Fill the canvas with flipped copies of a patch from the painted cover."""
    rng = random.Random(seed)
    patch = src.crop(box)
    pw, ph = patch.size
    out = Image.new("RGB", (W, H))
    for y in range(0, H, ph):
        for x in range(0, W, pw):
            p = patch
            if rng.random() < 0.5:
                p = p.transpose(Image.FLIP_LEFT_RIGHT)
            if rng.random() < 0.5:
                p = p.transpose(Image.FLIP_TOP_BOTTOM)
            out.paste(p, (x, y))
    return out


def grain(img, seed, amount=9.0, specks=0.004):
    """Paper grain and dark specks so flat drawing sits in the painting."""
    rng = np.random.default_rng(seed)
    arr = np.asarray(img).astype(np.float32)
    rgb = arr[..., :3]
    noise = rng.normal(0, 1, rgb.shape[:2]).astype(np.float32)
    noise = np.asarray(
        Image.fromarray(np.clip(noise * 40 + 128, 0, 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(0.8)
        )
    ).astype(np.float32)
    noise = (noise - 128) / 40
    rgb += noise[..., None] * amount
    speck = rng.random(rgb.shape[:2]) < specks
    rgb[speck] *= 0.72
    arr[..., :3] = np.clip(rgb, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), img.mode)


def shade(img, quad_light=0.05):
    """Darken an RGBA layer slightly toward the lower left, like the painting."""
    arr = np.asarray(img).astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    t = np.clip((xx / W) * 0.6 + (1 - yy / H) * 0.4, 0, 1)
    factor = 1 - quad_light * 2 + t * quad_light * 2
    arr[..., :3] *= factor[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")


# ---------------------------------------------------------------- clearing


def clear_region_mask():
    """Area of the old browser window and brush, to the right of the headline."""
    top_left_x = WIN_TL[0] - 8 + (0 - WIN_TL[1]) * (WIN_BL[0] - WIN_TL[0]) / (WIN_BL[1] - WIN_TL[1])
    poly = [(top_left_x, 0), (W, 0)]
    poly += list(reversed(STRATA_EDGE))
    poly += [(WIN_BL[0] - 10, WIN_BL[1] + 8), (WIN_TL[0] - 8, WIN_TL[1])]
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    return mask


def clear_upper_right(canvas, src):
    bg = tile_patch(src, (600, 0, 726, 60), seed=11)
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    gl = Image.new("L", (W, H), 0)
    ImageDraw.Draw(gl).ellipse((980, -380, 2100, 560), fill=120)
    gl = gl.filter(ImageFilter.GaussianBlur(140))
    glow.paste((92, 44, 36), mask=gl)
    bg = Image.composite(glow, bg, gl.point(lambda v: int(v * 0.55)))
    bg = grain(bg, seed=12, amount=4, specks=0.002)
    mask = clear_region_mask().filter(ImageFilter.GaussianBlur(2.5))
    canvas.paste(bg, mask=mask)
    return mask


def drop_shadow(canvas, layer, offset=(-12, 16), blur=18, alpha=0.7):
    a = layer.split()[3].point(lambda v: int(v * alpha))
    sh = Image.new("RGBA", (W, H), (6, 3, 4, 0))
    sh.putalpha(a)
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    moved = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    moved.paste(sh, offset)
    canvas.alpha_composite(moved)


def strata_band(canvas, src, clip_mask, seed):
    """A new torn top layer over the cut, in the painted layers' texture."""
    top = jagged(STRATA_EDGE, seed, amplitude=4.5)
    rng = random.Random(seed + 1)
    bottom = []
    for x, y in STRATA_EDGE:
        thick = 0 if x < 612 else min(40, (x - 606) * 0.9) + rng.uniform(-4, 6)
        bottom.append((x, y + max(10, thick + 26 if x > 640 else thick + 10)))
    bottom = jagged(bottom, seed + 2, amplitude=6)

    # Shadow the object where it tucks under the layer.
    sh = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sh).line([(x, y - 2) for x, y in top], fill=210, width=16)
    sh = sh.filter(ImageFilter.GaussianBlur(9))
    sh = Image.composite(sh, Image.new("L", (W, H), 0), clip_mask)
    canvas.paste((8, 4, 5), mask=sh)

    tex = tile_patch(src, (40, 812, 400, 852), seed=seed + 3)
    tex = Image.blend(tex, Image.new("RGB", (W, H), (46, 36, 36)), 0.35)
    poly = top + list(reversed(bottom))
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).polygon(poly, fill=255)
    m = m.filter(ImageFilter.GaussianBlur(0.6))

    # Soft shadow under the band onto the layer below.
    under = Image.new("L", (W, H), 0)
    ImageDraw.Draw(under).line(bottom, fill=150, width=10)
    under = under.filter(ImageFilter.GaussianBlur(7))
    canvas.paste((6, 3, 4), (0, 6), mask=under)

    canvas.paste(tex, mask=m)

    rim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    # Lit paper edge, uneven in strength like the painted layers.
    for (xa, ya), (xb, yb) in zip(top, top[1:]):
        a = rng.randrange(120, 230)
        rd.line([(xa, ya), (xb, yb)], fill=(156, 128, 110, a), width=3)
    rd.line([(x, y + 3) for x, y in top], fill=(92, 72, 64, 120), width=2)
    for _ in range(140):
        x, y = top[rng.randrange(len(top))]
        y += rng.uniform(4, 34)
        r = rng.choice([0.7, 1.0, 1.4, 2.0])
        rd.ellipse((x - r, y - r, x + r, y + r), fill=(150, 124, 108, rng.randrange(30, 110)))
    rim = rim.filter(ImageFilter.GaussianBlur(0.5))
    canvas.alpha_composite(rim)


# ---------------------------------------------------------------- objects


def rounded(d, box, r, fill=None, outline=None, width=1):
    d.rounded_rectangle([s(v) for v in box], radius=s(r), fill=fill, outline=outline, width=s(width) if outline else 0)


def bars(d, x, y, widths, color, h=12, gap=16):
    for i, w in enumerate(widths):
        rounded(d, (x, y + i * (h + gap), x + w, y + i * (h + gap) + h), h / 2, fill=color)


def browser_flat(fw, fh, ghost=False):
    """A browser window in the cover's style, drawn flat at SS scale."""
    img = Image.new("RGBA", (s(fw), s(fh)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    rounded(d, (0, 0, fw, fh), 16, fill=PAPER + (255,))
    rounded(d, (0, 0, fw, 44), 16, fill=TOPBAR + (255,))
    d.rectangle([s(0), s(28), s(fw), s(44)], fill=TOPBAR + (255,))
    for i, c in enumerate((RUST, OLIVE, GREY)):
        cx, cy = 26 + i * 24, 22
        d.ellipse([s(cx - 7), s(cy - 7), s(cx + 7), s(cy + 7)], fill=c + (255,))
    # Active tab.
    tab = (104, 10, 270, 44)
    rounded(d, tab, 10, fill=PAPER + (255,))
    d.rectangle([s(104), s(30), s(270), s(44)], fill=PAPER + (255,))
    d.ellipse([s(118), s(20), s(132), s(34)], fill=AVATAR + (255,))
    rounded(d, (142, 23, 236, 31), 4, fill=BAR + (255,))
    return img, d


def build_part2(canvas, src):
    clip = clear_upper_right(canvas, src)

    # Open tab, kept: same left edge as the painted window, narrower.
    height_vec = (WIN_BL[0] - WIN_TL[0], WIN_BL[1] - WIN_TL[1])
    left_quad = quad_from(WIN_TL, (452, -56), height_vec)
    fw, fh = 452, 420
    flat, d = browser_flat(fw, fh)
    # Prompt.
    rounded(d, (26, 72, 318, 150), 18, fill=BUBBLE_USER + (255,))
    d.polygon([s((44, 146)), s((44, 172)), s((70, 146))], fill=BUBBLE_USER + (255,))
    d.ellipse([s(44), s(91), s(84), s(131)], fill=AVATAR + (255,))
    bars(d, 102, 95, [180, 96], BAR + (255,), h=11, gap=11)
    # Answer.
    rounded(d, (26, 196, 430, 336), 18, fill=BUBBLE_ASST + (255,))
    d.ellipse([s(44), s(238), s(88), s(282)], fill=AVATAR + (255,))
    d.ellipse([s(54), s(248), s(78), s(272)], fill=BUBBLE_ASST + (255,))
    bars(d, 110, 222, [292, 270, 196], BAR + (255,), h=12, gap=17)
    # The join: one thread through the prompt and the answer.
    thread = [(64, 131), (64, 166), (64, 238)]
    d.line([s(p) for p in thread], fill=RUST + (255,), width=s(5), joint="curve")
    for cx, cy in ((64, 111), (64, 260)):
        d.ellipse([s(cx - 9), s(cy - 9), s(cx + 9), s(cy + 9)], fill=RUST + (255,))
    rounded(d, (40, 157, 120, 177), 10, fill=RUST + (255,))
    rounded(d, (52, 164, 108, 170), 3, fill=PAPER + (255,))

    left = grain(place(flat, left_quad), seed=21)
    left = shade(left)
    left.putalpha(Image.composite(left.split()[3], Image.new("L", (W, H), 0), clip))
    drop_shadow(canvas, left)
    canvas.alpha_composite(left)

    # Closed tab: an outline only, with its answer falling out of it.
    ghost_quad = quad_from((1262, 40), (366, -45), (-66, 300))
    gw, gh = 366, 306
    g = Image.new("RGBA", (s(gw), s(gh)), (0, 0, 0, 0))
    gd = ImageDraw.Draw(g)
    line = CREAM + (165,)
    faint = CREAM + (70,)

    def dashed_rect(box, r, color, dash=14, gap=10, width=3):
        x0, y0, x1, y1 = box
        segs = []
        x = x0 + r
        while x < x1 - r:
            segs.append(((x, y0), (min(x + dash, x1 - r), y0)))
            segs.append(((x, y1), (min(x + dash, x1 - r), y1)))
            x += dash + gap
        y = y0 + r
        while y < y1 - r:
            segs.append(((x0, y), (x0, min(y + dash, y1 - r))))
            segs.append(((x1, y), (x1, min(y + dash, y1 - r))))
            y += dash + gap
        for a, b in segs:
            gd.line([s(a), s(b)], fill=color, width=s(width))
        for cx, cy, start in ((x0 + r, y0 + r, 180), (x1 - r, y0 + r, 270), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90)):
            gd.arc([s(cx - r), s(cy - r), s(cx + r), s(cy + r)], start, start + 90, fill=color, width=s(width))

    dashed_rect((2, 2, gw - 2, gh - 2), 14, line)
    gd.line([s((2, 42)), s((gw - 2, 42))], fill=faint, width=s(2))
    for i in range(3):
        cx, cy = 24 + i * 22, 22
        gd.ellipse([s(cx - 6), s(cy - 6), s(cx + 6), s(cy + 6)], outline=faint, width=s(2))
    # The closed tab, crossed out.
    dashed_rect((96, 10, 236, 42), 8, line, dash=10, gap=7, width=2)
    cx, cy = 214, 26
    gd.line([s((cx - 7, cy - 7)), s((cx + 7, cy + 7))], fill=RUST + (240,), width=s(4))
    gd.line([s((cx - 7, cy + 7)), s((cx + 7, cy - 7))], fill=RUST + (240,), width=s(4))
    # Prompt outline and an empty answer outline.
    dashed_rect((22, 64, 262, 128), 16, faint, dash=9, gap=8, width=2)
    gd.ellipse([s(36), s(80), s(68), s(112)], outline=faint, width=s(2))
    dashed_rect((22, 160, 344, 270), 16, faint, dash=9, gap=8, width=2)

    ghost = place(g, ghost_quad)
    ghost.putalpha(Image.composite(ghost.split()[3], Image.new("L", (W, H), 0), clip))
    canvas.alpha_composite(ghost)

    strata_band(canvas, src, clip, seed=31)

    # Answer fragments drifting down into the layers, with no thread.
    frags = [
        (1372, 230, 150, -8, 235), (1440, 276, 118, 4, 225), (1356, 318, 96, -15, 210),
        (1488, 366, 128, 13, 195), (1404, 412, 70, -22, 180), (1572, 428, 84, -18, 170),
        (1470, 488, 108, 24, 150), (1606, 540, 66, 8, 130), (1530, 600, 54, -30, 110),
        (1630, 660, 40, 18, 90),
    ]
    for i, (x, y, w, ang, a) in enumerate(frags):
        fh_ = 13
        piece = Image.new("RGBA", (s(w + 20), s(fh_ + 20)), (0, 0, 0, 0))
        pd = ImageDraw.Draw(piece)
        pd.rounded_rectangle([s(10), s(10), s(10 + w), s(10 + fh_)], radius=s(fh_ / 2), fill=CREAM + (a,))
        piece = piece.rotate(ang, resample=Image.BICUBIC, expand=True)
        piece = piece.resize((piece.width // SS, piece.height // SS), Image.LANCZOS)
        if i > 5:
            piece = piece.filter(ImageFilter.GaussianBlur(0.4 + (i - 5) * 0.25))
        piece = grain(piece, seed=40 + i, amount=7)
        sh = Image.new("RGBA", piece.size, (5, 2, 3, 0))
        sh.putalpha(piece.split()[3].point(lambda v: int(v * 0.6)))
        sh = sh.filter(ImageFilter.GaussianBlur(4))
        canvas.alpha_composite(sh, (int(x - piece.width / 2) - 4, int(y - piece.height / 2) + 6))
        canvas.alpha_composite(piece, (int(x - piece.width / 2), int(y - piece.height / 2)))


def build_part3(canvas, src):
    clip = clear_upper_right(canvas, src)

    height_vec = (WIN_BL[0] - WIN_TL[0], WIN_BL[1] - WIN_TL[1])
    quad = quad_from(WIN_TL, (812, -98), height_vec)
    fw, fh = 812, 420
    img = Image.new("RGBA", (s(fw), s(fh)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # A bash terminal window: traffic lights and a centred user@host title.
    rounded(d, (0, 0, fw, fh), 18, fill=PAPER + (255,))
    rounded(d, (0, 0, fw, 46), 18, fill=PAPER_SHADE + (255,))
    d.rectangle([s(0), s(30), s(fw), s(46)], fill=PAPER_SHADE + (255,))
    for i, c in enumerate((RUST, OLIVE, GREY)):
        cx, cy = 28 + i * 24, 23
        d.ellipse([s(cx - 7), s(cy - 7), s(cx + 7), s(cy + 7)], fill=c + (255,))
    title_font = font(MONO_BOLD, s(17))
    title = "tarok@lab: ~/case"
    tw = title_font.getlength(title)
    d.text((s(fw / 2) - tw / 2, s(13)), title, font=title_font, fill=(112, 96, 90, 255))

    rounded(d, (12, 46, fw - 12, fh - 12), 8, fill=SCREEN + (255,))
    d.rectangle([s(12), s(46), s(fw - 12), s(60)], fill=SCREEN + (255,))

    mono = font(MONO, s(22))
    mono_b = font(MONO_BOLD, s(22))
    x0 = 40

    def spans(x, y, parts):
        # Draw coloured runs of monospace text on one line.
        for text, face, color in parts:
            d.text((s(x), s(y)), text, font=face, fill=color + (255,))
            x += face.getlength(text) / SS
        return x

    def chevron(y_mid):
        # Centre the prompt glyph on a line's midline.
        l, t, r, b = mono_b.getbbox("›")
        d.text((s(x0) - l, s(y_mid) - (t + b) / 2), "›", font=mono_b, fill=RUST + (255,))

    # The bash prompt that starts Codex.
    spans(x0, 68, [
        ("tarok@lab", mono_b, BASH_USER),
        (":", mono_b, CREAM),
        ("~/case", mono_b, BASH_PATH),
        ("$ ", mono_b, CREAM),
        ("codex", mono, CREAM),
    ])
    # Codex header box.
    d.rounded_rectangle([s(x0), s(106), s(x0 + 300), s(166)], radius=s(8),
                        outline=DIM + (200,), width=s(2))
    spans(x0 + 18, 116, [(">_ ", mono_b, RUST), ("codex", mono_b, CREAM)])
    rounded(d, (x0 + 18, 148, x0 + 214, 156), 4, fill=DIM + (190,))
    # Prompt line.
    chevron(195)
    rounded(d, (x0 + 30, 192, x0 + 330, 204), 6, fill=CREAM + (255,))
    # Response lines.
    d.ellipse([s(x0 + 3), s(237), s(x0 + 13), s(247)], fill=DIM + (255,))
    for i, w in enumerate((560, 520, 430)):
        rounded(d, (x0 + 30, 236 + i * 30, x0 + 30 + w, 248 + i * 30), 6, fill=(176, 158, 146, 255))
    # Fresh prompt with the cursor.
    chevron(349)
    d.rectangle([s(x0 + 30), s(339), s(x0 + 44), s(365)], fill=RUST + (255,))

    term = grain(place(img, quad), seed=51)
    term = shade(term)
    term.putalpha(Image.composite(term.split()[3], Image.new("L", (W, H), 0), clip))
    drop_shadow(canvas, term)
    canvas.alpha_composite(term)

    strata_band(canvas, src, clip, seed=61)


# ---------------------------------------------------------------- tag


def part_tag(canvas, part, label):
    d = ImageDraw.Draw(canvas)
    face = font(SANS, 17, "SemiLight")
    tracking = 5.2
    x, y = 56, 527

    def spaced(text, color):
        nonlocal x
        for ch in text:
            d.text((x, y), ch, font=face, fill=color)
            x += face.getlength(ch) + tracking

    spaced(f"PART {part}", RUST)
    x += 12
    spaced("/", RUST)
    x += 12
    spaced(label, (236, 224, 204))


def main():
    src = Image.open(SRC).convert("RGB")
    OUT.mkdir(parents=True, exist_ok=True)

    parts = [
        (1, "BROWSER RECONSTRUCTION", None),
        (2, "BROWSER STATE CHANGES", build_part2),
        (3, "NATIVE CODEX CLI", build_part3),
    ]
    for part, label, build in parts:
        canvas = src.convert("RGBA")
        if build:
            build(canvas, src)
        part_tag(canvas, part, label)
        out = OUT / f"post-chatgpt-ram-part{part}.png"
        canvas.convert("RGB").save(out, optimize=True)
        print(out)


if __name__ == "__main__":
    main()
