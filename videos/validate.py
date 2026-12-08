#!/usr/bin/env python3
"""Validate the video topic bank, the story bank and the Reels boundary."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
VIDEO_TOPIC = ROOT / "config" / "topics.yaml"
STORIES = ROOT / "stories"

# Kept in step with illustrate.MOTIFS by hand: this file must run before Pillow
# is guaranteed to be installed, and a story asking for a motif that does not
# exist should fail here rather than halfway through a render.
MOTIFS = {"hills", "forest", "river", "lake", "city", "room", "road",
          "fire", "rain", "market", "field", "sky"}
ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MIN_WORDS, MAX_WORDS = 500, 620      # ~3-4 minutes at this voice's pace


def validate_topics() -> int:
    topic_data = yaml.safe_load(VIDEO_TOPIC.read_text(encoding="utf-8")) or {}
    topics = topic_data.get("topics")
    if not isinstance(topics, list) or not topics:
        raise SystemExit("videos/config/topics.yaml must contain a non-empty topics list")
    seen = set()
    for row in topics:
        if not isinstance(row, dict):
            raise SystemExit("every video topic must be a mapping")
        topic_id = row.get("id")
        if not isinstance(topic_id, str) or not ID.fullmatch(topic_id):
            raise SystemExit(f"invalid video topic id: {topic_id!r}")
        if topic_id in seen:
            raise SystemExit(f"duplicate video topic id: {topic_id}")
        seen.add(topic_id)
        if not isinstance(row.get("title"), str) or not row["title"].strip():
            raise SystemExit(f"topic {topic_id} has no title")
        if not isinstance(row.get("required_beats"), list) or len(row["required_beats"]) < 3:
            raise SystemExit(f"topic {topic_id} needs at least three required beats")
    return len(topics)


def validate_stories() -> int:
    paths = sorted(p for p in STORIES.glob("*/story.yaml") if p.is_file())
    if not paths:
        raise SystemExit(f"no stories in {STORIES} - the scheduler has nothing to publish")
    seen = set()
    for path in paths:
        story_id = path.parent.name
        if not ID.fullmatch(story_id):
            raise SystemExit(f"{path}: directory name must be a slug (got {story_id!r})")
        if story_id in seen:
            raise SystemExit(f"duplicate story id {story_id}")
        seen.add(story_id)
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if data.get("id") != story_id:
            raise SystemExit(f"{path}: id {data.get('id')!r} does not match its directory")
        if not str(data.get("title") or "").strip():
            raise SystemExit(f"{path}: no title")
        palette = data.get("palette") or []
        if len(palette) < 3 or not all(re.fullmatch(r"#[0-9a-fA-F]{6}", str(c)) for c in palette):
            raise SystemExit(f"{path}: palette needs at least three #rrggbb colours")

        scenes = data.get("scenes")
        if not isinstance(scenes, list) or len(scenes) < 8:
            raise SystemExit(f"{path}: needs at least eight scenes")
        words = 0
        for index, scene in enumerate(scenes, 1):
            if not isinstance(scene, dict):
                raise SystemExit(f"{path}: scene {index} must be a mapping")
            narration = " ".join(str(scene.get("narration") or "").split())
            if len(narration.split()) < 15:
                raise SystemExit(f"{path}: scene {index} narration is too short to speak")
            words += len(narration.split())
            motif = str(scene.get("motif") or "sky")
            if motif not in MOTIFS:
                raise SystemExit(f"{path}: scene {index} uses unknown motif {motif!r}")
        if not MIN_WORDS <= words <= MAX_WORDS:
            raise SystemExit(
                f"{path}: {words} spoken words; a 3-4 minute video needs "
                f"{MIN_WORDS}-{MAX_WORDS}"
            )
    return len(paths)


def validate_isolation() -> None:
    if (REPO / ".github/workflows/video.yml").exists():
        raise SystemExit("legacy shared video workflow must remain removed "
                         "(the scheduled one is long-form-schedule.yml)")
    forbidden = ("reelforge", "pipeline/state", "pipeline/assets", "YT_TOKEN_JSON",
                 "YT_CLIENT_SECRET_JSON", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")
    for path in [*ROOT.rglob("*.py"), REPO / ".github/workflows/video-model-benchmark.yml"]:
        if "__pycache__" in path.parts or path.resolve() == Path(__file__).resolve():
            continue
        body = path.read_text(encoding="utf-8")
        for token in forbidden:
            if token in body:
                raise SystemExit(
                    f"video module isolation violation: {token} referenced in "
                    f"{path.relative_to(REPO)}"
                )


def main() -> int:
    topics = validate_topics()
    stories = validate_stories()
    validate_isolation()
    print(f"video validation passed: {topics} topic(s), {stories} story/stories; "
          "isolated from the Reels pipeline")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
