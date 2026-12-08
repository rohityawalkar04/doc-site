"""The long-form video channel's own schedule and state.

Deliberately a second implementation of the reels' scheduling *idea*, not a
second copy of its code: `videos/` must never import `pipeline/` (that boundary
is enforced by `videos/validate.py`), so the two schedulers share no module, no
state file and no credential.

What it owns
------------
* `state/published.json` - this channel's own record. It is committed, because a
  GitHub runner starts empty and the only way to know what already went out is a
  file in the repository.
* the slot (`23:00` IST) and its window.

Why the window is short
-----------------------
Reels publish six times a day (02, 06, 10, 14, 18, 22 IST). A video slot that
stayed due for days - or was retried for a week - would eventually burn upload
headroom that the reels are supposed to have. So a video slot is publishable from
23:00 until 05:59 IST: seven hours of retries, then it is missed, not repaid.

The channel itself has a daily upload cap that no amount of project separation
can raise. `MAX_UPLOADS_PER_DAY` is the *total* the channel is assumed to accept;
`channel_headroom.py` reads the public feed before an upload and the video stands
down when the day is already full, so the video can only ever be the upload that
loses its place - never one of the six reels.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "state" / "published.json"
STORIES = ROOT / "stories"

IST = ZoneInfo("Asia/Kolkata")
SLOT_HOUR = 23
SLOT_CLOCK = "23:00"
WINDOW_HOURS = 7          # 23:00 -> 05:59 IST, i.e. it stops before the 06:00 reel
PUBLISH_DAYS = (0, 1, 2, 3, 4, 5, 6)   # Mon=0; use (0, 2, 4) for Mon/Wed/Fri
MAX_UPLOADS_PER_DAY = 7   # the six reels plus this one


# --------------------------------------------------------------------- state
def _read() -> dict:
    """The state file, or raise.

    A missing file is a fresh checkout. A file that exists and will not parse is
    not the same thing: read as empty it says "no story has ever been used", and
    the next run would republish the first story. Fail closed.
    """
    if not STATE.exists():
        return {}
    try:
        raw = STATE.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"cannot read {STATE}: {exc}") from exc
    try:
        data = json.loads(raw) or {}
    except ValueError as exc:
        raise RuntimeError(
            f"{STATE} is not valid JSON: {exc}\n"
            "  Refusing to treat a corrupt state file as empty - that republishes "
            "a story that is already live.\n"
            f"  Restore it with: git show origin/main:videos/state/published.json > {STATE}"
        ) from exc
    if not isinstance(data.get("published"), list):
        raise RuntimeError(f"{STATE} must contain a 'published' list")
    return data


def _write(data: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _now(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(IST)
    return now.replace(tzinfo=IST) if now.tzinfo is None else now.astimezone(IST)


# --------------------------------------------------------------------- slots
def initialize(now: datetime | None = None) -> bool:
    """Record a rollout baseline so the slot before deployment is not published."""
    data = _read()
    if data.get("initialized_at"):
        return False
    data["initialized_at"] = _now(now).isoformat(timespec="seconds")
    data.setdefault("published", [])
    _write(data)
    return True


def window_start(now: datetime | None = None) -> datetime | None:
    """The start of the slot whose publishing window contains `now`, if any."""
    current = _now(now)
    today = current.replace(hour=SLOT_HOUR, minute=0, second=0, microsecond=0)
    if current >= today:
        return today
    yesterday = today - timedelta(days=1)
    if current < yesterday + timedelta(hours=WINDOW_HOURS):
        return yesterday
    return None


def slot_key(when: datetime) -> str:
    return f"{when.date().isoformat()} {SLOT_CLOCK}"


def next_due_slot(now: datetime | None = None) -> str | None:
    """The slot this run may publish for, or None."""
    start = window_start(now)
    if start is None:
        return None
    data = _read()
    baseline_raw = data.get("initialized_at")
    if not baseline_raw:
        return None
    baseline = datetime.fromisoformat(str(baseline_raw)).astimezone(IST)
    if start < baseline:
        return None
    if start.weekday() not in PUBLISH_DAYS:
        return None
    key = slot_key(start)
    if any(entry.get("slot") == key for entry in data["published"]):
        return None
    return key


# --------------------------------------------------------------------- stories
def story_paths() -> list[Path]:
    return sorted(p for p in STORIES.glob("*/story.yaml") if p.is_file())


def story_ids() -> list[str]:
    return [p.parent.name for p in story_paths()]


def used_story_ids() -> set[str]:
    return {str(e.get("story_id")) for e in _read()["published"]
            if e.get("status") == "published"}


def next_story() -> str:
    """The first story that has never been published, in directory order."""
    remaining = [sid for sid in story_ids() if sid not in used_story_ids()]
    if not remaining:
        raise SystemExit(
            f"every story in {STORIES} has been published.\n"
            f"  Add a directory there with a story.yaml ({len(story_ids())} used).\n"
            "  The run fails on purpose: a channel that stops posting should be loud."
        )
    return remaining[0]


def record(slot: str, story_id: str, status: str = "published",
           video_id: str | None = None, url: str | None = None,
           detail: str | None = None, now: datetime | None = None) -> None:
    """Append one outcome. Idempotent per slot: the first entry for a slot wins."""
    data = _read()
    if any(entry.get("slot") == slot for entry in data["published"]):
        return
    entry = {
        "slot": slot,
        "story_id": story_id,
        "status": status,
        "recorded_at": _now(now).isoformat(timespec="seconds"),
    }
    if video_id:
        entry["video_id"] = video_id
    if url:
        entry["url"] = url
    if detail:
        entry["detail"] = detail
    data["published"].append(entry)
    _write(data)


# --------------------------------------------------------------------- cli
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="videos/schedule.py")
    parser.add_argument("--json", action="store_true", help="machine-readable status")
    parser.add_argument("--init", action="store_true", help="record the rollout baseline")
    parser.add_argument("--record", action="store_true", help="record one outcome")
    parser.add_argument("--slot")
    parser.add_argument("--story")
    parser.add_argument("--status", default="published")
    parser.add_argument("--video-id")
    parser.add_argument("--url")
    parser.add_argument("--detail")
    parser.add_argument("--now", help="ISO timestamp, for tests")
    parser.add_argument("--github-output", help="append due/slot/story to a GITHUB_OUTPUT file")
    parser.add_argument("--manual", action="store_true",
                        help="a manual run publishes now, outside the 23:00 window")
    args = parser.parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else None

    if args.init:
        created = initialize(now)
        print("rollout baseline recorded" if created else "baseline already present")
        return 0

    if args.record:
        if not args.slot or not args.story:
            parser.error("--record needs --slot and --story")
        record(args.slot, args.story, args.status, args.video_id, args.url, args.detail, now)
        print(f"recorded {args.slot}: {args.story} ({args.status})")
        return 0

    if args.manual:
        # A human asking for a video now is not the scheduler. It gets its own
        # slot key, so it consumes a story but never the night's scheduled slot.
        current = _now(now)
        slot = f"manual-{current.strftime('%Y-%m-%d %H:%M')}"
    else:
        slot = next_due_slot(now)
    story = None
    if slot is not None:
        try:
            story = next_story()
        except SystemExit:
            story = None      # the workflow turns this into one loud, recorded failure
    status = {
        "due": slot is not None,
        "slot": slot,
        "story": story,
    }
    status["stories_left"] = sum(1 for sid in story_ids()
                                 if sid not in used_story_ids())
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as handle:
            handle.write(f"due={'true' if status['due'] else 'false'}\n")
            handle.write(f"slot={status['slot'] or ''}\n")
            handle.write(f"story={status['story'] or ''}\n")
    if args.json:
        print(json.dumps(status, indent=2))
    else:
        print("video slot: " + (slot or "none due")
              + (f" -> story {status['story']}" if status["story"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
