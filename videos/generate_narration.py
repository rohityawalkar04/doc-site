#!/usr/bin/env python3
"""Generate natural-sounding offline Kokoro narration, captions and a scene manifest.

Two inputs are supported:

* `--story <id>`  reads `stories/<id>/story.yaml` and writes into `assets/<id>/`.
  This is the story bank the scheduler publishes from.
* no argument    reproduces the original single video from
  `content/first-video-script.md` and `config/first-video-storyboard.yaml`.

Nothing here calls a paid service: Kokoro-82M is Apache-2.0 and runs on the CPU
of a standard GitHub runner.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
ASSET_DIR = ROOT / "assets" / "first-video"
SCRIPT = ROOT / "content" / "first-video-script.md"
MANIFEST = ROOT / "config" / "first-video-manifest.json"
TITLE = "Why You Feel Lost Even When Everything Seems Fine"
VOICE = "am_michael"
MIN_SECONDS = 180
MAX_SECONDS = 360


def narration_text() -> str:
    raw = SCRIPT.read_text(encoding="utf-8")
    marker = "## Voiceover script"
    if marker not in raw:
        raise RuntimeError("voiceover section missing from script")
    text = raw.split(marker, 1)[1]
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    paragraphs = [p.strip() for p in text.splitlines() if p.strip() and not p.startswith("#")]
    return " ".join(paragraphs)


def load_story(story_id: str) -> dict:
    path = ROOT / "stories" / story_id / "story.yaml"
    if not path.is_file():
        raise RuntimeError(f"no story at {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not data.get("scenes"):
        raise RuntimeError(f"{path}: no scenes")
    return data


def story_narration(story: dict) -> str:
    lines = [" ".join(str(scene.get("narration", "")).split())
             for scene in story.get("scenes") or []]
    text = " ".join(line for line in lines if line)
    if not text:
        raise RuntimeError("story has no narration")
    return text


def probe_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True,
    )
    return float(result.stdout.strip())


def synthesize(text: str, wav_path: Path) -> None:
    # Kokoro-82M is open-weight under Apache-2.0 and runs locally on CPU.
    # Do not silently fall back to a lower-quality voice if model inference fails.
    try:
        import numpy as np
        import soundfile as sf
        from kokoro import KPipeline
    except ImportError as exc:
        raise RuntimeError(
            "Kokoro TTS dependencies are missing. Install videos/requirements-voice.txt."
        ) from exc

    pipeline = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
    chunks = []
    for _, _, audio in pipeline(text, voice=VOICE, speed=0.96):
        samples = np.asarray(audio, dtype=np.float32)
        if samples.size:
            chunks.append(samples)
    if not chunks:
        raise RuntimeError("Kokoro returned no narration audio")
    audio = np.concatenate(chunks)
    if not np.isfinite(audio).all():
        raise RuntimeError("Kokoro produced non-finite audio samples")
    peak = float(np.max(np.abs(audio)))
    if peak > 0.999:
        audio = audio * (0.999 / peak)
    sf.write(wav_path, audio, 24000, subtype="PCM_16")


def chunks_for_captions(text: str, max_words: int = 8) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks: list[str] = []
    for sentence in sentences:
        words = sentence.split()
        for start in range(0, len(words), max_words):
            chunks.append(" ".join(words[start:start + max_words]))
    return chunks


def stamp(seconds: float) -> str:
    millis = max(0, int(round(seconds * 1000)))
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    secs, millis = divmod(millis, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"


def write_captions(text: str, duration: float, path: Path) -> None:
    chunks = chunks_for_captions(text)
    weights = [max(1, len(chunk.split())) for chunk in chunks]
    total_words = sum(weights)
    cursor = 0.0
    lines = []
    for index, (chunk, weight) in enumerate(zip(chunks, weights), 1):
        segment = duration * weight / total_words
        end = duration if index == len(chunks) else cursor + segment
        lines.extend([str(index), f"{stamp(cursor)} --> {stamp(end)}", chunk, ""])
        cursor = end
    path.write_text("\n".join(lines), encoding="utf-8")


def scene_durations(duration: float, count: int) -> list[dict]:
    per_scene = duration / count
    return [
        {
            "duration_seconds": round(per_scene, 3) if index < count
            else round(duration - per_scene * (count - 1), 3)
        }
        for index in range(1, count + 1)
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--story", help="publish from stories/<id>/story.yaml")
    args = parser.parse_args(argv)

    if args.story:
        story = load_story(args.story)
        title = str(story.get("title") or args.story)
        text = story_narration(story)
        scene_count = len(story["scenes"])
        asset_dir = ROOT / "assets" / args.story
        manifest_path = ROOT / "config" / f"{args.story}-manifest.json"
    else:
        title = TITLE
        text = narration_text()
        scene_rows = (yaml.safe_load(
            (ROOT / "config" / "first-video-storyboard.yaml").read_text(encoding="utf-8")
        ) or {}).get("scenes") or []
        if len(scene_rows) < 5:
            raise RuntimeError("storyboard must contain at least five scenes")
        scene_count = len(scene_rows)
        asset_dir = ASSET_DIR
        manifest_path = MANIFEST

    asset_dir.mkdir(parents=True, exist_ok=True)
    voice = asset_dir / "narration.wav"
    synthesize(text, voice)
    duration = probe_duration(voice)
    if not MIN_SECONDS <= duration <= MAX_SECONDS:
        raise RuntimeError(
            f"narration is {duration:.1f}s; expected {MIN_SECONDS}-{MAX_SECONDS}s. "
            "Adjust the script or Kokoro speech speed before rendering."
        )
    subtitles = asset_dir / "captions.srt"
    write_captions(text, duration, subtitles)

    scenes = []
    for index, timing in enumerate(scene_durations(duration, scene_count), 1):
        scenes.append({"image": str((asset_dir / f"scene-{index:02d}.png").relative_to(ROOT)),
                       **timing})
    manifest = {
        "title": title,
        "voiceover": str(voice.relative_to(ROOT)),
        "subtitles": str(subtitles.relative_to(ROOT)),
        "music": "",
        "scenes": scenes,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "tts_engine": "Kokoro-82M",
        "voice": VOICE,
        "title": title,
        "narration_seconds": round(duration, 2),
        "caption_count": len(chunks_for_captions(text)),
        "scene_count": len(scenes),
        "manifest": str(manifest_path.relative_to(ROOT)),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
