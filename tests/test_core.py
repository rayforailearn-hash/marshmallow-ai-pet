"""Headless tests for src/ai_pet/core/ (AST isolation, EventBus, BehaviorFSM)."""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime
from pathlib import Path

import pytest

from ai_pet.core.event_bus import (
    AlertPayload,
    DndChangedPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    PetPettedPayload,
    PositionPayload,
    RequestStatePayload,
    RoamStepPayload,
    StateChangedPayload,
)
from ai_pet.core.fsm import STATE_PRIORITY, BehaviorFSM, PetState

_FORBIDDEN_CORE_MODULES = ("PySide6", "PySide2", "PyQt5", "PyQt6", "tkinter", "qasync")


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


def test_core_modules_have_zero_gui_or_qasync_imports(repo_root: Path) -> None:
    core_files = sorted((repo_root / "src" / "ai_pet" / "core").glob("*.py"))
    assert core_files, "Expected core/*.py modules to exist"

    for py_file in core_files:
        imports = _imported_module_names(py_file)
        for mod in imports:
            root_mod = mod.split(".", 1)[0]
            assert root_mod not in _FORBIDDEN_CORE_MODULES, (
                f"Forbidden GUI/qasync import {mod!r} in headless core module {py_file}"
            )


# ---------------------------------------------------------------------------
# EventBus tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_event_bus_sync_and_async_order_and_single_payload() -> None:
    bus = EventBus()
    received: list[tuple[str, object]] = []

    def sync_handler(payload: object) -> None:
        received.append(("sync", payload))

    async def async_handler(payload: object) -> None:
        await asyncio.sleep(0)
        received.append(("async", payload))

    bus.subscribe(EventName.PET_CLICKED, sync_handler)
    bus.subscribe("pet_clicked", async_handler)

    marker = {"click": 1}
    await bus.publish(EventName.PET_CLICKED, marker)
    assert received == [("sync", marker), ("async", marker)]

    # Default None payload
    await bus.publish("pet_clicked")
    assert received[-2:] == [("sync", None), ("async", None)]


@pytest.mark.asyncio
async def test_event_bus_unsubscribe_callable_and_method() -> None:
    bus = EventBus()
    calls: list[str] = []

    def h1(payload: object) -> None:
        calls.append(f"h1:{payload}")

    def h2(payload: object) -> None:
        calls.append(f"h2:{payload}")

    unsub1 = bus.subscribe(EventName.ALERT, h1)
    bus.subscribe(EventName.ALERT, h2)

    await bus.publish(EventName.ALERT, "first")
    assert calls == ["h1:first", "h2:first"]

    # Calling returned unsubscribe callable is idempotent
    unsub1()
    unsub1()
    assert bus.unsubscribe(EventName.ALERT, h1) is False

    await bus.publish(EventName.ALERT, "second")
    assert calls == ["h1:first", "h2:first", "h2:second"]

    # Explicit unsubscribe() returns True when removed, False afterward
    assert bus.unsubscribe("alert", h2) is True
    assert bus.unsubscribe("alert", h2) is False

    await bus.publish(EventName.ALERT, "third")
    assert calls == ["h1:first", "h2:first", "h2:second"]


@pytest.mark.asyncio
async def test_event_bus_exception_isolation() -> None:
    bus = EventBus()
    calls: list[str] = []

    def bad_sync(_payload: object) -> None:
        raise RuntimeError("sync boom")

    async def bad_async(_payload: object) -> None:
        raise ValueError("async boom")

    def healthy_handler(payload: object) -> None:
        calls.append(f"ok:{payload}")

    bus.subscribe(EventName.STATE_CHANGED, bad_sync)
    bus.subscribe(EventName.STATE_CHANGED, bad_async)
    bus.subscribe(EventName.STATE_CHANGED, healthy_handler)

    await bus.publish(EventName.STATE_CHANGED, "idle")
    assert calls == ["ok:idle"]


