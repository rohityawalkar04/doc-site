#!/usr/bin/env python3
"""Upload a QA-approved long-form MP4 and thumbnail to the Gita & Grit channel."""
from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path

import yaml
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
EXPECTED_CHANNEL_FRAGMENT = "gita & grit"


def credentials() -> Credentials:
    required = ("VIDEO_YOUTUBE_CLIENT_ID", "VIDEO_YOUTUBE_CLIENT_SECRET",
                "VIDEO_YOUTUBE_REFRESH_TOKEN")
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise RuntimeError("Missing independent Video publishing secrets: " + ", ".join(missing))
    creds = Credentials(
        token=None,
        refresh_token=os.environ["VIDEO_YOUTUBE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["VIDEO_YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["VIDEO_YOUTUBE_CLIENT_SECRET"],
        scopes=SCOPES,
    )
    creds.refresh(Request())
    return creds


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", default="videos/out/first-video.mp4")
    parser.add_argument("--thumbnail", default="videos/out/thumbnail.jpg")
    parser.add_argument("--privacy-status", choices=("unlisted", "public"), default="unlisted")
    parser.add_argument("--story", help="take title, description and tags from "
                                       "videos/stories/<id>/story.yaml")
    parser.add_argument("--result-json", help="write {video_id,url,privacy} here")
    args = parser.parse_args()
    path = Path(args.file)
    if not path.is_file() or path.stat().st_size < 1_000_000:
        raise RuntimeError(f"MP4 missing or unexpectedly small: {path}")
    thumbnail = Path(args.thumbnail)
    if thumbnail.exists() and (thumbnail.suffix.lower() not in {".jpg", ".jpeg", ".png"}
                               or thumbnail.stat().st_size > 2_000_000):
        raise RuntimeError("Thumbnail must be JPG/PNG and no larger than 2 MB")
    logging.getLogger("googleapiclient").setLevel(logging.WARNING)
    youtube = build("youtube", "v3", credentials=credentials(), cache_discovery=False)

    channel = youtube.channels().list(part="snippet", mine=True).execute()
    items = channel.get("items", [])
    if len(items) != 1:
        raise RuntimeError("Could not uniquely identify the authenticated YouTube channel.")
    channel_title = items[0]["snippet"]["title"]
    if EXPECTED_CHANNEL_FRAGMENT not in channel_title.casefold():
        raise RuntimeError(
            f"Publishing account mismatch: authenticated channel is {channel_title!r}, "
            "not the expected Gita & Grit channel. No upload attempted."
        )

    if args.story:
        story_dir = Path(__file__).resolve().parent / "stories" / args.story
        story = yaml.safe_load((story_dir / "story.yaml").read_text(encoding="utf-8")) or {}
        title = str(story.get("title") or args.story).strip()
        description = str(story.get("description") or "").strip()
        tags = [str(tag).strip() for tag in (story.get("tags") or []) if str(tag).strip()]
    else:
        title = "Why You Feel Lost Even When Everything Seems Fine"
        description = (
            "Your life can look fine on the outside and still feel directionless. "
            "This video explores why that happens and a practical way to find your next step.\n\n"
            "Try the three-column reflection exercise from the video. Choose one meaningful "
            "step and complete it this week.\n\n"
            "#SelfImprovement #PersonalGrowth #Motivation"
        )
        tags = ["self improvement", "personal growth", "motivation",
                "feeling lost", "finding direction", "mindset"]
    if len(title) > 100:
        title = title[:100].rstrip()
    if not description:
        description = title

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags[:15],
            "categoryId": "27",
        },
        "status": {"privacyStatus": args.privacy_status, "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(path), mimetype="video/mp4",
                            chunksize=8 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Upload progress: {int(status.progress() * 100)}%")
    video_id = response.get("id")
    if not video_id:
        raise RuntimeError("YouTube upload response did not include a video ID.")

    if thumbnail.is_file():
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumbnail), mimetype="image/jpeg")
            ).execute()
            print("Custom thumbnail uploaded.")
        except Exception as exc:  # Video upload must not be reported as failed after success.
            print(f"WARNING: video uploaded, but YouTube rejected the custom thumbnail: {exc}")
    else:
        print("WARNING: no thumbnail file found; YouTube's generated thumbnail will remain.")

    print(f"Published to {channel_title}")
    print(f"Video ID: {video_id}")
    print(f"URL: https://www.youtube.com/watch?v={video_id}")
    print(f"Privacy: {args.privacy_status}")
    if args.result_json:
        Path(args.result_json).write_text(json.dumps({
            "video_id": video_id,
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "privacy": args.privacy_status,
            "channel": channel_title,
        }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
