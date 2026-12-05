#!/usr/bin/env python3
"""Create original, offline cinematic illustration assets for the first long-form video.

No model weights, stock-photo services, API keys, or network access are used.
The visual language is deliberately illustrated rather than photorealistic.
"""
from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "assets" / "first-video"
W, H = 1920, 1080


def gradient(top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    image = Image.new("RGB", (W, H))
    pixels = image.load()
    for y in range(H):
        t = y / (H - 1)
        row = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        for x in range(W):
            pixels[x, y] = row
    return image


def glow(image: Image.Image, xy: tuple[int, int], radius: int = 260) -> None:
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x, y = xy
    for r in range(radius, 0, -12):
        alpha = int(2 + 15 * (1 - r / radius))
        d.ellipse((x-r, y-r, x+r, y+r), fill=(255, 174, 91, alpha))
    image.paste(Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB"))


def silhouette(draw: ImageDraw.ImageDraw, x: int, y: int, scale: float = 1.0,
               seated: bool = False, walking: bool = False) -> None:
    skin = (20, 25, 34)
    head_r = int(43 * scale)
    draw.ellipse((x-head_r, y-int(210*scale), x+head_r, y-int(124*scale)), fill=skin)
    if seated:
        draw.polygon([(x-48*scale, y-130*scale), (x+48*scale, y-130*scale),
                      (x+95*scale, y+15*scale), (x-110*scale, y+15*scale)], fill=skin)
        draw.line((x-55*scale, y+5*scale, x-160*scale, y+100*scale), fill=skin, width=int(42*scale))
        draw.line((x+55*scale, y+5*scale, x+150*scale, y+100*scale), fill=skin, width=int(42*scale))
    elif walking:
        draw.polygon([(x-48*scale, y-130*scale), (x+48*scale, y-130*scale),
                      (x+65*scale, y+30*scale), (x-65*scale, y+30*scale)], fill=skin)
        draw.line((x-28*scale, y+10*scale, x-100*scale, y+175*scale), fill=skin, width=int(38*scale))
        draw.line((x+28*scale, y+10*scale, x+112*scale, y+145*scale), fill=skin, width=int(38*scale))
        draw.line((x-40*scale, y-90*scale, x-112*scale, y+5*scale), fill=skin, width=int(28*scale))
        draw.line((x+40*scale, y-90*scale, x+100*scale, y-5*scale), fill=skin, width=int(28*scale))
    else:
        draw.polygon([(x-52*scale, y-130*scale), (x+52*scale, y-130*scale),
                      (x+70*scale, y+95*scale), (x-70*scale, y+95*scale)], fill=skin)
        draw.line((x-35*scale, y+70*scale, x-48*scale, y+230*scale), fill=skin, width=int(38*scale))
        draw.line((x+35*scale, y+70*scale, x+48*scale, y+230*scale), fill=skin, width=int(38*scale))


def city(draw: ImageDraw.ImageDraw, horizon: int, seed: int = 1,
         palette: tuple[int, int, int] = (29, 42, 60)) -> None:
    rng = random.Random(seed)
    x = -20
    while x < W:
        width = rng.randint(95, 210)
        height = rng.randint(180, 470)
        top = horizon - height
        shade = tuple(max(0, min(255, c + rng.randint(-7, 9))) for c in palette)
        draw.rectangle((x, top, x+width, horizon+20), fill=shade)
        for wx in range(x+18, x+width-10,  thirty :=  thirty if False else 34):
            for wy in range(top+22, horizon-12, 44):
                if rng.random() > 0.28:
                    draw.rectangle((wx, wy, wx+9, wy+17), fill=(210, 157, 103))
        x += width - rng.randint(4, 18)


def finish(image: Image.Image, seed: int) -> Image.Image:
    # A restrained grain layer gives the illustrated frames a filmic texture.
    rng = random.Random(seed)
    grain = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grain)
    for _ in range(9000):
        x, y = rng.randrange(W), rng.randrange(H)
        shade = 255 if rng.random() > 0.5 else 0
        gd.point((x, y), fill=(shade, shade, shade, rng.randrange(3, 13)))
    image = Image.alpha_composite(image.convert("RGBA"), grain)
    return image.convert("RGB")


def scene_apartment() -> Image.Image:
    im = gradient((13, 22, 38), (41, 42, 52)); glow(im, (1450, 420), 320)
    d = ImageDraw.Draw(im)
    d.rectangle((890, 90, 1740, 820), fill=(9, 18, 31), outline=(104, 111, 119), width=18)
    city(d, 790, 4, (25, 40, 57))
    d.rectangle((1310, 90, 1330, 820), fill=(76, 83, 91))
    d.rectangle((890, 440, 1740, 458), fill=(76, 83, 91))
    d.rectangle((0, 820, W, H), fill=(19, 23, 31))
    d.rectangle((190, 735, 810, 770), fill=(53, 43, 40))
    d.rectangle((230, 770, 270, 1010), fill=(32, 30, 31))
    d.rectangle((730, 770, 770, 1010), fill=(32, 30, 31))
    silhouette(d, 510, 800, 1.05, seated=True)
    return finish(im, 11)


def scene_commute() -> Image.Image:
    im = gradient((32, 48, 67), (12, 19, 30)); glow(im, (1540, 310), 360)
    d = ImageDraw.Draw(im); city(d, 760, 8, (34, 49, 67))
    d.polygon([(0, 760), (W, 650), (W, H), (0, H)], fill=(16, 23, 33))
    for i in range(11):
        x = 130 + i * 170
        silhouette(d, x, 780 + (i % 3) * 35, 0.46 + (i % 2) * 0.08, walking=True)
    silhouette(d, 960, 790, 1.18, walking=True)
    return finish(im, 12)


def scene_desk() -> Image.Image:
    im = gradient((17, 23, 36), (57, 43, 38)); glow(im, (1390, 300), 280)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 735, W, H), fill=(40, 31, 29))
    d.polygon([(240, 710), (1550, 710), (1780, 840), (80, 840)], fill=(82, 55, 42))
    d.rectangle((480, 430, 1160, 700), fill=(14, 22, 32), outline=(100, 105, 108), width=14)
    d.rectangle((510, 460, 1130, 670), fill=(23, 37, 52))
    d.polygon([(1290, 230), (1380, 230), (1480, 620), (1190, 620)], fill=(68, 57, 48))
    d.ellipse((1160, 160, 1500, 350), fill=(226, 166, 101))
    d.polygon([(630, 735), (1050, 735), (1160, 805), (550, 805)], fill=(188, 170, 143))
    d.line((730, 765, 1000, 765), fill=(99, 91, 82), width=5)
    return finish(im, 13)