@pytest.mark.asyncio
async def test_event_bus_snapshot_iteration() -> None:
    bus = EventBus()
    calls: list[str] = []
    unsub_holder: list[object] = []

    def late_handler(_payload: object) -> None:
        calls.append("late")

    def self_mutating_handler(_payload: object) -> None:
        calls.append("mutator")
        unsub_holder[0]()  # type: ignore[operator]
        bus.subscribe(EventName.ROAM_STEP, late_handler)

    def second_handler(_payload: object) -> None:
        calls.append("second")

    unsub_mutator = bus.subscribe(EventName.ROAM_STEP, self_mutating_handler)
    unsub_holder.append(unsub_mutator)
    bus.subscribe(EventName.ROAM_STEP, second_handler)

    # First publish runs snapshot: mutator + second, NOT late_handler
    await bus.publish(EventName.ROAM_STEP, None)
    assert calls == ["mutator", "second"]

    # Second publish reflects mutations: mutator removed, second + late run
    calls.clear()
    await bus.publish(EventName.ROAM_STEP, None)
    assert calls == ["second", "late"]


@pytest.mark.asyncio
async def test_event_bus_emit_nowait_in_running_loop() -> None:
    bus = EventBus()
    seen: list[object] = []

    async def async_sub(payload: object) -> None:
        await asyncio.sleep(0)
        seen.append(payload)

    def failing_sub(_payload: object) -> None:
        raise RuntimeError("isolated failure")

    bus.subscribe(EventName.FEED_PET, failing_sub)
    bus.subscribe(EventName.FEED_PET, async_sub)

    task = bus.emit_nowait(EventName.FEED_PET, FeedPetPayload(snack="cookie"))
    assert isinstance(task, asyncio.Task)
    await task
    assert seen == [FeedPetPayload(snack="cookie")]


def test_event_bus_emit_nowait_sync_fallback_without_running_loop() -> None:
    bus = EventBus()
    seen: list[object] = []

    def sync_sub(payload: object) -> None:
        seen.append(payload)

    async def async_sub(payload: object) -> None:
        seen.append(("async", payload))

    def bad_sync(_payload: object) -> None:
        raise RuntimeError("sync error")

    bus.subscribe(EventName.PET_CLICKED, bad_sync)
    bus.subscribe(EventName.PET_CLICKED, sync_sub)
    bus.subscribe(EventName.PET_CLICKED, async_sub)

    result = bus.emit_nowait(EventName.PET_CLICKED, "tap")
    assert result is None
    assert seen == ["tap"]

    bus.clear()
    bus.emit_nowait(EventName.PET_CLICKED, "after-clear")
    assert seen == ["tap"]


# ---------------------------------------------------------------------------
# BehaviorFSM tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fsm_priority_hierarchy_and_same_tier_transitions() -> None:
    bus = EventBus()
    fsm = BehaviorFSM(bus, enable_roaming=False)
    events: list[StateChangedPayload] = []
    bus.subscribe(EventName.STATE_CHANGED, events.append)

    assert fsm.state == PetState.IDLE
    assert STATE_PRIORITY[PetState.DRAGGING] > STATE_PRIORITY[PetState.ALERT]
    assert STATE_PRIORITY[PetState.ALERT] > STATE_PRIORITY[PetState.WORKING]
    assert STATE_PRIORITY[PetState.WORKING] == STATE_PRIORITY[PetState.THINKING]
    assert STATE_PRIORITY[PetState.THINKING] > STATE_PRIORITY[PetState.SPEAKING]
    assert STATE_PRIORITY[PetState.SPEAKING] == STATE_PRIORITY[PetState.HAPPY]
    assert STATE_PRIORITY[PetState.HAPPY] > STATE_PRIORITY[PetState.SLEEPING]
    assert STATE_PRIORITY[PetState.SLEEPING] > STATE_PRIORITY[PetState.WALK]
    assert STATE_PRIORITY[PetState.WALK] > STATE_PRIORITY[PetState.IDLE]

    # Same-tier: IDLE <-> WALK
    assert await fsm.request_state(PetState.WALK, reason="start_walk") is True
    assert fsm.state == PetState.WALK
    assert await fsm.request_state(PetState.IDLE, reason="stop_walk") is True
    assert fsm.state == PetState.IDLE

    # SLEEPING preempted by HAPPY and THINKING
    assert await fsm.request_state(PetState.SLEEPING, reason="nap") is True
    assert await fsm.request_state(PetState.WALK, reason="try_walk") is False
    assert await fsm.request_state(PetState.HAPPY, reason="petted") is True
    assert await fsm.request_state(PetState.SPEAKING, reason="same_tier_speak") is True
    assert await fsm.request_state(PetState.HAPPY, reason="same_tier_happy") is True

    # HAPPY preempted by THINKING <-> WORKING
    assert await fsm.request_state(PetState.THINKING, reason="ask_ai") is True
    assert await fsm.request_state(PetState.HAPPY, reason="lower_rejected") is False
    assert await fsm.request_state(PetState.WORKING, reason="tool_call") is True
    assert await fsm.request_state(PetState.THINKING, reason="tool_done") is True

    # THINKING preempted by ALERT
    assert await fsm.request_state(PetState.ALERT, reason="pomodoro") is True
    assert await fsm.request_state(PetState.WORKING, reason="lower_rejected") is False

    # Same-state request refreshes without emitting duplicate STATE_CHANGED
    prev_count = len(events)
    assert await fsm.request_state(PetState.ALERT, duration_s=5.0) is True
    assert len(events) == prev_count


