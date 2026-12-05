"""Headless tests for Phase 2: Storage Repositories, NurturingEngine, Scheduler, and AST isolation."""

from __future__ import annotations

import ast
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from ai_pet.core.event_bus import (
    AlertPayload,
    CreateTodoPayload,
    DndChangedPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    LevelUpPayload,
    PetPettedPayload,
    PomodoroPayload,
    ShowReplyPayload,
    StatsUpdatedPayload,
    TodoActionPayload,
    TodosUpdatedPayload,
)
from ai_pet.core.nurturing import NurturingEngine, xp_for_next_level
from ai_pet.core.scheduler import Scheduler
from ai_pet.storage.database import Database
from ai_pet.storage.repositories import (
    ActivityLogRepository,
    ConversationRepository,
    MemoryRepository,
    PetProfileRepository,
    TodoRepository,
)

_FORBIDDEN_GUI_MODULES = ("PySide6", "PySide2", "PyQt5", "PyQt6", "tkinter", "qasync")


def _imported_module_names(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    return imported


# ---------------------------------------------------------------------------
# AST Isolation: core/ and storage/ must NEVER import PySide6 or GUI libs
# ---------------------------------------------------------------------------


def test_core_and_storage_modules_have_zero_pyside6_or_gui_imports(repo_root: Path) -> None:
    core_files = sorted((repo_root / "src" / "ai_pet" / "core").glob("*.py"))
    storage_files = sorted((repo_root / "src" / "ai_pet" / "storage").glob("*.py"))
    assert core_files, "Expected src/ai_pet/core/*.py to exist"
    assert storage_files, "Expected src/ai_pet/storage/*.py to exist"

    for py_file in (*core_files, *storage_files):
        for mod in _imported_module_names(py_file):
            root_mod = mod.split(".", 1)[0]
            assert root_mod not in _FORBIDDEN_GUI_MODULES, (
                f"Forbidden GUI/qasync import {mod!r} found in headless module {py_file}"
            )


# ---------------------------------------------------------------------------
# SQLite Database & 5 Repositories CRUD + Close/Reopen Persistence
# ---------------------------------------------------------------------------


def test_database_initializes_all_five_tables_and_rolls_back_on_error(tmp_path: Path) -> None:
    db_file = tmp_path / "nested" / "pet.db"
    with Database(db_file) as db:
        assert db.path == db_file
        assert db_file.is_file()
        conn = db.connect()
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert {
            "pet_profile",
            "conversations",
            "memories",
            "todos_reminders",
            "activity_logs",
        }.issubset(tables)

        # Transaction rollback verification
        with pytest.raises(RuntimeError, match="force rollback"):
            with db.transaction() as tx:
                tx.execute(
                    "INSERT INTO activity_logs (event_type, detail, created_at) VALUES (?, ?, ?)",
                    ("rollback_test", "should_not_persist", datetime.now().isoformat()),
                )
                raise RuntimeError("force rollback")

        count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM activity_logs WHERE event_type = ?",
            ("rollback_test",),
        ).fetchone()["cnt"]
        assert count == 0

    # Context manager closed connection cleanly
    assert db._conn is None


