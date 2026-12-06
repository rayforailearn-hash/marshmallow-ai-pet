"""Comprehensive tests for v0.4.0 Accessory Wardrobe (N1) & Daily Companion Quests (N2)."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
import json
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication
import pytest

from ai_pet.config import AppConfig
from ai_pet.core.event_bus import (
    AccessoriesUpdatedPayload,
    CreateTodoPayload,
    DailyQuestsPayload,
    EventBus,
    EventName,
    ShowReplyPayload,
    TodoActionPayload,
    ToggleAccessoryPayload,
)
from ai_pet.core.nurturing import (
    ACCESSORY_CATALOG,
    NurturingEngine,
    parse_accessories_json,
)
from ai_pet.core.scheduler import Scheduler
from ai_pet.main import create_app_components, shutdown_components
from ai_pet.storage.database import Database
from ai_pet.storage.repositories import (
    ActivityLogRepository,
    PetProfileRepository,
    SettingsRepository,
    TodoRepository,
)
from ai_pet.ui.accessory_overlay import SUPPORTED_ACCESSORIES, draw_accessories
from ai_pet.ui.pet_window import PetWindow
from ai_pet.ui.sprite_renderer import SpriteRenderer
from ai_pet.ui.status_panel import StatusPanel

# ---------------------------------------------------------------------------
# N1: Accessory Wardrobe Core & Persistence
# ---------------------------------------------------------------------------


def test_parse_accessories_json_sanitizes_corrupt_and_duplicate_slots() -> None:
    assert parse_accessories_json(None) == []
    assert parse_accessories_json("not-json") == []
    assert parse_accessories_json('{"id": "glasses"}') == []
    # Unknown IDs dropped; duplicate head slot keeps first valid entry
    assert parse_accessories_json('["glasses", "unknown", "clover", "crown", "glasses"]') == [
        "glasses",
        "clover",
    ]


@pytest.mark.asyncio
async def test_accessory_unlock_toggle_slot_exclusivity_and_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "wardrobe.db"
    db = Database(db_file)
    db.initialize()
    bus = EventBus()
    profile_repo = PetProfileRepository(db)
    activity_repo = ActivityLogRepository(db)
    settings_repo = SettingsRepository(db)

    engine = NurturingEngine(profile_repo, activity_repo, bus, settings_repo=settings_repo)
    unsubs = engine.register_handlers()
    updates: list[AccessoriesUpdatedPayload] = []
    bus.subscribe(EventName.ACCESSORIES_UPDATED, updates.append)

    try:
        # Lv.1 fresh pet: all 5 accessories locked
        initial = engine.compute_accessories()
        assert len(initial.items) == len(ACCESSORY_CATALOG)
        assert all(not item.unlocked for item in initial.items)
        assert initial.active_ids == ()

        # Attempting to toggle a locked accessory fails gracefully
        ok, payload = await engine.toggle_accessory("glasses")
        assert ok is False
        assert payload.active_ids == ()

        # Progress pet to Lv.5 + affinity 60 -> all 5 accessories unlocked
        engine.profile.level = 5
        engine.profile.affinity = 60
        engine.profile.trait_coder = 4
        engine.profile.trait_organizer = 4
        profile_repo.save(engine.profile)

        # Equip glasses (eyes), scarf (neck), clover (head) via EventBus
        await bus.publish(EventName.TOGGLE_ACCESSORY, ToggleAccessoryPayload("glasses"))
        await bus.publish(EventName.TOGGLE_ACCESSORY, ToggleAccessoryPayload("scarf"))
        await bus.publish(EventName.TOGGLE_ACCESSORY, ToggleAccessoryPayload("clover"))
        assert set(engine.get_active_accessories()) == {"glasses", "scarf", "clover"}

        # Equipping crown (also head slot) replaces clover while preserving glasses & scarf
        ok_crown, after_crown = await engine.toggle_accessory("crown")
        assert ok_crown is True
        assert set(after_crown.active_ids) == {"glasses", "scarf", "crown"}
        assert "clover" not in after_crown.active_ids

        # Toggling glasses again unequips it
        ok_unequip, after_unequip = await engine.toggle_accessory("glasses")
        assert ok_unequip is True
        assert set(after_unequip.active_ids) == {"scarf", "crown"}

        # Verify persisted JSON survives restart with a fresh NurturingEngine
        persisted = json.loads(profile_repo.get_or_create().active_accessories_json)
        assert set(persisted) == {"scarf", "crown"}
        reloaded = NurturingEngine(profile_repo, activity_repo, EventBus(), settings_repo=settings_repo)
        assert set(reloaded.get_active_accessories()) == {"scarf", "crown"}
        assert len(updates) >= 4
    finally:
        for unsub in unsubs:
            unsub()
        db.close()


# ---------------------------------------------------------------------------
# N1: Vector Accessory Overlay & PetWindow Rendering
# ---------------------------------------------------------------------------


def test_draw_accessories_renders_visible_pixels_across_skins_and_poses(qapp: QApplication) -> None:
    del qapp
    for acc_id in SUPPORTED_ACCESSORIES:
        for skin in ("storybook", "flocked_3d"):
            for facing_right in (True, False):
                pixmap = QPixmap(128, 128)
                pixmap.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pixmap)
                draw_accessories(
                    painter,
                    QRectF(0.0, 0.0, 128.0, 128.0),
                    (acc_id,),
                    visual_state="idle",
                    facing_right=facing_right,
                    skin=skin,
                )
                painter.end()
                image = pixmap.toImage()
                non_transparent = sum(
                    1
                    for y in range(0, 128, 2)
                    for x in range(0, 128, 2)
                    if image.pixelColor(x, y).alpha() > 0
                )
                assert non_transparent > 10, f"Expected visible pixels for {acc_id} ({skin})"

    # Sleeping state should also paint safely without raising
    sleep_pm = QPixmap(128, 128)
    sleep_pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(sleep_pm)
    draw_accessories(
        painter,
        QRectF(0.0, 0.0, 128.0, 128.0),
        SUPPORTED_ACCESSORIES,
        visual_state="sleeping",
        facing_right=True,
        skin="storybook",
    )
    painter.end()
    assert not sleep_pm.isNull()

    # Built-in-glasses states automatically skip vector glasses so lenses never double up
    for skin, state in (("storybook", "working"), ("storybook", "studying"), ("flocked_3d", "studying")):
        pm = QPixmap(128, 128)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        draw_accessories(
            p,
            QRectF(0.0, 0.0, 128.0, 128.0),
            ("glasses",),
            visual_state=state,
            facing_right=True,
            skin=skin,
        )
        p.end()
        img = pm.toImage()
        opaque = sum(
            1
            for y in range(0, 128, 2)
            for x in range(0, 128, 2)
            if img.pixelColor(x, y).alpha() > 0
        )
        assert opaque == 0, f"Expected vector glasses suppressed for built-in glasses state {skin}/{state}"


@pytest.mark.asyncio
async def test_pet_window_receives_accessories_and_preserves_after_micro_anim(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    bus = EventBus()
    cfg = AppConfig()
    renderer = SpriteRenderer(tmp_path / "missing_sprites", scale=1.0)
    win = PetWindow(bus, renderer, cfg)

    try:
        win.show()
        qapp.processEvents()
        assert win.active_accessories == ()

        await bus.publish(
            EventName.ACCESSORIES_UPDATED,
            AccessoriesUpdatedPayload(active_ids=("glasses", "crown")),
        )
        qapp.processEvents()
        assert win.active_accessories == ("glasses", "crown")
        assert win._transformed_pixmap is not None

        # Trigger & finish micro-animation -> accessories composite must remain active
        assert win.trigger_micro_animation("bounce") is True
        for _ in range(10):
            win.step_micro_animation(0.1)
        assert win.active_micro_action is None
        assert win._transformed_pixmap is not None
        grabbed = win.grab()
        assert not grabbed.isNull()
    finally:
        win.cleanup()
        win.close()


# ---------------------------------------------------------------------------
# N2: Daily Companion Quests & Reward Claim
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_daily_quests_progress_todo_completion_and_once_per_day_reward(
    tmp_path: Path,
) -> None:
    db = Database(tmp_path / "quests.db")
    db.initialize()
    bus = EventBus()
    profile_repo = PetProfileRepository(db)
    activity_repo = ActivityLogRepository(db)
    settings_repo = SettingsRepository(db)
    todo_repo = TodoRepository(db)

    engine = NurturingEngine(
        profile_repo,
        activity_repo,
        bus,
        pet_cooldown_s=0.0,
        settings_repo=settings_repo,
    )
    scheduler = Scheduler(bus, engine, todo_repo)
    unsubs = engine.register_handlers() + scheduler.register_handlers()

    quest_events: list[DailyQuestsPayload] = []
    replies: list[ShowReplyPayload] = []
    bus.subscribe(EventName.DAILY_QUESTS_UPDATED, quest_events.append)
    bus.subscribe(EventName.SHOW_REPLY, replies.append)

    try:
        # Lower mood so we can verify mood refill to 100 on claim
        engine.profile.mood = 55
        profile_repo.save(engine.profile)

        today = date.today()
        q0 = engine.compute_daily_quests(today=today)
        assert len(q0.items) == 3
        assert q0.all_completed is False
        assert q0.reward_claimed is False

        # Claiming early must fail
        claimed_early, _ = await engine.claim_daily_quest_reward(today=today)
        assert claimed_early is False

        # 1. Care quest via pet()
        await engine.pet()
        q1 = engine.compute_daily_quests(today=today)
        assert {item.quest_id: item.completed for item in q1.items} == {
            "care": True,
            "focus": False,
            "chat": False,
        }

        # 2. Focus quest via creating & completing a todo through EventBus
        await bus.publish(EventName.CREATE_TODO, CreateTodoPayload(title="寫單元測試", kind="todo"))
        created_todo = todo_repo.list_all()[0]
        await bus.publish(EventName.COMPLETE_TODO, TodoActionPayload(todo_id=created_todo.id))
        q2 = engine.compute_daily_quests(today=today)
        assert {item.quest_id: item.completed for item in q2.items} == {
            "care": True,
            "focus": True,
            "chat": False,
        }

        # 3. Chat quest via apply_ai_chat_reward()
        await engine.apply_ai_chat_reward("hello")
        q3 = engine.compute_daily_quests(today=today)
        assert q3.all_completed is True
        assert q3.reward_claimed is False

        xp_before = engine.profile.xp
        aff_before = engine.profile.affinity

        # Claim daily bonus via EventBus!
        await bus.publish(EventName.CLAIM_DAILY_QUEST_REWARD, None)
        q_after = engine.compute_daily_quests(today=today)
        assert q_after.reward_claimed is True
        assert engine.profile.mood == 100
        assert engine.profile.affinity == aff_before + 5
        assert engine.profile.xp == xp_before + 30 or engine.profile.level >= 2
        assert any(r.action == "cheer" and r.xp_delta == 30 for r in replies)

        # Duplicate claim on the same day must be blocked
        dup_ok, _ = await engine.claim_daily_quest_reward(today=today)
        assert dup_ok is False

        # Next day starts fresh (0/3, unclaimed)
        tomorrow = today + timedelta(days=1)
        q_next = engine.compute_daily_quests(today=tomorrow)
        assert q_next.all_completed is False
        assert q_next.reward_claimed is False
        assert len(quest_events) >= 4
    finally:
        for unsub in unsubs:
            unsub()
        db.close()


# ---------------------------------------------------------------------------
# StatusPanel Tab 3 UI & Bilingual Synchronization + Full App Persistence
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_status_panel_wardrobe_and_quests_tab_bilingual_and_interactions(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    db = Database(tmp_path / "panel_v04.db")
    db.initialize()
    bus = EventBus()
    cfg = AppConfig()
    profile_repo = PetProfileRepository(db)
    activity_repo = ActivityLogRepository(db)
    settings_repo = SettingsRepository(db)
    engine = NurturingEngine(profile_repo, activity_repo, bus, settings_repo=settings_repo)
    unsubs = engine.register_handlers()

    toggles: list[ToggleAccessoryPayload] = []
    claims: list[object] = []
    bus.subscribe(EventName.TOGGLE_ACCESSORY, toggles.append)
    bus.subscribe(EventName.CLAIM_DAILY_QUEST_REWARD, claims.append)

    panel = StatusPanel(bus, cfg)
    try:
        assert panel.tab_widget.count() == 4
        assert panel.tab_widget.tabText(3) == "衣櫥與任務"

        # Unlock glasses (Lv.2) and emit wardrobe + quests
        engine.profile.level = 2
        profile_repo.save(engine.profile)
        await engine.emit_accessories()
        await engine.emit_daily_quests()
        qapp.processEvents()

        buttons = panel.accessory_buttons
        assert len(buttons) == len(ACCESSORY_CATALOG)
        assert buttons["glasses"].isEnabled() is True
        assert buttons["crown"].isEnabled() is False
        assert len(panel.daily_quest_labels) == 3
        assert panel.claim_quest_reward_button.isEnabled() is False

        # Clicking unlocked glasses button emits TOGGLE_ACCESSORY("glasses")
        buttons["glasses"].click()
        qapp.processEvents()
        await asyncio.sleep(0)
        assert any(t.accessory_id == "glasses" for t in toggles)

        # Complete all 3 quests -> Claim button becomes enabled
        now = datetime.now()
        activity_repo.add("pet", "test", created_at=now)
        activity_repo.add("todo_done", "test", created_at=now)
        activity_repo.add("ai_chat", "test", created_at=now)
        await engine.emit_daily_quests()
        qapp.processEvents()
        assert panel.claim_quest_reward_button.isEnabled() is True

        # Switch to English and verify Tab 3 labels update cleanly
        panel.set_language("en")
        qapp.processEvents()
        assert panel.tab_widget.tabText(3) == "Wardrobe & Quests"
        assert "Round Glasses" in panel.accessory_buttons["glasses"].text()
        assert "Claim Daily Bonus" in panel.claim_quest_reward_button.text()

        # Click Claim -> emits CLAIM_DAILY_QUEST_REWARD
        panel.claim_quest_reward_button.click()
        qapp.processEvents()
        await asyncio.sleep(0)
        assert len(claims) == 1
    finally:
        panel.cleanup()
        panel.close()
        for unsub in unsubs:
            unsub()
        db.close()


@pytest.mark.asyncio
async def test_app_startup_restores_persisted_accessories_on_pet_window(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "startup_wardrobe.db"
    db = Database(db_file)
    db.initialize()
    repo = PetProfileRepository(db)
    profile = repo.get_or_create()
    profile.level = 5
    profile.active_accessories_json = json.dumps(["glasses", "crown"])
    repo.save(profile)
    db.close()

    comp = create_app_components(
        config=AppConfig(),
        app=qapp,
        db_path=db_file,
        start_tick=False,
        start_scheduler=False,
    )
    try:
        assert comp.window.active_accessories == ("glasses", "crown")
        assert comp.status_panel.accessory_buttons["glasses"].isChecked() is True
        assert comp.status_panel.accessory_buttons["crown"].isChecked() is True
    finally:
        shutdown_components(comp, stop_loop=False)


# ---------------------------------------------------------------------------
# v0.4.2 Phase 1 & Phase 2 Regression Tests
# ---------------------------------------------------------------------------


def test_note_service_is_link_fail_closed_and_reexport(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from ai_pet.core import note_service
    from ai_pet.tools import note_tool

    assert note_tool.resolve_note_path is note_service.resolve_note_path

    def _raise_oserror(self: Path) -> bool:
        raise OSError("permission denied")

    monkeypatch.setattr(Path, "is_symlink", _raise_oserror)
    assert note_service._is_link(tmp_path / "any.md") is True


@pytest.mark.asyncio
async def test_manage_todos_tool_complete_advances_daily_quest_without_double_fire() -> None:
    from ai_pet.tools.todo_timer_tool import ManageTodosTool

    db = Database(":memory:")
    db.initialize()
    bus = EventBus()
    profile_repo = PetProfileRepository(db)
    activity_repo = ActivityLogRepository(db)
    settings_repo = SettingsRepository(db)
    todo_repo = TodoRepository(db)
    engine = NurturingEngine(profile_repo, activity_repo, bus, settings_repo=settings_repo)
    tool = ManageTodosTool(todo_repo, bus, on_todo_completed=engine.record_todo_completed)

    try:
        added = await tool.execute(action="add", title="完成報告")
        assert added["ok"] is True
        todo_id = int(added["item"]["id"])

        completed = await tool.execute(action="complete", todo_id=todo_id)
        assert completed["ok"] is True
        counts_after_first = activity_repo.get_today_event_counts()
        assert counts_after_first.get("todo_done", 0) == 1
        quests = engine.compute_daily_quests()
        assert {item.quest_id: item.completed for item in quests.items}["focus"] is True

        # Completing an already-done todo must not double-fire todo_done
        completed_again = await tool.execute(action="complete", todo_id=todo_id)
        assert completed_again["ok"] is True
        counts_after_second = activity_repo.get_today_event_counts()
        assert counts_after_second.get("todo_done", 0) == 1
    finally:
        db.close()


@pytest.mark.asyncio
async def test_orchestrator_offline_replies_respect_english_language() -> None:
    from ai_pet.ai.orchestrator import AgentOrchestrator

    class _StubRegistry:
        async def execute(self, name: str, **_kwargs: object) -> dict[str, object]:
            assert name == "get_system_stats"
            return {
                "ok": True,
                "cpu_percent": 12.5,
                "cpu_count": 8,
                "memory": {"percent": 40.0, "used_gb": 6.4, "total_gb": 16.0},
            }

    cfg = AppConfig()
    cfg.pet.language = "en"
    orchestrator = AgentOrchestrator.__new__(AgentOrchestrator)
    orchestrator._config = cfg
    orchestrator._tool_registry = _StubRegistry()  # type: ignore[assignment]

    reply = orchestrator._offline_reply("no_model")
    assert "offline mode" in reply.reply
    assert "離線" not in reply.reply

    stats_reply = await orchestrator._offline_system_stats_reply()
    assert stats_reply is not None
    assert "CPU: 12.5%" in stats_reply.reply
    assert "電腦狀態" not in stats_reply.reply

    cfg.pet.language = "zh_TW"
    zh_reply = orchestrator._offline_reply("no_model")
    assert "離線模式" in zh_reply.reply

