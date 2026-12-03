"""Reuse one series' translation and quality on later episodes.

Anime365 gives every episode its own translation id. The same studio is often
uploaded as «AniLibria», «AniLibria.TV» or «[AniLibria]». Matching stays inside
the saved kind, so a dub is never replaced by subtitles.
"""
from __future__ import annotations

import re
import unicodedata

from .translations import viewing_type

_NOISE = {
    "tv", "субтитры", "субтитр", "субтитров", "озвучка", "voice", "sub",
    "raw", "dub", "дубляж",
}


def studio_tokens(value):
    text = unicodedata.normalize("NFKC", str(value or "")).casefold().replace("ё", "е")
    text = text.replace(".", " ")
    text = re.sub(r"[\[\]\(\)\{\}«»\"'`]+", " ", text)
    text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
    return [token for token in text.split() if token not in _NOISE and not token.isdigit()]


def studios_match(left, right):
    """True when two labels are the same studio with a prefix, suffix or brackets."""
    a, b = studio_tokens(left), studio_tokens(right)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    if long[:len(short)] == short and len("".join(short)) >= 4:
        return True
    return any(len(token) >= 5 and token in b for token in a)


def translation_studio(row):
    if not isinstance(row, dict):
        return ""
    return str(row.get("authorsSummary") or row.get("title") or "").strip()


def match_translation(rows, *, kind, language, studio, translation_id=None):
    """Pick the saved translation, or the same studio in the same kind.

    A different kind is never returned. ``translation_id`` wins when that exact
    row is still on this episode.
    """
    rows = [row for row in rows or () if isinstance(row, dict)]
    if translation_id is not None:
        exact = next((row for row in rows if str(row.get("id")) == str(translation_id)), None)
        if exact is not None:
            return exact
    if not kind or not studio:
        return None
    same_kind = []
    for row in rows:
        row_kind, row_language = viewing_type(row)
        if row_kind != kind:
            continue
        if language and row_language and row_language != language:
            continue
        same_kind.append(row)
    named = [row for row in same_kind if studios_match(studio, translation_studio(row))]
    if not named:
        return None

    def rank(row):
        tokens = studio_tokens(translation_studio(row))
        return (0 if tokens == studio_tokens(studio) else 1, translation_studio(row).casefold())

    return sorted(named, key=rank)[0]


def choose_quality(available, wanted):
    """Keep the saved height, or the next lower one. Never step up."""
    heights = []
    for value in available or ():
        try:
            height = int(value)
        except (TypeError, ValueError):
            continue
        if height > 0:
            heights.append(height)
    heights = sorted(set(heights))
    try:
        wanted = int(wanted)
    except (TypeError, ValueError):
        return heights[-1] if heights else None
    if wanted in heights:
        return wanted
    lower = [height for height in heights if height < wanted]
    return max(lower) if lower else None


def unavailable_reason(kind, studio):
    name = " ".join(str(studio or "").split()) or "выбранный"
    if kind == "voice":
        return f"Озвучка {name} недоступна для этой серии."
    if kind == "sub":
        return f"Субтитры {name} недоступны для этой серии."
    return f"Перевод {name} недоступен для этой серии."


def quality_reason(wanted):
    return f"Качество {wanted}p недоступно для этого перевода."
