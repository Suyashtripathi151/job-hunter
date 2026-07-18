"""One-time generator for the Job-Hunter/JesterClub logo assets.

Not imported at runtime - run manually (`python generate_assets.py` from this
directory) whenever the mark needs regenerating. The app loads the PNG/ICO
files this script produces via gui/assets.py; it never draws the logo itself.

This is a Pillow-drawn *approximation* of the JesterClub logo mockup
(briefcase + lightning-bolt mark, blue->green gradient) - a placeholder
until real exported design files replace these PNGs.
"""

from __future__ import annotations

import os

from PIL import Image, ImageChops, ImageDraw, ImageFont

OUT_DIR = os.path.dirname(os.path.abspath(__file__))

BLUE = (37, 99, 235)      # #2563EB
GREEN = (16, 185, 129)    # #10B981
WHITE = (255, 255, 255)
MONO = (30, 41, 59)       # #1E293B - slate, for the monochrome variant

ICON_SIZES = [1024, 512, 256, 128, 64, 32, 16]

_FONT_CANDIDATES_BOLD = [
    r"C:\Windows\Fonts\seguisb.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
]
_FONT_CANDIDATES_REGULAR = [
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
]


def _load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont:
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _diagonal_gradient(size: int, c1: tuple[int, int, int], c2: tuple[int, int, int]) -> Image.Image:
    base = Image.new("RGB", (size, size), c1)
    top = Image.new("RGB", (size, size), c2)
    mask = Image.new("L", (size, size))
    denom = max(2 * (size - 1), 1)
    mask.putdata([int(255 * (x + y) / denom) for y in range(size) for x in range(size)])
    return Image.composite(top, base, mask)


def _rounded_mask(size: int, radius_ratio: float = 0.22) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, size - 1, size - 1], radius=int(size * radius_ratio), fill=255
    )
    return mask


def _briefcase_mask(size: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(
        [size * 0.18, size * 0.42, size * 0.82, size * 0.80],
        radius=int(size * 0.06), fill=255,
    )
    draw.rounded_rectangle(
        [size * 0.37, size * 0.28, size * 0.63, size * 0.45],
        radius=int(size * 0.035), outline=255, width=max(1, int(size * 0.045)),
    )
    # tidy the corners where the handle outline overshoots the body rect
    draw.rectangle([size * 0.30, size * 0.28, size * 0.70, size * 0.40], fill=0)
    draw.rounded_rectangle(
        [size * 0.37, size * 0.28, size * 0.63, size * 0.45],
        radius=int(size * 0.035), outline=255, width=max(1, int(size * 0.045)),
    )
    return mask


def _bolt_mask(size: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    pts = [
        (size * 0.56, size * 0.40),
        (size * 0.40, size * 0.61),
        (size * 0.49, size * 0.61),
        (size * 0.43, size * 0.80),
        (size * 0.63, size * 0.56),
        (size * 0.52, size * 0.56),
    ]
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    return mask


def build_icon(size: int, mono: bool = False) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    if mono:
        canvas.paste(Image.new("RGBA", (size, size), MONO + (255,)), (0, 0), _rounded_mask(size))
    else:
        gradient = _diagonal_gradient(size, BLUE, GREEN).convert("RGBA")
        canvas.paste(gradient, (0, 0), _rounded_mask(size))

    cut_mask = ImageChops.subtract(_briefcase_mask(size), _bolt_mask(size))
    white_layer = Image.new("RGBA", (size, size), WHITE + (255,))
    canvas.paste(white_layer, (0, 0), cut_mask)
    return canvas


def build_horizontal_logo() -> Image.Image:
    icon_px = 160
    icon = build_icon(icon_px)

    title_font = _load_font(_FONT_CANDIDATES_BOLD, 64)
    caption_font = _load_font(_FONT_CANDIDATES_REGULAR, 28)

    canvas = Image.new("RGBA", (640, 176), (0, 0, 0, 0))
    canvas.paste(icon, (0, (canvas.height - icon_px) // 2), icon)

    draw = ImageDraw.Draw(canvas)
    text_x = icon_px + 24
    draw.text((text_x, 40), "Job-Hunter", font=title_font, fill=(230, 230, 230, 255))
    draw.text((text_x, 112), "by JesterClub", font=caption_font, fill=(160, 160, 160, 255))
    return canvas


def main() -> None:
    for size in ICON_SIZES:
        build_icon(size).save(os.path.join(OUT_DIR, f"icon_{size}.png"))

    build_icon(256).save(
        os.path.join(OUT_DIR, "icon.ico"),
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )

    build_icon(256, mono=True).save(os.path.join(OUT_DIR, "icon_mono.png"))
    build_horizontal_logo().save(os.path.join(OUT_DIR, "logo_horizontal.png"))

    print(f"Wrote branding assets to {OUT_DIR}")


if __name__ == "__main__":
    main()
