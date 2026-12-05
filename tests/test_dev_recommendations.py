import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from ani365_bot.config import Config, ConfigError
from ani365_bot.dev.runner import run_scenarios
from ani365_bot.recommendations.llm import ChatCompletionsClient
from ani365_bot.dev.fixtures import FixtureAnime365, FixtureLLM, FixtureShikimori, load_recommendations_fixture
from ani365_bot.store import Store
from ani365_bot.web import create_app


def _base(**extra):
    env = {
        "BOT_TOKEN": "123456:dev-only",
        "OWNER_ID": "42",
        "ANI365_TOKEN": "dev-local-token",
        "WEB_COOKIE_SECURE": "false",
    }
    env.update(extra)
    return env


class DevConfigTests(unittest.TestCase):
    def test_dev_switches_are_refused_on_a_production_shaped_config(self):
        with patch.dict(os.environ, _base(DEV_AUTH="1", WEB_COOKIE_SECURE="true"), clear=True):
            with self.assertRaises(ConfigError) as raised:
                Config.from_env()
        self.assertIn("WEB_COOKIE_SECURE", str(raised.exception))
        self.assertNotIn("dev-local-token", str(raised.exception))
        with patch.dict(os.environ, _base(DEV_FIXTURES="1", MINI_APP_URL="https://mini.example"), clear=True):
            with self.assertRaises(ConfigError) as raised:
                Config.from_env()
        self.assertIn("MINI_APP_URL", str(raised.exception))
        with patch.dict(os.environ, _base(DEV_LLM="mock", WEB_COOKIE_SECURE="true"), clear=True):
            with self.assertRaises(ConfigError):
                Config.from_env()
        with patch.dict(os.environ, _base(DEV_LLM="live"), clear=True):
            with self.assertRaises(ConfigError) as raised:
                Config.from_env()
        self.assertIn("DEV_LLM", str(raised.exception))

    def test_dev_switches_start_when_the_process_is_not_production_shaped(self):
        with patch.dict(os.environ, _base(DEV_AUTH="1", DEV_FIXTURES="1", DEV_LLM="mock"), clear=True):
            config = Config.from_env()
        self.assertTrue(config.dev_auth)
        self.assertTrue(config.dev_fixtures)
        self.assertEqual(config.dev_llm, "mock")
        self.assertFalse(config.web_cookie_secure)


class DevPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        env = _base(DEV_AUTH="1", DEV_FIXTURES="1", DEV_LLM="mock", DATA_DIR=self.temp.name,
                    MEDIA_DIR=self.temp.name)
        with patch.dict(os.environ, env, clear=True):
            self.config = Config.from_env()
        self.store = Store(Path(self.temp.name))

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_pipeline_covers_vibes_empty_reply_fallback_and_sequels(self):
        with self.assertLogs("ani365_bot.web", level="WARNING") as logs:
            app = create_app(self.config, self.store)
        warning = "\n".join(logs.output)
        self.assertIn("DEV_AUTH", warning)
        self.assertIn("DEV_FIXTURES", warning)
        self.assertIn("DEV_LLM=mock", warning)
        self.assertNotIn("dev-local-token", warning)
        self.assertNotIn("dev-access", warning)
        self.assertIsInstance(app.state.anime, FixtureAnime365)
        self.assertIsInstance(app.state.recommendations.clients["xai"], FixtureLLM)
        report = asyncio.run(run_scenarios(app))
        self.assertEqual(report["any"]["state"], "ready")
        self.assertTrue(report["any"]["titles"])
        self.assertEqual(report["cyberpunk"]["titles"], ["Дождь и неон"])
        self.assertIn("Романтика", report["romance_slice"]["mood"])
        self.assertIn("Повседневность", report["romance_slice"]["mood"])
        self.assertTrue(set(report["romance_slice"]["titles"]) <= {
            "После уроков", "Большая любовь", "Лето на даче", "Соседи по парте"})
        self.assertTrue(report["romance_slice"]["titles"])
        self.assertIn("После уроков", "\n".join(app.state.recommendations.clients["xai"].prompts))
        self.assertEqual(report["empty"]["titles"], [])
        self.assertIn("не выбрал", report["empty"]["notice"])
        self.assertEqual(report["xai_while_openai_failed"]["titles"], ["Новый корт"])
        self.assertEqual(report["openai_failed"]["state"], "failed")
        self.assertEqual(report["openai_failed"]["error_code"], "rate_limited")
        self.assertTrue(report["openai_kept_same_pick"])
        self.assertEqual(report["openai_failed"]["kept_title"], report["openai_ok"]["titles"][0])
        self.assertEqual(report["xai_while_openai_failed"]["state"], "ready")
        self.assertTrue(report["xai_while_openai_failed"]["titles"])
        self.assertEqual(report["continuations"], [{
            "title": "Неоновый город: продолжение",
            "after_title": "Неоновый город",
        }])
        self.assertNotIn("dev-access", json.dumps(report, ensure_ascii=False))
        with TestClient(app) as client:
            me = client.get("/api/me")
            self.assertEqual(me.status_code, 200)
            self.assertEqual(me.json()["user_id"], 42)
            body = client.get("/api/recommendations").json()
            history = client.get("/api/recommendations/history?source=xai").json()
        self.assertTrue(body["shikimori_connected"])
        self.assertEqual(body["sources"]["xai"]["pick"]["items"][0]["title"], "Новый корт")
        self.assertTrue(any(item.get("notice") == report["empty"]["notice"] for item in history["items"]))
        self.assertEqual(body["continuations"][0]["title"], "Неоновый город: продолжение")
        self.assertEqual(body["sources"]["openai"]["pick"]["items"][0]["title"],
                         report["openai_ok"]["titles"][0])
        self.assertEqual(body["sources"]["openai"]["job"]["state"], "failed")
        with TestClient(app) as client:
            library = client.get("/api/library")
        self.assertEqual(library.status_code, 200)
        self.assertIn("items", library.json())
        self.assertIsInstance(body["median_score"], int)
        self.assertGreaterEqual(body["median_score"], 1)

    def test_real_model_clients_stay_when_the_mock_is_off(self):
        env = _base(DEV_AUTH="1", DEV_FIXTURES="1", DATA_DIR=self.temp.name, MEDIA_DIR=self.temp.name)
        with patch.dict(os.environ, env, clear=True):
            config = Config.from_env()
        app = create_app(config, self.store)
        self.assertIsInstance(app.state.recommendations.clients["openai"], ChatCompletionsClient)
        self.assertIsInstance(app.state.recommendations.clients["xai"], ChatCompletionsClient)
        self.assertFalse(app.state.recommendations.clients["openai"].configured())
        self.assertIsInstance(app.state.anime, FixtureAnime365)

    def test_fixture_shikimori_list_edits_stay_in_memory(self):
        bundle = load_recommendations_fixture()
        client = FixtureShikimori(bundle)
        live = asyncio.run(client.get_user_rate("dev-access", "8"))
        self.assertEqual(live["status"], "watching")
        updated = asyncio.run(client.update_user_rate("dev-access", "8", status="completed", episodes=10, score=0))
        self.assertEqual(updated["status"], "completed")
        self.assertEqual(updated["episodes"], 10)
        created = asyncio.run(client.create_user_rate("dev-access", "9001", "101", status="planned"))
        self.assertEqual(created["target_id"], "101")
        asyncio.run(client.delete_user_rate("dev-access", created["id"]))
        self.assertIsNone(client._rate(created["id"]))
        self.assertNotIn("dev-access", json.dumps(bundle["rates"]))

    def test_missing_init_data_is_rejected_without_dev_auth(self):
        config = Config("123456:dev-only", 42, data_dir=Path(self.temp.name),
                        media_dir=Path(self.temp.name), web_cookie_secure=False,
                        anime_token="dev-local-token")
        store = Store(Path(self.temp.name) / "plain")
        try:
            app = create_app(config, store)
            with TestClient(app) as client:
                denied = client.get("/api/recommendations")
            self.assertEqual(denied.status_code, 401)
        finally:
            store.close()
