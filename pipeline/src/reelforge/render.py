"""Assembly. Each scene becomes its own audio+video part, the parts concat, then
one final pass burns captions and ducks music under the voice.

Splitting per scene costs one extra encode but makes a broken reel a visible
artifact (one bad scene) instead of an opaque 300-line filtergraph failure.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def _run(cmd: list[str], what: str) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"{what} failed\n  err: {res.stderr.strip()[-1500:]}")


def probe_duration(path: str | Path) -> float:
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {res.stderr.strip()}")
    return float(res.stdout.strip())


def scene_audio(src: str | Path, seconds: float, out: Path, rate: int = 48000,
                intro_pad: float = 0.0) -> Path:
    """Pad (never trim) to the scene length so word offsets stay valid."""
    af_parts = []
    if intro_pad > 0:
        ms = int(round(intro_pad * 1000))
        af_parts.append(f"adelay={ms}|{ms}")
    af_parts.append(f"apad=whole_dur={seconds:.4f}")
    af_parts.append(f"aresample={rate}")
    _run([
        "ffmpeg", "-y", "-i", str(src),
        "-af", ",".join(af_parts),
        "-t", f"{seconds:.4f}", "-ac", "2", "-ar", str(rate),
        "-c:a", "aac", "-b:a", "192k", str(out),
    ], "scene audio")
    return out


def concat(parts: list[Path], out: Path, listfile: Path, with_audio: bool) -> Path:
    listfile.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    _run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
        "-c", "copy", str(out),
    ], f"concat ({'av' if with_audio else 'video only'})")
    return out


def concat_xfade(parts: list[Path], durations: list[float], out: Path, *,
                 xfade_dur: float = 0.24, fps: int = 30,
                 reveal_index: int | None = None) -> Path:
    """Join video scenes with beat-synced smooth dissolves (xfade)."""
    if len(parts) <= 1 or xfade_dur <= 0:
        return concat(parts, out, out.with_suffix(".txt"), with_audio=False)

    cmd = ["ffmpeg", "-y"]
    for p in parts:
        cmd += ["-i", str(p)]
    fg = []
    prev = "[0:v]"
    offset = 0.0
    for i in range(1, len(parts)):
        offset += float(durations[i - 1])
        nxt = f"[v{i}]" if i < len(parts) - 1 else "[vout]"
        is_reveal = reveal_index is not None and i == reveal_index
        trans = "fadewhite" if is_reveal else "fade"
        dur_xf = min(0.28, xfade_dur + 0.04) if is_reveal else xfade_dur
        fg.append(
            f"{prev}[{i}:v]xfade=transition={trans}:duration={dur_xf:.2f}:offset={offset:.3f}{nxt}"
        )
        prev = nxt
    cmd += [
        "-filter_complex", ";".join(fg),
        "-map", "[vout]", "-r", str(fps),
        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
        str(out),
    ]
    _run(cmd, "xfade assembly")
    return out


def make_scrim(width: int, height: int, out: Path) -> Path:
    """Create RGBA top + lower-third dark gradient scrim for crisp mobile captions."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        fy = y / height
        alpha = 0
        if fy < 0.20:
            t = 1.0 - (fy / 0.20)
            alpha = int(145 * (t ** 1.5))
        elif fy > 0.56:
            t = (fy - 0.56) / 0.44
            alpha = int(205 * (t ** 1.35))
        if alpha > 0:
            draw.line([(0, y), (width, y)], fill=(8, 8, 12, alpha))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


def ensure_music_bed(work: Path, seconds: float = 30.0) -> Path | None:
    """Synthesise a quiet fallback pad when neither assets/music nor DSP is active."""
    bed = work / "music_bed.wav"
    if bed.exists():
        return bed
    expr = (
        "0.14*sin(2*PI*110*t)*(0.55+0.45*sin(2*PI*0.05*t))"
        "+0.10*sin(2*PI*164.81*t)*(0.5+0.5*sin(2*PI*0.037*t+1.1))"
        "+0.07*sin(2*PI*220*t)*(0.5+0.5*sin(2*PI*0.061*t+2.3))"
        "+0.05*sin(2*PI*329.63*t)*(0.5+0.5*sin(2*PI*0.043*t))"
    )
    _run([
        "ffmpeg", "-y", "-f", "lavfi",
        "-i", f"aevalsrc={expr}:s=48000:d={seconds:.1f}",
        "-af", "lowpass=f=900,tremolo=f=0.15:d=0.5,afade=t=in:d=1.5,"
               f"afade=t=out:st={seconds - 2:.1f}:d=2",
        "-ac", "2", str(bed),
    ], "music bed")
    return bed


