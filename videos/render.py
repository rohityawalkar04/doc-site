#!/usr/bin/env python3
"""Render an approved long-form video with per-scene Ken Burns motion and FFmpeg QA.

All source media must already exist inside videos/. No network calls or paid APIs.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ALLOWED_MEDIA = {".png", ".jpg", ".jpeg", ".webp", ".wav", ".mp3", ".srt"}


def run(command: list[str]) -> str:
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    return result.stdout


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


def render(manifest_path: Path, output_path: Path) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    scenes = manifest.get("scenes")
    if not isinstance(scenes, list) or len(scenes) < 5:
        raise ValueError("manifest.scenes must contain at least five scenes")
    voice = workspace_path(manifest.get("voiceover", ""))
    subtitles = workspace_path(manifest.get("subtitles", ""))
    music = workspace_path(manifest.get("music", ""), required=False)

    normalized: list[tuple[Path, float]] = []
    total = 0.0
    for index, scene in enumerate(scenes, 1):
        image = workspace_path(scene.get("image", ""))
        duration = float(scene.get("duration_seconds", 0))
        if duration < 5:
            raise ValueError(f"scene {index} duration_seconds must be at least 5")
        normalized.append((image, duration))
        total += duration
    if not 180 <= total <= 600:
        raise ValueError(f"target duration must be 180-600 seconds; manifest totals {total:.1f}s")

    voice_duration = float(run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(voice)
    ]).strip())
    if abs(voice_duration - total) > 2.0:
        raise ValueError(
            f"voiceover duration ({voice_duration:.1f}s) must match scene timeline "
            f"({total:.1f}s) within 2s"
        )

    output_path = output_path.resolve()
    if ROOT not in output_path.parents or output_path.suffix.lower() != ".mp4":
        raise ValueError("output must be an .mp4 inside videos/")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Animate every still with a restrained, alternating Ken Burns push/pull.
    # This creates motion without downloading footage or calling a paid service.
    with tempfile.TemporaryDirectory(prefix="scene-render-", dir=output_path.parent) as tmp:
        temp = Path(tmp)
        concat_file = temp / "scenes.concat.txt"
        segment_paths: list[Path] = []
        for index, (image, duration) in enumerate(normalized):
            segment = temp / f"scene-{index:03d}.mp4"
            frames = max(1, round(duration * 30))
            direction = "1" if index % 2 == 0 else "-1"
            if direction == "1":
                zoom = "min(zoom+0.00025,1.12)"
            else:
                zoom = "if(eq(on,0),1.12,max(zoom-0.00025,1.0))"
            vf = (
                "scale=1920:1080:force_original_aspect_ratio=increase,"
                "crop=1920:1080,"
                f"zoompan=z='{zoom}':d=1:s=1920x1080:fps=30,"
                "setsar=1,format=yuv420p"
            )
            run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-loop", "1", "-framerate", "30", "-i", str(image),
                "-vf", vf, "-frames:v", str(frames), "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-pix_fmt", "yuv420p", str(segment)
            ])
            segment_paths.append(segment)
        concat_file.write_text(
            "".join(f"file '{p.as_posix()}'\n" for p in segment_paths),
            encoding="utf-8"
        )
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-i", str(voice)
        ]
        if music:
            cmd += ["-stream_loop", "-1", "-i", str(music)]
            audio_filter = (
                "[1:a]loudnorm=I=-16:TP=-1.5:LRA=11[voice];"
                "[2:a]volume=0.10[music];"
                "[voice][music]amix=inputs=2:duration=first:"
                "dropout_transition=3[aout]"
            )
            cmd += ["-filter_complex", audio_filter, "-map", "0:v:0", "-map", "[aout]"]
        else:
            cmd += [
                "-map", "0:v:0", "-map", "1:a:0",
                "-af", "loudnorm=I=-16:TP=-1.5:LRA=11"
            ]
        subtitle_filter = (
            f"subtitles='{str(subtitles).replace(chr(92), chr(92)*2).replace(':', chr(92)+':')}'"
            ":force_style='FontName=DejaVu Sans,FontSize=26,PrimaryColour=&H00FFFFFF,"
            "OutlineColour=&H00101010,BorderStyle=1,Outline=3,Shadow=1,Alignment=2,"
            "MarginV=52'"
        )
        cmd += [
            "-vf", subtitle_filter, "-t", f"{total:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart",
            str(output_path)
        ]
        run(cmd)

    metadata = json.loads(run([
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration,size:stream=codec_type,width,height,r_frame_rate",
        "-of", "json", str(output_path)
    ]))
    streams = metadata.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(metadata["format"]["duration"])
    if not video or not audio:
        raise RuntimeError("render QA failed: video and audio streams are both required")
    if (video.get("width"), video.get("height")) != (1920, 1080):
        raise RuntimeError("render QA failed: expected 1920x1080")
    if video.get("r_frame_rate") != "30/1":
        raise RuntimeError("render QA failed: expected 30fps")
    if abs(duration - total) > 2.0:
        raise RuntimeError(f"render QA failed: output duration {duration:.1f}s != {total:.1f}s")
    return {
        "output": str(output_path.relative_to(ROOT)),
        "duration_seconds": round(duration, 2),
        "width": 1920, "height": 1080, "fps": 30,
        "scene_count": len(normalized),
        "motion": "Ken Burns per scene",
        "audio_normalization": "EBU R128 target -16 LUFS",
        "bytes": int(metadata["format"]["size"]),
        "qa": "passed"
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default="config/first-video-manifest.example.json")
    parser.add_argument("--output", default="out/first-video.mp4")
    args = parser.parse_args()
    result = render(workspace_manifest(args.manifest), ROOT / args.output)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
