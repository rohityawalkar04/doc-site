#!/usr/bin/env python3
"""Render a short cinematic story from AI scene stills, narration and FFmpeg."""
from __future__ import annotations
import argparse, asyncio, json, shutil, subprocess, sys, time
from pathlib import Path
from urllib.parse import quote
import requests
from PIL import Image, ImageStat
import edge_tts

ROOT = Path(__file__).resolve().parent
CFG = ROOT / "story.json"

def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)

def fetch_scene(prompt: str, dest: Path, index: int) -> None:
    full = (
        "Vertical 9:16 cinematic animated feature-film still, high quality stylized 3D "
        "character animation, expressive natural human emotion, detailed environment, "
        "beautiful cinematic lighting, coherent composition. " + prompt +
        " No text, no logos, no watermark. Character identity must match the supplied description."
    )
    url = "https://image.pollinations.ai/prompt/" + quote(full, safe="") + "?width=720&height=1280&model=flux&nologo=true"
    last = None
    for attempt in range(1, 4):
        try:
            response = requests.get(url, timeout=(20, 120), headers={"User-Agent":"StoryLab/1.0"})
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
            print(f"Scene {index}, attempt {attempt}/3 failed: {exc}", file=sys.stderr)
            time.sleep(attempt * 3)
    raise RuntimeError(f"Could not generate scene {index}; refusing to create a blank/placeholder video. Last error: {last}")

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
        frames = int(scene["seconds"]) * 12
        # Slow zoom and subtle drift make the still feel like a moving film shot.
        direction = "1" if i % 2 else "-1"
        zoom = "min(zoom+0.0008,1.07)" if direction == "1" else "if(eq(on,1),1.0,max(zoom-0.0008,1.0))"
        vf = f"scale=900:1600:force_original_aspect_ratio=increase,crop=900:1600,zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)+sin(on/35)*5':y='ih/2-(ih/zoom/2)':d={frames}:s=720x1280:fps=12,format=yuv420p"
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
         f"subtitles='{subtitles}':force_style='FontName=DejaVu Sans,FontSize=18,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV=110'",
         "-map","0:v:0","-map","1:a:0","-t",str(duration),"-r","12",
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
