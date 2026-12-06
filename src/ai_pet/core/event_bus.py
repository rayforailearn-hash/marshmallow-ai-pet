"""Async/sync publish-subscribe event bus and typed event payloads.

This module is strictly headless and must NEVER import PySide6 or any GUI library.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
import inspect
import logging
from typing import Any

logger = logging.getLogger(__name__)

EventHandler = Callable[[Any], Any]


class EventName(StrEnum):
    """Canonical internal event identifiers across UI, Core, and AI layers."""

    # FSM & Movement
    STATE_CHANGED = "state_changed"
    REQUEST_STATE = "request_state"
    ROAM_STEP = "roam_step"

    # Desktop Pet Mouse & Care Interactions
    PET_CLICKED = "pet_clicked"
    PET_DOUBLE_CLICKED = "pet_double_clicked"
    PET_PETTED = "pet_petted"
    DRAG_STARTED = "drag_started"
    DRAG_ENDED = "drag_ended"
    FEED_PET = "feed_pet"
    NAP_REQUESTED = "nap_requested"
    WAKE_REQUESTED = "wake_requested"

    # Alerts & AI Replies
    ALERT = "alert"
    ALERT_DISMISSED = "alert_dismissed"
    SHOW_REPLY = "show_reply"

    # Window, Tray & Application Lifecycle
    TOGGLE_VISIBILITY = "toggle_visibility"
    RESET_POSITION = "reset_position"
    TOGGLE_DND = "toggle_dnd"
    DND_CHANGED = "dnd_changed"
    OPEN_CHAT_INPUT = "open_chat_input"
    OPEN_TODO_BUBBLE = "open_todo_bubble"
    RADIAL_MENU_OPENED = "radial_menu_opened"
    RADIAL_MENU_CLOSED = "radial_menu_closed"
    OPEN_STATUS_PANEL = "open_status_panel"
    OPEN_SETTINGS = "open_settings"
    APP_QUIT_REQUESTED = "app_quit_requested"

    # Phase 2/3 Nurturing, AI Chat, Todos & Pomodoro
    STATS_UPDATED = "stats_updated"
    USER_MESSAGE = "user_message"
    AI_THINKING = "ai_thinking"
    LEVEL_UP = "level_up"
    REQUEST_TODOS = "request_todos"
    TODOS_UPDATED = "todos_updated"
    CREATE_TODO = "create_todo"
    COMPLETE_TODO = "complete_todo"
    POMODORO_STARTED = "pomodoro_started"
    POMODORO_COMPLETED = "pomodoro_completed"

    # v0.1.5 Todo Delete/Snooze, Notes & Audio Controls
    DELETE_TODO = "delete_todo"
    SNOOZE_TODO = "snooze_todo"
    REQUEST_NOTES = "request_notes"
    NOTES_LOADED = "notes_loaded"
    TOGGLE_MUTE = "toggle_mute"
    MUTE_CHANGED = "mute_changed"
    SET_VOLUME = "set_volume"
    VOLUME_CHANGED = "volume_changed"

    # v0.2 Fullscreen Auto-DND, Memory Management, Language & Graphical Settings
    FULLSCREEN_CHANGED = "fullscreen_changed"
    REQUEST_MEMORIES = "request_memories"
    MEMORIES_LOADED = "memories_loaded"
    ADD_MEMORY = "add_memory"
    UPDATE_MEMORY = "update_memory"
    DELETE_MEMORY = "delete_memory"
    SETTINGS_SAVED = "settings_saved"
    SET_LANGUAGE = "set_language"
    LANGUAGE_CHANGED = "language_changed"

    # v0.3 Skins, Milestones, Daily Streak, Drag-Drop Files & Screenshot Q&A
    SET_SKIN = "set_skin"
    SKIN_CHANGED = "skin_changed"
    DAILY_SUMMARY_UPDATED = "daily_summary_updated"
    FILE_DROPPED = "file_dropped"
    REQUEST_SCREENSHOT = "request_screenshot"
    SCREENSHOT_CAPTURED = "screenshot_captured"

    # v0.4 Accessory Wardrobe & Daily Companion Quests
    TOGGLE_ACCESSORY = "toggle_accessory"
    ACCESSORIES_UPDATED = "accessories_updated"
    DAILY_QUESTS_UPDATED = "daily_quests_updated"
    CLAIM_DAILY_QUEST_REWARD = "claim_daily_quest_reward"


@dataclass(frozen=True, slots=True)
class StateChangedPayload:
    """Payload emitted by BehaviorFSM whenever state or visual state changes."""

    previous_state: str
    current_state: str
    reason: str = ""
    effective_visual_state: str = ""
    is_tired: bool = False


@dataclass(frozen=True, slots=True)
class RequestStatePayload:
    """Payload requesting a BehaviorFSM state transition."""

    state: str
    reason: str = ""
    duration_s: float | None = None
    force: bool = False


@dataclass(frozen=True, slots=True)
class RoamStepPayload:
    """Payload emitted during autonomous WALK state to move the pet window."""

    dx: int
    dy: int = 0
    facing_right: bool = True


@dataclass(frozen=True, slots=True)
class PetInteractionPayload:
    """Payload for single/double mouse clicks on the pet sprite."""

    x: int = 0
    y: int = 0
    button: str = "left"


@dataclass(frozen=True, slots=True)
class PetPettedPayload:
    """Payload emitted when the user rubs/pets the Shiba."""

    intensity: float = 1.0


@dataclass(frozen=True, slots=True)
class PositionPayload:
    """Screen coordinates payload for drag start/end events."""

    x: int
    y: int


@dataclass(frozen=True, slots=True)
class FeedPetPayload:
    """Payload emitted when feeding a snack to the pet."""

    snack: str = "cookie"


@dataclass(frozen=True, slots=True)
class AlertPayload:
    """Payload for reminders, Pomodoro notifications, and system alerts."""

    title: str
    message: str
    source: str = "system"
    duration_s: float | None = 8.0
    todo_id: int | None = None
    item_kind: str | None = None
    snoozable: bool = False


@dataclass(frozen=True, slots=True)
class ShowReplyPayload:
    """Payload carrying an AI reply and emotion/action hints for UI bubbles."""

    reply: str
    emotion: str = "neutral"
    action: str = "none"
    xp_delta: int = 0
    clipboard_text: str | None = None


@dataclass(frozen=True, slots=True)
class TogglePayload:
    """Payload for toggle actions (`enabled=None` toggles current state)."""

    enabled: bool | None = None


@dataclass(frozen=True, slots=True)
class DndChangedPayload:
    """Payload emitted after Do-Not-Disturb state changes."""

    enabled: bool


@dataclass(frozen=True, slots=True)
class StatsUpdatedPayload:
    """Payload emitted when nurturing stats change."""

    level: int
    xp: int
    xp_next: int
    energy: int
    mood: int
    affinity: int
    trait_coder: int = 0
    trait_scholar: int = 0
    trait_organizer: int = 0
    leveled_up: bool = False
    xp_delta: int = 0
    mood_delta: int = 0
    energy_delta: int = 0
    title_zh: str = ""
    title_en: str = ""
    badges: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class UserMessagePayload:
    """Payload emitted when the user submits a chat message or quick action."""

    text: str
    quick_action: str | None = None


@dataclass(frozen=True, slots=True)
class LevelUpPayload:
    """Payload emitted when the pet gains one or more levels."""

    new_level: int
    total_xp: int


@dataclass(frozen=True, slots=True)
class TodoItemView:
    """UI-facing immutable snapshot of a todo, reminder, or pomodoro item."""

    id: int
    title: str
    kind: str  # "todo" | "reminder" | "pomodoro"
    status: str  # "pending" | "done" | "cancelled"
    due_at: str | None = None


@dataclass(frozen=True, slots=True)
class TodosUpdatedPayload:
    """Payload carrying the latest todo/reminder/pomodoro view items."""

    items: tuple[TodoItemView, ...] = ()


@dataclass(frozen=True, slots=True)
class CreateTodoPayload:
    """Payload requesting creation of a todo, reminder, or pomodoro item."""

    title: str
    kind: str = "todo"
    due_minutes: int | None = None
    due_at: str | None = None


@dataclass(frozen=True, slots=True)
class TodoActionPayload:
    """Payload identifying a todo item for completion or action."""

    todo_id: int


@dataclass(frozen=True, slots=True)
class PomodoroPayload:
    """Payload describing a started or completed Pomodoro session."""

    todo_id: int
    title: str
    duration_minutes: int


@dataclass(frozen=True, slots=True)
class SnoozeTodoPayload:
    """Payload requesting a reminder alert to be snoozed."""

    todo_id: int
    minutes: int = 5
    title: str = ""


@dataclass(frozen=True, slots=True)
class RequestNotesPayload:
    """Payload requesting the available local note list and file preview."""

    filename: str | None = None


@dataclass(frozen=True, slots=True)
class NotesLoadedPayload:
    """Payload carrying available note filenames and preview content."""

    files: tuple[str, ...]
    active_file: str
    content: str
    truncated: bool = False
    error: str | None = None


@dataclass(frozen=True, slots=True)
class MuteChangedPayload:
    """Payload emitted after sound mute state changes."""

    muted: bool


@dataclass(frozen=True, slots=True)
class VolumePayload:
    """Payload carrying normalized sound volume (0.0..1.0)."""

    volume: float


@dataclass(frozen=True, slots=True)
class FullscreenChangedPayload:
    """Payload emitted when Windows foreground fullscreen state changes."""

    active: bool
    reason: str = ""


@dataclass(frozen=True, slots=True)
class MemoryItemView:
    """UI-facing immutable snapshot of an active long-term memory item."""

    id: int
    category: str
    content: str
    importance: int = 1
    created_at: str = ""


@dataclass(frozen=True, slots=True)
class RequestMemoriesPayload:
    """Payload requesting active long-term memories (optionally filtered by query)."""

    query: str = ""


@dataclass(frozen=True, slots=True)
class MemoriesLoadedPayload:
    """Payload carrying active long-term memory snapshots for UI display."""

    items: tuple[MemoryItemView, ...] = ()


@dataclass(frozen=True, slots=True)
class AddMemoryPayload:
    """Payload requesting creation of a long-term memory entry."""

    content: str
    category: str = "preference"
    importance: int = 1


@dataclass(frozen=True, slots=True)
class UpdateMemoryPayload:
    """Payload requesting updates to an existing long-term memory entry."""

    memory_id: int
    content: str
    category: str = "preference"
    importance: int = 1


@dataclass(frozen=True, slots=True)
class DeleteMemoryPayload:
    """Payload requesting deactivation (soft-delete) of a memory entry."""

    memory_id: int


@dataclass(frozen=True, slots=True)
class SettingsSavedPayload:
    """Payload emitted when the user saves updated settings from SettingsDialog."""

    config: Any
    restart_required_fields: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class LanguageChangedPayload:
    """Payload carrying UI language preference (`'zh_TW'` or `'en'`)."""

    language: str


@dataclass(frozen=True, slots=True)
class SkinChangedPayload:
    """Payload carrying active pet visual skin (`'storybook'` or `'flocked_3d'`)."""

    skin: str


@dataclass(frozen=True, slots=True)
class DailySummaryPayload:
    """Payload carrying today's companion focus summary and active streak days."""

    date_str: str = ""
    today_pomodoros: int = 0
    today_focus_minutes: int = 0
    today_interactions: int = 0
    streak_days: int = 0


