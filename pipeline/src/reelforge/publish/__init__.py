"""Publisher dispatch.

Three properties matter for an unattended daily job:

  * Idempotent - a platform already recorded for a reel is skipped, so a retry
    after a partial failure never double-posts. The committed ledger is consulted
    too, not just this machine's sqlite: a fresh checkout has no history of its
    own, and that is how the 16-17 Nov jobs re-uploaded three reels.
  * Verified - before a YouTube upload, the channel's own feed is asked whether a
    video with this title is already live. A ledger is only as true as its last
    successful push; the channel is always true.
  * Isolated - one platform failing (expired token, quota, no business account)
    must not stop the other two. Failures are collected and reported at the end.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import ledger
from .. import meta as meta_mod
from .. import spec
from .. import state
from . import facebook, instagram, youtube

PLATFORMS = ("youtube", "instagram", "facebook")


def publish(cfg, store: state.Store, reel_id: str, platforms: list[str],
            dry_run: bool = True, ignore_ledger: bool = False) -> dict:
    reel = store.get_reel(reel_id)
    if not reel:
        raise SystemExit(f"unknown reel {reel_id!r} - run `reelforge list`")
    if reel["status"] not in ("rendered", "published"):
        raise SystemExit(f"reel {reel_id!r} is {reel['status']}, not rendered")

    meta = json.loads(reel["meta_json"] or "{}")
    video = Path(reel["video_path"] or "")
    if not video.exists():
        raise SystemExit(f"video missing on disk: {video}")

    # The platform's contract, before a quota unit is spent. One definition,
    # shared with `reelforge verify`, so a file that passes the manual check
    # cannot fail the automated one - and a file that cannot be published at all
    # is caught here rather than after a 1,600-unit upload that landed wrong.
    # The reel's own format decides the bounds: a 16:9 long-form video is not a
    # Short and must not be judged as one.
    fmt = str(meta.get("format") or "reel")
    spec_problems = spec.violations(video, fmt=fmt)
    if spec_problems:
        detail = "; ".join(f"{label} ({value})" for label, value in spec_problems)
        if dry_run:
            print(f"     ! spec: {detail} - a real publish would refuse this file")
        else:
            print(f"     REFUSED spec: {detail}")
            targets = [p for p in platforms if p in PLATFORMS] or list(platforms)
            return {"_failures": {p: f"SpecUnacceptable: {detail}" for p in targets}}

    # The committed ledger is the only record that survives a wiped filesystem; sqlite
    # is not. Until this check existed, `store.pub()` was the whole guard, so a run on
    # a fresh checkout uploaded whatever the ledger already knew about - which is how
    # the 16-17 Nov jobs uploaded the same three topics twice. Ask the ledger, here,
    # once, on behalf of every caller.
    topic_id = reel.get("topic_id")
    if not ignore_ledger and topic_id and ledger.is_published(topic_id):
        print(f"  = ledger: {topic_id} is already published -> skipping {reel_id}")
        print("     (rebuild-and-reupload on purpose: pass --force)")
        return {"skipped": True, "ledger": True, "topic_id": topic_id}

    results: dict[str, dict] = {}
    failures: dict[str, str] = {}

    for platform in platforms:
        if platform not in PLATFORMS:
            print(f"  ? unknown platform {platform!r}, skipping")
            continue

        existing = store.pub(reel_id, platform)
        if existing:
            print(f"  = {platform}: already published -> {existing['url']}")
            results[platform] = {"skipped": True, **existing}
            continue

        if not cfg.get(f"publish.{platform}.enabled", True):
            print(f"  - {platform}: disabled in config/channel.yaml")
            continue

        print(f"  -> {platform}")

        # The ledger only knows what this project recorded. The channel knows what is
        # actually live - including anything uploaded by hand or from a machine whose
        # ledger push lost. Ask it before spending 1,600 quota units, and before
        # putting the same video on the channel a second time.
        #
        # Fail closed when the channel cannot be read. A missed night is recoverable -
        # the topic stays out of the ledger and the next run picks it up - while a
        # second copy on the channel is not. `--force` is the human override.
        if platform == "youtube" and not ignore_ledger:
            live = youtube.recent_videos(cfg)
            if live is None:
                msg = ("channel feed unreadable after 3 attempts; refusing to upload "
                       "blind (a duplicate is worse than a missed night). Re-run, or "
                       "publish this one by hand with --force")
                failures[platform] = f"ChannelUnverified: {msg}"
                print(f"     REFUSED {msg}")
                continue
            wanted_title = meta_mod.youtube_meta(meta)["title"]
            existing_live = next(
                (v for v in live
                 if youtube.title_key(v["title"]) == youtube.title_key(wanted_title)),
                None,
            )
            if existing_live:
                # A title match is evidence that this topic was already uploaded
                # (typically the previous run succeeded but its ledger push lost).
                # Reconcile to the real remote ID; never create a synthetic
                # "published" entry with no video ID.
                remote_id = existing_live["video_id"]
                live_url = existing_live["url"]
                store.record_pub(reel_id, platform, remote_id, live_url)
                ledger.add(
                    topic_id,
                    title=existing_live["title"],
                    video_id=remote_id,
                    fmt=str(meta.get("format") or "reel"),
                    schedule_slot_ist=meta.get("schedule_slot_ist"),
                )
                print(f"     = youtube: matched existing channel video {remote_id}; "
                      "reconciled into ledger")
                results[platform] = {
                    "skipped": True,
                    "live_title": True,
                    "remote_id": remote_id,
                    "url": live_url,
                }
                continue

        if dry_run:
            print(f"     would upload {video.name} ({video.stat().st_size/1e6:.1f} MB)")
            results[platform] = {"dry_run": True}
            continue

        recorded_title = meta.get("title")
        try:
            if platform == "youtube":
                yt_payload = meta_mod.youtube_meta(meta)
                recorded_title = yt_payload["title"]
                out = youtube.upload(cfg, video, yt_payload)
            elif platform == "instagram":
                out = instagram.publish(cfg, video, meta_mod.instagram_meta(meta))
            else:
                out = facebook.publish(cfg, video, meta_mod.facebook_meta(meta))
        except Exception as e:  # noqa: BLE001 - one platform must not stop the rest
            failures[platform] = f"{type(e).__name__}: {e}"
            print(f"     FAILED {failures[platform][:300]}")
            continue

        store.record_pub(reel_id, platform, out["remote_id"], out.get("url", ""))
        # Keep the committed ledger in step with local publishing, or CI
        # re-uploads reels that are already live. Record the title and the id the
        # platform accepted, so the ledger can be reconciled against the channel
        # later - a list of topic ids cannot be joined to anything.
        ledger.add(reel.get("topic_id"), title=recorded_title,
                   video_id=out.get("remote_id") if platform == "youtube" else None,
                   fmt=str(meta.get("format") or "reel"),
                   schedule_slot_ist=meta.get("schedule_slot_ist"))
        print(f"     done {out.get('url') or out['remote_id']}")
        results[platform] = out

    published = [p for p, r in results.items() if not r.get("dry_run") and not r.get("skipped")]
    if published:
        store.set_status(reel_id, "published")

    if failures:
        print("\n  summary: " + ", ".join(
            f"{p} ok" for p, r in results.items() if not r.get("dry_run")
        ) + ("  |  " if results else "") + ", ".join(f"{p} FAILED" for p in failures))
        results["_failures"] = failures
    return results
