#!/usr/bin/env python3
"""Render an approved long-form video from a scene manifest using FFmpeg.

This renderer never generates, downloads, or silently substitutes visual assets.
All inputs must already exist inside the isolated videos/ workspace.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ALLOWED_MEDIA = {".png", ".jpg", ".jpeg", ".webp", ".wav", ".mp3", ".srt"}


def workspace_path(value: str, *, required: bool = True) -> Path | None:
    if not value and not required:
        return None
    path = (ROOT / value).resolve()
    if ROOT not in path.parents:
        raise ValueError(f"asset path escapes videos workspace: {value}")
    if path.suffix.lower() not in ALLOWED_MEDIA:
        raise ValueError(f"unsupported media type: {path.suffix}")
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def workspace_manifest(value: str) -> Path:
    path = (ROOT / value).resolve()
    if ROOT not in path.parents or path.suffix.lower() != ".json":
        raise ValueError("manifest must be a JSON file inside videos/")
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def ffmpeg_escape(path: Path) -> str:
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def render(manifest_path: Path, output_path: Path) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    scenes = manifest.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("manifest.scenes must be a non-empty list")
    voice = workspace_path(manifest.get("voiceover", ""))
    subtitles = workspace_path(manifest.get("subtitles", ""))
    music = workspace_path(manifest.get("music", ""), required=False)

    normalized = []
    total = 0.0
    for index, scene in enumerate(scenes, 1):
        image = workspace_path(scene.get("image", ""))
        duration = float(scene.get("duration_seconds", 0))
        if duration <= 0:
            raise ValueError(f"scene {index} duration_seconds must be positive")
        normalized.append((image, duration))
        total += duration
    if not 180 <= total <= 300:
        raise ValueError(f"target duration must be 180-300 seconds; manifest totals {total:.1f}s")
    voice_probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
        "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(voice)],
        check=True, capture_output=True, text=True)
    voice_duration = float(voice_probe.stdout.strip())
    if abs(voice_duration - total) > 2.0:
        raise ValueError(f"voiceover duration ({voice_duration:.1f}s) must match scene timeline ({total:.1f}s) within 2s")

    output_path = output_path.resolve()
    if ROOT not in output_path.parents or output_path.suffix.lower() != ".mp4":
        raise ValueError("output must be an .mp4 inside videos/")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    concat_file = output_path.parent / "scenes.concat.txt"
    lines = []
    for image, duration in normalized:
        escaped = str(image).replace("'", "'\\''")
        lines.extend([f"file '{escaped}'", f"duration {duration:.3f}"])
    lines.append(f"file '{str(normalized[-1][0]).replace(chr(39), chr(39)+chr(92)+chr(39)+chr(39))}'")
    concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    filters = ["scale=1920:1080:force_original_aspect_ratio=increase",
               "crop=1920:1080", "fps=30", "format=yuv420p"]
    filters.append(f"subtitles='{ffmpeg_escape(subtitles)}':force_style='FontName=Arial,FontSize=22,Outline=2,Shadow=1,Alignment=2'")
    cmd = ["ffmpeg", "-hide_banner", "-y", "-f", "concat", "-safe", "0",
           "-i", str(concat_file), "-i", str(voice)]
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(music)]
        audio_filter = "[1:a]volume=1.0[voice];[2:a]volume=0.12[music];[voice][music]amix=inputs=2:duration=first:dropout_transition=2[aout]"
        cmd += ["-filter_complex", audio_filter, "-map", "0:v:0", "-map", "[aout]"]
    else:
        cmd += ["-map", "0:v:0", "-map", "1:a:0"]
    cmd += ["-vf", ",".join(filters), "-t", str(total), "-c:v", "libx264",
            "-preset", "medium", "-crf", "19", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", str(output_path)]
    subprocess.run(cmd, check=True)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
        "format=duration,size:stream=codec_type,width,height", "-of", "json",
        str(output_path)], check=True, capture_output=True, text=True)
    metadata = json.loads(probe.stdout)
    video_stream = next((s for s in metadata.get("streams", []) if s.get("codec_type") == "video"), None)
    if not video_stream or video_stream.get("width") != 1920 or video_stream.get("height") != 1080:
        raise RuntimeError("render QA failed: expected 1920x1080 video stream")
    duration = float(metadata["format"]["duration"])
    if not 180 <= duration <= 300:
        raise RuntimeError(f"render QA failed: output duration {duration:.1f}s is outside 180-300s")
    return {"output": str(output_path.relative_to(ROOT)), "duration_seconds": round(duration, 2),
            "width": 1920, "height": 1080, "bytes": int(metadata["format"]["size"]),
            "qa": "passed"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default="config/first-video-manifest.example.json")
    parser.add_argument("--output", default="out/first-video.mp4")
    args = parser.parse_args()
    manifest = workspace_manifest(args.manifest)
    result = render(manifest, ROOT / args.output)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