@dataclass(frozen=True, slots=True)
class FileDroppedPayload:
    """Payload emitted when the user drags & drops a local file onto the pet window."""

    file_path: str
    prompt: str = ""


@dataclass(frozen=True, slots=True)
class ScreenshotCapturedPayload:
    """Payload carrying a user-selected screen region PNG for multimodal Q&A."""

    image_bytes: bytes
    mime_type: str = "image/png"
    width: int = 0
    height: int = 0
    prompt: str = ""


@dataclass(frozen=True, slots=True)
class ToggleAccessoryPayload:
    """Payload requesting toggling an accessory in Marshmallow's wardrobe."""

    accessory_id: str


@dataclass(frozen=True, slots=True)
class AccessoryItemView:
    """UI-facing immutable snapshot of an accessory in Marshmallow's wardrobe."""

    id: str
    slot: str
    name_zh: str
    name_en: str
    unlock_hint_zh: str
    unlock_hint_en: str
    unlocked: bool = False
    equipped: bool = False


@dataclass(frozen=True, slots=True)
class AccessoriesUpdatedPayload:
    """Payload carrying full wardrobe catalog state and active equipped accessory IDs."""

    items: tuple[AccessoryItemView, ...] = ()
    active_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DailyQuestItemView:
    """UI-facing immutable snapshot of one daily companion quest."""

    quest_id: str
    title_zh: str
    title_en: str
    progress: int = 0
    target: int = 1
    completed: bool = False


