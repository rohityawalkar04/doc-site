#!/usr/bin/env python3
"""Render a short cinematic story from AI scene stills, narration and FFmpeg."""
from __future__ import annotations
import argparse, asyncio, json, shutil, subprocess, sys, time
from pathlib import Path
from urllib.parse import quote
import requests
from PIL import Image, ImageDraw, ImageStat
import edge_tts

ROOT = Path(__file__).resolve().parent
CFG = ROOT / "story.json"

def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def make_local_scene(dest: Path, index: int) -> None:
    """Create a deterministic, original illustrated scene when the remote image API is unavailable."""
    w, h = 720, 1280
    palettes = [
        ((19, 28, 49), (73, 76, 105)),
        ((44, 58, 78), (244, 176, 113)),
        ((57, 72, 91), (248, 198, 132)),
        ((92, 116, 135), (235, 202, 157)),
        ((37, 68, 93), (255, 190, 112)),
    ]
    top, bottom = palettes[(index - 1) % len(palettes)]
    im = Image.new("RGB", (w, h))
    pix = im.load()
    for y in range(h):
        t = y / (h - 1)
        c = tuple(int(top[k] * (1-t) + bottom[k] * t) for k in range(3))
        for x in range(w):
            pix[x, y] = c
    d = ImageDraw.Draw(im, "RGBA")

    # Atmospheric glow and a simple cinematic environment.
    d.ellipse((430, 100, 790, 470), fill=(255, 210, 145, 42))
    if index == 5:
        for j in range(7):
            bx = j * 120 - 25
            bh = 230 + (j % 3) * 95
            d.rectangle((bx, 780-bh, bx+90, 780), fill=(24, 43, 63, 190))
            for wy in range(800-bh+25, 770, 48):
                d.rectangle((bx+18, wy, bx+28, wy+18), fill=(255, 211, 143, 150))
        d.polygon([(0, 900), (720, 840), (720, 1280), (0, 1280)], fill=(34, 53, 69, 255))
        d.line((0, 1040, 720, 980), fill=(255, 211, 155, 100), width=5)
    else:
        # Bedroom wall, window and floor.
        d.rectangle((0, 0, 720, 940), fill=(24, 35, 54, 45))
        d.rounded_rectangle((430, 145, 670, 535), radius=18, fill=(20, 31, 48, 220), outline=(220, 201, 174, 180), width=12)
        d.rectangle((448, 163, 652, 517), fill=(255, 194, 125, 100 if index < 3 else 175))
        d.line((550, 165, 550, 515), fill=(230, 213, 190, 180), width=7)
        d.line((445, 340, 655, 340), fill=(230, 213, 190, 180), width=7)
        d.rectangle((0, 940, 720, 1280), fill=(35, 39, 48, 100))
        if index in (1, 4):
            d.rounded_rectangle((55, 730, 420, 920), radius=22, fill=(74, 82, 96, 235))
            d.rectangle((75, 780, 400, 900), fill=(112, 120, 133, 220))
            d.rounded_rectangle((90, 748, 245, 815), radius=20, fill=(194, 188, 177, 230))
        else:
            d.rounded_rectangle((30, 865, 430, 1030), radius=25, fill=(79, 88, 105, 245))
            d.rounded_rectangle((55, 835, 405, 930), radius=25, fill=(184, 175, 163, 235))
        if index == 1:
            d.rounded_rectangle((460, 735, 675, 770), radius=8, fill=(90, 65, 54, 255))
            d.rectangle((480, 770, 500, 970), fill=(74, 53, 46, 255))
            d.rectangle((645, 770, 665, 970), fill=(74, 53, 46, 255))
            d.rounded_rectangle((535, 690, 605, 735), radius=12, fill=(34, 40, 53, 255))
        elif index == 2:
            d.rounded_rectangle((520, 720, 650, 785), radius=14, fill=(42, 48, 59, 255))
            d.ellipse((570, 735, 600, 765), fill=(255, 198, 103, 255))
        elif index == 4:
            d.rounded_rectangle((465, 760, 690, 800), radius=8, fill=(99, 70, 54, 255))
            d.rectangle((480, 800, 495, 970), fill=(74, 53, 46, 255))
            d.rectangle((660, 800, 675, 970), fill=(74, 53, 46, 255))
            d.rounded_rectangle((540, 715, 610, 760), radius=8, fill=(235, 229, 208, 255))

    # Ground shadow and one consistent protagonist, rendered with shaded shapes.
    cx = 350 if index != 5 else 355
    cy = 840 if index in (1, 4) else 875
    d.ellipse((cx-150, cy+230, cx+150, cy+285), fill=(8, 13, 22, 105))
    # Legs
    d.rounded_rectangle((cx-83, cy+145, cx-18, cy+280), radius=25, fill=(28, 35, 48, 255))
    d.rounded_rectangle((cx+18, cy+145, cx+83, cy+280), radius=25, fill=(32, 39, 52, 255))
    d.ellipse((cx-105, cy+250, cx-8, cy+292), fill=(18, 23, 31, 255))
    d.ellipse((cx+8, cy+250, cx+105, cy+292), fill=(18, 23, 31, 255))
    # Hoodie torso and sleeves
    d.rounded_rectangle((cx-125, cy-15, cx+125, cy+190), radius=58, fill=(36, 43, 57, 255), outline=(82, 91, 108, 255), width=5)
    d.polygon([(cx-110, cy+5), (cx-190, cy+115), (cx-155, cy+155), (cx-90, cy+75)], fill=(43, 50, 64, 255))
    d.polygon([(cx+110, cy+5), (cx+190, cy+115), (cx+155, cy+155), (cx+90, cy+75)], fill=(43, 50, 64, 255))
    d.ellipse((cx-72, cy-125, cx+72, cy+45), fill=(157, 101, 73, 255))
    d.ellipse((cx-77, cy-135, cx+77, cy+28), fill=(174, 116, 84, 255))
    # Hair, brows, eyes, nose and mouth.
    d.pieslice((cx-82, cy-158, cx+82, cy+5), 180, 360, fill=(24, 25, 29, 255))
    d.polygon([(cx-78, cy-72), (cx-70, cy-145), (cx-15, cy-169), (cx+48, cy-145), (cx+80, cy-85), (cx+54, cy-103), (cx+15, cy-126), (cx-25, cy-108)], fill=(24, 25, 29, 255))
    d.line((cx-48, cy-62, cx-20, cy-67), fill=(57, 39, 34, 255), width=6)
    d.line((cx+20, cy-67, cx+48, cy-62), fill=(57, 39, 34, 255), width=6)
    d.ellipse((cx-43, cy-51, cx-25, cy-34), fill=(24, 27, 30, 255))
    d.ellipse((cx+25, cy-51, cx+43, cy-34), fill=(24, 27, 30, 255))
    d.line((cx, cy-42, cx-5, cy-13), fill=(112, 69, 55, 255), width=4)
    mouth_y = cy+4 if index in (3, 5) else cy+9
    d.arc((cx-24, mouth_y-12, cx+24, mouth_y+18), 5, 175, fill=(83, 42, 39, 255), width=4)
    # Hoodie hood and drawstrings add depth.
    d.arc((cx-84, cy-40, cx+84, cy+125), 185, 355, fill=(103, 112, 128, 210), width=9)
    d.line((cx-23, cy+35, cx-18, cy+105), fill=(185, 185, 181, 170), width=3)
    d.line((cx+23, cy+35, cx+18, cy+105), fill=(185, 185, 181, 170), width=3)

    # Scene-specific props in the foreground.
    if index == 1:
        d.rounded_rectangle((80, 1010, 300, 1055), radius=8, fill=(91, 65, 50, 255))
        d.rectangle((95, 1055, 110, 1150), fill=(64, 47, 39, 255))
        d.rectangle((275, 1055, 290, 1150), fill=(64, 47, 39, 255))
        d.polygon([(150, 1008), (260, 1008), (250, 1035), (155, 1035)], fill=(236, 224, 201, 255))
        d.line((165, 1018, 230, 1018), fill=(93, 92, 91, 200), width=3)
    elif index == 2:
        d.rounded_rectangle((500, 1040, 620, 1100), radius=15, fill=(37, 42, 53, 255))
        d.ellipse((550, 1052, 570, 1072), fill=(255, 190, 96, 255))
    elif index == 4:
        d.rounded_rectangle((85, 1040, 330, 1090), radius=8, fill=(95, 68, 52, 255))
        d.rectangle((100, 1090, 115, 1180), fill=(64, 47, 39, 255))
        d.rectangle((300, 1090, 315, 1180), fill=(64, 47, 39, 255))
        d.rounded_rectangle((150, 1005, 265, 1040), radius=6, fill=(232, 227, 212, 255))
        d.line((165, 1017, 245, 1017), fill=(73, 111, 88, 255), width=4)
    im.save(dest, "JPEG", quality=91, optimize=True)
    print(f"Scene {index}: local illustrated fallback created ({dest.stat().st_size:,} bytes)")