def test_all_five_repositories_crud_and_close_reopen_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "persist" / "pet.db"
    now = datetime(2026, 12, 4, 14, 0, 0)

    db1 = Database(db_file)
    db1.initialize()
    try:
        profile_repo = PetProfileRepository(db1)
        conv_repo = ConversationRepository(db1)
        mem_repo = MemoryRepository(db1)
        todo_repo = TodoRepository(db1)
        activity_repo = ActivityLogRepository(db1)

        # 1. PetProfileRepository: defaults, save with clamping
        profile = profile_repo.get_or_create(name="阿柴", species="shiba_inu")
        assert profile.id == 1
        assert profile.name == "阿柴"
        assert profile.level == 1
        assert profile.xp == 0
        assert profile.energy == 80
        assert profile.mood == 80
        assert profile.affinity == 0

        profile.level = 3
        profile.xp = 42
        profile.energy = 150  # clamped to 100
        profile.mood = -10  # clamped to 0
        profile.affinity = 25
        profile.trait_coder = 4
        profile.trait_scholar = 2
        profile.trait_organizer = 7
        profile.last_tick_at = now
        profile_repo.save(profile)
        assert profile.energy == 100
        assert profile.mood == 0

        # 2. ConversationRepository: add, list_recent oldest-to-newest
        c1 = conv_repo.add("user", "早安柴柴")
        c2 = conv_repo.add("assistant", "汪！早安主人！", emotion="happy", tool_calls_json='["get_system_stats"]')
        c3 = conv_repo.add("user", "幫我看電腦狀態")
        assert [c.id for c in conv_repo.list_recent(limit=2)] == [c2.id, c3.id]
        assert conv_repo.list_recent(limit=0) == []
        assert [c.content for c in conv_repo.list_recent(limit=10)] == [
            "早安柴柴",
            "汪！早安主人！",
            "幫我看電腦狀態",
        ]
        assert conv_repo.list_recent(limit=10)[1].tool_calls_json == '["get_system_stats"]'

        # 3. MemoryRepository: add, case-insensitive dedup, ordering, soft-delete
        assert mem_repo.add("   ") is None
        m1 = mem_repo.add("User prefers Traditional Chinese", category="preference", importance=2)
        assert m1 is not None
        # Case-insensitive & whitespace-stripped duplicate rejected
        assert mem_repo.add("  user prefers traditional chinese  ", category="preference", importance=5) is None
        m2 = mem_repo.add("Working on Agent_1", category="project", importance=5)
        assert m2 is not None
        active = mem_repo.list_active(limit=10)
        assert [m.id for m in active] == [m2.id, m1.id]

        # Soft-delete m1 -> returns True once, False second time
        assert mem_repo.deactivate(m1.id) is True
        assert mem_repo.deactivate(m1.id) is False
        assert [m.id for m in mem_repo.list_active(limit=10)] == [m2.id]
        # Re-adding after soft-delete succeeds
        m1_readded = mem_repo.add("user prefers traditional chinese", category="preference", importance=3)
        assert m1_readded is not None
        assert m1_readded.id != m1.id

        # 4. TodoRepository: create, validate, list_due_reminders, mark_done, delete
        with pytest.raises(ValueError):
            todo_repo.create("   ")
        with pytest.raises(ValueError):
            todo_repo.create("bad kind", kind="invalid")

        t_todo = todo_repo.create("寫 Phase 2 測試", kind="todo", due_at=now - timedelta(minutes=1))
        t_due_rem = todo_repo.create("喝水提醒", kind="reminder", due_at=now - timedelta(minutes=5))
        t_future_rem = todo_repo.create("開會提醒", kind="reminder", due_at=now + timedelta(minutes=30))
        t_due_pomo = todo_repo.create("專注寫碼", kind="pomodoro", due_at=now)
        t_to_delete = todo_repo.create("暫時項目", kind="todo")

        due_list = todo_repo.list_due_reminders(now=now)
        # Only pending reminder/pomodoro with due_at <= now (regular todo ignored)
        assert [r.id for r in due_list] == [t_due_rem.id, t_due_pomo.id]

        done_todo = todo_repo.mark_done(t_todo.id)
        assert done_todo is not None and done_todo.status == "done"
        assert todo_repo.mark_done(999999) is None

        assert todo_repo.delete(t_to_delete.id) is True
        assert todo_repo.delete(t_to_delete.id) is False
        assert todo_repo.get(t_to_delete.id) is None

        # 5. ActivityLogRepository: add, list_recent newest-first
        a1 = activity_repo.add("pet", detail="intensity=1.00", xp_delta=5, mood_delta=8, energy_delta=0)
        a2 = activity_repo.add("feed", detail="snack=bone", xp_delta=5, mood_delta=10, energy_delta=25)
        recent_logs = activity_repo.list_recent(limit=10)
        assert [a.id for a in recent_logs] == [a2.id, a1.id]
        assert activity_repo.list_recent(limit=0) == []
    finally:
        db1.close()

    # Reopen database from disk and confirm all 5 repositories persisted
    db2 = Database(db_file)
    db2.initialize()
    try:
        p2 = PetProfileRepository(db2).get_or_create(name="IgnoredDefault")
        assert p2.name == "阿柴"
        assert p2.level == 3
        assert p2.xp == 42
        assert p2.energy == 100
        assert p2.mood == 0
        assert p2.affinity == 25
        assert (p2.trait_coder, p2.trait_scholar, p2.trait_organizer) == (4, 2, 7)

        convs2 = ConversationRepository(db2).list_recent(limit=10)
        assert len(convs2) == 3
        assert convs2[0].content == "早安柴柴"
        ConversationRepository(db2).clear()
        assert ConversationRepository(db2).list_recent(limit=10) == []

        mems2 = MemoryRepository(db2).list_active(limit=10)
        assert len(mems2) == 2
        assert {m.content for m in mems2} == {"Working on Agent_1", "user prefers traditional chinese"}

        todos2 = TodoRepository(db2).list_all()
        assert len(todos2) == 4
        assert len(TodoRepository(db2).list_all(status="done")) == 1
        assert len(TodoRepository(db2).list_all(status="pending")) == 3

        logs2 = ActivityLogRepository(db2).list_recent(limit=10)
        assert [entry.event_type for entry in logs2] == ["feed", "pet"]
    finally:
        db2.close()


