"""Render the project's brand and app icons from one geometric design.

The mark is a two-tier tree with two signal arcs above it, matching
``setup_assistant/src/wiimu_setup/web/icon.svg`` (64-unit grid). Run from the
repository root:

    python scripts/make_brand.py

Outputs
  custom_components/wiimu_tree/brand/   Home Assistant brand images
  setup_assistant/packaging/            App icons (.png, .icns, .ico)
  setup_assistant/src/wiimu_setup/web/icon.png
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
TILE = (0x1F, 0x24, 0x29, 255)
AMBER = (0xF0, 0xB4, 0x29, 255)
WHITE = (255, 255, 255, 255)
INK = (0x1F, 0x24, 0x29, 255)

# Geometry on the 64-unit grid (same as icon.svg).
TREE = [(32, 20), (43, 34), (38, 34), (47, 46), (17, 46), (26, 34), (21, 34)]
TRUNK = (29, 46, 35, 52)
APEX = (32, 20)
ARCS = (6, 11)
ARC_WIDTH = 2.6


def _arc(draw: ImageDraw.ImageDraw, s: float, ox: float, oy: float, r: float, color) -> None:
    """Stroke an arc from 225° to 315° with round caps."""
    cx, cy = (APEX[0] + ox) * s, (APEX[1] + oy) * s
    w = ARC_WIDTH * s
    rr = r * s
    draw.arc([cx - rr - w / 2, cy - rr - w / 2, cx + rr + w / 2, cy + rr + w / 2], 225, 315, fill=color, width=round(w))
    for angle in (225, 315):
        x = cx + rr * math.cos(math.radians(angle))
        y = cy + rr * math.sin(math.radians(angle))
        draw.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=color)


def render(size: int, *, tile: bool, tree_color=WHITE, crop: bool = False) -> Image.Image:
    """Render the mark. ``tile`` adds the app-icon background."""
    ss = 4
    S = size * ss
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if tile:
        s = S / 64
        d.rounded_rectangle([0, 0, S - 1, S - 1], radius=13 * s, fill=TILE)
        ox = oy = 0.0
    else:
        # Without a tile, scale the mark (x 15..49, y 7..52) to fill the canvas.
        s = S / 48
        ox, oy = -8.0, -6.0
    d.polygon([((x + ox) * s, (y + oy) * s) for x, y in TREE], fill=tree_color)
    x0, y0, x1, y1 = TRUNK
    d.rectangle([(x0 + ox) * s, (y0 + oy) * s, (x1 + ox) * s, (y1 + oy) * s], fill=tree_color)
    for r in ARCS:
        _arc(d, s, ox, oy, r, AMBER)
    im = im.resize((size, size), Image.LANCZOS)
    if crop:
        im = im.crop(im.getbbox())
    return im


def main() -> None:
    brand = ROOT / "custom_components/wiimu_tree/brand"
    brand.mkdir(parents=True, exist_ok=True)
    for name, size, color in (
        ("icon.png", 256, INK),
        ("icon@2x.png", 512, INK),
        ("dark_icon.png", 256, WHITE),
        ("dark_icon@2x.png", 512, WHITE),
    ):
        render(size, tile=False, tree_color=color).save(brand / name, optimize=True)
    for name, size, color in (
        ("logo.png", 256, INK),
        ("logo@2x.png", 512, INK),
        ("dark_logo.png", 256, WHITE),
        ("dark_logo@2x.png", 512, WHITE),
    ):
        render(size, tile=False, tree_color=color, crop=True).save(brand / name, optimize=True)

    pkg = ROOT / "setup_assistant/packaging"
    pkg.mkdir(parents=True, exist_ok=True)
    big = render(1024, tile=True)
    big.save(pkg / "icon-1024.png", optimize=True)
    big.save(pkg / "ShowTreeConnect.icns", sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)])
    render(256, tile=True).save(
        pkg / "ShowTreeConnect.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    )
    render(256, tile=True).save(ROOT / "setup_assistant/src/wiimu_setup/web/icon.png", optimize=True)
    print("Brand and app icons written.")


if __name__ == "__main__":
    main()
