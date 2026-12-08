#!/usr/bin/env python3
"""Generate natural-sounding offline Kokoro narration, captions and a scene manifest."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSET_DIR = ROOT / "assets" / "first-video"
SCRIPT = ROOT / "content" / "first-video-script.md"
MANIFEST = ROOT / "config" / "first-video-manifest.json"
TITLE = "Why You Feel Lost Even When Everything Seems Fine"
VOICE = "am_michael"


def narration_text() -> str:
    raw = SCRIPT.read_text(encoding="utf-8")
    marker = "## Voiceover script"
    if marker not in raw:
        raise RuntimeError("voiceover section missing from script")
    text = raw.split(marker, 1)[1]
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    paragraphs = [p.strip() for p in text.splitlines() if p.strip() and not p.startswith("#")]
    return " ".join(paragraphs)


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


def main() -> None:
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    text = narration_text()
    voice = ASSET_DIR / "narration.wav"
    synthesize(text, voice)
    duration = probe_duration(voice)
    if not 180 <= duration <= 360:
        raise RuntimeError(
            f"narration is {duration:.1f}s; expected 180-360s. "
            "Adjust the script or Kokoro speech speed before rendering."
        )
    subtitles = ASSET_DIR / "captions.srt"
    write_captions(text, duration, subtitles)
    storyboard = ROOT / "config" / "first-video-storyboard.yaml"
    import yaml
    storyboard_data = yaml.safe_load(storyboard.read_text(encoding="utf-8"))
    scene_rows = storyboard_data.get("scenes", [])
    if len(scene_rows) < 5:
        raise RuntimeError("storyboard must contain at least five scenes")
    per_scene = duration / len(scene_rows)
    scenes = [
        {
            "image": f"assets/first-video/scene-{i:02d}.png",
            "duration_seconds": round(per_scene, 3) if i < len(scene_rows)
            else round(duration - per_scene * (len(scene_rows) - 1), 3)
        }
        for i in range(1, len(scene_rows) + 1)
    ]
    manifest = {
        "title": TITLE,
        "voiceover": "assets/first-video/narration.wav",
        "subtitles": "assets/first-video/captions.srt",
        "music": "",
        "scenes": scenes,
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "tts_engine": "Kokoro-82M",
        "voice": VOICE,
        "narration_seconds": round(duration, 2),
        "caption_count": len(chunks_for_captions(text)),
        "scene_count": len(scenes),
        "manifest": str(MANIFEST.relative_to(ROOT))
    }, indent=2))


if __name__ == "__main__":
    main()
