"""Build the browser-cache series covers: a hand-drawn lab notebook page on a desk at night.

Run:  python scripts/build_cache_covers.py [--spec extra-covers.json] [--only FILE]

The built-in spec holds the published post. A spec file can add covers in the
same shape (file, part, hook, sub, figure). A figure is a list of drawing steps
(rect, line, ellipse, text, ...) in one of six inks, drawn with a small seeded
hand wobble. Everything is drawn with Pillow and numpy from fonts that ship with
Windows. There are no photos or generated images, and the seeds come from the
part number, so the same spec always gives the same image.
"""

import argparse
import json
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "public" / "covers"
W, H = 1672, 941
FONTS = Path(r"C:\Windows\Fonts")
YY, XX = np.mgrid[0:H, 0:W].astype(np.float32)

PAPER = (247, 244, 234)
GRID = (150, 190, 222)
MARGIN = (222, 110, 110)
TITLE = (28, 30, 46)
RED = (206, 40, 40)
DESK = (70, 44, 30)
PEN = {"line": (30, 52, 150), "acc": (206, 40, 40), "lab": (24, 34, 104)}  # blue ballpoint, red pen, labels
HIGHLIGHTER = (255, 222, 54)   # ink "fa"
PENCIL = (96, 98, 112)         # ink "fb", hatched
RED_HATCH = (204, 60, 66)      # ink "fc", hatched
HAND = {"line": 0.9, "acc": 1.1, "fa": 1.4, "fb": 1.0, "fc": 1.0}  # wobble per ink; "lab" stays straight
ROLES = {"big": ("segoeprb.ttf", 0.82), "label": ("segoeprb.ttf", 0.78),
         "mono": ("segoepr.ttf", 0.84), "small": ("segoepr.ttf", 0.82)}   # Segoe Print

COVERS = [
    {
        "file": "post-chrome-http-cache.png",
        "part": 1,
        "hook": ["A 200", "THAT NEVER", "REACHED", "THE SERVER"],
        "sub": "INSIDE CHROME'S HTTP CACHE",
        "figure": [  # the browser gets its 200 from the disk cache, and the server sees no request
            {"op": "rect", "b": [880, 190, 1110, 350]},
            {"op": "line", "pts": [[880, 226], [1110, 226]], "w": 2.5},
            {"op": "text", "xy": [995, 166], "t": "BROWSER", "role": "label", "size": 24},
            {"op": "text", "xy": [995, 292], "t": "200", "role": "big", "size": 92},
            {"op": "ellipse", "b": [880, 574, 1110, 626]},
            {"op": "line", "pts": [[880, 600], [880, 790]]},
            {"op": "line", "pts": [[1110, 600], [1110, 790]]},
            {"op": "ellipse", "b": [880, 764, 1110, 816], "a0": 0, "a1": 180},
            {"op": "text", "xy": [995, 706], "t": "DISK CACHE", "role": "big", "size": 40, "ink": "acc"},
            {"op": "line", "pts": [[1110, 270], [1240, 270], [1240, 690], [1146, 690]], "ink": "acc", "w": 5},
            {"op": "head", "tip": [1116, 690], "frm": [1150, 690], "size": 26, "ink": "acc"},
            {"op": "line", "pts": [[1240, 270], [1336, 270]], "w": 2.5, "dash": [10, 8]},
            {"op": "line", "pts": [[1272, 252], [1304, 288]], "ink": "acc", "w": 5},
            {"op": "line", "pts": [[1304, 252], [1272, 288]], "ink": "acc", "w": 5},
            {"op": "rect", "b": [1344, 200, 1464, 242], "w": 2.5},
            {"op": "rect", "b": [1344, 252, 1464, 294], "w": 2.5},
            {"op": "rect", "b": [1344, 304, 1464, 346], "w": 2.5},
            {"op": "text", "xy": [1404, 382], "t": "SERVER", "role": "label", "size": 24},
            {"op": "text", "xy": [1404, 414], "t": "0 REQUESTS", "role": "label", "size": 24, "ink": "acc"},
            {"op": "dot", "p": [1110, 640], "r": 5},
            {"op": "line", "pts": [[1110, 640], [1290, 560]], "w": 2},
            {"op": "text", "xy": [1298, 560], "t": "max-age=600", "role": "mono", "size": 24, "anchor": "lm"},
            {"op": "dim", "x0": 880, "x1": 1110, "y": 852, "label": "10 REQUESTS, 0 B"},
        ],
    },
]


