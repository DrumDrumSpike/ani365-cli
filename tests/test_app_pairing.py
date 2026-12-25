import hashlib
import hmac
import json
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import AsyncMock

import httpx
from fastapi.testclient import TestClient

from ani365_bot.api import MediaSource
from ani365_bot.config import Config
from ani365_bot.store import SCHEMA_VERSION, Store
from ani365_bot.web import create_app


BOT_TOKEN = "123456:mini-app-test-token"


def init_data(user_id):
    values = {
        "auth_date": str(int(time.time())),
        "query_id": "test-query",
        "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
    }
    check = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


class AppPairingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name))
        self.config = Config(BOT_TOKEN, 42, data_dir=Path(self.temp.name),
                             media_dir=Path(self.temp.name) / "jobs", web_cookie_secure=False,
                             anime_token="server-anime365-token")
        self.anime = type("Anime", (), {})()
        self.anime.search = AsyncMock(return_value=[])
        self.anime.series_by_mal_id = AsyncMock(return_value=[])
        self.anime.episodes = AsyncMock(return_value=[{
            "id": 700, "episodeFull": "7", "episodeInt": 7, "episodeType": "tv",
        }])
        self.anime.translations = AsyncMock(return_value=[{"id": 800, "type": "subRu"}])
        self.anime.available_qualities = AsyncMock(return_value=[1080])
        self.anime.media_source = AsyncMock(return_value=MediaSource(
            ("https://cdn.example/video.mp4?signature=private",), None))
        self.app = create_app(self.config, self.store, self.anime)
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.store.close()
        self.temp.cleanup()

    def pair(self, user_id=42, name="iPhone"):
        code = self.store.issue_app_pairing_code(user_id)
        response = self.client.post("/api/app/pair", json={"code": code, "device_name": name})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertNotIn(code, response.text)
        return body

    def bearer(self, token):
        return {"Authorization": f"Bearer {token}"}

    def test_pairing_returns_a_token_once_and_maps_to_the_telegram_user(self):
        self.assertEqual(self.store.db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
        self.store.add_watchlist(42, 55, "Title")
        paired = self.pair()
        self.assertEqual(paired["user_id"], 42)
        self.assertGreaterEqual(len(paired["token"]), 43)
        stored = self.store.db.execute("SELECT token_hash FROM app_device_tokens").fetchone()[0]
        self.assertNotEqual(stored, paired["token"])
        self.assertEqual(stored, hashlib.sha256(paired["token"].encode()).hexdigest())
        me = self.client.get("/api/me", headers=self.bearer(paired["token"]))
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user_id"], 42)
        library = self.client.get("/api/library", headers=self.bearer(paired["token"]))
        self.assertEqual(library.status_code, 200)
        self.assertEqual(library.json()["items"][0]["series_id"], 55)
        self.assertNotIn("server-anime365-token", library.text)
        self.assertNotIn(paired["token"], library.text)

    def test_wrong_expired_and_used_codes_share_one_error(self):
        code = self.store.issue_app_pairing_code(42)
        first = self.client.post("/api/app/pair", json={"code": code})
        self.assertEqual(first.status_code, 200)
        used = self.client.post("/api/app/pair", json={"code": code})
        wrong = self.client.post("/api/app/pair", json={"code": "ZZZZZZZZ"})
        expired_code = self.store.issue_app_pairing_code(42)
        self.store.db.execute("UPDATE app_pairing_codes SET expires_at=0 WHERE used_at IS NULL")
        self.store.db.commit()
        expired = self.client.post("/api/app/pair", json={"code": expired_code})
        for response in (used, wrong, expired):
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json()["detail"], "Код недействителен.")

    def test_a_new_code_invalidates_the_previous_one(self):
        old = self.store.issue_app_pairing_code(42)
        new = self.store.issue_app_pairing_code(42)
        rejected = self.client.post("/api/app/pair", json={"code": old})
        accepted = self.client.post("/api/app/pair", json={"code": new})
        self.assertEqual(rejected.status_code, 401)
        self.assertEqual(rejected.json()["detail"], "Код недействителен.")
        self.assertEqual(accepted.status_code, 200)

    def test_pairing_guesses_are_limited_and_ignore_spoofed_forwarded_ips(self):
        last = None
        for index in range(11):
            last = self.client.post(
                "/api/app/pair",
                json={"code": "ZZZZZZZZ"},
                headers={"X-Forwarded-For": f"203.0.113.{index}", "X-Real-IP": f"198.51.100.{index}"},
            )
        self.assertEqual(last.status_code, 429)

    def test_revoke_sign_out_and_removed_user_cut_off_the_device(self):
        self.store.add_allowed_user(7, owner_id=42)
        paired = self.pair(7)
        token = paired["token"]
        self.assertEqual(self.client.get("/api/me", headers=self.bearer(token)).status_code, 200)
        signed_out = self.client.delete("/api/app/session", headers=self.bearer(token))
        self.assertEqual(signed_out.status_code, 204)
        self.assertEqual(self.client.get("/api/me", headers=self.bearer(token)).status_code, 401)

        again = self.pair(7, "iPad")
        self.assertTrue(self.store.revoke_app_device(7, again["device_id"]))
        self.assertEqual(self.client.get("/api/me", headers=self.bearer(again["token"])).status_code, 401)

        third = self.pair(7, "Phone")
        self.store.revoke_allowed_user(7, 42)
        denied = self.client.get("/api/me", headers=self.bearer(third["token"]))
        self.assertEqual(denied.status_code, 403)

    def test_a_device_token_cannot_read_another_users_title_or_file(self):
        self.store.add_watchlist(42, 55, "Owner title")
        self.store.add_allowed_user(7, owner_id=42)
        owner = self.pair(42)
        other = self.pair(7)
        hidden = self.client.get("/api/library/55", headers=self.bearer(other["token"]))
        self.assertEqual(hidden.status_code, 404)
        visible = self.client.get("/api/library/55", headers=self.bearer(owner["token"]))
        self.assertEqual(visible.status_code, 200)

        job_id = "d" * 16
        self.store.create_download_job(job_id, 42, 55, 700, "7", 800, 1080, "browser")
        self.store.claim_download_job(job_id)
        ready = Path(self.config.media_dir) / f"ready-{job_id}"
        ready.mkdir(parents=True)
        (ready / "episode.mkv").write_bytes(b"0123456789")
        self.store.finish_download_job(job_id, "ready", filename="episode.mkv",
                                       expires_at=time.time() + 3600)
        ticket = self.client.post(f"/api/downloads/{job_id}/ticket", headers=self.bearer(owner["token"]))
        self.assertEqual(ticket.status_code, 200)
        stolen = self.client.get(ticket.json()["url"], headers=self.bearer(other["token"]))
        self.assertEqual(stolen.status_code, 404)

    def test_mini_app_auth_still_requires_init_data_or_the_session_cookie(self):
        missing = self.client.get("/api/me")
        self.assertEqual(missing.status_code, 401)
        ok = self.client.get("/api/me", headers={"X-Telegram-Init-Data": init_data(42)})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["user_id"], 42)
        cookie = self.client.get("/api/library")
        self.assertEqual(cookie.status_code, 200)

    def test_bearer_playback_and_range_download_resume(self):
        self.store.add_watchlist(42, 55, "Title")
        paired = self.pair()
        headers = self.bearer(paired["token"])
        played = self.client.post("/api/play", headers=headers, json={
            "series_id": 55, "episode_id": 700, "translation_id": 800, "quality": 1080,
        })
        self.assertEqual(played.status_code, 200)
        self.assertTrue(played.json()["media_url"].startswith("https://cdn.example/"))
        self.assertTrue(played.json()["proxy_url"].startswith("/api/stream/"))
        self.assertNotIn(paired["token"], played.text)

        seen = []

        def upstream(request):
            seen.append(request.headers.get("range"))
            return httpx.Response(206, headers={
                "content-type": "video/mp4", "content-length": "3",
                "content-range": "bytes 2-4/10", "accept-ranges": "bytes",
            }, content=b"234")

        app = create_app(self.config, self.store, self.anime, proxy_transport=httpx.MockTransport(upstream))
        client = TestClient(app)
        try:
            ticket = app.state.tickets.create(42, "https://cdn.example/video.mp4")
            streamed = client.get(f"/api/stream/{ticket}", headers={**headers, "Range": "bytes=2-4"})
        finally:
            client.close()
        self.assertEqual(streamed.status_code, 206)
        self.assertEqual(streamed.content, b"234")
        self.assertEqual(seen, ["bytes=2-4"])

        job_id = "e" * 16
        self.store.create_download_job(job_id, 42, 55, 700, "7", 800, 1080, "browser")
        self.store.claim_download_job(job_id)
        ready = Path(self.config.media_dir) / f"ready-{job_id}"
        ready.mkdir(parents=True, exist_ok=True)
        (ready / "episode.mkv").write_bytes(b"0123456789")
        self.store.finish_download_job(job_id, "ready", filename="episode.mkv",
                                       expires_at=time.time() + 3600)
        ticket = self.client.post(f"/api/downloads/{job_id}/ticket", headers=headers)
        self.assertEqual(ticket.status_code, 200)
        partial = self.client.get(ticket.json()["url"], headers={**headers, "Range": "bytes=4-"})
        self.assertEqual(partial.status_code, 206)
        self.assertEqual(partial.content, b"456789")
        self.assertEqual(partial.headers.get("content-range"), "bytes 4-9/10")
        bare = self.client.get(ticket.json()["url"], headers={"Range": "bytes=4-"})
        self.assertEqual(bare.status_code, 401)


if __name__ == "__main__":
    unittest.main()