@dataclass(frozen=True, slots=True)
class DailyQuestsPayload:
    """Payload carrying today's 3 daily companion quests and bonus claim state."""

    date_str: str = ""
    items: tuple[DailyQuestItemView, ...] = ()
    all_completed: bool = False
    reward_claimed: bool = False
    reward_xp: int = 30


def normalize_language(lang: str | None) -> str:
    """Normalize any language string into canonical `'en'` or `'zh_TW'`."""
    return "en" if str(lang or "").strip().lower().startswith("en") else "zh_TW"


def extract_language_payload(payload: Any) -> str | None:
    """Extract normalized language from a `LanguageChangedPayload`, str, dict, or object."""
    if isinstance(payload, LanguageChangedPayload):
        return normalize_language(payload.language)
    if isinstance(payload, str):
        return normalize_language(payload)
    if isinstance(payload, dict) and "language" in payload:
        return normalize_language(str(payload["language"]))
    if hasattr(payload, "language"):
        return normalize_language(str(getattr(payload, "language", "zh_TW")))
    return None


def _normalize_event_name(event_name: EventName | str) -> str:
    if isinstance(event_name, EventName):
        return event_name.value
    return str(event_name)


def _on_task_done(task: asyncio.Task[None]) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error("Unhandled exception in EventBus scheduled publish task", exc_info=exc)


