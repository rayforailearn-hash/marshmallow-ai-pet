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
    # Unknown IDs dropped; legacy IDs migrated; duplicate head slot keeps first valid entry
    assert parse_accessories_json('["glasses", "unknown", "clover", "crown", "glasses"]') == [
        "stardust_halo",
        "clover",
    ]
    assert parse_accessories_json('["headphones", "scarf"]') == [
        "music_notes",
        "cloud_cushion",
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
        ok, payload = await engine.toggle_accessory("stardust_halo")
        assert ok is False
        assert payload.active_ids == ()

        # Progress pet to Lv.5 + affinity 60 -> all 5 accessories unlocked
        engine.profile.level = 5
        engine.profile.affinity = 60
        engine.profile.trait_coder = 4
        engine.profile.trait_organizer = 4
        profile_repo.save(engine.profile)

        # Equip stardust_halo (aura), cloud_cushion (base), clover (head) via EventBus
        await bus.publish(EventName.TOGGLE_ACCESSORY, ToggleAccessoryPayload("stardust_halo"))
        await bus.publish(EventName.TOGGLE_ACCESSORY, ToggleAccessoryPayload("cloud_cushion"))
        await bus.publish(EventName.TOGGLE_ACCESSORY, ToggleAccessoryPayload("clover"))
        assert set(engine.get_active_accessories()) == {"stardust_halo", "cloud_cushion", "clover"}

        # Equipping crown (also head slot) replaces clover while preserving aura & base
        ok_crown, after_crown = await engine.toggle_accessory("crown")
        assert ok_crown is True
        assert set(after_crown.active_ids) == {"stardust_halo", "cloud_cushion", "crown"}
        assert "clover" not in after_crown.active_ids

        # Toggling stardust_halo again unequips it
        ok_unequip, after_unequip = await engine.toggle_accessory("stardust_halo")
        assert ok_unequip is True
        assert set(after_unequip.active_ids) == {"cloud_cushion", "crown"}

        # Verify persisted JSON survives restart with a fresh NurturingEngine
        persisted = json.loads(profile_repo.get_or_create().active_accessories_json)
        assert set(persisted) == {"cloud_cushion", "crown"}
        reloaded = NurturingEngine(profile_repo, activity_repo, EventBus(), settings_repo=settings_repo)
        assert set(reloaded.get_active_accessories()) == {"cloud_cushion", "crown"}
        assert len(updates) >= 4
    finally:
        for unsub in unsubs:
            unsub()
        db.close()


# ---------------------------------------------------------------------------
# N1: Option D Layered Accessory PNGs & PetWindow Expanded Canvas Rendering
# ---------------------------------------------------------------------------


def test_draw_accessories_renders_visible_pixels_across_skins_and_poses(qapp: QApplication) -> None:
    del qapp
    for acc_id in SUPPORTED_ACCESSORIES:
        for skin in ("storybook", "flocked_3d"):
            for facing_right in (True, False):
                pixmap = QPixmap(176, 176)
                pixmap.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pixmap)
                draw_accessories(
                    painter,
                    QRectF(24.0, 24.0, 128.0, 128.0),
                    (acc_id,),
                    visual_state="idle",
                    facing_right=facing_right,
                    skin=skin,
                    frame_index=1,
                )
                painter.end()
                image = pixmap.toImage()
                non_transparent = sum(
                    1
                    for y in range(0, 176, 2)
                    for x in range(0, 176, 2)
                    if image.pixelColor(x, y).alpha() > 0
                )
                assert non_transparent > 10, f"Expected visible pixels for {acc_id} ({skin})"

    # Cloud cushion automatically hides during walk so Marshmallow never slides on a static cloud
    for skin in ("storybook", "flocked_3d"):
        walk_pm = QPixmap(176, 176)
        walk_pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(walk_pm)
        draw_accessories(
            p,
            QRectF(24.0, 24.0, 128.0, 128.0),
            ("cloud_cushion",),
            visual_state="walk",
            facing_right=True,
            skin=skin,
        )
        p.end()
        img = walk_pm.toImage()
        opaque = sum(
            1
            for y in range(0, 176, 2)
            for x in range(0, 176, 2)
            if img.pixelColor(x, y).alpha() > 0
        )
        assert opaque == 0, f"Expected cloud_cushion hidden on walk for {skin}"

    # Mini crown gracefully hides during sleeping while clover & cushion render cleanly
    for skin in ("storybook", "flocked_3d"):
        sleep_crown = QPixmap(176, 176)
        sleep_crown.fill(Qt.GlobalColor.transparent)
        p = QPainter(sleep_crown)
        draw_accessories(
            p,
            QRectF(24.0, 24.0, 128.0, 128.0),
            ("crown",),
            visual_state="sleeping",
            facing_right=True,
            skin=skin,
        )
        p.end()
        img = sleep_crown.toImage()
        opaque = sum(
            1
            for y in range(0, 176, 2)
            for x in range(0, 176, 2)
            if img.pixelColor(x, y).alpha() > 0
        )
        assert opaque == 0, f"Expected crown hidden on sleeping for {skin}"

    # Zero canvas-edge clipping across all 10 states and both skins on the 176x176 canvas
    all_states = (
        "idle",
        "walk",
        "happy",
        "eating",
        "thinking",
        "working",
        "studying",
        "sleeping",
        "tired",
        "alert",
    )
    for skin in ("storybook", "flocked_3d"):
        for state in all_states:
            pm = QPixmap(176, 176)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            draw_accessories(
                p,
                QRectF(24.0, 24.0, 128.0, 128.0),
                ("stardust_halo", "cloud_cushion", "music_notes", "crown"),
                visual_state=state,
                facing_right=True,
                skin=skin,
                frame_index=0,
            )
            p.end()
            img = pm.toImage()
            border_hits = (
                sum(1 for x in range(176) if img.pixelColor(x, 0).alpha() > 15)
                + sum(1 for x in range(176) if img.pixelColor(x, 175).alpha() > 15)
                + sum(1 for y in range(176) if img.pixelColor(0, y).alpha() > 15)
                + sum(1 for y in range(176) if img.pixelColor(175, y).alpha() > 15)
            )
            assert border_hits == 0, f"Edge clipping detected on {skin}/{state}: {border_hits} px"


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
        # Expanded single-surface transparent canvas: 128 + 2*24 = 176; inner sprite stays 128x128
        assert win.width() == 176
        assert win.height() == 176
        assert win.sprite_screen_rect().size() == renderer.frame_size()
        assert win.active_accessories == ()

        await bus.publish(
            EventName.ACCESSORIES_UPDATED,
            AccessoriesUpdatedPayload(active_ids=("stardust_halo", "cloud_cushion", "crown")),
        )
        qapp.processEvents()
        assert win.active_accessories == ("stardust_halo", "cloud_cushion", "crown")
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

        # Unlock stardust_halo (Lv.2) and emit wardrobe + quests
        engine.profile.level = 2
        profile_repo.save(engine.profile)
        await engine.emit_accessories()
        await engine.emit_daily_quests()
        qapp.processEvents()

        buttons = panel.accessory_buttons
        assert len(buttons) == len(ACCESSORY_CATALOG)
        assert buttons["stardust_halo"].isEnabled() is True
        assert buttons["crown"].isEnabled() is False
        assert len(panel.daily_quest_labels) == 3
        assert panel.claim_quest_reward_button.isEnabled() is False

        # Clicking unlocked stardust_halo button emits TOGGLE_ACCESSORY("stardust_halo")
        buttons["stardust_halo"].click()
        qapp.processEvents()
        await asyncio.sleep(0)
        assert any(t.accessory_id == "stardust_halo" for t in toggles)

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
        assert "Warm Stardust Halo" in panel.accessory_buttons["stardust_halo"].text()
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
    # Include legacy v0.4.0-v0.4.2 IDs ("glasses", "headphones", "scarf") to verify migration
    profile.active_accessories_json = json.dumps(["glasses", "headphones", "scarf", "crown"])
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
        assert set(comp.window.active_accessories) == {
            "stardust_halo",
            "music_notes",
            "cloud_cushion",
            "crown",
        }
        assert comp.status_panel.accessory_buttons["stardust_halo"].isChecked() is True
        assert comp.status_panel.accessory_buttons["music_notes"].isChecked() is True
        assert comp.status_panel.accessory_buttons["cloud_cushion"].isChecked() is True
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


