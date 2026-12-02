"""Background recommendation jobs. One source cannot block or erase the other."""
from __future__ import annotations

import asyncio
import json
import logging
import time

from .candidates import select_candidates, user_franchises
from .catalog import CatalogError
from .continuations import find_continuations
from .llm import (
    RETRY_MAX_COMPLETION_TOKENS, Completion, LLMError, as_completion, is_truncated, user_message,
)
from .mood import apply_mood, genre_ids_for, genre_queries_for, mood_searches, normalize_mood
from .parser import ParseError, parse_picks
from .prompt import SYSTEM_PROMPT, build_user_prompt
from .resolve import resolve_candidates
from .taste import seed_title_ids, source_genre_ids, taste_profile


LOG = logging.getLogger(__name__)
SOURCES = ("openai", "xai")
SOURCE_LABELS = {"openai": "ChatGPT", "xai": "Grok"}
TASTE_METADATA_LIMIT = 1500
METADATA_TTL_SECONDS = 14 * 24 * 60 * 60
CONTINUATION_SOURCE_LIMIT = 80
RESOLVE_POOL_LIMIT = 80
CONTINUATION_STALE_SECONDS = 12 * 60 * 60
WATCHED_STATUSES = frozenset({"completed", "watching", "rewatching"})


class RecommendationRequestError(Exception):
    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


class _PickAttemptError(Exception):
    """One model reply that cannot be stored. The service retries it once."""

    def __init__(self, reason, completion, invalid_ids=()):
        super().__init__(reason)
        self.reason = reason
        self.completion = completion
        self.invalid_ids = tuple(invalid_ids)


def empty_notice(source, mood, *, reason, candidates):
    """Russian explanation for a finished job that stored no titles."""
    mood_label = str((mood or {}).get("label") or "Любое")
    if reason == "catalog_empty":
        return (f"Под «{mood_label}» каталог не вернул кандидатов. "
                "Попробуйте ещё раз чуть позже или смените настроение.")
    if reason == "no_sources":
        return ("Пока не из чего собрать подборку: в списке нет оценённых жанров. "
                "Выберите настроение или оцените несколько тайтлов.")
    if reason == "filtered_out":
        return (f"Под «{mood_label}» не осталось новых тайтлов. "
                "Подходящие уже в списке Shikimori, в библиотеке или в прошлых подборках.")
    label = SOURCE_LABELS.get(source) or "Модель"
    count = max(0, int(candidates or 0))
    text = f"{label} не выбрал ни одного тайтла среди {count} кандидатов под «{mood_label}»."
    chips = [chip for chip in (mood or {}).get("chips") or () if chip != "any"]
    if len(chips) > 1:
        text += (" В каталоге эти настроения часто не стоят на одном тайтле — "
                 "оставьте одно или добавьте короткое уточнение.")
    else:
        text += " Можно сменить настроение или коротко уточнить, что хочется."
    return text


