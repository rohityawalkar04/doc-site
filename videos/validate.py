#!/usr/bin/env python3
"""Validate video topic schema and enforce hard boundaries from the Reels pipeline."""
from __future__ import annotations
from pathlib import Path
import re
import yaml

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
VIDEO_TOPIC = ROOT / "config" / "topics.yaml"

def main() -> int:
    topic_data = yaml.safe_load(VIDEO_TOPIC.read_text(encoding="utf-8")) or {}
    topics = topic_data.get("topics")
    if not isinstance(topics, list) or not topics:
        raise SystemExit("videos/config/topics.yaml must contain a non-empty topics list")
    seen = set()
    for row in topics:
        if not isinstance(row, dict):
            raise SystemExit("every video topic must be a mapping")
        topic_id = row.get("id")
        if not isinstance(topic_id, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", topic_id):
            raise SystemExit(f"invalid video topic id: {topic_id!r}")
        if topic_id in seen:
            raise SystemExit(f"duplicate video topic id: {topic_id}")
        seen.add(topic_id)
        if not isinstance(row.get("title"), str) or not row["title"].strip():
            raise SystemExit(f"topic {topic_id} has no title")
        if not isinstance(row.get("required_beats"), list) or len(row["required_beats"]) < 3:
            raise SystemExit(f"topic {topic_id} needs at least three required beats")

    channel = yaml.safe_load((REPO / "pipeline/config/channel.yaml").read_text(encoding="utf-8"))
    if set((channel.get("formats") or {}).keys()) != {"reel"}:
        raise SystemExit("Reels channel config must expose exactly the reel format")
    if (REPO / ".github/workflows/video.yml").exists():
        raise SystemExit("legacy shared video workflow must remain removed")
    if (REPO / "pipeline/config/topics-video.yaml").exists():
        raise SystemExit("legacy video topic queue must remain removed")

    forbidden = ("reelforge", "pipeline/state", "pipeline/assets", "YT_TOKEN_JSON",
                 "YT_CLIENT_SECRET_JSON", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")
    for path in [*ROOT.rglob("*.py"), REPO / ".github/workflows/video-model-benchmark.yml"]:
        if "__pycache__" in path.parts or path.resolve() == Path(__file__).resolve():
            continue
        body = path.read_text(encoding="utf-8")
        for token in forbidden:
            if token in body:
                raise SystemExit(f"video module isolation violation: {token} referenced in {path.relative_to(REPO)}")
    print(f"video validation passed: {len(topics)} topics; isolated paths; no legacy video workflow")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