def scene_balcony() -> Image.Image:
    im = gradient((18, 29, 49), (103, 70, 55)); glow(im, (1490, 390), 350)
    d = ImageDraw.Draw(im); city(d, 800, 19, (31, 45, 63))
    d.rectangle((0, 820, W, H), fill=(18, 23, 32))
    d.line((0, 730, W, 730), fill=(94, 99, 105), width=15)
    for x in (180, 880, 1580):
        d.rectangle((x, 690, x+14, 1020), fill=(78, 84, 91))
    silhouette(d, 980, 760, 1.15)
    return finish(im, 14)


def scene_platform() -> Image.Image:
    im = gradient((24, 39, 56), (13, 18, 28)); glow(im, (980, 360), 300)
    d = ImageDraw.Draw(im)
    d.polygon([(0, 520), (W, 520), (W, 790), (0, 790)], fill=(30, 43, 56))
    d.polygon([(0, 790), (W, 790), (W, H), (0, H)], fill=(17, 23, 32))
    d.line((0, 795, W, 795), fill=(223, 164, 99), width=8)
    for i in range(12):
        x = 80 + i * 160
        silhouette(d, x, 780, 0.42 + (i % 3) * 0.07, walking=True)
    silhouette(d, 1010, 760, 1.12)
    return finish(im, 15)


def scene_notebook() -> Image.Image:
    im = gradient((49, 39, 36), (17, 25, 37)); glow(im, (1420, 230), 390)
    d = ImageDraw.Draw(im)
    d.polygon([(150, 650), (1480, 590), (1780, 930), (260, 1030)], fill=(103, 75, 56))
    d.polygon([(480, 590), (1180, 560), (1450, 880), (700, 930)], fill=(219, 207, 181))
    for i in range(7):
        x1, y1 = 650 + i * 8, 650 + i * 34
        d.line((x1, y1, 1150 + i * 10, y1-30), fill=(135, 126, 111), width=4)
    d.ellipse((1320, 560, 1580, 820), fill=(23, 28, 36))
    d.polygon([(1340, 650), (1460, 650), (1400, 910)], fill=(23, 28, 36))
    return finish(im, 16)


def scene_walk() -> Image.Image:
    im = gradient((245, 171, 105), (35, 48, 57)); glow(im, (970, 330), 440)
    d = ImageDraw.Draw(im)
    d.polygon([(0, 700), (W, 700), (W, H), (0, H)], fill=(28, 43, 45))
    d.polygon([(760, 700), (1160, 700), (1480, H), (430, H)], fill=(75, 72, 61))
    for x in (120, 350, 1540, 1770):
        d.rectangle((x-18, 330, x+18, 790), fill=(29, 39, 38))
        for r in (110, 150, 190):
            d.ellipse((x-r, 220-r//4, x+r, 500+r//3), fill=(32, 65, 57))
    silhouette(d, 980, 760, 0.9, walking=True)
    return finish(im, 17)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    scenes = [scene_apartment, scene_commute, scene_desk, scene_balcony,
              scene_platform, scene_notebook, scene_walk]
    for index, build in enumerate(scenes, 1):
        path = OUT / f"scene-{index:02d}.png"
        build().save(path, format="PNG", optimize=True)
        print(f"created {path.relative_to(ROOT)} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