@pytest.mark.asyncio
async def test_fsm_dragging_lock_and_release_state() -> None:
    bus = EventBus()
    fsm = BehaviorFSM(bus, enable_roaming=False, quiet_hours=("00:30", "07:30"))

    assert await fsm.request_state(PetState.DRAGGING, reason="drag") is True
    # DRAGGING blocks all non-forced transitions, even ALERT
    assert await fsm.request_state(PetState.ALERT, reason="alert_during_drag") is False
    assert await fsm.request_state(PetState.IDLE, reason="idle_during_drag") is False
    assert fsm.state == PetState.DRAGGING

    # Wrong expected_state returns False
    assert await fsm.release_state(PetState.ALERT) is False
    assert fsm.state == PetState.DRAGGING

    # Releasing outside quiet hours returns to IDLE
    daytime = datetime(2026, 12, 4, 14, 0)
    assert await fsm.release_state(PetState.DRAGGING, now=daytime) is True
    assert fsm.state == PetState.IDLE

    # Releasing inside quiet hours returns to SLEEPING
    assert await fsm.request_state(PetState.DRAGGING, reason="drag_night") is True
    night = datetime(2026, 12, 4, 2, 0)
    assert await fsm.release_state(PetState.DRAGGING, now=night) is True
    assert fsm.state == PetState.SLEEPING


@pytest.mark.asyncio
async def test_fsm_happy_3s_auto_expiry_and_timed_alert_expiry() -> None:
    bus = EventBus()
    fsm = BehaviorFSM(bus, enable_roaming=False, happy_duration_s=3.0)
    daytime = datetime(2026, 12, 4, 15, 0)

    assert await fsm.request_state(PetState.HAPPY, reason="treat") is True
    await fsm.tick(2.5, now=daytime)
    assert fsm.state == PetState.HAPPY

    await fsm.tick(0.5, now=daytime)
    assert fsm.state == PetState.IDLE

    # Timed ALERT expiry
    assert await fsm.request_state(PetState.ALERT, reason="timer", duration_s=1.0) is True
    await fsm.tick(1.0, now=daytime)
    assert fsm.state == PetState.IDLE


@pytest.mark.asyncio
async def test_fsm_quiet_hours_overnight_and_cross_midnight() -> None:
    bus = EventBus()

    # Overnight range ["00:30", "07:30"]
    fsm_overnight = BehaviorFSM(bus, enable_roaming=False, quiet_hours=("00:30", "07:30"))
    assert fsm_overnight.is_in_quiet_hours(datetime(2026, 12, 4, 0, 29)) is False
    assert fsm_overnight.is_in_quiet_hours(datetime(2026, 12, 4, 0, 30)) is True
    assert fsm_overnight.is_in_quiet_hours(datetime(2026, 12, 4, 3, 15)) is True
    assert fsm_overnight.is_in_quiet_hours(datetime(2026, 12, 4, 7, 30)) is False

    await fsm_overnight.tick(0.1, now=datetime(2026, 12, 4, 1, 0))
    assert fsm_overnight.state == PetState.SLEEPING

    # Cross-midnight range ["23:30", "07:00"]
    fsm_cross = BehaviorFSM(bus, enable_roaming=False, quiet_hours=("23:30", "07:00"))
    assert fsm_cross.is_in_quiet_hours(datetime(2026, 12, 4, 23, 29)) is False
    assert fsm_cross.is_in_quiet_hours(datetime(2026, 12, 4, 23, 30)) is True
    assert fsm_cross.is_in_quiet_hours(datetime(2026, 12, 5, 2, 0)) is True
    assert fsm_cross.is_in_quiet_hours(datetime(2026, 12, 5, 7, 0)) is False

    await fsm_cross.request_state(PetState.WALK, reason="roam")
    await fsm_cross.tick(0.1, now=datetime(2026, 12, 4, 23, 45))
    assert fsm_cross.state == PetState.SLEEPING

    # Equal start == end disables quiet hours
    fsm_disabled = BehaviorFSM(bus, enable_roaming=False, quiet_hours=("00:00", "00:00"))
    assert fsm_disabled.is_in_quiet_hours(datetime(2026, 12, 4, 0, 0)) is False


