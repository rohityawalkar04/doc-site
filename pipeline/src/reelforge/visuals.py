"""Background visuals: one mp4 per scene, already 1080x1920 @ 30fps.

Providers
  procedural : ffmpeg `gradients` source. Zero keys, zero licensing questions,
               but identical-looking across videos - a testing default only.
  pexels     : licensed stock footage/stills. Free API key, 200 req/hour.
  local      : files you drop into assets/broll/.
"""
from __future__ import annotations

import hashlib
import os
import re
import random
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

import requests

PEXELS_VIDEO = "https://api.pexels.com/videos/search"
PEXELS_PHOTO = "https://api.pexels.com/v1/search"
POLLINATIONS = "https://image.pollinations.ai/prompt/{prompt}"


class AiQuotaExhausted(RuntimeError):
    """Raised when the hosted image backend has no allocation left.

    generate_image catches this condition once per process. The reel continues
    with distinct cached illustrations where available, then procedural visuals
    only when the cache has no reusable image.
    """

# Zoom/pan variants, cycled per scene for deliberate cinematic rhythm.
MOTIONS = ("in_fast", "out", "right", "in_dramatic", "in", "out", "in", "out_epic")

GRADIENT_ANGLES = [(0, 0, 1080, 1920), (1080, 0, 0, 1920), (0, 1920, 1080, 0), (540, 0, 540, 1920)]


def _run(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(
            "ffmpeg failed\n  cmd: " + " ".join(cmd[:12]) + "...\n  err: "
            + res.stderr.strip()[-1200:]
        )


def _hex(c: str) -> str:
    return "0x" + c.lstrip("#")


# --------------------------------------------------------------------------- procedural
def procedural(cfg, index: int, seconds: float, out: Path) -> Path:
    palette = cfg.get("visuals.palette") or ["#0f0c29", "#302b63", "#24243e"]
    rnd = random.Random(index * 7919)
    cols = rnd.sample(palette, min(3, len(palette))) if len(palette) >= 3 else palette * 3
    x0, y0, x1, y1 = GRADIENT_ANGLES[index % len(GRADIENT_ANGLES)]
    speed = 0.004 + (index % 5) * 0.002
    w = int(cfg.get("visuals.width", 1080))
    h = int(cfg.get("visuals.height", 1920))
    fps = int(cfg.get("visuals.fps", 30))
    src = (
        f"gradients=s={w}x{h}:c0={_hex(cols[0])}:c1={_hex(cols[1])}:c2={_hex(cols[2])}"
        f":nb_colors=3:x0={x0}:y0={y0}:x1={x1}:y1={y1}:speed={speed}:d={seconds:.3f}:r={fps}"
    )
    vf = "vignette=PI/4.2,format=yuv420p"
    if cfg.get("visuals.grain", False):
        vf = "noise=alls=7:allf=t+u," + vf
    _run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", src,
        "-vf", vf,
        "-t", f"{seconds:.3f}", "-r", str(fps),
        "-c:v", "libx264", "-preset", str(cfg.get("visuals.preset", "ultrafast")),
        "-crf", str(cfg.get("visuals.crf", 20)), "-pix_fmt", "yuv420p",
        str(out),
    ])
    return out


# --------------------------------------------------------------------------- helpers
def _fit_filter(cfg, motion: bool) -> str:
    w = int(cfg.get("visuals.width", 1080))
    h = int(cfg.get("visuals.height", 1920))
    fps = int(cfg.get("visuals.fps", 30))
    chain = (
        f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,"
        f"crop={w * 2}:{h * 2},setsar=1"
    )
    if motion:
        chain += (
            f",zoompan=z='1.02+0.0012*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d=1:s={w}x{h}:fps={fps}"
        )
    else:
        chain += f",scale={w}:{h},fps={fps}"
    return chain


def from_video(cfg, src: Path, seconds: float, out: Path) -> Path:
    _run([
        "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(src),
        "-vf", _fit_filter(cfg, motion=False),
        "-t", f"{seconds:.3f}",
        "-c:v", "libx264", "-preset", str(cfg.get("visuals.preset", "ultrafast")),
        "-crf", str(cfg.get("visuals.crf", 20)), "-pix_fmt", "yuv420p",
        "-an", str(out),
    ])
    return out


def from_image(cfg, src: Path, seconds: float, out: Path, motion: str = "in") -> Path:
    """Animate a still with 2x-oversampled zero-jitter Ken Burns zoom or pan.

    Uses `on` (output frame index) rather than the accumulating `zoom` variable
    so each shot's motion is smooth, deterministic, and reproducible.
    """
    fps = int(cfg.get("visuals.fps", 30))
    w = int(cfg.get("visuals.width", 1080))
    h = int(cfg.get("visuals.height", 1920))
    frames = max(2, int(round(seconds * fps)))
    ow, oh = w * 2, h * 2
    centre = "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"

    if motion == "in_fast":
        z = f"'1.00+0.13*(on/{frames})'"
        pos = centre
    elif motion == "in_dramatic":
        z = f"'1.00+0.14*(on/{frames})'"
        pos = f"x='iw/2-(iw/zoom/2)':y='(ih/2-(ih/zoom/2))-(ih*0.02)*(on/{frames})'"
    elif motion == "out":
        z = f"'1.12-0.11*(on/{frames})'"
        pos = centre
    elif motion == "out_epic":
        z = f"'1.14-0.13*(on/{frames})'"
        pos = f"x='iw/2-(iw/zoom/2)':y='(ih/2-(ih/zoom/2))+(ih*0.015)*(1-on/{frames})'"
    elif motion == "left":
        z = "'1.12'"
        pos = f"x='(iw-iw/zoom)*(0.85-0.70*(on/{frames}))':y='ih/2-(ih/zoom/2)'"
    elif motion == "right":
        z = "'1.12'"
        pos = f"x='(iw-iw/zoom)*(0.15+0.70*(on/{frames}))':y='ih/2-(ih/zoom/2)'"
    else:  # "in"
        z = f"'1.00+0.10*(on/{frames})'"
        pos = centre

    vf = (
        f"scale={ow}:{oh}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={ow}:{oh},setsar=1,"
        f"zoompan=z={z}:{pos}:d=1:s={w}x{h}:fps={fps},"
        f"eq=contrast=1.05:saturation=1.10:brightness=0.02,"
        f"cas=0.25,unsharp=3:3:0.25:3:3:0.0,"
        f"scale=in_range=full:out_range=limited,format=yuv420p"
    )
    _run([
        "ffmpeg", "-y", "-loop", "1", "-framerate", str(fps), "-i", str(src),
        "-vf", vf, "-t", f"{seconds:.4f}", "-r", str(fps),
        "-c:v", "libx264", "-preset", str(cfg.get("visuals.preset", "fast")),
        "-crf", str(cfg.get("visuals.crf", 18)), "-pix_fmt", "yuv420p",
        str(out),
    ])
    return out


