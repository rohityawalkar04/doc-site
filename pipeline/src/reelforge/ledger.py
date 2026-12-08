"""Single source of truth for "which topic has already been published".

Two things publish reels: you, locally, and the cloud job in CI. They used to
track that separately - sqlite locally, a committed JSON file in CI - which meant
CI would happily re-upload a reel that was already live. That is exactly how a
duplicate upload burned through YouTube's per-channel daily cap.

This module is the one ledger both paths write to. It is committed, because the
CI runner has no history to fall back on.

Each entry carries the title and video id the platform actually accepted, not
just the topic id. A list of topic ids cannot be joined to the channel, so
"does the ledger match reality?" was unanswerable: script titles are generated,
and `topics.yaml` titles are only what the script was asked for. Legacy entries
that are bare strings still read fine and are upgraded in place by `add()`.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path


def _path() -> Path:
    return Path(__file__).resolve().parents[2] / "state" / "published.json"


def _read() -> dict:
    """The ledger, or raise.

    A missing file means "nothing published yet", which is legitimate on a fresh
    clone. A file that exists and cannot be parsed is *not* the same thing: read as
    empty it says "nothing has ever been published", and every guard downstream
    (publish's ledger check, next_topic's novelty check, check_channel's
    reconciliation) then behaves as if the channel were new. That is the duplicate
    upload this module exists to prevent, reachable from a bad merge or a partial
    write. Fail closed instead; every caller already treats an exception as a
    failed run.
    """
    p = _path()
    if not p.exists():
        return {}
    try:
        raw = p.read_text()
    except OSError as exc:
        raise RuntimeError(
            f"cannot read the published ledger at {p}: {exc}\n"
            "  Refusing to continue: an unreadable ledger reads as 'nothing has "
            "been published', which re-uploads what is already live."
        ) from exc
    try:
        return json.loads(raw) or {}
    except ValueError as exc:
        raise RuntimeError(
            f"the published ledger at {p} is not valid JSON: {exc}\n"
            "  Refusing to treat a corrupt ledger as empty - that re-uploads what "
            "is already live.\n"
            "  Restore it from the last good commit, e.g.:\n"
            f"    git show origin/main:pipeline/state/published.json > {p}"
        ) from exc


def entries() -> list[dict]:
    """Every entry as a dict, upgrading legacy bare strings on read.

    Legacy shape:  "five-minute-rule"
    Current shape: {"topic_id": ..., "title": ..., "video_id": ..., "published_at": ...}
    """
    out: list[dict] = []
    for raw in _read().get("published") or []:
        if isinstance(raw, dict):
            topic_id = str(raw.get("topic_id") or "").strip()
            if not topic_id:
                continue
            out.append({
                "topic_id": topic_id,
                "title": raw.get("title"),
                "video_id": raw.get("video_id"),
                "published_at": raw.get("published_at"),
                "published_at_utc": raw.get("published_at_utc"),
                "schedule_slot_ist": raw.get("schedule_slot_ist"),
            })
        elif str(raw).strip():
            out.append({"topic_id": str(raw), "title": None, "video_id": None,
                        "published_at": None})
    return out


def load() -> list[str]:
    return [e["topic_id"] for e in entries()]


def last_published_date(fmt: str = "reel") -> str | None:
    """UTC date of the most recent publish *for this format*. Used to make retries
    idempotent.

    Scoped per format because the two builds share one ledger and one `--once-per-day`
    guard: without the scope, the 08:37 IST video stamps today's date and the 19:07
    IST reel then decides a reel has already gone out and exits. A legacy string
    value (written before formats existed) is the reel's date, which is what it was.
    """
    raw = _read().get("last_published")
    if isinstance(raw, dict):
        value = raw.get(fmt)
        return str(value) if value else None
    # A legacy string predates video builds entirely, so it can only be the
    # reel's date. Returning it for "video" would make the first video run skip
    # because a reel had published that same day.
    return (raw or None) if fmt == "reel" else None


def add(topic_id: str | None, when: str | None = None,
        title: str | None = None, video_id: str | None = None,
        fmt: str = "reel", schedule_slot_ist: str | None = None) -> None:
    """Idempotent: records a topic once, whatever platform succeeded.

    A second call updates the entry in place - that is how a legacy bare string
    gains its title and video id the next time the reel is touched - and only
    the fields actually supplied are overwritten.
    """
    if not topic_id:
        return
    tid = str(topic_id)
    now = datetime.now(timezone.utc)
    stamp = when or now.strftime("%Y-%m-%d")
    published_at_utc = now.isoformat(timespec="seconds")
    data = _read()
    new_raw: list[dict] = []
    found = False
    for raw in data.get("published") or []:
        current = raw if isinstance(raw, dict) else {"topic_id": str(raw)}
        if str(current.get("topic_id")) != tid:
            new_raw.append(current)
            continue
        found = True
        merged = dict(current)
        if title:
            merged["title"] = title
        if video_id:
            merged["video_id"] = video_id
        merged.setdefault("published_at", stamp)
        merged.setdefault("published_at_utc", published_at_utc)
        if schedule_slot_ist:
            merged["schedule_slot_ist"] = schedule_slot_ist
        new_raw.append(merged)
    if not found:
        entry = {
            "topic_id": tid,
            "published_at": stamp,
            "published_at_utc": published_at_utc,
        }
        if schedule_slot_ist:
            entry["schedule_slot_ist"] = schedule_slot_ist
        if title:
            entry["title"] = title
        if video_id:
            entry["video_id"] = video_id
        new_raw.append(entry)

    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    previous = data.get("last_published")
    stamps = dict(previous) if isinstance(previous, dict) else (
        {"reel": previous} if previous else {}
    )
    stamps[fmt] = stamp
    # Write back over the document that was read, not a fresh two-key dict:
    # rebuilding it silently deleted `schedule_initialized_at`, so every publish
    # reset the rollout baseline and the schedule quietly restarted from "now".
    data["published"] = new_raw
    data["last_published"] = stamps
    p.write_text(json.dumps(data, indent=2) + "\n")


def is_published(topic_id: str) -> bool:
    return str(topic_id) in load()


# IST slots, polled by a five-minute watchdog. A slot is publishable only until
# the next one starts: six slots a day is exactly YouTube's default six-upload
# daily cap (6 x 1,600 of 10,000 units), so a missed slot is missed - it is never
# drained later, because a backlog would spend a day's quota in an hour.
IST = ZoneInfo("Asia/Kolkata")
REEL_SCHEDULE_TIMES = ("02:00", "06:00", "10:00", "14:00", "18:00", "22:00")


def _ist(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(IST)
    return now.replace(tzinfo=IST) if now.tzinfo is None else now.astimezone(IST)


def _slot_at(day, clock: str) -> datetime:
    hour, minute = (int(part) for part in clock.split(":"))
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)


def _next_slot_after(moment: datetime) -> datetime:
    """The slot that closes this one's publishing window."""
    for day in (moment.date(), moment.date() + timedelta(days=1)):
        for clock in REEL_SCHEDULE_TIMES:
            candidate = _slot_at(day, clock)
            if candidate > moment:
                return candidate
    raise AssertionError("unreachable: the schedule repeats every day")


