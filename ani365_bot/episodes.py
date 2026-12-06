"""Anime365 episode order for the picker, the bot, and availability.

Some series pages include a second set of empty rows (type ``other``, label
«Другой N серия») plus a trailer. Those rows are not another cour. Real
episodes stay, in numeric order, and trailers, openings and endings follow.
"""
from __future__ import annotations

import re

_EXTRA_TYPES = {"preview", "trailer", "opening", "ending", "special", "pv", "cm", "music", "recap", "op", "ed"}
_EXTRA_TEXT = re.compile(
    r"trailer|трейлер|special|спешл|preview|\bpv\b|\bcm\b|music|opening|ending|опенинг|эндинг|recap",
    re.IGNORECASE,
)
_ALTERNATE_LABEL = re.compile(r"^друг(?:ой|ая|ое|ие)\b", re.IGNORECASE)
_LEADING_NUMBER = re.compile(
    r"(?:[A-Za-zА-Яа-яЁё]+\s+)?(\d+(?:[.,]\d+)?)(?:\s+серия)?\Z",
    re.IGNORECASE,
)
_ANY_NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)")


def _kind(episode):
    return str(episode.get("episodeType") or "").strip().casefold()


def _label(episode):
    return str(episode.get("episodeFull") or "").strip()


def is_alternate_episode(episode):
    """Empty Anime365 stub that repeats a number under another label."""
    if not isinstance(episode, dict):
        return False
    return _kind(episode) == "other" or bool(_ALTERNATE_LABEL.match(_label(episode)))


def is_extra_episode(episode):
    """Trailer, PV, opening, ending or special. Not a story episode."""
    if not isinstance(episode, dict) or is_alternate_episode(episode):
        return False
    blob = " ".join(str(episode.get(key) or "") for key in ("episodeType", "episodeFull", "episodeTitle"))
    return _kind(episode) in _EXTRA_TYPES or _EXTRA_TEXT.search(blob) is not None


def episode_sort_value(episode):
    """Numeric order from the display label, then from episodeInt."""
    if not isinstance(episode, dict):
        return None
    for key in ("episodeFull", "episodeInt"):
        text = str(episode.get(key) or "").strip()
        match = _LEADING_NUMBER.fullmatch(text)
        if match:
            return float(match.group(1).replace(",", "."))
    match = _ANY_NUMBER.search(str(episode.get("episodeFull") or episode.get("episodeInt") or ""))
    if match:
        return float(match.group(1).replace(",", "."))
    return None


def extra_badge(episode):
    """Short grid label that does not look like another story episode."""
    kind = _kind(episode)
    label = _label(episode)
    blob = f"{kind} {label} {episode.get('episodeTitle') or ''}"
    number = episode_sort_value(episode)
    suffix = "" if number is None else f" {number:g}"
    if kind in {"preview", "trailer"} or re.search(r"trailer|трейлер|\bpv\b", blob, re.IGNORECASE):
        return "Трейлер"
    if kind in {"opening", "op"} or re.search(r"opening|опенинг", blob, re.IGNORECASE):
        return f"OP{suffix}"
    if kind in {"ending", "ed"} or re.search(r"ending|эндинг", blob, re.IGNORECASE):
        return f"ED{suffix}"
    if kind == "special":
        return f"Спешл{suffix}"
    text = label or str(episode.get("episodeTitle") or kind or "Доп.")
    return text[:24]


def order_episodes(rows):
    """Story episodes by number, then extras. Drop alternate stubs when story exists.

    A series that really is episodes 1..23, all typed as tv/ona/ova/movie, is
    kept in full. Duplicate ids collapse. The same number on two story rows
    is kept: that can be a real second copy, and this function does not guess.
    """
    unique = []
    seen = set()
    for row in rows or ():
        if not isinstance(row, dict) or row.get("id") is None:
            continue
        try:
            episode_id = int(row["id"])
        except (TypeError, ValueError):
            continue
        if episode_id <= 0 or episode_id in seen:
            continue
        seen.add(episode_id)
        unique.append(row)
    story = [row for row in unique if not is_extra_episode(row) and not is_alternate_episode(row)]
    if not story:
        story = [row for row in unique if not is_extra_episode(row)]
    extras = [row for row in unique if is_extra_episode(row)]

    def key(row):
        value = episode_sort_value(row)
        return (value is None, 0 if value is None else value, int(row["id"]))

    return sorted(story, key=key) + sorted(extras, key=key)


def whole_story_episodes(rows):
    """Story episodes with a whole number. 6.5, trailers and extras do not count."""
    whole = []
    for row in order_episodes(rows):
        if is_extra_episode(row) or is_alternate_episode(row):
            continue
        value = episode_sort_value(row)
        if value is None or value <= 0 or value != int(value):
            continue
        whole.append(row)
    return whole


def availability_episode(rows):
    """Last story episode. A trailing trailer is not the newest episode."""
    ordered = order_episodes(rows)
    story = [row for row in ordered if not is_extra_episode(row)]
    if story:
        return story[-1]
    return ordered[-1] if ordered else None
