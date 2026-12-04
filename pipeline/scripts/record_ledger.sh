#!/usr/bin/env bash
# Commit and push state/published.json after every successful upload.
# Fail closed: never commit or push an invalid ledger or an unresolved rebase.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BRANCH="${BRANCH:-main}"
IDENT=(-c user.name=reelforge-bot -c user.email=reelforge-bot@users.noreply.github.com)

if [ ! -f state/published.json ]; then
  echo "record_ledger: state/published.json is missing - nothing to record" >&2
  exit 1
fi

# Validate before staging/committing. This prevents merge-conflict markers or a
# partial write from ever becoming the published source of truth.
python3 - <<'PY'
import json
from pathlib import Path

path = Path("state/published.json")
try:
    data = json.loads(path.read_text())
except (OSError, json.JSONDecodeError) as exc:
    raise SystemExit(f"record_ledger: refusing invalid state/published.json: {exc}")
if not isinstance(data, dict) or not isinstance(data.get("published"), list):
    raise SystemExit("record_ledger: ledger must be an object with a published array")
seen = set()
for index, entry in enumerate(data["published"]):
    if not isinstance(entry, dict) or not entry.get("topic_id"):
        raise SystemExit(f"record_ledger: invalid published entry at index {index}")
    topic_id = str(entry["topic_id"])
    if topic_id in seen:
        raise SystemExit(f"record_ledger: duplicate topic_id {topic_id!r}")
    seen.add(topic_id)
print(f"  ledger valid: {len(seen)} entries")
PY

git add state/
if [ -f config/topics-generated.yaml ]; then
  git add config/topics-generated.yaml
fi

if git diff --cached --quiet; then
  echo "  ledger unchanged"
  exit 0
fi

git "${IDENT[@]}" commit -q -m "chore: record published reel [skip ci]"

# Reconcile with the latest main before each push. If another writer changed
# the same ledger, abort the rebase and stop; never continue with conflict text.
for attempt in 1 2 3; do
  if git push origin "HEAD:${BRANCH}" >/dev/null 2>&1; then
    echo "  ledger pushed (attempt $attempt)"
    exit 0
  fi

  echo "  push attempt $attempt failed; fetching origin/${BRANCH}" >&2
  git fetch origin "${BRANCH}"
  if ! git rebase "origin/${BRANCH}"; then
    echo "record_ledger: rebase conflict; aborting and refusing to push" >&2
    git rebase --abort || true
    exit 1
  fi
  sleep $((attempt * 2))
done

echo "record_ledger: ledger NOT recorded after 3 attempts." >&2
exit 1
