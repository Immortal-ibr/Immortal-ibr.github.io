"""Annotate the 7 Dec 2026 run3 captures of immortal-ibr.github.io.

Raw DevTools, Wireshark, and xterm screenshots stay on the large research drive.
They were taken in the Kali WSL2 VM on an Xvfb display started with -nocursor,
at a 1.4x UI scale so the text stays readable at the blog's column width.
Wireshark ran in dark mode (Qt gtk3 platform theme, Adwaita-dark), like the
Windows build, so its figures use the brighter dark-background colors.
This script only crops them and draws boxes, arrows, and labels on top.
It never repaints packet text, headers, DevTools values, or bytes.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
RAW = Path(r"D:\Research\Browser Forensics\cache Forensics\captures\blog-cache-20261207\run3")
OUT = ROOT / "public" / "research" / "browser-cache" / "screenshots"
FONT = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 22)
SMALL = ImageFont.truetype(FONT.path, 17)

RED = (226, 20, 20)
GREEN = (0, 150, 60)
PURPLE = (150, 40, 190)
REDACT = (84, 100, 132)  # stands out on the dark Wireshark panes
# colors for byte groups on the dark terminal background
C = {
    "red": (255, 72, 72),
    "orange": (255, 160, 40),
    "yellow": (250, 222, 60),
    "cyan": (60, 215, 255),
    "green": (90, 235, 90),
    "magenta": (240, 100, 240),
    "blue": (120, 150, 255),
    "pink": (255, 150, 190),
    "white": (245, 245, 245),
}

# QTerminal grid used by the terminal shots (Kali-Dark, Fira Code 12): 10 x 20 px cells from (5, 6).
# Line numbers below count from the command line, as in a one-line prompt; Kali's prompt adds one row above it.
CHAR_W = 10
LINE_H = 20
TOP = 6
LEFT = 5


def cell_box(line: int, col0: int, col1: int, pad: int = 1):
    """Pixel box around terminal columns col0..col1 (inclusive) on one line."""
    y0 = TOP + LINE_H * (line + 1)
    return (LEFT + CHAR_W * col0 - pad, y0, LEFT + CHAR_W * (col1 + 1) + pad, y0 + LINE_H - 1)


def hex_cols(byte: int) -> tuple[int, int]:
    """xxd column range for byte 0-15 inside one dump line."""
    col = 10 + 5 * (byte // 2) + 2 * (byte % 2)
    return col, col + 1


def byte_boxes(start: int, end: int, first_line: int = 1):
    """Boxes over the hex digits of dump offsets start..end (inclusive), one per line."""
    boxes = []
    off = start
    while off <= end:
        line_off = off - off % 16
        last = min(end, line_off + 15)
        c0, _ = hex_cols(off % 16)
        _, c1 = hex_cols(last % 16)
        boxes.append(cell_box(first_line + line_off // 16, c0, c1, pad=3))
        off = last + 1
    return boxes


def arrow(d: ImageDraw.ImageDraw, start, end, color) -> None:
    d.line((*start, *end), fill=color, width=3)
    a = math.atan2(end[1] - start[1], end[0] - start[0])
    for off in (-0.5, 0.5):
        d.line((*end, round(end[0] - 14 * math.cos(a + off)), round(end[1] - 14 * math.sin(a + off))), fill=color, width=3)


def build(name: str, raw: str, crop, marks, dark: bool = False, box_w: int = 3) -> dict:
    src = RAW / raw
    img = Image.open(src).convert("RGB").crop(crop)
    d = ImageDraw.Draw(img)
    ox, oy = crop[0], crop[1]
    stroke = (16, 20, 27) if dark else (255, 255, 255)
    # dark backgrounds (Wireshark dark mode, xterm): brighter versions of the same colors
    remap = {RED: C["red"], GREEN: C["green"], PURPLE: C["magenta"]} if dark else {}

    def pick(a, i):
        c = a[i] if len(a) > i else RED
        return remap.get(c, c)

    for mark in marks:
        kind, *a = mark
        if kind == "redact":  # solid block over a captured value that must not be published
            xy = a[0]
            d.rectangle((xy[0] - ox, xy[1] - oy, xy[2] - ox, xy[3] - oy), fill=REDACT)
        elif kind == "box":
            xy = a[0]
            color = pick(a, 1)
            d.rectangle((xy[0] - ox, xy[1] - oy, xy[2] - ox, xy[3] - oy), outline=color, width=box_w)
        elif kind == "arrow":
            (sx, sy), (ex, ey) = a[0], a[1]
            color = pick(a, 2)
            arrow(d, (sx - ox, sy - oy), (ex - ox, ey - oy), color)
        elif kind == "poly":
            pts = [(px - ox, py - oy) for px, py in a[0]]
            color = pick(a, 1)
            d.line([*pts, pts[0]], fill=color, width=box_w, joint="curve")
        elif kind == "tag":  # small text on a dark chip, readable on the light packet-list rows
            (x, y), text = a[0], a[1]
            color = pick(a, 2)
            x0, y0, x1, y1 = d.textbbox((x - ox, y - oy), text, font=SMALL)
            d.rectangle((x0 - 5, y0 - 3, x1 + 5, y1 + 3), fill=(30, 32, 40))
            d.text((x - ox, y - oy), text, font=SMALL, fill=color)
        elif kind in ("label", "small"):
            (x, y), text = a[0], a[1]
            color = pick(a, 2)
            font, sw = (FONT, 3) if kind == "label" else (SMALL, 2)
            x0, y0, x1, y1 = d.textbbox((x - ox, y - oy), text, font=font, stroke_width=sw)
            if x0 < 0 or y0 < 0 or x1 > img.width or y1 > img.height:
                raise SystemExit(f"{name}: label {text!r} leaves the image ({x0},{y0},{x1},{y1})")
            d.text((x - ox, y - oy), text, font=font, fill=color, stroke_width=sw, stroke_fill=stroke)
    out = OUT / f"{name}.png"
    img.save(out, optimize=True)
    return {
        "file": f"screenshots/{name}.png",
        "sha256": hashlib.sha256(out.read_bytes()).hexdigest().upper(),
        "raw_source": Path(raw).name,
        "raw_sha256": hashlib.sha256(src.read_bytes()).hexdigest().upper(),
        "method": "Kali WSL2 capture (Xvfb -nocursor + scrot, 1.4x UI scale), cropped; boxes, arrows and labels drawn on top; captured values unchanged.",
    }


# ---------- DevTools (1100x900; table rows are 29.3 px tall, first row starts at y 541) ----------
ROW = lambda i: (541 + round(29.3 * i), 541 + round(29.3 * (i + 1)))  # noqa: E731
SIZE_X = (803, 949)

DEVTOOLS = [
    ("devtools-first-visit", "devtools-01-first-visit.png", (0, 0, 1100, 900), [
        ("box", (SIZE_X[0], ROW(0)[0], SIZE_X[1], ROW(10)[1])),
        ("label", (772, 473), "sizes = bytes downloaded"),
        ("arrow", (900, 501), (900, ROW(0)[0] - 2)),
        ("box", (6, 870, 300, 897)),
        ("label", (142, ROW(10)[0] + 2), "11 requests, 1.4 MB over the wire"),
    ]),
    ("devtools-second-visit", "devtools-02-second-visit.png", (0, 356, 1100, 900), [
        ("box", (SIZE_X[0], ROW(0)[0], SIZE_X[1], ROW(9)[1])),
        ("label", (510, ROW(10)[0] + 2), "read from Chrome's disk cache"),
        ("arrow", (845, ROW(10)[0] + 14), (SIZE_X[0] + 40, ROW(9)[1] + 2)),
        ("box", (6, 870, 272, 897)),
        ("label", (124, ROW(10)[0] + 2), "nothing downloaded"),
        ("arrow", (170, ROW(10)[1] - 2), (170, 868)),
    ]),
    ("devtools-reload", "devtools-03-reload.png", (0, 356, 1100, 900), [
        ("box", (500, ROW(0)[0], 545, ROW(0)[1])),
        ("label", (222, ROW(0)[0] + 2), "asked the server"),
        ("arrow", (420, ROW(0)[0] + 15), (497, ROW(0)[0] + 15)),
        ("box", (SIZE_X[0], ROW(1)[0], SIZE_X[1], ROW(3)[1])),
        ("box", (SIZE_X[0], ROW(5)[0], SIZE_X[1], ROW(9)[1])),
        ("label", (772, 473), "memory cache: no request"),
        ("arrow", (880, 501), (880, ROW(1)[0] - 2)),
        ("arrow", (1058, 501), (SIZE_X[1] + 3, ROW(7)[0])),
        ("box", (500, ROW(4)[0], 545, ROW(4)[1])),
        ("box", (836, ROW(4)[0], SIZE_X[1], ROW(4)[1])),
        ("label", (125, ROW(4)[0] + 2), "saved video range"),
        ("arrow", (330, ROW(4)[0] + 15), (497, ROW(4)[0] + 15)),
        ("box", (120, 870, 292, 897)),
        ("label", (142, ROW(10)[0] + 2), "only the 304 crossed the wire"),
    ]),
]

# ---------- Wireshark (1100x900, packet-list rows 19.6 px, detail rows 19.5 px) ----------
WIRESHARK = [
    ("wireshark-dns-answer", "ws3-dns-e-dk.png", (0, 85, 1100, 645), [
        ("box", (86, 519, 720, 598)),
        ("label", (735, 527), "the IPs Chrome"),
        ("label", (735, 553), "will connect to"),
        ("arrow", (733, 560), (724, 560)),
        ("box", (600, 149, 900, 187)),
        ("label", (640, 395), "A and HTTPS (type 65) queries"),
        ("arrow", (760, 393), (760, 189)),
    ]),
    ("wireshark-no-keys", "ws3-nokeys-dk.png", (0, 85, 1100, 700), [
        ("box", (386, 207, 803, 227)),
        ("small", (812, 207), "<- SNI: host name in clear text"),
        ("box", (386, 501, 552, 520)),
        ("small", (560, 501), "<- frame 804: the encrypted GET /"),
        ("box", (386, 619, 552, 638)),
        ("small", (560, 619), "<- frame 822: the encrypted 200 OK"),
    ]),
    ("wireshark-keylog-menu", "ws3-m-dk.png", (0, 0, 1100, 860), [
        ("box", (632, 289, 1079, 310)),
        ("label", (650, 345), "1. right-click the TLS row"),
        ("arrow", (760, 343), (760, 313)),
        ("label", (650, 375), "2. Protocol Preferences"),
        ("box", (6, 789, 1097, 820)),
        ("label", (300, 754), "3. point this at the SSLKEYLOGFILE"),
        ("arrow", (700, 778), (700, 787)),
    ]),
    ("wireshark-three-visits", "ws3-a-dk.png", (0, 85, 1100, 505), [
        ("label", (700, 262), "visit 1: 11 GETs, 4.37-4.92 s"),
        ("box", (2, 148, 240, 461)),
        ("box", (2, 462, 686, 501)),
        ("label", (700, 425), "visit 2 at 16.5 s: no packets"),
        ("label", (700, 469), "reload at 24.7 s: GET + 304"),
    ]),
    # the recap section: frame 822's headers in the full window
    ("wireshark-cache-headers", "ws3-g-dk.png", (0, 85, 1100, 865), [
        ("redact", (391, 602, 426, 621)),  # CDN location (x-github-edge-region / x-served-by value)
        ("redact", (300, 700, 508, 719)),  # CDN location (x-github-edge-region / x-served-by value)
        # freshness: red
        ("box", (86, 506, 558, 525)),
        ("box", (86, 525, 437, 545)),
        ("label", (650, 518), "max-age=600 wins over Expires"),
        ("arrow", (646, 527), (562, 516)),
        ("arrow", (646, 533), (441, 535)),
        ("box", (86, 643, 527, 662)),
        ("label", (650, 615), "Date is already after Expires"),
        ("arrow", (646, 630), (531, 652)),
        ("box", (86, 682, 270, 701)),
        ("label", (650, 670), "62 s already used at the CDN"),
        ("arrow", (646, 683), (274, 692)),
        # validators: blue
        ("box", (86, 428, 619, 447), C["blue"]),
        ("box", (86, 486, 407, 505), C["blue"]),
        ("label", (650, 456), "validators for a later 304", C["blue"]),
        ("arrow", (646, 466), (623, 440), C["blue"]),
        ("arrow", (646, 472), (411, 496), C["blue"]),
        # shared cache: green-ish
        ("box", (86, 721, 296, 740), GREEN),
        ("label", (650, 718), "Fastly's shared cache answered", GREEN),
        ("arrow", (646, 730), (300, 730), GREEN),
        # key: purple
        ("box", (86, 779, 386, 798), PURPLE),
        ("label", (650, 770), "part of the cache key", PURPLE),
        ("arrow", (646, 785), (390, 789), PURPLE),
    ]),
    # Step 5: frame 822 with cache-control expanded (HPACK representation); status bar kept
    ("wireshark-first-response", "ws3-hp-i-dk.png", (0, 85, 1100, 900), [
        ("redact", (391, 757, 426, 776)),  # CDN location (x-github-edge-region / x-served-by value)
        ("box", (4, 88, 1048, 114)),
        ("box", (2, 168, 1098, 187)),
        ("label", (450, 556), "name: static table entry 24"),
        ("label", (450, 582), "value: Huffman-coded, 8 bytes"),
        ("label", (450, 608), "both saved to the dynamic table"),
        ("arrow", (600, 636), (600, 657)),
        ("box", (114, 661, 899, 700)),
        ("box", (84, 873, 372, 897)),
        ("small", (382, 877), "<- 10 bytes on the wire"),
    ]),
    # Step 7: the 304's header block, cache-control expanded
    ("wireshark-304-hpack", "ws3-hp-m-dk.png", (0, 85, 1100, 900), [
        ("box", (86, 367, 236, 386), C["blue"]),
        ("small", (244, 368), "<- 13 headers in 133 bytes", C["blue"]),
        ("box", (885, 485, 909, 504)),
        ("label", (740, 441), "dc: dynamic entry 92"),
        ("arrow", (897, 469), (897, 482)),
        ("box", (114, 739, 485, 778)),
        ("label", (520, 740), "the whole cache-control line"),
        ("label", (520, 766), "is that one byte"),
        ("box", (84, 873, 372, 897)),
        ("small", (382, 877), "<- 1 byte (10 in frame 822)"),
    ]),
    ("wireshark-conditional-request", "ws3-j-dk.png", (0, 85, 1100, 845), [
        ("box", (86, 486, 418, 505)),
        ("label", (430, 482), "reload: \"check before using\""),
        ("box", (86, 741, 664, 779)),
        ("label", (672, 748), "the saved ETag and date"),
        ("box", (2, 148, 686, 168)),
    ]),
    ("wireshark-304", "ws3-k-dk.png", (0, 85, 1100, 845), [
        ("redact", (300, 661, 508, 680)),  # CDN location (x-github-edge-region / x-served-by value)
        ("box", (86, 525, 427, 544)),
        ("label", (600, 521), "304: use the copy you have"),
        ("arrow", (596, 534), (431, 534)),
        ("box", (86, 583, 437, 622), C["blue"]),
        ("label", (600, 588), "same ETag, fresh for 600 s", C["blue"]),
        ("arrow", (596, 600), (441, 602), C["blue"]),
        ("box", (86, 623, 558, 642), PURPLE),
        ("label", (600, 618), "Expires already passed", PURPLE),
        ("arrow", (596, 631), (562, 633), PURPLE),
        ("box", (86, 643, 270, 662), GREEN),
        ("label", (600, 646), "the CDN copy is 82 s old", GREEN),
        ("arrow", (596, 659), (274, 653), GREEN),
        ("box", (86, 682, 296, 701), GREEN),
        ("label", (600, 678), "x-cache HIT: the CDN answered", GREEN),
        ("arrow", (596, 691), (300, 691), GREEN),
    ]),
]

# ---------- run4 (2026-12-13): directive, validator and fetch-mode rows; same dark 1.4x layout ----------
RUN4 = Path(r"D:\Research\Browser Forensics\cache Forensics\captures\blog-cache-20261213")
ORANGE = C["orange"]
BLUE = C["blue"]


def prow(i: int) -> tuple[int, int]:
    """Top and bottom of packet-list row i (rows are 19.6 px from y 148)."""
    return round(147.5 + 19.6 * i), round(168.5 + 19.6 * i)


def cc_box(i: int, c0: int, n: int, color):
    """Box over characters c0..c0+n-1 of the Cache-Control column in row i (10.08 px per character from x 105)."""
    y0, y1 = prow(i)
    return ("box", (round(105 + 10.08 * c0) - 3, y0, round(105 + 10.08 * (c0 + n)) + 2, y1), color)


RUN4_WIRESHARK = [
    # one directive per row: green = Chrome's cache acts on it, orange = for shared caches or not implemented
    ("wireshark-cache-control-directives", str(RUN4 / "run4" / "ws4-directives.png"), (0, 85, 1100, 843), [
        cc_box(0, 0, 11, GREEN),    # max-age=600
        cc_box(1, 20, 15, GREEN),   # must-revalidate
        cc_box(2, 9, 10, ORANGE),   # s-maxage=0
        cc_box(3, 0, 8, GREEN),     # no-cache
        cc_box(4, 0, 6, ORANGE),    # public
        cc_box(5, 0, 8, GREEN),     # no-store
        cc_box(6, 45, 9, GREEN),    # immutable
        cc_box(7, 24, 29, GREEN),   # stale-while-revalidate=604800
        cc_box(8, 38, 21, ORANGE),  # stale-if-error=864000
        cc_box(9, 0, 7, ORANGE),    # private
        ("label", (420, 366), "green: Chrome's cache acts on it", GREEN),
        ("label", (420, 393), "orange: shared caches only, or ignored", ORANGE),
        ("box", (86, 627, 870, 648), GREEN),
        ("small", (880, 628), "<- frame 8942", GREEN),
    ]),
    # fetch(css, {cache: 'no-cache'}): the conditional request and its 304
    ("wireshark-validators", str(RUN4 / "run4" / "ws4-validators.png"), (0, 85, 1100, 863), [
        ("box", (344, prow(0)[0], 440, prow(0)[1]), ORANGE),
        ("box", (475, prow(0)[0], 651, prow(0)[1]), BLUE),
        ("box", (656, prow(0)[0], 955, prow(0)[1]), BLUE),
        ("box", (958, prow(1)[0], 996, prow(1)[1]), GREEN),
        ("tag", (575, 171), "not modified: reuse the stored body ->", GREEN),
        ("box", (86, 588, 415, 609), ORANGE),
        ("label", (470, 587), "validate before reuse", ORANGE),
        ("box", (86, 823, 658, 862), BLUE),
        ("label", (690, 798), "copied from the stored entry", BLUE),
        ("arrow", (700, 826), (662, 842), BLUE),
    ]),
    # fetch() six times, one per cache mode: only no-cache, reload and no-store reach the network
    ("wireshark-fetch-cache-modes", str(RUN4 / "run4" / "ws4-modes.png"), (0, 85, 1100, 843), [
        ("box", (344, prow(2)[0], 430, prow(2)[1]), ORANGE),
        ("box", (344, prow(4)[0], 430, prow(4)[1]), ORANGE),
        ("box", (958, prow(1)[0], 996, prow(1)[1]), GREEN),
        ("box", (958, prow(3)[0], 996, prow(3)[1]), BLUE),
        ("box", (958, prow(5)[0], 996, prow(5)[1]), RED),
        ("tag", (485, 171), "no-cache mode: 304, body reused", GREEN),
        ("tag", (485, 210), "reload mode: 200, written back to disk", BLUE),
        ("tag", (485, 249), "no-store mode: 200, not written", RED),
        ("box", (86, 647, 405, 686), ORANGE),
        ("label", (420, 654), "<- reload and no-store send both", ORANGE),
        ("label", (750, 372), "default, force-cache,", C["yellow"]),
        ("label", (750, 398), "only-if-cached:", C["yellow"]),
        ("label", (750, 424), "no request at all", C["yellow"]),
    ]),
]


# ---------- QTerminal (Kali-Dark, Fira Code 12): 10 x 20 px cells from (5, 6) ----------
def qcell(row: int, c0: int, c1: int, pad: int = 2, rows: int = 1):
    """Pixel box around columns c0..c1 (inclusive) of terminal row `row`, `rows` rows tall."""
    return (5 + 10 * c0 - pad, 6 + 20 * row, 5 + 10 * (c1 + 1) + pad, 6 + 20 * (row + rows))


def qtext(row: int, col: int, text: str, color, kind: str = "label"):
    """A label whose first letter sits at column `col`, vertically centred on terminal row `row`."""
    return (kind, (5 + 10 * col, 6 + 20 * row - (3 if kind == "label" else 0)), text, color)


RUN4_TERMINAL = [
    # simple_cache.py --brief over the run4 Cache_Data: status codes, then the non-200 entries
    ("chrome-stored-status-codes", str(RUN4 / "terms" / "q-storage-status.png"), (0, 0, 1212, 412), [
        ("box", qcell(3, 4, 10, rows=6), ORANGE),
        qtext(5, 14, "16 of 380 entries are not 200 OK", ORANGE),
        ("box", qcell(12, 8, 11), C["yellow"]),
        qtext(12, 74, "404 page: 4,070-byte body", C["yellow"]),
        ("box", qcell(13, 11, 11, rows=4), C["cyan"]),
        qtext(15, 80, "redirects: 0-byte body,", C["cyan"]),
        qtext(16, 80, "Location is in the headers", C["cyan"]),
    ]),
]

# ---------- QTerminal byte maps (110 columns) ----------
_k1 = cell_box(2, 59, 66, pad=2)
_k2 = cell_box(9, 51, 60, pad=2)
_kl = cell_box(3, 51, 66, pad=2)
KEY_OUTLINE = [(_k1[0], _k1[1]), (_k1[2], _k1[1]), (_k1[2], _k2[1]), (_k2[2], _k2[1]), (_k2[2], _k2[3]),
               (_kl[0], _k2[3]), (_kl[0], _kl[1]), (_k1[0], _kl[1])]
SPARSE = [
    *[("box", b, C["red"]) for b in byte_boxes(0x00, 0x07)],
    *[("box", b, C["orange"]) for b in byte_boxes(0x0C, 0x0F)],
    *[("box", b, C["yellow"]) for b in byte_boxes(0x10, 0x13)],
    ("poly", KEY_OUTLINE, C["cyan"]),
    *[("box", b, C["green"]) for b in byte_boxes(0x8A, 0x91)],
    *[("box", b, C["magenta"]) for b in byte_boxes(0x92, 0x99)],
    *[("box", b, C["blue"]) for b in byte_boxes(0x9A, 0xA1)],
    *[("box", b, C["pink"]) for b in byte_boxes(0xA2, 0xA5)],
    *[("box", b, C["white"]) for b in byte_boxes(0xAA, 0xB1)],
    ("label", (10, 370), "0x00 magic 0xfcfb6d1ba7725c30", C["red"]),
    ("label", (10, 397), "0x0c key length 0x72 = 114", C["orange"]),
    ("label", (10, 424), "0x10 key hash 0xce5ff11a", C["yellow"]),
    ("label", (10, 451), "0x18 the cache key (to 0x89)", C["cyan"]),
    ("label", (10, 478), "0x8a range magic 0xeb97bf016553676b", C["green"]),
    ("label", (560, 370), "0x92 range offset = 0", C["magenta"]),
    ("label", (560, 397), "0x9a range length 0x2aff = 11007", C["blue"]),
    ("label", (560, 424), "0xa2 CRC32 of the range", C["pink"]),
    ("label", (560, 451), "0xaa video bytes (MP4 ftyp)", C["white"]),
]

# ---------- xxd -g1 dumps: byte b sits at column 10 + 3b, its ASCII at column 59 + b ----------
def g1_boxes(start: int, end: int, base: int, first_line: int = 1):
    """Boxes over the hex pairs of absolute offsets start..end (inclusive), one per dump line."""
    out = []
    off = start
    while off <= end:
        row = (off - base) // 16
        last = min(end, base + row * 16 + 15)
        b0, b1 = (off - base) % 16, (last - base) % 16
        out.append(("box", cell_box(first_line + row, 10 + 3 * b0, 10 + 3 * b1 + 1, pad=3)))
        off = last + 1
    return out


def ascii_outline(start: int, end: int, base: int, col0: int, first_line: int = 1):
    """One outline around the ASCII column for offsets start..end, so no line cuts through glyphs."""
    r0, r1 = (start - base) // 16, (end - base) // 16
    b0, b1 = (start - base) % 16, (end - base) % 16
    L = lambda b: LEFT + CHAR_W * (col0 + b) - 2  # noqa: E731
    R = lambda b: LEFT + CHAR_W * (col0 + b + 1) + 2  # noqa: E731
    T = lambda r: TOP + LINE_H * (first_line + r + 1)  # noqa: E731
    B = lambda r: TOP + LINE_H * (first_line + r + 2)  # noqa: E731
    if r0 == r1:
        return [(L(b0), T(r0)), (R(b1), T(r0)), (R(b1), B(r0)), (L(b0), B(r0))]
    pts = [(L(b0), T(r0)), (R(15), T(r0))]
    if b1 == 15:
        pts += [(R(15), B(r1))]
    else:
        pts += [(R(15), B(r1 - 1)), (R(b1), B(r1 - 1)), (R(b1), B(r1))]
    pts += [(L(0), B(r1))]
    pts += [(L(0), T(r0 + 1)), (L(b0), T(r0 + 1))] if b0 else []
    return pts


def colored(marks, color):
    return [(k, xy, color) for k, xy in marks]


CSS_ENTRY = [
    *colored(g1_boxes(0x00, 0x07, 0), C["red"]),
    *colored(g1_boxes(0x08, 0x0B, 0), C["yellow"]),
    *colored(g1_boxes(0x0C, 0x0F, 0), C["orange"]),
    *colored(g1_boxes(0x10, 0x13, 0), C["pink"]),
    ("poly", ascii_outline(0x18, 0x94, 0, 59), C["cyan"]),
    *colored(g1_boxes(0x95, 0x97, 0), C["green"]),
    ("label", (10, 330), "0x00 magic 0xfcfb6d1ba7725c30", C["red"]),
    ("label", (10, 357), "0x08 version 5", C["yellow"]),
    ("label", (10, 384), "0x0c key length 0x7d = 125", C["orange"]),
    ("label", (560, 330), "0x10 key hash 0xc19bcfb9", C["pink"]),
    ("label", (560, 357), "0x18 partitioned key", C["cyan"]),
    ("label", (560, 384), "0x95 gzip body starts: 1f 8b 08", C["green"]),
]

QT = RUN4.parent / "blog-cache-20261211" / "qterm" / "shots"  # QTerminal retakes, 13 Dec 2026

TERMINAL = [
    ("simple-cache-css-xxd", str(QT / "term-css-xxd.png"), (0, 0, 1112, 420), CSS_ENTRY),
    ("simple-cache-listing", str(QT / "term-01-ls.png"), (0, 0, 1112, 470), [
        ("box", qcell(3, 0, 51, rows=2)),
        ("label", (555, 73), "hero.mp4: _0 and _s"),
        ("box", qcell(18, 0, 42, rows=2)),
        ("label", (475, 373), "Simple Cache index"),
    ]),
    ("simple-cache-sparse-xxd", str(QT / "term-02-sparse.png"), (0, 0, 1112, 512), SPARSE),
    ("simple-cache-206-headers", str(QT / "term-03-headers.png"), (0, 0, 1112, 252), [
        ("box", qcell(2, 0, 109, rows=2)),
        ("box", qcell(4, 0, 11)),
        ("label", (155, 85), "stored as a 206 Partial Content response"),
        ("label", (275, 124), "same partitioned key as the _s file"),
        ("arrow", (640, 128), (720, 91)),
    ]),
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    records = [build(*f) for f in DEVTOOLS]
    records += [build(*f, dark=True) for f in WIRESHARK + RUN4_WIRESHARK]
    # 2 px boxes on the 20 px terminal rows, so the outlines clear the glyphs
    records += [build(*f, dark=True, box_w=2) for f in RUN4_TERMINAL + TERMINAL]
    (RAW / "published-figures.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    for r in records:
        print(r["file"], r["sha256"][:12])


if __name__ == "__main__":
    main()
