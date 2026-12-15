"""Build annotated GUI figures for the Chrome HTTP-cache article.

Every output starts from a preserved application capture. The script only
adds explanatory overlays: boxes, arrows, and labels. It does not repaint,
patch, or reconstruct pixels in the source captures.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "public" / "research" / "browser-cache" / "screenshots"
RAW = Path(r"D:\Research\Browser Forensics\cache Forensics\captures\blog-cache-20261127")

RED = (244, 20, 20)
WHITE = (255, 255, 255)
TEAL = (0, 142, 148)
PURPLE = (139, 67, 202)
GOLD = (205, 116, 0)
LABEL_FONT = Path(r"C:\Windows\Fonts\arialbd.ttf")


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(LABEL_FONT), size)


def box(draw: ImageDraw.ImageDraw, bounds: tuple[int, int, int, int], color=RED, width: int = 4) -> None:
    draw.rectangle(bounds, outline=color, width=width)


def arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    color=RED,
    width: int = 4,
    head: int = 15,
) -> None:
    draw.line((start, end), fill=color, width=width)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    spread = math.radians(27)
    p1 = (end[0] - head * math.cos(angle - spread), end[1] - head * math.sin(angle - spread))
    p2 = (end[0] - head * math.cos(angle + spread), end[1] - head * math.sin(angle + spread))
    draw.polygon((end, p1, p2), fill=color)


def label(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    color=RED,
    size: int = 27,
) -> None:
    draw.multiline_text(
        xy,
        text,
        font=font(size),
        fill=color,
        spacing=4,
        stroke_width=2,
        stroke_fill=WHITE,
    )


def highlight(
    image: Image.Image,
    bounds: tuple[int, int, int, int],
    color: tuple[int, int, int],
) -> None:
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.rectangle(bounds, fill=(*color, 38), outline=(*color, 255), width=4)
    image.paste(Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB"))


# HxD data_1 capture geometry, measured from the glyphs (raw pixels): row 0x3300 occupies
# y 314-330 and rows are 16 px apart; hex byte b starts at x 107 + 24*b, decoded char c at 499 + 8*c.
# Each tuple is (left edge, right edge, pitch per byte).
HXD_ROW0, HXD_PITCH = 314, 16
HXD_HEX = (101, 485, 24)
HXD_TXT = (496, 628, 8)
BLUE = (30, 90, 220)
GREEN = (0, 140, 60)


def hxd_y(offset: int) -> int:
    return round(HXD_ROW0 + HXD_PITCH * ((offset - 0x3300) // 16))


def hxd_outline(start: int, end: int, cols: tuple[int, int]) -> list[tuple[int, int]]:
    """Outline for whole rows start..end, plus a partial last row when end is mid-row."""
    left, right, pitch = cols
    top = hxd_y(start) + 2
    last_full_end = end - (end % 16) - 1 if end % 16 != 15 else end
    bottom_full = hxd_y(last_full_end) + round(HXD_PITCH) - 2
    if end % 16 == 15:
        return [(left, top), (right, top), (right, bottom_full), (left, bottom_full)]
    tail_right = left + pitch * (end % 16 + 1) + 1
    tail_bottom = bottom_full + round(HXD_PITCH)
    return [(left, top), (right, top), (right, bottom_full), (tail_right, bottom_full),
            (tail_right, tail_bottom), (left, tail_bottom)]


def outline(draw: ImageDraw.ImageDraw, points, offset_y: int, color, width: int = 3) -> None:
    pts = [(x, y - offset_y) for x, y in points]
    draw.line([*pts, pts[0]], fill=color, width=width, joint="curve")


def hxd_groups(draw: ImageDraw.ImageDraw, offset_y: int, groups) -> None:
    for start, end, color in groups:
        outline(draw, hxd_outline(start, end, HXD_HEX), offset_y, color)
        outline(draw, hxd_outline(start, end, HXD_TXT), offset_y, color)


def hxd_key() -> None:
    """Crop the 99-byte inline key from the cursor-free HxD capture and outline it."""
    source = Image.open(RAW / "hxd-data1-printwindow-20261130.png").convert("RGB")
    top = hxd_y(0x3350) - 2
    key = source.crop((0, top, 900, hxd_y(0x33D0) + 18))
    draw = ImageDraw.Draw(key)
    hxd_groups(draw, top, [(0x3360, 0x33C2, BLUE)])
    label(draw, (652, hxd_y(0x3380) - top), "99-byte key", BLUE, size=22)
    arrow(draw, (648, hxd_y(0x3380) - top + 13), (634, hxd_y(0x3380) - top + 13), BLUE, width=3, head=10)
    key.save(OUT / "chrome-inline-key-hxd.png", optimize=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    hxd_key()


if __name__ == "__main__":
    main()