class EventBus:
    """In-process publish/subscribe event bus supporting sync and async handlers."""

    def __init__(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        self._loop = loop
        self._subscribers: dict[str, list[EventHandler]] = {}

    def subscribe(
        self,
        event_name: EventName | str,
        handler: EventHandler,
    ) -> Callable[[], None]:
        """Register a sync or async handler(payload). Returns an unsubscribe() callback."""
        key = _normalize_event_name(event_name)
        handlers = self._subscribers.setdefault(key, [])
        handlers.append(handler)

        active = True

        def _unsubscribe() -> None:
            nonlocal active
            if not active:
                return
            active = False
            self.unsubscribe(key, handler)

        return _unsubscribe

    def unsubscribe(
        self,
        event_name: EventName | str,
        handler: EventHandler,
    ) -> bool:
        """Remove handler if registered. Returns True if removed."""
        key = _normalize_event_name(event_name)
        handlers = self._subscribers.get(key)
        if not handlers:
            return False
        try:
            handlers.remove(handler)
        except ValueError:
            return False
        if not handlers:
            self._subscribers.pop(key, None)
        return True

    async def publish(
        self,
        event_name: EventName | str,
        payload: Any = None,
    ) -> None:
        """Deliver payload to a snapshot of current subscribers in registration order.

        Sync handlers are called directly; async/awaitable handlers are awaited.
        Exceptions in one handler are logged and isolated from other handlers.
        """
        key = _normalize_event_name(event_name)
        handlers = list(self._subscribers.get(key, ()))
        for handler in handlers:
            try:
                result = handler(payload)
                if inspect.isawaitable(result):
                    await result
            except Exception:
                logger.exception(
                    "Exception in EventBus handler %r for event %r",
                    handler,
                    key,
                )

    def emit_nowait(
        self,
        event_name: EventName | str,
        payload: Any = None,
    ) -> asyncio.Task[None] | None:
        """Sync-safe publisher for Qt UI callbacks.

        - If an asyncio loop is running (via asyncio.get_running_loop() or self._loop),
          schedules `loop.create_task(self.publish(event_name, payload))` with a
          done-callback that logs unhandled exceptions, and returns the Task.
        - If no loop is running (e.g., sync tests or teardown), invokes sync handlers
          immediately and returns None.
        """
        running_loop: asyncio.AbstractEventLoop | None = None
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            if (
                self._loop is not None
                and not self._loop.is_closed()
                and self._loop.is_running()
            ):
                running_loop = self._loop

        if running_loop is not None:
            task = running_loop.create_task(self.publish(event_name, payload))
            task.add_done_callback(_on_task_done)
            return task

        key = _normalize_event_name(event_name)
        handlers = list(self._subscribers.get(key, ()))
        for handler in handlers:
            if inspect.iscoroutinefunction(handler):
                logger.debug(
                    "Skipping async handler %r during sync emit_nowait for %r (no running loop)",
                    handler,
                    key,
                )
                continue
            try:
                result = handler(payload)
                if inspect.iscoroutine(result):
                    result.close()
                    logger.warning(
                        "Handler %r returned coroutine during sync emit_nowait for %r; closed",
                        handler,
                        key,
                    )
            except Exception:
                logger.exception(
                    "Exception in sync EventBus handler %r for event %r",
                    handler,
                    key,
                )
        return None

    def publish_sync(
        self,
        event_name: EventName | str,
        payload: Any = None,
    ) -> asyncio.Task[None] | None:
        """Invoke sync subscribers immediately, and schedule any async subscribers on the loop.

        Useful for UI coordination events (e.g., closing ChatBubble/TodoBubble synchronously
        before RadialMenu opens and requests window activation).
        """
        key = _normalize_event_name(event_name)
        handlers = list(self._subscribers.get(key, ()))
        async_handlers: list[EventHandler] = []
        for handler in handlers:
            if inspect.iscoroutinefunction(handler):
                async_handlers.append(handler)
                continue
            try:
                result = handler(payload)
                if inspect.isawaitable(result):
                    if inspect.iscoroutine(result):
                        result.close()
                    logger.debug(
                        "Skipping awaitable return from %r in publish_sync for %r",
                        handler,
                        key,
                    )
            except Exception:
                logger.exception(
                    "Exception in sync EventBus handler %r for event %r",
                    handler,
                    key,
                )

        if not async_handlers:
            return None

        running_loop: asyncio.AbstractEventLoop | None = None
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            if (
                self._loop is not None
                and not self._loop.is_closed()
                and self._loop.is_running()
            ):
                running_loop = self._loop

        if running_loop is None:
            return None

        async def _run_async() -> None:
            for handler in async_handlers:
                try:
                    await handler(payload)
                except Exception:
                    logger.exception(
                        "Exception in async EventBus handler %r for event %r",
                        handler,
                        key,
                    )

        task = running_loop.create_task(_run_async())
        task.add_done_callback(_on_task_done)
        return task

    def clear(self) -> None:
        """Remove all subscribers."""
        self._subscribers.clear()


__all__ = [
    "AccessoriesUpdatedPayload",
    "AccessoryItemView",
    "AddMemoryPayload",
    "AlertPayload",
    "CreateTodoPayload",
    "DailyQuestItemView",
    "DailyQuestsPayload",
    "DailySummaryPayload",
    "DeleteMemoryPayload",
    "DndChangedPayload",
    "EventBus",
    "EventHandler",
    "EventName",
    "FeedPetPayload",
    "FileDroppedPayload",
    "FullscreenChangedPayload",
    "LanguageChangedPayload",
    "LevelUpPayload",
    "MemoriesLoadedPayload",
    "MemoryItemView",
    "MuteChangedPayload",
    "NotesLoadedPayload",
    "PetInteractionPayload",
    "PetPettedPayload",
    "PomodoroPayload",
    "PositionPayload",
    "RequestMemoriesPayload",
    "RequestNotesPayload",
    "RequestStatePayload",
    "RoamStepPayload",
    "ScreenshotCapturedPayload",
    "SettingsSavedPayload",
    "ShowReplyPayload",
    "SkinChangedPayload",
    "SnoozeTodoPayload",
    "StateChangedPayload",
    "StatsUpdatedPayload",
    "TodoActionPayload",
    "TodoItemView",
    "TodosUpdatedPayload",
    "ToggleAccessoryPayload",
    "TogglePayload",
    "UpdateMemoryPayload",
    "UserMessagePayload",
    "VolumePayload",
    "extract_language_payload",
    "normalize_language",
]
