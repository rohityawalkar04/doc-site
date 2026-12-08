#!/usr/bin/env python3
"""Draw the illustrations for one story, offline, from its own palette and motifs.

This is the data-driven counterpart of `generate_static_assets.py`: that script
paints seven fixed scenes for the original video, this one paints any number of
scenes for any story in `stories/`, using the same primitives (gradient, glow,
city skyline, figure silhouette, grain) so the channel keeps one visual language.

No model weights, no API key, no network, no stock imagery: Pillow only.
"""
from __future__ import annotations

import argparse
import random
from pathlib import Path

import yaml
from PIL import Image, ImageDraw

# The primitives live in the original generator; reusing them keeps the look
# consistent instead of growing a second illustration dialect.
from generate_static_assets import W, H, city, finish, glow, gradient, silhouette  # noqa: E402

ROOT = Path(__file__).resolve().parent
STORIES = ROOT / "stories"


def _rgb(value: str) -> tuple[int, int, int]:
    text = value.lstrip("#")
    if len(text) != 6:
        raise ValueError(f"palette colour must be #rrggbb, got {value!r}")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _shade(colour: tuple[int, int, int], delta: int) -> tuple[int, int, int]:
    return tuple(max(0, min(255, c + delta)) for c in colour)  # type: ignore[return-value]


def _sky(palette: list[tuple[int, int, int]], rng: random.Random) -> Image.Image:
    top, bottom = palette[0], palette[1]
    image = gradient(top, bottom)
    # One low sun or moon, off-centre, so consecutive scenes do not look identical.
    glow(image, (rng.randint(320, 1600), rng.randint(220, 430)), rng.randint(260, 380))
    return image


def _hills(draw: ImageDraw.ImageDraw, palette, rng: random.Random) -> None:
    base = palette[2]
    for layer, depth in enumerate((0.62, 0.72, 0.82)):
        horizon = int(H * depth)
        points = [(0, H), (0, horizon)]
        x = 0
        while x < W:
            x += rng.randint(180, 420)
            points.append((x, horizon - rng.randint(40, 170)))
        points += [(W, horizon), (W, H)]
        draw.polygon(points, fill=_shade(base, -30 + layer * 14))


