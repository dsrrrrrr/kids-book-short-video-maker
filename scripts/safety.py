from __future__ import annotations

from typing import Iterable


def find_banned_hits(texts: Iterable[str], banned_words: list[str]) -> list[str]:
    lowered = [w.lower().strip() for w in banned_words if w and w.strip()]
    if not lowered:
        return []
    joined = "\n".join(texts).lower()
    hits = sorted({word for word in lowered if word in joined})
    return hits

