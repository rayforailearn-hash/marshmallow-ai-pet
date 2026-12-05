"""Tests for Floating TodoBubble, collapsible 🔔 reminder time picker, and Scheduler due_at reminders."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QDateTime, QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication
import pytest

from ai_pet.config import AppConfig
from ai_pet.core.event_bus import (
    AlertPayload,
    CreateTodoPayload,
    EventBus,
    EventName,
    TodoActionPayload,
    TodoItemView,
    TodosUpdatedPayload,
)
from ai_pet.core.nurturing import NurturingEngine
from ai_pet.core.scheduler import Scheduler
from ai_pet.main import create_app_components, shutdown_components
from ai_pet.storage.database import Database
from ai_pet.storage.repositories import (
    ActivityLogRepository,
    PetProfileRepository,
    TodoRepository,
)
from ai_pet.ui.status_panel import StatusPanel
from ai_pet.ui.todo_bubble import TodoBubble


@pytest.mark.asyncio
async def test_scheduler_create_todo_with_explicit_due_at_triggers_alert() -> None:
    db = Database(":memory:")
    db.initialize()
    bus = EventBus()
    alerts: list[AlertPayload] = []
    bus.subscribe(EventName.ALERT, alerts.append)

    nurturing = NurturingEngine(PetProfileRepository(db), ActivityLogRepository(db), bus)
    todo_repo = TodoRepository(db)
    scheduler = Scheduler(bus, nurturing, todo_repo)
    unsubs = scheduler.register_handlers()

    try:
        target_dt = datetime(2026, 12, 6, 14, 30, 0)
        await bus.publish(
            EventName.CREATE_TODO,
            CreateTodoPayload(
                title="團隊週會簡報",
                kind="todo",  # explicit due_at automatically promotes to timed reminder
                due_at=target_dt.isoformat(),
            ),
        )
        items = todo_repo.list_all()
        assert len(items) == 1
        assert items[0].kind == "reminder"
        assert items[0].due_at == target_dt

        # Not due before target_dt
        await scheduler.check_due_reminders(now=target_dt - timedelta(minutes=1))
        assert len(alerts) == 0

        # Fires alert right on time with snoozable=True
        await scheduler.check_due_reminders(now=target_dt + timedelta(seconds=5))
        assert len(alerts) == 1
        assert alerts[0].message == "團隊週會簡報"
        assert alerts[0].snoozable is True
    finally:
        for unsub in unsubs:
            unsub()
        db.close()


def test_todo_bubble_add_reminder_filter_complete_delete_and_i18n(
    qapp: QApplication,
    make_config,
) -> None:
    bus = EventBus()
    created: list[CreateTodoPayload] = []
    completed: list[TodoActionPayload] = []
    deleted: list[TodoActionPayload] = []
    bus.subscribe(EventName.CREATE_TODO, created.append)
    bus.subscribe(EventName.COMPLETE_TODO, completed.append)
    bus.subscribe(EventName.DELETE_TODO, deleted.append)

    bubble = TodoBubble(bus, make_config())
    try:
        # 1. Open on OPEN_TODO_BUBBLE; reminder bar hidden by default
        bus.emit_nowait(EventName.OPEN_TODO_BUBBLE, None)
        assert bubble.isVisible() is True
        assert bubble.reminder_bar.isHidden() is True

        # 2. Quick plain todo add
        bubble.todo_input.setText("買牛奶")
        assert bubble.add_todo() is True
        assert len(created) == 1
        assert created[-1].kind == "todo"
        assert created[-1].due_at is None

        # 3. Toggle 🔔 reminder bar, set +30 min preset -> emits timed reminder
        bubble.bell_button.setChecked(True)
        assert bubble.reminder_bar.isHidden() is False
        bubble.set_reminder_offset_minutes(30)
        bubble.todo_input.setText("下午茶伸懶腰")
        assert bubble.add_todo() is True
        assert len(created) == 2
        assert created[-1].kind == "reminder"
        assert created[-1].due_at is not None

        # 4. Populate items, filter pending vs all, check off & delete
        bus.emit_nowait(
            EventName.TODOS_UPDATED,
            TodosUpdatedPayload(
                items=(
                    TodoItemView(id=1, title="買牛奶", kind="todo", status="pending"),
                    TodoItemView(
                        id=2,
                        title="開會",
                        kind="reminder",
                        status="pending",
                        due_at="2026-12-06T14:30:00",
                    ),
                    TodoItemView(id=3, title="已完成任務", kind="todo", status="done"),
                )
            ),
        )
        assert bubble.todo_list.count() == 3

        # Filter to pending only
        bubble.filter_button.click()
        assert bubble.todo_list.count() == 2

        # Check item 0 -> COMPLETE_TODO(1)
        first_item = bubble.todo_list.item(0)
        assert first_item is not None
        first_item.setCheckState(Qt.CheckState.Checked)
        assert len(completed) == 1
        assert completed[0].todo_id == 1

        # Select & delete item 1 -> DELETE_TODO(2)
        bubble.todo_list.setCurrentRow(1)
        bubble.delete_button.click()
        assert len(deleted) == 1
        assert deleted[0].todo_id == 2

        # 5. Live English switch
        bubble.set_language("en")
        assert bubble.add_button.text() == "Add"
        assert "Pending" in bubble.filter_button.text()

        # 6. Auto-hides on RADIAL_MENU_OPENED & Esc
        bus.emit_nowait(EventName.RADIAL_MENU_OPENED, None)
        assert bubble.isVisible() is False

        bubble.open_dialog()
        assert bubble.isVisible() is True
        bubble.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        assert bubble.isVisible() is False
    finally:
        bubble.cleanup()
        bubble.close()
        qapp.processEvents()


def test_status_panel_todo_reminder_bar_emits_timed_reminder(qapp: QApplication) -> None:
    bus = EventBus()
    created: list[CreateTodoPayload] = []
    bus.subscribe(EventName.CREATE_TODO, created.append)

    panel = StatusPanel(bus, AppConfig())
    try:
        panel.todo_bell_button.setChecked(True)
        panel.todo_reminder_dt.setDateTime(QDateTime(2026, 12, 6, 16, 45, 0))
        assert panel.add_todo("寄出週報") is True
        assert len(created) == 1
        assert created[0].kind == "reminder"
        assert created[0].due_at == "2026-12-06T16:45:00"
    finally:
        panel.cleanup()
        panel.close()
        qapp.processEvents()


@pytest.mark.asyncio
async def test_radial_menu_default_todo_opens_todo_bubble_and_syncs_end_to_end(
    qapp: QApplication,
    make_config,
) -> None:
    loop = asyncio.get_running_loop()
    components = create_app_components(
        config=make_config(),
        app=qapp,
        loop=loop,
        start_tick=False,
        start_scheduler=False,
        db_path=":memory:",
    )
    try:
        # open_todo_bubble is pinned in default 8 slots
        assert "open_todo_bubble" in components.window.radial_menu.actions

        # Triggering open_todo_bubble from radial menu opens TodoBubble & hides ChatBubble
        components.chat_bubble.open_input()
        assert components.chat_bubble.isVisible() is True

        components.window.radial_menu.trigger_action_key("open_todo_bubble")
        await asyncio.sleep(0.05)
        assert components.todo_bubble.isVisible() is True
        assert components.chat_bubble.isVisible() is False

        # Add a timed reminder from TodoBubble -> persists via Scheduler & syncs to StatusPanel
        components.todo_bubble.bell_button.setChecked(True)
        components.todo_bubble.set_reminder_offset_minutes(15)
        components.todo_bubble.todo_input.setText("驗收提醒")
        components.todo_bubble.add_todo()
        await asyncio.sleep(0.05)

        assert len(components.todo_bubble.todo_items) == 1
        assert components.todo_bubble.todo_items[0].kind == "reminder"
        assert len(components.status_panel.todo_items) == 1
    finally:
        shutdown_components(components, stop_loop=False)
        qapp.processEvents()
