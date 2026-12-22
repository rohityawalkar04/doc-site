#!/usr/bin/env python3
"""Build the isolated English cartoon story reel from animated 3D scene frames."""
from __future__ import annotations
import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
import edge_tts

ROOT=Path(__file__).resolve().parents[2]
CARTOON=ROOT/"cartoon_story"
STORY=CARTOON/"config"/"story.json"

async def make_voice(text,voice,dest):
    await edge_tts.Communicate(text,voice).save(str(dest))

def run_timed(label, cmd):
    started = time.perf_counter()
    print(f"[timing] {label}: started", flush=True)
    subprocess.run(cmd, check=True)
    elapsed = time.perf_counter() - started
    print(f"[timing] {label}: {elapsed:.1f}s", flush=True)
    return elapsed

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--language",choices=("en",),default="en")
    p.add_argument("--output",type=Path,default=CARTOON/"output")
    p.add_argument("--preview-seconds",type=int,default=0)
    a=p.parse_args()
    blender=shutil.which("blender"); ffmpeg=shutil.which("ffmpeg")
    if not blender or not ffmpeg:
        raise SystemExit("Blender and FFmpeg must be installed.")
    cfg=json.loads(STORY.read_text(encoding="utf-8"))
    full_duration=int(cfg["duration_seconds"])
    duration=a.preview_seconds or full_duration
    if a.preview_seconds and not 8 <= a.preview_seconds < full_duration:
        raise SystemExit(f"Preview duration must be between 8 and {full_duration - 1} seconds.")
    lines=cfg["scripts"]["en"][:2] if a.preview_seconds else cfg["scripts"]["en"]
    started=time.perf_counter()
    a.output.mkdir(parents=True,exist_ok=True)
    work=a.output/"en"; work.mkdir(parents=True,exist_ok=True)
    frames=work/"frames"
    if frames.exists(): shutil.rmtree(frames)
    frames.mkdir(parents=True)
    narration=work/("narration-preview.mp3" if a.preview_seconds else "narration.mp3")
    plan_path=work/("story-plan-preview.json" if a.preview_seconds else "story-plan.json")
    run_timed("Story hook and retention quality gate",[sys.executable,str(CARTOON/"scripts"/"story_quality_gate.py"),"--story",str(STORY),"--output",str(plan_path),*(["--preview-seconds",str(a.preview_seconds)] if a.preview_seconds else [])])
    stage=time.perf_counter()
    asyncio.run(make_voice(" ".join(lines),cfg["voices"]["en"],narration))
    print(f"[timing] Edge TTS: {time.perf_counter()-stage:.1f}s",flush=True)
    render_cmd=[blender,"-b","--python",str(CARTOON/"scripts"/"render_scene.py"),"--",
         "--story",str(STORY),"--output",str(work/"silent.mp4")]
    if a.preview_seconds:
        render_cmd += ["--preview-seconds",str(a.preview_seconds)]
    run_timed("Blender scene rendering",render_cmd)
    frame_rate=int(cfg["render_fps"])
    expected=duration*frame_rate
    rendered=sorted(frames.glob("frame_*.png"))
    if len(rendered)!=expected:
        raise SystemExit(f"Expected {expected} animated frames, got {len(rendered)}.")
    # Timed subtitles mirror the eight narration beats.
    srt=work/("captions-preview.srt" if a.preview_seconds else "captions.srt")
    def stamp(sec):
        ms=round((sec-int(sec))*1000); whole=int(sec)
        hh=whole//3600; mm=(whole%3600)//60; ss=whole%60
        return f"{hh:02}:{mm:02}:{ss:02},{ms:03}"
    with srt.open("w",encoding="utf-8") as f:
        for i,line in enumerate(lines,1):
            start=(i-1)*duration/len(lines); end=i*duration/len(lines)
            f.write(f"{i}\n{stamp(start)} --> {stamp(end)}\n{line}\n\n")
    video=a.output/("cartoon-story-en-preview.mp4" if a.preview_seconds else "cartoon-story-en.mp4")
    # Encode the actual animated frames, not zoomed still images.
    run_timed("FFmpeg encode and mux",[ffmpeg,"-y","-framerate",str(frame_rate),"-i",str(frames/"frame_%04d.png"),
         "-i",str(narration),"-vf",
         "scale=720:1280:flags=lanczos,subtitles="+str(srt).replace(":","\\:")+
         ":force_style='FontName=DejaVu Sans,FontSize=16,PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV=100'",
         "-r",str(cfg.get("output_fps",12)),"-c:v","libx264","-preset","ultrafast","-crf","24","-pix_fmt","yuv420p",
         "-c:a","aac","-b:a","128k","-af",f"apad,atrim=0:{duration}","-t",str(duration),
         "-movflags","+faststart",str(video)])
    min_seconds=8 if a.preview_seconds else 40
    max_seconds=a.preview_seconds+1 if a.preview_seconds else 45
    run_timed("MP4 validation",[sys.executable,str(CARTOON/"scripts"/"validate_video.py"),str(video),
         "--min-seconds",str(min_seconds),"--max-seconds",str(max_seconds)])
    print(f"[timing] TOTAL_PIPELINE_SECONDS={time.perf_counter()-started:.1f}",flush=True)
    print(f"Created: {video}",flush=True)

if __name__=="__main__": main()
