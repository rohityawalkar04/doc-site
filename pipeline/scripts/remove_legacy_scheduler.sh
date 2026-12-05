#!/usr/bin/env bash
# One-time cleanup for a legacy local macOS LaunchAgent.
# GitHub Actions is now the only supported unattended scheduler.
set -euo pipefail

LABEL="com.reelforge.daily"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
if [ -f "$PLIST" ]; then
  launchctl unload "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
fi

if launchctl list 2>/dev/null | grep -q "$LABEL"; then
  echo "ERROR: legacy LaunchAgent still appears loaded: $LABEL" >&2
  exit 1
fi

echo "Legacy local scheduler removed (or was not installed)."
echo "GitHub Actions is the sole scheduler for Gita & Grit."
