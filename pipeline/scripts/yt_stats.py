"""Read-only YouTube channel stats report for recent uploads.

Uses the existing `youtube.readonly` OAuth token (2 quota units total:
1 for `playlistItems.list`, 1 for batched `videos.list`) to print a clean
Markdown table of recent uploads, views, likes, and comments.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from reelforge import config
from reelforge.publish import youtube

_ISO_DUR = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def _fmt_duration(raw: str) -> str:
    m = _ISO_DUR.match(raw or "")
    if not m:
        return raw or "-"
    h, mins, secs = (int(x or 0) for x in m.groups())
    total = h * 3600 + mins * 60 + secs
    if total < 60:
        return f"{total}s"
    return f"{total // 60}m{total % 60:02d}s"


def fetch_recent_stats(cfg, limit: int = 15) -> list[dict]:
    """Fetch recent channel uploads with views, likes, comments, and duration."""
    cid = str(cfg.get("publish.youtube.channel_id", "") or "").strip()
    if not cid or not cid.startswith("UC"):
        raise RuntimeError("publish.youtube.channel_id is missing or invalid in channel.yaml")

    svc = youtube._service(cfg)
    uploads_playlist = "UU" + cid[2:]
    pl = svc.playlistItems().list(
        part="snippet",
        playlistId=uploads_playlist,
        maxResults=min(50, max(1, int(limit))),
    ).execute()

    ids: list[str] = []
    for item in pl.get("items") or []:
        vid = ((item.get("snippet") or {}).get("resourceId") or {}).get("videoId")
        if vid:
            ids.append(str(vid))

    if not ids:
        return []

    resp = svc.videos().list(
        part="snippet,statistics,contentDetails,status",
        id=",".join(ids),
    ).execute()

    by_id: dict[str, dict] = {}
    for item in resp.get("items") or []:
        vid = str(item.get("id") or "")
        snip = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        details = item.get("contentDetails") or {}
        status = item.get("status") or {}
        by_id[vid] = {
            "video_id": vid,
            "published_at": str(snip.get("publishedAt") or "")[:10],
            "title": str(snip.get("title") or "").strip(),
            "duration": _fmt_duration(str(details.get("duration") or "")),
            "privacy": str(status.get("privacyStatus") or ""),
            "views": int(stats.get("viewCount") or 0),
            "likes": int(stats.get("likeCount") or 0),
            "comments": int(stats.get("commentCount") or 0),
            "url": f"https://youtube.com/shorts/{vid}",
        }
    return [by_id[i] for i in ids if i in by_id]


def render_markdown(rows: list[dict]) -> str:
    lines = [
        "### Gita & Grit Recent YouTube Performance",
        "",
        "| Date | Video ID | Dur | Privacy | Views | Likes | Comments | Title |",
        "| :--- | :--- | :---: | :---: | ---: | ---: | ---: | :--- |",
    ]
    for r in rows:
        safe_title = r["title"].replace("|", "/")
        lines.append(
            f"| {r['published_at']} | `{r['video_id']}` | {r['duration']} | {r['privacy']} "
            f"| {r['views']} | {r['likes']} | {r['comments']} | {safe_title} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch read-only YouTube channel stats.")
    ap.add_argument("--limit", type=int, default=15, help="Number of recent uploads (1-50)")
    ap.add_argument("--json", action="store_true", help="Emit JSON instead of Markdown")
    args = ap.parse_args()

    cfg = config.load()
    rows = fetch_recent_stats(cfg, limit=args.limit)

    if args.json:
        print(json.dumps(rows, indent=2))
        return 0

    md = render_markdown(rows)
    print(md)
    print("STATS_JSON_START")
    print(json.dumps(rows))
    print("STATS_JSON_END")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with Path(summary_path).open("a", encoding="utf-8") as fh:
            fh.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
