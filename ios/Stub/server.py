#!/usr/bin/env python3
"""Local stub of the ani365 Mini App API for the iOS simulator.

Made-up titles, a generated MKV with ASS subtitles, and a printed pairing code.
Does not talk to production and does not use real accounts.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


ROOT = Path(__file__).resolve().parent
MEDIA = ROOT / "media"
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
TICKET_TTL = 300


class State:
    def __init__(self, code: str | None, prepare_delay: float):
        self.lock = threading.Lock()
        self.code = code or "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        self.tokens: dict[str, int] = {}
        self.revoked: set[str] = set()
        self.forbidden = False
        self.prepare_delay = prepare_delay
        self.jobs: dict[str, dict] = {}
        self.tickets: dict[str, dict] = {}
        self.playback = {
            "episode_id": 700,
            "position_seconds": 0,
            "duration_seconds": 24,
            "updated_at": time.time(),
            "translation_id": 800,
            "quality": 720,
            "preference_kind": "sub",
            "preference_language": "ru",
            "preference_studio": "Тестовая студия",
            "preference_quality": 720,
        }
        self.watched = False

    def user_for(self, header: str | None) -> int | None:
        if not header or not header.lower().startswith("bearer "):
            return None
        token = header[7:].strip()
        if token in self.revoked:
            return None
        return self.tokens.get(token)


STATE: State


def library_item():
    return {
        "series_id": 55,
        "title": "Тестовое аниме",
        "year": 2024,
        "series_type": "tv",
        "poster_url": "/poster.png",
        "last_watched_episode_id": 700 if STATE.watched else None,
        "last_watched_episode_number": "1" if STATE.watched else None,
        "last_available_episode_id": 701,
        "last_available_episode_number": "2",
        "unseen_release": True,
        "playback": dict(STATE.playback),
    }


def episodes():
    return [
        {"id": 700, "number": "1", "title": "Начало", "type": "tv", "extra": False, "watched": STATE.watched},
        {"id": 701, "number": "2", "title": "Продолжение", "type": "tv", "extra": False, "watched": False},
    ]


class Handler(BaseHTTPRequestHandler):
    server_version = "ani365-ios-stub/1"

    def log_message(self, format, *args):
        # Never print Authorization or pairing tokens.
        message = format % args
        if "Bearer" in message or "token" in message.lower():
            return
        super().log_message("%s", message.split("?")[0])

    def do_GET(self):
        self.route()

    def do_POST(self):
        self.route()

    def do_DELETE(self):
        self.route()

    def route(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/health":
            return self.json(200, {"ok": True})
        if path == "/poster.png":
            return self.file(MEDIA / "poster.png", "image/png", auth=False)
        if path == "/cdn/episode.mkv":
            return self.file(MEDIA / "episode.mkv", "video/x-matroska", auth=False)
        if path == "/api/app/pair" and self.command == "POST":
            return self.pair()
        user = STATE.user_for(self.headers.get("Authorization"))
        if path.startswith("/api/"):
            if user is None:
                return self.json(401, {"detail": "Нужна авторизация."})
            if STATE.forbidden:
                return self.json(403, {"detail": "Mini App access is not allowed."})
        if path == "/api/app/session" and self.command == "DELETE":
            token = (self.headers.get("Authorization") or "")[7:].strip()
            STATE.revoked.add(token)
            STATE.tokens.pop(token, None)
            self.send_response(204)
            self.end_headers()
            return
        if path == "/api/me":
            return self.json(200, {"user_id": 42, "anime365_connected": True, "shikimori_url": None})
        if path == "/api/library":
            item = library_item()
            return self.json(200, {
                "items": [item],
                "continue": [item],
                "new_episodes": [item],
                "groups": {"watching": [item]},
                "hentai_items": [],
                "shikimori_connected": False,
                "unlinked": [],
            })
        if path == "/api/library/55":
            item = library_item()
            return self.json(200, {
                "item": item,
                "playback": dict(STATE.playback),
                "episodes": episodes(),
                "list": {"connected": False, "linked": False},
                "next_episode_id": 700 if not STATE.watched else 701,
                "story_count": 2,
            })
        if path.startswith("/api/library/55/episodes/") and path.endswith("/continuation"):
            return self.json(200, {
                "matched": True,
                "translation_id": 800,
                "quality": 720,
                "saved_quality": 720,
                "kind": "sub",
                "studio": "Тестовая студия",
                "label": "Тестовая студия",
                "stepped_down": False,
                "reason": "",
            })
        if path.startswith("/api/episodes/") and path.endswith("/translations"):
            return self.json(200, {"groups": [{
                "kind": "sub", "language": "ru", "label": "Субтитры · Русский",
                "items": [{"id": 800, "title": "Тестовая студия", "type": "subRu",
                           "authorsSummary": "Тестовая студия"}],
            }, {
                "kind": "voice", "language": "ru", "label": "Озвучка · Русский",
                "items": [{"id": 801, "title": "Другая студия", "type": "voiceRu",
                           "authorsSummary": "Другая студия"}],
            }]})
        if path.startswith("/api/translations/") and path.endswith("/qualities"):
            return self.json(200, {"items": [720, 480]})
        if path == "/api/play" and self.command == "POST":
            host = self.headers.get("Host") or "127.0.0.1"
            return self.json(200, {
                "media_url": f"http://{host}/cdn/episode.mkv",
                "subtitle_url": "/api/subtitles/stub",
                "subtitle_fonts": {},
                "proxy_url": "/api/stream/stub",
                "episode_number": "1",
            })
        if path == "/api/subtitles/stub":
            return self.file(ROOT / "episode.ass", "text/x-ssa; charset=utf-8", auth=True)
        if path == "/api/stream/stub":
            return self.file(MEDIA / "episode.mkv", "video/x-matroska", auth=True)
        if path == "/api/progress" and self.command == "POST":
            body = self.read_json()
            STATE.playback.update({
                "episode_id": int(body.get("episode_id") or 700),
                "position_seconds": float(body.get("position_seconds") or 0),
                "duration_seconds": float(body.get("duration_seconds") or 24),
                "updated_at": time.time(),
            })
            ended = bool(body.get("ended"))
            duration = STATE.playback["duration_seconds"]
            position = STATE.playback["position_seconds"]
            completed = ended or (duration > 0 and position / duration >= 0.9)
            if completed:
                STATE.watched = True
            result = dict(STATE.playback)
            result["completed"] = completed
            return self.json(200, result)
        if path == "/api/downloads" and self.command == "POST":
            return self.create_download()
        if path == "/api/downloads" and self.command == "GET":
            return self.json(200, {"items": list(STATE.jobs.values())})
        if path.startswith("/api/downloads/") and path.endswith("/ticket") and self.command == "POST":
            job_id = path.split("/")[3]
            job = STATE.jobs.get(job_id)
            if not job or job["status"] != "ready":
                return self.json(409, {"detail": "Файл ещё не готов или уже удалён."})
            ticket = secrets.token_urlsafe(18)
            STATE.tickets[ticket] = {"job_id": job_id, "expires": time.time() + TICKET_TTL}
            return self.json(200, {"url": f"/api/download/{ticket}", "expires_in": TICKET_TTL})
        if path.startswith("/api/downloads/") and self.command == "GET":
            job_id = path.split("/")[3]
            job = STATE.jobs.get(job_id)
            if not job:
                return self.json(404, {"detail": "Download is not available."})
            self.maybe_ready(job)
            return self.json(200, job)
        if path.startswith("/api/downloads/") and self.command == "DELETE":
            job_id = path.split("/")[3]
            job = STATE.jobs.get(job_id)
            if not job or job["status"] not in ("queued", "preparing"):
                return self.json(409, {"detail": "Download cannot be cancelled."})
            job["status"] = "cancelled"
            self.send_response(204)
            self.end_headers()
            return
        if path.startswith("/api/download/"):
            ticket = path.split("/")[-1]
            info = STATE.tickets.get(ticket)
            if not info or info["expires"] < time.time():
                return self.json(404, {"detail": "Download link is unavailable or expired."})
            return self.file(MEDIA / "episode.mkv", "video/x-matroska", auth=True)
        self.json(404, {"detail": "Not found"})

    def pair(self):
        body = self.read_json()
        code = "".join(str(body.get("code") or "").split()).upper()
        if code != STATE.code:
            return self.json(401, {"detail": "Код недействителен."})
        token = secrets.token_urlsafe(32)
        STATE.tokens[token] = 42
        STATE.code = ""  # one-time
        return self.json(200, {
            "token": token, "user_id": 42, "device_id": 1,
            "device_name": body.get("device_name") or "iPhone",
        })

    def create_download(self):
        body = self.read_json()
        job_id = secrets.token_urlsafe(24)
        job = {
            "id": job_id,
            "series_id": int(body.get("series_id") or 55),
            "episode_id": int(body.get("episode_id") or 700),
            "episode_number": "1",
            "translation_id": int(body.get("translation_id") or 800),
            "quality": int(body.get("quality") or 720),
            "delivery": "browser",
            "status": "preparing",
            "filename": "episode.mkv",
            "series_title": "Тестовое аниме",
            "created_at": time.time(),
            "ready_at": time.time() + STATE.prepare_delay,
        }
        STATE.jobs[job_id] = job
        return self.json(200, job)

    def maybe_ready(self, job):
        if job["status"] == "preparing" and time.time() >= job.get("ready_at", 0):
            job["status"] = "ready"

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    def json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def file(self, path: Path, content_type: str, auth: bool):
        if not path.is_file():
            return self.json(404, {"detail": "missing media"})
        data = path.read_bytes()
        start, end = 0, len(data) - 1
        status = 200
        range_header = self.headers.get("Range")
        if range_header and range_header.startswith("bytes="):
            spec = range_header.split("=", 1)[1]
            left, _, right = spec.partition("-")
            if left:
                start = int(left)
            if right:
                end = int(right)
            end = min(end, len(data) - 1)
            status = 206
        chunk = data[start:end + 1]
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(chunk)))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.end_headers()
        self.wfile.write(chunk)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--code", default=os.environ.get("ANI365_STUB_CODE", "TEST2345"))
    parser.add_argument("--prepare-delay", type=float, default=2.0)
    args = parser.parse_args()
    if not (MEDIA / "episode.mkv").is_file():
        raise SystemExit("Run ios/Stub/generate_media.sh first.")
    global STATE
    STATE = State(args.code, args.prepare_delay)
    print(f"Stub listening on http://{args.host}:{args.port}", flush=True)
    print(f"Pairing code: {STATE.code}", flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
