#!/usr/bin/env python3
"""Benchmark Z-Image-Turbo locally on Apple Silicon through MFLUX.

Run only on the creator's Mac. No cloud API, credentials, Reels config, or CI GPU
is involved. The model is quantized to 8-bit by default to fit a 16 GB machine.
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmark-output" / "macos-zimage"
PROMPTS = [
    "Cinematic photorealistic wide establishing shot of a lone young adult standing on a mountain ridge at sunrise, atmospheric golden light, realistic natural landscape, film still, no text, 16:9 composition",
    "Cinematic photorealistic wide shot of a quiet modern Indian city street after rain at blue hour, reflections on pavement, atmospheric practical lighting, realistic film still, no text, 16:9 composition",
    "Cinematic photorealistic wide shot of a young professional sitting by an apartment window at dusk, thoughtful restrained expression, natural city lights, realistic contemporary interior, film still, no text, 16:9 composition",
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quantize", type=int, choices=(4, 8), default=8)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--steps", type=int, default=9)
    args = parser.parse_args()

    if platform.system() != "Darwin" or platform.machine() not in ("arm64", "aarch64"):
        raise SystemExit("This benchmark requires Apple Silicon macOS; run it on the M-series Mac, not GitHub-hosted CI.")
    if not shutil.which("mflux-generate-z-image-turbo"):
        raise SystemExit("MFLUX CLI missing. Install with: uv tool install --upgrade mflux")
    if args.width < 1280 or args.height < 720 or args.width * 9 != args.height * 16:
        raise SystemExit("Benchmark requires at least 1280x720 in exact 16:9 aspect ratio.")
    if args.steps < 8 or args.steps > 12:
        raise SystemExit("Use 8-12 steps for the Z-Image-Turbo benchmark.")

    OUT.mkdir(parents=True, exist_ok=True)
    report = {
        "model": "Tongyi-MAI/Z-Image-Turbo",
        "runner": "mflux-community/mflux",
        "model_license": "Apache-2.0; verify upstream model card at release time",
        "runner_license": "MIT; verify upstream repository at release time",
        "device": "Apple Silicon / MLX",
        "machine": platform.machine(),
        "macOS": platform.mac_ver()[0],
        "python": sys.version,
        "quantize_bits": args.quantize,
        "width": args.width,
        "height": args.height,
        "steps": args.steps,
        "samples": [],
        "human_review_required": True,
    }
    for index, prompt in enumerate(PROMPTS, 1):
        output = OUT / f"zimage-sample-{index}.png"
        cmd = [
            "mflux-generate-z-image-turbo",
            "--prompt", prompt,
            "--width", str(args.width),
            "--height", str(args.height),
            "--seed", str(4200 + index),
            "--steps", str(args.steps),
            "-q", str(args.quantize),
            "--output", str(output),
        ]
        started = time.perf_counter()
        proc = subprocess.run(cmd, capture_output=True, text=True)
        elapsed = time.perf_counter() - started
        if proc.returncode != 0:
            raise RuntimeError(f"Z-Image sample {index} failed:\n{proc.stderr[-5000:]}")
        if not output.is_file() or output.stat().st_size == 0:
            raise RuntimeError(f"Z-Image sample {index} produced no output file.")
        try:
            from PIL import Image
            with Image.open(output) as im:
                width, height = im.size
        except Exception as exc:
            raise RuntimeError(f"Cannot inspect generated image {output}: {exc}") from exc
        if width != args.width or height != args.height:
            raise RuntimeError(f"Sample {index} has unexpected dimensions: {width}x{height}")
        report["samples"].append({
            "prompt": prompt,
            "seed": 4200 + index,
            "seconds": round(elapsed, 2),
            "file": output.name,
            "width": width,
            "height": height,
            "bytes": output.stat().st_size,
        })
        print(f"sample {index}: {elapsed:.1f}s, {width}x{height}", flush=True)

    report["total_generation_seconds"] = round(sum(x["seconds"] for x in report["samples"]), 2)
    report["status"] = "benchmark-complete-human-review-pending"
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
