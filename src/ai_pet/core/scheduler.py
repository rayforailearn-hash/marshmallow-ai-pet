"""Pure-asyncio background scheduler for decay ticks, reminders, and Pomodoro timers.

This module is strictly headless and must NEVER import PySide6 or any GUI library.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
from datetime import datetime, timedelta
import logging
from typing import Any

from ai_pet.core.event_bus import (
    AlertPayload,
    CreateTodoPayload,
    DndChangedPayload,
    EventBus,
    EventName,
    PomodoroPayload,
    RequestStatePayload,
    ShowReplyPayload,
    SnoozeTodoPayload,
    TodoActionPayload,
    TodoItemView,
    TodosUpdatedPayload,
    extract_language_payload,
    normalize_language,
)
from ai_pet.core.fsm import PetState, is_time_in_quiet_hours
from ai_pet.core.nurturing import NurturingEngine, elapsed_seconds
from ai_pet.storage.repositories import TodoReminderRecord, TodoRepository

logger = logging.getLogger(__name__)

_VALID_KINDS = frozenset({"todo", "reminder", "pomodoro"})
_MAX_RECENT_COMPLETED_TODOS = 10
_DEFAULT_HEALTH_COOLDOWN_S = 900.0


def to_todo_view(record: TodoReminderRecord) -> TodoItemView:
    """Convert a `TodoReminderRecord` into an immutable UI-facing `TodoItemView`."""
    due_str = record.due_at.isoformat(timespec="minutes") if record.due_at is not None else None
    return TodoItemView(
        id=record.id,
        title=record.title,
        kind=record.kind,
        status=record.status,
        due_at=due_str,
    )


class Scheduler:
    """Coordinates periodic stat decay, due reminder/pomodoro triggers, and todo events."""

    def __init__(
        self,
        event_bus: EventBus,
        nurturing_engine: NurturingEngine,
        todo_repo: TodoRepository,
        *,
        decay_interval_s: float = 1800.0,
        reminder_check_s: float = 1.0,
        proactive_care_enabled: bool = True,
        system_health_interval_s: float = 60.0,
        cpu_threshold: float = 90.0,
        mem_threshold: float = 90.0,
        sit_reminder_minutes: int = 60,
        quiet_hours: tuple[str, str] | list[str] = ("00:30", "07:30"),
        health_cooldown_s: float = _DEFAULT_HEALTH_COOLDOWN_S,
        now_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self._event_bus = event_bus
        self._nurturing_engine = nurturing_engine
        self._todo_repo = todo_repo
        self._decay_interval_s = max(0.05, float(decay_interval_s))
        self._reminder_check_s = max(0.05, float(reminder_check_s))
        self._proactive_care_enabled = bool(proactive_care_enabled)
        self._system_health_interval_s = max(0.05, float(system_health_interval_s))
        self._cpu_threshold = float(cpu_threshold)
        self._mem_threshold = float(mem_threshold)
        self._sit_reminder_minutes = max(0, int(sit_reminder_minutes))
        self._quiet_hours: tuple[str, str] = (
            (str(quiet_hours[0]), str(quiet_hours[1]))
            if len(quiet_hours) == 2
            else ("00:30", "07:30")
        )
        self._health_cooldown_s = max(0.0, float(health_cooldown_s))
        self._now_provider = now_provider if now_provider is not None else datetime.now

        self._dnd_enabled: bool = False
        self._language: str = "zh_TW"
        self._running: bool = False
        self._reminder_task: asyncio.Task[None] | None = None
        self._decay_task: asyncio.Task[None] | None = None
        self._care_task: asyncio.Task[None] | None = None
        self._high_load_streak: int = 0
        self._last_health_alert_at: datetime | None = None
        self._last_sit_care_at: datetime = self._now_provider()

    def reconfigure(
        self,
        *,
        proactive_care_enabled: bool | None = None,
        system_health_interval_s: float | None = None,
        cpu_threshold: float | None = None,
        mem_threshold: float | None = None,
        sit_reminder_minutes: int | None = None,
        quiet_hours: tuple[str, str] | list[str] | None = None,
    ) -> None:
        """Apply runtime configuration updates from SettingsDialog safely."""
        if proactive_care_enabled is not None:
            self._proactive_care_enabled = bool(proactive_care_enabled)
        if system_health_interval_s is not None:
            self._system_health_interval_s = max(0.05, float(system_health_interval_s))
        if cpu_threshold is not None:
            self._cpu_threshold = float(cpu_threshold)
        if mem_threshold is not None:
            self._mem_threshold = float(mem_threshold)
        if sit_reminder_minutes is not None:
            self._sit_reminder_minutes = max(0, int(sit_reminder_minutes))
        if quiet_hours is not None and len(quiet_hours) == 2:
            self._quiet_hours = (str(quiet_hours[0]), str(quiet_hours[1]))

    def set_language(self, language: str) -> str:
        """Switch scheduler notification/care language between `'zh_TW'` and `'en'`."""
        self._language = normalize_language(language)
        return self._language

    def _in_quiet_hours(self, ref_now: datetime) -> bool:
        return is_time_in_quiet_hours(self._quiet_hours, now=ref_now)

    @property
    def is_running(self) -> bool:
        """Whether background asyncio scheduler tasks are currently active."""
        return self._running

    @property
    def dnd_enabled(self) -> bool:
        """Whether Do-Not-Disturb mode is currently muting alerts."""
        return self._dnd_enabled

    def is_pomodoro_active(self) -> bool:
        """Return True if at least one pending Pomodoro timer is currently running."""
        return any(
            record.kind == "pomodoro" and record.status == "pending"
            for record in self._todo_repo.list_all()
        )

    async def check_due_reminders(
        self,
        now: datetime | None = None,
    ) -> list[TodoReminderRecord]:
        """Process due pending reminders/pomodoros and publish notification events.

        While a non-due Pomodoro is active, non-pomodoro due reminders are deferred
        (kept pending in SQLite) and delivered immediately once the Pomodoro finishes.
        """
        due_items = self._todo_repo.list_due_reminders(now=now)
        if not due_items:
            return []

        due_pomodoros = [item for item in due_items if item.kind == "pomodoro"]
        due_others = [item for item in due_items if item.kind != "pomodoro"]
        due_pomo_ids = {item.id for item in due_pomodoros}

        has_remaining_active_pomodoro = any(
            record.kind == "pomodoro"
            and record.status == "pending"
            and record.id not in due_pomo_ids
            for record in self._todo_repo.list_all()
        )

        items_to_process = due_pomodoros if has_remaining_active_pomodoro else [*due_pomodoros, *due_others]
        if not items_to_process:
            return []

        completed: list[TodoReminderRecord] = []
        completed_pomodoros: list[TodoReminderRecord] = []
        completed_others: list[TodoReminderRecord] = []

        for item in items_to_process:
            updated = self._todo_repo.mark_done(item.id)
            record = updated if updated is not None else item
            completed.append(record)
            if record.kind == "pomodoro":
                completed_pomodoros.append(record)
                if record.due_at is not None:
                    elapsed_min = elapsed_seconds(record.created_at, record.due_at) / 60.0
                    duration_minutes = max(1, round(elapsed_min))
                else:
                    duration_minutes = 25

                await self._event_bus.publish(
                    EventName.POMODORO_COMPLETED,
                    PomodoroPayload(
                        todo_id=record.id,
                        title=record.title,
                        duration_minutes=duration_minutes,
                    ),
                )
            else:
                completed_others.append(record)

        if not self._dnd_enabled:
            pet_name = getattr(self._nurturing_engine.profile, "name", "棉花糖")
            for record in completed_pomodoros:
                await self._event_bus.publish(
                    EventName.ALERT,
                    AlertPayload(
                        title="番茄鐘完成！" if self._language != "en" else "Pomodoro Complete!",
                        message=(
                            f'"{record.title}" focus session is done—{pet_name} is ready for a break with you!'
                            if self._language == "en"
                            else f"「{record.title}」專注時間到囉，{pet_name}陪你休息一下！"
                        ),
                        source="pomodoro",
                        duration_s=30.0,
                        todo_id=record.id,
                        item_kind=record.kind,
                        snoozable=False,
                    ),
                )
            if completed_pomodoros and completed_others:
                pomo_titles = "、".join(f"「{r.title}」" for r in completed_pomodoros)
                en_pomo_titles = ", ".join(f'"{r.title}"' for r in completed_pomodoros)
                reminder_lines = "\n".join(f"• {r.title}" for r in completed_others)
                primary = completed_others[0]
                await self._event_bus.publish(
                    EventName.ALERT,
                    AlertPayload(
                        title=(
                            "Pomodoro Done + Due Reminders!"
                            if self._language == "en"
                            else "番茄鐘完成＋待辦提醒！"
                        ),
                        message=(
                            f"{en_pomo_titles} finished! Deferred reminders now due:\n{reminder_lines}"
                            if self._language == "en"
                            else f"{pomo_titles}專注結束囉！以下是剛剛暫緩的到期提醒：\n{reminder_lines}"
                        ),
                        source="reminder",
                        duration_s=30.0,
                        todo_id=primary.id,
                        item_kind=primary.kind,
                        snoozable=(primary.kind == "reminder"),
                    ),
                )
            else:
                for record in completed_others:
                    await self._event_bus.publish(
                        EventName.ALERT,
                        AlertPayload(
                            title=(
                                f"{pet_name} Reminder!"
                                if self._language == "en"
                                else f"{pet_name}提醒時間到！"
                            ),
                            message=record.title,
                            source="reminder",
                            duration_s=30.0,
                            todo_id=record.id,
                            item_kind=record.kind,
                            snoozable=(record.kind == "reminder"),
                        ),
                    )

        await self.emit_todos()
        return completed

    async def emit_todos(self) -> None:
        """Publish `TODOS_UPDATED` with all pending items plus recent completed items."""
        records = self._todo_repo.list_all()
        pending = [r for r in records if r.status == "pending"]
        completed = [r for r in records if r.status != "pending"][:_MAX_RECENT_COMPLETED_TODOS]
        views = tuple(to_todo_view(r) for r in (*pending, *completed))
        await self._event_bus.publish(
            EventName.TODOS_UPDATED,
            TodosUpdatedPayload(items=views),
        )

    async def check_system_health(
        self,
        *,
        cpu_threshold: float | None = None,
        mem_threshold: float | None = None,
        emit_alert: bool = False,
        require_sustained: bool = False,
        now: datetime | None = None,
    ) -> dict[str, float] | None:
        """Perform a lightweight, non-blocking CPU/RAM snapshot via psutil if installed."""
        try:
            import psutil
        except ImportError:
            return None

        resolved_cpu = self._cpu_threshold if cpu_threshold is None else float(cpu_threshold)
        resolved_mem = self._mem_threshold if mem_threshold is None else float(mem_threshold)
        ref_now = now if now is not None else self._now_provider()

        cpu_pct = float(psutil.cpu_percent(interval=0.0))
        mem_pct = float(psutil.virtual_memory().percent)
        snapshot = {"cpu_percent": cpu_pct, "memory_percent": mem_pct}

        is_high = cpu_pct >= resolved_cpu or mem_pct >= resolved_mem
        if is_high:
            self._high_load_streak += 1
        else:
            self._high_load_streak = 0

        if not emit_alert or not is_high:
            return snapshot
        if self._dnd_enabled or self.is_pomodoro_active() or (require_sustained and self._in_quiet_hours(ref_now)):
            if self.is_pomodoro_active():
                self._high_load_streak = 0
            return snapshot
        if require_sustained and self._high_load_streak < 2:
            return snapshot
        if (
            self._last_health_alert_at is not None
            and elapsed_seconds(self._last_health_alert_at, ref_now) < self._health_cooldown_s
        ):
            return snapshot

        self._last_health_alert_at = ref_now
        self._high_load_streak = 0
        pet_name = getattr(self._nurturing_engine.profile, "name", "棉花糖")
        await self._event_bus.publish(
            EventName.ALERT,
            AlertPayload(
                title="系統負載偏高",
                message=(
                    f"電腦有點發燙喔～目前 CPU {cpu_pct:.0f}%、記憶體 {mem_pct:.0f}%，"
                    f"{pet_name}提醒你留意一下效能！"
                ),
                source="system",
                duration_s=8.0,
            ),
        )
        return snapshot

    async def check_sit_reminder(self, now: datetime | None = None) -> bool:
        """Emit a gentle stretch & hydration reminder after continuous active work."""
        if not self._proactive_care_enabled or self._sit_reminder_minutes <= 0:
            return False
        ref_now = now if now is not None else self._now_provider()
        if self._dnd_enabled or self.is_pomodoro_active() or self._in_quiet_hours(ref_now):
            return False
        elapsed_min = elapsed_seconds(self._last_sit_care_at, ref_now) / 60.0
        if elapsed_min < self._sit_reminder_minutes:
            return False

        self._last_sit_care_at = ref_now
        pet_name = getattr(self._nurturing_engine.profile, "name", "棉花糖")
        await self._event_bus.publish(
            EventName.SHOW_REPLY,
            ShowReplyPayload(
                reply=(
                    f"已經專心工作 {self._sit_reminder_minutes} 分鐘囉～"
                    f"{pet_name}陪你站起來伸個懶腰、喝口水休息一下吧！"
                ),
                emotion="happy",
                action="yawn",
                xp_delta=0,
            ),
        )
        return True

    def register_handlers(self) -> list[Callable[[], None]]:
        """Subscribe todo/pomodoro/DND handlers on EventBus and return unsubscribe callbacks."""

        async def _on_request_todos(_payload: Any) -> None:
            await self.emit_todos()

        async def _on_open_status_panel(_payload: Any) -> None:
            await self.emit_todos()

        async def _on_create_todo(payload: Any) -> None:
            if not isinstance(payload, CreateTodoPayload):
                logger.warning("Ignoring invalid CREATE_TODO payload: %r", payload)
                return
            title = payload.title.strip()
            if not title:
                logger.warning("Ignoring CREATE_TODO with empty title")
                return

            kind = payload.kind if payload.kind in _VALID_KINDS else "todo"
            due_at: datetime | None = None
            raw_due_at = getattr(payload, "due_at", None)
            if isinstance(raw_due_at, str) and raw_due_at.strip():
                try:
                    due_at = datetime.fromisoformat(raw_due_at.strip())
                except ValueError:
                    logger.warning("Ignoring invalid due_at ISO timestamp: %r", raw_due_at)
                    due_at = None
            if due_at is None and payload.due_minutes is not None:
                due_at = datetime.now() + timedelta(minutes=max(0, int(payload.due_minutes)))
            elif due_at is None and kind == "pomodoro":
                due_at = datetime.now() + timedelta(minutes=25)

            if due_at is not None and kind == "todo":
                kind = "reminder"

            record = self._todo_repo.create(title=title, kind=kind, due_at=due_at)
            if kind == "pomodoro":
                duration = (
                    max(1, int(payload.due_minutes))
                    if payload.due_minutes is not None
                    else 25
                )
                await self._event_bus.publish(
                    EventName.POMODORO_STARTED,
                    PomodoroPayload(
                        todo_id=record.id,
                        title=record.title,
                        duration_minutes=duration,
                    ),
                )
                due_label = due_at.strftime("%H:%M") if due_at is not None else ""
                due_hint = f"（預計 {due_label} 結束）" if due_label else ""
                en_due_hint = f" (ends at {due_label})" if due_label else ""
                await self._event_bus.publish(
                    EventName.REQUEST_STATE,
                    RequestStatePayload(
                        state=PetState.STUDYING.value,
                        reason="pomodoro_started",
                        duration_s=None,
                    ),
                )
                pet_name = getattr(self._nurturing_engine.profile, "name", "棉花糖")
                start_msg = (
                    f'🍅 {duration}-min Pomodoro "{record.title}" started{en_due_hint}! '
                    f"{pet_name} put on glasses and sat at the desk to study with you!"
                    if self._language == "en"
                    else (
                        f"🍅 {duration} 分鐘「{record.title}」開始計時囉{due_hint}！"
                        f"{pet_name}戴上小眼鏡坐到書桌前陪你一起專心看書，時間到會叫你喔！"
                    )
                )
                await self._event_bus.publish(
                    EventName.SHOW_REPLY,
                    ShowReplyPayload(
                        reply=start_msg,
                        emotion="happy",
                        action="nod",
                        xp_delta=0,
                    ),
                )
            await self.emit_todos()

        async def _on_complete_todo(payload: Any) -> None:
            if not isinstance(payload, TodoActionPayload):
                logger.warning("Ignoring invalid COMPLETE_TODO payload: %r", payload)
                return
            existing = self._todo_repo.get(payload.todo_id)
            was_pending = existing is not None and existing.status == "pending"
            was_pending_pomodoro = was_pending and existing is not None and existing.kind == "pomodoro"
            updated = self._todo_repo.mark_done(payload.todo_id)
            await self.emit_todos()
            if was_pending and updated is not None:
                await self._nurturing_engine.record_todo_completed(title=updated.title)
            if was_pending_pomodoro and not self.is_pomodoro_active():
                await self.check_due_reminders()

        async def _on_delete_todo(payload: Any) -> None:
            if not isinstance(payload, TodoActionPayload):
                logger.warning("Ignoring invalid DELETE_TODO payload: %r", payload)
                return
            existing = self._todo_repo.get(payload.todo_id)
            was_pending_pomodoro = (
                existing is not None
                and existing.status == "pending"
                and existing.kind == "pomodoro"
            )
            self._todo_repo.delete(payload.todo_id)
            await self.emit_todos()
            if was_pending_pomodoro and not self.is_pomodoro_active():
                await self.check_due_reminders()

        async def _on_snooze_todo(payload: Any) -> None:
            if not isinstance(payload, SnoozeTodoPayload):
                logger.warning("Ignoring invalid SNOOZE_TODO payload: %r", payload)
                return
            minutes = max(1, int(payload.minutes))
            new_due = datetime.now() + timedelta(minutes=minutes)
            # Always reschedule as kind="reminder" so a completed Pomodoro can never
            # trigger POMODORO_COMPLETED (+40 XP) a second time.
            updated = self._todo_repo.reschedule(
                payload.todo_id,
                new_due,
                kind="reminder",
            )
            if updated is None:
                logger.warning("Ignoring SNOOZE_TODO for missing todo_id=%r", payload.todo_id)
                return
            await self.emit_todos()
            await self._event_bus.publish(EventName.ALERT_DISMISSED, None)
            title = updated.title or payload.title.strip()
            pet_name = getattr(self._nurturing_engine.profile, "name", "棉花糖")
            due_label = new_due.strftime("%H:%M")
            title_part = f"「{title}」" if title else "提醒"
            await self._event_bus.publish(
                EventName.SHOW_REPLY,
                ShowReplyPayload(
                    reply=(
                        f"好喔～{pet_name}幫你把{title_part}延後 {minutes} 分鐘，"
                        f"{due_label} 再溫柔叫你喔！"
                    ),
                    emotion="happy",
                    action="nod",
                    xp_delta=0,
                ),
            )

        async def _on_dnd_changed(payload: Any) -> None:
            if isinstance(payload, DndChangedPayload):
                self._dnd_enabled = bool(payload.enabled)

        def _reset_care_timer(_payload: Any) -> None:
            self._last_sit_care_at = self._now_provider()

        def _on_language_changed(payload: Any) -> None:
            lang = extract_language_payload(payload)
            if lang is not None:
                self.set_language(lang)

        return [
            self._event_bus.subscribe(EventName.REQUEST_TODOS, _on_request_todos),
            self._event_bus.subscribe(EventName.OPEN_STATUS_PANEL, _on_open_status_panel),
            self._event_bus.subscribe(EventName.OPEN_TODO_BUBBLE, _on_request_todos),
            self._event_bus.subscribe(EventName.CREATE_TODO, _on_create_todo),
            self._event_bus.subscribe(EventName.COMPLETE_TODO, _on_complete_todo),
            self._event_bus.subscribe(EventName.DELETE_TODO, _on_delete_todo),
            self._event_bus.subscribe(EventName.SNOOZE_TODO, _on_snooze_todo),
            self._event_bus.subscribe(EventName.DND_CHANGED, _on_dnd_changed),
            self._event_bus.subscribe(EventName.NAP_REQUESTED, _reset_care_timer),
            self._event_bus.subscribe(EventName.POMODORO_COMPLETED, _reset_care_timer),
            self._event_bus.subscribe(EventName.LANGUAGE_CHANGED, _on_language_changed),
        ]

    async def _reminder_loop(self) -> None:
        try:
            while self._running:
                await asyncio.sleep(self._reminder_check_s)
                if not self._running:
                    break
                try:
                    await self.check_due_reminders()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Error while checking due reminders")
        except asyncio.CancelledError:
            logger.debug("Scheduler reminder loop cancelled cleanly")
            raise

    async def _decay_loop(self) -> None:
        try:
            while self._running:
                await asyncio.sleep(self._decay_interval_s)
                if not self._running:
                    break
                try:
                    await self._nurturing_engine.apply_decay_tick()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Error while applying periodic decay tick")
        except asyncio.CancelledError:
            logger.debug("Scheduler decay loop cancelled cleanly")
            raise

    async def _proactive_care_loop(self) -> None:
        try:
            while self._running:
                await asyncio.sleep(self._system_health_interval_s)
                if not self._running:
                    break
                if not self._proactive_care_enabled:
                    continue
                try:
                    await self.check_system_health(emit_alert=True, require_sustained=True)
                    await self.check_sit_reminder()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Error during proactive care check")
        except asyncio.CancelledError:
            logger.debug("Scheduler proactive care loop cancelled cleanly")
            raise

    def start(self) -> None:
        """Start background asyncio loops on the currently running event loop."""
        if self._running:
            return
        loop = asyncio.get_running_loop()
        self._running = True
        self._last_sit_care_at = self._now_provider()
        if self._reminder_task is None or self._reminder_task.done():
            self._reminder_task = loop.create_task(
                self._reminder_loop(),
                name="scheduler-reminder-loop",
            )
        if self._decay_task is None or self._decay_task.done():
            self._decay_task = loop.create_task(
                self._decay_loop(),
                name="scheduler-decay-loop",
            )
        if self._care_task is None or self._care_task.done():
            self._care_task = loop.create_task(
                self._proactive_care_loop(),
                name="scheduler-proactive-care-loop",
            )

    async def stop(self) -> None:
        """Gracefully cancel and await all background scheduler tasks."""
        self._running = False
        tasks = [
            task
            for task in (self._reminder_task, self._decay_task, self._care_task)
            if task is not None
        ]
        self._reminder_task = None
        self._decay_task = None
        self._care_task = None

        for task in tasks:
            if not task.done():
                task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task


__all__ = ["Scheduler", "to_todo_view"]
