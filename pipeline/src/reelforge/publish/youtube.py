"""YouTube Shorts upload via the Data API v3.

Cost is quota, not money: videos.insert is 1,600 units of the 10,000/day default
budget, so ~6 uploads per day per project. Quota resets at midnight Pacific.

Two traps worth knowing:
  * While the OAuth consent screen is in "Testing", refresh tokens expire after 7
    days. Publish the app ("In production", unverified is fine for your own
    channel) or the nightly job starts failing silently.
  * Uploads from an unaudited project made after 28 July 2020 are forced to
    private. Public uploads need the API audit form once.
"""
from __future__ import annotations

import os
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from ..text import title_key  # noqa: F401 - re-exported: check_channel imports it here

# quota_check() calls channels.list(mine=True), which requires youtube.readonly.
# Both scopes must be granted together during a fresh OAuth consent flow; an
# existing refresh token cannot acquire a newly added scope by refreshing.
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
API = "youtube"
VERSION = "v3"
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
ATOM = "{http://www.w3.org/2005/Atom}"


def _recent_videos_api(cfg, max_results: int = 50) -> list[dict] | None:
    """Fetch recent uploads via YouTube Data API (1 quota unit, immune to RSS 503s).

    Every YouTube channel's uploads playlist ID is its channel ID with 'UC'
    replaced by 'UU'. Uses the existing `youtube.readonly` OAuth scope.
    Returns None when OAuth credentials are absent or the API call fails so the
    caller can fall back to the public RSS feed.
    """
    cid = str(cfg.get("publish.youtube.channel_id", "") or "").strip()
    if not cid or not cid.startswith("UC"):
        return None
    token = Path(cfg.path(os.environ.get("YT_TOKEN", "secrets/yt_token.json")))
    if not token.exists():
        return None
    uploads_playlist = "UU" + cid[2:]
    try:
        svc = _service(cfg)
        resp = svc.playlistItems().list(
            part="snippet",
            playlistId=uploads_playlist,
            maxResults=min(50, max(1, int(max_results))),
        ).execute()
    except Exception as e:  # noqa: BLE001 - fall back to RSS if API cannot answer
        print(f"     ! YouTube Data API playlist lookup failed ({type(e).__name__}: "
              f"{str(e)[:120]}); falling back to public RSS feed", flush=True)
        return None

    videos: list[dict] = []
    for item in resp.get("items") or []:
        snippet = item.get("snippet") or {}
        title = str(snippet.get("title") or "").strip()
        rid = (snippet.get("resourceId") or {}).get("videoId")
        video_id = str(rid or "").strip()
        if title and video_id:
            videos.append({
                "title": title,
                "video_id": video_id,
                "url": f"https://youtu.be/{video_id}",
            })
    return videos


def recent_videos(cfg, timeout: float = 15.0, attempts: int = 3) -> list[dict] | None:
    """Recent channel uploads with stable video IDs.

    Prefers the authenticated YouTube Data API uploads playlist (1 quota unit,
    50-video window, unaffected by datacenter IP 503 throttling on public RSS),
    and falls back to the zero-quota public RSS feed when OAuth is unavailable.
    None means neither source could be verified; callers must fail closed.
    """
    cid = str(cfg.get("publish.youtube.channel_id", "") or "").strip()
    if not cid:
        return None

    api_videos = _recent_videos_api(cfg)
    if api_videos is not None:
        return api_videos

    url = FEED.format(cid=cid)
    yt_ns = "{http://www.youtube.com/xml/schemas/2015}"
    headers = {"User-Agent": "Mozilla/5.0 (compatible; ReelForge/2.1)"}
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
            root = ET.fromstring(body)
            videos = []
            for entry in root.findall(f"{ATOM}entry"):
                title = entry.findtext(f"{ATOM}title")
                video_id = entry.findtext(f"{yt_ns}videoId")
                if title and video_id:
                    videos.append({
                        "title": title.strip(),
                        "video_id": video_id.strip(),
                        "url": f"https://youtu.be/{video_id.strip()}",
                    })
            return videos
        except (urllib.error.URLError, OSError, ValueError, ET.ParseError) as e:
            if attempt == attempts:
                print(f"     ! channel feed unreadable after {attempts} attempts: "
                      f"{type(e).__name__}: {str(e)[:120]}", flush=True)
                return None
            time.sleep(2 * attempt)
    return None


