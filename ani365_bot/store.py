import hashlib
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .episodes import episode_sort_value, is_extra_episode


HENTAI_SERIES_OFFSET = 1_000_000_000_000
SCHEMA_VERSION = 22
APP_CODE_TTL = 10 * 60
_APP_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class StateError(ValueError):
    """Fixed, credential-free diagnostic safe for logs."""


class Store:
    """Encrypted credentials and durable, non-secret bot state.

    The database is intentionally the only place with SQL. It is used from the
    single asyncio event-loop thread, so sqlite's normal synchronous connection
    is sufficient and keeps short state transitions atomic.
    """

    _WATCHLIST_COLUMNS = (
        "user_id", "series_id", "title", "year", "series_type", "added_at",
        "last_watched_episode_id", "last_watched_episode_number",
        "last_available_episode_id", "last_available_episode_number",
        "notifications_enabled", "notification_mode", "notification_baselined",
        "last_notified_episode_id", "last_notified_episode_number",
        "unseen_release",
    )
    _NOTIFICATION_MODES = {
        "any": "any",
        "subtitle": "subtitles",
        "subtitles": "subtitles",
        "sub": "subtitles",
        "sub_ru": "subtitles",
        "ru_subtitles": "subtitles",
        "voice": "voice",
        "voice_ru": "voice",
        "ru_voice": "voice",
    }

    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.directory = directory
        key_path = directory / "token.key"
        db_path = directory / "bot.sqlite3"
        if not key_path.exists():
            # Never silently replace a lost key for an existing database.
            if db_path.exists():
                raise StateError("token.key is missing; restore it together with bot.sqlite3")
            with key_path.open("xb") as f:
                os.chmod(key_path, 0o600)
                f.write(Fernet.generate_key())
        self.cipher = Fernet(key_path.read_bytes().strip())
        # Each production process owns its connection. ``check_same_thread`` is
        # disabled so an ASGI test server may use this injected Store from its
        # event-loop thread; SQLite still serializes cross-process writes.
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        os.chmod(db_path, 0o600)
        self.db.execute("PRAGMA secure_delete = ON")
        self.db.execute("PRAGMA foreign_keys = ON")
        # The bot and the read-heavy Mini App can run in separate containers.
        # WAL lets their short transactions coexist without making credentials or
        # Anime365 responses visible outside this database.
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA busy_timeout = 5000")
        self._migrate()

    def _migrate(self):
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version < 0 or version > SCHEMA_VERSION:
            raise StateError("bot.sqlite3 has an unsupported schema version")
        if version < 1:
            with self.db:
                self._create_v1()
                self.db.execute("PRAGMA user_version = 1")
            version = 1
        if version < 2:
            with self.db:
                self._create_v2()
                self.db.execute("PRAGMA user_version = 2")
            version = 2
        if version < 3:
            with self.db:
                self._create_v3()
                self.db.execute("PRAGMA user_version = 3")
            version = 3
        if version < 4:
            with self.db:
                self._create_v4()
                self.db.execute("PRAGMA user_version = 4")
            version = 4
        if version < 5:
            with self.db:
                self._create_v5()
                self.db.execute("PRAGMA user_version = 5")
            version = 5
        if version < 6:
            with self.db:
                self._create_v6()
                self.db.execute("PRAGMA user_version = 6")
            version = 6
        if version < 7:
            with self.db:
                self._create_v7()
                self.db.execute("PRAGMA user_version = 7")
            version = 7
        if version < 8:
            with self.db:
                self._create_v8()
                self.db.execute("PRAGMA user_version = 8")
            version = 8
        if version < 9:
            with self.db:
                self._create_v9()
                self.db.execute("PRAGMA user_version = 9")
            version = 9
        if version < 10:
            with self.db:
                self._create_v10()
                self.db.execute("PRAGMA user_version = 10")
            version = 10
        if version < 11:
            with self.db:
                self._create_v11()
                self.db.execute("PRAGMA user_version = 11")
            version = 11
        if version < 12:
            with self.db:
                self._create_v12()
                self.db.execute("PRAGMA user_version = 12")

        if version < 13:
            with self.db:
                self.db.execute("CREATE TABLE IF NOT EXISTS seasonal_catalog (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)")
                self.db.execute("PRAGMA user_version = 13")
            version = 13
        if version < 14:
            with self.db:
                # Bot and Mini App can start against the same existing database.
                self.db.execute("BEGIN IMMEDIATE")
                columns = {row[1] for row in self.db.execute("PRAGMA table_info(playback_progress)")}
                if "translation_id" not in columns:
                    self.db.execute("ALTER TABLE playback_progress ADD COLUMN translation_id INTEGER")
                if "quality" not in columns:
                    self.db.execute("ALTER TABLE playback_progress ADD COLUMN quality INTEGER")
                self.db.execute("PRAGMA user_version = 14")
            version = 14
        if version < 15:
            with self.db:
                self._create_v15()
                self.db.execute("PRAGMA user_version = 15")
            version = 15
        if version < 16:
            with self.db:
                self._create_v16()
                self.db.execute("PRAGMA user_version = 16")
            version = 16
        if version < 17:
            with self.db:
                self._create_v17()
                self.db.execute("PRAGMA user_version = 17")
            version = 17
        if version < 18:
            with self.db:
                self._create_v18()
                self.db.execute("PRAGMA user_version = 18")
            version = 18
        if version < 19:
            with self.db:
                self._create_v19()
                self.db.execute("PRAGMA user_version = 19")
            version = 19
        if version < 20:
            with self.db:
                self._create_v20()
                self.db.execute("PRAGMA user_version = 20")
            version = 20
        if version < 21:
            with self.db:
                self._create_v21()
                self.db.execute("PRAGMA user_version = 21")
            version = 21
        if version < 22:
            with self.db:
                self._create_v22()
                self.db.execute("PRAGMA user_version = 22")

    def _create_v20(self):
        """Remember the studio and quality chosen for a series, not one episode id."""
        exists = self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='playback_progress'").fetchone()
        if not exists:
            return
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(playback_progress)")}
        if "preference_kind" not in columns:
            self.db.execute("ALTER TABLE playback_progress ADD COLUMN preference_kind TEXT")
        if "preference_language" not in columns:
            self.db.execute("ALTER TABLE playback_progress ADD COLUMN preference_language TEXT")
        if "preference_studio" not in columns:
            self.db.execute("ALTER TABLE playback_progress ADD COLUMN preference_studio TEXT")
        if "preference_quality" not in columns:
            self.db.execute("ALTER TABLE playback_progress ADD COLUMN preference_quality INTEGER")

    def _create_v21(self):
        """Remember that a newer episode arrived after the user last opened the title."""
        exists = self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='watchlist'").fetchone()
        if not exists:
            return
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(watchlist)")}
        if "unseen_release" not in columns:
            self.db.execute(
                "ALTER TABLE watchlist ADD COLUMN unseen_release INTEGER NOT NULL DEFAULT 0")

    def _create_v22(self):
        """One-time app codes and hashed device tokens. Existing rows stay untouched."""
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS app_pairing_codes (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                code_hash TEXT NOT NULL UNIQUE,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                used_at REAL,
                invalidated INTEGER NOT NULL DEFAULT 0
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS app_device_tokens (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                device_name TEXT NOT NULL,
                created_at REAL NOT NULL,
                last_used_at REAL,
                revoked_at REAL
            )
        """)

    def seasonal_snapshot(self):
        row = self.db.execute("SELECT payload FROM seasonal_catalog WHERE id=1").fetchone()
        return json.loads(row[0]) if row else None

    def save_seasonal_snapshot(self, snapshot):
        with self.db:
            self.db.execute("INSERT INTO seasonal_catalog(id,payload) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                            (json.dumps(snapshot, ensure_ascii=False),))

    def _create_v1(self):
        """Initial schema, kept idempotent for pre-versioned installations."""
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY, token BLOB NOT NULL
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                name TEXT PRIMARY KEY, value TEXT NOT NULL
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
                created REAL NOT NULL, delete_at REAL NOT NULL,
                PRIMARY KEY(chat_id, message_id)
            )
        """)

    def _create_v2(self):
        """Add multi-user watch state without changing or deleting v1 data."""
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS allowed_users (
                user_id INTEGER PRIMARY KEY,
                added_at REAL NOT NULL
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS user_state (
                user_id INTEGER PRIMARY KEY,
                awaiting_token INTEGER NOT NULL DEFAULT 0
                    CHECK(awaiting_token IN (0, 1))
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS watchlist (
                user_id INTEGER NOT NULL,
                series_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                year TEXT,
                series_type TEXT,
                added_at REAL NOT NULL,
                last_watched_episode_id INTEGER,
                last_watched_episode_number TEXT,
                last_available_episode_id INTEGER,
                last_available_episode_number TEXT,
                notifications_enabled INTEGER NOT NULL DEFAULT 0
                    CHECK(notifications_enabled IN (0, 1)),
                notification_mode TEXT NOT NULL DEFAULT 'any',
                notification_baselined INTEGER NOT NULL DEFAULT 0
                    CHECK(notification_baselined IN (0, 1)),
                last_notified_episode_id INTEGER,
                last_notified_episode_number TEXT,
                PRIMARY KEY(user_id, series_id)
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS watch_episode_state (
                user_id INTEGER NOT NULL,
                series_id INTEGER NOT NULL,
                episode_id INTEGER NOT NULL,
                episode_number TEXT,
                baseline INTEGER NOT NULL DEFAULT 0 CHECK(baseline IN (0, 1)),
                discovered_at REAL NOT NULL,
                candidate_retry_at REAL NOT NULL DEFAULT 0,
                candidate_attempts INTEGER NOT NULL DEFAULT 0,
                candidate_resolved_at REAL,
                PRIMARY KEY(user_id, series_id, episode_id),
                FOREIGN KEY(user_id, series_id)
                    REFERENCES watchlist(user_id, series_id) ON DELETE CASCADE
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS notification_outbox (
                user_id INTEGER NOT NULL,
                series_id INTEGER NOT NULL,
                episode_id INTEGER NOT NULL,
                episode_number TEXT,
                mode TEXT NOT NULL,
                created_at REAL NOT NULL,
                retry_at REAL NOT NULL DEFAULT 0,
                attempts INTEGER NOT NULL DEFAULT 0,
                sent_at REAL,
                PRIMARY KEY(user_id, series_id, episode_id, mode),
                FOREIGN KEY(user_id, series_id)
                    REFERENCES watchlist(user_id, series_id) ON DELETE CASCADE
            )
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS watchlist_notifications_idx
            ON watchlist(notifications_enabled, series_id)
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS watch_episode_candidates_idx
            ON watch_episode_state(series_id, candidate_resolved_at, candidate_retry_at)
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS notification_outbox_pending_idx
            ON notification_outbox(sent_at, retry_at)
        """)

    def _create_v3(self):
        """Add resumable Mini App state without changing v1/v2 records.

        A position is deliberately keyed by the local user and watch-list title.
        It contains numeric playback state only; signed CDN URLs and Anime365
        credentials never enter this table.
        """
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS playback_progress (
                user_id INTEGER NOT NULL,
                series_id INTEGER NOT NULL,
                episode_id INTEGER NOT NULL,
                position_seconds REAL NOT NULL DEFAULT 0 CHECK(position_seconds >= 0),
                duration_seconds REAL NOT NULL DEFAULT 0 CHECK(duration_seconds >= 0),
                updated_at REAL NOT NULL,
                PRIMARY KEY(user_id, series_id),
                FOREIGN KEY(user_id, series_id)
                    REFERENCES watchlist(user_id, series_id) ON DELETE CASCADE
            )
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS playback_progress_recent_idx
            ON playback_progress(user_id, updated_at DESC)
        """)

    def _create_v4(self):
        """Durable metadata for bounded offline jobs; media files stay on disk."""
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS download_jobs (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                series_id INTEGER NOT NULL,
                episode_id INTEGER NOT NULL,
                episode_number TEXT NOT NULL,
                translation_id INTEGER NOT NULL,
                quality INTEGER NOT NULL,
                delivery TEXT NOT NULL CHECK(delivery IN ('browser', 'telegram')),
                status TEXT NOT NULL CHECK(status IN (
                    'queued', 'preparing', 'ready', 'sent', 'failed', 'cancelled', 'expired'
                )),
                filename TEXT,
                created_at REAL NOT NULL,
                started_at REAL,
                finished_at REAL,
                expires_at REAL,
                error_code TEXT,
                FOREIGN KEY(user_id, series_id)
                    REFERENCES watchlist(user_id, series_id) ON DELETE CASCADE
            )
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS download_jobs_user_idx
            ON download_jobs(user_id, created_at DESC)
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS download_jobs_queue_idx
            ON download_jobs(status, created_at)
        """)

    def _create_v5(self):
        """Encrypted third-party accounts and one-time OAuth callback state."""
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS external_accounts (
                user_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                access_token BLOB NOT NULL,
                refresh_token BLOB NOT NULL,
                expires_at REAL NOT NULL,
                external_user_id TEXT,
                sync_enabled INTEGER NOT NULL DEFAULT 1 CHECK(sync_enabled IN (0, 1)),
                PRIMARY KEY(user_id, provider)
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS oauth_states (
                state TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                expires_at REAL NOT NULL
            )
        """)
        self.db.execute("CREATE INDEX IF NOT EXISTS oauth_states_expiry_idx ON oauth_states(expires_at)")

    def _create_v6(self):
        """Persist safe Shikimori library metadata and confirmed ID mappings.

        These tables deliberately contain only provider IDs, display labels and
        progress. OAuth credentials remain solely in ``external_accounts``;
        Anime365 signed URLs never belong in an import record.
        """
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS anime_external_ids (
                anime365_series_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                external_id TEXT NOT NULL,
                PRIMARY KEY(anime365_series_id, provider),
                UNIQUE(provider, external_id)
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS external_user_rates (
                user_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                external_rate_id TEXT NOT NULL,
                external_anime_id TEXT NOT NULL,
                status TEXT NOT NULL,
                episodes INTEGER NOT NULL DEFAULT 0 CHECK(episodes >= 0),
                title TEXT NOT NULL,
                anime365_series_id INTEGER,
                imported_at REAL NOT NULL,
                PRIMARY KEY(user_id, provider, external_rate_id)
            )
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS external_user_rates_series_idx
            ON external_user_rates(user_id, provider, anime365_series_id)
        """)

    def _create_v7(self):
        """Keep a job title snapshot and allow non-destructive UI cleanup."""
        self.db.execute("ALTER TABLE download_jobs ADD COLUMN series_title TEXT")
        self.db.execute("ALTER TABLE download_jobs ADD COLUMN hidden_at REAL")
        # Preserve a useful title for work queued before this migration whenever
        # the source watch-list record still exists.
        self.db.execute("""
            UPDATE download_jobs AS d SET series_title=(
                SELECT w.title FROM watchlist AS w
                WHERE w.user_id=d.user_id AND w.series_id=d.series_id
            ) WHERE series_title IS NULL
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS download_jobs_visible_idx
            ON download_jobs(user_id, hidden_at, created_at DESC)
        """)

    def _create_v8(self):
        """Cache non-secret public metadata for already imported external anime."""
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS external_anime_metadata (
                provider TEXT NOT NULL,
                external_id TEXT NOT NULL,
                poster_url TEXT,
                kind TEXT,
                aired_on TEXT,
                updated_at REAL NOT NULL,
                PRIMARY KEY(provider, external_id)
            )
        """)

    def _create_v9(self):
        """Reuse one public Shikimori title cache between all local users."""
        self.db.execute("ALTER TABLE external_anime_metadata ADD COLUMN title TEXT")

    def _create_v10(self):
        """Persist non-secret background import scheduling across web restarts."""
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS external_import_state (
                user_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                statuses TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('queued', 'running', 'ready', 'failed')),
                requested_at REAL NOT NULL,
                started_at REAL,
                finished_at REAL,
                next_run_at REAL NOT NULL,
                imported_count INTEGER NOT NULL DEFAULT 0 CHECK(imported_count >= 0),
                last_error TEXT,
                PRIMARY KEY(user_id, provider)
            )
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS external_import_state_due_idx
            ON external_import_state(provider, next_run_at)
        """)

    def _create_v11(self):
        """Keep the user's explicit Shikimori completion preference."""
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(external_accounts)")}
        if "auto_complete" not in columns:
            self.db.execute("""
                ALTER TABLE external_accounts ADD COLUMN auto_complete INTEGER NOT NULL DEFAULT 0
                    CHECK(auto_complete IN (0, 1))
            """)

    def _create_v12(self):
        """Persist non-secret recommendation inputs and the ready-to-show feed."""
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(external_user_rates)")}
        if "score" not in columns:
            self.db.execute("""
                ALTER TABLE external_user_rates ADD COLUMN score INTEGER
                    CHECK(score IS NULL OR score BETWEEN 1 AND 10)
            """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS recommendation_items (
                user_id INTEGER NOT NULL,
                anime365_series_id INTEGER NOT NULL,
                shikimori_anime_id TEXT NOT NULL,
                rank INTEGER NOT NULL CHECK(rank > 0),
                score REAL NOT NULL,
                title TEXT NOT NULL,
                year TEXT,
                series_type TEXT,
                poster_url TEXT,
                reason TEXT NOT NULL,
                generated_at REAL NOT NULL,
                PRIMARY KEY(user_id, anime365_series_id)
            )
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS recommendation_items_feed_idx
            ON recommendation_items(user_id, rank)
        """)

    def _create_v15(self):
        """Replace the shared weekly feed with per-user, per-source LLM picks."""
        self.db.execute("DROP TABLE IF EXISTS recommendation_items")
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS recommendation_jobs (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                source TEXT NOT NULL CHECK(source IN ('openai', 'xai')),
                state TEXT NOT NULL CHECK(state IN ('queued', 'running', 'ready', 'failed')),
                requested_at REAL NOT NULL,
                started_at REAL,
                finished_at REAL,
                error_code TEXT,
                error_message TEXT,
                api_called INTEGER NOT NULL DEFAULT 0 CHECK(api_called IN (0, 1)),
                attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0)
            )
        """)
        self.db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS recommendation_jobs_active_idx
            ON recommendation_jobs(user_id, source)
            WHERE state IN ('queued', 'running')
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS recommendation_jobs_user_idx
            ON recommendation_jobs(user_id, source, requested_at DESC)
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS recommendation_picks (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                source TEXT NOT NULL CHECK(source IN ('openai', 'xai')),
                job_id INTEGER,
                created_at REAL NOT NULL,
                pair_rating INTEGER CHECK(pair_rating IS NULL OR pair_rating BETWEEN 1 AND 10),
                pair_skipped INTEGER NOT NULL DEFAULT 0 CHECK(pair_skipped IN (0, 1)),
                feedback_at REAL
            )
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS recommendation_picks_history_idx
            ON recommendation_picks(user_id, source, created_at DESC)
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS recommendation_pick_items (
                pick_id INTEGER NOT NULL,
                position INTEGER NOT NULL CHECK(position BETWEEN 0 AND 1),
                shikimori_anime_id TEXT NOT NULL,
                mal_id TEXT,
                anime365_series_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                year TEXT,
                kind TEXT,
                genres TEXT,
                poster_url TEXT,
                reason TEXT NOT NULL,
                franchise TEXT,
                interested INTEGER CHECK(interested IS NULL OR interested IN (0, 1)),
                PRIMARY KEY(pick_id, position),
                FOREIGN KEY(pick_id) REFERENCES recommendation_picks(id) ON DELETE CASCADE
            )
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS recommendation_pick_items_anime_idx
            ON recommendation_pick_items(shikimori_anime_id)
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS recommendation_continuations (
                user_id INTEGER NOT NULL,
                shikimori_anime_id TEXT NOT NULL,
                mal_id TEXT,
                anime365_series_id INTEGER,
                title TEXT NOT NULL,
                year TEXT,
                kind TEXT,
                poster_url TEXT,
                after_title TEXT NOT NULL,
                after_shikimori_anime_id TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY(user_id, shikimori_anime_id)
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS recommendation_continuation_state (
                user_id INTEGER PRIMARY KEY,
                updated_at REAL NOT NULL
            )
        """)

    def _create_v16(self):
        """Remember a mood on each job and allow one active job per source and mood."""
        job_columns = {row[1] for row in self.db.execute("PRAGMA table_info(recommendation_jobs)")}
        if "mood_key" not in job_columns:
            self.db.execute(
                "ALTER TABLE recommendation_jobs ADD COLUMN mood_key TEXT NOT NULL DEFAULT 'any|'")
        if "mood_label" not in job_columns:
            self.db.execute(
                "ALTER TABLE recommendation_jobs ADD COLUMN mood_label TEXT NOT NULL DEFAULT 'Любое'")
        if "mood_json" not in job_columns:
            self.db.execute(
                "ALTER TABLE recommendation_jobs ADD COLUMN mood_json TEXT NOT NULL "
                "DEFAULT '{\"chips\":[\"any\"],\"note\":\"\"}'")
        pick_columns = {row[1] for row in self.db.execute("PRAGMA table_info(recommendation_picks)")}
        if "mood_label" not in pick_columns:
            self.db.execute(
                "ALTER TABLE recommendation_picks ADD COLUMN mood_label TEXT NOT NULL DEFAULT ''")
        self.db.execute("DROP INDEX IF EXISTS recommendation_jobs_active_idx")
        self.db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS recommendation_jobs_active_idx
            ON recommendation_jobs(user_id, source, mood_key)
            WHERE state IN ('queued', 'running')
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS recommendation_mood_preference (
                user_id INTEGER PRIMARY KEY,
                chips TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                updated_at REAL NOT NULL
            )
        """)

    def _create_v17(self):
        """Remember when a Shikimori rate changed, and cache anime metadata between runs."""
        tables = {row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "external_user_rates" in tables:
            columns = {row[1] for row in self.db.execute("PRAGMA table_info(external_user_rates)")}
            if "rate_updated_at" not in columns:
                self.db.execute("ALTER TABLE external_user_rates ADD COLUMN rate_updated_at REAL")
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS shikimori_anime_cache (
                shikimori_id TEXT PRIMARY KEY,
                payload TEXT NOT NULL,
                fetched_at REAL NOT NULL
            )
        """)

    def _create_v18(self):
        """Store the continuation caption next to the source title."""
        tables = {row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "recommendation_continuations" not in tables:
            return
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(recommendation_continuations)")}
        if "caption" not in columns:
            self.db.execute("ALTER TABLE recommendation_continuations ADD COLUMN caption TEXT NOT NULL DEFAULT ''")

    def _create_v19(self):
        """Explain a finished pick that contains no titles."""
        tables = {row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "recommendation_picks" not in tables:
            return
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(recommendation_picks)")}
        if "notice" not in columns:
            self.db.execute("ALTER TABLE recommendation_picks ADD COLUMN notice TEXT NOT NULL DEFAULT ''")

    @staticmethod
    def _now(value):
        return time.time() if value is None else float(value)

    @staticmethod
    def _positive_id(value, name):
        try:
            value = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be a positive integer") from None
        if value <= 0:
            raise ValueError(f"{name} must be a positive integer")
        return value

    @classmethod
    def _mode(cls, mode):
        normalized = cls._NOTIFICATION_MODES.get(str(mode or "any").strip().lower())
        if not normalized:
            raise ValueError("Unknown notification mode")
        return normalized

    @classmethod
    def _episode(cls, episode, number=None):
        if isinstance(episode, dict):
            number = episode.get("episodeFull") or episode.get("episodeInt") or number
            episode = episode.get("id")
        episode_id = cls._positive_id(episode, "episode_id")
        return episode_id, None if number is None else str(number)

    @classmethod
    def _episodes(cls, episodes):
        result = []
        seen = set()
        for episode in episodes or ():
            episode_id, number = cls._episode(episode)
            if episode_id not in seen:
                result.append((episode_id, number))
                seen.add(episode_id)
        return result

    @staticmethod
    def _dicts(cursor):
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def clear_unseen_release(self, user_id, series_id):
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        with self.db:
            self.db.execute(
                "UPDATE watchlist SET unseen_release=0 WHERE user_id=? AND series_id=?",
                (user_id, series_id))

    def median_shikimori_score(self, user_id):
        """Personal midpoint of saved scores. Callers use 7 when this is empty."""
        scores = sorted(int(row["score"]) for row in self.external_user_rates(
            user_id, "shikimori", limit=5000) if row.get("score"))
        if not scores:
            return None
        middle = len(scores) // 2
        if len(scores) % 2:
            return scores[middle]
        return int(round((scores[middle - 1] + scores[middle]) / 2))

    def _watchlist_dict(self, row):
        if row is None:
            return None
        result = dict(zip(self._WATCHLIST_COLUMNS, row))
        result["notifications_enabled"] = bool(result["notifications_enabled"])
        result["notification_baselined"] = bool(result["notification_baselined"])
        # Friendly aliases make cached episode fields self-explanatory to callers.
        result["last_known_episode_id"] = result["last_available_episode_id"]
        result["last_known_episode_number"] = result["last_available_episode_number"]
        result["type"] = result["series_type"]
        return result

    def close(self):
        self.db.close()

    # Existing encrypted credential API.
    def token(self, user_id):
        row = self.db.execute("SELECT token FROM users WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            return None
        try:
            return self.cipher.decrypt(row[0]).decode()
        except InvalidToken:
            raise StateError("Cannot decrypt Anime365 token; restore matching token.key") from None

    def save_token(self, user_id, token):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO users VALUES (?, ?)",
                            (user_id, self.cipher.encrypt(token.encode())))

    def forget_token(self, user_id):
        with self.db:
            self.db.execute("DELETE FROM users WHERE user_id=?", (user_id,))

    def external_account(self, user_id, provider):
        user_id = self._positive_id(user_id, "user_id")
        row = self.db.execute("""
            SELECT access_token, refresh_token, expires_at, external_user_id, sync_enabled, auto_complete
            FROM external_accounts WHERE user_id=? AND provider=?
        """, (user_id, str(provider))).fetchone()
        if not row:
            return None
        try:
            return {"access_token": self.cipher.decrypt(row[0]).decode(),
                    "refresh_token": self.cipher.decrypt(row[1]).decode(), "expires_at": row[2],
                    "external_user_id": row[3], "sync_enabled": bool(row[4]),
                    "auto_complete": bool(row[5])}
        except InvalidToken:
            raise StateError("Cannot decrypt external account; restore matching token.key") from None

    def external_account_status(self, user_id, provider):
        account = self.external_account(user_id, provider)
        if not account:
            return {"connected": False}
        return {"connected": True, "external_user_id": account["external_user_id"],
                "expires_at": account["expires_at"], "sync_enabled": account["sync_enabled"],
                "auto_complete": account["auto_complete"]}

    def save_external_account(self, user_id, provider, access_token, refresh_token, expires_at,
                              external_user_id=None):
        user_id = self._positive_id(user_id, "user_id")
        if not access_token or not refresh_token:
            raise ValueError("External tokens are required")
        with self.db:
            self.db.execute("""
                INSERT INTO external_accounts(
                    user_id, provider, access_token, refresh_token, expires_at, external_user_id
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, provider) DO UPDATE SET access_token=excluded.access_token,
                    refresh_token=excluded.refresh_token, expires_at=excluded.expires_at,
                    external_user_id=excluded.external_user_id
            """, (user_id, str(provider), self.cipher.encrypt(str(access_token).encode()),
                  self.cipher.encrypt(str(refresh_token).encode()), float(expires_at), external_user_id))

    def set_external_sync_enabled(self, user_id, provider, enabled):
        """Change only the owner's automatic progress-sync preference."""
        user_id = self._positive_id(user_id, "user_id")
        with self.db:
            cursor = self.db.execute("""
                UPDATE external_accounts SET sync_enabled=? WHERE user_id=? AND provider=?
            """, (int(bool(enabled)), user_id, str(provider)))
        return bool(cursor.rowcount)

    def set_external_auto_complete(self, user_id, provider, enabled):
        """Change only the owner's completion preference."""
        user_id = self._positive_id(user_id, "user_id")
        with self.db:
            cursor = self.db.execute("""
                UPDATE external_accounts SET auto_complete=? WHERE user_id=? AND provider=?
            """, (int(bool(enabled)), user_id, str(provider)))
        return bool(cursor.rowcount)

    def forget_external_account(self, user_id, provider):
        with self.db:
            self.db.execute("DELETE FROM external_accounts WHERE user_id=? AND provider=?",
                            (self._positive_id(user_id, "user_id"), str(provider)))

    def external_account_user_ids(self, provider):
        """Return account owners without ever reading their encrypted tokens."""
        rows = self.db.execute("SELECT user_id FROM external_accounts WHERE provider=?",
                               (str(provider),)).fetchall()
        return [int(row[0]) for row in rows]

    @staticmethod
    def _external_import_state(row):
        if not row:
            return None
        try:
            statuses = json.loads(row[0])
        except (TypeError, ValueError, json.JSONDecodeError):
            statuses = []
        if not isinstance(statuses, list):
            statuses = []
        return {"statuses": [str(value) for value in statuses], "state": str(row[1]),
                "requested_at": float(row[2]), "started_at": row[3], "finished_at": row[4],
                "next_run_at": float(row[5]), "imported_count": int(row[6]),
                "last_error": row[7]}

    def external_import_state(self, user_id, provider):
        user_id = self._positive_id(user_id, "user_id")
        row = self.db.execute("""
            SELECT statuses, state, requested_at, started_at, finished_at, next_run_at,
                   imported_count, last_error
            FROM external_import_state WHERE user_id=? AND provider=?
        """, (user_id, str(provider))).fetchone()
        return self._external_import_state(row)

    def queue_external_import(self, user_id, provider, statuses, *, now=None):
        """Durably request an owner-bound background import; no credentials enter it."""
        user_id, provider = self._positive_id(user_id, "user_id"), str(provider).strip()
        values = sorted({str(value).strip() for value in statuses if str(value).strip()})
        if not provider or not values:
            raise ValueError("External import requires a provider and statuses")
        moment = self._now(now)
        encoded = json.dumps(values, separators=(",", ":"))
        with self.db:
            self.db.execute("""
                INSERT INTO external_import_state(
                    user_id, provider, statuses, state, requested_at, started_at, finished_at,
                    next_run_at, imported_count, last_error
                ) VALUES (?, ?, ?, 'queued', ?, NULL, NULL, ?, 0, NULL)
                ON CONFLICT(user_id, provider) DO UPDATE SET
                    statuses=excluded.statuses, state='queued', requested_at=excluded.requested_at,
                    started_at=NULL, finished_at=NULL, next_run_at=excluded.next_run_at,
                    last_error=NULL
            """, (user_id, provider, encoded, moment, moment))
        return self.external_import_state(user_id, provider)

    def start_external_import(self, user_id, provider, *, now=None):
        user_id = self._positive_id(user_id, "user_id")
        moment = self._now(now)
        with self.db:
            cursor = self.db.execute("""
                UPDATE external_import_state
                SET state='running', started_at=?, last_error=NULL
                WHERE user_id=? AND provider=?
            """, (moment, user_id, str(provider)))
        return self.external_import_state(user_id, provider) if cursor.rowcount else None

    def finish_external_import(self, user_id, provider, imported_count, *, next_run_at, now=None):
        user_id = self._positive_id(user_id, "user_id")
        moment = self._now(now)
        with self.db:
            cursor = self.db.execute("""
                UPDATE external_import_state
                SET state='ready', finished_at=?, next_run_at=?, imported_count=?, last_error=NULL
                WHERE user_id=? AND provider=?
            """, (moment, float(next_run_at), max(0, int(imported_count)), user_id, str(provider)))
        return self.external_import_state(user_id, provider) if cursor.rowcount else None

    def fail_external_import(self, user_id, provider, error, *, retry_at, now=None):
        user_id = self._positive_id(user_id, "user_id")
        moment = self._now(now)
        safe_error = str(error or "temporary_error")[:120]
        with self.db:
            cursor = self.db.execute("""
                UPDATE external_import_state
                SET state='failed', finished_at=?, next_run_at=?, last_error=?
                WHERE user_id=? AND provider=?
            """, (moment, float(retry_at), safe_error, user_id, str(provider)))
        return self.external_import_state(user_id, provider) if cursor.rowcount else None

    def due_external_imports(self, provider, *, now=None, limit=100):
        """Return non-secret import requests whose next attempt is due."""
        moment = self._now(now)
        limit = max(1, min(500, int(limit)))
        rows = self.db.execute("""
            SELECT user_id, statuses, state, requested_at, started_at, finished_at, next_run_at,
                   imported_count, last_error
            FROM external_import_state
            WHERE provider=? AND state<>'running' AND next_run_at<=?
            ORDER BY next_run_at ASC LIMIT ?
        """, (str(provider), moment, limit)).fetchall()
        result = []
        for row in rows:
            state = self._external_import_state(row[1:])
            if state:
                result.append({"user_id": int(row[0]), **state})
        return result

    def forget_external_import_state(self, user_id, provider):
        with self.db:
            self.db.execute("DELETE FROM external_import_state WHERE user_id=? AND provider=?",
                            (self._positive_id(user_id, "user_id"), str(provider)))

    def create_oauth_state(self, user_id, provider, state, ttl=600, now=None):
        user_id = self._positive_id(user_id, "user_id")
        moment = self._now(now)
        with self.db:
            self.db.execute("DELETE FROM oauth_states WHERE expires_at <= ?", (moment,))
            self.db.execute("INSERT INTO oauth_states(state, user_id, provider, expires_at) VALUES (?, ?, ?, ?)",
                            (str(state), user_id, str(provider), moment + max(1, int(ttl))))

    def consume_oauth_state(self, provider, state, now=None):
        moment = self._now(now)
        with self.db:
            row = self.db.execute("SELECT user_id, expires_at FROM oauth_states WHERE state=? AND provider=?",
                                  (str(state), str(provider))).fetchone()
            self.db.execute("DELETE FROM oauth_states WHERE state=?", (str(state),))
        return row[0] if row and row[1] >= moment else None

    # Shikimori import state. Shared mappings are written only for an exact MAL
    # bridge; a manually chosen link remains in that user's rate record.
    def save_external_id(self, series_id, provider, external_id):
        series_id = self._positive_id(series_id, "series_id")
        provider, external_id = str(provider).strip(), str(external_id).strip()
        if not provider or not external_id:
            raise ValueError("External provider and id are required")
        with self.db:
            self.db.execute("""
                INSERT INTO anime_external_ids(anime365_series_id, provider, external_id)
                VALUES (?, ?, ?)
                ON CONFLICT(provider, external_id) DO UPDATE SET anime365_series_id=excluded.anime365_series_id
            """, (series_id, provider, external_id))

    def external_series_id(self, provider, external_id):
        row = self.db.execute("""
            SELECT anime365_series_id FROM anime_external_ids
            WHERE provider=? AND external_id=?
        """, (str(provider).strip(), str(external_id).strip())).fetchone()
        return int(row[0]) if row else None

    def external_ids_for_series(self, provider, series_ids):
        """Return provider IDs only for already-confirmed global mappings."""
        ids = list(dict.fromkeys(
            int(value) for value in series_ids if isinstance(value, int) or str(value).isdigit()))
        result = {}
        for offset in range(0, len(ids), 900):
            batch = ids[offset:offset + 900]
            if not batch:
                continue
            placeholders = ", ".join("?" for _ in batch)
            rows = self.db.execute(f"""
                SELECT anime365_series_id, external_id FROM anime_external_ids
                WHERE provider=? AND anime365_series_id IN ({placeholders})
            """, (str(provider).strip(), *batch)).fetchall()
            result.update({int(row[0]): str(row[1]) for row in rows})
        return result

    def save_external_anime_metadata(self, provider, external_id, *, title=None, poster_url=None,
                                     kind=None, aired_on=None, now=None):
        provider, external_id = str(provider).strip(), str(external_id).strip()
        if not provider or not external_id:
            raise ValueError("External provider and id are required")
        title = str(title).strip()[:500] if title is not None else None
        title = title or None
        with self.db:
            self.db.execute("""
                INSERT INTO external_anime_metadata(
                    provider, external_id, poster_url, kind, aired_on, updated_at, title
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider, external_id) DO UPDATE SET
                    poster_url=COALESCE(excluded.poster_url, external_anime_metadata.poster_url),
                    kind=COALESCE(excluded.kind, external_anime_metadata.kind),
                    aired_on=COALESCE(excluded.aired_on, external_anime_metadata.aired_on),
                    title=COALESCE(excluded.title, external_anime_metadata.title),
                    updated_at=excluded.updated_at
            """, (provider, external_id, poster_url, kind, aired_on, self._now(now), title))

    def external_anime_metadata(self, provider, external_id):
        row = self.db.execute("""
            SELECT title, poster_url, kind, aired_on, updated_at
            FROM external_anime_metadata WHERE provider=? AND external_id=?
        """, (str(provider).strip(), str(external_id).strip())).fetchone()
        keys = ("title", "poster_url", "kind", "aired_on", "updated_at")
        return dict(zip(keys, row)) if row else None

    def external_anime_metadata_many(self, provider, external_ids):
        """Read shared non-secret metadata in bounded SQLite batches."""
        ids = list(dict.fromkeys(str(value).strip() for value in external_ids if str(value).strip()))
        result = {}
        for offset in range(0, len(ids), 900):
            batch = ids[offset:offset + 900]
            placeholders = ", ".join("?" for _ in batch)
            rows = self.db.execute(f"""
                SELECT external_id, title, poster_url, kind, aired_on, updated_at
                FROM external_anime_metadata
                WHERE provider=? AND external_id IN ({placeholders})
            """, (str(provider).strip(), *batch)).fetchall()
            for row in rows:
                result[str(row[0])] = dict(zip(
                    ("title", "poster_url", "kind", "aired_on", "updated_at"), row[1:]))
        return result

    def external_anime_metadata_for_series(self, provider, series_ids):
        """Read shared public metadata only through confirmed provider mappings."""
        ids = list(dict.fromkeys(
            int(value) for value in series_ids if isinstance(value, int) or str(value).isdigit()))
        result = {}
        for offset in range(0, len(ids), 900):
            batch = ids[offset:offset + 900]
            if not batch:
                continue
            placeholders = ", ".join("?" for _ in batch)
            rows = self.db.execute(f"""
                SELECT mappings.anime365_series_id, metadata.title, metadata.poster_url,
                       metadata.kind, metadata.aired_on, metadata.updated_at
                FROM anime_external_ids AS mappings
                JOIN external_anime_metadata AS metadata
                  ON metadata.provider=mappings.provider
                 AND metadata.external_id=mappings.external_id
                WHERE mappings.provider=?
                  AND mappings.anime365_series_id IN ({placeholders})
            """, (str(provider).strip(), *batch)).fetchall()
            for row in rows:
                result[int(row[0])] = dict(zip(
                    ("title", "poster_url", "kind", "aired_on", "updated_at"), row[1:]))
        return result

    def shikimori_library_metadata(self, user_id):
        """Return public Shikimori card fields for this user's linked titles only."""
        user_id = self._positive_id(user_id, "user_id")
        rows = self.db.execute("""
            SELECT rates.anime365_series_id, rates.status, rates.episodes, rates.score,
                   metadata.poster_url, metadata.kind, metadata.aired_on
            FROM external_user_rates AS rates
            LEFT JOIN external_anime_metadata AS metadata
              ON metadata.provider=rates.provider AND metadata.external_id=rates.external_anime_id
            WHERE rates.user_id=? AND rates.provider='shikimori'
              AND rates.anime365_series_id IS NOT NULL
        """, (user_id,)).fetchall()
        return {int(row[0]): {"shikimori_status": row[1], "shikimori_episodes": row[2],
                               "shikimori_score": row[3],
                               "poster_url": row[4], "shikimori_kind": row[5],
                               "shikimori_aired_on": row[6]}
                for row in rows}

    def shikimori_rates_missing_metadata(self, user_id, limit=50):
        """Return a bounded owner-only batch for shared poster-cache backfill."""
        user_id = self._positive_id(user_id, "user_id")
        limit = max(1, min(100, int(limit)))
        rows = self.db.execute("""
            SELECT rates.external_anime_id, rates.title
            FROM external_user_rates AS rates
            LEFT JOIN external_anime_metadata AS metadata
              ON metadata.provider=rates.provider AND metadata.external_id=rates.external_anime_id
            WHERE rates.user_id=? AND rates.provider='shikimori'
              AND rates.anime365_series_id IS NOT NULL
              AND (metadata.external_id IS NULL OR metadata.poster_url IS NULL)
            ORDER BY rates.imported_at DESC LIMIT ?
        """, (user_id, limit)).fetchall()
        return [{"external_anime_id": str(row[0]), "title": str(row[1])} for row in rows]

    @staticmethod
    def _external_rate(row):
        keys = ("external_rate_id", "external_anime_id", "status", "episodes", "title",
                "anime365_series_id", "imported_at", "score", "rate_updated_at")
        if not row:
            return None
        item = dict(zip(keys, row))
        item["updated_at"] = item.get("rate_updated_at")
        return item

    @staticmethod
    def _recommendation_score(value):
        """Shikimori uses zero for an unrated title; keep that as NULL locally."""
        try:
            value = int(value or 0)
        except (TypeError, ValueError):
            return None
        return value if 1 <= value <= 10 else None

    def import_external_rates(self, user_id, provider, rates, now=None):
        """Upsert a filtered external list without changing local progress.

        ``rates`` are normalized by the web layer.  Existing manual mappings
        survive a later import and only same-provider/global ID matches link
        automatically.
        """
        user_id = self._positive_id(user_id, "user_id")
        provider, timestamp = str(provider).strip(), self._now(now)
        if not provider:
            raise ValueError("External provider is required")
        imported = []
        with self.db:
            for rate in rates:
                rate_id = str(rate["external_rate_id"]).strip()
                anime_id = str(rate["external_anime_id"]).strip()
                status = str(rate["status"]).strip()
                title = str(rate.get("title") or "Без названия").strip()[:500] or "Без названия"
                try:
                    episodes = max(0, int(rate.get("episodes") or 0))
                except (TypeError, ValueError):
                    episodes = 0
                score = self._recommendation_score(rate.get("score"))
                updated = rate.get("updated_at", rate.get("rate_updated_at"))
                try:
                    updated = float(updated) if updated is not None and updated != "" else None
                except (TypeError, ValueError):
                    updated = None
                if not rate_id or not anime_id or not status:
                    continue
                mapped = self.external_series_id(provider, anime_id)
                previous = self.db.execute("""
                    SELECT anime365_series_id FROM external_user_rates
                    WHERE user_id=? AND provider=? AND external_rate_id=?
                """, (user_id, provider, rate_id)).fetchone()
                series_id = previous[0] if previous and previous[0] is not None else mapped
                self.db.execute("""
                    INSERT INTO external_user_rates(
                        user_id, provider, external_rate_id, external_anime_id, status, episodes,
                        title, anime365_series_id, imported_at, score, rate_updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, provider, external_rate_id) DO UPDATE SET
                        external_anime_id=excluded.external_anime_id, status=excluded.status,
                        episodes=excluded.episodes, title=excluded.title, imported_at=excluded.imported_at,
                        score=excluded.score,
                        rate_updated_at=COALESCE(excluded.rate_updated_at, external_user_rates.rate_updated_at),
                        anime365_series_id=COALESCE(external_user_rates.anime365_series_id,
                                                     excluded.anime365_series_id)
                """, (user_id, provider, rate_id, anime_id, status, episodes, title, series_id, timestamp,
                      score, updated))
                imported.append(rate_id)
        return imported

    def cached_shikimori_anime(self, anime_ids, *, now, max_age, require_related=False):
        """Return fresh cached Shikimori cards. Missing or stale ids are omitted."""
        now = self._now(now)
        max_age = max(0, float(max_age))
        wanted, seen = [], set()
        for value in anime_ids or ():
            text = str(value).strip()
            if text.isdigit() and text not in seen:
                wanted.append(text)
                seen.add(text)
        found = {}
        for offset in range(0, len(wanted), 900):
            batch = wanted[offset:offset + 900]
            if not batch:
                continue
            placeholders = ", ".join("?" for _ in batch)
            rows = self.db.execute(f"""
                SELECT shikimori_id, payload, fetched_at
                FROM shikimori_anime_cache WHERE shikimori_id IN ({placeholders})
            """, batch).fetchall()
            for identifier, payload, fetched_at in rows:
                try:
                    age = now - float(fetched_at)
                    item = json.loads(payload)
                except (TypeError, ValueError, json.JSONDecodeError):
                    continue
                if age > max_age or not isinstance(item, dict):
                    continue
                if require_related and not item.get("related_loaded"):
                    continue
                found[str(identifier)] = item
        return found

    def save_shikimori_anime(self, items, *, now):
        moment = self._now(now)
        with self.db:
            for item in items or ():
                if not isinstance(item, dict):
                    continue
                identifier = str(item.get("id") or "").strip()
                if not identifier.isdigit():
                    continue
                self.db.execute("""
                    INSERT INTO shikimori_anime_cache(shikimori_id, payload, fetched_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(shikimori_id) DO UPDATE SET
                        payload=excluded.payload, fetched_at=excluded.fetched_at
                """, (identifier, json.dumps(item, ensure_ascii=False), moment))

    def external_user_rates(self, user_id, provider, *, linked=None, limit=2000, offset=0):
        user_id = self._positive_id(user_id, "user_id")
        where, params = ["user_id=?", "provider=?"], [user_id, str(provider)]
        if linked is True:
            where.append("anime365_series_id IS NOT NULL")
        elif linked is False:
            where.append("anime365_series_id IS NULL")
        limit = max(1, min(5000, int(limit)))
        offset = max(0, int(offset))
        rows = self.db.execute(f"""
            SELECT external_rate_id, external_anime_id, status, episodes, title,
                   anime365_series_id, imported_at, score, rate_updated_at
            FROM external_user_rates WHERE {' AND '.join(where)}
            ORDER BY imported_at DESC, title COLLATE NOCASE LIMIT ? OFFSET ?
        """, [*params, limit, offset]).fetchall()
        return [self._external_rate(row) for row in rows]

    def external_user_rate_count(self, user_id, provider, *, linked=None):
        user_id = self._positive_id(user_id, "user_id")
        where, params = ["user_id=?", "provider=?"], [user_id, str(provider)]
        if linked is True:
            where.append("anime365_series_id IS NOT NULL")
        elif linked is False:
            where.append("anime365_series_id IS NULL")
        row = self.db.execute(f"""
            SELECT COUNT(*) FROM external_user_rates WHERE {' AND '.join(where)}
        """, params).fetchone()
        return int(row[0])

    def external_user_rate(self, user_id, provider, rate_id):
        user_id = self._positive_id(user_id, "user_id")
        row = self.db.execute("""
            SELECT external_rate_id, external_anime_id, status, episodes, title,
                   anime365_series_id, imported_at, score, rate_updated_at
            FROM external_user_rates
            WHERE user_id=? AND provider=? AND external_rate_id=?
        """, (user_id, str(provider), str(rate_id))).fetchone()
        return self._external_rate(row)

    def search_unlinked_external_user_rates(self, user_id, provider, query, limit=20):
        """Search only this user's unlinked imported titles; no upstream request."""
        user_id = self._positive_id(user_id, "user_id")
        query = str(query or "").strip()
        limit = max(1, min(50, int(limit)))
        rows = self.external_user_rates(user_id, provider, linked=False, limit=5000)
        if not query:
            return rows[:limit]
        needle = " ".join(query.casefold().split())
        matches = [row for row in rows if needle == row["external_anime_id"]
                   or needle == row["external_rate_id"]
                   or needle in " ".join(row["title"].casefold().split())]
        matches.sort(key=lambda row: (needle not in {row["external_anime_id"], row["external_rate_id"]},
                                      not row["title"].casefold().startswith(needle), row["title"].casefold()))
        return matches[:limit]

    def link_external_user_rate(self, user_id, provider, rate_id, series_id):
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        if not self.has_watchlist(user_id, series_id):
            return None
        with self.db:
            cursor = self.db.execute("""
                UPDATE external_user_rates SET anime365_series_id=?
                WHERE user_id=? AND provider=? AND external_rate_id=?
            """, (series_id, user_id, str(provider), str(rate_id)))
        return self.external_user_rate(user_id, provider, rate_id) if cursor.rowcount else None

    def replace_external_user_rate_link(self, user_id, provider, rate_id, series_id):
        """Bind one chosen provider rate to a local title without deleting history."""
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        provider, rate_id = str(provider), str(rate_id)
        if not self.has_watchlist(user_id, series_id):
            return None
        with self.db:
            self.db.execute("""
                UPDATE external_user_rates SET anime365_series_id=NULL
                WHERE user_id=? AND provider=? AND anime365_series_id=? AND external_rate_id<>?
            """, (user_id, provider, series_id, rate_id))
            cursor = self.db.execute("""
                UPDATE external_user_rates SET anime365_series_id=?
                WHERE user_id=? AND provider=? AND external_rate_id=?
            """, (series_id, user_id, provider, rate_id))
        return self.external_user_rate(user_id, provider, rate_id) if cursor.rowcount else None

    def external_user_rate_by_anime(self, user_id, provider, anime_id):
        """A list row for this Shikimori anime, whether or not it is linked to Anime365."""
        user_id = self._positive_id(user_id, "user_id")
        anime_id = str(anime_id or "").strip()
        if not anime_id:
            return None
        row = self.db.execute("""
            SELECT external_rate_id, external_anime_id, status, episodes, title,
                   anime365_series_id, imported_at, score, rate_updated_at
            FROM external_user_rates
            WHERE user_id=? AND provider=? AND external_anime_id=?
            ORDER BY imported_at DESC LIMIT 1
        """, (user_id, str(provider), anime_id)).fetchone()
        return self._external_rate(row)

    def external_rate_for_series(self, user_id, provider, series_id):
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        row = self.db.execute("""
            SELECT external_rate_id, external_anime_id, status, episodes, title,
                   anime365_series_id, imported_at, score, rate_updated_at
            FROM external_user_rates
            WHERE user_id=? AND provider=? AND anime365_series_id=?
            ORDER BY imported_at DESC LIMIT 1
        """, (user_id, str(provider), series_id)).fetchone()
        return self._external_rate(row)

    def update_external_rate_episodes(self, user_id, provider, rate_id, episodes):
        """Raise the stored count. Automatic playback must not lower it."""
        user_id = self._positive_id(user_id, "user_id")
        episodes = max(0, int(episodes))
        with self.db:
            self.db.execute("""
                UPDATE external_user_rates SET episodes=MAX(episodes, ?)
                WHERE user_id=? AND provider=? AND external_rate_id=?
            """, (episodes, user_id, str(provider), str(rate_id)))

    def apply_manual_rate(self, user_id, provider, rate_id, *, status=None, episodes=None,
                          score=None, clear_score=False):
        """Write a person's list edit exactly, including a lower episode count or a cleared score."""
        user_id = self._positive_id(user_id, "user_id")
        rate_id = str(rate_id)
        assignments, params = [], []
        if status is not None:
            assignments.append("status=?")
            params.append(str(status))
        if episodes is not None:
            assignments.append("episodes=?")
            params.append(max(0, int(episodes)))
        if clear_score:
            assignments.append("score=NULL")
        elif score is not None:
            assignments.append("score=?")
            params.append(int(score))
        if not assignments:
            return self.external_user_rate(user_id, provider, rate_id)
        params.extend((user_id, str(provider), rate_id))
        with self.db:
            self.db.execute(f"""
                UPDATE external_user_rates SET {", ".join(assignments)}
                WHERE user_id=? AND provider=? AND external_rate_id=?
            """, params)
        return self.external_user_rate(user_id, provider, rate_id)

    def delete_external_user_rate(self, user_id, provider, rate_id):
        user_id = self._positive_id(user_id, "user_id")
        with self.db:
            cursor = self.db.execute("""
                DELETE FROM external_user_rates
                WHERE user_id=? AND provider=? AND external_rate_id=?
            """, (user_id, str(provider), str(rate_id)))
        return bool(cursor.rowcount)

    def update_external_rate_status(self, user_id, provider, rate_id, status):
        user_id = self._positive_id(user_id, "user_id")
        status = str(status).strip()
        if not status:
            raise ValueError("External status is required")
        with self.db:
            cursor = self.db.execute("""
                UPDATE external_user_rates SET status=?
                WHERE user_id=? AND provider=? AND external_rate_id=?
            """, (status, user_id, str(provider), str(rate_id)))
        return bool(cursor.rowcount)

    def recommendation_profile(self, user_id):
        """Return one non-secret Shikimori profile for the recommendation worker.

        OAuth credentials intentionally stay in ``external_accounts`` and are
        never selected here.  The complete imported list is present only to
        exclude titles the user has already rated or planned to watch.
        """
        user_id = self._positive_id(user_id, "user_id")
        if not self.external_account_status(user_id, "shikimori")["connected"]:
            return None
        rows = self.db.execute("""
            SELECT external_anime_id, status, episodes, score, anime365_series_id, imported_at
            FROM external_user_rates
            WHERE user_id=? AND provider='shikimori'
            ORDER BY imported_at DESC
        """, (user_id,)).fetchall()
        excluded = self.db.execute("SELECT series_id FROM watchlist WHERE user_id=?", (user_id,)).fetchall()
        return {
            "user_id": user_id,
            "rates": [{"external_anime_id": str(row[0]), "status": str(row[1]),
                       "episodes": int(row[2]), "score": row[3],
                       "anime365_series_id": row[4], "imported_at": float(row[5])}
                      for row in rows],
            "excluded_anime365_series_ids": [int(row[0]) for row in excluded],
        }

    _RECOMMENDATION_SOURCES = frozenset({"openai", "xai"})

    def _recommendation_source(self, source):
        source = str(source or "").strip()
        if source not in self._RECOMMENDATION_SOURCES:
            raise ValueError("Unknown recommendation source")
        return source

    def _recommendation_job(self, row):
        if not row:
            return None
        keys = ("id", "user_id", "source", "state", "requested_at", "started_at", "finished_at",
                "error_code", "error_message", "api_called", "attempts", "mood_key", "mood_label",
                "mood_json")
        job = dict(zip(keys, row))
        job["api_called"] = bool(job["api_called"])
        return job

    def recommendation_job(self, job_id):
        row = self.db.execute("""
            SELECT id, user_id, source, state, requested_at, started_at, finished_at,
                   error_code, error_message, api_called, attempts, mood_key, mood_label, mood_json
            FROM recommendation_jobs WHERE id=?
        """, (int(job_id),)).fetchone()
        return self._recommendation_job(row)

    def active_recommendation_job(self, user_id, source, mood_key=None):
        user_id = self._positive_id(user_id, "user_id")
        source = self._recommendation_source(source)
        query = """
            SELECT id, user_id, source, state, requested_at, started_at, finished_at,
                   error_code, error_message, api_called, attempts, mood_key, mood_label, mood_json
            FROM recommendation_jobs
            WHERE user_id=? AND source=? AND state IN ('queued', 'running')
        """
        params = [user_id, source]
        if mood_key is not None:
            query += " AND mood_key=?"
            params.append(str(mood_key))
        query += " ORDER BY id DESC LIMIT 1"
        row = self.db.execute(query, params).fetchone()
        return self._recommendation_job(row)

    def latest_recommendation_job(self, user_id, source):
        user_id = self._positive_id(user_id, "user_id")
        source = self._recommendation_source(source)
        row = self.db.execute("""
            SELECT id, user_id, source, state, requested_at, started_at, finished_at,
                   error_code, error_message, api_called, attempts, mood_key, mood_label, mood_json
            FROM recommendation_jobs
            WHERE user_id=? AND source=?
            ORDER BY requested_at DESC, id DESC LIMIT 1
        """, (user_id, source)).fetchone()
        return self._recommendation_job(row)

    def enqueue_recommendation_job(self, user_id, source, *, now=None, mood=None):
        """Insert a queued job unless this user, source, and mood already has an active one."""
        user_id = self._positive_id(user_id, "user_id")
        source = self._recommendation_source(source)
        moment = self._now(now)
        mood = mood or {}
        mood_key = str(mood.get("key") or "any|")[:200]
        mood_label = str(mood.get("label") or "Любое")[:120]
        mood_json = str(mood.get("json") or '{"chips":["any"],"note":""}')[:500]
        with self.db:
            existing = self.db.execute("""
                SELECT id FROM recommendation_jobs
                WHERE user_id=? AND source=? AND mood_key=? AND state IN ('queued', 'running')
                ORDER BY id DESC LIMIT 1
            """, (user_id, source, mood_key)).fetchone()
            if existing:
                job_id, created = int(existing[0]), False
            else:
                try:
                    cursor = self.db.execute("""
                        INSERT INTO recommendation_jobs(
                            user_id, source, state, requested_at, api_called, attempts,
                            mood_key, mood_label, mood_json
                        ) VALUES (?, ?, 'queued', ?, 0, 0, ?, ?, ?)
                    """, (user_id, source, moment, mood_key, mood_label, mood_json))
                    job_id, created = int(cursor.lastrowid), True
                except sqlite3.IntegrityError:
                    row = self.db.execute("""
                        SELECT id FROM recommendation_jobs
                        WHERE user_id=? AND source=? AND mood_key=? AND state IN ('queued', 'running')
                        ORDER BY id DESC LIMIT 1
                    """, (user_id, source, mood_key)).fetchone()
                    job_id, created = int(row[0]), False
        return self.recommendation_job(job_id), created

    def save_recommendation_mood(self, user_id, chips, note, *, now=None):
        user_id = self._positive_id(user_id, "user_id")
        payload = json.dumps([str(chip) for chip in chips or ()][:8], ensure_ascii=False)
        text = str(note or "")[:80]
        moment = self._now(now)
        with self.db:
            self.db.execute("""
                INSERT INTO recommendation_mood_preference(user_id, chips, note, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    chips=excluded.chips, note=excluded.note, updated_at=excluded.updated_at
            """, (user_id, payload, text, moment))

    def recommendation_mood(self, user_id):
        user_id = self._positive_id(user_id, "user_id")
        row = self.db.execute(
            "SELECT chips, note FROM recommendation_mood_preference WHERE user_id=?",
            (user_id,)).fetchone()
        if not row:
            return None
        try:
            chips = json.loads(row[0])
        except (TypeError, ValueError, json.JSONDecodeError):
            chips = ["any"]
        if not isinstance(chips, list):
            chips = ["any"]
        return {"chips": [str(item) for item in chips], "note": row[1] or ""}

    def mark_recommendation_job_running(self, job_id, *, now=None):
        moment = self._now(now)
        with self.db:
            cursor = self.db.execute("""
                UPDATE recommendation_jobs
                SET state='running', started_at=?
                WHERE id=? AND state='queued' AND api_called=0
            """, (moment, int(job_id)))
        return bool(cursor.rowcount)

    def mark_recommendation_api_called(self, job_id):
        """Commit the API claim before the HTTP request so a restart cannot repeat it."""
        with self.db:
            cursor = self.db.execute("""
                UPDATE recommendation_jobs
                SET api_called=1, attempts=1
                WHERE id=? AND state='running' AND api_called=0
            """, (int(job_id),))
        return bool(cursor.rowcount)

    def mark_recommendation_retry(self, job_id):
        """Allow exactly one extra model call after a malformed response."""
        with self.db:
            cursor = self.db.execute("""
                UPDATE recommendation_jobs
                SET attempts=2
                WHERE id=? AND state='running' AND api_called=1 AND attempts=1
            """, (int(job_id),))
        return bool(cursor.rowcount)

    def requeue_recommendation_job(self, job_id):
        with self.db:
            self.db.execute("""
                UPDATE recommendation_jobs
                SET state='queued', started_at=NULL
                WHERE id=? AND api_called=0 AND state='running'
            """, (int(job_id),))

    def fail_recommendation_job(self, job_id, code, message, *, now=None):
        moment = self._now(now)
        with self.db:
            self.db.execute("""
                UPDATE recommendation_jobs
                SET state='failed', finished_at=?, error_code=?, error_message=?
                WHERE id=? AND state IN ('queued', 'running')
            """, (moment, str(code or "unavailable")[:64], str(message or "")[:300], int(job_id)))
        return self.recommendation_job(job_id)

    def unfinished_recommendation_jobs(self):
        rows = self.db.execute("""
            SELECT id, user_id, source, state, requested_at, started_at, finished_at,
                   error_code, error_message, api_called, attempts, mood_key, mood_label, mood_json
            FROM recommendation_jobs
            WHERE state IN ('queued', 'running')
            ORDER BY id ASC
        """).fetchall()
        return [self._recommendation_job(row) for row in rows]

    def recommendation_api_calls_since(self, user_id, source, since):
        user_id = self._positive_id(user_id, "user_id")
        source = self._recommendation_source(source)
        row = self.db.execute("""
            SELECT COUNT(*) FROM recommendation_jobs
            WHERE user_id=? AND source=? AND api_called=1 AND requested_at>=?
        """, (user_id, source, float(since))).fetchone()
        return int(row[0])

    def _pick_items(self, pick_ids):
        result = {pick_id: [] for pick_id in pick_ids}
        if not pick_ids:
            return result
        for offset in range(0, len(pick_ids), 900):
            batch = pick_ids[offset:offset + 900]
            placeholders = ", ".join("?" for _ in batch)
            rows = self.db.execute(f"""
                SELECT pick_id, position, shikimori_anime_id, mal_id, anime365_series_id, title,
                       year, kind, genres, poster_url, reason, franchise, interested
                FROM recommendation_pick_items
                WHERE pick_id IN ({placeholders})
                ORDER BY pick_id, position
            """, batch).fetchall()
            for row in rows:
                try:
                    genres = json.loads(row[8]) if row[8] else []
                except (TypeError, ValueError, json.JSONDecodeError):
                    genres = []
                if not isinstance(genres, list):
                    genres = []
                result.setdefault(int(row[0]), []).append({
                    "position": int(row[1]), "shikimori_anime_id": row[2], "mal_id": row[3],
                    "anime365_series_id": int(row[4]), "title": row[5], "year": row[6],
                    "kind": row[7], "genres": [str(value) for value in genres],
                    "poster_url": row[9], "reason": row[10], "franchise": row[11],
                    "interested": None if row[12] is None else bool(row[12]),
                })
        return result

    def _pick(self, row, items):
        if not row:
            return None
        pick = {"id": int(row[0]), "user_id": int(row[1]), "source": row[2], "job_id": row[3],
                "created_at": float(row[4]), "pair_rating": row[5],
                "pair_skipped": bool(row[6]), "feedback_at": row[7],
                "mood_label": row[8] or "",
                "notice": row[9] or "",
                "items": items.get(int(row[0]), [])}
        return pick

    def _load_picks(self, rows):
        items = self._pick_items([int(row[0]) for row in rows])
        return [self._pick(row, items) for row in rows]

    def complete_recommendation_job(self, job_id, user_id, source, items, *, now=None, notice=None):
        """Store the new pick and mark the job ready in one transaction."""
        user_id = self._positive_id(user_id, "user_id")
        source = self._recommendation_source(source)
        moment = self._now(now)
        notice = " ".join(str(notice or "").split())[:400]
        values, seen = [], set()
        for item in items or ():
            try:
                series_id = self._positive_id(item.get("anime365_series_id"), "anime365_series_id")
            except (AttributeError, TypeError, ValueError):
                continue
            shikimori_id = str(item.get("id") or item.get("shikimori_anime_id") or "").strip()
            title = str(item.get("title") or "").strip()[:180]
            reason = " ".join(str(item.get("reason") or "").split())[:400]
            if not shikimori_id.isdigit() or not title or not reason or shikimori_id in seen or series_id in {
                    row[3] for row in values}:
                continue
            seen.add(shikimori_id)
            genres = []
            for genre in item.get("genres") or ():
                name = genre.get("name") if isinstance(genre, dict) else genre
                name = str(name or "").strip()
                if name:
                    genres.append(name[:80])
            values.append((len(values), shikimori_id, str(item.get("mal_id") or "").strip() or None,
                           series_id, title, str(item.get("year") or "").strip()[:32] or None,
                           str(item.get("kind") or item.get("series_type") or "").strip()[:32] or None,
                           json.dumps(genres[:8], ensure_ascii=False),
                           str(item.get("poster_url") or "").strip()[:1000] or None,
                           reason, str(item.get("franchise") or "").strip()[:120] or None))
            if len(values) == 2:
                break
        with self.db:
            current = self.db.execute(
                "SELECT state FROM recommendation_jobs WHERE id=? AND user_id=? AND source=?",
                (int(job_id), user_id, source)).fetchone()
            if not current or current[0] != "running":
                return None
            mood_row = self.db.execute(
                "SELECT mood_label FROM recommendation_jobs WHERE id=?", (int(job_id),)).fetchone()
            cursor = self.db.execute("""
                INSERT INTO recommendation_picks(
                    user_id, source, job_id, created_at, pair_skipped, mood_label, notice
                ) VALUES (?, ?, ?, ?, 0, ?, ?)
            """, (user_id, source, int(job_id), moment, (mood_row[0] if mood_row else "") or "", notice))
            pick_id = int(cursor.lastrowid)
            self.db.executemany("""
                INSERT INTO recommendation_pick_items(
                    pick_id, position, shikimori_anime_id, mal_id, anime365_series_id, title, year,
                    kind, genres, poster_url, reason, franchise
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [(pick_id, *row) for row in values])
            self.db.execute("""
                UPDATE recommendation_jobs
                SET state='ready', finished_at=?, error_code=NULL, error_message=NULL
                WHERE id=? AND state='running'
            """, (moment, int(job_id)))
        return self.recommendation_pick(user_id, pick_id)

    def recommendation_pick(self, user_id, pick_id):
        user_id = self._positive_id(user_id, "user_id")
        row = self.db.execute("""
            SELECT id, user_id, source, job_id, created_at, pair_rating, pair_skipped, feedback_at,
                   mood_label, notice
            FROM recommendation_picks WHERE id=? AND user_id=?
        """, (int(pick_id), user_id)).fetchone()
        if not row:
            return None
        return self._load_picks([row])[0]

    def latest_recommendation_pick(self, user_id, source):
        user_id = self._positive_id(user_id, "user_id")
        source = self._recommendation_source(source)
        row = self.db.execute("""
            SELECT id, user_id, source, job_id, created_at, pair_rating, pair_skipped, feedback_at,
                   mood_label, notice
            FROM recommendation_picks WHERE user_id=? AND source=?
            ORDER BY created_at DESC, id DESC LIMIT 1
        """, (user_id, source)).fetchone()
        if not row:
            return None
        return self._load_picks([row])[0]

    def recommendation_history(self, user_id, source=None, *, limit=50, offset=0):
        user_id = self._positive_id(user_id, "user_id")
        limit = max(1, min(100, int(limit)))
        offset = max(0, int(offset))
        params = [user_id]
        where = "user_id=?"
        if source is not None:
            where += " AND source=?"
            params.append(self._recommendation_source(source))
        rows = self.db.execute(f"""
            SELECT id, user_id, source, job_id, created_at, pair_rating, pair_skipped, feedback_at,
                   mood_label, notice
            FROM recommendation_picks WHERE {where}
            ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?
        """, [*params, limit, offset]).fetchall()
        return self._load_picks(rows)

    def recommended_shikimori_ids(self, user_id):
        user_id = self._positive_id(user_id, "user_id")
        rows = self.db.execute("""
            SELECT DISTINCT items.shikimori_anime_id
            FROM recommendation_pick_items AS items
            JOIN recommendation_picks AS picks ON picks.id=items.pick_id
            WHERE picks.user_id=?
        """, (user_id,)).fetchall()
        return {str(row[0]) for row in rows}

    def recent_recommendation_feedback(self, user_id, limit=5):
        """Pair ratings and interest marks for the prompt. Genre weights are not stored here."""
        user_id = self._positive_id(user_id, "user_id")
        limit = max(1, min(20, int(limit)))
        rows = self.db.execute("""
            SELECT id, user_id, source, job_id, created_at, pair_rating, pair_skipped, feedback_at,
                   mood_label, notice
            FROM recommendation_picks
            WHERE user_id=? AND (pair_rating IS NOT NULL OR pair_skipped=1
                                 OR id IN (SELECT pick_id FROM recommendation_pick_items WHERE interested=1))
            ORDER BY COALESCE(feedback_at, created_at) DESC, id DESC LIMIT ?
        """, (user_id, limit)).fetchall()
        result = []
        for pick in self._load_picks(rows):
            result.append({
                "source": pick["source"], "pair_rating": pick["pair_rating"],
                "pair_skipped": pick["pair_skipped"],
                "interested_titles": [item["title"] for item in pick["items"] if item["interested"]],
                "interested_ids": [item["shikimori_anime_id"] for item in pick["items"] if item["interested"]],
            })
        return result

    def save_recommendation_feedback(self, user_id, source, pick_id, *, pair_rating=None,
                                     skipped=False, interested_ids=None, now=None):
        """Record pair feedback. This does not write genre weights."""
        user_id = self._positive_id(user_id, "user_id")
        source = self._recommendation_source(source)
        pick = self.recommendation_pick(user_id, pick_id)
        if not pick or pick["source"] != source:
            return None
        if skipped and pair_rating is not None:
            raise ValueError("Choose a rating or a skip")
        if pair_rating is not None and not 1 <= int(pair_rating) <= 10:
            raise ValueError("Pair rating must be from 1 to 10")
        moment = self._now(now)
        chosen = None
        if interested_ids is not None:
            allowed = {item["shikimori_anime_id"] for item in pick["items"]}
            chosen = []
            for value in interested_ids:
                text = str(value).strip()
                if text not in allowed or text in chosen:
                    raise ValueError("Unknown recommendation title")
                chosen.append(text)
        with self.db:
            if skipped:
                self.db.execute("""
                    UPDATE recommendation_picks
                    SET pair_skipped=1, pair_rating=NULL, feedback_at=?
                    WHERE id=? AND user_id=? AND source=?
                """, (moment, pick["id"], user_id, source))
            elif pair_rating is not None:
                self.db.execute("""
                    UPDATE recommendation_picks
                    SET pair_skipped=0, pair_rating=?, feedback_at=?
                    WHERE id=? AND user_id=? AND source=?
                """, (int(pair_rating), moment, pick["id"], user_id, source))
            elif chosen is not None:
                self.db.execute("""
                    UPDATE recommendation_picks SET feedback_at=?
                    WHERE id=? AND user_id=? AND source=?
                """, (moment, pick["id"], user_id, source))
            if chosen is not None:
                self.db.execute("""
                    UPDATE recommendation_pick_items SET interested=0 WHERE pick_id=?
                """, (pick["id"],))
                if chosen:
                    placeholders = ", ".join("?" for _ in chosen)
                    self.db.execute(f"""
                        UPDATE recommendation_pick_items SET interested=1
                        WHERE pick_id=? AND shikimori_anime_id IN ({placeholders})
                    """, (pick["id"], *chosen))
        return self.recommendation_pick(user_id, pick["id"])

    def replace_recommendation_continuations(self, user_id, items, *, now=None):
        user_id = self._positive_id(user_id, "user_id")
        moment = self._now(now)
        values, seen = [], set()
        for item in items or ():
            shikimori_id = str(item.get("shikimori_anime_id") or "").strip()
            title = str(item.get("title") or "").strip()[:180]
            after = str(item.get("after_title") or "").strip()[:180]
            caption = str(item.get("caption") or "").strip()[:300]
            if not shikimori_id.isdigit() or not title or not after or shikimori_id in seen:
                continue
            seen.add(shikimori_id)
            series_id = item.get("anime365_series_id")
            try:
                series_id = int(series_id) if series_id else None
            except (TypeError, ValueError):
                series_id = None
            values.append((user_id, shikimori_id, str(item.get("mal_id") or "").strip() or None,
                           series_id, title, str(item.get("year") or "").strip()[:32] or None,
                           str(item.get("kind") or "").strip()[:32] or None,
                           str(item.get("poster_url") or "").strip()[:1000] or None,
                           after, str(item.get("after_shikimori_anime_id") or "").strip()[:32],
                           caption, moment))
        with self.db:
            self.db.execute("DELETE FROM recommendation_continuations WHERE user_id=?", (user_id,))
            self.db.executemany("""
                INSERT INTO recommendation_continuations(
                    user_id, shikimori_anime_id, mal_id, anime365_series_id, title, year, kind,
                    poster_url, after_title, after_shikimori_anime_id, caption, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, values)
            self.db.execute("""
                INSERT INTO recommendation_continuation_state(user_id, updated_at) VALUES (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET updated_at=excluded.updated_at
            """, (user_id, moment))
        return len(values)

    def recommendation_continuations(self, user_id):
        user_id = self._positive_id(user_id, "user_id")
        rows = self.db.execute("""
            SELECT shikimori_anime_id, mal_id, anime365_series_id, title, year, kind, poster_url,
                   after_title, after_shikimori_anime_id, caption, updated_at
            FROM recommendation_continuations WHERE user_id=?
            ORDER BY year DESC, title COLLATE NOCASE
        """, (user_id,)).fetchall()
        keys = ("shikimori_anime_id", "mal_id", "anime365_series_id", "title", "year", "kind",
                "poster_url", "after_title", "after_shikimori_anime_id", "caption", "updated_at")
        return [dict(zip(keys, row)) for row in rows]

    def recommendation_continuations_updated_at(self, user_id):
        user_id = self._positive_id(user_id, "user_id")
        row = self.db.execute("""
            SELECT updated_at FROM recommendation_continuation_state WHERE user_id=?
        """, (user_id,)).fetchone()
        return float(row[0]) if row else None

    # Existing global bot settings API. Telegram's polling offset remains global.
    def get(self, name, default=""):
        row = self.db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
        return row[0] if row else default

    def set(self, name, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (name, str(value)))

    # Existing temporary-message queue API.
    def track(self, chat_id, message_id, ttl=0, created=None):
        now = time.time()
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO messages VALUES (?, ?, ?, ?)",
                            (chat_id, message_id, created or now, now + ttl))

    def due(self, all_messages=False, chat_id=None):
        query = "SELECT chat_id, message_id, created FROM messages WHERE delete_at <= ?"
        params = [float("inf") if all_messages else time.time()]
        if chat_id is not None:
            query += " AND chat_id=?"
            params.append(chat_id)
        return self.db.execute(query + " ORDER BY delete_at LIMIT 100", params).fetchall()

    def untrack(self, chat_id, message_id):
        with self.db:
            self.db.execute("DELETE FROM messages WHERE chat_id=? AND message_id=?", (chat_id, message_id))

    def retry_delete(self, chat_id, message_id, delay):
        with self.db:
            self.db.execute("UPDATE messages SET delete_at=? WHERE chat_id=? AND message_id=?",
                            (time.time() + delay, chat_id, message_id))

    # Access control. OWNER_ID is deliberately supplied by the caller rather
    # than copied into the database, so changing configuration cannot revoke it.
    def is_allowed(self, user_id, owner_id):
        user_id = self._positive_id(user_id, "user_id")
        owner_id = self._positive_id(owner_id, "owner_id")
        if user_id == owner_id:
            return True
        return self.db.execute("SELECT 1 FROM allowed_users WHERE user_id=?", (user_id,)).fetchone() is not None

    def add_allowed_user(self, user_id, owner_id=None, added_at=None):
        user_id = self._positive_id(user_id, "user_id")
        if owner_id is not None and user_id == self._positive_id(owner_id, "owner_id"):
            return False
        with self.db:
            cursor = self.db.execute("INSERT OR IGNORE INTO allowed_users(user_id, added_at) VALUES (?, ?)",
                                     (user_id, self._now(added_at)))
        return cursor.rowcount > 0

    def revoke_allowed_user(self, user_id, owner_id):
        user_id = self._positive_id(user_id, "user_id")
        if user_id == self._positive_id(owner_id, "owner_id"):
            return False
        with self.db:
            cursor = self.db.execute("DELETE FROM allowed_users WHERE user_id=?", (user_id,))
            # Revocation must also stop background Telegram delivery. Keep the
            # encrypted token and saved list so a later explicit /allow can
            # restore access without treating the account as a new user.
            self.db.execute("DELETE FROM notification_outbox WHERE user_id=?", (user_id,))
            self.db.execute("DELETE FROM watch_episode_state WHERE user_id=?", (user_id,))
            self.db.execute("UPDATE watchlist SET notifications_enabled=0, notification_baselined=0 "
                            "WHERE user_id=?", (user_id,))
        return cursor.rowcount > 0

    @staticmethod
    def _app_secret_hash(value):
        return hashlib.sha256(str(value).encode("utf-8")).hexdigest()

    @staticmethod
    def normalize_app_code(code):
        text = "".join(str(code or "").split()).upper()
        if len(text) != 8 or any(char not in _APP_CODE_ALPHABET for char in text):
            return ""
        return text

    def issue_app_pairing_code(self, user_id, now=None):
        """Create one short-lived code and invalidate this user's previous unused code."""
        user_id = self._positive_id(user_id, "user_id")
        moment = self._now(now)
        code = "".join(secrets.choice(_APP_CODE_ALPHABET) for _ in range(8))
        with self.db:
            self.db.execute("""
                UPDATE app_pairing_codes SET invalidated=1
                WHERE user_id=? AND used_at IS NULL AND invalidated=0
            """, (user_id,))
            self.db.execute("""
                INSERT INTO app_pairing_codes(user_id, code_hash, created_at, expires_at)
                VALUES (?, ?, ?, ?)
            """, (user_id, self._app_secret_hash(code), moment, moment + APP_CODE_TTL))
        return code

    def app_codes_issued_since(self, user_id, since):
        user_id = self._positive_id(user_id, "user_id")
        row = self.db.execute("""
            SELECT COUNT(*) FROM app_pairing_codes WHERE user_id=? AND created_at>=?
        """, (user_id, float(since))).fetchone()
        return int(row[0])

    def redeem_app_pairing_code(self, code, device_name, owner_id, now=None):
        """Consume one unused code and return a device token once. Failures look the same."""
        normalized = self.normalize_app_code(code)
        if not normalized:
            return None
        owner_id = self._positive_id(owner_id, "owner_id")
        moment = self._now(now)
        name = " ".join(str(device_name or "").split())[:80] or "Устройство"
        token = secrets.token_urlsafe(32)
        with self.db:
            row = self.db.execute("""
                SELECT id, user_id FROM app_pairing_codes
                WHERE code_hash=? AND used_at IS NULL AND invalidated=0 AND expires_at>?
            """, (self._app_secret_hash(normalized), moment)).fetchone()
            if row is None:
                return None
            cursor = self.db.execute("""
                UPDATE app_pairing_codes SET used_at=?
                WHERE id=? AND used_at IS NULL AND invalidated=0 AND expires_at>?
            """, (moment, row[0], moment))
            if cursor.rowcount != 1:
                return None
            user_id = int(row[1])
            if not self.is_allowed(user_id, owner_id):
                return None
            insert = self.db.execute("""
                INSERT INTO app_device_tokens(user_id, token_hash, device_name, created_at, last_used_at)
                VALUES (?, ?, ?, ?, ?)
            """, (user_id, self._app_secret_hash(token), name, moment, moment))
            device_id = int(insert.lastrowid)
        return {"token": token, "user_id": user_id, "device_id": device_id, "device_name": name}

    def user_for_app_token(self, token, now=None):
        if not isinstance(token, str) or not token or len(token) > 200:
            return None
        moment = self._now(now)
        digest = self._app_secret_hash(token)
        row = self.db.execute("""
            SELECT id, user_id FROM app_device_tokens
            WHERE token_hash=? AND revoked_at IS NULL
        """, (digest,)).fetchone()
        if row is None:
            return None
        with self.db:
            self.db.execute(
                "UPDATE app_device_tokens SET last_used_at=? WHERE id=? AND revoked_at IS NULL",
                (moment, row[0]))
        return int(row[1])

    def list_app_devices(self, user_id):
        user_id = self._positive_id(user_id, "user_id")
        rows = self.db.execute("""
            SELECT id, device_name, created_at, last_used_at
            FROM app_device_tokens
            WHERE user_id=? AND revoked_at IS NULL
            ORDER BY id
        """, (user_id,)).fetchall()
        return [{"id": row[0], "device_name": row[1], "created_at": row[2], "last_used_at": row[3]}
                for row in rows]

    def revoke_app_device(self, user_id, device_id, now=None):
        user_id = self._positive_id(user_id, "user_id")
        device_id = self._positive_id(device_id, "device_id")
        with self.db:
            cursor = self.db.execute("""
                UPDATE app_device_tokens SET revoked_at=?
                WHERE id=? AND user_id=? AND revoked_at IS NULL
            """, (self._now(now), device_id, user_id))
        return cursor.rowcount > 0

    def revoke_all_app_devices(self, user_id, now=None):
        user_id = self._positive_id(user_id, "user_id")
        with self.db:
            cursor = self.db.execute("""
                UPDATE app_device_tokens SET revoked_at=?
                WHERE user_id=? AND revoked_at IS NULL
            """, (self._now(now), user_id))
        return cursor.rowcount

    def revoke_app_token(self, token, now=None):
        if not isinstance(token, str) or not token:
            return False
        with self.db:
            cursor = self.db.execute("""
                UPDATE app_device_tokens SET revoked_at=?
                WHERE token_hash=? AND revoked_at IS NULL
            """, (self._now(now), self._app_secret_hash(token)))
        return cursor.rowcount > 0

    def list_allowed_users(self, owner_id):
        owner_id = self._positive_id(owner_id, "owner_id")
        rows = self._dicts(self.db.execute("SELECT user_id, added_at FROM allowed_users ORDER BY user_id"))
        result = [{"user_id": owner_id, "added_at": None, "is_owner": True}]
        result.extend({"user_id": row["user_id"], "added_at": row["added_at"], "is_owner": False}
                      for row in rows if row["user_id"] != owner_id)
        return sorted(result, key=lambda row: row["user_id"])

    # Short aliases keep command handlers readable.
    allow = add_allowed_user
    revoke = revoke_allowed_user
    allowed_users = list_allowed_users

    # Per-user, non-secret UI state. The old global settings row is retained
    # for compatibility and intentionally is not treated as another user's state.
    def awaiting_token(self, user_id):
        user_id = self._positive_id(user_id, "user_id")
        row = self.db.execute("SELECT awaiting_token FROM user_state WHERE user_id=?", (user_id,)).fetchone()
        return bool(row and row[0])

    def set_awaiting_token(self, user_id, awaiting):
        user_id = self._positive_id(user_id, "user_id")
        with self.db:
            self.db.execute("""
                INSERT INTO user_state(user_id, awaiting_token) VALUES (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET awaiting_token=excluded.awaiting_token
            """, (user_id, int(bool(awaiting))))

    is_awaiting_token = awaiting_token

    # Watchlist records intentionally contain only display metadata and Anime365
    # numeric IDs; neither complete API responses nor signed media URLs reach disk.
    def add_watchlist(self, user_id, series_id, title, year=None, series_type=None, added_at=None):
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        title = str(title or "Без названия")
        year = None if year is None else str(year)
        series_type = None if series_type is None else str(series_type)
        existing = self.get_watchlist(user_id, series_id)
        with self.db:
            if existing:
                self.db.execute("""
                    UPDATE watchlist
                    SET title=?, year=COALESCE(?, year), series_type=COALESCE(?, series_type)
                    WHERE user_id=? AND series_id=?
                """, (title, year, series_type, user_id, series_id))
            else:
                self.db.execute("""
                    INSERT INTO watchlist(
                        user_id, series_id, title, year, series_type, added_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                """, (user_id, series_id, title, year, series_type, self._now(added_at)))
        result = self.get_watchlist(user_id, series_id)
        result["created"] = not bool(existing)
        return result

    def get_watchlist(self, user_id, series_id):
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        columns = ", ".join(self._WATCHLIST_COLUMNS)
        row = self.db.execute(f"SELECT {columns} FROM watchlist WHERE user_id=? AND series_id=?",
                              (user_id, series_id)).fetchone()
        return self._watchlist_dict(row)

    watchlist_item = get_watchlist

    def list_watchlist(self, user_id):
        user_id = self._positive_id(user_id, "user_id")
        columns = ", ".join(self._WATCHLIST_COLUMNS)
        rows = self.db.execute(f"""
            SELECT {columns} FROM watchlist WHERE user_id=?
            ORDER BY added_at DESC, title COLLATE NOCASE, series_id
        """, (user_id,)).fetchall()
        return [self._watchlist_dict(row) for row in rows]

    watching = list_watchlist

    def has_watchlist(self, user_id, series_id):
        return self.get_watchlist(user_id, series_id) is not None

    def remove_watchlist(self, user_id, series_id):
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        with self.db:
            cursor = self.db.execute("DELETE FROM watchlist WHERE user_id=? AND series_id=?",
                                     (user_id, series_id))
        return cursor.rowcount > 0

    def update_progress(self, user_id, series_id, episode, episode_number=None):
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        episode_id, episode_number = self._episode(episode, episode_number)
        with self.db:
            cursor = self.db.execute("""
                UPDATE watchlist
                SET last_watched_episode_id=?, last_watched_episode_number=?
                WHERE user_id=? AND series_id=?
            """, (episode_id, episode_number, user_id, series_id))
        return self.get_watchlist(user_id, series_id) if cursor.rowcount else None

    def playback_progress(self, user_id, series_id):
        """Return one user's resumable position for a saved Anime365 title."""
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        row = self.db.execute("""
            SELECT episode_id, position_seconds, duration_seconds, updated_at, translation_id, quality,
                   preference_kind, preference_language, preference_studio, preference_quality
            FROM playback_progress WHERE user_id=? AND series_id=?
        """, (user_id, series_id)).fetchone()
        if row is None:
            return None
        return dict(zip(("episode_id", "position_seconds", "duration_seconds", "updated_at",
                         "translation_id", "quality", "preference_kind", "preference_language",
                         "preference_studio", "preference_quality"), row))

    def set_playback_choice(self, user_id, series_id, episode_id, translation_id, quality, now=None,
                             *, kind=None, language=None, studio=None):
        """Persist the selected source for this series, not only this episode id."""
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        episode_id = self._positive_id(episode_id, "episode_id")
        translation_id = self._positive_id(translation_id, "translation_id")
        quality = self._positive_id(quality, "quality")
        kind = str(kind or "").strip().lower()[:16] or None
        language = str(language or "").strip().lower()[:8] or None
        studio = " ".join(str(studio or "").split())[:180] or None
        timestamp = self._now(now)
        with self.db:
            if not self.has_watchlist(user_id, series_id):
                return None
            self.db.execute("""
                INSERT INTO playback_progress(
                    user_id, series_id, episode_id, position_seconds, duration_seconds,
                    updated_at, translation_id, quality, preference_kind, preference_language,
                    preference_studio, preference_quality
                ) VALUES (?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, series_id) DO UPDATE SET
                    position_seconds=CASE WHEN playback_progress.episode_id=excluded.episode_id
                        THEN playback_progress.position_seconds ELSE 0 END,
                    duration_seconds=CASE WHEN playback_progress.episode_id=excluded.episode_id
                        THEN playback_progress.duration_seconds ELSE 0 END,
                    episode_id=excluded.episode_id, updated_at=excluded.updated_at,
                    translation_id=excluded.translation_id, quality=excluded.quality,
                    preference_kind=COALESCE(excluded.preference_kind, playback_progress.preference_kind),
                    preference_language=COALESCE(excluded.preference_language, playback_progress.preference_language),
                    preference_studio=COALESCE(excluded.preference_studio, playback_progress.preference_studio),
                    preference_quality=COALESCE(excluded.preference_quality, playback_progress.preference_quality)
            """, (user_id, series_id, episode_id, timestamp, translation_id, quality,
                  kind, language, studio, quality))
        return self.playback_progress(user_id, series_id)

    def save_viewing_preference(self, user_id, series_id, *, kind, language, studio, quality,
                                episode_id=None, translation_id=None, now=None):
        """Remember a studio and quality without moving the resume point."""
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        quality = self._positive_id(quality, "quality")
        kind = str(kind or "").strip().lower()[:16] or None
        language = str(language or "").strip().lower()[:8] or None
        studio = " ".join(str(studio or "").split())[:180] or None
        if not self.has_watchlist(user_id, series_id):
            return None
        current = self.playback_progress(user_id, series_id)
        if current is None:
            if episode_id is None or translation_id is None:
                return None
            return self.set_playback_choice(
                user_id, series_id, episode_id, translation_id, quality, now,
                kind=kind, language=language, studio=studio)
        with self.db:
            self.db.execute("""
                UPDATE playback_progress
                SET preference_kind=?, preference_language=?, preference_studio=?,
                    preference_quality=?, quality=?, updated_at=?
                WHERE user_id=? AND series_id=?
            """, (kind, language, studio, quality, quality, self._now(now), user_id, series_id))
        return self.playback_progress(user_id, series_id)

    def record_playback_progress(self, user_id, series_id, episode, position_seconds,
                                 duration_seconds, episode_number=None, *, ended=False,
                                 completion_threshold=0.9, now=None):
        """Persist a bounded resume point and mirror completed episodes to v2 state.

        The caller supplies the episode number from the just-observed Anime365
        episode list.  This keeps the old bot's ``last_watched_*`` fields fully
        compatible while the Mini App stores a position inside the current episode.
        """
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        episode_id, episode_number = self._episode(episode, episode_number)
        try:
            position = max(0.0, float(position_seconds or 0))
            duration = max(0.0, float(duration_seconds or 0))
            threshold = min(1.0, max(0.0, float(completion_threshold)))
        except (TypeError, ValueError):
            raise ValueError("Playback position must be numeric") from None
        if duration and position > duration:
            position = duration
        completed = bool(ended) or (duration > 0 and position / duration >= threshold)
        timestamp = self._now(now)
        with self.db:
            if not self.has_watchlist(user_id, series_id):
                return None
            self.db.execute("""
                INSERT INTO playback_progress(
                    user_id, series_id, episode_id, position_seconds, duration_seconds,
                    updated_at, translation_id, quality
                ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL)
                ON CONFLICT(user_id, series_id) DO UPDATE SET
                    episode_id=excluded.episode_id,
                    position_seconds=excluded.position_seconds,
                    duration_seconds=excluded.duration_seconds,
                    updated_at=excluded.updated_at,
                    translation_id=CASE WHEN playback_progress.episode_id=excluded.episode_id
                        THEN playback_progress.translation_id ELSE NULL END,
                    quality=COALESCE(playback_progress.quality, excluded.quality)
            """, (user_id, series_id, episode_id, position, duration, timestamp))
            if completed:
                self.db.execute("""
                    UPDATE watchlist
                    SET last_watched_episode_id=?, last_watched_episode_number=?
                    WHERE user_id=? AND series_id=?
                """, (episode_id, episode_number, user_id, series_id))
        result = self.playback_progress(user_id, series_id)
        result["completed"] = completed
        return result

    def recent_playback(self, user_id, limit=20):
        """Return private saved titles ordered by the last received player update."""
        user_id = self._positive_id(user_id, "user_id")
        limit = max(1, min(100, int(limit)))
        columns = ", ".join(f"w.{column}" for column in self._WATCHLIST_COLUMNS)
        rows = self.db.execute(f"""
            SELECT {columns}, p.episode_id, p.position_seconds, p.duration_seconds,
                   p.updated_at, p.translation_id, p.quality, p.preference_kind,
                   p.preference_language, p.preference_studio, p.preference_quality
            FROM playback_progress AS p
            JOIN watchlist AS w ON w.user_id=p.user_id AND w.series_id=p.series_id
            WHERE p.user_id=? ORDER BY p.updated_at DESC LIMIT ?
        """, (user_id, limit)).fetchall()
        result = []
        for row in rows:
            item = self._watchlist_dict(row[:len(self._WATCHLIST_COLUMNS)])
            item["playback"] = dict(zip(
                ("episode_id", "position_seconds", "duration_seconds", "updated_at",
                 "translation_id", "quality", "preference_kind", "preference_language",
                 "preference_studio", "preference_quality"),
                row[len(self._WATCHLIST_COLUMNS):]))
            result.append(item)
        return result

    # Offline jobs persist only identifiers and lifecycle metadata.  The output
    # is an ephemeral file under MEDIA_DIR/ready-<unguessable-job-id>, never a
    # signed Anime365 URL or an access token.
    def create_download_job(self, job_id, user_id, series_id, episode_id, episode_number,
                            translation_id, quality, delivery, now=None):
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        episode_id = self._positive_id(episode_id, "episode_id")
        translation_id = self._positive_id(translation_id, "translation_id")
        quality = self._positive_id(quality, "quality")
        if delivery not in ("browser", "telegram"):
            raise ValueError("Unknown download delivery")
        if not isinstance(job_id, str) or len(job_id) < 16 or len(job_id) > 128:
            raise ValueError("Invalid download job id")
        watch = self.get_watchlist(user_id, series_id)
        if not watch:
            return None
        with self.db:
            self.db.execute("""
                INSERT INTO download_jobs(
                    id, user_id, series_id, episode_id, episode_number, translation_id,
                    quality, delivery, status, created_at, series_title
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)
            """, (job_id, user_id, series_id, episode_id, str(episode_number or "?"),
                  translation_id, quality, delivery, self._now(now), watch["title"]))
        return self.download_job(user_id, job_id)

    def download_job(self, user_id, job_id):
        user_id = self._positive_id(user_id, "user_id")
        row = self.db.execute("""
            SELECT id, user_id, series_id, episode_id, episode_number, translation_id, quality,
                   delivery, status, filename, created_at, started_at, finished_at, expires_at,
                   error_code, series_title, hidden_at
            FROM download_jobs WHERE id=? AND user_id=?
        """, (str(job_id), user_id)).fetchone()
        if row is None:
            return None
        keys = ("id", "user_id", "series_id", "episode_id", "episode_number", "translation_id",
                "quality", "delivery", "status", "filename", "created_at", "started_at",
                "finished_at", "expires_at", "error_code", "series_title", "hidden_at")
        return dict(zip(keys, row))

    def list_download_jobs(self, user_id, limit=50):
        user_id = self._positive_id(user_id, "user_id")
        limit = max(1, min(100, int(limit)))
        ids = self.db.execute("""
            SELECT id FROM download_jobs
            WHERE user_id=? AND hidden_at IS NULL ORDER BY created_at DESC LIMIT ?
        """, (user_id, limit)).fetchall()
        return [self.download_job(user_id, row[0]) for row in ids]

    def hide_finished_download_jobs(self, user_id, now=None):
        """Hide completed rows from one user's UI while retaining all history."""
        user_id = self._positive_id(user_id, "user_id")
        with self.db:
            cursor = self.db.execute("""
                UPDATE download_jobs SET hidden_at=?
                WHERE user_id=? AND hidden_at IS NULL
                  AND status IN ('ready', 'sent', 'failed', 'cancelled', 'expired')
            """, (self._now(now), user_id))
        return cursor.rowcount

    def claim_download_job(self, job_id, now=None):
        """Atomically move exactly one queued job to preparing after a restart."""
        timestamp = self._now(now)
        with self.db:
            cursor = self.db.execute("""
                UPDATE download_jobs SET status='preparing', started_at=?, error_code=NULL
                WHERE id=? AND status='queued'
            """, (timestamp, str(job_id)))
            if not cursor.rowcount:
                return None
            row = self.db.execute("SELECT user_id FROM download_jobs WHERE id=?", (str(job_id),)).fetchone()
        return self.download_job(row[0], job_id) if row else None

    def queued_download_job_ids(self):
        return [row[0] for row in self.db.execute(
            "SELECT id FROM download_jobs WHERE status='queued' ORDER BY created_at"
        ).fetchall()]

    def cancel_download_job(self, user_id, job_id, now=None):
        user_id = self._positive_id(user_id, "user_id")
        with self.db:
            cursor = self.db.execute("""
                UPDATE download_jobs SET status='cancelled', finished_at=?
                WHERE id=? AND user_id=? AND status IN ('queued', 'preparing')
            """, (self._now(now), str(job_id), user_id))
        return cursor.rowcount > 0

    def finish_download_job(self, job_id, status, *, filename=None, expires_at=None,
                            error_code=None, now=None):
        if status not in ("ready", "sent", "failed", "cancelled"):
            raise ValueError("Invalid download status")
        with self.db:
            self.db.execute("""
                UPDATE download_jobs
                SET status=?, filename=?, expires_at=?, error_code=?, finished_at=?
                WHERE id=? AND status='preparing'
            """, (status, filename, expires_at, error_code, self._now(now), str(job_id)))

    def reset_interrupted_downloads(self):
        """A process restart releases workers and makes interrupted jobs retryable."""
        with self.db:
            self.db.execute("UPDATE download_jobs SET status='queued', started_at=NULL "
                            "WHERE status='preparing'")

    def expire_download_jobs(self, now=None):
        timestamp = self._now(now)
        with self.db:
            rows = self.db.execute("""
                SELECT id, filename FROM download_jobs
                WHERE status='ready' AND expires_at IS NOT NULL AND expires_at <= ?
            """, (timestamp,)).fetchall()
            self.db.execute("""
                UPDATE download_jobs SET status='expired', filename=NULL
                WHERE status='ready' AND expires_at IS NOT NULL AND expires_at <= ?
            """, (timestamp,))
        return rows

    def update_available(self, user_id, series_id, episode, episode_number=None):
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        episode_id, episode_number = self._episode(episode, episode_number)
        with self.db:
            cursor = self.db.execute("""
                UPDATE watchlist
                SET last_available_episode_id=?, last_available_episode_number=?
                WHERE user_id=? AND series_id=?
            """, (episode_id, episode_number, user_id, series_id))
        return self.get_watchlist(user_id, series_id) if cursor.rowcount else None

    set_available = update_available

    def configure_notifications(self, user_id, series_id, enabled, mode="any", episodes=(), now=None):
        """Change a subscription and atomically establish its no-spam baseline.

        `episodes` must be the current Anime365 episode list obtained immediately
        before enabling or changing the mode. Existing episodes become baseline
        rows, so neither a restart nor a later watcher pass sends old releases.
        """
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        mode = self._mode(mode)
        enabled = bool(enabled)
        now = self._now(now)
        episodes = self._episodes(episodes)
        if not self.has_watchlist(user_id, series_id):
            return None
        latest = episodes[-1] if episodes else None
        with self.db:
            # A changed mode/disabled subscription must not deliver a stale
            # outbox item or leave an old candidate eligible.
            self.db.execute("DELETE FROM notification_outbox WHERE user_id=? AND series_id=?",
                            (user_id, series_id))
            self.db.execute("DELETE FROM watch_episode_state WHERE user_id=? AND series_id=?",
                            (user_id, series_id))
            if enabled:
                self.db.executemany("""
                    INSERT INTO watch_episode_state(
                        user_id, series_id, episode_id, episode_number, baseline, discovered_at
                    ) VALUES (?, ?, ?, ?, 1, ?)
                """, [(user_id, series_id, episode_id, number, now) for episode_id, number in episodes])
            self.db.execute("""
                UPDATE watchlist
                SET notifications_enabled=?, notification_mode=?, notification_baselined=?,
                    last_available_episode_id=COALESCE(?, last_available_episode_id),
                    last_available_episode_number=COALESCE(?, last_available_episode_number)
                WHERE user_id=? AND series_id=?
            """, (int(enabled), mode, int(enabled),
                  latest[0] if latest else None, latest[1] if latest else None, user_id, series_id))
        return self.get_watchlist(user_id, series_id)

    def notification_subscriptions(self):
        columns = ", ".join(self._WATCHLIST_COLUMNS)
        rows = self.db.execute(f"""
            SELECT {columns} FROM watchlist WHERE notifications_enabled=1
            ORDER BY series_id, user_id
        """).fetchall()
        return [self._watchlist_dict(row) for row in rows]

    subscriptions = notification_subscriptions

    def unique_notification_series(self):
        return [row[0] for row in self.db.execute("""
            SELECT DISTINCT series_id FROM watchlist
            WHERE notifications_enabled=1 ORDER BY series_id
        """).fetchall()]

    def series_to_observe(self):
        # Refresh availability for active titles even when Telegram alerts are off.
        return [row[0] for row in self.db.execute("""
            SELECT DISTINCT w.series_id FROM watchlist w
            LEFT JOIN external_user_rates r ON r.user_id=w.user_id
                AND r.provider='shikimori' AND r.anime365_series_id=w.series_id
            WHERE w.series_id < ? AND (w.notifications_enabled=1 OR
                (w.last_watched_episode_id IS NOT NULL AND
                 COALESCE(r.status, 'watching') IN ('watching', 'rewatching')))
            ORDER BY w.series_id
        """, (HENTAI_SERIES_OFFSET,))]

    def observe_episodes(self, series_id, episodes, now=None):
        """Persist one shared Anime365 episode check for every watching user.

        Newly found episodes become durable unresolved candidates. The watcher
        later filters them by translation availability; a process restart cannot
        erase that work because candidates are stored before any API request.
        """
        series_id = self._positive_id(series_id, "series_id")
        raw = [episode for episode in episodes or () if isinstance(episode, dict)]
        story = [episode for episode in raw if not is_extra_episode(episode)]
        marker = (story or raw or [None])[-1]
        episodes = self._episodes(episodes)
        now = self._now(now)
        latest = self._episode(marker) if marker else (episodes[-1] if episodes else None)
        with self.db:
            rows = self.db.execute("""
                SELECT user_id, notifications_enabled, notification_baselined,
                       last_available_episode_number
                FROM watchlist WHERE series_id=?
            """, (series_id,)).fetchall()
            new_index = episode_sort_value({"episodeFull": latest[1]}) if latest else None
            for user_id, enabled, baselined, previous_number in rows:
                if latest:
                    previous = episode_sort_value({"episodeFull": previous_number}) if previous_number else None
                    increased = previous is not None and new_index is not None and new_index > previous
                    self.db.execute("""
                        UPDATE watchlist
                        SET last_available_episode_id=?, last_available_episode_number=?,
                            unseen_release=CASE WHEN ? THEN 1 ELSE unseen_release END
                        WHERE user_id=? AND series_id=?
                    """, (latest[0], latest[1], int(increased), user_id, series_id))
                if not enabled:
                    continue
                if not baselined:
                    self.db.executemany("""
                        INSERT OR IGNORE INTO watch_episode_state(
                            user_id, series_id, episode_id, episode_number, baseline, discovered_at
                        ) VALUES (?, ?, ?, ?, 1, ?)
                    """, [(user_id, series_id, episode_id, number, now) for episode_id, number in episodes])
                    self.db.execute("""
                        UPDATE watchlist SET notification_baselined=1
                        WHERE user_id=? AND series_id=?
                    """, (user_id, series_id))
                    continue
                self.db.executemany("""
                    INSERT OR IGNORE INTO watch_episode_state(
                        user_id, series_id, episode_id, episode_number, baseline, discovered_at
                    ) VALUES (?, ?, ?, ?, 0, ?)
                """, [(user_id, series_id, episode_id, number, now) for episode_id, number in episodes])

    def notification_candidates(self, series_id, now=None):
        """Return unresolved post-baseline episodes, due for translation checks."""
        series_id = self._positive_id(series_id, "series_id")
        now = self._now(now)
        return self._dicts(self.db.execute("""
            SELECT state.user_id, state.series_id, state.episode_id, state.episode_number,
                   state.discovered_at, state.candidate_attempts AS attempts,
                   watch.title, watch.year, watch.series_type,
                   watch.notification_mode AS mode
            FROM watch_episode_state AS state
            JOIN watchlist AS watch
              ON watch.user_id=state.user_id AND watch.series_id=state.series_id
            WHERE state.series_id=?
              AND watch.notifications_enabled=1
              AND state.baseline=0
              AND state.candidate_resolved_at IS NULL
              AND state.candidate_retry_at <= ?
            ORDER BY state.episode_id, state.user_id
        """, (series_id, now)))

    def defer_notification_candidate(self, user_id, series_id, episode_id, mode, delay, now=None):
        """Keep a translation-dependent candidate durable, but rate-limit rechecks."""
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        episode_id = self._positive_id(episode_id, "episode_id")
        mode = self._mode(mode)
        retry_at = self._now(now) + max(0, float(delay))
        with self.db:
            cursor = self.db.execute("""
                UPDATE watch_episode_state AS state
                SET candidate_retry_at=?, candidate_attempts=candidate_attempts+1
                WHERE state.user_id=? AND state.series_id=? AND state.episode_id=?
                  AND state.baseline=0 AND state.candidate_resolved_at IS NULL
                  AND EXISTS (
                    SELECT 1 FROM watchlist
                    WHERE user_id=state.user_id AND series_id=state.series_id
                      AND notifications_enabled=1 AND notification_mode=?
                  )
            """, (retry_at, user_id, series_id, episode_id, mode))
        return cursor.rowcount > 0

    def discard_notification_candidate(self, user_id, series_id, episode_id, mode, now=None):
        """Resolve an obsolete candidate without creating an outbox message."""
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        episode_id = self._positive_id(episode_id, "episode_id")
        mode = self._mode(mode)
        with self.db:
            cursor = self.db.execute("""
                UPDATE watch_episode_state AS state
                SET candidate_resolved_at=?
                WHERE state.user_id=? AND state.series_id=? AND state.episode_id=?
                  AND state.candidate_resolved_at IS NULL
                  AND EXISTS (
                    SELECT 1 FROM watchlist
                    WHERE user_id=state.user_id AND series_id=state.series_id
                      AND notification_mode=?
                  )
            """, (self._now(now), user_id, series_id, episode_id, mode))
        return cursor.rowcount > 0

    def queue_notification(self, user_id, series_id, episode_id, mode, now=None):
        """Atomically claim an eligible candidate and put it in the durable outbox."""
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        episode_id = self._positive_id(episode_id, "episode_id")
        mode = self._mode(mode)
        now = self._now(now)
        with self.db:
            row = self.db.execute("""
                SELECT state.episode_number
                FROM watch_episode_state AS state
                JOIN watchlist AS watch
                  ON watch.user_id=state.user_id AND watch.series_id=state.series_id
                WHERE state.user_id=? AND state.series_id=? AND state.episode_id=?
                  AND state.baseline=0 AND state.candidate_resolved_at IS NULL
                  AND watch.notifications_enabled=1 AND watch.notification_mode=?
            """, (user_id, series_id, episode_id, mode)).fetchone()
            if not row:
                return False
            cursor = self.db.execute("""
                INSERT OR IGNORE INTO notification_outbox(
                    user_id, series_id, episode_id, episode_number, mode, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (user_id, series_id, episode_id, row[0], mode, now))
            self.db.execute("""
                UPDATE watch_episode_state SET candidate_resolved_at=?
                WHERE user_id=? AND series_id=? AND episode_id=?
            """, (now, user_id, series_id, episode_id))
        return cursor.rowcount > 0

    def pending_notifications(self, now=None):
        """Outbox rows that can be sent now. They are never temporary menus."""
        now = self._now(now)
        return self._dicts(self.db.execute("""
            SELECT outbox.user_id, outbox.series_id, outbox.episode_id, outbox.episode_number,
                   outbox.mode, outbox.created_at, outbox.retry_at, outbox.attempts,
                   watch.title, watch.year, watch.series_type
            FROM notification_outbox AS outbox
            JOIN watchlist AS watch
              ON watch.user_id=outbox.user_id AND watch.series_id=outbox.series_id
            WHERE outbox.sent_at IS NULL AND outbox.retry_at <= ?
              AND watch.notifications_enabled=1 AND watch.notification_mode=outbox.mode
            ORDER BY outbox.created_at, outbox.user_id
        """, (now,)))

    def mark_notification_sent(self, user_id, series_id, episode_id, mode, now=None):
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        episode_id = self._positive_id(episode_id, "episode_id")
        mode = self._mode(mode)
        now = self._now(now)
        with self.db:
            row = self.db.execute("""
                SELECT episode_number FROM notification_outbox
                WHERE user_id=? AND series_id=? AND episode_id=? AND mode=? AND sent_at IS NULL
            """, (user_id, series_id, episode_id, mode)).fetchone()
            if not row:
                return False
            self.db.execute("""
                UPDATE notification_outbox SET sent_at=?
                WHERE user_id=? AND series_id=? AND episode_id=? AND mode=? AND sent_at IS NULL
            """, (now, user_id, series_id, episode_id, mode))
            self.db.execute("""
                UPDATE watchlist
                SET last_notified_episode_id=?, last_notified_episode_number=?
                WHERE user_id=? AND series_id=?
            """, (episode_id, row[0], user_id, series_id))
        return True

    def retry_notification(self, user_id, series_id, episode_id, mode, delay, now=None):
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        episode_id = self._positive_id(episode_id, "episode_id")
        mode = self._mode(mode)
        retry_at = self._now(now) + max(0, float(delay))
        with self.db:
            cursor = self.db.execute("""
                UPDATE notification_outbox
                SET attempts=attempts+1, retry_at=?
                WHERE user_id=? AND series_id=? AND episode_id=? AND mode=? AND sent_at IS NULL
            """, (retry_at, user_id, series_id, episode_id, mode))
        return cursor.rowcount > 0

    record_notification_failure = retry_notification

    def discard_notification(self, user_id, series_id, episode_id, mode):
        """Drop an unsent notification whose recipient no longer has access."""
        user_id = self._positive_id(user_id, "user_id")
        series_id = self._positive_id(series_id, "series_id")
        episode_id = self._positive_id(episode_id, "episode_id")
        mode = self._mode(mode)
        with self.db:
            cursor = self.db.execute("""
                DELETE FROM notification_outbox
                WHERE user_id=? AND series_id=? AND episode_id=? AND mode=? AND sent_at IS NULL
            """, (user_id, series_id, episode_id, mode))
        return cursor.rowcount > 0
