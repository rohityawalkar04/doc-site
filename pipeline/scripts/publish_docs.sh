#!/usr/bin/env bash
# Ensure GitHub Pages serves the site at the repository root, and print the URLs.
#
# The pages used to live twice: once at the repo root (where Pages serves them)
# and once in docs/ (which this script copied root-ward). That is one commit of
# no-op content and two files to keep in step for every wording change. There is
# now one copy, at the root, and this script only does what is not automatic:
# enable Pages, if it is not enabled already.
#
# Requires: gh auth login (with repo scope).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SITE="$(cd "$ROOT/.." && pwd)"
REPO="${1:-doc-site}"

if ! gh auth status >/dev/null 2>&1; then
  echo "gh is not authenticated. Run: gh auth login -h github.com" >&2
  exit 1
fi

OWNER="$(gh api user -q .login)"
echo "-> owner: $OWNER   repo: $REPO"

for page in index.html privacy.html terms.html; do
  if [ ! -f "$SITE/$page" ]; then
    echo "  !! missing $SITE/$page - the site lives at the repository root" >&2
    exit 1
  fi
done

# CONTACT_EMAIL must be a real address or reviewers treat the policy as boilerplate.
if grep -q "CONTACT_EMAIL" "$SITE"/*.html 2>/dev/null; then
  echo
  echo "  !! CONTACT_EMAIL is still a placeholder."
  echo "     Fix with: sed -i '' 's/CONTACT_EMAIL/you@gmail.com/g' $SITE/*.html"
  echo "     Then re-run this script. Aborting."
  exit 1
fi

echo "-> enabling Pages (branch main, root)"
echo '{"source":{"branch":"main","path":"/"}}' \
  | gh api -X POST "repos/$OWNER/$REPO/pages" --input - >/dev/null 2>&1 \
  || echo '{"source":{"branch":"main","path":"/"}}' \
     | gh api -X PUT "repos/$OWNER/$REPO/pages" --input - >/dev/null 2>&1 \
  || true

BASE="https://$OWNER.github.io/$REPO"
echo
echo "  Pages builds from main on every push - nothing to copy. Check in 1-2 minutes:"
echo "    $BASE/"
echo "    $BASE/privacy.html"
echo "    $BASE/terms.html"
echo
echo "  Authorized domain for the OAuth consent screen:"
echo "    $OWNER.github.io"
