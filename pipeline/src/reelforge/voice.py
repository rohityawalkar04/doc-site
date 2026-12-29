"""Voice synthesis.

edge-tts is used because it returns WordBoundary events: exact per-word offsets,
in 100-nanosecond ticks. That removes the need for any speech alignment step, so
captions cost nothing in time or money.

The engine is pluggable because edge-tts output is not clearly licensed for
commercial reuse. `kokoro` (Apache-2.0) is the rights-clean path.
"""
from __future__ import annotations

import asyncio
import os
import random
import shutil
import subprocess
import time
from pathlib import Path

import edge_tts
import requests

RETRIES = 6
SCENE_GAP = 0.45  # the endpoint rate-limits hard; a small gap is cheaper than a retry
ATTEMPT_TIMEOUT = 70  # seconds; a hung request must never block the reel
PROBE_TIMEOUT = 20  # seconds; a health probe is meant to answer, not to try hard
PROBE_ATTEMPTS = 3  # the endpoint refuses single requests; the build retries 6 times


async def _bounded_edge(text: str, voice_name: str, rate: str, pitch: str, out: Path) -> None:
    await asyncio.wait_for(
        _edge_once(text, voice_name, rate, pitch, out), timeout=PROBE_TIMEOUT
    )


async def _edge_once(text: str, voice: str, rate: str, pitch: str, out_path: Path) -> list[dict]:
    words: list[dict] = []
    with open(out_path, "wb") as f:
        comm = edge_tts.Communicate(
            text, voice, rate=rate, pitch=pitch, boundary="WordBoundary"
        )
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7
                words.append(
                    {
                        "w": chunk["text"],
                        "start": round(start, 4),
                        "end": round(start + chunk["duration"] / 1e7, 4),
                    }
                )
    return words


def _even_words(text: str, seconds: float) -> list[dict]:
    """No boundaries available: distribute words by character length plus pause weights.

    Equal spacing drifts on real speech because "the" and "understanding" are not
    the same length and natural narrators (like MiniMax Speech-02-HD) pause
    briefly after commas and sentences. Adding punctuation pause weights keeps
    karaoke highlights tightly locked to the spoken voice.
    """
    toks = [t for t in text.split() if t]
    if not toks:
        return []
    weights: list[float] = []
    pause_after: list[float] = []
    for i, tok in enumerate(toks):
        base_w = float(len(tok) + 1)
        is_last = i == len(toks) - 1
        p_w = 0.0
        if not is_last:
            if tok.endswith((".", "!", "?")):
                p_w = 5.5
            elif tok.endswith((",", ";", ":")):
                p_w = 3.0
        weights.append(base_w)
        pause_after.append(p_w)
    total = float(sum(weights) + sum(pause_after))
    usable = seconds * 0.96
    out: list[dict] = []
    t = 0.02
    for tok, w, pw in zip(toks, weights, pause_after):
        d = usable * w / total
        out.append({"w": tok, "start": round(t, 4), "end": round(t + d, 4)})
        t += d + (usable * pw / total)
    return out


# --------------------------------------------------------------------- piper
PIPER_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/high/en_US-ryan-high.onnx"
_PIPER: dict[str, object] = {}


def ensure_piper_model(cfg) -> Path:
    """Fetch the voice once per machine. CI has no cache, so this runs each time."""
    model = cfg.path(cfg.get("voice.piper_model", "assets/piper/en_US-ryan-high.onnx"))
    if model.exists():
        return model
    model.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", ".json"):
        url = PIPER_BASE + suffix
        dest = Path(str(model) + suffix)
        print(f"      downloading piper voice {url.rsplit('/', 1)[-1]} ...", flush=True)
        with requests.get(url, stream=True, timeout=300) as r:
            r.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    f.write(chunk)
    return model


def _piper_scene(text: str, model: Path, out_path: Path) -> list[dict]:
    """Local CPU speech. MIT licensed, offline, no rate limit - the CI-safe engine."""
    import wave

    from piper import PiperVoice

    key = str(model)
    if key not in _PIPER:
        _PIPER[key] = PiperVoice.load(key)
    voice = _PIPER[key]

    with wave.open(str(out_path), "wb") as wf:
        voice.synthesize_wav(text, wf)
    with wave.open(str(out_path)) as rd:
        seconds = rd.getnframes() / rd.getframerate()
    return _even_words(text, seconds)