def fetch_scene(prompt: str, dest: Path, index: int) -> None:
    full = (
        "Vertical 9:16 cinematic animated feature-film still, high quality stylized 3D "
        "character animation, expressive natural human emotion, detailed environment, "
        "beautiful cinematic lighting, coherent composition. " + prompt +
        " No text, no logos, no watermark. Character identity must match the supplied description."
    )
    url = "https://image.pollinations.ai/prompt/" + quote(full, safe="") + "?width=720&height=1280&model=flux&nologo=true&seed=" + str(index * 7919)
    last = None
    for attempt in range(1, 4):
        try:
            response = requests.get(url, timeout=(10, 30), headers={"User-Agent":"StoryLab/1.0"})
            response.raise_for_status()
            if not response.headers.get("content-type", "").startswith("image/"):
                raise RuntimeError("Image service returned a non-image response.")
            dest.write_bytes(response.content)
            with Image.open(dest) as im:
                im.verify()
            with Image.open(dest) as im:
                if im.width < 512 or im.height < 900:
                    raise RuntimeError(f"Image too small: {im.size}")
                stat = ImageStat.Stat(im.convert("RGB"))
                if max(stat.stddev) < 8:
                    raise RuntimeError("Generated image appears nearly blank.")
            print(f"Scene {index}: image validated ({dest.stat().st_size:,} bytes)")
            return
        except Exception as exc:
            last = exc
            status = getattr(getattr(exc, "response", None), "status_code", None)
            print(f"Scene {index}, attempt {attempt}/3 failed: {exc}", file=sys.stderr)
            if status in (402, 403):
                print(f"Scene {index}: provider quota/access denied; switching immediately to local illustration.", file=sys.stderr)
                make_local_scene(dest, index)
                return
            if attempt < 3:
                time.sleep(attempt * 3)
    print(f"Scene {index}: remote generation unavailable ({last}); using local illustrated fallback.", file=sys.stderr)
    make_local_scene(dest, index)
    with Image.open(dest) as im:
        im.verify()
    if dest.stat().st_size < 20_000:
        raise RuntimeError(f"Fallback scene {index} failed validation.")


