#!/usr/bin/env python3
"""Orchestrate the isolated cartoon-story pilot."""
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
    parser.add_argument("--language", choices=("en", "hi", "both"), default="both")
    parser.add_argument("--output", type=Path, default=CARTOON / "output")
    args = parser.parse_args()

    blender = shutil.which("blender")
    ffmpeg = shutil.which("ffmpeg")
    if not blender or not ffmpeg:
        raise SystemExit("Blender and FFmpeg must both be installed and available on PATH.")

    story = json.loads(STORY_PATH.read_text(encoding="utf-8"))
    languages = ("en", "hi") if args.language == "both" else (args.language,)
    args.output.mkdir(parents=True, exist_ok=True)
    duration = int(story["duration_seconds"])

    for language in languages:
        lines = story["scripts"][language]
        voice = story["voices"][language]
        work = args.output / language
        work.mkdir(parents=True, exist_ok=True)
        narration = " ".join(lines)
        audio_path = work / "narration.mp3"
        asyncio.run(make_voice(narration, voice, audio_path))

        scene_script = CARTOON / "scripts" / "render_scene.py"
        silent_video = work / "silent.mp4"
        subprocess.run(
            [blender, "-b", "--python", str(scene_script), "--",
             "--language", language, "--output", str(silent_video),
             "--story", str(STORY_PATH)],
            check=True,
        )
        final_video = work / f"cartoon-story-{language}.mp4"
        # Pad the narration tail with silence instead of truncating the 42s animation
        # when the spoken script is shorter than the visual timeline.
        subprocess.run(
            [ffmpeg, "-y", "-i", str(silent_video), "-i", str(audio_path),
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
