"""JSON-backed Anime365, Shikimori and optional model stand-ins.

The stand-ins never open a network connection and never log tokens, prompts
or model text. Real clients stay in place when the matching dev switch is off.
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from ..config import ConfigError
from ..recommendations.llm import LLMError, user_message
from ..shikimori import ShikimoriError


_FIXTURE = Path(__file__).with_name("fixtures") / "recommendations.json"
_DEV_ACCESS = "dev-access"
_DEV_REFRESH = "dev-refresh"


def load_recommendations_fixture(path=None):
    """Read the local recommendation fixture. Raises ConfigError if it is unusable."""
    fixture_path = Path(path) if path else _FIXTURE
    try:
        payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        raise ConfigError("The local recommendation fixture could not be read.") from None
    if not isinstance(payload, dict):
        raise ConfigError("The local recommendation fixture is not an object.")
    rates = payload.get("rates")
    anime = payload.get("anime")
    if not isinstance(rates, list) or not isinstance(anime, list):
        raise ConfigError("The local recommendation fixture is missing rates or anime.")
    statuses = {str(row.get("status") or "") for row in rates if isinstance(row, dict)}
    if not {"completed", "dropped", "planned"} <= statuses:
        raise ConfigError("The local recommendation fixture must include completed, dropped and planned.")
    cards = {}
    for row in anime:
        if isinstance(row, dict) and str(row.get("id") or "").isdigit():
            cards[str(row["id"])] = _card(row)
    if not any(item.get("related") for item in cards.values()):
        raise ConfigError("The local recommendation fixture must include a sequel relation.")
    return {"shikimori_user_id": str(payload.get("shikimori_user_id") or "9001"),
            "rates": [row for row in rates if isinstance(row, dict)],
            "cards": cards}


def seed_dev_user(store, user_id, bundle):
    """Connect the dev user to the fixture list once. Later picks are kept."""
    if not store.external_account_status(user_id, "shikimori")["connected"]:
        store.save_external_account(
            user_id, "shikimori", _DEV_ACCESS, _DEV_REFRESH,
            time.time() + 365 * 24 * 60 * 60, bundle["shikimori_user_id"])
    if store.external_user_rate_count(user_id, "shikimori") == 0:
        store.import_external_rates(user_id, "shikimori", _import_rates(bundle["rates"]))


def _import_rates(rates):
    imported = []
    for row in rates:
        anime_id = str(row.get("target_id") or "").strip()
        rate_id = str(row.get("id") or "").strip()
        status = str(row.get("status") or "").strip()
        title = str(row.get("title") or "").strip()
        if not anime_id.isdigit() or not rate_id or not status or not title:
            continue
        try:
            score = int(row.get("score") or 0)
        except (TypeError, ValueError):
            score = 0
        try:
            episodes = max(0, int(row.get("episodes") or 0))
        except (TypeError, ValueError):
            episodes = 0
        imported.append({
            "external_rate_id": rate_id,
            "external_anime_id": anime_id,
            "status": status,
            "episodes": episodes,
            "score": score if 1 <= score <= 10 else None,
            "title": title,
            "updated_at": _stamp(row.get("updated_at")),
        })
    return imported


def _stamp(value):
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def _card(row):
    genres = []
    themes = []
    for genre in row.get("genres") or ():
        if not isinstance(genre, dict):
            continue
        genre_id = str(genre.get("id") or "").strip()
        name = str(genre.get("name") or "").strip()
        if not genre_id.isdigit() or not name:
            continue
        kind = str(genre.get("kind") or "genre").strip().casefold()
        genres.append({"id": genre_id, "name": name[:80], "kind": kind[:16]})
        if kind == "theme":
            themes.append(name)
    related = []
    for relation in row.get("related") or ():
        if not isinstance(relation, dict):
            continue
        anime = relation.get("anime") if isinstance(relation.get("anime"), dict) else {}
        anime_id = str(anime.get("id") or "").strip()
        kind = str(relation.get("relation") or "").strip().casefold()
        if not anime_id.isdigit() or not kind:
            continue
        try:
            year = int(anime.get("year") or 0) or None
        except (TypeError, ValueError):
            year = None
        try:
            episodes = int(anime.get("episodes") or 0) or None
        except (TypeError, ValueError):
            episodes = None
        related.append({
            "relation": kind,
            "anime": {
                "id": anime_id,
                "mal_id": str(anime.get("mal_id") or "").strip() or None,
                "title": str(anime.get("title") or "").strip()[:180],
                "kind": str(anime.get("kind") or "").strip().casefold() or None,
                "year": year,
                "status": str(anime.get("status") or "released").strip().casefold(),
                "episodes": episodes,
            },
        })
    try:
        year = int(row.get("year") or 0) or None
    except (TypeError, ValueError):
        year = None
    try:
        episodes = int(row.get("episodes") or 0) or None
    except (TypeError, ValueError):
        episodes = None
    similar = []
    for value in row.get("similar") or ():
        text = str(value).strip()
        if text.isdigit() and text not in similar:
            similar.append(text)
    return {
        "id": str(row["id"]),
        "mal_id": str(row.get("mal_id") or "").strip() or None,
        "title": str(row.get("title") or "").strip()[:180],
        "score": row.get("score") or 0,
        "kind": str(row.get("kind") or "tv").strip().casefold(),
        "status": str(row.get("status") or "released").strip().casefold(),
        "episodes": episodes,
        "franchise": str(row.get("franchise") or "").strip()[:120] or None,
        "year": year,
        "genres": genres,
        "themes": themes[:8],
        "description": " ".join(str(row.get("description") or "").split())[:400],
        "related": related,
        "related_loaded": True,
        "similar": similar,
    }


def _anime365_row(card):
    mal_id = str(card.get("mal_id") or "").strip()
    if not mal_id.isdigit():
        return None
    series_id = int(mal_id)
    return {
        "id": series_id,
        "myAnimeListId": series_id,
        "titles": {"ru": card.get("title") or "Без названия"},
        "year": card.get("year"),
        "type": card.get("kind") or "tv",
        "typeTitle": card.get("kind") or "tv",
        "posterUrlSmall": f"https://smotret-anime.app/posters/{series_id}.jpg",
    }


class FixtureAnime365:
    """Anime365 answers from the fixture. MAL ids that are absent resolve to nothing."""

    def __init__(self, bundle):
        self._by_mal = {}
        for card in bundle["cards"].values():
            row = _anime365_row(card)
            if row:
                self._by_mal[str(row["myAnimeListId"])] = row

    async def series(self, series_id):
        try:
            key = str(int(series_id))
        except (TypeError, ValueError):
            return {"id": series_id, "myAnimeListId": None}
        row = self._by_mal.get(key)
        return dict(row) if row else {"id": int(series_id), "myAnimeListId": None}

    async def series_by_mal_id(self, mal_id):
        try:
            key = str(int(mal_id))
        except (TypeError, ValueError):
            return []
        row = self._by_mal.get(key)
        return [dict(row)] if row else []

    async def episodes(self, series_id):
        return []

    async def series_translations(self, series_id):
        return []

    async def search(self, query):
        return []


class FixtureShikimori:
    """The OAuth-shaped client, answered from the fixture instead of shikimori.io."""

    def __init__(self, bundle):
        self.bundle = bundle
        self.client_id = ""
        self.client_secret = ""
        self.redirect_uri = ""

    @property
    def configured(self):
        return False

    async def user_rates(self, access_token, user_id):
        del access_token, user_id
        rows = []
        for rate in self.bundle["rates"]:
            rows.append({
                "id": rate["id"],
                "target_id": rate["target_id"],
                "target_type": "Anime",
                "status": rate["status"],
                "score": rate.get("score") or 0,
                "episodes": rate.get("episodes") or 0,
                "updated_at": rate.get("updated_at"),
                "target": {"id": rate["target_id"], "russian": rate.get("title") or ""},
            })
        return rows

    async def search_animes(self, query, limit=5):
        needle = " ".join(str(query or "").casefold().split())
        found = []
        for card in self.bundle["cards"].values():
            title = str(card.get("title") or "")
            if needle and needle in title.casefold():
                year = card.get("year")
                found.append({
                    "id": int(card["id"]) if str(card.get("id") or "").isdigit() else card.get("id"),
                    "russian": title, "name": title,
                    "aired_on": f"{year}-01-01" if year else None,
                })
            if len(found) >= max(1, int(limit)):
                break
        return found

    async def animes(self, anime_ids):
        found = {}
        for value in anime_ids or ():
            card = self.bundle["cards"].get(str(value))
            if card:
                found[card["id"]] = {"id": card["id"], "russian": card["title"], "name": card["title"],
                                     "kind": card["kind"], "status": card["status"]}
        return found

    async def posters(self, anime_ids):
        del anime_ids
        return {}

    async def anime(self, anime_id):
        card = self.bundle["cards"].get(str(anime_id))
        return {"id": card["id"], "russian": card["title"], "name": card["title"]} if card else {"id": anime_id}

    async def seasonal_animes(self, season):
        del season
        return []

    def _rate(self, rate_id):
        return next((row for row in self.bundle["rates"] if str(row.get("id")) == str(rate_id)), None)

    async def update_user_rate(self, access_token, rate_id, *, episodes=None, status=None, score=None):
        del access_token
        rate = self._rate(rate_id)
        if rate is None:
            raise ShikimoriError("Запись списка не найдена.")
        if episodes is not None:
            rate["episodes"] = max(0, int(episodes))
        if status is not None:
            rate["status"] = str(status)
        if score is not None:
            rate["score"] = int(score)
        return dict(rate)

    async def create_user_rate(self, access_token, user_id, target_id, *, status, episodes=0, score=0):
        del access_token, user_id
        new_id = str(max((int(row["id"]) for row in self.bundle["rates"] if str(row.get("id") or "").isdigit()), default=0) + 1)
        rate = {"id": new_id, "target_id": str(target_id), "status": str(status),
                "episodes": max(0, int(episodes)), "score": int(score or 0), "title": ""}
        card = self.bundle["cards"].get(str(target_id))
        if card:
            rate["title"] = card.get("title") or ""
        self.bundle["rates"].append(rate)
        return dict(rate)

    async def get_user_rate(self, access_token, rate_id):
        del access_token
        rate = self._rate(rate_id)
        if rate is None:
            raise ShikimoriError("Запись списка Shikimori не найдена.", "missing")
        return dict(rate)

    async def delete_user_rate(self, access_token, rate_id):
        del access_token
        self.bundle["rates"][:] = [row for row in self.bundle["rates"] if str(row.get("id")) != str(rate_id)]

    async def refresh(self, refresh_token):
        del refresh_token
        return {"access_token": _DEV_ACCESS, "refresh_token": _DEV_REFRESH, "expires_in": 86400}

    @staticmethod
    def expires_at(payload):
        return time.time() + max(1, int(payload.get("expires_in", 0) or 0))


class FixtureCatalog:
    """Shikimori catalog reads against the same fixture cards."""

    def __init__(self, bundle):
        self.cards = bundle["cards"]

    async def metadata(self, anime_ids, *, related=False):
        del related
        found = {}
        for value in anime_ids or ():
            card = self.cards.get(str(value))
            if card:
                found[card["id"]] = card
        return found

    async def candidates(self, genre_ids, searches=()):
        chosen = {}
        for genre in genre_ids or ():
            wanted = [part for part in str(genre).split(",") if part.isdigit()]
            if not wanted:
                continue
            for card in self.cards.values():
                have = {item["id"] for item in card.get("genres") or ()}
                if all(part in have for part in wanted):
                    chosen[card["id"]] = card
        for term in searches or ():
            needle = " ".join(str(term or "").casefold().split())
            if not needle:
                continue
            for card in self.cards.values():
                blob = f"{card.get('title') or ''} {card.get('description') or ''}".casefold()
                if needle in blob:
                    chosen[card["id"]] = card
        return list(chosen.values())

    async def similar(self, anime_ids, *, per_title=8, limit=32):
        del per_title
        found = []
        seen = set()
        for value in anime_ids or ():
            card = self.cards.get(str(value))
            for similar_id in () if card is None else card.get("similar") or ():
                match = self.cards.get(str(similar_id))
                if match and match["id"] not in seen:
                    seen.add(match["id"])
                    found.append(match)
                if len(found) >= limit:
                    return found
        return found


class FixtureLLM:
    """Free stand-in. A note of «пусто» abstains; «сломай» fails only OpenAI.

    Any other prompt returns the first candidate id copied from the candidate block.
    The real ChatCompletionsClient is untouched and is used when DEV_LLM is off.
    """

    def __init__(self, source):
        self.source = source
        self.prompts = []
        self.calls = 0

    def configured(self):
        return True

    async def complete(self, system, user, *, max_completion_tokens=None):
        del system, max_completion_tokens
        self.calls += 1
        self.prompts.append(user)
        if self.source == "openai" and "«сломай»" in user:
            raise LLMError("rate_limited", user_message("openai", "rate_limited"))
        if "«пусто»" in user:
            return json.dumps({"picks": []}, ensure_ascii=False)
        identifiers = _candidate_ids(user)[:1]
        picks = [{"id": identifier, "reason": "Подходит по настроению и вашей шкале, без спойлеров."}
                 for identifier in identifiers]
        return json.dumps({"picks": picks}, ensure_ascii=False)


def _candidate_ids(prompt):
    identifiers = []
    started = False
    for line in str(prompt or "").splitlines():
        if line.startswith("Кандидаты,"):
            started = True
            continue
        if not started:
            continue
        head = line.split("|", 1)[0].strip()
        if head.isdigit() and head not in identifiers:
            identifiers.append(head)
    return identifiers