def find_music(cfg, reel_id: str = "") -> Path | None:
    d = cfg.path(cfg.get("audio.music_dir", "assets/music"))
    if not d.exists():
        return None
    tracks = sorted(p for p in d.iterdir() if p.suffix.lower() in {".mp3", ".wav", ".m4a", ".aac"})
    if not tracks:
        return None
    if reel_id and len(tracks) > 1:
        import hashlib
        idx = int(hashlib.sha1(reel_id.encode()).hexdigest()[:8], 16) % len(tracks)
        return tracks[idx]
    return tracks[0]


_FILTERS: str | None = None


def has_filter(name: str) -> bool:
    """Detect optional filters (ass/drawtext) instead of assuming a full build."""
    global _FILTERS
    if _FILTERS is None:
        res = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True)
        _FILTERS = res.stdout
    return f" {name} " in _FILTERS


def final(video: Path, voice: Path, captions, music: Path | None,
          out: Path, cfg, total_seconds: float, subtitles: Path | None = None,
          *, scrim: Path | None = None, pre_mixed: bool = False) -> Path:
    """captions: list[{png,start,end}] | Path (.ass) | None. subtitles: soft .srt."""
    w = int(cfg.get("visuals.width", 1080))
    h = int(cfg.get("visuals.height", 1920))
    fps = int(cfg.get("visuals.fps", 30))
    sr = int(cfg.get("audio.sample_rate", 48000))
    vol = float(cfg.get("audio.music_volume", 0.30))
    duck = bool(cfg.get("audio.duck", True))
    playback_speed = float(cfg.get("audio.playback_speed", 1.0))
    if not 0.5 <= playback_speed <= 2.0:
        raise ValueError(f"audio.playback_speed must be between 0.5 and 2.0, got {playback_speed}")

    pngs = captions if isinstance(captions, list) else None
    ass = captions if isinstance(captions, Path) else None

    cmd = ["ffmpeg", "-y", "-i", str(video), "-i", str(voice)]
    nxt = 2
    music_idx = None
    if music and not pre_mixed:
        cmd += ["-stream_loop", "-1", "-i", str(music)]
        music_idx = nxt
        nxt += 1
    scrim_idx = None
    if scrim is not None and scrim.exists():
        cmd += ["-loop", "1", "-i", str(scrim)]
        scrim_idx = nxt
        nxt += 1
    subs_idx = None
    if subtitles is not None:
        cmd += ["-i", str(subtitles)]
        subs_idx = nxt
        nxt += 1
    for item in pngs or []:
        cmd += ["-loop", "1", "-framerate", str(fps), "-i", item["png"]]
        item["_idx"] = nxt
        nxt += 1

    vchain = f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    if scrim_idx is not None:
        vchain += f"[vbase];[vbase][{scrim_idx}:v]overlay=0:0:shortest=1,vignette=PI/6.2"

    if ass is not None:
        fonts_dir = cfg.path("assets/fonts")
        esc = str(ass).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        prefix = ""
        if fonts_dir.exists():
            fesc = str(fonts_dir).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
            prefix = f"fontsdir='{fesc}':"
        vchain += f",ass={prefix}filename='{esc}'"

    if scrim_idx is not None and total_seconds > 2.0:
        fade_out_st = max(0.5, total_seconds - 0.75)
        vchain += f",fade=t=in:st=0:d=0.25,fade=t=out:st={fade_out_st:.2f}:d=0.75"

    if pngs:
        slide_px = int(cfg.get("captions.slide_px", 22))
        slide_s = float(cfg.get("captions.slide_s", 0.18))
        parts = [vchain + "[c0]"]
        for i, item in enumerate(pngs):
            label = f"[c{i}]"
            nxt_label = f"[c{i + 1}]"
            if slide_px and slide_s > 0:
                s0 = item["start"]
                y = f"'({slide_px}*max(0,1-(t-{s0:.3f})/{slide_s:.2f}))'"
                pos = f"x=0:y={y}"
            else:
                pos = "0:0"
            parts.append(
                f"{label}[{item['_idx']}:v]overlay={pos}:"
                f"enable='between(t,{item['start']:.3f},{item['end']:.3f})'{nxt_label}"
            )
        vchain = ";".join(parts)
        vchain += f";[c{len(pngs)}]format=yuv420p[v]"
    else:
        vchain += ",format=yuv420p[v]"

    if pre_mixed:
        achain = "[1:a]anull[a0n]"
    else:
        if music_idx is not None:
            if duck:
                achain = (
                    f"[{music_idx}:a]volume={vol},atrim=0:{total_seconds:.3f}[m];"
                    f"[m][1:a]sidechaincompress=threshold=0.03:ratio=12:attack=20:release=400[d];"
                    f"[1:a][d]amix=inputs=2:duration=first:normalize=0[a0]"
                )
            else:
                achain = (
                    f"[{music_idx}:a]volume={vol},atrim=0:{total_seconds:.3f}[m];"
                    f"[1:a][m]amix=inputs=2:duration=first:normalize=0[a0]"
                )
        else:
            achain = "[1:a]anull[a0]"
        lufs = float(cfg.get("audio.target_lufs", -14))
        achain += f";[a0]loudnorm=I={lufs}:TP=-1.5:LRA=9[a0n]"

    vchain += f";[v]setpts=PTS/{playback_speed:.4f}[vfast]"
    achain += f";[a0n]atempo={playback_speed:.4f}[afast]"

    cmd += [
        "-filter_complex", vchain + ";" + achain,
        "-map", "[vfast]", "-map", "[afast]",
        "-t", f"{total_seconds / playback_speed:.3f}",
        "-r", str(fps),
        "-c:v", "libx264", "-preset", str(cfg.get("visuals.final_preset", "medium")),
        "-crf", str(cfg.get("visuals.final_crf", 18)),
        "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
        "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(sr), "-ac", "2",
        "-movflags", "+faststart",
        str(out),
    ]
    if subs_idx is not None:
        cmd[-1:-1] = [
            "-map", f"{subs_idx}:s",
            "-c:s", "mov_text",
            "-metadata:s:s:0", "language=eng",
        ]
    _run(cmd, "final render")
    return out


