#!/usr/bin/env python3
"""Deterministic story/retention quality gate for the isolated cartoon reel."""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path

REQUIRED_SCENE_FIELDS = ("emotion", "action", "camera", "retention_device", "camera_scale", "camera_x")

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--story", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--preview-seconds", type=int, default=0)
    args = parser.parse_args()

    cfg = json.loads(args.story.read_text(encoding="utf-8"))
    lines = cfg["scripts"]["en"]
    scenes = cfg.get("storyboard", [])
    duration = int(cfg["duration_seconds"])
    errors: list[str] = []
    checks: list[dict] = []

    def check(name: str, passed: bool, detail: str) -> None:
        checks.append({"name": name, "passed": passed, "detail": detail})
        if not passed:
            errors.append(f"{name}: {detail}")

    check("eight_story_beats", len(lines) == 8 and len(scenes) == 8,
          f"scripts={len(lines)}, storyboard={len(scenes)}; expected 8 each")
    hook = lines[0].strip() if lines else ""
    hook_words = re.findall(r"\\b[\\w']+\\b", hook)
    check("opening_hook", 5 <= len(hook_words) <= 22 and bool(re.search(r"[.!?]$", hook)),
          f"{len(hook_words)} words; opening must be concise and complete")
    cta = lines[-1].lower() if lines else ""
    check("ending_payoff_cta", any(term in cta for term in ("you", "start", "today", "right now", "?")),
          "ending should give the viewer a clear takeaway or action")
    if scenes:
        ordered = all(float(s.get("start_seconds", -1)) < float(s.get("end_seconds", -1)) for s in scenes)
        check("scene_timing", ordered and abs(float(scenes[0]["start_seconds"])) < 0.001
              and abs(float(scenes[-1]["end_seconds"]) - duration) < 0.001,
              "scene timings must be ordered and cover the full reel")
        for idx, scene in enumerate(scenes, 1):
            missing = [field for field in REQUIRED_SCENE_FIELDS if field not in scene]
            check(f"scene_{idx}_direction", not missing,
                  "missing " + ", ".join(missing) if missing else "emotion, action, camera and retention cue defined")
        gaps = [float(scenes[i]["start_seconds"]) - float(scenes[i-1]["end_seconds"])
                for i in range(1, len(scenes))]
        check("no_story_gaps", all(abs(gap) < 0.05 for gap in gaps),
              "scene beats should connect without dead-air gaps")
        cues = [str(s.get("retention_device", "")).strip() for s in scenes]
        check("retention_cues", all(cues) and len(set(cues)) >= 4,
              "use varied visual changes across the reel, not one repeated trick")

    score = round(100 * sum(item["passed"] for item in checks) / max(1, len(checks)))
    plan = {
        "title": cfg.get("title", {}).get("en", "3D Cartoon Reel"),
        "duration_seconds": duration,
        "preview_seconds": args.preview_seconds or None,
        "hook": hook,
        "score": score,
        "status": "passed" if not errors else "failed",
        "checks": checks,
        "scenes": scenes[:2] if args.preview_seconds else scenes,
        "limitations": ["This is a deterministic pre-publish quality check, not a prediction of actual audience retention."]
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    print(f"[quality-gate] score={score}/100 status={plan['status']}", flush=True)
    for item in checks:
        print(f"[quality-gate] {'PASS' if item['passed'] else 'FAIL'} {item['name']}: {item['detail']}", flush=True)
    if errors:
        raise SystemExit("Story quality gate failed: " + "; ".join(errors))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
