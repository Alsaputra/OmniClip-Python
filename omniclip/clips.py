"""Campaign rule normalisation, ported from App\\Services\\CampaignCreator."""
from __future__ import annotations

import re
from typing import Any

CONTENT_TYPES = {"podcast", "gaming", "vlog", "trending"}


def split_rule_list(value: Any) -> list[str]:
    if isinstance(value, list):
        items = [str(item) for item in value]
    else:
        items = re.split(r"[,\n]+", str(value or ""))
    cleaned = [item.strip() for item in items]
    seen: list[str] = []
    for item in cleaned:
        if item and item not in seen:
            seen.append(item)
    return seen


def build_rules(options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    min_duration = int(options.get("min_duration") or 15)
    max_duration = int(options.get("max_duration") or 60)
    min_duration = max(5, min_duration)
    max_duration = max(min_duration, max_duration)

    aspect_ratio = str(options.get("aspect_ratio") or "9:16")
    if aspect_ratio not in {"9:16", "1:1", "16:9"}:
        aspect_ratio = "9:16"

    subtitle_language = str(options.get("subtitle_language") or "id").lower()
    if subtitle_language not in {"id", "en", "auto"}:
        subtitle_language = "id"

    clip_count = max(1, min(10, int(options.get("clip_count") or 3)))

    return {
        "clip_count": clip_count,
        "min_duration": min_duration,
        "max_duration": max_duration,
        "aspect_ratio": aspect_ratio,
        "subtitle_language": subtitle_language,
        "banned_words": split_rule_list(options.get("banned_words")),
        "required_elements": split_rule_list(options.get("required_elements")),
    }
