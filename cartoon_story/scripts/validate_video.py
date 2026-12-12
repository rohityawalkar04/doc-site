#!/usr/bin/env python3
"""Fail the build if the generated MP4 is missing or outside duration bounds."""
import argparse
import json
import shutil
import subprocess
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("video", type=Path)
p.add_argument("--min-seconds", type=float, default=40)
p.add_argument("--max-seconds", type=float, default=45)
args = p.parse_args()

ffprobe = shutil.which("ffprobe")
if not ffprobe:
    raise SystemExit("ffprobe is required.")
if not args.video.is_file() or args.video.stat().st_size < 100_000:
    raise SystemExit(f"Output missing or unexpectedly small: {args.video}")

result = subprocess.run(
    [ffprobe, "-v", "error", "-show_entries", "format=duration",
     "-show_entries", "stream=codec_type,width,height", "-of", "json", str(args.video)],
    check=True, capture_output=True, text=True,
)
metadata = json.loads(result.stdout)
duration = float(metadata["format"]["duration"])
streams = metadata.get("streams", [])
video = next((s for s in streams if s.get("codec_type") == "video"), None)
audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
if not args.min_seconds <= duration <= args.max_seconds:
    raise SystemExit(f"Duration {duration:.2f}s outside {args.min_seconds}-{args.max_seconds}s.")
if not video or video.get("width") != 720 or video.get("height") != 1280:
    raise SystemExit("Video stream missing or dimensions are not 720x1280.")
if not audio:
    raise SystemExit("Audio stream missing.")
print(f"Validated {args.video}: {duration:.2f}s, 720x1280, audio present.")