def completed_schedule_slots() -> set[str]:
    """Return schedule-slot keys already attached to published ledger entries."""
    return {str(e.get("schedule_slot_ist")) for e in entries()
            if e.get("schedule_slot_ist")}


def initialize_schedule(now: datetime | None = None) -> bool:
    """Persist a rollout baseline so legacy publishes are not mistaken for missed slots."""
    data = _read()
    if data.get("schedule_initialized_at"):
        return False
    data["schedule_initialized_at"] = _ist(now).isoformat(timespec="seconds")
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2) + "\n")
    return True


def current_schedule_slot(now: datetime | None = None) -> tuple[datetime, str] | None:
    """(start, key) of the newest slot that has started, at or after rollout."""
    current = _ist(now)
    baseline_raw = _read().get("schedule_initialized_at")
    if not baseline_raw:
        return None
    baseline = datetime.fromisoformat(str(baseline_raw)).astimezone(IST)
    best: tuple[datetime, str] | None = None
    # All gaps are four hours, so yesterday and today cover every case.
    for day in (current.date() - timedelta(days=1), current.date()):
        for clock in REEL_SCHEDULE_TIMES:
            start = _slot_at(day, clock)
            if baseline <= start <= current and (best is None or start > best[0]):
                best = (start, f"{day.isoformat()} {clock}")
    return best


def next_due_schedule_slot(now: datetime | None = None) -> str | None:
    """The slot this run may publish for, or None.

    Only the *current* slot is ever due. The next slot closes the window, so a
    slot that keeps failing stops being retried once the next one starts - and a
    run that has been queued while an earlier one publishes finds nothing due
    instead of claiming the slot a second time.
    """
    slot = current_schedule_slot(now)
    if slot is None:
        return None
    _, key = slot
    return None if key in completed_schedule_slots() else key


def schedule_window_closes_at(now: datetime | None = None) -> str:
    """'HH:MM IST', when the slot that is due now stops being publishable."""
    return _next_slot_after(_ist(now)).strftime("%H:%M IST")