# ---------------------------------------------------------------------------
# v0.4.3 UX & Stability Regression Tests (RadialMenu, Pomodoro Focus, 3D Skin)
# ---------------------------------------------------------------------------


def test_radial_menu_auto_closes_chat_bubble_and_prevents_retrigger(qapp: QApplication) -> None:
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from ai_pet.core.event_bus import ShowReplyPayload
    from ai_pet.ui.chat_bubble import ChatBubble
    from ai_pet.ui.pet_window import PetWindow
    from ai_pet.ui.sprite_renderer import SpriteRenderer

    cfg = AppConfig()
    bus = EventBus()
    renderer = SpriteRenderer("assets/sprites_flocked", scale=1.0)
    window = PetWindow(bus, renderer, cfg)
    bubble = ChatBubble(bus, cfg)
    clicks: list[object] = []
    bus.subscribe(EventName.PET_CLICKED, clicks.append)

    try:
        bubble.open_input()
        assert bubble.isVisible() is True

        # 1. Right-clicking PetWindow synchronously closes ChatBubble and opens RadialMenu
        window._open_context_menu(QPoint(100, 100))
        assert bubble.isVisible() is False
        assert window.radial_menu.isVisible() is True

        # 2. Stray background SHOW_REPLY must NOT reopen ChatBubble over RadialMenu
        bus.publish_sync(EventName.SHOW_REPLY, ShowReplyPayload(reply="不要擋住轉盤", emotion="happy"))
        assert bubble.isVisible() is False

        # 3. Left-clicking PetWindow to dismiss RadialMenu must NOT trigger PET_CLICKED or ChatBubble
        local = QPointF(64.0, 64.0)
        global_pt = QPointF(window.mapToGlobal(QPoint(64, 64)))
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            local,
            global_pt,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        release = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            local,
            global_pt,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        window.mousePressEvent(press)
        window.mouseReleaseEvent(release)
        assert window.radial_menu.isVisible() is False
        assert clicks == []
        assert bubble.isVisible() is False

        # 4. Opening RadialMenu and clicking "open_chat_input" closes RadialMenu and opens ChatBubble
        window._open_context_menu(QPoint(100, 100))
        assert window.radial_menu.isVisible() is True
        assert window.radial_menu.trigger_action_key("open_chat_input") is True
        assert window.radial_menu.isVisible() is False
        assert bubble.isVisible() is True
    finally:
        bubble.cleanup()
        window.cleanup()


