#!/usr/bin/env python3
"""Create a high-contrast 16:9 YouTube thumbnail using the video's own artwork."""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "assets" / "first-video" / "scene-01.png"
OUTPUT = ROOT / "out" / "thumbnail.jpg"
TITLE = ["FEELING", "LOST?", "START HERE."]


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def main() -> None:
    if not SOURCE.is_file():
        raise FileNotFoundError(SOURCE)
    image = Image.open(SOURCE).convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
    image = ImageEnhance.Contrast(image).enhance(1.12)
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for x in range(1280):
        alpha = int(205 * max(0, 1 - x / 1050))
        draw.line((x, 0, x, 720), fill=(5, 10, 18, alpha))
    image = Image.alpha_composite(image.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(image)
    heading = font(92)
    y = 190
    for index, line in enumerate(TITLE):
        fill = (255, 190, 112, 255) if index == 1 else (255, 255, 255, 255)
        draw.text((74, y), line, font=heading, fill=fill, stroke_width=3, stroke_fill=(0, 0, 0, 150))
        y += 112
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(OUTPUT, "JPEG", quality=92, optimize=True)
    print(f"thumbnail ready: {OUTPUT.relative_to(ROOT)} ({OUTPUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