def frame_from(clip: Path, out: Path, at: float = 1.0) -> Path:
    """One JPEG frame from a rendered scene, for a thumbnail."""
    _run([
        "ffmpeg", "-y", "-ss", f"{at:.2f}", "-i", str(clip),
        "-frames:v", "1", "-q:v", "2", str(out),
    ], "thumbnail frame")
    return out


def thumbnail(cfg, frame: Path, out: Path, title: str) -> Path:
    """1280x720 thumbnail: the scene's own art, darkened, with the title on it.

    Deliberately not a separate image generation: the thumbnail should look like
    the video it belongs to, and one more paid image per video is a cost with no
    creative gain. Text is drawn with the same font the captions use.
    """
    from PIL import Image, ImageDraw, ImageFont

    from .captions_png import font_path

    tw, th = 1280, 720
    img = Image.open(frame).convert("RGB")
    # cover-crop, never letterbox: a thumbnail with black bars reads as cheap
    scale = max(tw / img.width, th / img.height)
    img = img.resize((int(img.width * scale) + 1, int(img.height * scale) + 1))
    left = (img.width - tw) // 2
    top = (img.height - th) // 2
    img = img.crop((left, top, left + tw, top + th))

    shade = Image.new("RGB", (tw, th), (10, 8, 6))
    img = Image.blend(img, shade, 0.45)

    draw = ImageDraw.Draw(img)
    size = 84
    font = ImageFont.truetype(str(font_path(cfg)), size)
    margin = 64
    max_w = tw - margin * 2
    while size > 44:
        lines: list[str] = []
        cur = ""
        for word in title.upper().split():
            probe = f"{cur} {word}".strip()
            if draw.textlength(probe, font=font) <= max_w:
                cur = probe
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        if len(lines) <= 3:
            break
        size -= 6
        font = ImageFont.truetype(str(font_path(cfg)), size)

    y = th - margin - len(lines) * int(size * 1.12)
    for line in lines:
        draw.text((margin + 3, y + 3), line, font=font, fill=(0, 0, 0))
        draw.text((margin, y), line, font=font, fill=(255, 250, 240))
        y += int(size * 1.12)

    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=92)
    return out


def ffmpeg_ok() -> bool:
    return shutil.which("ffmpeg") is not None
