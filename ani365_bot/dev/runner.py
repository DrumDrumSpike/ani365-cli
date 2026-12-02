"""Run the recommendation pipeline against the local fixtures.

Usage, from a shell whose environment is already allowed to start dev mode
(WEB_COOKIE_SECURE=false and MINI_APP_URL empty):

    DEV_AUTH=1 DEV_FIXTURES=1 DEV_LLM=mock WEB_COOKIE_SECURE=false \\
    BOT_TOKEN='123456:dev-only' OWNER_ID=1 ANI365_TOKEN=dev-local \\
    DATA_DIR=./data-dev MEDIA_DIR=./data-dev \\
    python3 -m ani365_bot.dev.runner

The same flags start the Mini App without Telegram:

    python3 -m uvicorn ani365_bot.web:create_app --factory --host 127.0.0.1 --port 8000

Then open http://127.0.0.1:8000 . Leave DEV_LLM unset to call the real models
with OPENAI_API_KEY and XAI_API_KEY. DEV_AUTH, DEV_FIXTURES and DEV_LLM=mock
refuse to start while WEB_COOKIE_SECURE is true or MINI_APP_URL is set.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
from pathlib import Path

from ..config import Config
from ..store import Store
from ..web import create_app


async def run_scenarios(app):
    """Exercise vibes, an empty model reply, a one-sided failure, and sequels."""
    service = app.state.recommendations
    store = app.state.store
    user_id = app.state.config.owner_id
    report = {}

    async def once(source, mood):
        job, _created = service.request(user_id, source, mood)
        await service.execute(job["id"])
        return store.recommendation_job(job["id"]), store.latest_recommendation_pick(user_id, source)

    # Empty runs first so the model abstains before those ids are used up.
    # Cyberpunk runs before the open "any" pick, which also likes sci-fi.
    moods = {
        "empty": {"chips": ["romance", "slice"], "note": "пусто"},
        "cyberpunk": {"chips": ["cyberpunk"]},
        "romance_slice": {"chips": ["romance", "slice"]},
        "any": {"chips": ["any"]},
    }
    for name, mood in moods.items():
        job, pick = await once("xai", mood)
        report[name] = _public(job, pick)
    fresh, fresh_pick = await once("openai", {"chips": ["romance", "slice"]})
    report["openai_ok"] = _public(fresh, fresh_pick)
    failed, failed_pick = await once("openai", {"chips": ["romance", "slice"], "note": "сломай"})
    other, other_pick = await once("xai", {"chips": ["sports"], "note": "сломай"})
    report["openai_failed"] = {
        "state": failed["state"],
        "error_code": failed["error_code"],
        "kept_title": (failed_pick["items"][0]["title"] if failed_pick and failed_pick["items"] else ""),
        "kept_id": failed_pick["id"] if failed_pick else None,
    }
    report["xai_while_openai_failed"] = _public(other, other_pick)
    report["continuations"] = [
        {"title": item["title"], "after_title": item["after_title"]}
        for item in store.recommendation_continuations(user_id)
    ]
    report["openai_kept_same_pick"] = report["openai_failed"]["kept_id"] == report["openai_ok"]["pick_id"]
    return report


def _public(job, pick):
    items = [] if not pick else pick["items"]
    return {
        "state": job["state"] if job else "",
        "error_code": (job or {}).get("error_code") or "",
        "mood": (pick or {}).get("mood_label") or "",
        "notice": (pick or {}).get("notice") or "",
        "titles": [item["title"] for item in items],
        "pick_id": None if not pick else pick["id"],
    }


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    os.environ.setdefault("WEB_COOKIE_SECURE", "false")
    os.environ.setdefault("DEV_AUTH", "1")
    os.environ.setdefault("DEV_FIXTURES", "1")
    os.environ.setdefault("DEV_LLM", "mock")
    os.environ.setdefault("BOT_TOKEN", "123456:dev-only")
    os.environ.setdefault("OWNER_ID", "1")
    os.environ.setdefault("ANI365_TOKEN", "dev-local")
    if not os.environ.get("DATA_DIR"):
        os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="ani365-dev-")
    if not os.environ.get("MEDIA_DIR"):
        os.environ["MEDIA_DIR"] = os.environ["DATA_DIR"]
    config = Config.from_env()
    store = Store(Path(config.data_dir))
    try:
        app = create_app(config, store)
        report = asyncio.run(run_scenarios(app))
    finally:
        store.close()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