def _probe_video_duration(path: Path) -> float:
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return max(0.1, float(res.stdout.strip()))


def from_ai_motion_video(cfg, src: Path, seconds: float, out: Path) -> Path:
    """Time-fit and CAS-sharpen a Hailuo AI motion clip to exact scene length."""
    fps = int(cfg.get("visuals.fps", 30))
    w = int(cfg.get("visuals.width", 1080))
    h = int(cfg.get("visuals.height", 1920))
    sd = _probe_video_duration(src)
    ratio = seconds / sd
    vf = (
        f"setpts={ratio:.6f}*PTS,fps={fps},"
        f"scale={w}:{h}:flags=lanczos:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,"
        f"eq=contrast=1.04:saturation=1.08:brightness=0.01,"
        f"cas=0.55,unsharp=3:3:0.35:3:3:0.0,"
        f"trim=duration={seconds:.4f},setpts=PTS-STARTPTS,"
        f"scale=in_range=full:out_range=limited,format=yuv420p"
    )
    _run([
        "ffmpeg", "-y", "-i", str(src), "-vf", vf, "-an",
        "-t", f"{seconds:.4f}", "-r", str(fps),
        "-c:v", "libx264", "-preset", str(cfg.get("visuals.preset", "fast")),
        "-crf", str(cfg.get("visuals.crf", 18)), "-pix_fmt", "yuv420p",
        str(out),
    ])
    return out


# --------------------------------------------------------------------------- pexels
def _cache_dir() -> Path:
    p = Path(os.environ.get("REELFORGE_ROOT", ".")) / "assets" / "cache" / "pexels"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _pexels_candidates(key: str, query: str, orientation: str) -> list[tuple[str, str]]:
    """Every usable (kind, url) for a query, videos first."""
    out: list[tuple[str, str]] = []
    headers = {"Authorization": key}
    try:
        r = requests.get(
            PEXELS_VIDEO,
            headers=headers,
            params={"query": query, "orientation": orientation, "per_page": 30},
            timeout=25,
        )
        if r.status_code == 200:
            for v in r.json().get("videos", []):
                files = sorted(
                    (f for f in v.get("video_files", []) if f.get("height", 0) >= 1280),
                    key=lambda f: f.get("height", 0),
                )
                if files:
                    out.append(("video", files[0]["link"]))
    except requests.RequestException:
        pass
    if not out:
        try:
            r = requests.get(
                PEXELS_PHOTO,
                headers=headers,
                params={"query": query, "orientation": orientation, "per_page": 30},
                timeout=25,
            )
            if r.status_code == 200:
                for p in r.json().get("photos", []):
                    out.append(("photo", p["src"]["portrait"]))
        except requests.RequestException:
            pass
    return out


def _download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 10_000:
        return dest
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
    return dest


# --------------------------------------------------------------------------- ai images
def _ai_cache() -> Path:
    p = Path(os.environ.get("REELFORGE_ROOT", ".")) / "assets" / "cache" / "ai"
    p.mkdir(parents=True, exist_ok=True)
    return p


def image_seed(reel: str, query: str, index: int) -> int:
    """Cache key for one illustration: this reel, this description, this position.

    The reel id is in the key on purpose. Without it the cache was a channel-wide
    pool: any two reels that asked for "a hand drawing a quick line" at scene 6
    got byte-identical bytes, because nothing in the key named the reel - and the
    quota fallback below then borrowed those images to fill other reels.

    With the reel id in the key, a rebuild of the *same* reel is still free - the
    property the 10,000-neuron daily budget depends on - and two reels cannot
    collide. Files written before this change are simply never hit again.
    """
    return int(hashlib.sha1(f"{reel}|{query}|{index}".encode()).hexdigest()[:8], 16)


def image_path(reel: str, seed: int) -> Path:
    """Where one reel's illustration lives: `<reel>--<seed>.jpg`.

    The reel is in the filename as well as the key so the directory can be listed
    per reel - which is what lets a quota-stalled scene borrow an image from the
    same reel and never from another one.
    """
    return _ai_cache() / f"{reel}--{seed:08x}.jpg"


