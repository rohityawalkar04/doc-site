"""Fail-fast validation for every pipeline configuration file.

Run from pipeline/: PYTHONPATH=src python -m reelforge.validation
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFLICT = re.compile(r"^(<<<<<<< |=======\s*$|>>>>>>> )", re.MULTILINE)
TOPIC_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class UniqueKeyLoader(yaml.SafeLoader):
    """Safe YAML loader that rejects duplicate mapping keys instead of overwriting."""


def _construct_mapping(loader: UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False):
    loader.flatten_mapping(node)
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping", node.start_mark,
                "found an unhashable mapping key", key_node.start_mark,
            ) from exc
        if duplicate:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping", node.start_mark,
                f"duplicate key {key!r}", key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)


def _load(path: Path, errors: list[str]) -> Any:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        errors.append(f"{path.relative_to(ROOT)}: cannot read: {exc}")
        return None

    if CONFLICT.search(raw):
        errors.append(f"{path.relative_to(ROOT)}: unresolved Git merge-conflict marker")
        return None
    try:
        return yaml.load(raw, Loader=UniqueKeyLoader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f"line {mark.line + 1}, column {mark.column + 1}: " if mark else ""
        errors.append(f"{path.relative_to(ROOT)}: YAML error at {where}{exc}")
        return None


def _validate_topic_rows(path: Path, rows: Any, errors: list[str], *, reel: bool = False) -> list[str]:
    label = path.relative_to(ROOT)
    if not isinstance(rows, list):
        errors.append(f"{label}: 'topics' must be a YAML list")
        return []

    ids: list[str] = []
    for index, topic in enumerate(rows, start=1):
        where = f"{label}: topic #{index}"
        if not isinstance(topic, dict):
            errors.append(f"{where} must be a mapping")
            continue
        topic_id = topic.get("id")
        if not isinstance(topic_id, str) or not TOPIC_ID.fullmatch(topic_id):
            errors.append(f"{where} has a missing/invalid id: {topic_id!r}")
        else:
            ids.append(topic_id)
        if not isinstance(topic.get("title"), str) or not topic["title"].strip():
            errors.append(f"{where} ({topic_id or 'no id'}) has no title")
        if reel:
            beats = topic.get("beats")
            if not isinstance(beats, list) or not beats:
                errors.append(f"{where} ({topic_id or 'no id'}) must have a non-empty beats list")
                continue
            for beat_no, beat in enumerate(beats, start=1):
                if not isinstance(beat, dict):
                    errors.append(f"{where} ({topic_id}).beats[{beat_no}] must be a mapping with n/v")
                    continue
                if not isinstance(beat.get("n"), str) or not beat["n"].strip():
                    errors.append(f"{where} ({topic_id}).beats[{beat_no}] is missing narration 'n'")
                if not isinstance(beat.get("v"), str) or not beat["v"].strip():
                    errors.append(f"{where} ({topic_id}).beats[{beat_no}] is missing visual 'v'")
    return ids


def validate_all(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    config_dir = root / "config"
    workflow_dir = root.parent / ".github" / "workflows"
    files = sorted(config_dir.glob("*.yaml")) + sorted(config_dir.glob("*.yml"))
    if workflow_dir.exists():
        files += sorted(workflow_dir.glob("*.yaml")) + sorted(workflow_dir.glob("*.yml"))

    documents: dict[Path, Any] = {}
    for path in files:
        data = _load(path, errors)
        if data is not None and not isinstance(data, dict):
            errors.append(f"{path.relative_to(root.parent)}: document root must be a mapping")
        documents[path] = data

    channel_path = config_dir / "channel.yaml"
    channel = documents.get(channel_path) or {}
    script = channel.get("script", {}) if isinstance(channel, dict) else {}
    min_scenes = int(script.get("min_scenes", 1)) if isinstance(script, dict) else 1
    max_scenes = int(script.get("max_scenes", 10_000)) if isinstance(script, dict) else 10_000

    # The reel queue is one logical queue spread over curated + generated files.
    reel_ids: dict[str, str] = {}
    for name in ("topics.yaml", "topics-generated.yaml"):
        path = config_dir / name
        if path not in documents or documents[path] is None:
            continue
        data = documents[path] or {}
        ids = _validate_topic_rows(path, data.get("topics"), errors, reel=True)
        for topic_id in ids:
            if topic_id in reel_ids:
                errors.append(
                    f"duplicate reel topic id {topic_id!r}: {reel_ids[topic_id]} and {path.relative_to(root.parent)}"
                )
            else:
                reel_ids[topic_id] = path.relative_to(root.parent).as_posix()
        rows = data.get("topics") or []
        if isinstance(rows, list):
            for index, topic in enumerate(rows, start=1):
                if isinstance(topic, dict) and isinstance(topic.get("beats"), list):
                    count = len(topic["beats"])
                    if count < min_scenes or count > max_scenes:
                        errors.append(
                            f"{path.relative_to(root.parent)}: topic #{index} ({topic.get('id')}) "
                            f"has {count} beats; channel config requires {min_scenes}-{max_scenes}"
                        )

    # Validate other topic queues independently; productivity is parked and has
    # a deliberately different beat shape, so only its IDs/titles are checked.
    for name in ("topics-video.yaml", "topics-productivity.yaml"):
        path = config_dir / name
        if path not in documents or documents[path] is None:
            continue
        data = documents[path] or {}
        _validate_topic_rows(path, data.get("topics"), errors, reel=False)

    bank_path = config_dir / "topic-bank.yaml"
    bank = documents.get(bank_path)
    if isinstance(bank, dict):
        themes = bank.get("themes")
        if not isinstance(themes, list) or not themes:
            errors.append("pipeline/config/topic-bank.yaml: 'themes' must be a non-empty list")
        else:
            seen: set[str] = set()
            for index, theme in enumerate(themes, start=1):
                if not isinstance(theme, dict):
                    errors.append(f"pipeline/config/topic-bank.yaml: theme #{index} must be a mapping")
                    continue
                theme_id = theme.get("id")
                if not isinstance(theme_id, str) or not TOPIC_ID.fullmatch(theme_id):
                    errors.append(f"pipeline/config/topic-bank.yaml: theme #{index} has an invalid id")
                elif theme_id in seen:
                    errors.append(f"pipeline/config/topic-bank.yaml: duplicate theme id {theme_id!r}")
                else:
                    seen.add(theme_id)

    return errors


def main() -> int:
    errors = validate_all()
    if errors:
        print("CONFIGURATION VALIDATION FAILED:")
        for error in errors:
            print(f"  FAIL {error}")
        return 1
    print("configuration validation passed: YAML syntax, duplicate YAML keys, conflict markers, topic schemas and IDs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