# ------------------------------------------------------------------ helpers
def font(name, size, var=None):
    f = ImageFont.truetype(str(FONTS / name), size)
    if var:
        f.set_variation_by_name(var)
    return f


def tracked(d, xy, text, f, fill, track):
    x, y = xy
    for c in text:
        d.text((x, y), c, font=f, fill=fill)
        b = f.getbbox("n" if c == " " else c)
        x += b[2] - b[0] + track
    return x


def grid_noise(seed, cell, aspect=1.0):
    r = np.random.default_rng(seed)
    cw, ch = max(1, int(cell * aspect)), cell
    w, h = W // cw + 4, H // ch + 4
    small = Image.fromarray((r.random((h, w)) * 255).astype(np.uint8))
    big = small.resize((w * cw, h * ch), Image.BICUBIC)
    return np.asarray(big.crop((cw, ch, cw + W, ch + H)), np.float32) / 255


def fbm(seed, cells=(300, 120, 48, 16, 6), weights=(.38, .26, .17, .11, .08), aspect=1.0):
    a = sum(w * grid_noise(seed + i * 17, c, aspect) for i, (c, w) in enumerate(zip(cells, weights)))
    return a / sum(weights)


def blur(m, r):
    return np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)), np.float32) / 255


def shift(m, dx, dy):
    out = np.zeros_like(m)
    h, w = m.shape
    xs, xd = (0, dx) if dx >= 0 else (-dx, 0)
    ys, yd = (0, dy) if dy >= 0 else (-dy, 0)
    out[yd:h - ys if ys else h, xd:w - xs if xs else w] = m[ys:h - yd if yd else h, xs:w - xd if xd else w]
    return out


def radial(cx, cy, rx, ry):
    return np.clip(1 - np.hypot((XX - cx) / rx, (YY - cy) / ry), 0, 1)


def hatch(m, step, angle, width, wobble, seed):
    """Pen hatching inside mask m: parallel strokes `step` px apart, slightly wavy."""
    u = XX * math.cos(angle) + YY * math.sin(angle)
    u = u + wobble * (grid_noise(seed, 40) - 0.5) * step
    d = np.abs((u % step) - step / 2)
    return np.clip(width / 2 - d + 0.5, 0, 1) * np.clip(m * 1.4, 0, 1)


def multiply(a, m, col, alpha=1.0):
    m = np.clip(m * alpha, 0, 1)[..., None]
    return a * (1 - m * (1 - np.array(col, np.float32)[None, None, :] / 255))


def over(a, rgba):
    arr = np.asarray(rgba, np.float32)
    m = arr[..., 3:4] / 255
    return a * (1 - m) + arr[..., :3] * m


def smooth(fn):
    """Draw with fn(draw, k) at 2x on a clear layer, then shrink: anti-aliased RGBA."""
    L = Image.new("RGBA", (W * 2, H * 2), (0, 0, 0, 0))
    fn(ImageDraw.Draw(L), 2)
    return L.resize((W, H), Image.LANCZOS)


