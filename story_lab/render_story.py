#!/usr/bin/env python3
"""Render a quality-gated, cinematic 9:16 story short."""
from __future__ import annotations
import argparse, asyncio, json, math, shutil, subprocess, sys, time
from pathlib import Path
from urllib.parse import quote
import requests
from PIL import Image, ImageStat
import edge_tts

ROOT = Path(__file__).resolve().parent
CFG = ROOT / "story.json"
FPS, WIDTH, HEIGHT, OVERLAP = 24, 720, 1280, 0.35

def run(cmd):
    subprocess.run(cmd, check=True)

def probe(path):
    raw = subprocess.check_output(["ffprobe","-v","error","-show_entries",
        "format=duration,size:stream=codec_type,codec_name,width,height,sample_rate",
        "-of","json",str(path)], text=True)
    return json.loads(raw)

# The anonymous Pollinations endpoint applies a per-IP free-generation cooldown.
# Keep requests spaced out so consecutive scenes do not trip its 402 FREE_LIMIT response.
LAST_IMAGE_SUCCESS_AT = 0.0
FREE_IMAGE_COOLDOWN_SECONDS = 47

def fetch_scene(prompt, style, dest, index):
    global LAST_IMAGE_SUCCESS_AT
    full = f"{style} {prompt} Cinematic composition, expressive natural body language, emotionally readable face. " \
           "Same protagonist identity and exact outfit as all other scenes. No typography, captions, logos or watermark."
    # A fixed seed plus a repeated identity block gives the image model the best chance of preserving the character.
    url = "https://image.pollinations.ai/prompt/" + quote(full, safe="") + \
          f"?width={WIDTH}&height={HEIGHT}&model=flux&nologo=true&seed=742019"
    last = None
    for attempt in range(1, 4):
        try:
            # The public free endpoint allows roughly one fresh image per 45 seconds per IP.
            wait = FREE_IMAGE_COOLDOWN_SECONDS - (time.monotonic() - LAST_IMAGE_SUCCESS_AT)
            if LAST_IMAGE_SUCCESS_AT and wait > 0:
                print(f"Pollinations free-tier cooldown: waiting {wait:.1f}s before scene {index}.")
                time.sleep(wait)

            response = requests.get(url, timeout=(15, 90), headers={"User-Agent":"StoryLab/2.0"})
            if response.status_code == 402:
                try:
                    error = response.json().get("error", {})
                    error_code = error.get("code", "")
                    error_message = error.get("message", "Payment required")
                except ValueError:
                    error_code, error_message = "", "Payment required"
                if error_code == "FREE_LIMIT" and attempt < 3:
                    retry_after = response.headers.get("Retry-After", "")
                    try:
                        delay = max(FREE_IMAGE_COOLDOWN_SECONDS, float(retry_after))
                    except (TypeError, ValueError):
                        delay = FREE_IMAGE_COOLDOWN_SECONDS
                    print(f"Pollinations free limit reached; retrying scene {index} in {delay:.0f}s.")
                    time.sleep(delay)
                    continue
                raise RuntimeError(f"Pollinations returned HTTP 402 ({error_code or 'PAYMENT_REQUIRED'}): {error_message}")
            response.raise_for_status()
            if not response.headers.get("content-type","").startswith("image/"):
                raise RuntimeError("Image provider did not return an image.")
            dest.write_bytes(response.content)
            with Image.open(dest) as im:
                im.verify()
            with Image.open(dest) as im:
                # Pollinations commonly returns portrait 576x1024 even when 720x1280 is requested.
                # This valid 9:16 source is safely upscaled by the scene renderer.
                image_size = im.size
                if im.width < 540 or im.height < 960:
                    raise RuntimeError(f"Image resolution too small: {image_size}")
                if max(ImageStat.Stat(im.convert("RGB")).stddev) < 8:
                    raise RuntimeError("Image appears blank or nearly uniform.")
            LAST_IMAGE_SUCCESS_AT = time.monotonic()
            print(f"Validated scene {index}: {image_size[0]}x{image_size[1]}")
            return
        except Exception as exc:
            last = exc
            print(f"Scene {index}, attempt {attempt}/3: {exc}", file=sys.stderr)
            if attempt < 3 and not (isinstance(exc, RuntimeError) and "HTTP 402" in str(exc)):
                time.sleep(attempt * 4)
    # Do not silently ship primitive placeholder art as if it were the requested AI visual quality.
    raise RuntimeError(f"Scene {index} image generation failed after 3 attempts: {last}")

async def make_voice(text, voice, output, rate, pitch):
    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(str(output))

