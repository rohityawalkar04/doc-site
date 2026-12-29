"""The pipeline proper: topic -> script -> voice -> visuals -> captions -> mp4."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from . import audio_fx, captions, captions_png, captions_srt, config, ledger, llm, render, state, visuals, voice
from .text import slug  # noqa: F401 - re-exported: callers import pipeline.slug


def log(msg: str) -> None:
    """Flushed, stamped output. CI captures stdout, so an unflushed print reads
    as a frozen build - and a long step with no output reads as a hang."""
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def next_topic(cfg, store: state.Store, fmt: str = "reel") -> dict:
    """The next thing to publish: the curated queue, then a composed topic."""
    topics = config.load_topics(fmt)
    for t in topics:
        # topics_used is this machine's history; the ledger is everyone's. A fresh
        # clone has an empty sqlite but a truthful ledger, so skipping on both is
        # what stops a local run rebuilding something that is already live.
        if store.topic_used(str(t["id"])) or ledger.is_published(str(t["id"])):
            continue
        return t
    if fmt != "reel":
        raise SystemExit(
            f"all topics in config/topics-{fmt}.yaml are used - add more"
        )
    # Nothing left in the queue. Composing one here rather than failing is the
    # difference between a channel that pauses and one that stops.
    from . import topics as topics_mod

    topic = topics_mod.generate(cfg)
    print(f"  queue empty - composed {topic['title']!r} at runtime")
    return topic


def _scene_pause(cfg, idx: int, total: int) -> float:
    """Shorts-first scene breath: crisp routine gaps with a deliberate hold on the turn."""
    base = float(cfg.get("audio.tail_pad", 0.38))
    if not cfg.get("audio.cinematic_bgm", False) or total < 4:
        return base
    turn_idx = max(1, int(total * 0.42))
    climax_idx = min(total - 1, turn_idx + 1)
    if idx == total - 1:
        return float(cfg.get("audio.outro_pad", 0.85))
    if idx == climax_idx:
        return float(cfg.get("audio.climax_pause", 0.65))
    if idx == turn_idx:
        return float(cfg.get("audio.turn_pause", 0.70))
    if idx in (1, 2, total - 2):
        return max(base, float(cfg.get("audio.pivot_pause", 0.45)))
    return base


def build(cfg, store: state.Store, topic: dict, keep_work: bool = True) -> dict:
    reel_id = slug(topic["title"])
    work = cfg.work / reel_id
    for sub in ("audio", "visual", "parts"):
        (work / sub).mkdir(parents=True, exist_ok=True)

    log(f"1/7 script  ({topic['title']})")
    t = time.time()
    script, source = llm.generate(cfg, topic)
    if source == "fallback":
        print(f"      ! ollama unavailable ({script.get('_fallback_reason')}) - using beat sheet")
    log(f"    script done in {time.time() - t:.1f}s via {source}")
    meta = {
        "reel_id": reel_id,
        "topic_id": topic["id"],
        "format": cfg.get("format", "reel"),
        "script_source": source,
        "fallback_reason": script.get("_fallback_reason"),
        "advisory": script.get("_advisory"),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "schedule_slot_ist": os.environ.get("REEL_SCHEDULE_SLOT_IST") or None,
        "hook_title": str(topic.get("hook_title") or script.get("title") or topic["title"]),
        **{k: v for k, v in script.items() if not k.startswith("_")},
    }
    store.add_reel(reel_id, str(topic["id"]), script["title"], meta)
    for i, s in enumerate(script["scenes"], 1):
        print(f"      {i:02d}. {s['narration']}")

    # Generate every required AI still before spending voice/render resources.
    # A partial image set is never promoted to a video: any failed scene aborts
    # here, before TTS, assembly, or publishing.
    prepared_ai: list[tuple[Path, str]] = []
    ai_provider = cfg.get("visuals.provider", "procedural") in ("ai_cartoon", "ai")
    if ai_provider:
        log(f"2/7 image generation - {len(script['scenes'])} scenes")
        t = time.time()
        for i, scene in enumerate(script["scenes"]):
            log(f"    image {i + 1}/{len(script['scenes'])}: {scene['visual_query']!r}")
            prepared_ai.append(
                visuals.prepare_ai_image(
                    cfg, scene["visual_query"], i, reel=reel_id
                )
            )
        log(f"    all {len(prepared_ai)} AI images verified in {time.time() - t:.1f}s")

    log(f"{'3/7' if ai_provider else '2/7'} voice - {len(script['scenes'])} scenes, engine={cfg.get('voice.engine')}")
    t = time.time()
    scenes = voice.synthesise(cfg, script["scenes"], work / "audio")

    use_dsp = bool(cfg.get("audio.cinematic_bgm", False)) and audio_fx.dsp_available()
    intro_pad = float(cfg.get("audio.intro_pad", 0.0)) if use_dsp else 0.0
    n_scenes = len(scenes)
    offset = 0.0
    for idx, scene in enumerate(scenes):
        if use_dsp:
            trimmed_wav, spoken, lead_cut = audio_fx.trim_voice_file(
                Path(scene["audio_path"]), work / "audio" / f"trimmed_{idx + 1:02d}.wav"
            )
            scene["audio_path"] = str(trimmed_wav)
            if lead_cut > 0 and scene.get("words"):
                adj = []
                for w in scene["words"]:
                    ws = max(0.0, float(w["start"]) - lead_cut)
                    we = max(ws + 0.05, min(spoken, float(w["end"]) - lead_cut))
                    adj.append({"w": w["w"], "start": round(ws, 4), "end": round(we, 4)})
                scene["words"] = adj
        else:
            spoken = voice.duration(scene["audio_path"])

        pause = _scene_pause(cfg, idx, n_scenes)
        lead = intro_pad if idx == 0 else 0.0
        scene["intro_pad"] = round(lead, 3)
        scene["spoken"] = round(spoken, 3)
        scene["seconds"] = round(lead + spoken + pause, 3)
        scene["offset"] = round(offset, 3)
        scene["speech_offset"] = round(offset + lead, 3)
        scene["speech_end"] = round(offset + lead + spoken, 3)
        offset = round(offset + scene["seconds"], 3)
    total = round(offset, 3)
    log(f"    voice done: {total:.1f}s of audio in {time.time() - t:.1f}s")

    xfade_s = float(cfg.get("visuals.xfade_seconds", 0.0))
    if len(scenes) <= 1:
        xfade_s = 0.0

    log(f"{'4/7' if ai_provider else '3/7'} visuals")
    t = time.time()
    audio_parts, video_parts, clip_durs = [], [], []
    used_visuals: set[str] = set()
    for i, scene in enumerate(scenes, 1):
        tv = time.time()
        log(f"    scene {i}/{len(scenes)}: {scene['visual_query']!r}")
        visual_out = work / "visual" / f"s{i:02d}.mp4"
        # Extend non-final clips by xfade_s so smooth dissolves land exactly on scene cuts.
        render_sec = scene["seconds"] + (xfade_s if i < len(scenes) else 0.0)
        if ai_provider:
            image, who = prepared_ai[i - 1]
            vid = visuals.render_prepared_image(
                cfg, image, render_sec, visual_out, i - 1,
                query=str(scene.get("visual_query") or ""),
            )
            store.bump_visual(who)
        else:
            vid, who = visuals.for_scene(
                cfg, store, i - 1, render_sec, scene["visual_query"],
                visual_out, used=used_visuals, reel=reel_id,
            )
        if not vid.is_file() or vid.stat().st_size < 5000:
            raise RuntimeError(f"visual scene {i} is missing or invalid; refusing final render")
        log(f"      -> {who} ({time.time() - tv:.1f}s)")
        scene["visual"] = who
        video_parts.append(vid)
        clip_durs.append(scene["seconds"])
        audio_parts.append(
            render.scene_audio(
                scene["audio_path"], scene["seconds"], work / "parts" / f"a{i:02d}.m4a",
                intro_pad=float(scene.get("intro_pad", 0.0)),
            )
        )

    log(f"    done in {time.time() - t:.1f}s")

    if ai_provider and any(not str(scene.get("visual", "")).startswith("ai:")
                           for scene in scenes):
        raise RuntimeError("one or more scenes did not use a verified AI image; refusing to publish")

    log("5/7 assemble")
    t = time.time()
    if xfade_s > 0:
        turn_idx = max(1, int(len(scenes) * 0.42)) if len(scenes) >= 4 else None
        video_track = render.concat_xfade(
            video_parts, clip_durs, work / "video_track.mp4",
            xfade_dur=xfade_s, fps=int(cfg.get("visuals.fps", 30)),
            reveal_index=turn_idx,
        )
    else:
        video_track = render.concat(video_parts, work / "video_track.mp4", work / "v.txt", with_audio=False)
    voice_track = render.concat(audio_parts, work / "voice_track.m4a", work / "a.txt", with_audio=True)
    log(f"    done in {time.time() - t:.1f}s")

    log("6/7 captions")
    t = time.time()
    captions_obj = None
    subtitles = None
    if cfg.get("captions.enabled", True):
        mode = cfg.get("captions.mode", "auto")
        if mode == "srt":
            subtitles = captions_srt.build(cfg, scenes, work / "captions.srt")
            print(f"      mode=srt (soft track, {subtitles.stat().st_size} bytes)")
        else:
            use_ass = mode == "ass" or (mode == "auto" and render.has_filter("ass"))
            if use_ass:
                captions_obj = captions.build(
                    cfg, scenes, work / "captions.ass",
                    hook_title=meta.get("hook_title"),
                    total_seconds=total,
                )
                print("      mode=ass (libass available, V2.1 gold karaoke)")
            else:
                captions_obj = captions_png.render(cfg, scenes, work / "caps")
                print(f"      mode=png ({len(captions_obj)} caption cards)")
    log(f"    done in {time.time() - t:.1f}s")

    log("7/7 final render")
    t = time.time()
    scrim = None
    if cfg.get("visuals.scrim", False):
        scrim = render.make_scrim(
            int(cfg.get("visuals.width", 1080)),
            int(cfg.get("visuals.height", 1920)),
            work / "scrim.png",
        )

    music = render.find_music(cfg, reel_id=reel_id)
    pre_mixed = False
    final_audio = voice_track
    if music is None and use_dsp:
        bgm_wav = audio_fx.build_cinematic_bgm(
            total, scenes, work / "cinematic_bgm.wav", reel_id=reel_id
        )
        final_audio = audio_fx.master_voice_and_bgm(
            voice_track, bgm_wav, work / "master.wav",
            target_lufs=float(cfg.get("audio.target_lufs", -14.0)),
        )
        pre_mixed = True
    elif music is None:
        music = render.ensure_music_bed(work, seconds=max(30.0, total + 2.0))

    out = cfg.out / f"{reel_id}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    render.final(
        video_track, final_audio, captions_obj, music, out, cfg, total,
        subtitles=subtitles, scrim=scrim, pre_mixed=pre_mixed,
    )
    if not out.is_file() or out.stat().st_size < 100_000:
        raise RuntimeError("final MP4 is missing or unexpectedly small; refusing to publish")

    if cfg.get("publish.thumbnail", False):
        # Long-form needs a 16:9 thumbnail; a Short does not. Taken from the
        # reel's own first frame so the thumbnail cannot misrepresent the video.
        frame = render.frame_from(video_parts[0], work / "thumb_frame.jpg", at=1.0)
        thumb = render.thumbnail(cfg, frame, cfg.out / f"{reel_id}.jpg", script["title"])
        meta["thumbnail"] = str(thumb)
        print(f"      thumbnail -> {thumb.name}")

    meta["duration"] = render.probe_duration(out)
    meta["video_path"] = str(out)
    meta["scenes_rendered"] = [
        {"n": i, "narration": s["narration"], "seconds": s["seconds"], "visual": s["visual"]}
        for i, s in enumerate(scenes, 1)
    ]
    (cfg.out / f"{reel_id}.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    store.set_status(reel_id, "rendered", str(out), meta=meta)
    # The topic is spent only now that the file exists. Marking it before the
    # build made a local run that died at scene 9 consume its topic forever, so
    # `render` would silently skip it and the README's promise - "the topic that
    # failed stays out of the ledger, so the next run retries it" - held only in
    # CI, where sqlite is wiped between runs.
    store.mark_topic(str(topic["id"]), reel_id)

    if not keep_work:
        import shutil
        shutil.rmtree(work, ignore_errors=True)
    else:
        print(f"      work kept at {work}")
    log(f"    done in {time.time() - t:.1f}s")
    log(f"    -> {out.name}  ({meta['duration']:.1f}s)")
    return meta