class RecommendationService:
    def __init__(self, store, anime, catalog, clients, *, daily_limit=5, candidate_limit=36,
                 anime_url="https://smotret-anime.app/api", refresh_rates=None, now=None):
        self.store = store
        self.anime = anime
        self.catalog = catalog
        self.clients = clients
        self.daily_limit = max(1, int(daily_limit))
        self.candidate_limit = max(1, min(40, int(candidate_limit)))
        self.anime_url = anime_url
        self.refresh_rates = refresh_rates
        self._now = now or time.time

    def request(self, user_id, source, mood=None):
        """Queue one job, or return the job already queued for this source and mood."""
        self._source(source)
        mood = normalize_mood(mood)
        if not self.store.external_account_status(user_id, "shikimori")["connected"]:
            raise RecommendationRequestError("Сначала подключите Shikimori.", 409)
        self.store.save_recommendation_mood(user_id, mood["chips"], mood["note"], now=self._now())
        active = self.store.active_recommendation_job(user_id, source, mood["key"])
        if active:
            return active, False
        used = self.store.recommendation_api_calls_since(user_id, source, self._now() - 24 * 60 * 60)
        if used >= self.daily_limit:
            raise RecommendationRequestError(user_message(source, "daily_limit"), 429)
        return self.store.enqueue_recommendation_job(user_id, source, now=self._now(), mood=mood)

    def recover(self):
        """Resume jobs that never called an API. Fail the rest without a second call."""
        resumed = []
        for job in self.store.unfinished_recommendation_jobs():
            if job["api_called"]:
                self.store.fail_recommendation_job(
                    job["id"], "interrupted", user_message(job["source"], "interrupted"), now=self._now())
            else:
                if job["state"] == "running":
                    self.store.requeue_recommendation_job(job["id"])
                resumed.append(job["id"])
        return resumed

    def continuations_stale(self, user_id):
        updated = self.store.recommendation_continuations_updated_at(user_id)
        return updated is None or self._now() - updated >= CONTINUATION_STALE_SECONDS

    async def execute(self, job_id):
        job = self.store.recommendation_job(job_id)
        if not job or job["state"] not in {"queued", "running"}:
            return
        if job["api_called"]:
            self.store.fail_recommendation_job(
                job_id, "interrupted", user_message(job["source"], "interrupted"), now=self._now())
            return
        if not self.store.mark_recommendation_job_running(job_id, now=self._now()):
            return
        source, user_id = job["source"], job["user_id"]
        try:
            client = self.clients[source]
            if not client.configured():
                self.store.fail_recommendation_job(
                    job_id, "missing_key", user_message(source, "missing_key"), now=self._now())
                return
            await self._refresh_rates(user_id)
            if not self.store.external_account_status(user_id, "shikimori")["connected"]:
                self.store.fail_recommendation_job(
                    job_id, "not_connected", "Сначала подключите Shikimori.", now=self._now())
                return
            rates = self.store.external_user_rates(user_id, "shikimori", limit=5000)
            profile, metadata = await self._profile(rates)
            try:
                await self._save_continuations(user_id, rates, metadata, load_related=True)
            except (CatalogError, OSError):
                LOG.info("Continuation refresh skipped (user=%s)", user_id)
            mood = self._job_mood(job)
            candidates, funnel = await self._candidates(user_id, rates, metadata, profile, mood)
            if not candidates:
                reason = funnel.get("empty") or "filtered_out"
                notice = empty_notice(source, mood, reason=reason, candidates=0)
                self._log_no_picks(user_id, source, reason=reason, candidates=0, prompt="",
                                   funnel=funnel, completion=Completion(""))
                self.store.complete_recommendation_job(
                    job_id, user_id, source, [], now=self._now(), notice=notice)
                return
            prompt = build_user_prompt(
                profile, self.store.recent_recommendation_feedback(user_id, limit=5),
                sorted((value for value in self.store.recommended_shikimori_ids(user_id)
                        if str(value).isdigit()), key=int), candidates, mood)
            approx_tokens = max(1, (len(SYSTEM_PROMPT) + len(prompt)) // 4)
            LOG.debug("Recommendation prompt size user=%s source=%s chars=%s approx_tokens=%s candidates=%s",
                      user_id, source, len(prompt), approx_tokens, len(candidates))
            try:
                picks, completion = await self._request_picks(
                    job_id, client, prompt, [item["id"] for item in candidates],
                    user_id=user_id, source=source, funnel=funnel)
            except _PickAttemptError as exc:
                self._fail_unusable(job_id, user_id, source, exc, prompt, candidates, funnel)
                return
            if not picks:
                notice = empty_notice(source, mood, reason="model_abstain", candidates=len(candidates))
                self._log_no_picks(user_id, source, reason="model_abstain", candidates=len(candidates),
                                   prompt=prompt, funnel=funnel, completion=completion)
                self.store.complete_recommendation_job(
                    job_id, user_id, source, [], now=self._now(), notice=notice)
                return
            ready, dropped = self._ready_picks(picks, {item["id"]: item for item in candidates})
            if dropped:
                LOG.info("Recommendation dropped pick ids user=%s source=%s dropped_ids=%s",
                         user_id, source, ",".join(dropped))
            if picks and not ready:
                self._log_no_picks(user_id, source, reason="stored_dropped", candidates=len(candidates),
                                   prompt=prompt, funnel=funnel, completion=completion, invalid_ids=dropped)
                self.store.fail_recommendation_job(
                    job_id, "invalid_response", user_message(source, "invalid_response"), now=self._now())
                return
            self.store.complete_recommendation_job(job_id, user_id, source, ready, now=self._now())
        except asyncio.CancelledError:
            raise
        except ParseError as exc:
            LOG.info("Recommendation job failed user=%s source=%s code=invalid_response invalid_ids=%s",
                     user_id, source, ",".join(exc.invalid_ids))
            self.store.fail_recommendation_job(
                job_id, "invalid_response", user_message(source, "invalid_response"), now=self._now())
        except LLMError as exc:
            LOG.info("Recommendation job failed user=%s source=%s code=%s finish_reason=%s",
                     user_id, source, exc.code, exc.finish_reason or "")
            self.store.fail_recommendation_job(job_id, exc.code, str(exc), now=self._now())
        except CatalogError:
            self.store.fail_recommendation_job(
                job_id, "shikimori_unavailable",
                "Shikimori временно недоступен. Прошлая подборка сохранена.", now=self._now())
        except Exception:
            LOG.exception("Recommendation job failed (user=%s source=%s)", user_id, source)
            called = bool((self.store.recommendation_job(job_id) or {}).get("api_called"))
            if called:
                code, message = "unavailable", user_message(source, "unavailable") + " Прошлая подборка сохранена."
            else:
                code, message = "profile", "Не удалось подготовить профиль. Прошлая подборка сохранена."
            self.store.fail_recommendation_job(job_id, code, message, now=self._now())

    async def refresh_continuations(self, user_id):
        if not self.store.external_account_status(user_id, "shikimori")["connected"]:
            return
        rates = self.store.external_user_rates(user_id, "shikimori", limit=5000)
        watched = [rate["external_anime_id"] for rate in rates if rate["status"] in WATCHED_STATUSES]
        metadata = {}
        if watched:
            metadata = await self.catalog.metadata(watched[:CONTINUATION_SOURCE_LIMIT], related=True)
        await self._save_continuations(user_id, rates, metadata, load_related=False)

    async def _refresh_rates(self, user_id):
        if self.refresh_rates is None:
            return
        try:
            await self.refresh_rates(user_id)
        except Exception:
            LOG.info("Recommendation rate refresh skipped (user=%s)", user_id)

    async def _cached_metadata(self, identifiers, *, related):
        identifiers = [str(value) for value in identifiers if str(value).strip()]
        cached = self.store.cached_shikimori_anime(
            identifiers, now=self._now(), max_age=METADATA_TTL_SECONDS, require_related=related)
        missing = [value for value in identifiers if value not in cached]
        fresh = {}
        if missing:
            fresh = await self.catalog.metadata(missing, related=related)
            if fresh:
                self.store.save_shikimori_anime(fresh.values(), now=self._now())
        return {**cached, **fresh}

    async def _profile(self, rates):
        identifiers = [rate["external_anime_id"] for rate in rates if rate["status"] in
                       {"completed", "watching", "rewatching", "on_hold", "dropped", "planned"}]
        metadata = await self._cached_metadata(identifiers[:TASTE_METADATA_LIMIT], related=False) if identifiers else {}
        return taste_profile(rates, metadata), metadata

    def _job_mood(self, job):
        raw = (job or {}).get("mood_json")
        if raw:
            try:
                parsed = json.loads(raw)
            except (TypeError, ValueError, json.JSONDecodeError):
                parsed = None
            if isinstance(parsed, dict):
                return normalize_mood(parsed)
        return normalize_mood(None)

    async def _candidates(self, user_id, rates, metadata, profile, mood=None):
        mood = mood if isinstance(mood, dict) else normalize_mood(None)
        funnel = {"catalog": 0, "mood": 0, "narrowed": 0, "resolved": 0, "final": 0, "empty": ""}
        match_ids = genre_ids_for(mood)
        if match_ids:
            genres = list(genre_queries_for(mood))
            seeds = seed_title_ids(profile, match_ids)
        else:
            genres = source_genre_ids(profile.get("genre_weights") or {}, limit=4)
            seeds = seed_title_ids(profile)
        searches = mood_searches(mood) if not mood.get("open") else []
        if not genres and not searches and not seeds:
            funnel["empty"] = "no_sources"
            return [], funnel
        excluded = {str(rate.get("external_anime_id") or "").strip() for rate in rates
                    if isinstance(rate, dict)}
        excluded.discard("")
        franchises = user_franchises(rates, metadata)
        recommended = self.store.recommended_shikimori_ids(user_id)
        library = set((self.store.recommendation_profile(user_id) or {}).get("excluded_anime365_series_ids") or ())
        raw = []
        if genres or searches:
            raw = list(await self.catalog.candidates(genres, searches=searches))
        if seeds and hasattr(self.catalog, "similar"):
            try:
                raw = list(raw) + list(await self.catalog.similar(seeds))
            except CatalogError:
                LOG.info("Similar lookup skipped (user=%s)", user_id)
        funnel["catalog"] = sum(1 for row in raw if isinstance(row, dict))
        matched = apply_mood(raw, mood)
        funnel["mood"] = len(matched)
        narrowed = select_candidates(
            matched, excluded_shikimori_ids=excluded, excluded_series_ids=library,
            excluded_franchises=franchises, already_recommended_ids=recommended,
            limit=RESOLVE_POOL_LIMIT, require_resolved=False)
        funnel["narrowed"] = len(narrowed)
        resolved = await resolve_candidates(self.anime, narrowed, anime_url=self.anime_url, store=self.store)
        funnel["resolved"] = len(resolved)
        final = select_candidates(
            resolved, excluded_shikimori_ids=excluded, excluded_series_ids=library,
            excluded_franchises=franchises, already_recommended_ids=recommended,
            limit=self.candidate_limit, require_resolved=True)
        funnel["final"] = len(final)
        if not final:
            funnel["empty"] = "catalog_empty" if funnel["catalog"] == 0 else "filtered_out"
        return final, funnel

    async def _save_continuations(self, user_id, rates, metadata, *, load_related):
        if load_related:
            watched = [rate["external_anime_id"] for rate in rates if rate["status"] in WATCHED_STATUSES]
            if watched:
                metadata = {**metadata, **await self._cached_metadata(
                watched[:CONTINUATION_SOURCE_LIMIT], related=True)}
        found = find_continuations(rates, metadata)
        extra = [item["shikimori_anime_id"] for item in found]
        if extra:
            metadata = {**metadata, **await self._cached_metadata(extra, related=True)}
            found = find_continuations(rates, metadata)
        resolved = await resolve_candidates(self.anime, [
            {"id": item["shikimori_anime_id"], "mal_id": item.get("mal_id"), "title": item["title"],
             "year": item.get("year"), "kind": item.get("kind")}
            for item in found
        ], anime_url=self.anime_url, store=self.store)
        by_id = {item["id"]: item for item in resolved}
        items = []
        for item in found:
            match = by_id.get(item["shikimori_anime_id"])
            if match:
                item = {**item, "anime365_series_id": match["anime365_series_id"],
                        "poster_url": match.get("poster_url"),
                        "title": match.get("title") or item["title"],
                        "year": match.get("year") or item.get("year")}
            items.append(item)
        self.store.replace_recommendation_continuations(user_id, items, now=self._now())

    async def _complete(self, job_id, client, prompt, *, retry=False, source):
        if retry:
            if not self.store.mark_recommendation_retry(job_id):
                raise ParseError("retry already used")
        elif not self.store.mark_recommendation_api_called(job_id):
            raise LLMError("interrupted", user_message(source, "interrupted"))
        limit = RETRY_MAX_COMPLETION_TOKENS if retry else None
        return await client.complete(SYSTEM_PROMPT, prompt, max_completion_tokens=limit)

    async def _ask(self, job_id, client, prompt, candidate_ids, *, retry, source):
        completion = as_completion(await self._complete(job_id, client, prompt, retry=retry, source=source))
        if completion.refusal:
            raise LLMError("refusal", user_message(source, "refusal"),
                           finish_reason=completion.finish_reason)
        if not completion.content.strip():
            code = "truncated" if is_truncated(completion.finish_reason) else "invalid_response"
            raise LLMError(code, user_message(source, code), finish_reason=completion.finish_reason)
        try:
            picks = parse_picks(completion.content, candidate_ids)
        except ParseError as exc:
            raise _PickAttemptError("invalid", completion, exc.invalid_ids) from exc
        if not picks and is_truncated(completion.finish_reason):
            raise _PickAttemptError("truncated", completion)
        return picks, completion

    async def _request_picks(self, job_id, client, prompt, candidate_ids, *, user_id, source, funnel):
        """Call the model once, and once more after a bad or truncated reply."""
        for retry in (False, True):
            try:
                return await self._ask(job_id, client, prompt, candidate_ids, retry=retry, source=source)
            except LLMError as exc:
                if exc.code != "truncated" or retry:
                    raise
                self._log_no_picks(user_id, source, reason="truncated",
                                   candidates=len(candidate_ids), prompt=prompt, funnel=funnel,
                                   completion=Completion("", finish_reason=exc.finish_reason))
            except _PickAttemptError as exc:
                if retry:
                    raise
                self._log_no_picks(user_id, source, reason=exc.reason,
                                   candidates=len(candidate_ids), prompt=prompt, funnel=funnel,
                                   completion=exc.completion, invalid_ids=exc.invalid_ids)
        raise ParseError("retry already used")

    def _fail_unusable(self, job_id, user_id, source, exc, prompt, candidates, funnel):
        code = "truncated" if exc.reason == "truncated" else "invalid_response"
        self._log_no_picks(user_id, source, reason=exc.reason, candidates=len(candidates),
                           prompt=prompt, funnel=funnel, completion=exc.completion,
                           invalid_ids=exc.invalid_ids)
        self.store.fail_recommendation_job(job_id, code, user_message(source, code), now=self._now())

    @staticmethod
    def _ready_picks(picks, by_id):
        ready, dropped = [], []
        for pick in picks:
            item = by_id.get(pick["id"])
            title = str((item or {}).get("title") or "").strip()
            if not item or not title or not item.get("anime365_series_id"):
                dropped.append(pick["id"])
                continue
            ready.append({**item, "reason": pick["reason"]})
        return ready, dropped

    def _log_no_picks(self, user_id, source, *, reason, candidates, prompt, funnel, completion,
                      invalid_ids=()):
        """Info line for a zero-pick outcome. Never includes the prompt or the reply text."""
        prompt_chars = len(prompt or "")
        LOG.info(
            "Recommendation returned no picks user=%s source=%s reason=%s candidates=%s "
            "prompt_chars=%s approx_tokens=%s finish_reason=%s refusal=%s "
            "completion_tokens=%s reasoning_tokens=%s invalid_ids=%s "
            "catalog=%s after_mood=%s narrowed=%s resolved=%s",
            user_id, source, reason, candidates, prompt_chars, prompt_chars // 4,
            completion.finish_reason or "", bool(completion.refusal),
            "" if completion.completion_tokens is None else completion.completion_tokens,
            "" if completion.reasoning_tokens is None else completion.reasoning_tokens,
            ",".join(str(value) for value in invalid_ids if str(value).isdigit()),
            funnel.get("catalog", 0), funnel.get("mood", 0), funnel.get("narrowed", 0),
            funnel.get("resolved", 0))

    @staticmethod
    def _source(source):
        if source not in SOURCES:
            raise RecommendationRequestError("Неизвестный источник рекомендаций.", 422)
        return source
