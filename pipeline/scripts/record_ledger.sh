#!/usr/bin/env bash
# Commit and push the publish ledger after every successful upload.
# On a concurrent main update, merge ledger entries by topic_id instead of
# abandoning a confirmed YouTube upload because JSON/YAML lines conflicted.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BRANCH="${BRANCH:-main}"
IDENT=(-c user.name=reelforge-bot -c user.email=reelforge-bot@users.noreply.github.com)
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if [ ! -f state/published.json ]; then
  echo "record_ledger: state/published.json is missing - nothing to record" >&2
  exit 1
fi

validate_ledger() {
  python3 - <<'PY'
import json
from pathlib import Path
p = Path("state/published.json")
try:
    data = json.loads(p.read_text())
except (OSError, json.JSONDecodeError) as exc:
    raise SystemExit(f"record_ledger: refusing invalid ledger: {exc}")
if not isinstance(data, dict) or not isinstance(data.get("published"), list):
    raise SystemExit("record_ledger: ledger must contain a published array")
seen = set()
for i, entry in enumerate(data["published"]):
    if not isinstance(entry, dict) or not entry.get("topic_id"):
        raise SystemExit(f"record_ledger: invalid entry at index {i}")
    tid = str(entry["topic_id"])
    if tid in seen:
        raise SystemExit(f"record_ledger: duplicate topic_id {tid!r}")
    seen.add(tid)
print(f"  ledger valid: {len(seen)} entries")
PY
}

merge_snapshots() {
  local local_ledger="$1"
  local local_topics="$2"
  python3 - "$local_ledger" "$local_topics" <<'PY'
import json, sys
from pathlib import Path

local_path, local_topics_path = map(Path, sys.argv[1:])

remote_path = Path("state/published.json")
remote = json.loads(remote_path.read_text()) if remote_path.exists() else {}
local = json.loads(local_path.read_text()) if local_path.exists() else {}

# Union by topic ID. Local values fill/update the remote entry, while a real
# remote video_id is never erased by an older or partial local record.
merged = {}
for source in (remote.get("published") or [], local.get("published") or []):
    for raw in source:
        entry = raw if isinstance(raw, dict) else {"topic_id": str(raw)}
        tid = str(entry.get("topic_id") or "").strip()
        if not tid:
            continue
        previous = merged.get(tid, {})
        current = {**previous, **entry}
        for key in ("video_id", "title", "published_at", "published_at_utc",
                    "schedule_slot_ist"):
            if not current.get(key) and previous.get(key):
                current[key] = previous[key]
        merged[tid] = current

def stamp_map(data):
    value = data.get("last_published")
    if isinstance(value, dict):
        return value
    return {"reel": value} if value else {}

stamps = {}
for source in (stamp_map(remote), stamp_map(local)):
    for fmt, value in source.items():
        if value and (fmt not in stamps or str(value) > str(stamps[fmt])):
            stamps[fmt] = value

result = {"published": list(merged.values())}
if stamps:
    result["last_published"] = stamps
baseline = [v for v in (remote.get("schedule_initialized_at"),
                        local.get("schedule_initialized_at")) if v]
if baseline:
    result["schedule_initialized_at"] = min(baseline)

remote_path.parent.mkdir(parents=True, exist_ok=True)
remote_path.write_text(json.dumps(result, indent=2) + "\n")

# Preserve runtime-composed topics across concurrent edits. The committed
# ledger remains authoritative; this merge keeps the topic catalogue complete.
if local_topics_path.exists() and Path("config/topics-generated.yaml").exists():
    try:
        import yaml
        remote_topics_path = Path("config/topics-generated.yaml")
        remote_topics = yaml.safe_load(remote_topics_path.read_text()) or {}
        local_topics = yaml.safe_load(local_topics_path.read_text()) or {}
        by_id = {}
        for item in (remote_topics.get("topics") or []) + (local_topics.get("topics") or []):
            if isinstance(item, dict) and item.get("id"):
                by_id[str(item["id"])] = item
        combined = {**remote_topics, **local_topics}
        combined["topics"] = list(by_id.values())
        remote_topics_path.write_text(
            yaml.safe_dump(combined, sort_keys=False, allow_unicode=True)
        )
    except Exception as exc:
        print(f"  ! generated-topic catalogue merge skipped: {exc}", flush=True)
PY
  validate_ledger
}

git add state/
if [ -f config/topics-generated.yaml ]; then
  git add config/topics-generated.yaml
fi
validate_ledger

if ! git diff --cached --quiet; then
  git "${IDENT[@]}" commit -q -m "chore: record published reel [skip ci]"
fi

for attempt in 1 2 3 4 5; do
  if git push origin "HEAD:${BRANCH}" >/dev/null 2>&1; then
    echo "  ledger pushed (attempt $attempt)"
    exit 0
  fi

  echo "  push attempt $attempt failed; merging latest origin/${BRANCH}" >&2
  git fetch origin "${BRANCH}"
  cp state/published.json "$TMP/published.local.json"
  if [ -f config/topics-generated.yaml ]; then
    cp config/topics-generated.yaml "$TMP/topics-generated.local.yaml"
  else
    rm -f "$TMP/topics-generated.local.yaml"
  fi

  # Reset to the new remote head, then merge the durable local publish record
  # into it. This avoids textual JSON rebase conflicts and preserves both writers.
  git reset --hard "origin/${BRANCH}"
  merge_snapshots "$TMP/published.local.json" "$TMP/topics-generated.local.yaml"
  git add state/published.json
  if [ -f config/topics-generated.yaml ]; then
    git add config/topics-generated.yaml
  fi
  if git diff --cached --quiet; then
    echo "  remote already contains this publish record"
    exit 0
  fi
  git "${IDENT[@]}" commit -q -m "chore: reconcile published reel ledger [skip ci]"
  sleep "$attempt"
done

echo "record_ledger: ledger NOT recorded after 5 merge-and-push attempts." >&2
exit 1