# ---------------------------------------------------------------------------
# NurturingEngine tests
# ---------------------------------------------------------------------------


def _make_nurturing_env(
    *,
    pet_cooldown_s: float = 180.0,
    feed_cooldown_s: float = 1800.0,
) -> tuple[Database, EventBus, PetProfileRepository, ActivityLogRepository, TodoRepository, NurturingEngine]:
    db = Database(":memory:")
    db.initialize()
    bus = EventBus()
    profile_repo = PetProfileRepository(db)
    activity_repo = ActivityLogRepository(db)
    todo_repo = TodoRepository(db)
    engine = NurturingEngine(
        profile_repo,
        activity_repo,
        bus,
        pet_name="柴柴",
        species="shiba_inu",
        pet_cooldown_s=pet_cooldown_s,
        feed_cooldown_s=feed_cooldown_s,
    )
    return db, bus, profile_repo, activity_repo, todo_repo, engine


def test_xp_for_next_level_curve() -> None:
    assert xp_for_next_level(0) == 100
    assert xp_for_next_level(-5) == 100
    assert xp_for_next_level(1) == 100
    assert xp_for_next_level(2) == 246
    assert xp_for_next_level(3) == 417
    assert xp_for_next_level(5) == 810


@pytest.mark.asyncio
async def test_nurturing_pet_and_feed_cooldowns_and_activity_logs() -> None:
    db, bus, profile_repo, activity_repo, _todo_repo, engine = _make_nurturing_env()
    stats_events: list[StatsUpdatedPayload] = []
    reply_events: list[ShowReplyPayload] = []
    bus.subscribe(EventName.STATS_UPDATED, stats_events.append)
    bus.subscribe(EventName.SHOW_REPLY, reply_events.append)

    try:
        # Lower energy/mood so positive deltas are observable without hitting 100 cap
        engine.profile.energy = 50
        engine.profile.mood = 50
        profile_repo.save(engine.profile)

        t0 = datetime(2026, 12, 4, 10, 0, 0)

        # 1. Pet ready -> mood +8, xp +5, affinity +2
        ok, prof = await engine.pet(intensity=1.25, now=t0)
        assert ok is True
        assert prof.mood == 58
        assert prof.xp == 5
        assert prof.affinity == 2
        assert len(stats_events) == 1
        assert stats_events[-1].xp_delta == 5
        assert stats_events[-1].mood_delta == 8
        assert reply_events[-1].xp_delta == 5

        # 2. Pet within 3-minute cooldown (179s) -> rejected, no stat change
        ok_cd, prof_cd = await engine.pet(now=t0 + timedelta(seconds=179))
        assert ok_cd is False
        assert prof_cd.mood == 58
        assert prof_cd.xp == 5
        assert prof_cd.affinity == 2
        assert len(stats_events) == 1
        assert reply_events[-1].xp_delta == 0

        # 3. Pet after 3-minute cooldown (180s) -> ready again
        ok_after, prof_after = await engine.pet(now=t0 + timedelta(seconds=180))
        assert ok_after is True
        assert prof_after.mood == 66
        assert prof_after.xp == 10
        assert prof_after.affinity == 4

        # 4. Feed ready -> energy +25, mood +10, xp +5, affinity +3
        ok_feed, prof_feed = await engine.feed(snack="bone", now=t0)
        assert ok_feed is True
        assert prof_feed.energy == 75
        assert prof_feed.mood == 76
        assert prof_feed.xp == 15
        assert prof_feed.affinity == 7
        assert stats_events[-1].energy_delta == 25
        assert stats_events[-1].mood_delta == 10
        assert stats_events[-1].xp_delta == 5

        # 5. Feed within 30-minute cooldown (1799s) -> rejected
        ok_feed_cd, prof_feed_cd = await engine.feed(snack="cookie", now=t0 + timedelta(seconds=1799))
        assert ok_feed_cd is False
        assert prof_feed_cd.energy == 75
        assert prof_feed_cd.xp == 15
        assert reply_events[-1].xp_delta == 0

        # 6. Feed after 30-minute cooldown (1800s) -> ready again
        ok_feed_after, prof_feed_after = await engine.feed(snack="cookie", now=t0 + timedelta(seconds=1800))
        assert ok_feed_after is True
        assert prof_feed_after.energy == 100  # 75 + 25
        assert prof_feed_after.mood == 86
        assert prof_feed_after.xp == 20
        assert prof_feed_after.affinity == 10

        logs = activity_repo.list_recent(limit=10)
        assert [log.event_type for log in logs] == ["feed", "feed", "pet", "pet"]
    finally:
        db.close()


