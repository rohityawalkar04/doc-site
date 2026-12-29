"""ASS subtitle generation with per-word karaoke.

edge-tts gives exact word start/end offsets, so each word's karaoke slot runs
from its own start to the *next* word's start. That absorbs the pauses between
words, which is what stops a caption line drifting out of sync halfway through.
"""
from __future__ import annotations

import re
from pathlib import Path

HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{size},{primary},{secondary},{outline},&H80000000,0,0,0,0,100,100,1.0,0,1,{border},{shadow},5,80,80,0,1
Style: HookTitle,{font},82,&H0052D6FF,&H0052D6FF,{outline},&H90000000,0,0,0,0,100,100,2.0,0,1,7,4,8,60,60,210,1
Style: Brand,Inter,34,&H45F5E6C8,&H45F5E6C8,{outline},&H00000000,-1,0,0,0,100,100,4.0,0,1,2,1,8,60,60,105,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

PUNCT_BREAK = re.compile(r"[.!?;,:]$")
HANGING_WORDS = frozenset({
    "a", "an", "the", "to", "of", "in", "on", "at", "by", "for", "from",
    "with", "into", "onto", "and", "or", "but", "as", "is", "are", "was",
    "were", "be", "its", "your", "his", "her", "their", "our", "my",
    "this", "that", "these", "those", "you", "they", "we", "he", "she",
    "every", "all", "some", "any", "each", "no", "not", "never", "without",
    "until", "before", "after", "when", "where", "who", "what", "why", "how",
    "only", "just", "very", "most", "finds", "makes", "takes", "gives",
    "holds", "keeps", "shows", "leaves", "turns", "built", "like", "than",
    "start", "starts", "keep", "feels", "seems", "looking",
})


def _ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _escape(text: str) -> str:
    # Strictly replace em/en dashes with plain punctuation.
    text = text.replace("\u2014", ", ").replace("\u2013", "-")
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def _norm_word(raw: str) -> str:
    return re.sub(r"[^a-zA-Z']", "", raw or "").lower()


def _chunks(words: list[dict], max_words: int, max_chars: int) -> list[list[dict]]:
    out: list[list[dict]] = []
    cur: list[dict] = []
    for idx, w in enumerate(words):
        cand = cur + [w]
        text = " ".join(x["w"] for x in cand)
        is_last_in_clause = (idx == len(words) - 1) or bool(PUNCT_BREAK.search(w["w"]))
        # Allow a single short final word to stay attached rather than creating a 1-word orphan.
        eff_max_words = max_words + (1 if is_last_in_clause and len(w["w"]) <= 6 else 0)
        eff_max_chars = max_chars + (5 if is_last_in_clause and len(w["w"]) <= 6 else 0)
        too_long = len(cand) > eff_max_words or len(text) > eff_max_chars
        if cur and too_long:
            carry: list[dict] = []
            # Walk back across chained function words (e.g. "Waiting to be" -> don't leave "Waiting to").
            while (
                len(cur) >= 2
                and not PUNCT_BREAK.search(cur[-1]["w"])
                and _norm_word(cur[-1]["w"]) in HANGING_WORDS
            ):
                carry.insert(0, cur.pop())
            out.append(cur)
            cur = carry + [w]
        else:
            cur = cand
        if PUNCT_BREAK.search(w["w"]):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [c for c in out if c]


def _short_hook_banner(title: str) -> str:
    clean = _escape(title).strip()
    clean = re.sub(r"\s*\([^)]*\)", "", clean)
    clean = re.sub(r"#\w+", "", clean).strip(" .,:;-?!")
    words = clean.split()
    return " ".join(words[:5]).upper()


def build(cfg, scenes: list[dict], out_path: Path, *,
          hook_title: str | None = None, total_seconds: float | None = None) -> Path:
    """scenes: [{words: [...], offset: float}] with offset = scene start on the master timeline."""
    w = int(cfg.get("visuals.width", 1080))
    h = int(cfg.get("visuals.height", 1920))
    max_words = int(cfg.get("captions.max_words_per_line", 3))
    max_chars = int(cfg.get("captions.max_chars_per_line", 18))
    upper = bool(cfg.get("captions.uppercase", True))
    y = int(cfg.get("captions.y", 1340))
    shadow = int(cfg.get("captions.shadow", 4))

    lines = [
        HEADER.format(
            w=w, h=h,
            font=cfg.get("captions.font", "Anton"),
            size=int(cfg.get("captions.size", 112)),
            primary=cfg.get("captions.primary", "&H004DD8FF"),
            secondary=cfg.get("captions.secondary", "&H00FFFFFF"),
            outline=cfg.get("captions.outline", "&H000A0A0E"),
            border=int(cfg.get("captions.outline_width", 8)),
            shadow=shadow,
        )
    ]

    est_total = total_seconds or (
        max((float(s.get("offset", 0.0)) + float(s.get("seconds", 0.0)) for s in scenes), default=35.0)
    )

    brand = str(cfg.get("captions.brand_badge", "") or "").strip()
    if brand and h > w:
        lines.append(
            f"Dialogue: 2,{_ts(0.05)},{_ts(max(1.0, est_total - 0.35))},Brand,,0,0,0,,"
            r"{\fad(200,400)}" + _escape(brand.upper())
        )

    if cfg.get("captions.hook_title", False) and hook_title and h > w:
        banner = _short_hook_banner(hook_title)
        if banner:
            lines.append(
                f"Dialogue: 3,{_ts(0.0)},{_ts(2.55)},HookTitle,,0,0,0,,"
                r"{\fscx94\fscy94\t(0,140,\fscx100\fscy100)\fad(80,300)}" + banner
            )

    # Flatten chunks so each caption smoothly holds into brief pauses without flickering off.
    flat: list[tuple[float, list[dict]]] = []
    for scene in scenes:
        base = float(scene.get("speech_offset", scene.get("offset", 0.0)))
        for chunk in _chunks(scene.get("words", []), max_words, max_chars):
            flat.append((base, chunk))

    for idx, (base, chunk) in enumerate(flat):
        start = base + chunk[0]["start"]
        raw_end = base + chunk[-1]["end"]
        if idx + 1 < len(flat):
            nxt_base, nxt_chunk = flat[idx + 1]
            next_start = nxt_base + nxt_chunk[0]["start"]
            end = min(next_start, max(raw_end + 0.10, min(next_start, raw_end + 0.30)))
        else:
            end = min(max(raw_end + 0.10, est_total - 0.25), raw_end + 0.55)
        end = max(start + 0.14, end)

        parts = []
        for i, word in enumerate(chunk):
            slot_start = word["start"]
            slot_end = chunk[i + 1]["start"] if i + 1 < len(chunk) else word["end"]
            cs = max(3, round(max(0.06, slot_end - slot_start) * 100))
            text = _escape(word["w"].upper() if upper else word["w"])
            parts.append(r"{\k%d}%s " % (cs, text))

        head = (
            r"{\an5\pos(%d,%d)\fscx93\fscy93\t(0,100,\fscx100\fscy100)\fad(35,35)}"
            % (w // 2, y)
        )
        lines.append(
            f"Dialogue: 1,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{head}{''.join(parts).strip()}"
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
