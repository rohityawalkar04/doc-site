"""Studio-grade Indian-cinematic BGM, SFX, voice cleanup, and sidechain mastering.

Produces the Gita & Grit V2.1 signature soundscape entirely offline with zero
external audio assets or licensing risk:
  * 4-string Indian Tanpura drone in D with jawari harmonic bloom
  * 3-act evolving dark cinematic strings (D-minor tension -> heroic -> Bhupali dawn)
  * Subtle low heartbeat pulse (~76 BPM)
  * Soft airy bansuri phrases placed only in climax breaths and outro
  * Scene-synced SFX (hook sub-bass boom, airy stereo whooshes, divine impact,
    bronze temple chimes)
  * Smooth envelope sidechain auto-ducking (0.54x speaking -> 1.38x in breaths)
  * Mastered to YouTube Shorts standard (-14 LUFS / -1.5 dBTP)

numpy and scipy are imported lazily inside functions so lightweight CI validation
jobs that do not install audio DSP libraries can still import reelforge cleanly.
"""
from __future__ import annotations

import hashlib
import subprocess
import wave
from pathlib import Path

SR = 48000


def _run(cmd: list[str], what: str) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"{what} failed\n  err: {res.stderr.strip()[-1200:]}")


def dsp_available() -> bool:
    try:
        import numpy  # noqa: F401
        import scipy.signal  # noqa: F401
        return True
    except ImportError:
        return False