def bez(p0, p1, p2, p3, n=60):
    return [tuple((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t ** 2 * c + t ** 3 * e
                  for a, b, c, e in zip(p0, p1, p2, p3)) for t in (i / n for i in range(n + 1))]


# ------------------------------------------------------------------ the drawing
class Fig:
    """Six grayscale ink masks drawn at 2x. Lines get a seeded hand wobble per ink."""

    def __init__(self, seed):
        self.m = {k: Image.new("L", (W * 2, H * 2), 0) for k in ("line", "acc", "fa", "fb", "fc", "lab")}
        self.g = {k: ImageDraw.Draw(v) for k, v in self.m.items()}
        self.r = random.Random(seed)
        self.fades = []

    def wob(self, pts, ink, closed=False):
        h = HAND.get(ink, 0)
        if closed:
            pts = list(pts) + [pts[0]]
        if not h:
            return pts
        out = []
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            L = math.dist((x0, y0), (x1, y1)) or 1
            n, nx, ny = max(2, int(L / 10)), -(y1 - y0) / L, (x1 - x0) / L
            ph, fr = self.r.uniform(0, 6.3), self.r.uniform(0.7, 1.6)
            amp = h * min(1.0, L / 160) * 2.2
            for i in range(n):
                t = i / n
                o = amp * math.sin(t * math.pi * fr + ph) + self.r.uniform(-.3, .3) * h
                out.append((x0 + (x1 - x0) * t + nx * o, y0 + (y1 - y0) * t + ny * o))
        out.append(pts[-1])
        return out

    def line(self, pts, ink="line", w=3, dash=None, closed=False):
        P, g = self.wob(pts, ink, closed), self.g[ink]
        if not dash:
            g.line([(x * 2, y * 2) for x, y in P], fill=255, width=max(1, int(w * 2)), joint="curve")
            return
        on, off = dash
        acc, draw = 0, True
        for (x0, y0), (x1, y1) in zip(P, P[1:]):
            L, t = math.dist((x0, y0), (x1, y1)), 0
            while t < L:
                step = min((on if draw else off) - acc, L - t)
                a, b = t / L, (t + step) / L
                if draw:
                    g.line((2 * (x0 + (x1 - x0) * a), 2 * (y0 + (y1 - y0) * a),
                            2 * (x0 + (x1 - x0) * b), 2 * (y0 + (y1 - y0) * b)), fill=255, width=int(w * 2))
                acc += step
                t += step
                if acc >= (on if draw else off) - 1e-6:
                    acc, draw = 0, not draw

    def rect(self, b, ink="line", w=3):
        self.line([(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])], ink, w, closed=True)

    def ticks(self, x0, x1, step, y0, y1, ink="line", w=1):
        for x in range(x0, x1, step):
            self.line([(x, y0), (x, y1)], ink, w)

    def fill(self, pts, ink, val=255):
        self.g[ink].polygon([(x * 2, y * 2) for x, y in self.wob(pts, ink, True)], fill=val)

    def frect(self, b, ink, val=255):
        self.fill([(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])], ink, val)

    @staticmethod
    def ell_pts(b, a0=0, a1=360, n=90):
        cx, cy, rx, ry = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, (b[2] - b[0]) / 2, (b[3] - b[1]) / 2
        return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                 cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]

    def ellipse(self, b, ink="line", w=3, a0=0, a1=360):
        self.line(self.ell_pts(b, a0, a1), ink, w)

    def fell(self, b, ink, val=255):
        self.fill(self.ell_pts(b)[:-1], ink, val)

    def head(self, tip, frm, size, ink="line"):
        a = math.atan2(tip[1] - frm[1], tip[0] - frm[0])
        self.g[ink].polygon([(2 * tip[0], 2 * tip[1]),
                             (2 * (tip[0] - size * math.cos(a - 0.42)), 2 * (tip[1] - size * math.sin(a - 0.42))),
                             (2 * (tip[0] - size * math.cos(a + 0.42)), 2 * (tip[1] - size * math.sin(a + 0.42)))], fill=255)

    def curve(self, pts, ink="line", w=3, tip=None, head=22):
        P = bez(*pts)
        self.line(P, ink, w)
        if tip:
            self.head(tip, P[-4], head, ink)

    def dot(self, p, r, ink="line"):
        self.g[ink].ellipse((2 * (p[0] - r), 2 * (p[1] - r), 2 * (p[0] + r), 2 * (p[1] + r)), fill=255)

    def text(self, xy, t, role, size, ink="line", anchor="mm"):
        name, scale = ROLES[role]
        self.g[ink].text((xy[0] * 2, xy[1] * 2), t, font=font(name, int(size * scale * 2)), fill=255, anchor=anchor)

    def dim(self, x0, x1, y, label, ink="line"):
        self.line([(x0, y), (x1, y)], ink, 2)
        for x in (x0, x1):
            self.line([(x, y - 12), (x, y + 12)], ink, 2)
        self.head((x0, y), (x0 + 20, y), 14, ink)
        self.head((x1, y), (x1 - 20, y), 14, ink)
        self.text(((x0 + x1) / 2, y - 10), label, "small", 20, ink, "mb")

    def fade(self, ink, y0, y1, lo):
        """Lighten an ink toward the top: `lo` at y0, full at y1."""
        self.fades.append((ink, y0, y1, lo))

    def masks(self):
        M = {k: np.asarray(v.resize((W, H), Image.LANCZOS), np.float32) / 255 for k, v in self.m.items()}
        for ink, y0, y1, lo in self.fades:
            M[ink] *= np.clip(lo + (1 - lo) * (YY - y0) / (y1 - y0), 0, 1)
        return M


