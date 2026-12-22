#!/usr/bin/env python3
"""Dedicated entry point for the isolated 3D cartoon reel workflow.

The current pilot shares the established Blender scene renderer in cartoon_story.
Keeping this wrapper separate gives the new workflow its own namespace and output
location without copying or mutating the regular English/Hindi ReelForge code.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "cartoon_story" / "scripts" / "run_pipeline.py"
DEFAULT_OUTPUT = ROOT / "3d_cartoon_reel" / "output"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--preview-seconds", type=int, default=0)
    args = parser.parse_args()
    if not ENGINE.is_file():
        raise SystemExit(f"Shared Blender renderer is missing: {ENGINE}")
    args.output.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        str(ENGINE),
        "--language", "en",
        "--output", str(args.output),
    ]
    if args.preview_seconds:
        command += ["--preview-seconds", str(args.preview_seconds)]
    print("Starting isolated 3D Cartoon Reel render...", flush=True)
    return subprocess.run(command, cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
