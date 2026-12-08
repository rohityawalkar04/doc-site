#!/usr/bin/env python3
"""Create a high-contrast 16:9 YouTube thumbnail using the video's own artwork.

`--story <id>` takes the first illustration of that story and wraps its title
into the frame. With no arguments it reproduces the original video's thumbnail.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import yaml
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

ROOT = Path(__file__).resolve().parent
DEFAULT_SOURCE = ROOT / "assets" / "first-video" / "scene-01.png"
DEFAULT_OUTPUT = ROOT / "out" / "thumbnail.jpg"
DEFAULT_TITLE = ["FEELING", "LOST?", "START HERE."]
MAX_LINE_CHARS = 13


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def wrap_title(title: str) -> list[str]:
    """Upper-case words, greedily wrapped, at most three lines."""
    words = title.upper().replace(":", "").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and len(candidate) > MAX_LINE_CHARS:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    if len(lines) > 3:
        lines = [" ".join(lines[:-1])[:MAX_LINE_CHARS], lines[-1]]
    return lines or DEFAULT_TITLE


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--story", help="use stories/<id>/story.yaml and its first scene")
    parser.add_argument("--source")
    parser.add_argument("--output")
    args = parser.parse_args(argv)

    if args.story:
        story_path = ROOT / "stories" / args.story / "story.yaml"
        story = yaml.safe_load(story_path.read_text(encoding="utf-8")) or {}
        source = Path(args.source) if args.source else (
            ROOT / "assets" / args.story / "scene-01.png")
        output = Path(args.output) if args.output else Path(
            ROOT / "out" / f"{args.story}-thumbnail.jpg")
        title_lines = wrap_title(str(story.get("title") or args.story))
    else:
        source = Path(args.source) if args.source else DEFAULT_SOURCE
        output = Path(args.output) if args.output else DEFAULT_OUTPUT
        title_lines = DEFAULT_TITLE

    if not source.is_file():
        raise FileNotFoundError(source)
    image = Image.open(source).convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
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
    last = len(title_lines) - 1
    for index, line in enumerate(title_lines):
        fill = (255, 190, 112, 255) if index == last else (255, 255, 255, 255)
        draw.text((74, y), line, font=heading, fill=fill,
                  stroke_width=3, stroke_fill=(0, 0, 0, 150))
        y += 112
    output.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(output, "JPEG", quality=92, optimize=True)
    print(f"thumbnail ready: {output} ({output.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
