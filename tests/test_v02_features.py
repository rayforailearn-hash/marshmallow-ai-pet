"""Comprehensive unit & integration tests for v0.2 features (#13, #14, #15, #9, #10, #2, #12)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

from pydantic_ai.models.test import TestModel
from PySide6.QtWidgets import QApplication
import pytest

from ai_pet.ai.memory import MemoryManager
from ai_pet.config import AppConfig, is_api_key_configured, load_config, save_config
from ai_pet.core.event_bus import (
    AddMemoryPayload,
    AlertPayload,
    DeleteMemoryPayload,
    DndChangedPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    FullscreenChangedPayload,
    LanguageChangedPayload,
    MemoriesLoadedPayload,
    MemoryItemView,
    PetPettedPayload,
    PomodoroPayload,
    RequestMemoriesPayload,
    ShowReplyPayload,
    TodoItemView,
    TodosUpdatedPayload,
    UpdateMemoryPayload,
)
from ai_pet.core.fsm import BehaviorFSM, PetState
from ai_pet.core.nurturing import NurturingEngine
from ai_pet.core.scheduler import Scheduler
from ai_pet.main import configure_logging, create_app_components, shutdown_components
from ai_pet.storage.database import CURRENT_SCHEMA_VERSION, Database
from ai_pet.storage.repositories import (
    ActivityLogRepository,
    ConversationRepository,
    MemoryRepository,
    PetProfileRepository,
    SettingsRepository,
    TodoRepository,
)
from ai_pet.tools.launcher_tool import LaunchAppTool
from ai_pet.ui.fullscreen_monitor import FullscreenMonitor
from ai_pet.ui.hotkey_manager import MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, HotkeyManager, parse_hotkey
from ai_pet.ui.settings_dialog import SettingsDialog
from ai_pet.ui.sprite_renderer import SpriteRenderer
from ai_pet.ui.status_panel import StatusPanel

# ---------------------------------------------------------------------------
# 1. Rotating file logging
# ---------------------------------------------------------------------------


def test_configure_logging_writes_utf8_rotating_log_idempotently(tmp_path: Path) -> None:
    log_file = tmp_path / "logs" / "ai_pet.log"
    root = logging.getLogger()
    before_handlers = list(root.handlers)
    try:
        p1 = configure_logging(log_file)
        p2 = configure_logging(log_file)
        assert p1 == log_file and p2 == log_file
        matching = [
            h
            for h in root.handlers
            if isinstance(h, RotatingFileHandler)
            and Path(h.baseFilename).resolve() == log_file.resolve()
        ]
        assert len(matching) == 1

        test_logger = logging.getLogger("ai_pet.test_log")
        test_logger.info("棉花糖日誌測試")
        matching[0].flush()
        assert "棉花糖日誌測試" in log_file.read_text(encoding="utf-8")
    finally:
        for h in list(root.handlers):
            if h not in before_handlers:
                root.removeHandler(h)
                h.close()


# ---------------------------------------------------------------------------
# 2. #15 SQLite PRAGMA user_version migration + persisted cooldowns + name sync
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sqlite_v0_to_v2_migration_and_persisted_cooldowns(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy_v0.db"
    # Simulate an old v0.1 database (user_version = 0, no app_settings table)
    raw = sqlite3.connect(str(db_file))
    raw.execute(
        """
        CREATE TABLE pet_profile (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL DEFAULT '柴柴',
            species TEXT NOT NULL DEFAULT 'shiba_inu',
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
        """
    )
    now_iso = datetime.now().isoformat()
    raw.execute(
        "INSERT INTO pet_profile (id, name, species, level, xp, last_tick_at, updated_at) "
        "VALUES (1, '舊柴柴', 'shiba_inu', 4, 33, ?, ?)",
        (now_iso, now_iso),
    )
    raw.execute("PRAGMA user_version = 0;")
    raw.commit()
    raw.close()

    # Open with v0.2 Database -> migrates to CURRENT_SCHEMA_VERSION while keeping level=4
    db1 = Database(db_file)
    db1.initialize()
    try:
        assert db1.get_schema_version() == CURRENT_SCHEMA_VERSION
        profile_repo = PetProfileRepository(db1)
        activity_repo = ActivityLogRepository(db1)
        settings_repo = SettingsRepository(db1)
        bus = EventBus()

        eng1 = NurturingEngine(
            profile_repo,
            activity_repo,
            bus,
            pet_name="棉花糖",
            species="pomeranian",
            pet_cooldown_s=180.0,
            feed_cooldown_s=1800.0,
            settings_repo=settings_repo,
        )
        assert eng1.profile.level == 4
        assert eng1.profile.name == "棉花糖"
        assert eng1.profile.species == "pomeranian"

        t0 = datetime(2026, 12, 5, 10, 0, 0)
        ok_pet, _ = await eng1.pet(now=t0)
        ok_feed, _ = await eng1.feed("cookie", now=t0)
        assert ok_pet is True and ok_feed is True

        # Sync identity explicitly
        eng1.sync_profile_identity("小白球")
        assert eng1.profile.name == "小白球"
    finally:
        db1.close()

    # Reopen fresh engine -> cooldowns MUST survive restart!
    db2 = Database(db_file)
    db2.initialize()
    try:
        eng2 = NurturingEngine(
            PetProfileRepository(db2),
            ActivityLogRepository(db2),
            EventBus(),
            pet_name="小白球",
            species="pomeranian",
            pet_cooldown_s=180.0,
            feed_cooldown_s=1800.0,
            settings_repo=SettingsRepository(db2),
        )
        assert eng2.profile.name == "小白球"
        # Still inside cooldowns 60s later -> blocked
        t1 = datetime(2026, 12, 5, 10, 1, 0)
        ok_pet_again, _ = await eng2.pet(now=t1)
        ok_feed_again, _ = await eng2.feed("cookie", now=t1)
        assert ok_pet_again is False
        assert ok_feed_again is False

        # Past cooldowns 40m later -> allowed
        t2 = datetime(2026, 12, 5, 10, 40, 0)
        ok_pet_later, _ = await eng2.pet(now=t2)
        ok_feed_later, _ = await eng2.feed("cookie", now=t2)
        assert ok_pet_later is True
        assert ok_feed_later is True
    finally:
        db2.close()


# ---------------------------------------------------------------------------
# 3. #9 Long-term memory CRUD & StatusPanel 3rd tab
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_memory_crud_eventbus_and_status_panel_tab(qapp: QApplication) -> None:
    db = Database(":memory:")
    db.initialize()
    bus = EventBus()
    mem_mgr = MemoryManager(ConversationRepository(db), MemoryRepository(db))
    unsubs = mem_mgr.register_handlers(bus)
    panel = StatusPanel(bus, AppConfig())

    try:
        assert panel.tab_widget.count() == 4
        assert panel.tab_widget.tabText(2) == "長期記憶"
        assert panel.tab_widget.tabText(3) == "衣櫥與任務"

        # Add two memories via EventBus
        await bus.publish(
            EventName.ADD_MEMORY,
            AddMemoryPayload(content="主人喜歡喝無糖拿鐵", category="preference", importance=3),
        )
        await bus.publish(
            EventName.ADD_MEMORY,
            AddMemoryPayload(content="目前在開發 Agent_1 專案", category="project", importance=5),
        )
        assert len(panel.memory_items) == 2
        assert panel.memory_list.count() == 2

        # Search filter
        await bus.publish(EventName.REQUEST_MEMORIES, RequestMemoriesPayload(query="拿鐵"))
        assert len(panel.memory_items) == 1
        assert "拿鐵" in panel.memory_items[0].content

        # Edit selected memory
        target_id = panel.memory_items[0].id
        await bus.publish(
            EventName.UPDATE_MEMORY,
            UpdateMemoryPayload(
                memory_id=target_id,
                content="主人每天早上都喝冰拿鐵",
                category="habit",
                importance=4,
            ),
        )
        await bus.publish(EventName.REQUEST_MEMORIES, RequestMemoriesPayload(query=""))
        updated = [m for m in panel.memory_items if m.id == target_id][0]
        assert updated.content == "主人每天早上都喝冰拿鐵"
        assert updated.category == "habit"
        assert updated.importance == 4

        # Delete memory
        await bus.publish(EventName.DELETE_MEMORY, DeleteMemoryPayload(memory_id=target_id))
        assert all(m.id != target_id for m in panel.memory_items)
        assert len(panel.memory_items) == 1
    finally:
        panel.cleanup()
        for u in unsubs:
            u()
        db.close()
        qapp.processEvents()


# ---------------------------------------------------------------------------
# 4. #10 Proactive system health & sit-too-long care
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_proactive_system_health_sustained_cooldown_and_sit_reminder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = Database(":memory:")
    db.initialize()
    bus = EventBus()
    nurturing = NurturingEngine(PetProfileRepository(db), ActivityLogRepository(db), bus)
    now_box = [datetime(2026, 12, 5, 14, 0, 0)]
    sched = Scheduler(
        bus,
        nurturing,
        TodoRepository(db),
        proactive_care_enabled=True,
        cpu_threshold=85.0,
        mem_threshold=90.0,
        sit_reminder_minutes=60,
        quiet_hours=("00:30", "07:30"),
        health_cooldown_s=900.0,
        now_provider=lambda: now_box[0],
    )
    unsubs = sched.register_handlers()

    alerts: list[AlertPayload] = []
    replies: list[ShowReplyPayload] = []
    bus.subscribe(EventName.ALERT, alerts.append)
    bus.subscribe(EventName.SHOW_REPLY, replies.append)

    fake_psutil = SimpleNamespace(
        cpu_percent=lambda interval=0.0: 95.0,
        virtual_memory=lambda: SimpleNamespace(percent=50.0),
    )
    monkeypatch.setitem(sys.modules, "psutil", fake_psutil)

    try:
        # 1st high-load check with require_sustained=True does not alert yet
        await sched.check_system_health(emit_alert=True, require_sustained=True, now=now_box[0])
        assert len(alerts) == 0

        # 2nd consecutive high-load check alerts once
        now_box[0] += timedelta(minutes=1)
        await sched.check_system_health(emit_alert=True, require_sustained=True, now=now_box[0])
        assert len(alerts) == 1
        assert "CPU" in alerts[0].message

        # Within 15-min cooldown -> suppressed even after 2 more spikes
        now_box[0] += timedelta(minutes=2)
        await sched.check_system_health(emit_alert=True, require_sustained=True, now=now_box[0])
        now_box[0] += timedelta(minutes=1)
        await sched.check_system_health(emit_alert=True, require_sustained=True, now=now_box[0])
        assert len(alerts) == 1

        # Sit reminder: not due at 30m, fires at 65m
        assert await sched.check_sit_reminder(now=datetime(2026, 12, 5, 14, 30, 0)) is False
        assert await sched.check_sit_reminder(now=datetime(2026, 12, 5, 15, 5, 0)) is True
        assert len(replies) == 1 and "喝口水" in replies[0].reply

        # Suppressed during quiet hours (02:00)
        assert await sched.check_sit_reminder(now=datetime(2026, 12, 6, 2, 0, 0)) is False

        # Suppressed during DND
        await bus.publish(EventName.DND_CHANGED, DndChangedPayload(enabled=True))
        assert await sched.check_sit_reminder(now=datetime(2026, 12, 6, 15, 0, 0)) is False
    finally:
        for u in unsubs:
            u()
        db.close()


# ---------------------------------------------------------------------------
# 5. #2 Whitelisted App / URL Launcher security & execution
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_launch_app_tool_strict_whitelist_and_security_guards(tmp_path: Path) -> None:
    valid_file = tmp_path / "notes.txt"
    valid_file.write_text("hello", encoding="utf-8")

    cfg = AppConfig()
    cfg.assistant.app_whitelist = {
        "docs": "https://docs.python.org/3/",
        "notes": str(valid_file),
        "bad_scheme": "javascript:alert(1)",
        "missing": str(tmp_path / "does_not_exist.exe"),
    }

    opened_urls: list[str] = []
    opened_paths: list[Path] = []
    tool = LaunchAppTool(
        cfg,
        url_opener=lambda u: (opened_urls.append(u), True)[1],
        path_opener=lambda p: (opened_paths.append(p), True)[1],
    )

    res_list = await tool.execute(action="list")
    assert res_list["ok"] is True
    assert set(res_list["aliases"]) == {"docs", "notes", "bad_scheme", "missing"}

    # Whitelisted HTTPS URL (case-insensitive alias)
    res_url = await tool.execute(action="launch", alias="DOCS")
    assert res_url["ok"] is True and res_url["target_type"] == "url"
    assert opened_urls == ["https://docs.python.org/3/"]

    # Whitelisted existing local file
    res_file = await tool.execute(action="launch", alias="notes")
    assert res_file["ok"] is True and res_file["target_type"] == "file"
    assert opened_paths == [valid_file]

    # Arbitrary path / shell command NOT in whitelist -> rejected!
    res_arbitrary = await tool.execute(action="launch", alias="cmd.exe /c dir")
    assert res_arbitrary["ok"] is False

    # Forbidden scheme -> rejected!
    res_js = await tool.execute(action="launch", alias="bad_scheme")
    assert res_js["ok"] is False

    # Missing path -> rejected!
    res_missing = await tool.execute(action="launch", alias="missing")
    assert res_missing["ok"] is False


# ---------------------------------------------------------------------------
# 6. #13 FullscreenMonitor & #14 HotkeyManager
# ---------------------------------------------------------------------------


def test_fullscreen_monitor_and_hotkey_manager_unit(qapp: QApplication) -> None:
    bus = EventBus()
    fs_events: list[FullscreenChangedPayload] = []
    bus.subscribe(EventName.FULLSCREEN_CHANGED, fs_events.append)

    state = [False]
    monitor = FullscreenMonitor(bus, enabled=True, poll_interval_s=1.0, detector=lambda: state[0])
    try:
        assert monitor.poll_once() is False
        assert fs_events == []

        state[0] = True
        assert monitor.poll_once() is True
        assert fs_events[-1].active is True

        # Repeated True does not re-emit
        assert monitor.poll_once() is True
        assert len(fs_events) == 1

        # Disabling while fullscreen releases cleanly
        monitor.reconfigure(enabled=False)
        assert fs_events[-1].active is False
    finally:
        monitor.cleanup()

    # Hotkey parser checks
    parsed = parse_hotkey("Ctrl+Shift+Space")
    assert parsed == (MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, 0x20)
    assert parse_hotkey("Space") is None  # bare key without modifier rejected
    assert parse_hotkey("") is None

    # HotkeyManager registration, dispatch & cleanup with injected backend
    registered_ids: dict[int, tuple[int, int]] = {}
    chat_opened: list[object] = []
    panel_opened: list[object] = []
    bus.subscribe(EventName.OPEN_CHAT_INPUT, chat_opened.append)
    bus.subscribe(EventName.OPEN_STATUS_PANEL, panel_opened.append)

    hm = HotkeyManager(
        bus,
        qapp,
        enabled=True,
        hotkey_chat="Ctrl+Shift+Space",
        hotkey_todo="Ctrl+Shift+T",
        register_fn=lambda hid, mod, vk: (registered_ids.__setitem__(hid, (mod, vk)), True)[1],
        unregister_fn=lambda hid: registered_ids.pop(hid, None) is not None,
    )
    try:
        res = hm.register_all()
        assert res == {"chat": True, "todo": True, "screenshot": True}
        assert len(registered_ids) == 3

        assert hm.handle_hotkey_id(HotkeyManager._CHAT_ID) is True
        assert hm.handle_hotkey_id(HotkeyManager._TODO_ID) is True
        assert len(chat_opened) == 1
        assert len(panel_opened) == 1
    finally:
        hm.cleanup()
        assert registered_ids == {}


# ---------------------------------------------------------------------------
# 7. #12 SettingsDialog + save_config + Full main.py v0.2 live-apply integration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_settings_dialog_save_config_secret_safety_and_live_integration(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_val = "sk-test-secret-never-write-to-yaml-1234567890"
    monkeypatch.setenv("TEST_V02_API_KEY", secret_val)
    assert is_api_key_configured("TEST_V02_API_KEY") is True
    assert is_api_key_configured("TEST_V02_MISSING_KEY") is False

    cfg_file = tmp_path / "config.yaml"
    cfg = AppConfig()
    cfg.llm.api_key_env = "TEST_V02_API_KEY"
    cfg.pet.enable_roaming = False
    save_config(cfg, cfg_file)
    yaml_text = cfg_file.read_text(encoding="utf-8")
    assert secret_val not in yaml_text
    assert "TEST_V02_API_KEY" in yaml_text

    loop = asyncio.get_running_loop()
    fs_state = [False]
    registered_hotkeys: dict[int, tuple[int, int]] = {}
    components = create_app_components(
        config=load_config(cfg_file, env_path=None),
        app=qapp,
        loop=loop,
        start_tick=False,
        start_scheduler=False,
        db_path=":memory:",
        model=TestModel(call_tools=[], custom_output_args={"reply": "OK", "emotion": "happy"}),
        config_path=cfg_file,
        fullscreen_detector=lambda: fs_state[0],
        hotkey_register_fn=lambda hid, mod, vk: (registered_hotkeys.__setitem__(hid, (mod, vk)), True)[1],
        hotkey_unregister_fn=lambda hid: registered_hotkeys.pop(hid, None) is not None,
    )

    try:
        # 1. Fullscreen auto-DND hides window and silences DND without mutating manual DND
        components.window.show()
        assert components.dnd_enabled is False
        fs_state[0] = True
        components.fullscreen_monitor.poll_once()
        await asyncio.sleep(0.05)
        assert components.fullscreen_active is True
        assert components.dnd_enabled is True
        assert components.manual_dnd_enabled is False
        assert components.window.isVisible() is False

        fs_state[0] = False
        components.fullscreen_monitor.poll_once()
        await asyncio.sleep(0.05)
        assert components.fullscreen_active is False
        assert components.dnd_enabled is False
        assert components.window.isVisible() is True

        # 2. SettingsDialog opens on OPEN_SETTINGS, hides secret value, validates & live-applies
        await components.event_bus.publish(EventName.OPEN_SETTINGS, None)
        dlg = components.settings_dialog
        assert isinstance(dlg, SettingsDialog)
        assert secret_val not in dlg.key_status_label.text()
        assert "已設定" in dlg.key_status_label.text()

        # Invalid quiet hours shows inline error banner without saving
        dlg._quiet_start_input.setText("99:99")
        assert dlg.save_settings() is False
        assert dlg.error_banner.isHidden() is False

        # Valid edit saves to config.yaml and live-applies across subsystems
        dlg._quiet_start_input.setText("01:00")
        dlg.pet_name_input.setText("雪球")
        dlg._wl_alias_input.setText("py")
        dlg._wl_target_input.setText("https://python.org")
        dlg._on_add_whitelist_clicked()
        assert dlg.save_settings() is True
        await asyncio.sleep(0.05)

        assert components.config.pet.name == "雪球"
        assert components.nurturing.profile.name == "雪球"
        assert components.config.assistant.app_whitelist == {"py": "https://python.org"}
        saved_yaml = cfg_file.read_text(encoding="utf-8")
        assert "雪球" in saved_yaml
        assert secret_val not in saved_yaml

        # Live-updated LaunchAppTool immediately sees the new whitelist entry
        tool_res = await components.tool_registry.execute("launch_app", action="list")
        assert tool_res["aliases"] == ["py"]
    finally:
        shutdown_components(components, stop_loop=False)
        qapp.processEvents()


# ---------------------------------------------------------------------------
# 8. Pomodoro studying sprite animation & full-duration STUDYING FSM behavior
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pomodoro_studying_sprites_fsm_and_renderer(
    qapp: QApplication,
    repo_root: Path,
    tmp_path: Path,
) -> None:
    import json

    from PIL import Image

    del qapp
    sprites_dir = repo_root / "assets" / "sprites"
    manifest = json.loads((sprites_dir / "manifest.json").read_text(encoding="utf-8"))
    assert "studying" in manifest["states"]
    study_entry = manifest["states"]["studying"]
    assert study_entry["loop"] is True
    assert 4 <= study_entry["fps"] <= 6
    assert len(study_entry["frames"]) == 4

    for rel_path in study_entry["frames"]:
        png_path = sprites_dir / rel_path
        assert png_path.is_file(), f"Missing studying sprite frame: {png_path}"
        with Image.open(png_path) as img:
            assert img.size == (128, 128)
            assert img.mode == "RGBA"
            assert img.getchannel("A").getpixel((0, 0)) == 0

    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.0)
    assert "studying" in renderer.available_states
    assert renderer.is_using_fallback("studying") is False
    renderer.set_state(PetState.STUDYING.value)
    assert renderer.current_state == "studying"
    assert not renderer.current_pixmap().isNull()

    # Fallback renderer also draws studying cleanly when sprites dir is missing
    fallback = SpriteRenderer(sprites_dir=tmp_path / "no_sprites", scale=1.0)
    fallback.set_state("studying")
    assert fallback.current_state == "studying"
    assert not fallback.current_pixmap().isNull()

    # FSM Pomodoro STUDYING lifecycle
    bus = EventBus()
    fsm = BehaviorFSM(bus, enable_roaming=True, quiet_hours=("00:30", "07:30"), roam_interval_s=5.0)
    unsubs = fsm.register_handlers()
    daytime = datetime(2026, 12, 5, 14, 0, 0)
    try:
        # Starting Pomodoro puts Marshmallow into STUDYING indefinitely (no roaming)
        await bus.publish(
            EventName.POMODORO_STARTED,
            PomodoroPayload(todo_id=1, title="讀書專注", duration_minutes=25),
        )
        assert fsm.studying_active is True
        assert fsm.state == PetState.STUDYING

        await fsm.tick(20.0, now=daytime)
        assert fsm.state == PetState.STUDYING

        # Petting interrupts temporarily with HAPPY, then returns to STUDYING on expiry
        await bus.publish(EventName.PET_PETTED, PetPettedPayload(intensity=1.0))
        assert fsm.state == PetState.HAPPY
        await fsm.tick(4.0, now=daytime)
        assert fsm.state == PetState.STUDYING

        # Feeding interrupts with EATING, then returns to STUDYING on expiry
        await bus.publish(EventName.FEED_PET, FeedPetPayload(snack="cookie"))
        assert fsm.state == PetState.EATING
        await fsm.tick(4.0, now=daytime)
        assert fsm.state == PetState.STUDYING

        # Dragging interrupts with DRAGGING, then returns to STUDYING on release
        await bus.publish(EventName.DRAG_STARTED, None)
        assert fsm.state == PetState.DRAGGING
        await bus.publish(EventName.DRAG_ENDED, None)
        assert fsm.state == PetState.STUDYING

        # Completing Pomodoro exits STUDYING back to IDLE
        await bus.publish(
            EventName.POMODORO_COMPLETED,
            PomodoroPayload(todo_id=1, title="讀書專注", duration_minutes=25),
        )
        assert fsm.studying_active is False
        assert fsm.state == PetState.IDLE

        # Startup/cancel sync via TODOS_UPDATED activates & deactivates STUDYING
        await bus.publish(
            EventName.TODOS_UPDATED,
            TodosUpdatedPayload(
                items=(TodoItemView(id=2, title="復原番茄鐘", kind="pomodoro", status="pending"),)
            ),
        )
        assert fsm.studying_active is True
        assert fsm.state == PetState.STUDYING

        await bus.publish(EventName.TODOS_UPDATED, TodosUpdatedPayload(items=()))
        assert fsm.studying_active is False
        assert fsm.state == PetState.IDLE
    finally:
        for u in unsubs:
            u()


# ---------------------------------------------------------------------------
# 9. StatusPanel bilingual zh_TW / en toggle & SQLite persistence
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_status_panel_bilingual_language_toggle_and_persistence(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "lang_persist.db"
    loop = asyncio.get_running_loop()

    # Session 1: default zh_TW -> click language button -> switches to English & persists in SQLite
    comp1 = create_app_components(
        config=AppConfig(),
        app=qapp,
        loop=loop,
        start_tick=False,
        start_scheduler=False,
        db_path=db_file,
        model=TestModel(call_tools=[], custom_output_args={"reply": "Hi", "emotion": "happy"}),
    )
    try:
        panel = comp1.status_panel
        assert panel.language == "zh_TW"
        assert panel.tab_widget.tabText(0) == "狀態與待辦"
        assert panel.pet_button.text() == "摸頭"

        panel.refresh_todos(
            TodosUpdatedPayload(
                items=(TodoItemView(id=1, title="Read docs", kind="todo", status="done"),)
            )
        )
        panel.refresh_memories(
            MemoriesLoadedPayload(
                items=(MemoryItemView(id=1, category="preference", content="Likes tea", importance=3),)
            )
        )

        # Click toggle -> switch ALL windows, menus, and core replies to English
        panel.language_button.click()
        await asyncio.sleep(0.05)

        assert panel.language == "en"
        assert comp1.ui_language == "en"
        assert panel.tab_widget.tabText(0) == "Status & Todos"
        assert panel.tab_widget.tabText(1) == "Quick Notes"
        assert panel.tab_widget.tabText(2) == "Memories"
        assert panel.pet_button.text() == "Pet"
        assert panel.feed_button.text() == "Feed Cookie"
        assert panel.add_memory_button.text() == "Add Memory"
        assert "[Todo]" in panel.todo_list.item(0).text()
        assert "[Done]" in panel.todo_list.item(0).text()
        assert "[Preference ★★★]" in panel.memory_list.item(0).text()
        assert panel.language_button.text() == "🌐 中文"

        # SettingsDialog switched all 4 tabs & buttons to English
        dlg = comp1.settings_dialog
        assert dlg.language == "en"
        assert dlg.tabs.tabText(0) == "Appearance & Schedule"
        assert dlg.tabs.tabText(1) == "AI Model"
        assert dlg.tabs.tabText(2) == "Assistant & Hotkeys"
        assert dlg.tabs.tabText(3) == "Sound & DND"
        assert dlg.save_button.text() == "Save & Apply"

        # ChatBubble switched buttons & emotion labels to English
        bubble = comp1.chat_bubble
        assert bubble.language == "en"
        assert bubble.send_button.text() == "Send"
        assert bubble.translate_button.text() == "Translate Clipboard"
        assert bubble.summarize_button.text() == "Summarize Clipboard"
        assert bubble.system_stats_button.text() == "System Status"
        assert bubble.copy_button.text() == "Copy"

        # MarshmallowTray switched menu items to English
        tray = comp1.tray
        assert tray.language == "en"
        assert tray.actions_map["toggle_visibility"].text() == "Show / Hide Pet"
        assert tray.actions_map["open_settings"].text() == "Settings"
        assert tray.actions_map["quit"].text() == "Quit Safely"

        # PetWindow right-click menu switched to English
        assert comp1.window.language == "en"
        ctx_menu = comp1.window.create_context_menu()
        ctx_labels = {act.objectName(): act.text() for act in ctx_menu.actions() if act.objectName()}
        assert ctx_labels["open_chat_input"] == "Open Chat Bubble"
        assert ctx_labels["feed_pet"] == "Feed Cookie"
        assert ctx_labels["open_status_panel"] == "Companion Status Panel"
        ctx_menu.close()

        # AI System Prompt reflects English mode
        from ai_pet.ai.prompt import build_system_prompt
        from ai_pet.ai.schemas import PetAgentDeps

        en_prompt = build_system_prompt(PetAgentDeps(language="en"))
        assert "**English**" in en_prompt
    finally:
        shutdown_components(comp1, stop_loop=False)
        qapp.processEvents()

    # Session 2: reopen same SQLite DB -> English preference restored across ALL UI surfaces!
    comp2 = create_app_components(
        config=AppConfig(),
        app=qapp,
        loop=loop,
        start_tick=False,
        start_scheduler=False,
        db_path=db_file,
        model=TestModel(call_tools=[], custom_output_args={"reply": "Hi", "emotion": "happy"}),
    )
    try:
        assert comp2.ui_language == "en"
        assert comp2.status_panel.language == "en"
        assert comp2.settings_dialog.language == "en"
        assert comp2.chat_bubble.language == "en"
        assert comp2.tray.language == "en"
        assert comp2.window.language == "en"
        assert comp2.status_panel.tab_widget.tabText(0) == "Status & Todos"
        assert comp2.settings_dialog.tabs.tabText(1) == "AI Model"

        # Switch back to zh_TW via EventBus -> every component returns to Chinese
        await comp2.event_bus.publish(
            EventName.SET_LANGUAGE,
            LanguageChangedPayload(language="zh_TW"),
        )
        assert comp2.ui_language == "zh_TW"
        assert comp2.status_panel.tab_widget.tabText(0) == "狀態與待辦"
        assert comp2.settings_dialog.tabs.tabText(1) == "AI 模型"
        assert comp2.chat_bubble.send_button.text() == "送出"
        assert comp2.tray.actions_map["open_settings"].text() == "設定"
    finally:
        shutdown_components(comp2, stop_loop=False)
        qapp.processEvents()


# ---------------------------------------------------------------------------
# 10. Windows StartupManager & SettingsDialog auto_start integration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_windows_startup_manager_and_settings_toggle(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    from ai_pet.core.startup_manager import StartupManager, build_startup_command

    # Command builder prefers pythonw.exe when available and safely quotes workdir/config
    fake_venv = tmp_path / "venv"
    fake_venv.mkdir()
    fake_py = fake_venv / "python.exe"
    fake_pyw = fake_venv / "pythonw.exe"
    fake_py.write_text("", encoding="utf-8")
    fake_pyw.write_text("", encoding="utf-8")

    cmd = build_startup_command(
        python_executable=fake_py,
        workdir=tmp_path,
        config_path=tmp_path / "config.yaml",
        frozen=False,
    )
    assert "pythonw.exe" in cmd
    assert "-m ai_pet.main" in cmd
    assert "--workdir" in cmd
    assert "--config" in cmd

    frozen_cmd = build_startup_command(
        python_executable=tmp_path / "Marshmallow.exe",
        workdir=tmp_path,
        frozen=True,
    )
    assert "Marshmallow.exe" in frozen_cmd
    assert "-m ai_pet.main" not in frozen_cmd

    # Injectable in-memory registry store (never touches real HKCU)
    reg_store: dict[str, str] = {}
    sm = StartupManager(
        workdir=tmp_path,
        config_path=tmp_path / "config.yaml",
        python_executable=fake_py,
        read_fn=lambda name: reg_store.get(name),
        write_fn=lambda name, val: (reg_store.__setitem__(name, val), True)[1],
        delete_fn=lambda name: (reg_store.pop(name, None), True)[1],
    )
    assert sm.is_enabled() is False
    assert sm.set_enabled(True) is True
    assert sm.is_enabled() is True
    assert sm.set_enabled(False) is True
    assert sm.is_enabled() is False

    # SettingsDialog auto_start toggle triggers StartupManager via SETTINGS_SAVED
    cfg_file = tmp_path / "config.yaml"
    save_config(AppConfig(), cfg_file)
    loop = asyncio.get_running_loop()
    comp = create_app_components(
        config=load_config(cfg_file, env_path=None),
        app=qapp,
        loop=loop,
        start_tick=False,
        start_scheduler=False,
        db_path=":memory:",
        model=TestModel(call_tools=[], custom_output_args={"reply": "Hi", "emotion": "happy"}),
        config_path=cfg_file,
        startup_manager=sm,
    )
    try:
        comp.settings_dialog.auto_start_check.setChecked(True)
        assert comp.settings_dialog.save_settings() is True
        await asyncio.sleep(0.05)
        assert sm.is_enabled() is True
        assert comp.config.pet.auto_start is True

        comp.settings_dialog.auto_start_check.setChecked(False)
        assert comp.settings_dialog.save_settings() is True
        await asyncio.sleep(0.05)
        assert sm.is_enabled() is False
        assert comp.config.pet.auto_start is False
    finally:
        shutdown_components(comp, stop_loop=False)
        qapp.processEvents()