@pytest.mark.asyncio
async def test_nurturing_consecutive_level_ups_and_events() -> None:
    db, bus, profile_repo, activity_repo, _todo_repo, engine = _make_nurturing_env()
    level_ups: list[LevelUpPayload] = []
    stats_events: list[StatsUpdatedPayload] = []
    bus.subscribe(EventName.LEVEL_UP, level_ups.append)
    bus.subscribe(EventName.STATS_UPDATED, stats_events.append)

    try:
        # Lv.1->2 needs 100 XP, Lv.2->3 needs 246 XP (total 346 XP).
        # Seed 310 XP at Lv.1, then apply a 40 XP Pomodoro reward -> 350 XP -> jumps Lv.1 -> Lv.3 with 4 XP left!
        engine.profile.level = 1
        engine.profile.xp = 310
        profile_repo.save(engine.profile)

        prof, xp_delta = await engine.apply_pomodoro_reward(duration_minutes=25, title="衝刺任務")
        assert xp_delta == 40
        assert prof.level == 3
        assert prof.xp == 4  # 350 - 100 - 246
        assert len(level_ups) == 1
        assert level_ups[0].new_level == 3
        assert level_ups[0].total_xp == 100 + 246 + 4
        assert stats_events[-1].leveled_up is True
        assert stats_events[-1].level == 3
        assert stats_events[-1].xp_next == xp_for_next_level(3)

        logs = activity_repo.list_recent(limit=5)
        event_types = [log.event_type for log in logs]
        assert "level_up" in event_types
        assert "pomodoro" in event_types
        level_log = next(log for log in logs if log.event_type == "level_up")
        assert level_log.detail == "Lv.1->Lv.3"
    finally:
        db.close()


@pytest.mark.asyncio
async def test_nurturing_offline_decay_and_floor_protection() -> None:
    db, bus, profile_repo, activity_repo, _todo_repo, engine = _make_nurturing_env()
    stats_events: list[StatsUpdatedPayload] = []
    bus.subscribe(EventName.STATS_UPDATED, stats_events.append)

    try:
        t0 = datetime(2026, 12, 4, 8, 0, 0)
        engine.profile.energy = 80
        engine.profile.mood = 80
        engine.profile.last_tick_at = t0
        profile_repo.save(engine.profile)

        # Less than 30 minutes elapsed -> zero decay
        engine.apply_offline_decay(now=t0 + timedelta(minutes=29))
        assert engine.profile.energy == 80
        assert engine.profile.mood == 80

        # 2 hours (4 ticks) -> energy -8 (72), mood -4 (76)
        engine.apply_offline_decay(now=t0 + timedelta(hours=2))
        assert engine.profile.energy == 72
        assert engine.profile.mood == 76
        assert engine.profile.last_tick_at == t0 + timedelta(hours=2)

        # 72 hours offline -> floor protection stops at energy=20, mood=30
        engine.apply_offline_decay(now=t0 + timedelta(hours=74))
        assert engine.profile.energy == 20
        assert engine.profile.mood == 30

        # Already BELOW floor (energy=10, mood=15) must NOT be raised by decay!
        t_low = t0 + timedelta(hours=75)
        engine.profile.energy = 10
        engine.profile.mood = 15
        engine.profile.last_tick_at = t_low
        profile_repo.save(engine.profile)

        engine.apply_offline_decay(now=t_low + timedelta(hours=10))
        assert engine.profile.energy == 10
        assert engine.profile.mood == 15

        # Online decay tick also respects floor and never raises below-floor stats
        await engine.apply_decay_tick(now=t_low + timedelta(hours=11))
        assert engine.profile.energy == 10
        assert engine.profile.mood == 15
        assert len(stats_events) == 1
        assert stats_events[-1].energy_delta == 0
        assert stats_events[-1].mood_delta == 0

        # Activity logs recorded offline_decay events when deltas were non-zero
        logs = activity_repo.list_recent(limit=10)
        assert any(log.event_type == "offline_decay" for log in logs)
    finally:
        db.close()