def title(im, spec):
    """Kicker, the headline fitted in Segoe Print, and the PART n / subtitle line."""
    d, x, sq, lead = ImageDraw.Draw(im), 176, 0.94, 1.06
    k = font("bahnschrift.ttf", 23, "SemiBold")
    xx = tracked(d, (x + 4, 66), "BROWSER FORENSICS", k, TITLE, 8)
    xx = tracked(d, (xx + 12, 66), "/", k, RED, 8)
    tracked(d, (xx + 12, 66), "RESEARCH", k, TITLE, 8)
    lines, s = spec["hook"], 210
    while s > 50:
        f = font("segoeprb.ttf", s)
        b = f.getbbox("H")
        cap = b[3] - b[1]
        if max(sum(f.getlength(c) for c in l) * sq for l in lines) <= 600 and cap * (lead * (len(lines) - 1) + 1) <= 600:
            break
        s -= 3
    f = font("segoeprb.ttf", s)
    b = f.getbbox("H")
    cap = b[3] - b[1]
    step, y = int(cap * lead), 128
    for l in lines:
        L = Image.new("L", (int(sum(f.getlength(c) for c in l) + 60), int(s * 1.5)), 0)
        g, xx = ImageDraw.Draw(L), 10
        for c in l:
            g.text((xx, 0), c, font=f, fill=255)
            xx += f.getlength(c)
        L = L.resize((max(1, int(L.width * sq)), L.height), Image.LANCZOS)
        im.paste(Image.new("RGB", L.size, TITLE), (x - int(10 * sq), y - b[1]), L)
        y += step
    s2 = font("bahnschrift.ttf", 22, "SemiBold")
    y = y - step + cap + 34
    xx = tracked(d, (x + 4, y), f"PART {spec['part']}", s2, RED, 5)
    xx = tracked(d, (xx + 10, y), "/", s2, RED, 5)
    tracked(d, (xx + 12, y), spec["sub"], s2, TITLE, 5)


def page(spec):
    """Graph paper with a red margin, the figure in pen, pencil and highlighter, then the title."""
    n = spec["part"]
    a = np.array(PAPER, np.float32)[None, None, :] * (1 + 0.12 * (fbm(1900 + n) - 0.5))[..., None]
    a = multiply(a, ((XX % 24 < 1.3) | (YY % 24 < 1.3)).astype(np.float32), GRID, 0.32)
    a = multiply(a, ((XX % 120 < 1.8) | (YY % 120 < 1.8)).astype(np.float32), GRID, 0.5)
    a = multiply(a, ((np.abs(XX - 140) < 1.3) | (np.abs(XX - 147) < 1.0)).astype(np.float32), MARGIN, 0.8)
    fig = Fig(n)
    for step in spec["figure"]:
        step = dict(step)
        getattr(fig, step.pop("op"))(**step)
    M = fig.masks()
    pressure = 0.82 + 0.22 * fbm(1910 + n, cells=(60, 20, 6))
    a = multiply(a, M["fa"] * (0.78 + 0.22 * grid_noise(n, 14, aspect=6)), HIGHLIGHTER, 0.9)
    a = multiply(a, hatch(M["fb"], 9, 0.785, 2.2, 0.6, n) * pressure, PENCIL, 0.85)
    a = multiply(a, hatch(M["fc"], 11, -0.785, 1.98, 0.6, n + 1) * pressure, RED_HATCH, 0.85)
    for k in ("line", "acc", "lab"):
        a = multiply(a, M[k] * pressure, PEN[k])
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    title(im, spec)
    return np.asarray(im, np.float32)