def backend_order(cfg, index: int | None = None) -> list:
    """Generation backends to try, in order, for this config.

    One definition: `generate_image` walks it, and `probe` reports on it, so a
    health check can never promise a backend the build would not use.

    In `hybrid` mode (default V3.1 Gita & Grit):
      - Hero scenes listed in `visuals.hero_image_scenes` (default `[0]`, Scene 1
        Hook) route to Replicate `google/nano-banana` first (~Rs 3.38) for top
        Mahabharata / Vedic accuracy before Hailuo AI motion.
      - All remaining scenes (and health probes where `index is None`) route to
        `fal-ai/flux/schnell` (~Rs 0.26/img) first, keeping total cost ~Rs 16-17.
    """
    backend = str(cfg.get("visuals.ai_backend", "local_sd") or "local_sd").strip().lower()
    if backend == "hybrid":
        hero_scenes = cfg.get("visuals.hero_image_scenes")
        if hero_scenes is None:
            hero_scenes = [0]
        if index is not None and index in hero_scenes:
            return [_gen_replicate, _gen_gemini, _gen_fal, _gen_cloudflare, _gen_pollinations, _gen_local]
        return [_gen_fal, _gen_replicate, _gen_gemini, _gen_cloudflare, _gen_pollinations, _gen_local]
    return {
        "replicate": [_gen_replicate, _gen_fal, _gen_cloudflare, _gen_pollinations, _gen_local],
        "gemini": [_gen_gemini, _gen_replicate, _gen_fal, _gen_cloudflare, _gen_pollinations, _gen_local],
        "nano_banana": [_gen_replicate, _gen_gemini, _gen_fal, _gen_cloudflare, _gen_pollinations, _gen_local],
        "fal": [_gen_fal, _gen_replicate, _gen_gemini, _gen_cloudflare, _gen_pollinations, _gen_local],
        "local_sd": [_gen_local, _gen_cloudflare, _gen_pollinations],
        # Cloudflare is preferred in CI; Pollinations is the hosted fallback
        # when the daily Cloudflare allocation is exhausted or unavailable.
        "cloudflare": [_gen_cloudflare, _gen_pollinations, _gen_local],
        "pollinations": [_gen_pollinations, _gen_cloudflare, _gen_local],
    }.get(backend, [_gen_local, _gen_cloudflare, _gen_pollinations])


def _backend_name(gen) -> str:
    return {
        _gen_replicate: "replicate nano banana",
        _gen_gemini: "gemini nano banana",
        _gen_fal: "fal.ai flux",
        _gen_local: "local diffusion",
        _gen_cloudflare: "cloudflare workers ai",
        _gen_pollinations: "pollinations",
    }.get(gen, getattr(gen, "__name__", "unknown"))


def _backend_hint(gen, cfg) -> str:
    """Why this backend probably refused - the gate's message must be actionable."""
    if gen is _gen_replicate:
        if not os.environ.get("REPLICATE_API_TOKEN", "").strip():
            return "REPLICATE_API_TOKEN not set"
        return "replicate request refused or credits low (see the lines above)"
    if gen is _gen_gemini:
        if not _gemini_api_key():
            return "GEMINI_API_KEY not set"
        return "request refused or quota exhausted (see the lines above)"
    if gen is _gen_fal:
        if not os.environ.get("FAL_KEY", "").strip():
            return "FAL_KEY not set"
        return "fal.ai request refused or credits low (see the lines above)"
    if gen is _gen_cloudflare:
        missing = [k for k in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")
                   if not os.environ.get(k, "").strip()]
        if missing:
            return f"{' / '.join(missing)} not set"
        return "request refused (safety filter or model error - see the lines above)"
    if gen is _gen_local:
        try:
            import diffusers  # noqa: F401
            import torch  # noqa: F401
        except ImportError:
            return "torch/diffusers not installed (requirements-ai.txt)"
        return "the pipeline ran and returned nothing"
    if gen is _gen_pollinations:
        return "throttled or refused (expected on the free anonymous tier)"
    return "no image"


def build_prompt(cfg, query: str) -> str:
    style = " ".join((cfg.get("visuals.style_prompt") or "").split())
    q = " ".join((query or "").split())
    return f"{q}, {style}" if style else q


_PIPE = None
# Per-backend quota flags so exhausting Gemini or Cloudflare does not skip the others.
_AI_QUOTA_EXHAUSTED_BACKENDS: set[str] = set()
_AI_QUOTA_EXHAUSTED = False


def _local_pipe(cfg):
    """Load the local diffusion pipeline once per process (MPS on Apple Silicon)."""
    global _PIPE
    if _PIPE is None:
        import torch
        from diffusers import AutoPipelineForText2Image

        model = cfg.get("visuals.local_model", "stabilityai/sdxl-turbo")
        device = "mps" if torch.backends.mps.is_available() else "cpu"
        dtype = torch.float16 if device == "mps" else torch.float32
        try:
            pipe = AutoPipelineForText2Image.from_pretrained(
                model, torch_dtype=dtype, variant="fp16"
            )
        except Exception:
            pipe = AutoPipelineForText2Image.from_pretrained(model, torch_dtype=dtype)
        pipe.to(device)
        try:
            pipe.set_progress_bar_config(disable=True)
        except Exception:
            pass
        _PIPE = (pipe, torch, device)
    return _PIPE


