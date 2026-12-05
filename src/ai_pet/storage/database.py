"""SQLite database connection management and schema initialization.

This module is strictly headless and must NEVER import PySide6 or any GUI library.
"""

from __future__ import annotations

from collections.abc import Iterator
import contextlib
from pathlib import Path
import sqlite3
from typing import Self

_V1_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS pet_profile (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL DEFAULT '棉花糖',
        species TEXT NOT NULL DEFAULT 'pomeranian',
        level INTEGER NOT NULL DEFAULT 1,
        xp INTEGER NOT NULL DEFAULT 0,
        energy INTEGER NOT NULL DEFAULT 80,
        mood INTEGER NOT NULL DEFAULT 80,
        affinity INTEGER NOT NULL DEFAULT 0,
        trait_coder INTEGER NOT NULL DEFAULT 0,
        trait_scholar INTEGER NOT NULL DEFAULT 0,
        trait_organizer INTEGER NOT NULL DEFAULT 0,
        active_accessories_json TEXT NOT NULL DEFAULT '[]',
        last_tick_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS conversations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        emotion TEXT NOT NULL DEFAULT 'neutral',
        tool_calls_json TEXT,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS memories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        category TEXT NOT NULL DEFAULT 'preference',
        content TEXT NOT NULL,
        importance INTEGER NOT NULL DEFAULT 1,
        is_active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS todos_reminders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        kind TEXT NOT NULL DEFAULT 'todo',
        status TEXT NOT NULL DEFAULT 'pending',
        due_at TEXT,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS activity_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_type TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        xp_delta INTEGER NOT NULL DEFAULT 0,
        mood_delta INTEGER NOT NULL DEFAULT 0,
        energy_delta INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_memories_active_importance
    ON memories (is_active, importance DESC, id DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_todos_status_due
    ON todos_reminders (status, due_at)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_activity_logs_created
    ON activity_logs (id DESC)
    """,
)

_V2_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS app_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
)

CURRENT_SCHEMA_VERSION = 2

_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (1, _V1_SCHEMA_STATEMENTS),
    (2, _V2_SCHEMA_STATEMENTS),
)


class Database:
    """Manages the local SQLite database lifecycle, WAL mode, and transactions."""

    def __init__(self, db_path: str | Path = "data/pet.db") -> None:
        self._raw_path = str(db_path)
        self._is_memory = self._raw_path == ":memory:"
        self._db_path: Path | None = None if self._is_memory else Path(db_path)
        self._conn: sqlite3.Connection | None = None

    @property
    def path(self) -> Path | None:
        """Filesystem path to the SQLite file, or None for `:memory:`."""
        return self._db_path

    def connect(self) -> sqlite3.Connection:
        """Return an active SQLite connection configured with Row factory and WAL mode."""
        if self._conn is not None:
            return self._conn

        if self._db_path is not None:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            target = str(self._db_path)
        else:
            target = ":memory:"

        conn = sqlite3.connect(target, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        if not self._is_memory:
            conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        self._conn = conn
        return conn

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Execute a block inside a managed SQLite transaction."""
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def get_schema_version(self) -> int:
        """Return the SQLite `PRAGMA user_version` integer."""
        conn = self.connect()
        row = conn.execute("PRAGMA user_version;").fetchone()
        if row is None:
            return 0
        return int(row[0])

    def initialize(self) -> None:
        """Create parent directories (if needed) and run idempotent schema migrations."""
        with self.transaction() as conn:
            row = conn.execute("PRAGMA user_version;").fetchone()
            current_version = int(row[0]) if row is not None else 0

            for target_version, statements in _MIGRATIONS:
                if current_version < target_version:
                    for statement in statements:
                        conn.execute(statement)
                    conn.execute(f"PRAGMA user_version = {int(target_version)};")
                    current_version = target_version

            # Safety guard: ensure all current tables exist even if an external tool touched user_version
            if current_version >= CURRENT_SCHEMA_VERSION:
                for _ver, statements in _MIGRATIONS:
                    for statement in statements:
                        conn.execute(statement)

    def close(self) -> None:
        """Close the active SQLite connection cleanly."""
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    def __enter__(self) -> Self:
        self.initialize()
        return self

    def __exit__(self, _exc_type: object, _exc: object, _tb: object) -> None:
        self.close()


__all__ = ["CURRENT_SCHEMA_VERSION", "Database"]
