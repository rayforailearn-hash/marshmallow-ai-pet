"""Integration and subprocess smoke tests for src/ai_pet/main.py."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import subprocess
import sys

from pydantic_ai.models.test import TestModel
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication
import pytest

from ai_pet.core.event_bus import (
    CreateTodoPayload,
    DndChangedPayload,
    EventName,
    TodoActionPayload,
    TogglePayload,
    UserMessagePayload,
)
from ai_pet.main import create_app_components, shutdown_components


@pytest.mark.asyncio
async def test_create_app_components_wiring_dnd_placeholders_and_quit(
    qapp: QApplication,
    make_config,
) -> None:
    loop = asyncio.get_running_loop()
    cfg = make_config(pet={"enable_roaming": False})
    components = create_app_components(
        config=cfg,
        app=qapp,
        loop=loop,
        start_tick=False,
        start_scheduler=False,
        db_path=":memory:",
    )

    dnd_events: list[DndChangedPayload] = []
    components.event_bus.subscribe(EventName.DND_CHANGED, dnd_events.append)

    try:
        # TOGGLE_DND -> emits DND_CHANGED -> syncs FSM & Tray
        assert components.dnd_enabled is False
        await components.event_bus.publish(EventName.TOGGLE_DND, TogglePayload(enabled=None))
        assert components.dnd_enabled is True
        assert components.fsm.dnd_enabled is True
        assert components.tray.actions_map["toggle_dnd"].isChecked() is True
        assert dnd_events == [DndChangedPayload(enabled=True)]

        # Redundant TOGGLE_DND(enabled=True) is a no-op
        await components.event_bus.publish(EventName.TOGGLE_DND, TogglePayload(enabled=True))
        assert len(dnd_events) == 1

        # Turn off DND explicitly
        await components.event_bus.publish(EventName.TOGGLE_DND, TogglePayload(enabled=False))
        assert components.dnd_enabled is False
        assert components.fsm.dnd_enabled is False
        assert components.tray.actions_map["toggle_dnd"].isChecked() is False
        assert dnd_events[-1] == DndChangedPayload(enabled=False)

        # Phase 2/3 panel placeholders handle events cleanly without raising
        await components.event_bus.publish(EventName.OPEN_STATUS_PANEL, None)
        await components.event_bus.publish(EventName.OPEN_SETTINGS, None)
        await components.event_bus.publish(EventName.OPEN_CHAT_INPUT, None)

        # APP_QUIT_REQUESTED triggers clean shutdown
        await components.event_bus.publish(EventName.APP_QUIT_REQUESTED, None)
        assert components.quit_requested is True
        assert components._shutdown_done is True
    finally:
        shutdown_components(components, stop_loop=False)
        qapp.processEvents()


def test_main_smoke_test_subprocess_exits_zero_cleanly(repo_root: Path) -> None:
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    env.setdefault("PYTHONIOENCODING", "utf-8")

    proc = subprocess.run(
        [sys.executable, "-m", "ai_pet.main", "--smoke-test"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )

    combined_output = f"{proc.stdout}\n{proc.stderr}"
    assert proc.returncode == 0, (
        f"ai_pet.main --smoke-test failed with code {proc.returncode}:\n{combined_output}"
    )
    assert "Traceback (most recent call last)" not in combined_output



@pytest.mark.asyncio
async def test_create_app_components_full_phase2_3_wiring_with_test_model(
    qapp: QApplication,
    make_config,
    tmp_path: Path,
) -> None:
    loop = asyncio.get_running_loop()
    cfg = make_config(
        pet={"enable_roaming": False, "quiet_hours": ["00:00", "00:00"]},
        assistant={"notes_file": str(tmp_path / "notes" / "quick_notes.md")},
    )
    fake_model = TestModel(
        call_tools=[],
        custom_output_args={
            "reply": "汪！整合測試一切順利喔！",
            "emotion": "happy",
            "action": "bounce",
            "memory_candidate": "主人正在驗收 Phase 2 與 Phase 3",
        },
    )

    components = create_app_components(
        config=cfg,
        app=qapp,
        loop=loop,
        start_tick=False,
        start_scheduler=False,
        db_path=":memory:",
        model=fake_model,
    )

    try:
        # Verify all 8 local safe tools are registered (including v0.1.5 read_note & v0.2 launch_app)
        registered_tool_names = {tool.name for tool in components.tool_registry.list_tools()}
        assert registered_tool_names == {
            "get_clipboard",
            "set_clipboard",
            "manage_todos",
            "set_timer",
            "get_system_stats",
            "append_note",
            "read_note",
            "launch_app",
        }

        # 1. USER_MESSAGE -> Orchestrator (TestModel) -> Nurturing (+8 XP) -> ChatBubble + StatusPanel + Memory
        await components.event_bus.publish(
            EventName.USER_MESSAGE,
            UserMessagePayload(text="哈囉柴柴，我們來做整合驗收！"),
        )
        assert components.chat_bubble.reply_text == "汪！整合測試一切順利喔！"
        assert components.chat_bubble.xp_badge_text == "+8 XP"
        assert components.nurturing.profile.xp == 8
        assert components.status_panel.xp_bar.value() == 8
        assert "主人正在驗收 Phase 2 與 Phase 3" in components.memory.get_memory_summaries()

        # 2. CREATE_TODO & COMPLETE_TODO -> Scheduler -> StatusPanel todo_list
        await components.event_bus.publish(
            EventName.CREATE_TODO,
            CreateTodoPayload(title="完成 v0.1 MVP 驗收", kind="todo"),
        )
        assert components.status_panel.todo_list.count() == 1
        todo_id = components.status_panel.todo_items[0].id

        await components.event_bus.publish(
            EventName.COMPLETE_TODO,
            TodoActionPayload(todo_id=todo_id),
        )
        assert components.status_panel.todo_items[0].status == "done"

        # 3. PetWindow.position_changed repositions ChatBubble
        components.window.move(components.window.clamp_position(QPoint(240, 240)))
        qapp.processEvents()
        assert components.chat_bubble._anchor_rect is not None

        # 4. Graceful shutdown closes DB, cleans up UI/tray, and is idempotent
        await components.event_bus.publish(EventName.APP_QUIT_REQUESTED, None)
        assert components.quit_requested is True
        assert components._shutdown_done is True
        assert components.db._conn is None
        assert components.chat_bubble._cleaned_up is True
        assert components.status_panel._cleaned_up is True
    finally:
        shutdown_components(components, stop_loop=False)
        qapp.processEvents()