@pytest.mark.asyncio
async def test_nurturing_ai_tool_and_pomodoro_rewards_traits_and_handlers() -> None:
    db, bus, profile_repo, activity_repo, _todo_repo, engine = _make_nurturing_env()
    unsubs = engine.register_handlers()
    replies: list[ShowReplyPayload] = []
    stats_events: list[StatsUpdatedPayload] = []
    bus.subscribe(EventName.SHOW_REPLY, replies.append)
    bus.subscribe(EventName.STATS_UPDATED, stats_events.append)

    try:
        engine.profile.energy = 60
        engine.profile.mood = 60
        profile_repo.save(engine.profile)

        # AI chat reward: energy -2, mood +2, xp +8, affinity +2
        prof, xp = await engine.apply_ai_chat_reward(detail="hello")
        assert xp == 8
        assert (prof.energy, prof.mood, prof.xp, prof.affinity) == (58, 62, 8, 2)

        # Tool reward: energy -4, mood +3, xp +15, affinity +3 + traits
        prof, xp = await engine.apply_tool_reward(
            traits=("coder", "SCHOLAR", "organizer", "unknown_ignored"),
            detail="multi_tool",
        )
        assert xp == 15
        assert (prof.energy, prof.mood, prof.xp, prof.affinity) == (54, 65, 23, 5)
        assert (prof.trait_coder, prof.trait_scholar, prof.trait_organizer) == (1, 1, 1)

        # Short Pomodoro (10m) -> proportional xp=max(10, 10)=10, organizer +1
        prof, xp = await engine.apply_pomodoro_reward(duration_minutes=10, title="短衝刺")
        assert xp == 10
        assert prof.trait_organizer == 2

        # Full Pomodoro via POMODORO_COMPLETED EventBus handler -> xp +40, organizer +2, SHOW_REPLY
        await bus.publish(
            EventName.POMODORO_COMPLETED,
            PomodoroPayload(todo_id=1, title="專注開發", duration_minutes=25),
        )
        assert engine.profile.xp == 23 + 10 + 40
        assert engine.profile.trait_organizer == 4
        assert replies[-1].xp_delta == 40
        assert "專注開發" in replies[-1].reply

        # OPEN_STATUS_PANEL triggers STATS_UPDATED
        prev_stats_len = len(stats_events)
        await bus.publish(EventName.OPEN_STATUS_PANEL, None)
        assert len(stats_events) == prev_stats_len + 1

        # PET_PETTED and FEED_PET events wired through handlers
        await bus.publish(EventName.PET_PETTED, PetPettedPayload(intensity=1.0))
        await bus.publish(EventName.FEED_PET, FeedPetPayload(snack="bone"))
        assert engine.profile.xp == 23 + 10 + 40 + 5 + 5

        log_types = {log.event_type for log in activity_repo.list_recent(limit=20)}
        assert {"ai_chat", "tool_use", "pomodoro", "pet", "feed"}.issubset(log_types)
    finally:
        for unsub in unsubs:
            unsub()
        db.close()


