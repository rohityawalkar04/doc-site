"""Per-platform metadata.

Cross-posting the same file is fine; cross-posting the same *text* is not. Each
platform gets its own title/description/caption and its own hashtag mix, because
the audiences search differently.
"""
from __future__ import annotations

YT_EXTRA = [
    "#Shorts",
    "#YouTubeShorts",
    "#GitaAndGrit",
    "#BhagavadGita",
    "#Stoicism",
    "#Mindset",
    "#Discipline",
    "#SelfImprovement",
    "#AncientWisdom",
    "#Krishna",
    "#Motivation",
    "#ViralShorts",
]
YT_DISCOVERY_TAGS = [
    "gita and grit",
    "bhagavad gita wisdom",
    "bhagavad gita lessons",
    "ancient indian wisdom",
    "stoic mindset shorts",
    "discipline motivation",
    "self improvement shorts",
    "mahabharata lessons",
    "lord krishna quotes",
    "mental toughness",
    "mindset shift",
    "daily discipline",
    "youtube shorts",
    "viral shorts",
    "indian philosophy",
]
IG_EXTRA = ["#reels", "#reelsinstagram", "#explore"]


def _plain(text: str) -> str:
    return (text or "").replace("\u2014", ", ").replace("\u2013", "-").strip()


def _source_line(meta: dict) -> str:
    src = _plain(meta.get("source") or "")
    return f"\n\nSource: {src}" if src else ""


def _pack_tags(candidates: list[str], max_chars: int = 475) -> list[str]:
    """Deduplicate tags case-insensitively and stay strictly inside YouTube's 500-char limit."""
    out: list[str] = []
    seen: set[str] = set()
    used = 0
    for raw in candidates:
        t = _plain(raw).lstrip("#").strip()
        if not t:
            continue
        k = t.casefold()
        if k in seen:
            continue
        add_len = len(t) + (1 if out else 0)
        if used + add_len > max_chars:
            continue
        seen.add(k)
        out.append(t)
        used += add_len
    return out


def _reel_title_with_tags(base_title: str, hashtags: list[str]) -> str:
    """Append up to 2 high-volume Shorts hashtags to reel titles when room allows (<=100 chars)."""
    title = _plain(base_title)
    if "#shorts" in title.casefold():
        return title[:100]
    epic = next(
        (h for h in hashtags if h.casefold() in {
            "#bhagavadgita", "#mahabharata", "#ramayana", "#chanakya", "#stoicism",
        }),
        "#BhagavadGita",
    )
    for suffix in (f" #Shorts {epic}", " #Shorts"):
        if len(title) + len(suffix) <= 100:
            return title + suffix
    return title[:100]


def youtube_meta(meta: dict) -> dict:
    is_video = meta.get("format") == "video"
    extras = [] if is_video else YT_EXTRA
    # Preserve case-insensitive uniqueness while prioritizing topic-specific hashtags first.
    hashtags: list[str] = []
    seen_h: set[str] = set()
    for raw in list(meta.get("hashtags") or []) + extras:
        h = _plain(str(raw))
        if not h:
            continue
        if not h.startswith("#"):
            h = "#" + h
        if h.casefold() not in seen_h:
            seen_h.add(h.casefold())
            hashtags.append(h)

    desc_hashtags = hashtags[:14]  # YouTube ignores all hashtags if >15
    tag_candidates = [h.lstrip("#") for h in desc_hashtags] + (
        [] if is_video else YT_DISCOVERY_TAGS
    )
    tags = _pack_tags(tag_candidates, max_chars=475)

    description = _plain(meta.get("description") or "")
    if meta.get("cta"):
        description += "\n\n" + _plain(meta["cta"])
    description += _source_line(meta)
    description += "\n\n" + " ".join(desc_hashtags)

    base_title = _plain(meta["title"])
    title = base_title[:100] if is_video else _reel_title_with_tags(base_title, desc_hashtags)
    return {"title": title, "description": description.strip(), "tags": tags,
            "format": meta.get("format") or "reel"}


def facebook_meta(meta: dict) -> str:
    """Facebook descriptions show ~1-2 lines before 'See more'. Lead with the hook."""
    text = (meta.get("caption") or meta["title"]).strip()
    if meta.get("cta"):
        text += " " + meta["cta"].strip()
    text += _source_line(meta)
    hashtags = list(dict.fromkeys(meta.get("hashtags", []) + ["#reels", "#reelsfb"]))
    text += "\n\n" + " ".join(hashtags[:12])
    return text[:2100]


def instagram_meta(meta: dict) -> str:
    caption = (meta.get("caption") or meta["title"]).strip()
    if meta.get("cta"):
        caption += " " + meta["cta"].strip()
    caption += _source_line(meta)
    hashtags = list(dict.fromkeys(meta.get("hashtags", []) + IG_EXTRA))
    caption += "\n\n" + " ".join(hashtags[:20])
    return caption[:2100]