def _gen_local(cfg, prompt: str, seed: int, dest: Path) -> Path | None:
    """Local text-to-image. Free, unlimited, offline; costs wall-clock time only.

    Turbo/SDXL-turbo checkpoints are distilled: guidance_scale must be 0.0 and
    1-4 steps, otherwise output is washed out.
    """
    try:
        pipe, torch, device = _local_pipe(cfg)
    except Exception as e:
        print(f"    ! local diffusion unavailable ({type(e).__name__}: {e})")
        return None

    w = int(cfg.get("visuals.ai_width", 832))
    h = int(cfg.get("visuals.ai_height", 1216))
    # SDXL requires both dimensions divisible by 8; 1138 silently raises.
    w = (w // 8) * 8
    h = (h // 8) * 8
    steps = int(cfg.get("visuals.local_steps", 2))
    gen = torch.Generator(device="cpu").manual_seed(seed & 0x7FFFFFFF)
    try:
        image = pipe(
            prompt=prompt,
            num_inference_steps=steps,
            guidance_scale=0.0,
            width=w,
            height=h,
            generator=gen,
        ).images[0]
    except Exception as e:
        print(f"    ! local generation failed ({type(e).__name__}: {e})")
        return None
    image.save(dest, quality=95)
    return dest


def _gen_pollinations(cfg, prompt: str, seed: int, dest: Path, *, retries: int | None = None, timeout: int | None = None) -> Path | None:
    """Free image generation via Pollinations.

    Empirically (Nov 2026): `flux` returns 402, `sana` works but is throttled so
    hard that ~1 in 5 requests succeeds. Kept as a secondary backend only.
    """
    w = min(int(cfg.get("visuals.ai_width", 1024)), int(cfg.get("visuals.width", 1080)))
    h = min(int(cfg.get("visuals.ai_height", 1792)), int(cfg.get("visuals.height", 1920)))
    params = {
        "width": w,
        "height": h,
        "seed": seed,
        "model": cfg.get("visuals.ai_model", "sana"),
        "nologo": "true",
        "enhance": "false",
    }
    url = POLLINATIONS.format(prompt=quote(prompt))
    retries = max(1, int(retries if retries is not None else cfg.get("visuals.ai_retries", 4)))
    backoff = float(cfg.get("visuals.ai_backoff", 5))
    timeout = int(timeout if timeout is not None else cfg.get("visuals.ai_timeout", 120))

    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, timeout=timeout)
            if r.status_code == 200 and len(r.content) > 5000:
                dest.write_bytes(r.content)
                return dest
            # 402 here means "throttled on the anonymous tier", not "pay up".
        except requests.RequestException:
            pass
        if attempt < retries - 1:
            time.sleep(backoff * (attempt + 1) * 0.5)
    return None


RISKY_WORDS = {"hand", "hands", "fingers", "palm", "body", "flesh", "skin", "nude", "bare"}
FRAME = "children's storybook illustration, flat vector, wholesome, plain background: "


def _framed(prompt: str, cfg=None) -> str:
    """Add a benign style frame without overriding a format-specific art direction."""
    frame = (cfg.get("visuals.ai_frame_prompt") if cfg is not None else None) or FRAME
    return frame + " " + prompt


def _sanitise_prompt(prompt: str, cfg=None) -> str:
    """Last resort: benign framing plus the words most likely to trip a filter."""
    kept = [w for w in prompt.split() if w.strip(",.!?").lower() not in RISKY_WORDS]
    text = " ".join(kept)
    # tidy artefacts left by removing a word ("a a" / leading article before a verb)
    text = re.sub(r"\b(a|an|the)\s+(?=(a|an|the)\b)", "", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return _framed(text, cfg)


def _gen_cloudflare(cfg, prompt: str, seed: int, dest: Path, steps: int | None = None) -> Path | None:
    """Free hosted images: Cloudflare Workers AI, flux-1-schnell.

    Workers Free gives 10,000 Neurons/day with no card. At roughly 45 Neurons an
    image that is ~200 images/day, so a 13-scene reel costs ~6% of the allowance.
    This is the backend that lets rendering run in CI, where there is no GPU.

    `steps` overrides the configured count so a health probe can ask for the
    cheapest possible image (one step) instead of a shippable one.
    """
    import base64

    acct = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not acct or not token:
        print("    ! CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN not set")
        return None

    model = cfg.get("visuals.cf_model", "@cf/black-forest-labs/flux-1-schnell")

    # flux-1-schnell accepts ONLY prompt and steps. Sending width/height/seed
    # returns "Additional or unevaluated properties ... not allowed" (code 5006).
    # It also always renders a square, which from_image crops to 9:16 - hence the
    # style prompt asks for a centred subject in a vertical composition.
    payload = {
        "prompt": prompt,
        "steps": min(
            int(steps if steps is not None else cfg.get("visuals.cf_steps", 4)), 8
        ),  # flux-schnell caps at 8
    }
    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"

    # flux-1-schnell's safety filter false-positives on dull, benign prompts
    # ("a hand receiving a single gold coin" was rejected as NSFW). Retrying the
    # identical prompt cannot help, so rephrase and try again before giving up -
    # a gradient scene next to twelve illustrations looks broken.
    attempts = [payload, {**payload, "prompt": _framed(prompt, cfg)}]
    soft = _sanitise_prompt(prompt, cfg)
    if soft not in (prompt, attempts[1]["prompt"]):
        attempts.append({**payload, "prompt": soft})

    r = None
    for attempt, body in enumerate(attempts, 1):
        try:
            r = requests.post(
                url,
                headers={"Authorization": f"Bearer {token}"},
                json=body,
                timeout=int(cfg.get("visuals.cf_timeout", 180)),
            )
        except requests.RequestException as e:
            print(f"    ! cloudflare request failed: {e}")
            continue
        if r.status_code == 200:
            break
        try:
            msg = str(r.json().get("errors"))[:180]
        except ValueError:
            msg = r.text[:180]
        nsfw = "NSFW" in msg or "8007" in msg
        if "free allocation" in msg or "upgrade to Cloudflare" in msg:
            raise AiQuotaExhausted(
                "Cloudflare Workers AI daily allocation exhausted (10,000 neurons).\n"
                "  Resets at 00:00 UTC = 05:30 IST.\n"
                "  Builds are the cost: every run regenerates all 13 images unless the\n"
                "  cache is warm, so repeated rebuilds burn the day's allowance."
            )
        print(f"    ! cloudflare {r.status_code} (attempt {attempt}/{len(attempts)})"
              f"{' - safety filter' if nsfw else ''}: {msg}")
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(2 * attempt)

    if r is None:
        # Every attempt died on the network, so there is no response to read.
        # Without this the function raised UnboundLocalError on the line below,
        # which surfaced as an opaque traceback instead of "the provider is down".
        print("    ! cloudflare: every attempt failed at the network level")
        return None
    ctype = r.headers.get("content-type", "")
    if r.status_code == 200 and ctype.startswith("image/"):
        dest.write_bytes(r.content)          # some models stream raw bytes
        return dest

    try:
        body = r.json()
    except ValueError:
        print(f"    ! cloudflare {r.status_code}: {r.text[:200]}")
        return None
    if r.status_code != 200 or not body.get("success", False):
        print(f"    ! cloudflare {r.status_code}: {str(body.get('errors'))[:200]}")
        return None
    b64 = (body.get("result") or {}).get("image")
    if not b64:
        print(f"    ! cloudflare returned no image: {str(body)[:200]}")
        return None
    dest.write_bytes(base64.b64decode(b64))
    _trim_letterbox_bars(dest)
    return dest


def _trim_letterbox_bars(path: Path) -> None:
    """Crop uniform top/bottom/side border bars (grey, white, or black) up to 12%."""
    try:
        from PIL import Image, ImageStat

        with Image.open(path) as src:
            rgb = src.convert("RGB")
            w, h = rgb.size
            if h < 256 or w < 256:
                return
            max_y = int(h * 0.12)
            max_x = int(w * 0.10)

            def _is_bar(box: tuple[int, int, int, int]) -> bool:
                return max(ImageStat.Stat(rgb.crop(box)).stddev) < 8.5

            top = 0
            while top < max_y and _is_bar((0, top, w, top + 4)):
                top += 4
            bot = h
            while (h - bot) < max_y and _is_bar((0, bot - 4, w, bot)):
                bot -= 4
            left = 0
            while left < max_x and _is_bar((left, 0, left + 4, h)):
                left += 4
            right = w
            while (w - right) < max_x and _is_bar((right - 4, 0, right, h)):
                right -= 4

            if top > 0 or bot < h or left > 0 or right < w:
                # Pad inward by 4px to remove any anti-aliased edge seam.
                top = min(max_y, top + (4 if top > 0 else 0))
                bot = max(h - max_y, bot - (4 if bot < h else 0))
                left = min(max_x, left + (4 if left > 0 else 0))
                right = max(w - max_x, right - (4 if right < w else 0))
                if (right - left) >= 256 and (bot - top) >= 256:
                    rgb.crop((left, top, right, bot)).save(path, format="JPEG", quality=94)
    except Exception:  # noqa: BLE001 - best-effort border trim
        return


def _gemini_api_key() -> str:
    for env_name in ("GEMINI_API_KEY", "NANO_BANANA_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    return ""


def _gen_gemini(cfg, prompt: str, seed: int, dest: Path) -> Path | None:
    """Google Gemini Nano Banana image generation (native 9:16 / 16:9)."""
    import base64
    import io
    from PIL import Image

    api_key = _gemini_api_key()
    if not api_key:
        return None

    w = int(cfg.get("visuals.width", 1080))
    h = int(cfg.get("visuals.height", 1920))
    aspect = "9:16" if h > w else "16:9"
    primary_model = str(cfg.get("visuals.gemini_model", "gemini-2.5-flash-image") or "gemini-2.5-flash-image")
    models = [primary_model]
    for fb in ("gemini-3.1-flash-image-preview", "gemini-2.5-flash-image"):
        if fb not in models:
            models.append(fb)

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": aspect},
        },
    }
    timeout = int(cfg.get("visuals.gemini_timeout", 90))
    all_quota = True

    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            r = requests.post(
                url,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=timeout,
            )
        except requests.RequestException as e:
            print(f"    ! gemini ({model}) network error: {e}")
            all_quota = False
            continue

        if r.status_code == 429:
            print(f"    ! gemini ({model}) 429 quota/rate limit: {r.text[:160]}")
            continue
        all_quota = False
        if r.status_code != 200:
            print(f"    ! gemini ({model}) {r.status_code}: {r.text[:180]}")
            continue

        try:
            body = r.json()
        except ValueError:
            print(f"    ! gemini ({model}) non-JSON response")
            continue

        raw_b64 = None
        for cand in body.get("candidates") or []:
            parts = (cand.get("content") or {}).get("parts") or []
            for part in parts:
                inline = part.get("inlineData") or part.get("inline_data") or {}
                if inline.get("data"):
                    raw_b64 = inline["data"]
                    break
            if raw_b64:
                break

        if not raw_b64:
            print(f"    ! gemini ({model}) returned no image bytes")
            continue

        img_bytes = base64.b64decode(raw_b64)
        with Image.open(io.BytesIO(img_bytes)) as im:
            im.convert("RGB").save(dest, format="JPEG", quality=94)
        _trim_letterbox_bars(dest)
        print(f"    [gemini nano banana] {model} -> {dest.name} ({dest.stat().st_size // 1024} KB)")
        return dest

    if all_quota:
        raise AiQuotaExhausted("Gemini Nano Banana returned 429 quota limit on all configured models.")
    return None


def _gen_fal(cfg, prompt: str, seed: int, dest: Path) -> Path | None:
    """Photorealistic native-aspect stills via fal.ai (FLUX Schnell or Nano Banana)."""
    import base64
    import io
    from PIL import Image

    fal_key = os.environ.get("FAL_KEY", "").strip()
    if not fal_key:
        return None

    w = int(cfg.get("visuals.width", 1080))
    h = int(cfg.get("visuals.height", 1920))
    model = str(cfg.get("visuals.fal_model", "fal-ai/flux/schnell") or "fal-ai/flux/schnell").strip()
    url = f"https://fal.run/{model}"

    if "nano-banana" in model:
        payload = {
            "prompt": prompt,
            "aspect_ratio": "9:16" if h > w else "16:9",
            "num_images": 1,
            "output_format": "jpeg",
            "sync_mode": True,
        }
    else:
        payload = {
            "prompt": prompt,
            "image_size": {"width": 768, "height": 1344} if h > w else {"width": 1344, "height": 768},
            "num_inference_steps": int(cfg.get("visuals.fal_steps", 4)),
            "num_images": 1,
            "output_format": "jpeg",
            "sync_mode": True,
            "seed": seed & 0x7FFFFFFF,
        }

    timeout = int(cfg.get("visuals.fal_timeout", 90))
    for attempt in range(1, 3):
        try:
            r = requests.post(
                url,
                headers={"Authorization": f"Bearer {fal_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=timeout,
            )
        except requests.RequestException as e:
            print(f"    ! fal.ai ({model}) attempt {attempt} failed: {e}")
            time.sleep(2 * attempt)
            continue
        if r.status_code == 402 or r.status_code == 429:
            raise AiQuotaExhausted(f"fal.ai ({model}) HTTP {r.status_code}: {r.text[:160]}")
        if r.status_code != 200:
            print(f"    ! fal.ai ({model}) HTTP {r.status_code}: {r.text[:180]}")
            time.sleep(2 * attempt)
            continue
        data = r.json()
        images = data.get("images") or []
        if not images or not images[0].get("url"):
            print(f"    ! fal.ai ({model}) returned no image URL")
            return None
        img_url = str(images[0]["url"])
        if img_url.startswith("data:"):
            raw = base64.b64decode(img_url.split(",", 1)[1])
        else:
            raw = requests.get(img_url, timeout=60).content
        with Image.open(io.BytesIO(raw)) as im:
            im.convert("RGB").save(dest, format="JPEG", quality=94)
        _trim_letterbox_bars(dest)
        print(f"    [fal.ai] {model} -> {dest.name} ({dest.stat().st_size // 1024} KB)")
        return dest
    return None


def _animate_scene_hailuo(cfg, image: Path, seconds: float, out: Path, query: str = "") -> Path | None:
    """Animate a hero scene via fal.ai Hailuo 02 Fast I2V (~Rs 8.67/clip). Returns None on fallback."""
    import base64
    import io
    from PIL import Image

    fal_key = os.environ.get("FAL_KEY", "").strip()
    if not fal_key:
        return None

    try:
        with Image.open(image) as im:
            rgb = im.convert("RGB")
            if rgb.width > 768:
                rgb.thumbnail((768, 1536), Image.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=92)
        data_uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

        motion_prompt = (
            "Photorealistic 35mm epic cinema motion. Subtle living movement: warm golden dust motes "
            "drifting in volumetric sunlight, gentle wind stirring fabric and mist, slow deliberate "
            "cinematic camera push-in, calm powerful atmosphere. Preserve exact faces, subjects, and framing."
        )
        if query:
            motion_prompt = f"{query}. {motion_prompt}"

        headers = {"Authorization": f"Bearer {fal_key}", "Content-Type": "application/json"}
        i2v_url = str(
            cfg.get("visuals.ai_motion_url", "https://queue.fal.run/fal-ai/minimax/hailuo-02-fast/image-to-video")
        )
        sub = requests.post(
            i2v_url,
            headers=headers,
            json={
                "prompt": motion_prompt[:500],
                "image_url": data_uri,
                "duration": "6",
                "prompt_optimizer": True,
            },
            timeout=60,
        )
        if sub.status_code != 200:
            print(f"    ! Hailuo I2V submit HTTP {sub.status_code}: {sub.text[:160]}; using Ken Burns")
            return None
        meta = sub.json()
        status_url = meta.get("status_url")
        response_url = meta.get("response_url")
        if not status_url or not response_url:
            return None

        print(f"    [Hailuo AI Motion] queued {meta.get('request_id')} ...", flush=True)
        deadline = time.time() + int(cfg.get("visuals.ai_motion_timeout", 240))
        while time.time() < deadline:
            time.sleep(4)
            st = requests.get(status_url, headers={"Authorization": f"Bearer {fal_key}"}, timeout=30).json()
            state = st.get("status")
            if state == "COMPLETED":
                res = requests.get(response_url, headers={"Authorization": f"Bearer {fal_key}"}, timeout=30).json()
                vid_url = (res.get("video") or {}).get("url")
                if not vid_url:
                    return None
                raw_mp4 = out.with_suffix(".raw_i2v.mp4")
                _download(vid_url, raw_mp4)
                from_ai_motion_video(cfg, raw_mp4, seconds, out)
                raw_mp4.unlink(missing_ok=True)
                print(f"    [Hailuo AI Motion] rendered {out.name} ({seconds:.2f}s)", flush=True)
                return out
            if state in ("FAILED", "CANCELLED"):
                print(f"    ! Hailuo I2V {state}: {str(st)[:160]}; using Ken Burns")
                return None
        print("    ! Hailuo I2V timed out; using Ken Burns")
    except Exception as exc:  # noqa: BLE001 - graceful fallback keeps CI green
        print(f"    ! Hailuo I2V error ({type(exc).__name__}: {str(exc)[:120]}); using Ken Burns")
    return None


def _gen_replicate(cfg, prompt: str, seed: int, dest: Path) -> Path | None:
    """Generate a hero still via Replicate official models (default google/nano-banana)."""
    import io
    from PIL import Image

    token = os.environ.get("REPLICATE_API_TOKEN", "").strip()
    if not token:
        return None

    w = int(cfg.get("visuals.width", 1080))
    h = int(cfg.get("visuals.height", 1920))
    aspect = "9:16" if h > w else "16:9"
    model = str(cfg.get("visuals.replicate_model", "google/nano-banana") or "google/nano-banana").strip()
    url = f"https://api.replicate.com/v1/models/{model}/predictions"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Prefer": "wait=60",
    }

    if "flux-schnell" in model:
        inp = {
            "prompt": prompt,
            "aspect_ratio": aspect,
            "num_outputs": 1,
            "num_inference_steps": 4,
            "output_format": "jpg",
            "output_quality": 94,
            "seed": seed & 0x7FFFFFFF,
        }
    else:
        inp = {
            "prompt": prompt,
            "aspect_ratio": aspect,
            "output_format": "jpg",
        }

    timeout = int(cfg.get("visuals.replicate_timeout", 90))
    for attempt in range(1, 3):
        try:
            r = requests.post(url, headers=headers, json={"input": inp}, timeout=timeout)
        except requests.RequestException as e:
            print(f"    ! replicate ({model}) attempt {attempt} network error: {e}")
            time.sleep(2 * attempt)
            continue

        if r.status_code == 402:
            raise AiQuotaExhausted(f"Replicate ({model}) HTTP 402 insufficient credit: {r.text[:160]}")
        if r.status_code == 429:
            print(f"    ! replicate ({model}) 429 rate limited; waiting...")
            time.sleep(5 * attempt)
            continue
        if r.status_code not in (200, 201):
            print(f"    ! replicate ({model}) HTTP {r.status_code}: {r.text[:180]}")
            time.sleep(2 * attempt)
            continue

        pred = r.json()
        status = pred.get("status")
        poll_url = (pred.get("urls") or {}).get("get")
        deadline = time.time() + 120
        while status in ("starting", "processing") and poll_url and time.time() < deadline:
            time.sleep(2)
            pr = requests.get(poll_url, headers={"Authorization": f"Bearer {token}"}, timeout=30)
            if pr.status_code != 200:
                break
            pred = pr.json()
            status = pred.get("status")

        if status != "succeeded":
            print(f"    ! replicate ({model}) prediction {status}: {str(pred.get('error'))[:160]}")
            continue

        out_val = pred.get("output")
        img_url = out_val[0] if isinstance(out_val, list) and out_val else (out_val if isinstance(out_val, str) else None)
        if not img_url:
            print(f"    ! replicate ({model}) succeeded with empty output")
            continue

        raw = requests.get(img_url, timeout=60).content
        with Image.open(io.BytesIO(raw)) as im:
            im.convert("RGB").save(dest, format="JPEG", quality=94)
        _trim_letterbox_bars(dest)
        print(f"    [replicate] {model} -> {dest.name} ({dest.stat().st_size // 1024} KB)", flush=True)
        return dest
    return None


def _valid_ai_image(path: Path) -> tuple[bool, str]:
    """Decode and sanity-check an AI image before it can enter the cache or a reel."""
    if not path.is_file() or path.stat().st_size <= 5000:
        return False, "missing or too-small image payload"
    try:
        from PIL import Image, ImageStat

        with Image.open(path) as probe:
            probe.verify()
        with Image.open(path) as source:
            if source.width < 256 or source.height < 256:
                return False, f"image too small: {source.width}x{source.height}"
            sample = source.convert("RGB").resize((64, 64))
            spread = max(ImageStat.Stat(sample).stddev)
            if spread < 1.0:
                return False, "image is effectively a flat/blank frame"
    except Exception as exc:  # noqa: BLE001 - malformed provider payload
        return False, f"image decode failed: {type(exc).__name__}: {str(exc)[:120]}"
    return True, "image decoded and passed visual sanity checks"


def prepare_ai_image(cfg, query: str, index: int, *, reel: str) -> tuple[Path, str]:
    """Generate or reuse one verified AI still. Never substitute gradients or another scene."""
    seed = image_seed(reel, query, index)
    dest = image_path(reel, seed)
    if dest.exists():
        valid, reason = _valid_ai_image(dest)
        if valid:
            print(f"    [AI cache HIT] {dest.name} ({dest.stat().st_size:,} bytes)")
            return dest, f"ai:{seed:08x}"
        print(f"    ! invalid cached illustration {dest.name}: {reason}; regenerating")
        dest.unlink(missing_ok=True)

    image = generate_image(cfg, query, seed, dest, index=index)
    if image is None:
        raise RuntimeError(
            f"no verified AI illustration for scene {index + 1}: {query!r}; "
            "all configured image providers failed. Refusing to render or publish."
        )
    valid, reason = _valid_ai_image(image)
    if not valid:
        image.unlink(missing_ok=True)
        raise RuntimeError(f"AI illustration failed validation for scene {index + 1}: {reason}")
    return image, f"ai:{seed:08x}"


def render_prepared_image(cfg, image: Path, seconds: float, out: Path, index: int, *, query: str = "") -> Path:
    """Animate a previously verified still after voice duration is known.

    Hero scenes listed in `visuals.ai_motion_scenes` (e.g. `[0]` for Scene 1 Hook)
    use Hailuo 02 Fast AI Video Motion when `FAL_KEY` is configured on vertical
    Shorts, with seamless fallback to 2x-oversampled Ken Burns.
    """
    motion_scenes = cfg.get("visuals.ai_motion_scenes") or []
    w = int(cfg.get("visuals.width", 1080))
    h = int(cfg.get("visuals.height", 1920))
    if h > w and index in motion_scenes and os.environ.get("FAL_KEY", "").strip():
        animated = _animate_scene_hailuo(cfg, image, seconds, out, query=query)
        if animated is not None:
            return animated
    motion = MOTIONS[index % len(MOTIONS)] if cfg.get("visuals.animate", True) else "in"
    return from_image(cfg, image, seconds, out, motion)


def generate_image(cfg, query: str, seed: int, dest: Path, *, index: int | None = None) -> Path | None:
    """Generate one illustration into the caller's cache slot for this reel.

    `dest` is named by `image_path(reel, image_seed(reel, query, index))`, so an
    existing file is a rebuild of *this* reel and is reused. The cache never spans
    reels: see `image_seed`.
    """
    if dest.exists():
        valid, reason = _valid_ai_image(dest)
        if valid:
            print(f"    [AI cache HIT] {dest.name} ({dest.stat().st_size:,} bytes)")
            return dest
        print(f"    ! invalid AI cache entry {dest.name}: {reason}; removing")
        dest.unlink(missing_ok=True)
    print(f"    [AI cache MISS] {dest.name}; requesting a new illustration")
    prompt = build_prompt(cfg, query)

    global _AI_QUOTA_EXHAUSTED
    for gen in backend_order(cfg, index=index):
        bname = _backend_name(gen)
        if bname in _AI_QUOTA_EXHAUSTED_BACKENDS or (gen is _gen_cloudflare and _AI_QUOTA_EXHAUSTED):
            continue
        try:
            if gen is _gen_pollinations and cfg.get("visuals.ai_backend") in ("cloudflare", "gemini", "fal", "hybrid", "replicate"):
                # Anonymous fallback is best-effort; don't let throttling turn
                # one scene into several minutes of retries.
                img = gen(cfg, prompt, seed, dest, retries=1, timeout=45)
            else:
                img = gen(cfg, prompt, seed, dest)
        except AiQuotaExhausted as e:
            # This backend's quota is exhausted; skip it for the rest of this run
            # and continue to the next configured provider cleanly.
            _AI_QUOTA_EXHAUSTED_BACKENDS.add(bname)
            if gen is _gen_cloudflare:
                _AI_QUOTA_EXHAUSTED = True
            print(f"    ! {e}")
            continue
        if img is not None:
            valid, reason = _valid_ai_image(img)
            if valid:
                return img
            print(f"    ! {bname} returned an unusable image: {reason}")
            Path(img).unlink(missing_ok=True)
    return None


# --------------------------------------------------------------------------- local
def _local_files() -> list[Path]:
    root = Path(os.environ.get("REELFORGE_ROOT", "."))
    d = root / "assets" / "broll"
    if not d.exists():
        return []
    exts = {".mp4", ".mov", ".m4v", ".jpg", ".jpeg", ".png", ".webp"}
    return sorted(p for p in d.iterdir() if p.suffix.lower() in exts)


# --------------------------------------------------------------------------- entry point
def for_scene(cfg, store, index: int, seconds: float, query: str, out: Path,
              used: set[str] | None = None, *, reel: str) -> tuple[Path, str]:
    provider = cfg.get("visuals.provider", "procedural")
    orientation = cfg.get("visuals.pexels_orientation", "portrait")
    used = used if used is not None else set()
    animate = bool(cfg.get("visuals.animate", True))
    motion = MOTIONS[index % len(MOTIONS)] if animate else "in"

    if provider in ("ai_cartoon", "ai"):
        # AI stills are generated once, before any voice or render work, by
        # pipeline.build - that pre-pass is what makes a failed image abort before
        # a single TTS call is spent, and what keeps a visual-less reel from ever
        # being promoted. Reaching this branch means the pre-pass was bypassed;
        # it used to generate a picture per scene as a side effect of rendering,
        # so a future edit that deleted the pre-pass would fail open instead of
        # failing here.
        raise RuntimeError(
            "AI visuals must be prepared by pipeline.build (visuals.prepare_ai_image) "
            "before for_scene is called; per-scene AI generation is not supported"
        )

    if provider == "pexels":
        key = os.environ.get("PEXELS_API_KEY", "").strip()
        if key:
            cands = [
                c for c in _pexels_candidates(key, query, orientation) if c[1] not in used
            ]
            if not cands:
                # Retry without the dedupe filter rather than repeating a scene.
                cands = _pexels_candidates(key, query, orientation)
            if cands:
                # Rotate by scene index: identical queries still yield different clips.
                kind, url = cands[index % len(cands)]
                used.add(url)
                digest = hashlib.sha1(url.encode()).hexdigest()[:16]
                ext = ".mp4" if kind == "video" else ".jpg"
                cached = _download(url, _cache_dir() / f"{digest}{ext}")
                store.bump_visual(digest)
                if kind == "video":
                    return from_video(cfg, cached, seconds, out), f"pexels:{digest[:8]}"
                return from_image(cfg, cached, seconds, out), f"pexels:{digest[:8]}"
        else:
            print("    ! PEXELS_API_KEY missing, using procedural")

    if provider == "local":
        files = _local_files()
        if files:
            # Least-used file first: stops the same clip appearing in every reel.
            files.sort(key=lambda p: (store.visual_uses(p.name), p.name))
            src = next((f for f in files if f.name not in used), files[0])
            used.add(src.name)
            store.bump_visual(src.name)
            if src.suffix.lower() in {".mp4", ".mov", ".m4v"}:
                return from_video(cfg, src, seconds, out), f"local:{src.name}"
            return from_image(cfg, src, seconds, out), f"local:{src.name}"
        print("    ! assets/broll/ is empty, using procedural")

    return procedural(cfg, index, seconds, out), "procedural"


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


# The image validator intentionally rejects nearly uniform frames. A plain grey
# circle is therefore a poor health probe: a correct minimalist result can fail
# the variance check and trigger a needless provider fallback. Use a representative,
# richly detailed scene so the probe tests actual image quality, not flat artwork.
PROBE_PROMPT = (
    "a richly detailed storybook illustration of a small wooden bridge over a "
    "clear stream at sunrise, leafy trees, layered clouds, warm golden light, "
    "visible wood grain, stones, ripples and varied natural colours"
)


def probe(cfg, tmp: Path) -> list[tuple[str, bool, str]]:
    """One real generation per backend, in the order a build would try them.

    Returns [(name, ok, detail)]. Stops at the first success: the question this
    answers is "can the next reel get images", not "is every optional provider
    up". A backend that raises AiQuotaExhausted is reported as fatal and the
    probe stops there - a fallback that has been tried and refused is still a
    reason not to build.

    Costs about 45 of Cloudflare's 10,000 daily neurons, and only when
    Cloudflare is the backend in play.
    """
    results: list[tuple[str, bool, str]] = []
    tmp.mkdir(parents=True, exist_ok=True)
    dest = tmp / "health-image.jpg"
    for gen in backend_order(cfg):
        name = _backend_name(gen)
        t = time.time()
        try:
            if gen is _gen_cloudflare:
                img = gen(cfg, PROBE_PROMPT, 1, dest, steps=1)
            elif gen is _gen_pollinations:
                # Keep preflight short; full scene generation gets configured retries.
                img = gen(cfg, PROBE_PROMPT, 1, dest, retries=1, timeout=45)
            else:
                img = gen(cfg, PROBE_PROMPT, 1, dest)
            took = time.time() - t
        except AiQuotaExhausted as e:
            reason = (str(e).splitlines() or ["allocation exhausted"])[0]
            results.append((name, False, f"{reason}; trying fallback"))
            continue
        except Exception as e:  # noqa: BLE001 - the message is the check
            results.append((name, False, f"{type(e).__name__}: {str(e)[:120]}"))
            continue
        if img is not None:
            valid, reason = _valid_ai_image(img)
            if valid:
                results.append((name, True, f"{img.stat().st_size // 1024} KB; decoded and verified in {took:.1f}s"))
                break
            results.append((name, False, f"unusable image: {reason} ({took:.1f}s)"))
            Path(img).unlink(missing_ok=True)
            continue
        results.append((name, False, f"{_backend_hint(gen, cfg)} ({took:.1f}s)"))
    # No procedural success marker here: if every image provider fails,
    # health must fail and the pipeline must not spend voice/render/publish resources.
    try:
        dest.unlink()
    except OSError:
        pass
    return results