@pytest.mark.asyncio
async def test_pomodoro_focus_blocks_pet_feed_and_defers_reminders_until_done(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import datetime, timedelta

    from ai_pet.core.event_bus import AlertPayload, CreateTodoPayload, FeedPetPayload, PetPettedPayload
    from ai_pet.core.fsm import BehaviorFSM, PetState
    from ai_pet.core.scheduler import Scheduler
    from ai_pet.storage.repositories import TodoRepository

    db = Database(":memory:")
    db.initialize()
    bus = EventBus()
    profile_repo = PetProfileRepository(db)
    activity_repo = ActivityLogRepository(db)
    settings_repo = SettingsRepository(db)
    todo_repo = TodoRepository(db)

    fsm = BehaviorFSM(bus, enable_roaming=True)
    engine = NurturingEngine(profile_repo, activity_repo, bus, settings_repo=settings_repo)
    now_ref = [datetime(2026, 12, 6, 14, 0, 0)]
    scheduler = Scheduler(
        bus,
        engine,
        todo_repo,
        proactive_care_enabled=True,
        sit_reminder_minutes=30,
        now_provider=lambda: now_ref[0],
    )
    unsubs = [*fsm.register_handlers(), *engine.register_handlers(), *scheduler.register_handlers()]

    replies: list[object] = []
    alerts: list[AlertPayload] = []
    pomo_done: list[object] = []
    bus.subscribe(EventName.SHOW_REPLY, replies.append)
    bus.subscribe(EventName.ALERT, alerts.append)
    bus.subscribe(EventName.POMODORO_COMPLETED, pomo_done.append)

    try:
        # Start a 25-minute Pomodoro (due at 14:25)
        await bus.publish(
            EventName.CREATE_TODO,
            CreateTodoPayload(title="寫論文", kind="pomodoro", due_minutes=25),
        )
        assert fsm.state == PetState.STUDYING
        assert engine.pomodoro_active is True
        assert scheduler.is_pomodoro_active() is True
        replies.clear()
        alerts.clear()

        # 1. Petting & feeding are blocked silently across FSM and NurturingEngine
        xp_before = engine.profile.xp
        mood_before = engine.profile.mood
        energy_before = engine.profile.energy
        await bus.publish(EventName.PET_PETTED, PetPettedPayload(intensity=1.0))
        await bus.publish(EventName.FEED_PET, FeedPetPayload(snack="cookie"))
        assert fsm.state == PetState.STUDYING
        assert engine.profile.xp == xp_before
        assert engine.profile.mood == mood_before
        assert engine.profile.energy == energy_before
        assert replies == []

        # 2. Non-pomodoro ALERT and proactive sit/system-health checks are suppressed
        await bus.publish(EventName.ALERT, AlertPayload(title="系統負載偏高", message="CPU 95%", source="system"))
        assert fsm.state == PetState.STUDYING
        alerts.clear()

        now_ref[0] = datetime(2026, 12, 6, 15, 0, 0)
        assert await scheduler.check_sit_reminder(now=now_ref[0]) is False
        assert replies == []

        # Mock high CPU/RAM during Pomodoro -> no alert emitted
        class _FakeMem:
            percent = 96.0

        import psutil

        monkeypatch.setattr(psutil, "cpu_percent", lambda interval=0.0: 95.0)
        monkeypatch.setattr(psutil, "virtual_memory", lambda: _FakeMem())
        await scheduler.check_system_health(emit_alert=True, require_sustained=False)
        assert alerts == []

        # 3. Create a reminder due BEFORE the Pomodoro finishes
        pomo_records = [r for r in todo_repo.list_all() if r.kind == "pomodoro"]
        assert len(pomo_records) == 1
        pomo_due = pomo_records[0].due_at
        assert pomo_due is not None
        mid_time = pomo_due - timedelta(minutes=5)
        rem = todo_repo.create(title="回覆郵件", kind="reminder", due_at=mid_time)

        # At mid_time, reminder is due, but Pomodoro is still running -> MUST be deferred!
        processed_mid = await scheduler.check_due_reminders(now=mid_time)
        assert processed_mid == []
        assert alerts == []
        rem_mid = todo_repo.get(rem.id)
        assert rem_mid is not None and rem_mid.status == "pending"

        # 4. At pomo_due + 1s, Pomodoro finishes AND deferred reminder fires immediately!
        processed_end = await scheduler.check_due_reminders(now=pomo_due + timedelta(seconds=1))
        assert len(processed_end) == 2
        assert len(pomo_done) == 1
        assert fsm.studying_active is False
        assert engine.pomodoro_active is False
        rem_after = todo_repo.get(rem.id)
        assert rem_after is not None and rem_after.status == "done"
        assert {a.source for a in alerts} == {"pomodoro", "reminder"}
        rem_alert = next(a for a in alerts if a.source == "reminder")
        assert "回覆郵件" in rem_alert.message
        assert rem_alert.snoozable is True
    finally:
        for u in unsubs:
            u()
        db.close()


def test_pomodoro_ui_disables_hover_pet_feed_buttons_and_sounds(qapp: QApplication) -> None:
    from PySide6.QtCore import QPoint

    from ai_pet.core.event_bus import FeedPetPayload, PetPettedPayload, PomodoroPayload
    from ai_pet.ui.pet_window import PetWindow
    from ai_pet.ui.sound_manager import SoundManager
    from ai_pet.ui.sprite_renderer import SpriteRenderer
    from ai_pet.ui.status_panel import StatusPanel

    class _RecordingSoundBackend:
        def __init__(self) -> None:
            self.played: list[str] = []

        def play(self, key: str, volume: float) -> bool:
            del volume
            self.played.append(key)
            return True

    cfg = AppConfig()
    cfg.sound.respect_quiet_hours = False
    bus = EventBus()
    renderer = SpriteRenderer("assets/sprites_flocked", scale=1.0)
    window = PetWindow(bus, renderer, cfg)
    panel = StatusPanel(bus, cfg)
    sound_backend = _RecordingSoundBackend()
    sound_mgr = SoundManager(bus, cfg, backend=sound_backend)

    petted_events: list[object] = []
    feed_events: list[object] = []
    bus.subscribe(EventName.PET_PETTED, petted_events.append)
    bus.subscribe(EventName.FEED_PET, feed_events.append)

    try:
        # Enter Pomodoro focus mode
        bus.publish_sync(
            EventName.POMODORO_STARTED,
            PomodoroPayload(todo_id=1, title="專注閱讀", duration_minutes=25),
        )
        assert sound_backend.played == ["pomodoro_start"]

        # 1. Hovering/rubbing cursor over PetWindow must NOT trigger petting
        for x in (20, 60, 20, 60, 20, 60):
            window._track_petting(x)
        assert petted_events == []

        # 2. Feeding micro-animation & RadialMenu feed_pet are blocked
        bus.publish_sync(EventName.FEED_PET, FeedPetPayload(snack="cookie"))
        assert window.active_micro_action is None
        window._open_context_menu(QPoint(100, 100))
        assert window.radial_menu.is_action_disabled("feed_pet") is True
        assert window.radial_menu.trigger_action_key("feed_pet") is False
        window.radial_menu.close_menu()

        # 3. StatusPanel pet & feed buttons are disabled during Pomodoro
        assert panel.pet_button.isEnabled() is False
        assert panel.feed_button.isEnabled() is False

        # 4. SoundManager suppresses pet & feed sounds during Pomodoro
        bus.publish_sync(EventName.PET_PETTED, PetPettedPayload(intensity=1.0))
        assert sound_backend.played == ["pomodoro_start"]

        # 5. Completing Pomodoro unlocks StatusPanel buttons again
        bus.publish_sync(
            EventName.POMODORO_COMPLETED,
            PomodoroPayload(todo_id=1, title="專注閱讀", duration_minutes=25),
        )
        assert panel.pet_button.isEnabled() is True
        assert panel.feed_button.isEnabled() is True
        assert "pomodoro_done" in sound_backend.played
    finally:
        sound_mgr.cleanup()
        panel.cleanup()
        window.cleanup()


def test_pet_window_skips_set_mask_on_win32_translucent(qapp: QApplication) -> None:
    import sys

    from ai_pet.ui.pet_window import PetWindow
    from ai_pet.ui.sprite_renderer import SpriteRenderer

    cfg = AppConfig()
    bus = EventBus()
    renderer = SpriteRenderer("assets/sprites_flocked", scale=1.0)
    window = PetWindow(bus, renderer, cfg)
    try:
        window._update_window_mask()
        if sys.platform == "win32":
            # Skipping SetWindowRgn on WA_TranslucentBackground prevents Windows DWM
            # from dropping soft-alpha flocked_3d frames during rapid animations.
            assert window.mask().isEmpty() is True
    finally:
        window.cleanup()


