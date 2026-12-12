#!/usr/bin/env python3
"""Orchestrate the isolated English-only cartoon-story pilot."""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import edge_tts

ROOT = Path(__file__).resolve().parents[2]
CARTOON = ROOT / "cartoon_story"
STORY_PATH = CARTOON / "config" / "story.json"


async def make_voice(text: str, voice: str, destination: Path) -> None:
    await edge_tts.Communicate(text, voice).save(str(destination))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--language", choices=("en",), default="en")
    parser.add_argument("--output", type=Path, default=CARTOON / "output")
    args = parser.parse_args()

    blender = shutil.which("blender")
    ffmpeg = shutil.which("ffmpeg")
    if not blender or not ffmpeg:
        raise SystemExit("Blender and FFmpeg must both be installed and available on PATH.")

    story = json.loads(STORY_PATH.read_text(encoding="utf-8"))
    language = args.language
    lines = story["scripts"][language]
    voice = story["voices"][language]
    args.output.mkdir(parents=True, exist_ok=True)
    duration = int(story["duration_seconds"])

    work = args.output / language
    work.mkdir(parents=True, exist_ok=True)
    narration = " ".join(lines)
    audio_path = work / "narration.mp3"
    asyncio.run(make_voice(narration, voice, audio_path))

    scene_script = CARTOON / "scripts" / "render_scene.py"
    frames_dir = work / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [blender, "-b", "--python", str(scene_script), "--",
         "--language", language, "--output", str(work / "silent.mp4"),
         "--story", str(STORY_PATH)],
        check=True,
    )
    rendered_frames = sorted(frames_dir.glob("frame_*.png"))
    expected_frames = duration * int(story["fps"])
    if len(rendered_frames) != expected_frames:
        raise SystemExit(
            f"Blender did not render the complete scene: "
            f"expected {expected_frames} PNG frames, found {len(rendered_frames)}."
        )
    final_video = work / f"cartoon-story-{language}.mp4"
    # Pad narration with silence if it is shorter than the visual timeline.
    subprocess.run(
        [ffmpeg, "-y", "-framerate", str(int(story["fps"])),
         "-i", str(frames_dir / "frame_%04d.png"), "-i", str(audio_path),
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
         "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-b:a", "128k", "-af", f"apad,atrim=0:{duration}",
         "-t", str(duration), "-movflags", "+faststart", str(final_video)],
        check=True,
    )
    subprocess.run(
        ["python", str(CARTOON / "scripts" / "validate_video.py"),
         str(final_video), "--min-seconds", "40", "--max-seconds", "45"],
        check=True,
    )
    print(f"Created: {final_video}")


if __name__ == "__main__":
    main()
