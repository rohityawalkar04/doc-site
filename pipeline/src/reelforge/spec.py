"""Platform spec: one definition of "this file may be published".

`reelforge verify` prints this for a human; `publish()` calls the same functions
before it spends a quota unit. Two copies of these rules is how a reel could pass
the manual check and still land on the channel at the wrong length - and once it
is uploaded, neither platform lets you fix it in place.

Two deliberate choices:

  * The bounds are the window one file must satisfy across the platforms it is
    uploaded to, not the channel's editorial target. A 45-second reel is short of
    `script.target_seconds` and is still a valid Short, so it is not refused here.
  * Resolution is checked only when the caller passes `expected_size` (that is
    `verify`, which knows the format profile). `publish` checks the aspect ratio,
    which is what the platforms actually require and what the file itself proves.

Loudness is opt-in. A single-pass `loudnorm` can land a few LUFS out, and both
platforms normalise on ingest, so it is a soft miss worth reporting to a human
and not worth refusing an unattended nightly upload over.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

# Seconds. This is the window one file must fit to go to *both* targets, not
# each platform's own maximum: a vertical upload is judged as a Short (<= 60s),
# and 30s is the floor the app-review checklists state, so 30-60 is the reel
# window. Long-form is bounded by the channel's own policy (600s), not by
# YouTube - the platform allows far longer.
DURATION_BOUNDS = {"reel": (30.0, 60.0), "video": (60.0, 600.0)}

# What each format's shape must be, independent of the exact pixel size.
ASPECT = {"reel": 9 / 16, "video": 16 / 9}


def probe(video: str | Path) -> dict:
    """ffprobe as JSON. Raises when the file cannot be read."""
    exe = shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("ffprobe is not on PATH; cannot check the file's spec")
    res = subprocess.run(
        [exe, "-v", "error", "-of", "json", "-show_streams", "-show_format", str(video)],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {video}: {res.stderr.strip()[-400:]}")
    return json.loads(res.stdout)


def _loudness(video: str | Path) -> str:
    res = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(video), "-af", "ebur128=peak=true",
         "-f", "null", "-"],
        capture_output=True, text=True,
    )
    integrated = [line for line in res.stderr.splitlines()
                  if "I:" in line and "LUFS" in line]
    return integrated[-1].split("I:")[-1].strip().split()[0] if integrated else "?"


def checks(video: str | Path, *, fmt: str = "reel",
           expected_size: tuple[int, int] | None = None,
           measure_loudness: bool = False) -> list[tuple[str, bool, str]]:
    """[(label, ok, detail)] for one rendered file. Order is stable for printing."""
    resolved = str(fmt or "reel")
    info = probe(video)
    streams = info.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), {})
    if video_stream is None:
        return [("video stream", False, "none present")]

    width, height = int(video_stream.get("width") or 0), int(video_stream.get("height") or 0)
    num, den = (int(part) for part in str(video_stream.get("r_frame_rate", "0/1")).split("/"))
    fps = num / den if den else 0.0
    duration = float((info.get("format") or {}).get("duration") or 0)
    lo, hi = DURATION_BOUNDS.get(resolved, DURATION_BOUNDS["reel"])

    rows: list[tuple[str, bool, str]] = []
    if expected_size is not None:
        rows.append((f"resolution {expected_size[0]}x{expected_size[1]}",
                     (width, height) == expected_size, f"{width}x{height}"))
    rows += [
        ("aspect 9:16" if resolved == "reel" else "aspect 16:9",
         height > 0 and abs(width / height - ASPECT.get(resolved, 9 / 16)) < 0.01,
         f"{width}x{height}"),
        ("format mp4", Path(video).suffix.lower() == ".mp4", Path(video).suffix),
        ("video h264", video_stream.get("codec_name") == "h264", str(video_stream.get("codec_name"))),
        ("pixel format yuv420p", video_stream.get("pix_fmt") == "yuv420p",
         str(video_stream.get("pix_fmt"))),
        ("frame rate 30", abs(fps - 30) < 0.5, f"{fps:.2f}"),
        ("audio aac", audio_stream.get("codec_name") == "aac", str(audio_stream.get("codec_name"))),
        ("audio 48 kHz", int(audio_stream.get("sample_rate") or 0) == 48000,
         str(audio_stream.get("sample_rate"))),
        ("audio stereo", int(audio_stream.get("channels") or 0) == 2,
         str(audio_stream.get("channels"))),
        (f"duration {lo:.0f}-{hi:.0f}s", lo <= duration <= hi, f"{duration:.1f}s"),
    ]

    if measure_loudness:
        value = _loudness(video)
        try:
            rows.append(("loudness near -16 LUFS", abs(float(value) + 16) < 3, f"{value} LUFS"))
        except (TypeError, ValueError):
            rows.append(("loudness near -16 LUFS", False, f"{value} LUFS"))
    return rows


def violations(video: str | Path, *, fmt: str = "reel") -> list[tuple[str, str]]:
    """The hard-refusal subset: what must stop an upload.

    A file that cannot be probed is a violation, not a pass - "we could not check
    it" has the same consequence as "it is wrong": nobody knows what is being
    published.
    """
    try:
        found = checks(video, fmt=fmt)
    except Exception as exc:  # noqa: BLE001 - the exception is the finding
        return [("unverifiable", f"{type(exc).__name__}: {str(exc)[:160]}")]
    return [(label, detail) for label, ok, detail in found if not ok]