async def make_voice(text: str, voice: str, output: Path) -> None:
    await edge_tts.Communicate(text, voice).save(str(output))

def stamp(seconds: float) -> str:
    ms = round((seconds - int(seconds)) * 1000)
    whole = int(seconds)
    return f"{whole//3600:02}:{(whole%3600)//60:02}:{whole%60:02},{ms:03}"

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=ROOT / "output")
    args = ap.parse_args()
    for binary in ("ffmpeg", "ffprobe"):
        if not shutil.which(binary):
            raise SystemExit(f"Missing required binary: {binary}")
    cfg = json.loads(CFG.read_text(encoding="utf-8"))
    scenes = cfg["scenes"]
    duration = int(cfg["duration_seconds"])
    if sum(int(s["seconds"]) for s in scenes) != duration:
        raise SystemExit("Scene durations must add up to duration_seconds.")
    work = args.output / "work"
    work.mkdir(parents=True, exist_ok=True)
    image_paths = []
    for i, scene in enumerate(scenes, 1):
        dest = work / f"scene_{i:02}.jpg"
        prompt = cfg["protagonist"] + " " + scene["visual"]
        fetch_scene(prompt, dest, i)
        image_paths.append(dest)
    narration = " ".join(s["narration"] for s in scenes)
    voice_file = work / "narration.mp3"
    asyncio.run(make_voice(narration, cfg["voice"], voice_file))
    clips = []
    for i, (scene, img) in enumerate(zip(scenes, image_paths), 1):
        clip = work / f"clip_{i:02}.mp4"
        frames = int(scene["seconds"]) * 24
        # Slow zoom and subtle drift make the still feel like a moving film shot.
        direction = "1" if i % 2 else "-1"
        zoom = "min(zoom+0.00035,1.07)" if direction == "1" else "if(eq(on,1),1.0,max(zoom-0.00035,1.0))"
        vf = f"scale=900:1600:force_original_aspect_ratio=increase,crop=900:1600,zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)+sin(on/35)*5':y='ih/2-(ih/zoom/2)':d={frames}:s=720x1280:fps=24,format=yuv420p"
        run(["ffmpeg","-y","-loop","1","-i",str(img),"-vf",vf,"-frames:v",str(frames),
             "-an","-c:v","libx264","-preset","ultrafast","-crf","25",str(clip)])
        clips.append(clip)
    concat = work / "concat.txt"
    concat.write_text("".join(f"file '{p.resolve()}'\n" for p in clips), encoding="utf-8")
    silent = work / "silent.mp4"
    run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(concat),"-c","copy",str(silent)])
    srt = work / "captions.srt"
    cursor = 0.0
    with srt.open("w", encoding="utf-8") as f:
        for i, scene in enumerate(scenes, 1):
            seconds = int(scene["seconds"])
            f.write(f"{i}\n{stamp(cursor)} --> {stamp(cursor+seconds-0.15)}\n{scene['caption']}\n\n")
            cursor += seconds
    output = args.output / "ai-storytelling-pilot.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)
    subtitles = str(srt.resolve()).replace("\\", "/").replace(":", "\\:")
    run(["ffmpeg","-y","-i",str(silent),"-i",str(voice_file),"-vf",
         f"subtitles='{subtitles}':force_style='FontName=DejaVu Sans,FontSize=13,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV=155'",
         "-map","0:v:0","-map","1:a:0","-t",str(duration),"-r","24",
         "-c:v","libx264","-preset","ultrafast","-crf","24","-pix_fmt","yuv420p",
         "-c:a","aac","-b:a","128k","-af",f"apad,atrim=0:{duration}",
         "-movflags","+faststart",str(output)])
    probe = subprocess.check_output(["ffprobe","-v","error","-show_entries",
        "format=duration,size:stream=codec_type,width,height","-of","json",str(output)], text=True)
    info = json.loads(probe)
    seconds = float(info["format"]["duration"])
    streams = info.get("streams", [])
    if not (44.5 <= seconds <= 45.5):
        raise RuntimeError(f"Unexpected final duration: {seconds:.2f}s")
    if not any(s.get("codec_type") == "audio" for s in streams):
        raise RuntimeError("Final MP4 has no audio stream.")
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    if (video.get("width"), video.get("height")) != (720, 1280):
        raise RuntimeError(f"Unexpected video dimensions: {video}")
    if int(info["format"]["size"]) < 150_000:
        raise RuntimeError("Final MP4 is suspiciously small.")
    print(f"SUCCESS: {output} ({seconds:.2f}s, {info['format']['size']} bytes)")
if __name__ == "__main__":
    main()