def stamp(seconds):
    ms = round((seconds - int(seconds)) * 1000)
    whole = int(seconds)
    return f"{whole//3600:02}:{(whole%3600)//60:02}:{whole%60:02},{ms:03}"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=ROOT / "output")
    args = ap.parse_args()
    for binary in ("ffmpeg","ffprobe"):
        if not shutil.which(binary):
            raise SystemExit(f"Missing required binary: {binary}")
    cfg = json.loads(CFG.read_text(encoding="utf-8"))
    scenes, duration = cfg["scenes"], int(cfg["duration_seconds"])
    if sum(int(s["seconds"]) for s in scenes) != duration:
        raise SystemExit("Scene durations must add up to duration_seconds.")
    work = args.output / "work"
    work.mkdir(parents=True, exist_ok=True)
    images, clips = [], []
    style = cfg.get("visual_style","Premium cinematic 3D animated film still.")
    protagonist = cfg["protagonist"]
    for i, scene in enumerate(scenes, 1):
        img = work / f"scene_{i:02}.jpg"
        fetch_scene(protagonist + " " + scene["visual"], style, img, i)
        images.append(img)

    voice_file = work / "narration.mp3"
    narration = " ".join(s["narration"] for s in scenes)
    asyncio.run(make_voice(narration, cfg["voice"], voice_file,
                           cfg.get("voice_rate","-4%"), cfg.get("voice_pitch","-2Hz")))

    # Render slightly overlapping clips, then use short dissolves instead of abrupt cuts.
    for i, (scene, img) in enumerate(zip(scenes, images), 1):
        seconds = int(scene["seconds"]) + (OVERLAP if i < len(scenes) else 0)
        frames = round(seconds * FPS)
        clip = work / f"clip_{i:02}.mp4"
        zoom = "min(zoom+0.00022,1.055)" if i % 2 else "min(zoom+0.00018,1.045)"
        xpan = "iw/2-(iw/zoom/2)+sin(on/48)*7"
        ypan = "ih/2-(ih/zoom/2)+cos(on/60)*5"
        vf = (f"scale=900:1600:force_original_aspect_ratio=increase,crop=900:1600,"
              f"zoompan=z='{zoom}':x='{xpan}':y='{ypan}':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS},"
              f"eq=contrast=1.035:saturation=1.08:brightness=0.005,format=yuv420p")
        run(["ffmpeg","-y","-loop","1","-i",str(img),"-vf",vf,"-frames:v",str(frames),
             "-an","-c:v","libx264","-preset","veryfast","-crf","21","-pix_fmt","yuv420p",str(clip)])
        clips.append(clip)

    # Cross-dissolve scene changes; offsets preserve the exact requested total runtime.
    inputs, filters = [], []
    for clip in clips:
        inputs += ["-i",str(clip)]
    current = "[0:v]"
    elapsed = 0.0
    for idx in range(1,len(clips)):
        elapsed += int(scenes[idx-1]["seconds"])
        out = f"[v{idx}]"
        filters.append(f"{current}[{idx}:v]xfade=transition=fade:duration={OVERLAP}:offset={elapsed:.2f}{out}")
        current = out
    silent = work / "visual.mp4"
    run(["ffmpeg","-y",*inputs,"-filter_complex",";".join(filters),
         "-map",current,"-t",str(duration),"-r",str(FPS),"-an",
         "-c:v","libx264","-preset","veryfast","-crf","21","-pix_fmt","yuv420p",str(silent)])

    # Create an original, royalty-free ambient music bed from soft synthesized tones.
    music = work / "ambient-bed.wav"
    music_expr = (
        "aevalsrc=0.10*sin(2*PI*110*t)+0.055*sin(2*PI*164.81*t)+"
        "0.035*sin(2*PI*220*t)+0.018*sin(2*PI*329.63*t):s=48000:d="
        + str(duration)
    )
    run(["ffmpeg","-y","-f","lavfi","-i",music_expr,"-af",
         f"lowpass=f=900,afade=t=in:st=0:d=2,afade=t=out:st={duration-3}:d=3,volume=0.20",
         "-ac","2",str(music)])

    srt = work / "captions.srt"
    cursor = 0.0
    with srt.open("w",encoding="utf-8") as f:
        for i, scene in enumerate(scenes,1):
            seconds = int(scene["seconds"])
            f.write(f"{i}\n{stamp(cursor+0.15)} --> {stamp(cursor+seconds-0.15)}\n{scene['caption']}\n\n")
            cursor += seconds

    output = args.output / "ai-storytelling-pilot.mp4"
    output.parent.mkdir(parents=True,exist_ok=True)
    subtitles = str(srt.resolve()).replace("\\","/").replace(":","\\:")
    style = ("FontName=DejaVu Sans,FontSize=15,Bold=1,PrimaryColour=&H00FFFFFF,"
             "OutlineColour=&H00101010,BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV=145")
    run(["ffmpeg","-y","-i",str(silent),"-i",str(voice_file),"-i",str(music),"-vf",
         f"subtitles='{subtitles}':force_style='{style}'",
         "-filter_complex","[1:a]highpass=f=90,lowpass=f=11000,acompressor=threshold=0.10:ratio=2.5:attack=15:release=220:makeup=1.4[voice];[2:a]volume=0.22[music];[voice][music]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95[aout]",
         "-map","0:v:0","-map","[aout]","-t",str(duration),"-r",str(FPS),
         "-c:v","libx264","-preset","veryfast","-crf","21","-pix_fmt","yuv420p",
         "-c:a","aac","-b:a","160k","-movflags","+faststart",str(output)])

    info = probe(output)
    seconds = float(info["format"]["duration"])
    streams = info.get("streams",[])
    video = next((s for s in streams if s.get("codec_type")=="video"),{})
    audio = next((s for s in streams if s.get("codec_type")=="audio"),{})
    if not duration-0.5 <= seconds <= duration+0.5:
        raise RuntimeError(f"Unexpected duration: {seconds:.2f}s")
    if (video.get("width"),video.get("height")) != (WIDTH,HEIGHT):
        raise RuntimeError(f"Unexpected video dimensions: {video}")
    if video.get("codec_name") != "h264" or audio.get("codec_name") != "aac":
        raise RuntimeError(f"Unexpected playback codecs: video={video}, audio={audio}")
    if int(info["format"]["size"]) < 500_000:
        raise RuntimeError("Output file is suspiciously small.")
    # Decode the entire file to catch corrupt frames/audio before uploading the artifact.
    run(["ffmpeg","-v","error","-i",str(output),"-f","null","-"])
    print(f"SUCCESS: {output} | {seconds:.2f}s | {WIDTH}x{HEIGHT} | H.264/AAC | {info['format']['size']} bytes")

if __name__ == "__main__":
    main()