def _forest(draw: ImageDraw.ImageDraw, palette, rng: random.Random) -> None:
    ground = int(H * 0.78)
    draw.rectangle((0, ground, W, H), fill=_shade(palette[2], -40))
    for x in range(-40, W + 60, rng.randint(90, 150)):
        height = rng.randint(280, 520)
        width = rng.randint(18, 34)
        draw.rectangle((x - width // 2, ground - height, x + width // 2, ground + 30),
                       fill=_shade(palette[2], -55))
        for ring in range(3):
            r = int(height * (0.30 - ring * 0.07))
            cy = ground - height + r + ring * int(height * 0.16)
            draw.ellipse((x - r, cy - r // 2, x + r, cy + r // 2),
                         fill=_shade(palette[2], -18 + ring * 10))


def _river(draw: ImageDraw.ImageDraw, palette, rng: random.Random) -> None:
    draw.polygon([(int(W * 0.36), int(H * 0.70)), (int(W * 0.64), int(H * 0.70)),
                  (W, H), (0, H)], fill=_shade(palette[1], 18))
    for i in range(9):
        y = int(H * (0.74 + i * 0.03))
        span = 120 + i * 90
        x = rng.randint(200, 1200)
        draw.line((x, y, x + span, y + 6), fill=_shade(palette[0], 40), width=4)


def _lake(draw: ImageDraw.ImageDraw, palette, rng: random.Random) -> None:
    horizon = int(H * 0.66)
    draw.rectangle((0, horizon, W, H), fill=_shade(palette[1], 26))
    for i in range(6):
        y = horizon + 30 + i * 34
        draw.line((0, y, W, y), fill=_shade(palette[1], 44), width=3)


def _city(draw: ImageDraw.ImageDraw, palette, rng: random.Random) -> None:
    ground = int(H * 0.86)
    draw.rectangle((0, ground, W, H), fill=_shade(palette[2], -45))
    city(draw, ground, rng.randint(1, 99), _shade(palette[1], 10))


def _room(draw: ImageDraw.ImageDraw, palette, rng: random.Random) -> None:
    draw.rectangle((0, int(H * 0.72), W, H), fill=_shade(palette[2], -30))
    draw.rectangle((int(W * 0.12), int(H * 0.16), int(W * 0.46), int(H * 0.56)),
                   fill=_shade(palette[1], 34), outline=_shade(palette[2], -20), width=14)
    draw.line((int(W * 0.29), int(H * 0.16), int(W * 0.29), int(H * 0.56)),
              fill=_shade(palette[2], -20), width=10)
    draw.rectangle((int(W * 0.56), int(H * 0.10), int(W * 0.94), int(H * 0.60)),
                   fill=_shade(palette[0], 18), outline=_shade(palette[2], -20), width=18)
    city(draw, int(H * 0.58), rng.randint(1, 9), _shade(palette[0], 24))


def _road(draw: ImageDraw.ImageDraw, palette, rng: random.Random) -> None:
    draw.polygon([(0, int(H * 0.72)), (W, int(H * 0.72)), (W, H), (0, H)],
                 fill=_shade(palette[2], -40))
    draw.polygon([(int(W * 0.44), int(H * 0.72)), (int(W * 0.56), int(H * 0.72)),
                  (int(W * 0.82), H), (int(W * 0.18), H)], fill=_shade(palette[1], 12))
    for i in range(6):
        y = int(H * (0.76 + i * 0.04))
        half = 10 + i * 9
        draw.rectangle((W // 2 - half // 2, y, W // 2 + half // 2, y + 14),
                       fill=_shade(palette[0], 60))


def _fire(draw: ImageDraw.ImageDraw, palette, rng: random.Random) -> None:
    ground = int(H * 0.80)
    draw.rectangle((0, ground, W, H), fill=_shade(palette[2], -45))
    cx = W // 2
    for radius, colour in ((260, (196, 92, 44)), (180, (232, 138, 62)), (96, (250, 200, 110))):
        draw.polygon([(cx - radius, ground), (cx + radius, ground), (cx, ground - radius * 1.7)],
                     fill=colour)


def _rain(draw: ImageDraw.ImageDraw, palette, rng: random.Random) -> None:
    for _ in range(900):
        x, y = rng.randrange(W), rng.randrange(H)
        draw.line((x, y, x + 10, y + 44), fill=_shade(palette[0], 70), width=2)


def _market(draw: ImageDraw.ImageDraw, palette, rng: random.Random) -> None:
    ground = int(H * 0.74)
    draw.rectangle((0, ground, W, H), fill=_shade(palette[2], -38))
    for i in range(7):
        x = 80 + i * 260
        draw.polygon([(x, ground - 200), (x + 200, ground - 200), (x + 170, ground - 300),
                      (x + 30, ground - 300)], fill=_shade(palette[2], -20 + i * 6))
        draw.rectangle((x + 20, ground - 200, x + 30, ground), fill=_shade(palette[2], -55))
    for i in range(9):
        silhouette(draw, 160 + i * 210, ground + 60, 0.34 + (i % 3) * 0.05)


def _field(draw: ImageDraw.ImageDraw, palette, rng: random.Random) -> None:
    ground = int(H * 0.72)
    draw.rectangle((0, ground, W, H), fill=_shade(palette[2], -20))
    for _ in range(420):
        x = rng.randrange(W)
        y = rng.randint(ground + 10, H)
        draw.line((x, y, x + rng.randint(-6, 6), y - rng.randint(30, 70)),
                  fill=_shade(palette[2], -50), width=3)


MOTIFS = {
    "hills": _hills,
    "forest": _forest,
    "river": _river,
    "lake": _lake,
    "city": _city,
    "room": _room,
    "road": _road,
    "fire": _fire,
    "rain": _rain,
    "market": _market,
    "field": _field,
    "sky": None,
}


def draw_scene(scene: dict, palette: list[tuple[int, int, int]], index: int) -> Image.Image:
    motif = str(scene.get("motif") or "sky")
    if motif not in MOTIFS:
        raise ValueError(f"scene {index}: unknown motif {motif!r}; "
                         f"choose from {', '.join(sorted(MOTIFS))}")
    rng = random.Random(f"{index}:{motif}")
    image = _sky(palette, rng)
    draw = ImageDraw.Draw(image)
    painter = MOTIFS[motif]
    if painter is not None:
        painter(draw, palette, rng)
    figure = scene.get("figure", "none")
    if figure in ("walking", "standing", "seated"):
        ground = int(H * (0.78 if motif in ("road", "field") else 0.80))
        silhouette(draw, int(W * float(scene.get("figure_x", 0.5))), ground, 1.05,
                   seated=figure == "seated", walking=figure == "walking")
    return finish(image, index * 13 + len(motif))


def load_story(story_id: str) -> dict:
    path = STORIES / story_id / "story.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"no story at {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not data.get("scenes"):
        raise ValueError(f"{path}: no scenes")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--story", required=True, help="directory name under stories/")
    parser.add_argument("--out", help="defaults to assets/<story>/")
    args = parser.parse_args(argv)

    story = load_story(args.story)
    palette = [_rgb(c) for c in (story.get("palette") or ["#0d1626", "#243b53", "#d9a25f"])]
    output = ROOT / (args.out or f"assets/{args.story}")
    output.mkdir(parents=True, exist_ok=True)
    for index, scene in enumerate(story["scenes"], 1):
        path = output / f"scene-{index:02d}.png"
        draw_scene(scene, palette, index).save(path, format="PNG", optimize=True)
        print(f"drew {path.relative_to(ROOT)} ({path.stat().st_size} bytes)")
    print(f"{len(story['scenes'])} illustration(s) for {args.story}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