@pytest.mark.asyncio
async def test_fsm_tired_effective_visual_state() -> None:
    bus = EventBus()
    fsm = BehaviorFSM(bus, enable_roaming=False)
    events: list[StateChangedPayload] = []
    bus.subscribe(EventName.STATE_CHANGED, events.append)

    assert fsm.effective_visual_state == "idle"
    await fsm.set_tired(True)
    assert fsm.is_tired is True
    assert fsm.effective_visual_state == "tired"
    assert len(events) == 1
    assert events[-1].is_tired is True
    assert events[-1].effective_visual_state == "tired"

    # WALK also shows "tired" when is_tired=True
    await fsm.request_state(PetState.WALK, reason="tired_walk")
    assert fsm.effective_visual_state == "tired"

    # Higher states display their own visual state
    await fsm.request_state(PetState.HAPPY, reason="snack")
    assert fsm.effective_visual_state == "happy"

    await fsm.request_state(PetState.THINKING, reason="chat")
    assert fsm.effective_visual_state == "thinking"

    # Setting tired=True again while in THINKING produces no visual change event
    prev_len = len(events)
    await fsm.set_tired(True)
    assert len(events) == prev_len

    await fsm.set_tired(False)
    assert fsm.is_tired is False
    await fsm.request_state(PetState.IDLE, reason="done", force=True)
    assert fsm.effective_visual_state == "idle"


@pytest.mark.asyncio
async def test_fsm_autonomous_roaming_and_roam_step() -> None:
    bus = EventBus()
    fsm = BehaviorFSM(
        bus,
        enable_roaming=True,
        roam_interval_s=2.0,
        walk_duration_s=1.0,
    )
    steps: list[RoamStepPayload] = []
    bus.subscribe(EventName.ROAM_STEP, steps.append)
    daytime = datetime(2026, 12, 4, 14, 0)

    await fsm.tick(1.5, now=daytime)
    assert fsm.state == PetState.IDLE
    assert steps == []

    # Reaching roam_interval_s enters WALK
    await fsm.tick(0.5, now=daytime)
    assert fsm.state == PetState.WALK
    assert fsm.facing_right is True

    # Subsequent ticks while WALK emit ROAM_STEP
    await fsm.tick(0.5, now=daytime)
    assert len(steps) == 1
    assert steps[0].dx > 0
    assert steps[0].dy == 0
    assert steps[0].facing_right is True

    # Completing walk_duration_s flips facing_right and returns to IDLE
    await fsm.tick(0.5, now=daytime)
    assert fsm.state == PetState.IDLE
    assert fsm.facing_right is False

    # Second roam bout walks left (dx < 0, facing_right=False)
    await fsm.tick(2.0, now=daytime)
    assert fsm.state == PetState.WALK
    await fsm.tick(0.5, now=daytime)
    assert steps[-1].dx < 0
    assert steps[-1].facing_right is False


