"""Domain dataclasses and parameterized SQLite repositories (SDD §5.1).

This module is strictly headless and must NEVER import PySide6 or any GUI library.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import math
import re
import sqlite3

from ai_pet.storage.database import Database

_VALID_TODO_KINDS = frozenset({"todo", "reminder", "pomodoro"})


def _now() -> datetime:
    return datetime.now()


def _to_iso(value: datetime | str) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _from_iso(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def _from_optional_iso(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    return _from_iso(value)


def _is_due(due_at: datetime, ref_now: datetime) -> bool:
    """Compare two datetimes safely even if one is aware and the other is naive."""
    if (due_at.tzinfo is None) == (ref_now.tzinfo is None):
        return due_at <= ref_now
    norm_due = (
        due_at.astimezone().replace(tzinfo=None) if due_at.tzinfo is not None else due_at
    )
    norm_now = (
        ref_now.astimezone().replace(tzinfo=None) if ref_now.tzinfo is not None else ref_now
    )
    return norm_due <= norm_now


def _clamp(value: int, low: int = 0, high: int = 100) -> int:
    return max(low, min(high, int(value)))


@dataclass
class PetProfile:
    """Persistent state of the desktop pet (`pet_profile` table)."""

    id: int = 1
    name: str = "棉花糖"
    species: str = "pomeranian"
    level: int = 1
    xp: int = 0
    energy: int = 80
    mood: int = 80
    affinity: int = 0
    trait_coder: int = 0
    trait_scholar: int = 0
    trait_organizer: int = 0
    active_accessories_json: str = "[]"
    last_tick_at: datetime = field(default_factory=_now)
    updated_at: datetime = field(default_factory=_now)


@dataclass(frozen=True, slots=True)
class ConversationRecord:
    """Stored chat turn (`conversations` table)."""

    id: int
    role: str
    content: str
    emotion: str = "neutral"
    tool_calls_json: str | None = None
    created_at: datetime = field(default_factory=_now)


@dataclass(frozen=True, slots=True)
class MemoryRecord:
    """Long-term user preference or fact (`memories` table)."""

    id: int
    category: str
    content: str
    importance: int = 1
    is_active: bool = True
    created_at: datetime = field(default_factory=_now)


@dataclass(frozen=True, slots=True)
class TodoReminderRecord:
    """Todo item, reminder, or Pomodoro session (`todos_reminders` table)."""

    id: int
    title: str
    kind: str = "todo"
    status: str = "pending"
    due_at: datetime | None = None
    created_at: datetime = field(default_factory=_now)


@dataclass(frozen=True, slots=True)
class ActivityLogRecord:
    """Audit record of nurturing interactions and stat deltas (`activity_logs` table)."""

    id: int
    event_type: str
    detail: str = ""
    xp_delta: int = 0
    mood_delta: int = 0
    energy_delta: int = 0
    created_at: datetime = field(default_factory=_now)


@dataclass(frozen=True, slots=True)
class DailySummary:
    """Aggregated daily companion metrics and consecutive active streak."""

    date_str: str
    today_focus_minutes: int = 0
    today_pomodoros: int = 0
    today_interactions: int = 0
    streak_days: int = 0


_POMODORO_MIN_RE = re.compile(r"(?:^|\b)(\d+)\s*(?:m\b|分鐘)", re.IGNORECASE)
_PASSIVE_ACTIVITY_TYPES = frozenset({"offline_decay", "decay_tick"})


def _parse_pomodoro_minutes(detail: str) -> int:
    match = _POMODORO_MIN_RE.search(detail or "")
    if match:
        try:
            return max(1, int(match.group(1)))
        except ValueError:
            pass
    return 25


class PetProfileRepository:
    """CRUD repository for the singleton `pet_profile` table."""

    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _row_to_profile(row: sqlite3.Row) -> PetProfile:
        return PetProfile(
            id=int(row["id"]),
            name=str(row["name"]),
            species=str(row["species"]),
            level=int(row["level"]),
            xp=int(row["xp"]),
            energy=int(row["energy"]),
            mood=int(row["mood"]),
            affinity=int(row["affinity"]),
            trait_coder=int(row["trait_coder"]),
            trait_scholar=int(row["trait_scholar"]),
            trait_organizer=int(row["trait_organizer"]),
            active_accessories_json=str(row["active_accessories_json"]),
            last_tick_at=_from_iso(row["last_tick_at"]),
            updated_at=_from_iso(row["updated_at"]),
        )

    def get_or_create(
        self,
        name: str = "棉花糖",
        species: str = "pomeranian",
    ) -> PetProfile:
        """Load the existing profile (id=1) or create it with SDD §4.2 defaults."""
        with self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM pet_profile WHERE id = ?", (1,)).fetchone()
            if row is not None:
                return self._row_to_profile(row)

            now = _now()
            now_iso = _to_iso(now)
            conn.execute(
                """
                INSERT INTO pet_profile (
                    id, name, species, level, xp, energy, mood, affinity,
                    trait_coder, trait_scholar, trait_organizer,
                    active_accessories_json, last_tick_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    1,
                    name,
                    species,
                    1,
                    0,
                    80,
                    80,
                    0,
                    0,
                    0,
                    0,
                    "[]",
                    now_iso,
                    now_iso,
                ),
            )
            return PetProfile(
                id=1,
                name=name,
                species=species,
                level=1,
                xp=0,
                energy=80,
                mood=80,
                affinity=0,
                trait_coder=0,
                trait_scholar=0,
                trait_organizer=0,
                active_accessories_json="[]",
                last_tick_at=now,
                updated_at=now,
            )

    def save(self, profile: PetProfile) -> PetProfile:
        """Persist profile changes with stat clamping and updated timestamp."""
        profile.level = max(1, int(profile.level))
        profile.xp = max(0, int(profile.xp))
        profile.energy = _clamp(profile.energy, 0, 100)
        profile.mood = _clamp(profile.mood, 0, 100)
        profile.affinity = max(0, int(profile.affinity))
        profile.trait_coder = max(0, int(profile.trait_coder))
        profile.trait_scholar = max(0, int(profile.trait_scholar))
        profile.trait_organizer = max(0, int(profile.trait_organizer))
        profile.updated_at = _now()

        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO pet_profile (
                    id, name, species, level, xp, energy, mood, affinity,
                    trait_coder, trait_scholar, trait_organizer,
                    active_accessories_json, last_tick_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    species = excluded.species,
                    level = excluded.level,
                    xp = excluded.xp,
                    energy = excluded.energy,
                    mood = excluded.mood,
                    affinity = excluded.affinity,
                    trait_coder = excluded.trait_coder,
                    trait_scholar = excluded.trait_scholar,
                    trait_organizer = excluded.trait_organizer,
                    active_accessories_json = excluded.active_accessories_json,
                    last_tick_at = excluded.last_tick_at,
                    updated_at = excluded.updated_at
                """,
                (
                    profile.id,
                    profile.name,
                    profile.species,
                    profile.level,
                    profile.xp,
                    profile.energy,
                    profile.mood,
                    profile.affinity,
                    profile.trait_coder,
                    profile.trait_scholar,
                    profile.trait_organizer,
                    profile.active_accessories_json,
                    _to_iso(profile.last_tick_at),
                    _to_iso(profile.updated_at),
                ),
            )
        return profile


class ConversationRepository:
    """CRUD repository for short-term chat history (`conversations` table)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> ConversationRecord:
        return ConversationRecord(
            id=int(row["id"]),
            role=str(row["role"]),
            content=str(row["content"]),
            emotion=str(row["emotion"]),
            tool_calls_json=(
                str(row["tool_calls_json"]) if row["tool_calls_json"] is not None else None
            ),
            created_at=_from_iso(row["created_at"]),
        )

    def add(
        self,
        role: str,
        content: str,
        emotion: str = "neutral",
        tool_calls_json: str | None = None,
    ) -> ConversationRecord:
        """Append a conversation message and return the stored record."""
        created_at = _now()
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO conversations (role, content, emotion, tool_calls_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (role, content, emotion, tool_calls_json, _to_iso(created_at)),
            )
            record_id = int(cursor.lastrowid or 0)
        return ConversationRecord(
            id=record_id,
            role=role,
            content=content,
            emotion=emotion,
            tool_calls_json=tool_calls_json,
            created_at=created_at,
        )

    def list_recent(self, limit: int = 24) -> list[ConversationRecord]:
        """Return up to `limit` most recent messages in oldest-to-newest order."""
        resolved_limit = max(0, int(limit))
        if resolved_limit == 0:
            return []
        conn = self._db.connect()
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT * FROM conversations
                ORDER BY id DESC
                LIMIT ?
            )
            ORDER BY id ASC
            """,
            (resolved_limit,),
        ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def clear(self) -> None:
        """Delete all stored conversation turns."""
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM conversations")


class MemoryRepository:
    """CRUD repository for long-term memories (`memories` table)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> MemoryRecord:
        return MemoryRecord(
            id=int(row["id"]),
            category=str(row["category"]),
            content=str(row["content"]),
            importance=int(row["importance"]),
            is_active=bool(row["is_active"]),
            created_at=_from_iso(row["created_at"]),
        )

    @staticmethod
    def _has_active_content(
        conn: sqlite3.Connection,
        normalized: str,
        *,
        exclude_id: int | None = None,
    ) -> bool:
        if exclude_id is None:
            rows = conn.execute("SELECT content FROM memories WHERE is_active = 1").fetchall()
        else:
            rows = conn.execute(
                "SELECT content FROM memories WHERE is_active = 1 AND id != ?",
                (exclude_id,),
            ).fetchall()
        return any(str(row["content"]).strip().casefold() == normalized for row in rows)

    def add(
        self,
        content: str,
        category: str = "preference",
        importance: int = 1,
    ) -> MemoryRecord | None:
        """Add an active memory if non-empty and not a case-insensitive active duplicate."""
        cleaned = content.strip()
        if not cleaned:
            return None

        normalized = cleaned.casefold()
        resolved_importance = max(1, int(importance))
        created_at = _now()

        with self._db.transaction() as conn:
            if self._has_active_content(conn, normalized):
                return None

            cursor = conn.execute(
                """
                INSERT INTO memories (category, content, importance, is_active, created_at)
                VALUES (?, ?, ?, 1, ?)
                """,
                (category, cleaned, resolved_importance, _to_iso(created_at)),
            )
            record_id = int(cursor.lastrowid or 0)

        return MemoryRecord(
            id=record_id,
            category=category,
            content=cleaned,
            importance=resolved_importance,
            is_active=True,
            created_at=created_at,
        )

    def list_active(self, limit: int = 20, query: str = "") -> list[MemoryRecord]:
        """Return active memories ordered by highest importance, then newest first."""
        resolved_limit = max(0, int(limit))
        if resolved_limit == 0:
            return []
        conn = self._db.connect()
        cleaned_query = (query or "").strip()
        if cleaned_query:
            pattern = f"%{cleaned_query}%"
            rows = conn.execute(
                """
                SELECT * FROM memories
                WHERE is_active = 1
                  AND (LOWER(content) LIKE LOWER(?) OR LOWER(category) LIKE LOWER(?))
                ORDER BY importance DESC, id DESC
                LIMIT ?
                """,
                (pattern, pattern, resolved_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM memories
                WHERE is_active = 1
                ORDER BY importance DESC, id DESC
                LIMIT ?
                """,
                (resolved_limit,),
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def update(
        self,
        memory_id: int,
        content: str,
        *,
        category: str | None = None,
        importance: int | None = None,
    ) -> MemoryRecord | None:
        """Update an active memory entry's content, category, and/or importance."""
        cleaned = content.strip()
        if not cleaned:
            return None
        normalized = cleaned.casefold()
        target_id = int(memory_id)

        with self._db.transaction() as conn:
            current_row = conn.execute(
                "SELECT * FROM memories WHERE id = ? AND is_active = 1",
                (target_id,),
            ).fetchone()
            if current_row is None:
                return None

            # Reject duplicates against other active memories
            if self._has_active_content(conn, normalized, exclude_id=target_id):
                return None

            new_category = (
                category.strip()
                if category is not None and category.strip()
                else str(current_row["category"])
            )
            new_importance = (
                max(1, min(10, int(importance)))
                if importance is not None
                else int(current_row["importance"])
            )

            conn.execute(
                """
                UPDATE memories
                SET content = ?, category = ?, importance = ?
                WHERE id = ? AND is_active = 1
                """,
                (cleaned, new_category, new_importance, target_id),
            )
            updated_row = conn.execute(
                "SELECT * FROM memories WHERE id = ?",
                (target_id,),
            ).fetchone()

        return self._row_to_record(updated_row) if updated_row is not None else None

    def deactivate(self, memory_id: int) -> bool:
        """Soft-delete a memory entry by setting `is_active = 0`."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE memories SET is_active = 0 WHERE id = ? AND is_active = 1",
                (int(memory_id),),
            )
            return cursor.rowcount > 0


class TodoRepository:
    """CRUD repository for todos, reminders, and Pomodoro timers (`todos_reminders`)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> TodoReminderRecord:
        return TodoReminderRecord(
            id=int(row["id"]),
            title=str(row["title"]),
            kind=str(row["kind"]),
            status=str(row["status"]),
            due_at=_from_optional_iso(row["due_at"]),
            created_at=_from_iso(row["created_at"]),
        )

    def create(
        self,
        title: str,
        kind: str = "todo",
        due_at: datetime | None = None,
    ) -> TodoReminderRecord:
        """Insert a new pending todo, reminder, or pomodoro item."""
        cleaned_title = title.strip()
        if not cleaned_title:
            raise ValueError("Todo title cannot be empty")
        if kind not in _VALID_TODO_KINDS:
            raise ValueError(f"Invalid todo kind {kind!r}; expected one of {sorted(_VALID_TODO_KINDS)}")

        created_at = _now()
        due_iso = _to_iso(due_at) if due_at is not None else None
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO todos_reminders (title, kind, status, due_at, created_at)
                VALUES (?, ?, 'pending', ?, ?)
                """,
                (cleaned_title, kind, due_iso, _to_iso(created_at)),
            )
            record_id = int(cursor.lastrowid or 0)

        return TodoReminderRecord(
            id=record_id,
            title=cleaned_title,
            kind=kind,
            status="pending",
            due_at=due_at,
            created_at=created_at,
        )

    @classmethod
    def _fetch_by_id(
        cls,
        conn: sqlite3.Connection,
        todo_id: int,
    ) -> TodoReminderRecord | None:
        row = conn.execute(
            "SELECT * FROM todos_reminders WHERE id = ?",
            (int(todo_id),),
        ).fetchone()
        return cls._row_to_record(row) if row is not None else None

    def get(self, todo_id: int) -> TodoReminderRecord | None:
        """Fetch a single todo/reminder record by ID."""
        return self._fetch_by_id(self._db.connect(), todo_id)

    def list_all(self, status: str | None = None) -> list[TodoReminderRecord]:
        """List todos/reminders optionally filtered by status."""
        conn = self._db.connect()
        if status is not None:
            rows = conn.execute(
                """
                SELECT * FROM todos_reminders
                WHERE status = ?
                ORDER BY
                    CASE WHEN due_at IS NULL THEN 1 ELSE 0 END ASC,
                    due_at ASC,
                    id DESC
                """,
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM todos_reminders
                ORDER BY
                    CASE WHEN status = 'pending' THEN 0 ELSE 1 END ASC,
                    CASE WHEN due_at IS NULL THEN 1 ELSE 0 END ASC,
                    due_at ASC,
                    id DESC
                """
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def list_due_reminders(self, now: datetime | None = None) -> list[TodoReminderRecord]:
        """Return pending reminders/pomodoros whose `due_at <= now`."""
        ref_now = now if now is not None else _now()
        conn = self._db.connect()
        rows = conn.execute(
            """
            SELECT * FROM todos_reminders
            WHERE status = 'pending'
              AND due_at IS NOT NULL
              AND kind IN ('reminder', 'pomodoro')
            ORDER BY due_at ASC, id ASC
            """
        ).fetchall()
        due_records: list[TodoReminderRecord] = []
        for row in rows:
            record = self._row_to_record(row)
            if record.due_at is not None and _is_due(record.due_at, ref_now):
                due_records.append(record)
        return due_records

    def mark_done(self, todo_id: int) -> TodoReminderRecord | None:
        """Mark a todo/reminder as `done` and return the updated record, or None if missing."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE todos_reminders SET status = 'done' WHERE id = ?",
                (int(todo_id),),
            )
            if cursor.rowcount == 0:
                return None
            return self._fetch_by_id(conn, todo_id)

    def reschedule(
        self,
        todo_id: int,
        due_at: datetime,
        *,
        kind: str | None = None,
    ) -> TodoReminderRecord | None:
        """Reset a todo/reminder to pending with a new due_at (and optional kind)."""
        if kind is not None and kind not in _VALID_TODO_KINDS:
            raise ValueError(
                f"Invalid todo kind {kind!r}; expected one of {sorted(_VALID_TODO_KINDS)}"
            )

        due_iso = _to_iso(due_at)
        with self._db.transaction() as conn:
            if kind is not None:
                cursor = conn.execute(
                    """
                    UPDATE todos_reminders
                    SET status = 'pending', due_at = ?, kind = ?
                    WHERE id = ?
                    """,
                    (due_iso, kind, int(todo_id)),
                )
            else:
                cursor = conn.execute(
                    """
                    UPDATE todos_reminders
                    SET status = 'pending', due_at = ?
                    WHERE id = ?
                    """,
                    (due_iso, int(todo_id)),
                )
            if cursor.rowcount == 0:
                return None
            return self._fetch_by_id(conn, todo_id)

    def delete(self, todo_id: int) -> bool:
        """Delete a todo/reminder by ID. Returns True if a row was removed."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM todos_reminders WHERE id = ?",
                (int(todo_id),),
            )
            return cursor.rowcount > 0


class ActivityLogRepository:
    """CRUD repository for nurturing activity logs (`activity_logs` table)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> ActivityLogRecord:
        return ActivityLogRecord(
            id=int(row["id"]),
            event_type=str(row["event_type"]),
            detail=str(row["detail"]),
            xp_delta=int(row["xp_delta"]),
            mood_delta=int(row["mood_delta"]),
            energy_delta=int(row["energy_delta"]),
            created_at=_from_iso(row["created_at"]),
        )

    def add(
        self,
        event_type: str,
        detail: str = "",
        xp_delta: int = 0,
        mood_delta: int = 0,
        energy_delta: int = 0,
        *,
        created_at: datetime | None = None,
    ) -> ActivityLogRecord:
        """Insert a new activity log entry and return the stored record."""
        recorded_at = created_at if created_at is not None else _now()
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO activity_logs (
                    event_type, detail, xp_delta, mood_delta, energy_delta, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    event_type,
                    detail,
                    int(xp_delta),
                    int(mood_delta),
                    int(energy_delta),
                    _to_iso(recorded_at),
                ),
            )
            record_id = int(cursor.lastrowid or 0)

        return ActivityLogRecord(
            id=record_id,
            event_type=event_type,
            detail=detail,
            xp_delta=int(xp_delta),
            mood_delta=int(mood_delta),
            energy_delta=int(energy_delta),
            created_at=recorded_at,
        )

    def list_recent(self, limit: int = 50) -> list[ActivityLogRecord]:
        """Return up to `limit` most recent activity log entries (newest first)."""
        resolved_limit = max(0, int(limit))
        if resolved_limit == 0:
            return []
        conn = self._db.connect()
        rows = conn.execute(
            """
            SELECT * FROM activity_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            (resolved_limit,),
        ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def get_daily_summary(self, today: date | None = None) -> DailySummary:
        """Aggregate today's focus/interactions and consecutive active companion streak."""
        ref_today = today if today is not None else _now().date()
        conn = self._db.connect()
        rows = conn.execute(
            """
            SELECT event_type, detail, created_at
            FROM activity_logs
            WHERE event_type NOT IN ('offline_decay', 'decay_tick')
            ORDER BY id DESC
            """
        ).fetchall()

        active_dates: set[date] = set()
        today_pomodoros = 0
        today_focus_minutes = 0
        today_interactions = 0

        for row in rows:
            event_type = str(row["event_type"])
            if event_type in _PASSIVE_ACTIVITY_TYPES:
                continue
            try:
                log_dt = _from_iso(row["created_at"])
            except ValueError:
                continue
            log_day = log_dt.date()
            active_dates.add(log_day)
            if log_day == ref_today:
                today_interactions += 1
                if event_type == "pomodoro":
                    today_pomodoros += 1
                    today_focus_minutes += _parse_pomodoro_minutes(str(row["detail"]))

        streak_days = 0
        if ref_today in active_dates:
            cursor_day = ref_today
        elif (ref_today - timedelta(days=1)) in active_dates:
            cursor_day = ref_today - timedelta(days=1)
        else:
            cursor_day = None

        while cursor_day is not None and cursor_day in active_dates:
            streak_days += 1
            cursor_day -= timedelta(days=1)

        return DailySummary(
            date_str=ref_today.isoformat(),
            today_focus_minutes=today_focus_minutes,
            today_pomodoros=today_pomodoros,
            today_interactions=today_interactions,
            streak_days=streak_days,
        )

    def get_today_event_counts(self, today: date | None = None) -> dict[str, int]:
        """Count non-passive activity events recorded on `today` grouped by `event_type`."""
        ref_today = today if today is not None else _now().date()
        # Use ISO lower-bound window (minus 1 day margin for TZ-aware ISO offsets) to avoid full-table scans
        lower_bound_iso = (ref_today - timedelta(days=1)).isoformat()
        conn = self._db.connect()
        rows = conn.execute(
            """
            SELECT event_type, created_at
            FROM activity_logs
            WHERE created_at >= ?
              AND event_type NOT IN ('offline_decay', 'decay_tick')
            ORDER BY id DESC
            """,
            (lower_bound_iso,),
        ).fetchall()

        counts: dict[str, int] = {}
        for row in rows:
            event_type = str(row["event_type"])
            if event_type in _PASSIVE_ACTIVITY_TYPES:
                continue
            try:
                log_day = _from_iso(row["created_at"]).date()
            except ValueError:
                continue
            if log_day == ref_today:
                counts[event_type] = counts.get(event_type, 0) + 1
        return counts


class SettingsRepository:
    """Key-value repository for persisted runtime preferences (`app_settings` table)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def get(self, key: str, default: str | None = None) -> str | None:
        """Return the stored string value for `key`, or `default` if absent."""
        cleaned_key = str(key).strip()
        if not cleaned_key:
            return default
        conn = self._db.connect()
        row = conn.execute(
            "SELECT value FROM app_settings WHERE key = ?",
            (cleaned_key,),
        ).fetchone()
        if row is None:
            return default
        return str(row["value"])

    def set(self, key: str, value: str | bool | int | float) -> None:
        """Persist `value` under `key` with an updated UTC/local ISO timestamp."""
        cleaned_key = str(key).strip()
        if not cleaned_key:
            raise ValueError("Setting key cannot be empty")
        if isinstance(value, bool):
            raw_value = "true" if value else "false"
        else:
            raw_value = str(value)
        updated_at = _to_iso(_now())
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (cleaned_key, raw_value, updated_at),
            )

    def get_bool(self, key: str, default: bool = False) -> bool:
        """Parse a stored boolean setting, falling back to `default`."""
        raw = self.get(key)
        if raw is None:
            return bool(default)
        normalized = raw.strip().lower()
        if normalized in ("1", "true", "yes", "on"):
            return True
        if normalized in ("0", "false", "no", "off"):
            return False
        return bool(default)

    def get_float(self, key: str, default: float = 0.0) -> float:
        """Parse a stored finite float setting, falling back to `default`."""
        raw = self.get(key)
        if raw is None:
            return float(default)
        try:
            parsed = float(raw.strip())
        except ValueError:
            return float(default)
        if math.isnan(parsed) or math.isinf(parsed):
            return float(default)
        return parsed


__all__ = [
    "ActivityLogRecord",
    "ActivityLogRepository",
    "ConversationRecord",
    "ConversationRepository",
    "DailySummary",
    "MemoryRecord",
    "MemoryRepository",
    "PetProfile",
    "PetProfileRepository",
    "SettingsRepository",
    "TodoReminderRecord",
    "TodoRepository",
]
