"""Small Shikimori OAuth client; all credential handling stays server-side."""
import asyncio
import time
from urllib.parse import urlencode

import httpx


class ShikimoriError(Exception):
    """Fixed safe diagnostic; never includes a response or OAuth code."""

    def __init__(self, message, code="unavailable"):
        super().__init__(message)
        self.code = code


class Shikimori:
    anime_batch_size = 50
    # Keep well below both published per-second and per-minute request limits.
    anime_batch_delay = 0.7
    user_rate_statuses = {"planned", "watching", "rewatching", "completed", "on_hold", "dropped"}

    def __init__(self, client_id, client_secret, redirect_uri, app_name="ani365-mini-app",
                 base_url="https://shikimori.io"):
        self.client_id, self.client_secret, self.redirect_uri = client_id, client_secret, redirect_uri
        self.app_name = app_name
        base = str(base_url or "https://shikimori.io").rstrip("/")
        self.web_base = base
        self.oauth_base = base + "/oauth"
        self.api_base = base + "/api"
        self.graphql_url = base + "/api/graphql"

    @property
    def configured(self):
        return bool(self.client_id and self.client_secret and self.redirect_uri)

    def authorize_url(self, state):
        return self.oauth_base + "/authorize?" + urlencode({
            "client_id": self.client_id, "redirect_uri": self.redirect_uri,
            "response_type": "code", "scope": "user_rates", "state": state,
        })

    async def exchange_code(self, code):
        return await self._token({"grant_type": "authorization_code", "code": code})

    async def refresh(self, refresh_token):
        return await self._token({"grant_type": "refresh_token", "refresh_token": refresh_token})

    async def _token(self, values):
        values.update({"client_id": self.client_id, "client_secret": self.client_secret,
                       "redirect_uri": self.redirect_uri})
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post(self.oauth_base + "/token", data=values,
                                             headers={"User-Agent": self.app_name, "Accept": "application/json"})
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError):
            raise ShikimoriError("Не удалось подключить Shikimori.") from None
        if not isinstance(payload, dict) or not payload.get("access_token") or not payload.get("refresh_token"):
            raise ShikimoriError("Shikimori вернул неполный OAuth-ответ.")
        return payload

    async def whoami(self, access_token):
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.get(self.api_base + "/users/whoami", headers={
                    "User-Agent": self.app_name, "Authorization": f"Bearer {access_token}",
                    "Accept": "application/json"})
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError):
            raise ShikimoriError("Не удалось получить профиль Shikimori.") from None
        if not isinstance(payload, dict) or payload.get("id") is None:
            raise ShikimoriError("Shikimori вернул неполный профиль.")
        return payload

    async def user_rates(self, access_token, user_id):
        """Read the v2 list endpoint; rate records contain IDs, not titles."""
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.get(self.api_base + "/v2/user_rates", params={
                    "user_id": user_id, "target_type": "Anime",
                }, headers={"User-Agent": self.app_name, "Authorization": f"Bearer {access_token}",
                            "Accept": "application/json"})
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError):
            raise ShikimoriError("Не удалось получить список Shikimori.") from None
        if not isinstance(payload, list):
            raise ShikimoriError("Shikimori вернул неизвестный формат списка.")
        return [row for row in payload if isinstance(row, dict)]

    async def search_animes(self, query, limit=5):
        """Public title search. Used only when a series has no MAL/Shikimori id."""
        text = " ".join(str(query or "").split())[:80]
        if not text:
            return []
        limit = max(1, min(8, int(limit)))
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.get(self.api_base + "/animes", params={
                    "search": text, "limit": limit,
                }, headers={"User-Agent": self.app_name, "Accept": "application/json"})
        except (httpx.HTTPError, TypeError, ValueError):
            raise ShikimoriError("Нет связи с Shikimori. Изменение не сохранено.") from None
        if response.status_code == 429:
            raise ShikimoriError("Shikimori ограничил частоту запросов. Подождите и повторите.", "rate_limited")
        if response.status_code >= 400:
            raise ShikimoriError("Не удалось найти тайтл на Shikimori.")
        try:
            payload = response.json()
        except ValueError:
            return []
        return [row for row in payload if isinstance(row, dict)] if isinstance(payload, list) else []

    async def animes(self, anime_ids):
        """Read public anime metadata in small, rate-limited ID batches.

        Shikimori's ``ids`` filter expects literal commas rather than encoded
        commas, so this URL is assembled only from validated integer IDs.
        """
        ids, seen = [], set()
        for value in anime_ids:
            try:
                value = int(value)
            except (TypeError, ValueError):
                continue
            if value > 0 and value not in seen:
                ids.append(value)
                seen.add(value)
        result = {}
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                for offset in range(0, len(ids), self.anime_batch_size):
                    batch = ids[offset:offset + self.anime_batch_size]
                    url = (self.api_base + "/animes?ids=" + ",".join(map(str, batch)) +
                           f"&limit={len(batch)}")
                    response = await client.get(url, headers={
                        "User-Agent": self.app_name, "Accept": "application/json"})
                    response.raise_for_status()
                    payload = response.json()
                    if not isinstance(payload, list):
                        raise ValueError
                    for row in payload:
                        if isinstance(row, dict) and row.get("id") is not None:
                            result[str(row["id"])] = row
                    if offset + self.anime_batch_size < len(ids):
                        await asyncio.sleep(self.anime_batch_delay)
        except (httpx.HTTPError, ValueError):
            raise ShikimoriError("Не удалось получить названия аниме Shikimori.") from None
        return result

    async def anime(self, anime_id):
        """Fetch one public anime record to obtain its stable MAL bridge."""
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.get(self.api_base + f"/animes/{int(anime_id)}", headers={
                    "User-Agent": self.app_name, "Accept": "application/json"})
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError, TypeError):
            raise ShikimoriError("Не удалось получить данные аниме Shikimori.") from None
        if not isinstance(payload, dict) or payload.get("id") is None:
            raise ShikimoriError("Shikimori вернул неполные данные аниме.")
        return payload

    async def seasonal_animes(self, season):
        """Discover current-season TV/ONA/OVA premieres in popularity order."""
        query = """query Seasonal($season: SeasonString!, $page: Int!) {
          animes(season: $season, page: $page, limit: 50, status: "ongoing",
                 kind: "tv,ona,ova", order: popularity, censored: true) {
            id malId russian score status airedOn { date } poster { previewUrl }
          }
        }"""
        result = []
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                for page in range(1, 21):
                    response = await client.post(self.graphql_url, json={
                        "query": query, "variables": {"season": season, "page": page}},
                        headers={"User-Agent": self.app_name, "Accept": "application/json"})
                    response.raise_for_status()
                    payload = response.json()
                    if payload.get("errors"):
                        raise ValueError
                    rows = payload["data"]["animes"]
                    if not isinstance(rows, list):
                        raise ValueError
                    # Verify premiere locally too: never admit long-running carryovers.
                    season_name, year = season.split("_")
                    start_month = {"winter": 1, "spring": 4, "summer": 7, "fall": 10}[season_name]
                    for row in rows:
                        date = str((row.get("airedOn") or {}).get("date") or "")
                        if (len(date) >= 7 and date[:4] == year
                                and start_month <= int(date[5:7]) < start_month + 3
                                and row.get("status") == "ongoing"):
                            result.append(row)
                    if len(rows) < 50:
                        return result
                    await asyncio.sleep(self.anime_batch_delay)
                raise ValueError
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise ShikimoriError("Не удалось обновить новинки сезона.") from None

    async def posters(self, anime_ids):
        """Read current public poster URLs from GraphQL in bounded batches.

        Shikimori v2 intentionally serves a ``missing_preview`` placeholder for
        some newer titles. GraphQL is their documented source for new posters.
        """
        ids, seen = [], set()
        for value in anime_ids:
            try:
                value = int(value)
            except (TypeError, ValueError):
                continue
            if value > 0 and value not in seen:
                ids.append(value)
                seen.add(value)
        query = "query PosterBatch($ids: String!) { animes(ids: $ids) { id name russian poster { previewUrl } } }"
        result = {}
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                for offset in range(0, len(ids), self.anime_batch_size):
                    batch = ids[offset:offset + self.anime_batch_size]
                    response = await client.post(self.graphql_url, json={
                        "query": query, "variables": {"ids": ",".join(map(str, batch))},
                    }, headers={"User-Agent": self.app_name, "Accept": "application/json"})
                    response.raise_for_status()
                    payload = response.json()
                    rows = payload.get("data", {}).get("animes") if isinstance(payload, dict) else None
                    if not isinstance(rows, list):
                        raise ValueError
                    for row in rows:
                        if isinstance(row, dict) and row.get("id") is not None:
                            result[str(row["id"])] = row
                    if offset + self.anime_batch_size < len(ids):
                        await asyncio.sleep(self.anime_batch_delay)
        except (httpx.HTTPError, ValueError, TypeError):
            raise ShikimoriError("Не удалось получить постеры аниме Shikimori.") from None
        return result

    async def update_user_rate(self, access_token, rate_id, *, episodes=None, status=None, score=None):
        """Update explicitly chosen user-rate fields without exposing tokens.

        ``score`` of 0 clears the rating. Shikimori stores an unrated title as zero.
        """
        values = {}
        if episodes is not None:
            values["episodes"] = max(0, int(episodes))
        if status is not None:
            status = str(status)
            if status not in self.user_rate_statuses:
                raise ShikimoriError("Некорректный статус Shikimori.", "invalid")
            values["status"] = status
        if score is not None:
            score = int(score)
            if score < 0 or score > 10:
                raise ShikimoriError("Некорректная оценка Shikimori.", "invalid")
            values["score"] = score
        if not values:
            return
        await self._user_rate("PATCH", f"/v2/user_rates/{int(rate_id)}", access_token, values,
                              "Не удалось обновить список Shikimori.")

    async def create_user_rate(self, access_token, user_id, target_id, *, status, episodes=0, score=0):
        """Create one anime list row for the linked Shikimori user."""
        status = str(status)
        if status not in self.user_rate_statuses:
            raise ShikimoriError("Некорректный статус Shikimori.", "invalid")
        payload = await self._user_rate(
            "POST", "/v2/user_rates", access_token, {
                "user_id": int(user_id), "target_id": int(target_id), "target_type": "Anime",
                "status": status, "episodes": max(0, int(episodes)), "score": max(0, min(10, int(score or 0))),
            }, "Не удалось добавить тайтл в список Shikimori.")
        rate = payload.get("user_rate") if isinstance(payload, dict) and isinstance(payload.get("user_rate"), dict) else payload
        if not isinstance(rate, dict) or rate.get("id") is None:
            raise ShikimoriError("Shikimori не вернул запись списка.")
        return rate

    async def get_user_rate(self, access_token, rate_id):
        """Read one list row. A 404 means it was removed on Shikimori."""
        payload = await self._user_rate("GET", f"/v2/user_rates/{int(rate_id)}", access_token, None,
                                        "Не удалось прочитать список Shikimori.")
        rate = payload.get("user_rate") if isinstance(payload, dict) and isinstance(payload.get("user_rate"), dict) else payload
        if not isinstance(rate, dict) or rate.get("id") is None:
            raise ShikimoriError("Shikimori не вернул запись списка.")
        return rate

    async def delete_user_rate(self, access_token, rate_id):
        """Remove one list row. The caller's local library is left untouched."""
        await self._user_rate("DELETE", f"/v2/user_rates/{int(rate_id)}", access_token, None,
                              "Не удалось убрать тайтл из списка Shikimori.")

    async def _user_rate(self, method, path, access_token, values, failure):
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.request(method, self.api_base + path,
                                                json=None if values is None else {"user_rate": values},
                                                headers={"User-Agent": self.app_name,
                                                         "Authorization": f"Bearer {access_token}",
                                                         "Accept": "application/json"})
        except (httpx.HTTPError, TypeError, ValueError):
            raise ShikimoriError("Нет связи с Shikimori. Изменение не сохранено.") from None
        if response.status_code == 401:
            raise ShikimoriError("Сессия Shikimori истекла. Подключите аккаунт снова.", "unauthorized")
        if response.status_code == 404 and method == "GET":
            raise ShikimoriError("Запись списка Shikimori не найдена.", "missing")
        if response.status_code == 429:
            raise ShikimoriError("Shikimori ограничил частоту запросов. Подождите и повторите.", "rate_limited")
        if response.status_code >= 400:
            raise ShikimoriError(failure)
        if response.status_code == 204 or not response.content:
            return {}
        try:
            payload = response.json()
        except ValueError:
            return {}
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def expires_at(payload):
        return time.time() + max(1, int(payload.get("expires_in", 0) or 0))