@pytest.mark.asyncio
async def test_fsm_register_handlers_end_to_end_and_dnd_suppresses_alert() -> None:
    bus = EventBus()
    # Disable quiet hours so release_state() is deterministic at any local wall-clock hour
    fsm = BehaviorFSM(bus, enable_roaming=False, quiet_hours=("00:00", "00:00"))
    unsubscribers = fsm.register_handlers()

    try:
        # PET_PETTED -> HAPPY
        await bus.publish(EventName.PET_PETTED, PetPettedPayload(intensity=1.2))
        assert fsm.state == PetState.HAPPY

        # DRAG_STARTED -> DRAGGING, DRAG_ENDED -> IDLE
        await bus.publish(EventName.DRAG_STARTED, PositionPayload(x=100, y=100))
        assert fsm.state == PetState.DRAGGING
        await bus.publish(EventName.DRAG_ENDED, PositionPayload(x=150, y=150))
        assert fsm.state == PetState.IDLE

        # NAP_REQUESTED -> SLEEPING, WAKE_REQUESTED -> IDLE
        await bus.publish(EventName.NAP_REQUESTED, None)
        assert fsm.state == PetState.SLEEPING
        await bus.publish(EventName.WAKE_REQUESTED, None)
        assert fsm.state == PetState.IDLE

        # FEED_PET -> EATING (v0.1.5 cookie munching animation)
        await bus.publish(EventName.FEED_PET, FeedPetPayload(snack="cookie"))
        assert fsm.state == PetState.EATING

        # REQUEST_STATE -> THINKING, invalid ignored safely
        await bus.publish(EventName.REQUEST_STATE, RequestStatePayload(state="thinking", reason="qa"))
        assert fsm.state == PetState.THINKING
        await bus.publish(EventName.REQUEST_STATE, RequestStatePayload(state="nonexistent"))
        assert fsm.state == PetState.THINKING

        # DND suppresses ALERT
        await bus.publish(EventName.DND_CHANGED, DndChangedPayload(enabled=True))
        assert fsm.dnd_enabled is True
        await bus.publish(EventName.ALERT, AlertPayload(title="T", message="M"))
        assert fsm.state == PetState.THINKING

        # Turning off DND allows ALERT, then ALERT_DISMISSED releases it
        await bus.publish(EventName.DND_CHANGED, DndChangedPayload(enabled=False))
        await bus.publish(EventName.ALERT, AlertPayload(title="T", message="M"))
        assert fsm.state == PetState.ALERT
        await bus.publish(EventName.ALERT_DISMISSED, None)
        assert fsm.state == PetState.IDLE
    finally:
        for unsub in unsubscribers:
            unsub()


@pytest.mark.asyncio
async def test_fsm_request_state_dragging_ignores_duration_until_released() -> None:
    bus = EventBus()
    fsm = BehaviorFSM(bus, enable_roaming=False)
    unsubscribers = fsm.register_handlers()
    daytime = datetime(2026, 12, 4, 14, 0)

    try:
        await bus.publish(
            EventName.REQUEST_STATE,
            RequestStatePayload(state="dragging", reason="test_drag", duration_s=0.5),
        )
        assert fsm.state == PetState.DRAGGING

        # Ticking past duration_s=0.5 must NOT expire DRAGGING
        await fsm.tick(1.0, now=daytime)
        assert fsm.state == PetState.DRAGGING

        # Re-requesting DRAGGING with duration_s also must NOT arm an expiry timer
        await bus.publish(
            EventName.REQUEST_STATE,
            RequestStatePayload(state="dragging", reason="refresh_drag", duration_s=0.5),
        )
        await fsm.tick(1.0, now=daytime)
        assert fsm.state == PetState.DRAGGING

        assert await fsm.release_state(PetState.DRAGGING, now=daytime) is True
        assert fsm.state == PetState.IDLE
    finally:
        for unsub in unsubscribers:
            unsub()


@pytest.mark.asyncio
async def test_fsm_happy_expiry_during_quiet_hours_transitions_directly_to_sleeping() -> None:
    bus = EventBus()
    fsm = BehaviorFSM(
        bus,
        enable_roaming=False,
        quiet_hours=("00:30", "07:30"),
        happy_duration_s=3.0,
    )
    events: list[StateChangedPayload] = []
    bus.subscribe(EventName.STATE_CHANGED, events.append)

    assert await fsm.request_state(PetState.HAPPY, reason="pet_petted") is True
    events.clear()

    quiet_now = datetime(2026, 12, 4, 2, 0)
    await fsm.tick(3.0, now=quiet_now)

    assert fsm.state == PetState.SLEEPING
    assert len(events) == 1
    assert events[0].previous_state == PetState.HAPPY.value
    assert events[0].current_state == PetState.SLEEPING.value
    assert events[0].reason == "quiet_hours"
    assert all(ev.current_state != PetState.IDLE.value for ev in events)
