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
    shot_count = 8
    if len(rendered_frames) != shot_count:
        raise SystemExit(
            f"Blender did not render all keyframes: "
            f"expected {shot_count} PNG images, found {len(rendered_frames)}."
        )

    final_video = work / f"cartoon-story-{language}.mp4"
    fps = int(story["fps"])
    width, height = int(story["width"]), int(story["height"])
    shot_frames = duration * fps // shot_count
    inputs = []
    filters = []
    video_labels = []
    for index, frame_path in enumerate(rendered_frames):
        inputs.extend(["-loop", "1", "-framerate", str(fps),
                       "-t", str(duration / shot_count), "-i", str(frame_path)])
        label = f"v{index}"
        filters.append(
            f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},"
            f"zoompan=z='min(zoom+0.0007,1.07)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={shot_frames}:s={width}x{height}:fps={fps},setsar=1[{label}]"
        )
        video_labels.append(f"[{label}]")

    filters.append(
        "".join(video_labels) +
        f"concat=n={shot_count}:v=1:a=0[vout]"
    )
    # Animate the rendered 3D keyframes with lightweight FFmpeg camera motion.
    subprocess.run(
        [ffmpeg, "-y", *inputs, "-i", str(audio_path),
         "-filter_complex", ";".join(filters),
         "-map", "[vout]", "-map", f"{shot_count}:a:0",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
         "-af", f"apad,atrim=0:{duration}", "-t", str(duration),
         "-movflags", "+faststart", str(final_video)],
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