def recent_titles(cfg, timeout: float = 15.0, attempts: int = 3) -> list[str] | None:
    """Compatibility wrapper returning titles from the channel's recent uploads."""
    videos = recent_videos(cfg, timeout=timeout, attempts=attempts)
    return None if videos is None else [video["title"] for video in videos]


def _service(cfg):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    secret = Path(cfg.path(os.environ.get("YT_CLIENT_SECRET", "secrets/yt_client_secret.json")))
    token = Path(cfg.path(os.environ.get("YT_TOKEN", "secrets/yt_token.json")))
    creds = None
    if token.exists():
        creds = Credentials.from_authorized_user_file(str(token), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        # run_local_server() waits for a browser callback. In CI there is no
        # browser and no TTY, so it would block until the job timeout (45 min)
        # and report nothing useful. Refuse instead.
        interactive = sys.stdin.isatty() and not (
            os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS")
        )
        if not interactive:
            raise RuntimeError(
                "no usable YouTube token, and this is a non-interactive run.\n"
                "  Authorise once on your own machine:\n"
                "    ./reelforge publish <reel_id> --platforms youtube --yes\n"
                "  Then copy the whole contents of secrets/yt_token.json into the\n"
                "  YT_TOKEN_JSON repository secret (Settings > Secrets > Actions)."
            )
        if not secret.exists():
            raise RuntimeError(
                f"missing OAuth client secret at {secret}\n"
                "  Google Cloud Console > APIs & Services > Credentials >\n"
                "  Create credentials > OAuth client ID > Desktop app, then save the JSON."
            )
        try:
            creds = InstalledAppFlow.from_client_secrets_file(
                str(secret), SCOPES
            ).run_local_server(port=0, open_browser=True, prompt="consent")
        except Exception as e:  # noqa: BLE001 - the message is the whole point
            msg = str(e)
            if "access_denied" in msg.lower() or "403" in msg:
                raise RuntimeError(
                    "Google refused the request: access_denied.\n"
                    "  The OAuth app is in 'Testing' and this account is not an\n"
                    "  approved tester.\n\n"
                    "  Fix (preferred): Cloud Console > APIs & Services > OAuth\n"
                    "  consent screen > Audience > Publish app. It stays 'unverified',\n"
                    "  which is fine for your own channel, and - unlike Testing - the\n"
                    "  refresh token does not expire after 7 days.\n\n"
                    "  Quick fix: same page > Test users > Add users > your address.\n\n"
                    "  Also check the browser is signed in as the account that owns\n"
                    "  the Cloud project."
                ) from e
            raise
    token.parent.mkdir(parents=True, exist_ok=True)
    token.write_text(creds.to_json())
    return build(API, VERSION, credentials=creds, cache_discovery=False)


def authorise(cfg) -> Path:
    """Run the OAuth consent flow on purpose and cache the token.

    Separate from upload() so re-authorising never requires uploading something
    just to refresh a credential.
    """
    from google_auth_oauthlib.flow import InstalledAppFlow

    secret = Path(cfg.path(os.environ.get("YT_CLIENT_SECRET", "secrets/yt_client_secret.json")))
    token = Path(cfg.path(os.environ.get("YT_TOKEN", "secrets/yt_token.json")))
    if not secret.exists():
        raise RuntimeError(
            f"missing OAuth client secret at {secret}\n"
            "  Google Cloud Console > APIs & Services > Credentials >\n"
            "  Create credentials > OAuth client ID > Desktop app."
        )
    # Force a fresh consent screen so Google grants the newly added read scope
    # and returns a refresh token suitable for the GitHub Actions secret.
    creds = InstalledAppFlow.from_client_secrets_file(
        str(secret), SCOPES
    ).run_local_server(port=0, open_browser=True, prompt="consent")
    token.parent.mkdir(parents=True, exist_ok=True)
    token.write_text(creds.to_json())
    try:
        os.chmod(token, 0o600)
    except OSError:
        pass
    return token


def watch_url(fmt: str, vid: str) -> str:
    """Where the upload actually landed.

    A Short lives on the Shorts surface; a 16:9 two-minute video does not, and
    recording a /shorts/ link for it puts a dead URL in the ledger and in every
    report built from it.
    """
    if (fmt or "reel") == "video":
        return f"https://youtu.be/{vid}"
    return f"https://youtube.com/shorts/{vid}"


def quota_check(cfg) -> str | None:
    """One-unit Data API call that proves the token AND the daily quota.

    `videos.insert` costs 1,600 units of the project's 10,000/day. If they are
    already gone, a run would spend a whole build - 585 neurons and ten minutes
    for a reel, 1,620 and twenty for a video - before discovering it at the
    upload. `channels.list` costs one unit and fails with `quotaExceeded` in
    exactly that state, so the refusal costs 0.0001% of what it saves.

    Returns None when the project can still upload, or a problem string.
    """
    try:
        svc = _service(cfg)
        svc.channels().list(part="id", mine=True).execute()
    except Exception as e:  # noqa: BLE001 - the message is the finding
        msg = str(e)
        low = msg.lower()
        if "insufficient authentication scopes" in low or "insufficientpermissions" in low:
            return (
                "YouTube OAuth token is missing the youtube.readonly scope required "
                "by the channel/quota preflight.\n"
                "     A refresh cannot add scopes to an existing token.\n"
                "     On your Mac, run: ./scripts/reauth.sh\n"
                "     Complete Google consent; the script updates YT_TOKEN_JSON in GitHub.\n"
                "     Then rerun the workflow."
            )
        if "quota" in low:
            return (
                "YouTube API quota exhausted for this project (10,000 units/day).\n"
                "     1,600 of them go on one upload.\n"
                "     Resets at midnight Pacific = 12:30 IST.\n"
                "     Refusing to build: the upload would fail after the render."
            )
        return f"YouTube API call failed (token or network, not quota): {msg[:200]}"
    return None


def upload(cfg, video: Path, meta: dict) -> dict:
    from googleapiclient.http import MediaFileUpload

    svc = _service(cfg)
    body = {
        "snippet": {
            "title": meta["title"],
            "description": meta["description"],
            "tags": meta.get("tags", []),
            "categoryId": str(cfg.get("publish.youtube.category_id", "27")),
        },
        "status": {
            "privacyStatus": cfg.get("publish.youtube.privacy", "public"),
            "selfDeclaredMadeForKids": bool(cfg.get("publish.youtube.made_for_kids", False)),
        },
    }
    media = MediaFileUpload(str(video), chunksize=8 * 1024 * 1024, resumable=True,
                            mimetype="video/mp4")
    req = svc.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        try:
            status, response = req.next_chunk()
        except Exception as e:  # HttpError
            msg = str(e)
            low = msg.lower()
            if "uploadlimitexceeded" in low or "exceeded the number of videos" in low:
                raise RuntimeError(
                    "YouTube CHANNEL upload limit reached - this is not API quota.\n"
                    "  YouTube caps how many videos one channel may upload per day, and\n"
                    "  new or unverified channels get a low cap.\n"
                    "  - Raise it: youtube.com/verify (phone verification, free).\n"
                    "  - Or wait: the limit resets daily.\n"
                    "  The reel stays unpublished and will retry on the next run."
                ) from e
            if "quotaexceeded" in low or "exceeded your quota" in low:
                raise RuntimeError(
                    "YouTube API quota exhausted (1,600 units per upload of 10,000/day).\n"
                    "  Resets at midnight Pacific. ~6 uploads/day per project."
                ) from e
            raise
        if status:
            print(f"      youtube upload {int(status.progress() * 100)}%", flush=True)

    vid = response["id"]

    thumb = meta.get("thumbnail")
    if thumb and Path(str(thumb)).exists():
        # 50 quota units. A long-form video without a thumbnail falls back to a
        # random frame from the first seconds, which is the single biggest CTR
        # cost you can avoid for free.
        try:
            svc.thumbnails().set(
                videoId=vid,
                media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg"),
            ).execute()
            print("      thumbnail set")
        except Exception as e:  # noqa: BLE001 - an upload without it still shipped
            print(f"      ! thumbnail not set ({type(e).__name__}: {str(e)[:120]})")

    requested = body["status"]["privacyStatus"]
    actual = (response.get("status") or {}).get("privacyStatus")
    if actual and actual != requested:
        print(
            f"      ! requested {requested}, got {actual}. Unaudited Google Cloud projects\n"
            "        force uploads private. Request the YouTube API audit to publish publicly."
        )
    return {"remote_id": vid, "url": watch_url(meta.get("format", "reel"), vid),
            "privacy": actual}
