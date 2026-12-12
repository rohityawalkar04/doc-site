#!/usr/bin/env python3
"""Build the isolated English cartoon story reel from animated 3D scene frames."""
from __future__ import annotations
import argparse
import asyncio
import json
import shutil
import subprocess
from pathlib import Path
import edge_tts

ROOT=Path(__file__).resolve().parents[2]
CARTOON=ROOT/"cartoon_story"
STORY=CARTOON/"config"/"story.json"

async def make_voice(text,voice,dest):
    await edge_tts.Communicate(text,voice).save(str(dest))

def run(cmd):
    subprocess.run(cmd,check=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--language",choices=("en",),default="en")
    p.add_argument("--output",type=Path,default=CARTOON/"output")
    a=p.parse_args()
    blender=shutil.which("blender"); ffmpeg=shutil.which("ffmpeg")
    if not blender or not ffmpeg:
        raise SystemExit("Blender and FFmpeg must be installed.")
    cfg=json.loads(STORY.read_text(encoding="utf-8"))
    lines=cfg["scripts"]["en"]; duration=int(cfg["duration_seconds"])
    a.output.mkdir(parents=True,exist_ok=True)
    work=a.output/"en"; work.mkdir(parents=True,exist_ok=True)
    frames=work/"frames"
    if frames.exists(): shutil.rmtree(frames)
    frames.mkdir(parents=True)
    narration=work/"narration.mp3"
    asyncio.run(make_voice(" ".join(lines),cfg["voices"]["en"],narration))
    run([blender,"-b","--python",str(CARTOON/"scripts"/"render_scene.py"),"--",
         "--story",str(STORY),"--output",str(work/"silent.mp4")])
    frame_rate=int(cfg["render_fps"])
    expected=duration*frame_rate
    rendered=sorted(frames.glob("frame_*.png"))
    if len(rendered)!=expected:
        raise SystemExit(f"Expected {expected} animated frames, got {len(rendered)}.")
    # Timed subtitles mirror the eight narration beats.
    srt=work/"captions.srt"
    def stamp(sec):
        ms=round((sec-int(sec))*1000); whole=int(sec)
        hh=whole//3600; mm=(whole%3600)//60; ss=whole%60
        return f"{hh:02}:{mm:02}:{ss:02},{ms:03}"
    with srt.open("w",encoding="utf-8") as f:
        for i,line in enumerate(lines,1):
            start=(i-1)*duration/len(lines); end=i*duration/len(lines)
            f.write(f"{i}\\n{stamp(start)} --> {stamp(end)}\\n{line}\\n\\n")
    video=a.output/"cartoon-story-en.mp4"
    # Encode the actual animated frames, not zoomed still images.
    run([ffmpeg,"-y","-framerate",str(frame_rate),"-i",str(frames/"frame_%04d.png"),
         "-i",str(narration),"-vf",
         "scale=720:1280:flags=lanczos,subtitles="+str(srt).replace(":","\\:")+
         ":force_style='FontName=DejaVu Sans,FontSize=16,PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV=100'",
         "-r","12","-c:v","libx264","-preset","ultrafast","-crf","24","-pix_fmt","yuv420p",
         "-c:a","aac","-b:a","128k","-af",f"apad,atrim=0:{duration}","-t",str(duration),
         "-movflags","+faststart",str(video)])
    run(["python",str(CARTOON/"scripts"/"validate_video.py"),str(video),
         "--min-seconds","40","--max-seconds","45"])
    print(f"Created: {video}")

if __name__=="__main__": main()