def _scene_prosody(cfg, index: int, total: int, base_rate: str, base_pitch: str) -> tuple[str, str]:
    """Return (rate, pitch) for this scene.

    When `voice.dynamic_pacing` is enabled on vertical reels, open with crisp
    authority (-1% / +0Hz) for strong Shorts retention, hold natural storytelling
    through the body, and ease gently (-5% / -2Hz) on the core Gita insight and
    closing line so key thoughts land cleanly.
    """
    if not cfg.get("voice.dynamic_pacing", False) or total < 4:
        return base_rate, base_pitch
    turn_idx = max(1, int(total * 0.42))
    climax_idx = min(total - 1, turn_idx + 1)
    if index == climax_idx:
        return "-5%", "-2Hz"
    if index == total - 1:
        return "-5%", "-2Hz"
    if index == turn_idx:
        return "-4%", "-1Hz"
    if index == 0:
        return "-1%", "+0Hz"
    return base_rate, base_pitch


def _fal_minimax_speed(cfg, index: int, total: int) -> float:
    """Return MiniMax Speech-02-HD speaking speed for scene index."""
    if not cfg.get("voice.dynamic_pacing", False) or total < 4:
        return 1.0
    turn_idx = max(1, int(total * 0.42))
    climax_idx = min(total - 1, turn_idx + 1)
    if index == 0:
        return 1.03
    if index in (climax_idx, total - 1):
        return 0.94
    if index == turn_idx:
        return 0.96
    return 0.99


def _fal_minimax_scene(text: str, voice_id: str, speed: float, out_path: Path) -> list[dict]:
    """Synthesise studio-quality deep narration via fal.ai MiniMax Speech-02-HD."""
    fal_key = os.environ.get("FAL_KEY", "").strip()
    if not fal_key:
        raise RuntimeError("FAL_KEY not set")

    payload = {
        "text": text,
        "voice_setting": {
            "voice_id": voice_id,
            "speed": round(float(speed), 2),
            "vol": 1.0,
            "pitch": 0,
        },
        "output_format": "url",
    }
    last: Exception | None = None
    for attempt in range(1, 4):
        try:
            r = requests.post(
                "https://fal.run/fal-ai/minimax/speech-02-hd",
                headers={"Authorization": f"Bearer {fal_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=60,
            )
            if r.status_code != 200:
                last = RuntimeError(f"HTTP {r.status_code}: {r.text[:160]}")
                time.sleep(1.5 * attempt)
                continue
            data = r.json()
            audio_url = (data.get("audio") or {}).get("url")
            if not audio_url:
                last = RuntimeError("no audio url in MiniMax response")
                time.sleep(1.5 * attempt)
                continue
            ar = requests.get(audio_url, timeout=60)
            ar.raise_for_status()
            if len(ar.content) <= 2000:
                last = RuntimeError("empty MiniMax audio payload")
                continue
            out_path.write_bytes(ar.content)
            return _even_words(text, duration(out_path))
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * attempt)
    raise RuntimeError(f"fal_minimax TTS failed: {last}")


