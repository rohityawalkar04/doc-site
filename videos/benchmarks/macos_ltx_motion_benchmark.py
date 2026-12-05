#!/usr/bin/env python3
"""Short local LTX-2.3 MLX motion benchmark for Apple Silicon.

No installation, downloads, cloud APIs, credentials, or Reels integration.
The user must install the reviewed CLI and model weights separately.
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmark-output" / "macos-ltx-motion"
MODEL = "dgrauet/ltx-2.3-mlx-q4"
PROMPT = (
    "Photorealistic cinematic documentary shot, a young adult walking naturally "
    "through a rainy modern city street at blue hour, realistic gait and subtle "
    "arm movement, pedestrians moving naturally in the background, reflections "
    "on wet pavement, steady camera, consistent anatomy, no cuts, no text"
)


def memory_snapshot() -> dict:
    result = {"captured_at": datetime.now(timezone.utc).isoformat()}
    if platform.system() == "Darwin" and shutil.which("vm_stat"):
        proc = subprocess.run(["vm_stat"], capture_output=True, text=True, check=False)
        result["vm_stat"] = proc.stdout[-4000:]
    if platform.system() == "Darwin" and shutil.which("memory_pressure"):
        proc = subprocess.run(["memory_pressure"], capture_output=True, text=True, check=False)
        result["memory_pressure"] = proc.stdout[-2000:]
    return result


def probe_video(path: Path) -> dict:
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe is required; install FFmpeg before running this benchmark.")
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration,size:stream=codec_type,width,height,r_frame_rate",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    metadata = json.loads(proc.stdout)
    stream = next((s for s in metadata.get("streams", []) if s.get("codec_type") == "video"), None)
    if not stream:
        raise RuntimeError(f"No video stream found in {path}")
    return {
        "duration_seconds": round(float(metadata["format"]["duration"]), 3),
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "frame_rate": stream.get("r_frame_rate"),
        "bytes": int(metadata["format"]["size"]),
    }


def run_clip(name: str, prompt: str, image: Path | None, executable: str) -> dict:
    output = OUT / f"{name}.mp4"
    command = [
        executable, "generate", "--prompt", prompt, "--distilled",
        "--model", MODEL, "-f", "49", "--frame-rate", "24",
        "-H", "320", "-W", "576", "-o", str(output),
    ]
    if image:
        command += ["--image", str(image)]
    before = memory_snapshot()
    started = time.perf_counter()
    proc = subprocess.run(command, capture_output=True, text=True, check=False)
    elapsed = time.perf_counter() - started
    after = memory_snapshot()
    if proc.returncode != 0:
        raise RuntimeError(
            f"{name} failed with exit code {proc.returncode}. "
            f"stderr tail:\n{proc.stderr[-5000:]}"
        )
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError(f"{name} completed without producing {output}")
    result = probe_video(output)
    if result["width"] != 576 or result["height"] != 320:
        raise RuntimeError(f"{name} output dimensions were {result['width']}x{result['height']}, expected 576x320")
    if not 1.5 <= result["duration_seconds"] <= 2.5:
        raise RuntimeError(f"{name} output duration {result['duration_seconds']}s is outside expected range")
    return {
        "name": name, "mode": "image_to_video" if image else "text_to_video",
        "model": MODEL, "command": command, "wall_seconds": round(elapsed, 2),
        "video": result, "memory_before": before, "memory_after": after,
        "human_motion_review_required": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True,
                        help="Existing 16:9 Z-Image-Turbo reference image inside videos/.")
    parser.add_argument("--cli", default="ltx-2-mlx")
    args = parser.parse_args()

    if platform.system() != "Darwin" or platform.machine() not in ("arm64", "aarch64"):
        raise SystemExit("Run this benchmark on Apple Silicon macOS, not GitHub-hosted CI.")
    executable = shutil.which(args.cli)
    if not executable:
        raise SystemExit("LTX MLX CLI is missing. Install and review it separately; this script does not install tools.")
    image = args.image.resolve()
    if ROOT not in image.parents or not image.is_file():
        raise SystemExit("Reference image must be an existing file inside videos/.")
    OUT.mkdir(parents=True, exist_ok=True)

    version = subprocess.run([executable, "--version"], capture_output=True, text=True, check=False)
    report = {
        "model": MODEL,
        "runner": "dgrauet/ltx-2-mlx",
        "runner_license": "MIT; verify installed revision",
        "model_license": "LTX-2 Community License; review current terms before monetized use",
        "machine": platform.machine(),
        "macos": platform.mac_ver()[0],
        "python": sys.version,
        "cli": executable,
        "cli_version": (version.stdout or version.stderr).strip()[:1000],
        "benchmark_profile": {"frames": 49, "fps": 24, "width": 576, "height": 320, "model_quantization": "int4"},
        "license_review_required": True,
        "human_visual_review_required": True,
        "clips": [],
    }
    report["clips"].append(run_clip("text-to-video-human-motion", PROMPT, None, executable))
    report["clips"].append(run_clip(
        "image-to-video-reference-motion",
        "Animate the reference image with subtle natural human movement and environmental motion; preserve subject identity, composition and realistic anatomy; steady cinematic camera, no cuts, no morphing, no flicker.",
        image, executable,
    ))
    report["status"] = "benchmark-complete-license-and-human-review-pending"
    report_path = OUT / "report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
