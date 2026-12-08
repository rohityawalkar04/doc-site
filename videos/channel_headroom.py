#!/usr/bin/env python3
"""Does the channel have room for one more upload today?

YouTube's per-channel daily upload cap is the one limit project separation
cannot raise, and the six reels are the priority. This reads the channel's public
RSS feed - zero quota, no auth, the same feed the reels reconcile against - counts
uploads in the last 24 hours, and tells the video workflow whether it may take a
slot.

The video slot runs at 23:00 IST, after the 22:00 reel, so a refused video is
always the last upload of the day rather than one of the six.

    python videos/channel_headroom.py --json      # {"allowed": true, "recent": 3}
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config" / "channel.yaml"
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
ATOM = "{http://www.w3.org/2005/Atom}"


def channel_id() -> str:
    """This module's own copy of the channel id, on purpose.

    `videos/` must not read `pipeline/` (the isolation rule in validate.py), so the
    id lives here too. The uploader already refuses to publish unless the
    authenticated channel is Gita & Grit, so a stale value here fails loudly.
    """
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {}
    value = str(config.get("channel_id") or "").strip()
    if not value:
        raise RuntimeError(f"{CONFIG} has no channel_id")
    return value


def recent_uploads(hours: int = 24, attempts: int = 3, timeout: float = 15.0) -> int | None:
    """How many videos the channel published in the last `hours`, or None.

    None means "could not read the feed" - the caller must decide, and the right
    decision is not to publish: an unreadable feed cannot prove there is room.
    """
    url = FEED.format(channel_id=channel_id())
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                body = response.read()
            root = ET.fromstring(body)
            count = 0
            for entry in root.findall(f"{ATOM}entry"):
                published = entry.findtext(f"{ATOM}published")
                if not published:
                    continue
                when = datetime.fromisoformat(published.replace("Z", "+00:00"))
                if when >= cutoff:
                    count += 1
            return count
        except (urllib.error.URLError, OSError, ValueError, ET.ParseError) as exc:
            if attempt == attempts:
                print(f"channel feed unreadable after {attempts} attempts: "
                      f"{type(exc).__name__}: {str(exc)[:140]}", file=sys.stderr)
                return None
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--max", type=int, default=7,
                        help="the total uploads the channel is assumed to accept per day "
                             "(six reels plus this video)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    recent = recent_uploads(hours=args.hours)
    if recent is None:
        status = {"allowed": False, "recent": None,
                  "reason": "channel feed unreadable; refusing to risk a reel's slot"}
    else:
        allowed = recent < args.max
        status = {
            "allowed": allowed,
            "recent": recent,
            "max": args.max,
            "reason": ("room for the video" if allowed else
                       f"channel already has {recent} upload(s) in {args.hours}h "
                       f"(limit {args.max}); the reels keep their slots"),
        }
    print(json.dumps(status, indent=2) if args.json else status["reason"])
    return 0 if status["allowed"] else 3


if __name__ == "__main__":
    sys.exit(main())