def synthesise(cfg, scenes: list[dict], audio_dir: Path) -> list[dict]:
    """Writes one audio file per scene. Returns scenes with audio_path + words."""
    audio_dir.mkdir(parents=True, exist_ok=True)
    engine = str(cfg.get("voice.engine", "edge") or "edge").strip().lower()
    voice = cfg.get("voice.name", "en-US-AndrewMultilingualNeural")
    fal_voice = str(cfg.get("voice.fal_voice", "Deep_Voice_Man") or "Deep_Voice_Man")
    base_rate = str(cfg.get("voice.rate", "-2%"))
    base_pitch = str(cfg.get("voice.pitch", "+0Hz"))
    piper_model = ensure_piper_model(cfg) if engine == "piper" else None
    use_fal_minimax = engine == "fal_minimax" and bool(os.environ.get("FAL_KEY", "").strip())
    if engine == "fal_minimax" and not use_fal_minimax:
        print("    ! FAL_KEY not set; falling back to Edge Multilingual voice cleanly", flush=True)

    out: list[dict] = []
    total = len(scenes)
    for i, scene in enumerate(scenes, 1):
        ts = time.time()
        rate, pitch = _scene_prosody(cfg, i - 1, total, base_rate, base_pitch)
        if use_fal_minimax:
            spd = _fal_minimax_speed(cfg, i - 1, total)
            print(f"    voice {i}/{total} (fal_minimax, {fal_voice}, speed={spd:.2f}) ...", flush=True)
            path = audio_dir / f"scene_{i:02d}.mp3"
            try:
                words = _fal_minimax_scene(scene["narration"], fal_voice, spd, path)
            except Exception as exc:  # noqa: BLE001 - graceful Edge fallback keeps CI green
                print(f"      ! fal_minimax failed ({exc}); falling back to edge ({voice})", flush=True)
                words = asyncio.run(_edge_scene(scene["narration"], voice, rate, pitch, path))
                if not words:
                    words = _even_words(scene["narration"], duration(path))
                time.sleep(SCENE_GAP)
        elif engine == "piper":
            print(f"    voice {i}/{total} ({engine}) ...", flush=True)
            path = audio_dir / f"scene_{i:02d}.wav"
            words = _piper_scene(scene["narration"], piper_model, path)
        elif engine == "kokoro":
            print(f"    voice {i}/{total} ({engine}) ...", flush=True)
            path = audio_dir / f"scene_{i:02d}.wav"
            words = _kokoro_scene(scene["narration"], cfg.get("voice.kokoro_voice", "af_heart"), path)
        else:
            print(f"    voice {i}/{total} (edge, rate={rate}, pitch={pitch}) ...", flush=True)
            path = audio_dir / f"scene_{i:02d}.mp3"
            words = asyncio.run(_edge_scene(scene["narration"], voice, rate, pitch, path))
            if not words:
                words = _even_words(scene["narration"], duration(path))
            time.sleep(SCENE_GAP)
        print(f"      {time.time() - ts:.1f}s  {scene['narration'][:52]}", flush=True)
        out.append({**scene, "audio_path": str(path), "words": words})
    return out


async def _edge_scene(text: str, voice: str, rate: str, pitch: str, out_path: Path) -> list[dict]:
    last: Exception | None = None
    for attempt in range(RETRIES):
        try:
            # A hard timeout per attempt. Without it, a hung aiohttp read blocks
            # the whole reel forever - observed at 13 min on a single scene when
            # several reels requested TTS at once.
            words = await asyncio.wait_for(
                _edge_once(text, voice, rate, pitch, out_path), timeout=ATTEMPT_TIMEOUT
            )
            if out_path.stat().st_size > 2000:
                if words:
                    return words
                # Audio arrived without boundaries - degrade, do not fail.
                print("      ! no word boundaries, falling back to even spacing")
                return []
            last = RuntimeError("empty audio")
        except (Exception, asyncio.TimeoutError) as e:  # NoAudioReceived, network, 403, hang
            last = e if not isinstance(e, asyncio.TimeoutError) else RuntimeError(
                f"timed out after {ATTEMPT_TIMEOUT}s"
            )
        # Jittered backoff: parallel retries at a fixed delay just re-collide.
        await asyncio.sleep(0.8 * (attempt + 1) + random.random() * 0.7)
    raise RuntimeError(f"edge-tts failed after {RETRIES} attempts: {last}")


