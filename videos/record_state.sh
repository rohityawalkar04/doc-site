#!/usr/bin/env bash
# Commit and push videos/state/published.json. Mirrors the reels' ledger script in
# behaviour (validate, retry, abort on conflict) but owns its own file, so the two
# workflows can never overwrite each other's record.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"   # videos/
cd "$ROOT/.."                            # repository root, where .git lives

BRANCH="${BRANCH:-main}"
IDENT=(-c user.name=video-bot -c user.email=video-bot@users.noreply.github.com)

if [ ! -f videos/state/published.json ]; then
  echo "record_state: videos/state/published.json is missing - nothing to record" >&2
  exit 1
fi

python3 - <<'PY'
import json
from pathlib import Path

path = Path("videos/state/published.json")
try:
    data = json.loads(path.read_text())
except (OSError, json.JSONDecodeError) as exc:
    raise SystemExit(f"record_state: refusing invalid state file: {exc}")
if not isinstance(data.get("published"), list):
    raise SystemExit("record_state: state must hold a published list")
seen = set()
for entry in data["published"]:
    if not isinstance(entry, dict) or not entry.get("slot") or not entry.get("story_id"):
        raise SystemExit(f"record_state: invalid entry {entry!r}")
    if entry["slot"] in seen:
        raise SystemExit(f"record_state: duplicate slot {entry['slot']!r}")
    seen.add(entry["slot"])
print(f"  state valid: {len(seen)} slot(s)")
PY

git add videos/state/
if git diff --cached --quiet; then
  echo "  state unchanged"
  exit 0
fi

git "${IDENT[@]}" commit -q -m "chore(video): record published video [skip ci]"

for attempt in 1 2 3; do
  if git push origin "HEAD:${BRANCH}" >/dev/null 2>&1; then
    echo "  state pushed (attempt $attempt)"
    exit 0
  fi
  echo "  push attempt $attempt failed; fetching origin/${BRANCH}" >&2
  git fetch origin "${BRANCH}"
  if ! git rebase "origin/${BRANCH}"; then
    echo "record_state: rebase conflict; aborting and refusing to push" >&2
    git rebase --abort || true
    exit 1
  fi
  sleep $((attempt * 2))
done

echo "record_state: NOT recorded after 3 attempts." >&2
exit 1