def _load_wav_mono(path: Path, sample_rate: int = SR):
    import numpy as np

    wav_path = path.with_suffix(".48k.wav")
    _run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path),
         "-ac", "1", "-ar", str(sample_rate), "-c:a", "pcm_s16le", str(wav_path)],
        "decode voice wav",
    )
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def _save_wav(path: Path, data, sample_rate: int = SR) -> Path:
    import numpy as np

    clipped = np.clip(data, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype(np.int16)
    channels = 1 if pcm.ndim == 1 else pcm.shape[1]
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return path


def trim_voice_file(src: Path, out: Path, *, sample_rate: int = SR,
                    pre_ms: int = 30, tail_ms: int = 70) -> tuple[Path, float, float]:
    """Trim dead TTS margins while returning (wav_path, duration_s, lead_cut_s)."""
    import numpy as np

    x = _load_wav_mono(src, sample_rate=sample_rate)
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    lead_cut = 0.0
    if peak >= 1e-5:
        idx = np.where(np.abs(x) > peak * 0.007)[0]
        if len(idx) > 0:
            pre = int(sample_rate * pre_ms / 1000)
            tail = int(sample_rate * tail_ms / 1000)
            s0 = max(0, int(idx[0]) - pre)
            s1 = min(len(x), int(idx[-1]) + tail)
            x = x[s0:s1].copy()
            lead_cut = s0 / sample_rate
            fade = min(int(sample_rate * 0.012), len(x) // 4)
            if fade > 1:
                x[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
                x[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    _save_wav(out, x, sample_rate=sample_rate)
    return out, len(x) / sample_rate, lead_cut


def _reverb(stereo, *, sample_rate: int = SR, wet: float = 0.45, decay: float = 0.44):
    import numpy as np
    from scipy import signal

    out = np.zeros_like(stereo)
    delays_l = [int(sample_rate * d) for d in (0.029, 0.047, 0.071, 0.109, 0.157, 0.223)]
    delays_r = [int(sample_rate * d) for d in (0.031, 0.053, 0.079, 0.113, 0.163, 0.233)]
    for ch, dels in enumerate((delays_l, delays_r)):
        acc = np.zeros(len(stereo), dtype=np.float32)
        for k, d in enumerate(dels):
            g = (decay ** (k * 0.55 + 0.7)) * (1.0 if k % 2 == 0 else -1.0)
            if d < len(stereo):
                acc[d:] += stereo[:-d, ch] * g
        out[:, ch] = acc
    sos = signal.butter(2, 3200, btype="low", fs=sample_rate, output="sos")
    out[:, 0] = signal.sosfilt(sos, out[:, 0])
    out[:, 1] = signal.sosfilt(sos, out[:, 1])
    return stereo * (1.0 - wet) + out * wet


def build_cinematic_bgm(total_seconds: float, scenes: list[dict], out_wav: Path,
                        *, reel_id: str = "", sample_rate: int = SR) -> Path:
    """Synthesise a 3-act Indian-cinematic stereo BGM + scene-aligned SFX bed."""
    import numpy as np
    from scipy import signal

    total_samples = max(sample_rate, int(round(total_seconds * sample_rate)))
    t = np.arange(total_samples, dtype=np.float64) / sample_rate
    dur = total_samples / sample_rate
    seed = int(hashlib.sha1((reel_id or "gita-and-grit").encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)

    bgm_l = np.zeros(total_samples, dtype=np.float64)
    bgm_r = np.zeros(total_samples, dtype=np.float64)

    # 1. 4-string Indian Tanpura drone in D (Pa=110, Sa=146.83, Sa'=147.01, Kharaja=73.42)
    tanpura_freqs = [110.0, 146.83, 147.01, 73.42]
    tanpura_pans = [0.38, 0.47, 0.53, 0.62]
    pluck_step = 1.14
    for idx in range(int(dur / pluck_step) + 2):
        s0 = int(idx * pluck_step * sample_rate)
        if s0 >= total_samples:
            break
        plen = min(int(3.6 * sample_rate), total_samples - s0)
        tp = np.arange(plen, dtype=np.float64) / sample_rate
        f0 = tanpura_freqs[idx % 4]
        pan = tanpura_pans[idx % 4]
        env = (1.0 - np.exp(-tp / 0.045)) * np.exp(-tp / 1.48)
        sig = np.zeros(plen, dtype=np.float64)
        for h in range(1, 8):
            h_bloom = 1.0 - np.exp(-tp / (0.04 + 0.06 * h))
            sig += (1.0 / (h ** 1.15)) * h_bloom * np.sin(
                2 * np.pi * f0 * h * (1 + 0.0002 * h * h) * tp
            )
        sig *= env * 0.088
        bgm_l[s0:s0 + plen] += sig * (1.0 - pan)
        bgm_r[s0:s0 + plen] += sig * pan

    # 2. 3-Act Evolving Dark Cinematic Strings Pad (Key of D)
    n_sc = len(scenes)
    turn_idx = max(1, min(n_sc - 1, int(n_sc * 0.42))) if n_sc else 0
    resolve_idx = max(turn_idx, min(n_sc - 1, int(n_sc * 0.68))) if n_sc else 0
    t_act2 = float(scenes[turn_idx].get("offset", dur * 0.35)) if scenes else dur * 0.35
    t_act3 = float(scenes[resolve_idx].get("offset", dur * 0.65)) if scenes else dur * 0.65

    w1 = np.clip(1.0 - (t - (t_act2 - 1.2)) / 2.4, 0.0, 1.0)
    w3 = np.clip((t - (t_act3 - 1.2)) / 2.6, 0.0, 1.0)
    w2 = np.clip(1.0 - w1 - w3, 0.0, 1.0)

    def warm_string(freq: float, detune: float = 0.0025):
        l = np.zeros_like(t)
        r = np.zeros_like(t)
        for k, df in enumerate((-detune, 0.0, detune)):
            f = freq * (1.0 + df)
            ph = 2 * np.pi * f * t + k * 1.1
            s = (0.60 * np.sin(ph) + 0.25 * np.sin(2 * ph)
                 + 0.11 * np.sin(3 * ph) + 0.04 * np.sin(4 * ph))
            if k == 0:
                l += s * 0.65
                r += s * 0.35
            elif k == 2:
                l += s * 0.35
                r += s * 0.65
            else:
                l += s * 0.50
                r += s * 0.50
        return l, r

    b_l, b_r = warm_string(73.42, 0.0018)
    a_l, a_r = warm_string(110.0, 0.0022)
    bgm_l += b_l * 0.18 + a_l * 0.12
    bgm_r += b_r * 0.18 + a_r * 0.12

    e1_l, e1_r = warm_string(155.56, 0.003)
    f1_l, f1_r = warm_string(174.61, 0.003)
    bgm_l += w1 * (e1_l * 0.065 + f1_l * 0.08)
    bgm_r += w1 * (e1_r * 0.065 + f1_r * 0.08)

    a3_l, a3_r = warm_string(220.0, 0.003)
    bgm_l += w2 * (f1_l * 0.095 + a3_l * 0.085)
    bgm_r += w2 * (f1_r * 0.095 + a3_r * 0.085)

    fs_l, fs_r = warm_string(185.0, 0.003)
    d4_l, d4_r = warm_string(293.66, 0.0025)
    bgm_l += w3 * (fs_l * 0.095 + a3_l * 0.08 + d4_l * 0.055)
    bgm_r += w3 * (fs_r * 0.095 + a3_r * 0.08 + d4_r * 0.055)

    # 3. Subtle low cinematic heartbeat pulse (~76 BPM starting at Scene 2)
    t_pulse_start = float(scenes[1].get("offset", 3.0)) if len(scenes) > 1 else 3.0
    beat_interval = 0.78
    for bi in range(int(dur / beat_interval)):
        tb = bi * beat_interval + 0.45
        if tb < t_pulse_start:
            continue
        s0 = int(tb * sample_rate)
        blen = min(int(0.32 * sample_rate), total_samples - s0)
        if blen <= 0:
            continue
        tp = np.arange(blen, dtype=np.float64) / sample_rate
        f_drop = 60.0 * np.exp(-tp / 0.065) + 37.0
        phase = 2 * np.pi * np.cumsum(f_drop) / sample_rate
        hit = np.sin(phase) * np.exp(-tp / 0.095) * (1.0 - np.exp(-tp / 0.004))
        strength = 0.13 if (bi % 2 == 0) else 0.065
        if tb >= t_act2:
            strength *= 1.3
        bgm_l[s0:s0 + blen] += hit * strength
        bgm_r[s0:s0 + blen] += hit * strength

    sos_lp = signal.butter(2, 1100, btype="low", fs=sample_rate, output="sos")
    bgm_l = signal.sosfilt(sos_lp, bgm_l)
    bgm_r = signal.sosfilt(sos_lp, bgm_r)

    # 4. Soft airy bansuri breath only in climax breath & closing outro
    def add_bansuri(start_s: float, notes: list[tuple[float, float]], gain: float = 0.055):
        cur = start_s
        for freq, ndur in notes:
            s0 = int(max(0.0, cur) * sample_rate)
            nlen = min(int(ndur * sample_rate), total_samples - s0)
            if nlen <= 0:
                break
            tp = np.arange(nlen, dtype=np.float64) / sample_rate
            vib = 1.0 + 0.006 * np.sin(2 * np.pi * 5.0 * tp)
            ph = 2 * np.pi * np.cumsum(freq * vib) / sample_rate
            tone = 0.75 * np.sin(ph) + 0.20 * np.sin(2 * ph) + 0.05 * np.sin(3 * ph)
            breath = rng.normal(0, 1, nlen)
            sos_b = signal.butter(
                2, [freq * 1.5, min(6000, freq * 4.0)], btype="band", fs=sample_rate, output="sos"
            )
            breath = signal.sosfilt(sos_b, breath) * 0.12
            env = np.sin(np.pi * tp / ndur) ** 0.7
            sig = (tone + breath) * env * gain
            bgm_l[s0:s0 + nlen] += sig * 0.56
            bgm_r[s0:s0 + nlen] += sig * 0.44
            cur += ndur * 0.90

    climax_idx = min(n_sc - 1, turn_idx + 1) if n_sc > 2 else -1
    if climax_idx >= 0:
        c_end = float(scenes[climax_idx].get("speech_end", scenes[climax_idx].get("offset", 0.0)))
        add_bansuri(c_end + 0.02, [(587.33, 0.55)], gain=0.046)
    add_bansuri(max(0.0, dur - 1.55), [(440.0, 0.48), (587.33, 0.98)], gain=0.056)

    # 5. Scene-aligned cinematic SFX
    sfx_l = np.zeros(total_samples, dtype=np.float64)
    sfx_r = np.zeros(total_samples, dtype=np.float64)

    def add_boom(t_sec: float, gain: float = 0.42):
        s0 = int(max(0.0, t_sec) * sample_rate)
        blen = min(int(1.30 * sample_rate), total_samples - s0)
        if blen <= 0:
            return
        tp = np.arange(blen, dtype=np.float64) / sample_rate
        f_sub = 92.0 * np.exp(-tp / 0.12) + 34.0
        ph = 2 * np.pi * np.cumsum(f_sub) / sample_rate
        sub = np.sin(ph) * np.exp(-tp / 0.38) * (1.0 - np.exp(-tp / 0.005))
        noise = rng.normal(0, 1, blen)
        sos_n = signal.butter(2, 400, btype="low", fs=sample_rate, output="sos")
        thud = signal.sosfilt(sos_n, noise) * np.exp(-tp / 0.06) * 0.58
        sig = (sub + thud) * gain
        sfx_l[s0:s0 + blen] += sig
        sfx_r[s0:s0 + blen] += sig

    def add_whoosh(t_sec: float, gain: float = 0.13):
        s0 = int(max(0.0, t_sec - 0.18) * sample_rate)
        wlen = min(int(0.38 * sample_rate), total_samples - s0)
        if wlen <= 0:
            return
        tp = np.arange(wlen, dtype=np.float64) / sample_rate
        env = np.sin(np.pi * tp / 0.38) ** 1.5
        n = rng.normal(0, 1, wlen)
        sos_w = signal.butter(2, [340, 1800], btype="band", fs=sample_rate, output="sos")
        sig = signal.sosfilt(sos_w, n) * env * gain
        pan_sweep = np.linspace(0.3, 0.7, wlen)
        sfx_l[s0:s0 + wlen] += sig * (1.0 - pan_sweep)
        sfx_r[s0:s0 + wlen] += sig * pan_sweep

    def add_bell(t_sec: float, freq: float = 587.33, gain: float = 0.10):
        s0 = int(max(0.0, t_sec) * sample_rate)
        blen = min(int(2.4 * sample_rate), total_samples - s0)
        if blen <= 0:
            return
        tp = np.arange(blen, dtype=np.float64) / sample_rate
        sig = (
            0.55 * np.sin(2 * np.pi * freq * tp) * np.exp(-tp / 1.0)
            + 0.30 * np.sin(2 * np.pi * freq * 2.01 * tp) * np.exp(-tp / 0.58)
            + 0.15 * np.sin(2 * np.pi * freq * 2.76 * tp) * np.exp(-tp / 0.32)
        ) * (1.0 - np.exp(-tp / 0.004)) * gain
        sfx_l[s0:s0 + blen] += sig * 0.45
        sfx_r[s0:s0 + blen] += sig * 0.55

    add_boom(0.03, gain=0.44)
    for i, sc in enumerate(scenes):
        st = float(sc.get("offset", 0.0))
        sp_end = float(sc.get("speech_end", st + float(sc.get("spoken", 0.0))))
        if i == 0:
            continue
        if i == turn_idx:
            add_boom(st, gain=0.38)
            add_bell(sp_end + 0.02, freq=587.33, gain=0.10)
        elif i == climax_idx:
            add_bell(sp_end + 0.02, freq=739.99, gain=0.10)
        elif i == n_sc - 1:
            add_whoosh(st, gain=0.13)
            add_bell(sp_end + 0.04, freq=587.33, gain=0.12)
        else:
            add_whoosh(st, gain=0.13)

    stereo_bgm = np.stack([bgm_l, bgm_r], axis=1).astype(np.float32)
    stereo_bgm = _reverb(stereo_bgm, sample_rate=sample_rate, wet=0.45, decay=0.46)

    rms_b = float(np.sqrt(np.mean(stereo_bgm ** 2)))
    if rms_b > 1e-6:
        stereo_bgm *= 0.066 / rms_b

    fi = min(int(0.42 * sample_rate), total_samples // 4)
    fo = min(int(1.25 * sample_rate), total_samples // 3)
    stereo_bgm[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    stereo_bgm[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]

    stereo_sfx = np.stack([sfx_l, sfx_r], axis=1).astype(np.float32)
    stereo_sfx = _reverb(stereo_sfx, sample_rate=sample_rate, wet=0.32, decay=0.40)

    return _save_wav(out_wav, stereo_bgm + stereo_sfx, sample_rate=sample_rate)


def master_voice_and_bgm(voice_src: Path, bgm_wav: Path, out_wav: Path,
                         *, target_lufs: float = -14.0, sample_rate: int = SR) -> Path:
    """Apply studio voice polish, smooth envelope auto-ducking, and LUFS mastering."""
    import numpy as np
    from scipy import signal

    voice = _load_wav_mono(voice_src, sample_rate=sample_rate)

    # Read stereo BGM
    with wave.open(str(bgm_wav), "rb") as wf:
        ch = wf.getnchannels()
        raw = wf.readframes(wf.getnframes())
    bgm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    bgm = bgm.reshape(-1, ch)
    if ch == 1:
        bgm = np.repeat(bgm, 2, axis=1)

    n = min(len(voice), len(bgm))
    voice = voice[:n]
    bgm = bgm[:n]

    # Voice studio chain: 80 Hz HPF + gentle presence shelf + RMS target + soft clip
    sos_hp = signal.butter(2, 80, btype="high", fs=sample_rate, output="sos")
    voice = signal.sosfilt(sos_hp, voice)
    sos_bp = signal.butter(2, [2200, 4800], btype="band", fs=sample_rate, output="sos")
    voice = voice + 0.14 * signal.sosfilt(sos_bp, voice)

    active = voice[np.abs(voice) > 0.015]
    rms = float(np.sqrt(np.mean(active ** 2))) if len(active) else 0.1
    voice = voice * (0.20 / max(rms, 1e-5))
    voice = np.tanh(voice * 1.05) / 1.05

    # Smooth envelope sidechain ducking: 0.54x speaking -> 1.38x in breaths/outro
    win = int(sample_rate * 0.17)
    env = np.convolve(np.abs(voice), np.ones(win, dtype=np.float32) / win, mode="same")
    sos_env = signal.butter(2, 2.3, btype="low", fs=sample_rate, output="sos")
    env = np.clip(signal.sosfilt(sos_env, env) / 0.065, 0.0, 1.0)
    duck_gain = (1.38 - 0.84 * env).astype(np.float32)

    voice_st = np.stack([voice, voice], axis=1)
    master = voice_st + bgm * duck_gain[:, None]
    peak = float(np.max(np.abs(master)))
    if peak > 0.92:
        master = master * (0.92 / peak)

    raw_master = out_wav.with_name(out_wav.stem + "_raw.wav")
    _save_wav(raw_master, master, sample_rate=sample_rate)
    _run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_master),
         "-af", f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=9",
         "-ar", str(sample_rate), "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)],
        "loudnorm master",
    )
    return out_wav