def wood(seed):
    sh = (0.72 + 0.35 * grid_noise(seed, 6, aspect=30) + 0.12 * grid_noise(seed + 1, 2, aspect=60)
          + 0.2 * (fbm(seed + 2, cells=(200, 60, 20), weights=(.5, .3, .2)) - 0.5))
    return np.array(DESK, np.float32)[None, None, :] * sh[..., None]


def spiral(g, k):
    for y in range(72, 900, 46):
        g.ellipse((112 * k, (y - 6) * k, 126 * k, (y + 6) * k), fill=(30, 26, 24, 255))
        g.arc((70 * k, (y - 9) * k, 124 * k, (y + 9) * k), 70, 290, fill=(176, 178, 188, 255), width=5 * k)
        g.arc((74 * k, (y - 7) * k, 118 * k, (y + 5) * k), 110, 210, fill=(236, 238, 244, 255), width=2 * k)


def pencil(p0, p1, wdt=26):
    (x0, y0), (x1, y1) = p0, p1
    L = math.dist(p0, p1)
    ux, uy = (x1 - x0) / L, (y1 - y0) / L

    def P(t, o):
        return x0 + ux * t - uy * o, y0 + uy * t + ux * o

    def fn(g, k):
        def poly(pts, col):
            g.polygon([(a * k, b * k) for a, b in pts], fill=col + (255,))
        poly([P(0, -wdt / 2), P(L - 70, -wdt / 2), P(L - 70, wdt / 2), P(0, wdt / 2)], (232, 178, 40))      # body
        poly([P(0, -wdt / 6), P(L - 70, -wdt / 6), P(L - 70, wdt / 6), P(0, wdt / 6)], (246, 198, 70))      # facet
        poly([P(L - 70, -wdt / 2), P(L - 8, -3), P(L - 8, 3), P(L - 70, wdt / 2)], (226, 186, 140))        # wood
        poly([P(L - 22, -5), P(L, 0), P(L - 22, 5)], (40, 40, 44))                                          # lead
        poly([P(-34, -wdt / 2), P(0, -wdt / 2), P(0, wdt / 2), P(-34, wdt / 2)], (176, 178, 186))           # ferrule
        poly([P(-70, -wdt / 2 + 1), P(-34, -wdt / 2 + 1), P(-34, wdt / 2 - 1), P(-70, wdt / 2 - 1)], (228, 120, 130))  # eraser
    return smooth(fn)


def build(spec):
    n = spec["part"]
    a = wood(1950) * 0.9
    sheet = np.asarray(smooth(lambda g, k: g.rounded_rectangle((96 * k, 40 * k, 1612 * k, 910 * k), 6 * k,
                                                                 fill=(0, 0, 0, 255))).split()[3], np.float32) / 255
    a *= (1 - 0.7 * blur(shift(sheet, 16, 22), 20) * (1 - sheet))[..., None]          # the page's shadow
    a = a * (1 - sheet[..., None]) + page(spec) * sheet[..., None]
    a = over(a, smooth(spiral))
    pen = pencil((1190, 934), (1590, 872))
    a *= (1 - 0.55 * blur(shift(np.asarray(pen, np.float32)[..., 3] / 255, 10, 14), 8))[..., None]
    a = over(a, pen)
    a *= (0.35 + 0.85 * radial(560, 60, 1700, 1150) ** 1.2)[..., None]                 # desk lamp, top left
    a += np.array([26, 14, 0], np.float32)[None, None, :] * radial(560, 60, 1500, 1000)[..., None]
    a += ((np.random.default_rng(2067 + n).random((H, W), dtype=np.float32) - 0.5) * 14)[..., None]  # grain
    out = OUT / spec["file"]
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(out, optimize=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", type=Path, help="JSON list of extra covers")
    ap.add_argument("--only", help="build only this file name")
    args = ap.parse_args()
    covers = list(COVERS)
    if args.spec:
        covers += json.loads(args.spec.read_text(encoding="utf-8"))
    for spec in covers:
        if args.only and spec["file"] != args.only:
            continue
        print(build(spec))


if __name__ == "__main__":
    main()