# ---------------------------------------------------------------------------
# Scheduler tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scheduler_due_reminders_pomodoro_dnd_and_todo_events() -> None:
    db, bus, _profile_repo, _activity_repo, todo_repo, engine = _make_nurturing_env()
    scheduler = Scheduler(bus, engine, todo_repo, decay_interval_s=60.0, reminder_check_s=0.1)
    unsubs = scheduler.register_handlers()

    alerts: list[AlertPayload] = []
    pomo_started: list[PomodoroPayload] = []
    pomo_completed: list[PomodoroPayload] = []
    todos_updates: list[TodosUpdatedPayload] = []

    bus.subscribe(EventName.ALERT, alerts.append)
    bus.subscribe(EventName.POMODORO_STARTED, pomo_started.append)
    bus.subscribe(EventName.POMODORO_COMPLETED, pomo_completed.append)
    bus.subscribe(EventName.TODOS_UPDATED, todos_updates.append)

    try:
        # 1. CREATE_TODO for regular todo, reminder, and pomodoro
        await bus.publish(EventName.CREATE_TODO, CreateTodoPayload(title="整理筆記", kind="todo"))
        await bus.publish(
            EventName.CREATE_TODO,
            CreateTodoPayload(title="站起來伸懶腰", kind="reminder", due_minutes=15),
        )
        await bus.publish(
            EventName.CREATE_TODO,
            CreateTodoPayload(title="深度工作", kind="pomodoro", due_minutes=None),
        )
        # Empty title / invalid payload ignored safely
        await bus.publish(EventName.CREATE_TODO, CreateTodoPayload(title="   "))
        await bus.publish(EventName.CREATE_TODO, "invalid-payload")

        assert len(pomo_started) == 1
        assert pomo_started[0].title == "深度工作"
        assert pomo_started[0].duration_minutes == 25
        assert len(todos_updates[-1].items) == 3

        # 2. COMPLETE_TODO marks regular todo done and publishes TODOS_UPDATED
        regular_id = next(item.id for item in todos_updates[-1].items if item.title == "整理筆記")
        await bus.publish(EventName.COMPLETE_TODO, TodoActionPayload(todo_id=regular_id))
        updated_regular = todo_repo.get(regular_id)
        assert updated_regular is not None and updated_regular.status == "done"

        # 3. REQUEST_TODOS emits TODOS_UPDATED
        prev_todo_events = len(todos_updates)
        await bus.publish(EventName.REQUEST_TODOS, None)
        assert len(todos_updates) == prev_todo_events + 1

        # 4. check_due_reminders triggers reminder & pomodoro when past due
        future_now = datetime.now() + timedelta(minutes=30)
        completed = await scheduler.check_due_reminders(now=future_now)
        assert len(completed) == 2
        assert {rec.title for rec in completed} == {"站起來伸懶腰", "深度工作"}
        assert all(rec.status == "done" for rec in completed)

        assert len(pomo_completed) == 1
        assert pomo_completed[0].title == "深度工作"
        assert pomo_completed[0].duration_minutes == 25

        assert len(alerts) == 2
        assert {a.source for a in alerts} == {"reminder", "pomodoro"}

        # Calling check_due_reminders again returns empty (already marked done)
        assert await scheduler.check_due_reminders(now=future_now) == []

        # 5. DND suppresses ALERT while still marking items done & emitting POMODORO_COMPLETED
        alerts.clear()
        pomo_completed.clear()
        await bus.publish(EventName.DND_CHANGED, DndChangedPayload(enabled=True))
        assert scheduler.dnd_enabled is True

        past = datetime.now() - timedelta(minutes=1)
        todo_repo.create("勿擾期間提醒", kind="reminder", due_at=past)
        todo_repo.create("勿擾期間番茄鐘", kind="pomodoro", due_at=past)

        dnd_completed = await scheduler.check_due_reminders(now=datetime.now())
        assert len(dnd_completed) == 2
        assert all(r.status == "done" for r in dnd_completed)
        assert alerts == []  # DND muted alerts!
        assert len(pomo_completed) == 1  # Pomodoro reward still fires!

        # 6. Background start() & stop() lifecycle
        scheduler.start()
        assert scheduler.is_running is True
        await scheduler.stop()
        assert scheduler.is_running is False
    finally:
        await scheduler.stop()
        for unsub in unsubs:
            unsub()
        db.close()