def _kokoro_scene(text: str, voice: str, out_path: Path) -> list[dict]:
    """Local Apache-2.0 TTS. No word timings, so captions fall back to even spacing."""
    from kokoro import KPipeline  # noqa: PLC0415 - optional dependency
    import numpy as np
    import soundfile as sf

    pipe = KPipeline(lang_code="a")
    chunks = []
    for _gs, _ps, audio in pipe(text, voice=voice):
        chunks.append(audio)
    if not chunks:
        raise RuntimeError("kokoro returned no audio")
    audio = np.concatenate(chunks)
    sf.write(str(out_path.with_suffix(".wav")), audio, 24000)
    # No boundaries available: spread words across the measured duration.
    dur = len(audio) / 24000
    toks = [t for t in text.split() if t]
    step = dur / max(1, len(toks))
    return [
        {"w": t, "start": round(i * step, 4), "end": round((i + 1) * step, 4)}
        for i, t in enumerate(toks)
    ]


def duration(path: str | Path) -> float:
    exe = shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("ffprobe not found on PATH")
    res = subprocess.run(
        [exe, "-v", "error", "-show_entries", "format=duration", "-of",
         "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {res.stderr.strip()}")
    return float(res.stdout.strip())


def probe(cfg, tmp: Path) -> tuple[str, bool, str]:
    """Synthesise one short phrase with the configured engine. (engine, ok, detail)

    A presence check cannot tell you that edge-tts is throttling this IP, or that
    a piper download stopped halfway. One real sentence can, in about a second.
    Three attempts for edge-tts: it refuses single requests for transient
    reasons, and one refusal is not evidence that a whole run would fail.
    """
    engine = str(cfg.get("voice.engine", "edge")).lower()
    tmp.mkdir(parents=True, exist_ok=True)
    text = "Health check."
    t = time.time()

    if engine == "fal_minimax" and os.environ.get("FAL_KEY", "").strip():
        fal_voice = str(cfg.get("voice.fal_voice", "Deep_Voice_Man") or "Deep_Voice_Man")
        out = tmp / "probe-minimax.mp3"
        try:
            _fal_minimax_scene(text, fal_voice, 1.0, out)
            return "fal_minimax", True, f"{fal_voice} -> {out.stat().st_size // 1024} KB in {time.time() - t:.1f}s"
        except Exception as exc:  # noqa: BLE001 - fall through to edge fallback check
            print(f"    ! fal_minimax probe failed ({exc}); verifying edge fallback", flush=True)

    if engine == "piper":
        model = ensure_piper_model(cfg)
        out = tmp / "probe-piper.wav"
        _piper_scene(text, model, out)
        return "piper", True, f"{model.name} -> {out.stat().st_size // 1024} KB in {time.time() - t:.1f}s"

    if engine == "kokoro":
        out = tmp / "probe-kokoro"
        _kokoro_scene(text, cfg.get("voice.kokoro_voice", "af_heart"), out)
        wav = out.with_suffix(".wav")
        return "kokoro", True, f"{wav.stat().st_size // 1024} KB in {time.time() - t:.1f}s"

    name = cfg.get("voice.name", "en-US-AndrewMultilingualNeural")
    rate = cfg.get("voice.rate", "+0%")
    pitch = cfg.get("voice.pitch", "+0Hz")
    out = tmp / "probe-edge.mp3"
    out.unlink(missing_ok=True)
    last = "no attempt ran"
    # The endpoint rate-limits hard: the same request that is refused twice
    # usually succeeds on the next try, so a one-shot probe reports a healthy
    # engine as broken and blocks a build that would have worked. Three tries
    # with a short backoff, against the build's own six.
    for attempt in range(PROBE_ATTEMPTS):
        try:
            asyncio.run(_bounded_edge(text, name, rate, pitch, out))
            if out.exists() and out.stat().st_size > 2000:
                return "edge", True, f"{name} -> {out.stat().st_size // 1024} KB in {time.time() - t:.1f}s"
            last = "audio arrived but was empty"
        except Exception as e:  # noqa: BLE001 - the message is the check
            last = type(e).__name__ if not str(e) else f"{type(e).__name__}: {str(e)[:100]}"
        if attempt < PROBE_ATTEMPTS - 1:
            time.sleep(1.0 * (attempt + 1))
    return ("edge", False,
            f"{last} ({PROBE_ATTEMPTS} attempts in {time.time() - t:.0f}s; the build "
            f"itself retries {RETRIES} times, so this can still be a refusal)")
