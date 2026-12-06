"""Application entry point, dependency injection, and qasync lifecycle wiring."""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Callable
import contextlib
from dataclasses import dataclass, field
import logging
from logging.handlers import RotatingFileHandler
import math
import os
from pathlib import Path
import sys
import time
from typing import Any

from PySide6.QtWidgets import QApplication
import qasync

from ai_pet.ai.memory import MemoryManager
from ai_pet.ai.orchestrator import AgentOrchestrator
from ai_pet.config import AppConfig, load_config, save_config
from ai_pet.core.event_bus import (
    DndChangedPayload,
    EventBus,
    EventName,
    FullscreenChangedPayload,
    LanguageChangedPayload,
    MuteChangedPayload,
    SettingsSavedPayload,
    SkinChangedPayload,
    TogglePayload,
    VolumePayload,
)
from ai_pet.core.fsm import BehaviorFSM
from ai_pet.core.note_service import NoteService
from ai_pet.core.nurturing import NurturingEngine
from ai_pet.core.scheduler import Scheduler
from ai_pet.core.startup_manager import StartupManager
from ai_pet.storage.database import Database
from ai_pet.storage.repositories import (
    ActivityLogRepository,
    ConversationRepository,
    MemoryRepository,
    PetProfileRepository,
    SettingsRepository,
    TodoRepository,
)
from ai_pet.tools import (
    AppendNoteTool,
    GetClipboardTool,
    GetSystemStatsTool,
    LaunchAppTool,
    ManageTodosTool,
    ReadNoteTool,
    SetClipboardTool,
    SetTimerTool,
    ToolRegistry,
)
from ai_pet.ui.chat_bubble import ChatBubble
from ai_pet.ui.fullscreen_monitor import FullscreenMonitor
from ai_pet.ui.hotkey_manager import HotkeyManager
from ai_pet.ui.pet_window import PetWindow
from ai_pet.ui.screenshot_overlay import ScreenshotOverlay
from ai_pet.ui.settings_dialog import SettingsDialog
from ai_pet.ui.sound_manager import SoundManager
from ai_pet.ui.sprite_renderer import SpriteRenderer
from ai_pet.ui.status_panel import StatusPanel
from ai_pet.ui.todo_bubble import TodoBubble
from ai_pet.ui.tray import MarshmallowTray

logger = logging.getLogger(__name__)

_DEFAULT_TICK_INTERVAL_S = 0.1
_DEFAULT_SMOKE_EXIT_S = 0.4


@dataclass
class AppComponents:
    """Wired application components and lifecycle cleanup handles."""

    config: AppConfig
    app: QApplication
    loop: asyncio.AbstractEventLoop
    event_bus: EventBus
    fsm: BehaviorFSM
    renderer: SpriteRenderer
    window: PetWindow
    tray: MarshmallowTray
    db: Database
    nurturing: NurturingEngine
    scheduler: Scheduler
    memory: MemoryManager
    tool_registry: ToolRegistry
    orchestrator: AgentOrchestrator
    chat_bubble: ChatBubble
    todo_bubble: TodoBubble
    status_panel: StatusPanel
    settings_repo: SettingsRepository
    note_service: NoteService
    sound_manager: SoundManager
    settings_dialog: SettingsDialog
    fullscreen_monitor: FullscreenMonitor
    hotkey_manager: HotkeyManager
    startup_manager: StartupManager
    screenshot_overlay: ScreenshotOverlay
    config_path: Path | None = None
    _unsubscribers: list[Callable[[], None]] = field(default_factory=list)
    tick_task: asyncio.Task[None] | None = None
    dnd_enabled: bool = False
    manual_dnd_enabled: bool = False
    fullscreen_active: bool = False
    _hidden_by_fullscreen: bool = False
    sound_muted: bool = False
    sound_volume: float = 0.7
    ui_language: str = "zh_TW"
    pet_skin: str = "storybook"
    quit_requested: bool = False
    tick_count: int = 0
    _shutdown_done: bool = False
    _owns_loop: bool = False
    _quit_event: asyncio.Event | None = None
    _start_scheduler: bool = True


def _resolve_sprites_dir(skin: str = "storybook") -> Path:
    folder = "sprites_flocked" if str(skin).strip().lower() == "flocked_3d" else "sprites"
    cwd_sprites = Path("assets") / folder
    if cwd_sprites.is_dir():
        return cwd_sprites
    repo_sprites = Path(__file__).resolve().parents[2] / "assets" / folder
    if repo_sprites.is_dir():
        return repo_sprites
    if folder != "sprites":
        return _resolve_sprites_dir("storybook")
    return cwd_sprites


def _resolve_sounds_dir() -> Path:
    cwd_sounds = Path("assets/sounds")
    if cwd_sounds.is_dir():
        return cwd_sounds
    repo_sounds = Path(__file__).resolve().parents[2] / "assets" / "sounds"
    if repo_sounds.is_dir():
        return repo_sounds
    return cwd_sounds


def _make_qt_clipboard_adapters() -> tuple[Callable[[], str], Callable[[str], None]]:
    """Build Qt clipboard reader/writer adapters with graceful in-memory fallback."""
    fallback_buffer = {"text": ""}

    def _read_clipboard() -> str:
        try:
            clipboard = QApplication.clipboard()
            if clipboard is not None:
                return clipboard.text()
        except Exception:
            logger.debug(
                "Qt clipboard unavailable during read; falling back to in-memory buffer",
                exc_info=True,
            )
        return fallback_buffer["text"]

    def _write_clipboard(text: str) -> None:
        fallback_buffer["text"] = text
        try:
            clipboard = QApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(text)
        except Exception:
            logger.debug(
                "Qt clipboard unavailable during write; stored in fallback buffer",
                exc_info=True,
            )

    return _read_clipboard, _write_clipboard


async def _fsm_tick_loop(
    components: AppComponents,
    interval_s: float = _DEFAULT_TICK_INTERVAL_S,
) -> None:
    """Non-blocking periodic BehaviorFSM.tick(dt_s) loop running on the qasync loop."""
    last_time = time.monotonic()
    try:
        while not components.quit_requested and not components._shutdown_done:
            await asyncio.sleep(interval_s)
            if components.quit_requested or components._shutdown_done:
                break
            now = time.monotonic()
            dt_s = max(0.0, now - last_time)
            last_time = now
            await components.fsm.tick(dt_s)
            components.tick_count += 1
    except asyncio.CancelledError:
        logger.debug("BehaviorFSM tick loop cancelled cleanly")
        raise


def start_tick_loop(
    components: AppComponents,
    *,
    interval_s: float = _DEFAULT_TICK_INTERVAL_S,
) -> asyncio.Task[None]:
    """Ensure the non-blocking BehaviorFSM tick task is scheduled on `components.loop`."""
    if components.tick_task is None or components.tick_task.done():
        components.tick_task = components.loop.create_task(
            _fsm_tick_loop(components, interval_s=interval_s),
            name="behavior-fsm-tick",
        )
    return components.tick_task


def shutdown_components(
    components: AppComponents,
    *,
    stop_loop: bool | None = None,
) -> None:
    """Cancel background tasks, clean up UI/tray, unsubscribe handlers, and close DB."""
    if components._shutdown_done:
        return
    components._shutdown_done = True
    components.quit_requested = True

    if components.tick_task is not None and not components.tick_task.done():
        components.tick_task.cancel()

    if components.scheduler.is_running:
        try:
            running_loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None
        if running_loop is not None and not running_loop.is_closed():
            running_loop.create_task(
                components.scheduler.stop(),
                name="scheduler-stop",
            )
        elif not components.loop.is_closed():
            components.loop.create_task(
                components.scheduler.stop(),
                name="scheduler-stop",
            )

    with contextlib.suppress(RuntimeError, TypeError):
        components.window.position_changed.disconnect(components.chat_bubble.reposition_near)
    with contextlib.suppress(RuntimeError, TypeError):
        components.window.position_changed.disconnect(components.todo_bubble.reposition_near)

    try:
        components.screenshot_overlay.cleanup()
    except Exception:
        logger.exception("Error during ScreenshotOverlay cleanup")

    try:
        components.hotkey_manager.cleanup()
    except Exception:
        logger.exception("Error during HotkeyManager cleanup")

    try:
        components.fullscreen_monitor.cleanup()
    except Exception:
        logger.exception("Error during FullscreenMonitor cleanup")

    try:
        components.settings_dialog.cleanup()
    except Exception:
        logger.exception("Error during SettingsDialog cleanup")

    try:
        components.sound_manager.cleanup()
    except Exception:
        logger.exception("Error during SoundManager cleanup")

    try:
        components.todo_bubble.cleanup()
    except Exception:
        logger.exception("Error during TodoBubble cleanup")

    try:
        components.chat_bubble.cleanup()
    except Exception:
        logger.exception("Error during ChatBubble cleanup")

    try:
        components.status_panel.cleanup()
    except Exception:
        logger.exception("Error during StatusPanel cleanup")

    try:
        components.window.cleanup()
        components.window.hide()
    except Exception:
        logger.exception("Error during PetWindow cleanup")

    try:
        components.tray.cleanup()
    except Exception:
        logger.exception("Error during MarshmallowTray cleanup")

    for unsub in components._unsubscribers:
        try:
            unsub()
        except Exception:
            logger.exception("Error unsubscribing EventBus handler")
    components._unsubscribers.clear()

    try:
        components.db.close()
    except Exception:
        logger.exception("Error closing SQLite database")

    if components._quit_event is not None:
        components._quit_event.set()
        return

    should_stop = components._owns_loop if stop_loop is None else stop_loop
    if should_stop:
        if components.loop.is_running():
            components.loop.stop()
        components.app.quit()


def create_app_components(
    config: AppConfig | None = None,
    *,
    app: QApplication | None = None,
    loop: asyncio.AbstractEventLoop | None = None,
    start_tick: bool = True,
    db_path: str | Path | None = None,
    model: Any = None,
    start_scheduler: bool = True,
    sound_backend: Any = None,
    config_path: str | Path | None = None,
    fullscreen_detector: Callable[[], bool] | None = None,
    hotkey_register_fn: Callable[[int, int, int], bool] | None = None,
    hotkey_unregister_fn: Callable[[int], bool] | None = None,
    startup_manager: StartupManager | None = None,
) -> AppComponents:
    """Instantiate and wire Storage, Core engines, Tools, AI Orchestrator, and Qt UI."""
    resolved_config = config if config is not None else load_config(config_path or "config.yaml")
    resolved_config_path = Path(config_path) if config_path is not None else None
    active_config_box: list[AppConfig] = [resolved_config]

    resolved_app = app
    if resolved_app is None:
        existing = QApplication.instance()
        if isinstance(existing, QApplication):
            resolved_app = existing
        else:
            resolved_app = QApplication(sys.argv)
    resolved_app.setQuitOnLastWindowClosed(False)

    owns_loop = loop is None
    resolved_loop: asyncio.AbstractEventLoop
    if loop is None:
        resolved_loop = qasync.QEventLoop(resolved_app)
        asyncio.set_event_loop(resolved_loop)
    else:
        resolved_loop = loop

    event_bus = EventBus(loop=resolved_loop)

    # Storage layer (SQLite + 6 repositories + PRAGMA user_version migrations)
    db = Database(db_path or "data/pet.db")
    db.initialize()
    profile_repo = PetProfileRepository(db)
    conv_repo = ConversationRepository(db)
    mem_repo = MemoryRepository(db)
    todo_repo = TodoRepository(db)
    activity_repo = ActivityLogRepository(db)
    settings_repo = SettingsRepository(db)

    # Restore cross-restart runtime preferences (D5)
    initial_dnd = settings_repo.get_bool("dnd_enabled", False)
    initial_muted = settings_repo.get_bool("sound_muted", resolved_config.sound.muted)
    initial_volume = max(
        0.0,
        min(1.0, settings_repo.get_float("sound_volume", resolved_config.sound.volume)),
    )
    raw_lang = settings_repo.get("ui_language", resolved_config.pet.language) or resolved_config.pet.language
    initial_language = "en" if str(raw_lang).strip().lower().startswith("en") else "zh_TW"
    raw_skin = settings_repo.get("pet_skin", getattr(resolved_config.pet, "skin", "storybook")) or "storybook"
    initial_skin = "flocked_3d" if str(raw_skin).strip().lower() == "flocked_3d" else "storybook"
    resolved_config.pet.skin = initial_skin  # type: ignore[assignment]

    # Core engines
    fsm = BehaviorFSM(
        event_bus,
        enable_roaming=resolved_config.pet.enable_roaming,
        quiet_hours=resolved_config.pet.quiet_hours,
    )
    unsubscribers: list[Callable[[], None]] = list(fsm.register_handlers())

    nurturing = NurturingEngine(
        profile_repo,
        activity_repo,
        event_bus,
        pet_name=resolved_config.pet.name,
        species=resolved_config.pet.species,
        settings_repo=settings_repo,
    )
    nurturing.apply_offline_decay()
    unsubscribers.extend(nurturing.register_handlers())

    scheduler = Scheduler(
        event_bus,
        nurturing,
        todo_repo,
        proactive_care_enabled=resolved_config.assistant.proactive_care_enabled,
        system_health_interval_s=resolved_config.assistant.system_health_interval_seconds,
        cpu_threshold=resolved_config.assistant.system_cpu_threshold,
        mem_threshold=resolved_config.assistant.system_mem_threshold,
        sit_reminder_minutes=resolved_config.assistant.sit_reminder_minutes,
        quiet_hours=resolved_config.pet.quiet_hours,
    )
    unsubscribers.extend(scheduler.register_handlers())

    note_service = NoteService(
        event_bus,
        notes_file=resolved_config.assistant.notes_file,
    )
    unsubscribers.extend(note_service.register_handlers())

    # Local safe tools (8 tools, including v0.2 LaunchAppTool) with Qt clipboard adapter
    clipboard_reader, clipboard_writer = _make_qt_clipboard_adapters()
    tool_registry = ToolRegistry()
    tool_registry.register(
        GetClipboardTool(
            max_chars=resolved_config.assistant.max_clipboard_chars,
            reader=clipboard_reader,
        )
    )
    tool_registry.register(SetClipboardTool(writer=clipboard_writer))
    tool_registry.register(
        ManageTodosTool(
            todo_repo,
            event_bus,
            on_todo_completed=nurturing.record_todo_completed,
        )
    )
    tool_registry.register(SetTimerTool(todo_repo, event_bus))
    tool_registry.register(GetSystemStatsTool())
    tool_registry.register(AppendNoteTool(notes_file=resolved_config.assistant.notes_file))
    tool_registry.register(ReadNoteTool(notes_file=resolved_config.assistant.notes_file))
    tool_registry.register(LaunchAppTool(lambda: active_config_box[0]))

    # AI memory & orchestrator
    memory = MemoryManager(
        conv_repo,
        mem_repo,
        max_context_turns=resolved_config.llm.max_context_turns,
    )
    unsubscribers.extend(memory.register_handlers(event_bus))
    orchestrator = AgentOrchestrator(
        resolved_config,
        event_bus,
        nurturing,
        memory,
        tool_registry,
        model=model,
    )
    unsubscribers.extend(orchestrator.register_handlers())

    # Desktop UI widgets, sound manager, fullscreen monitor & global hotkeys
    renderer = SpriteRenderer(
        sprites_dir=_resolve_sprites_dir(initial_skin),
        scale=resolved_config.pet.scale,
    )
    window = PetWindow(event_bus, renderer, resolved_config)
    tray = MarshmallowTray(event_bus, resolved_config)
    chat_bubble = ChatBubble(event_bus, resolved_config)
    todo_bubble = TodoBubble(event_bus, resolved_config)
    status_panel = StatusPanel(event_bus, resolved_config)
    settings_dialog = SettingsDialog(event_bus, resolved_config)
    screenshot_overlay = ScreenshotOverlay(event_bus, language=initial_language)
    sound_manager = SoundManager(
        event_bus,
        resolved_config,
        sounds_dir=_resolve_sounds_dir(),
        backend=sound_backend,
    )
    fullscreen_monitor = FullscreenMonitor(
        event_bus,
        enabled=resolved_config.assistant.fullscreen_auto_dnd,
        poll_interval_s=resolved_config.assistant.fullscreen_poll_seconds,
        detector=fullscreen_detector,
    )
    hotkey_manager = HotkeyManager(
        event_bus,
        resolved_app,
        enabled=resolved_config.assistant.hotkeys_enabled,
        hotkey_chat=resolved_config.assistant.hotkey_chat,
        hotkey_todo=resolved_config.assistant.hotkey_todo,
        hotkey_screenshot=resolved_config.assistant.hotkey_screenshot,
        register_fn=hotkey_register_fn,
        unregister_fn=hotkey_unregister_fn,
    )
    resolved_startup_manager = (
        startup_manager
        if startup_manager is not None
        else StartupManager(config_path=resolved_config_path)
    )

    # Apply restored persisted preferences across core, sound, tray, and UI synchronously
    sound_manager.set_muted(initial_muted)
    sound_manager.set_volume(initial_volume)
    sound_manager.set_dnd(initial_dnd)
    if initial_dnd:
        fsm._dnd_enabled = True
        scheduler._dnd_enabled = True
    tray._on_dnd_changed(DndChangedPayload(enabled=initial_dnd))
    tray._on_mute_changed(MuteChangedPayload(muted=initial_muted))
    status_panel._on_mute_changed(MuteChangedPayload(muted=initial_muted))
    status_panel._on_volume_changed(VolumePayload(volume=initial_volume))

    resolved_config.pet.language = initial_language  # type: ignore[assignment]
    nurturing.set_language(initial_language)
    scheduler.set_language(initial_language)
    status_panel.set_language(initial_language)
    status_panel.set_skin(initial_skin)
    settings_dialog.set_language(initial_language)
    chat_bubble.set_language(initial_language)
    todo_bubble.set_language(initial_language)
    tray.set_language(initial_language)
    window.set_language(initial_language)
    initial_accessories = nurturing.compute_accessories()
    window.set_active_accessories(initial_accessories.active_ids)
    status_panel.refresh_accessories(initial_accessories)
    status_panel.refresh_daily_quests(nurturing.compute_daily_quests())

    window.position_changed.connect(chat_bubble.reposition_near)
    window.position_changed.connect(todo_bubble.reposition_near)
    chat_bubble.reposition_near(window.sprite_screen_rect())
    todo_bubble.reposition_near(window.sprite_screen_rect())

    components = AppComponents(
        config=resolved_config,
        app=resolved_app,
        loop=resolved_loop,
        event_bus=event_bus,
        fsm=fsm,
        renderer=renderer,
        window=window,
        tray=tray,
        db=db,
        nurturing=nurturing,
        scheduler=scheduler,
        memory=memory,
        tool_registry=tool_registry,
        orchestrator=orchestrator,
        chat_bubble=chat_bubble,
        todo_bubble=todo_bubble,
        status_panel=status_panel,
        settings_repo=settings_repo,
        note_service=note_service,
        sound_manager=sound_manager,
        settings_dialog=settings_dialog,
        fullscreen_monitor=fullscreen_monitor,
        hotkey_manager=hotkey_manager,
        startup_manager=resolved_startup_manager,
        screenshot_overlay=screenshot_overlay,
        config_path=resolved_config_path,
        _unsubscribers=unsubscribers,
        dnd_enabled=initial_dnd,
        manual_dnd_enabled=initial_dnd,
        fullscreen_active=False,
        sound_muted=initial_muted,
        sound_volume=initial_volume,
        ui_language=initial_language,
        pet_skin=initial_skin,
        _owns_loop=owns_loop,
        _start_scheduler=start_scheduler,
    )

    async def _sync_effective_dnd() -> None:
        effective = components.manual_dnd_enabled or (
            components.config.assistant.fullscreen_auto_dnd and components.fullscreen_active
        )
        if effective == components.dnd_enabled:
            return
        components.dnd_enabled = effective
        await event_bus.publish(
            EventName.DND_CHANGED,
            DndChangedPayload(enabled=effective),
        )

    async def _on_toggle_dnd(payload: Any) -> None:
        requested: bool | None = None
        if isinstance(payload, TogglePayload):
            requested = payload.enabled
        elif isinstance(payload, bool):
            requested = payload
        elif hasattr(payload, "enabled"):
            requested = payload.enabled

        next_manual = (not components.manual_dnd_enabled) if requested is None else bool(requested)
        if next_manual == components.manual_dnd_enabled:
            await _sync_effective_dnd()
            return
        components.manual_dnd_enabled = next_manual
        settings_repo.set("dnd_enabled", next_manual)
        await _sync_effective_dnd()

    async def _on_fullscreen_changed(payload: Any) -> None:
        if isinstance(payload, FullscreenChangedPayload):
            active = bool(payload.active)
        elif isinstance(payload, bool):
            active = payload
        elif hasattr(payload, "active"):
            active = bool(payload.active)
        else:
            return

        components.fullscreen_active = active
        await _sync_effective_dnd()

        if components.config.assistant.fullscreen_auto_dnd and components.config.assistant.fullscreen_hide_pet:
            if active:
                if components.window.isVisible():
                    components._hidden_by_fullscreen = True
                    components.chat_bubble.hide()
                    components.todo_bubble.hide()
                    components.window.hide()
            elif components._hidden_by_fullscreen:
                components._hidden_by_fullscreen = False
                components.window.show()
                components.window.raise_()

    async def _on_toggle_mute(payload: Any) -> None:
        requested: bool | None = None
        if isinstance(payload, TogglePayload):
            requested = payload.enabled
        elif isinstance(payload, bool):
            requested = payload
        elif hasattr(payload, "enabled"):
            requested = payload.enabled
        elif hasattr(payload, "muted"):
            requested = payload.muted

        next_muted = (not components.sound_muted) if requested is None else bool(requested)
        if next_muted == components.sound_muted:
            return
        components.sound_muted = next_muted
        settings_repo.set("sound_muted", next_muted)
        await event_bus.publish(
            EventName.MUTE_CHANGED,
            MuteChangedPayload(muted=next_muted),
        )

    async def _on_set_volume(payload: Any) -> None:
        raw_volume: Any = None
        if isinstance(payload, VolumePayload):
            raw_volume = payload.volume
        elif isinstance(payload, (int, float)) and not isinstance(payload, bool):
            raw_volume = payload
        elif hasattr(payload, "volume"):
            raw_volume = payload.volume
        else:
            logger.warning("Ignoring invalid SET_VOLUME payload: %r", payload)
            return

        try:
            parsed = float(raw_volume)
        except (TypeError, ValueError):
            logger.warning("Ignoring non-numeric SET_VOLUME value: %r", raw_volume)
            return
        if math.isnan(parsed) or math.isinf(parsed):
            logger.warning("Ignoring non-finite SET_VOLUME value: %r", raw_volume)
            return

        next_volume = max(0.0, min(1.0, parsed))
        components.sound_volume = next_volume
        settings_repo.set("sound_volume", next_volume)
        await event_bus.publish(
            EventName.VOLUME_CHANGED,
            VolumePayload(volume=next_volume),
        )

    async def _on_settings_saved(payload: Any) -> None:
        new_cfg = getattr(payload, "config", None) if isinstance(payload, SettingsSavedPayload) else None
        if not isinstance(new_cfg, AppConfig):
            return

        prev_auto_start = bool(getattr(components.config.pet, "auto_start", False))
        components.config = new_cfg
        active_config_box[0] = new_cfg

        if components.config_path is not None:
            try:
                save_config(new_cfg, components.config_path)
            except Exception:
                logger.exception("Failed to save config.yaml to %s", components.config_path)

        if bool(new_cfg.pet.auto_start) != prev_auto_start:
            components.startup_manager.set_enabled(bool(new_cfg.pet.auto_start))

        # Live-apply settings across all subsystems
        nurturing.sync_profile_identity(new_cfg.pet.name, new_cfg.pet.species)
        fsm.reconfigure(
            enable_roaming=new_cfg.pet.enable_roaming,
            quiet_hours=new_cfg.pet.quiet_hours,
        )
        scheduler.reconfigure(
            proactive_care_enabled=new_cfg.assistant.proactive_care_enabled,
            system_health_interval_s=new_cfg.assistant.system_health_interval_seconds,
            cpu_threshold=new_cfg.assistant.system_cpu_threshold,
            mem_threshold=new_cfg.assistant.system_mem_threshold,
            sit_reminder_minutes=new_cfg.assistant.sit_reminder_minutes,
            quiet_hours=new_cfg.pet.quiet_hours,
        )
        orchestrator.update_config(new_cfg)
        sound_manager.update_config(new_cfg)
        status_panel.update_config(new_cfg)
        chat_bubble.update_config(new_cfg)
        todo_bubble.update_config(new_cfg)
        tray.update_config(new_cfg)
        window.update_config(new_cfg)
        fullscreen_monitor.reconfigure(
            enabled=new_cfg.assistant.fullscreen_auto_dnd,
            poll_interval_s=new_cfg.assistant.fullscreen_poll_seconds,
        )
        hotkey_manager.reconfigure(
            enabled=new_cfg.assistant.hotkeys_enabled,
            hotkey_chat=new_cfg.assistant.hotkey_chat,
            hotkey_todo=new_cfg.assistant.hotkey_todo,
            hotkey_screenshot=new_cfg.assistant.hotkey_screenshot,
        )
        if components.pet_skin != new_cfg.pet.skin:
            await _apply_skin(new_cfg.pet.skin)
        if components.ui_language != new_cfg.pet.language:
            components.ui_language = new_cfg.pet.language
            settings_repo.set("ui_language", new_cfg.pet.language)
            await event_bus.publish(
                EventName.LANGUAGE_CHANGED,
                LanguageChangedPayload(language=new_cfg.pet.language),
            )
        if components.sound_volume != new_cfg.sound.volume:
            components.sound_volume = new_cfg.sound.volume
            settings_repo.set("sound_volume", new_cfg.sound.volume)
            await event_bus.publish(
                EventName.VOLUME_CHANGED,
                VolumePayload(volume=new_cfg.sound.volume),
            )
        await _sync_effective_dnd()

    async def _apply_skin(raw_skin_value: str) -> None:
        next_skin = "flocked_3d" if str(raw_skin_value).strip().lower() == "flocked_3d" else "storybook"
        components.pet_skin = next_skin
        components.config.pet.skin = next_skin  # type: ignore[assignment]
        settings_repo.set("pet_skin", next_skin)
        renderer.reload_sprites(_resolve_sprites_dir(next_skin))
        await event_bus.publish(
            EventName.SKIN_CHANGED,
            SkinChangedPayload(skin=next_skin),
        )

    async def _on_set_skin(payload: Any) -> None:
        if isinstance(payload, SkinChangedPayload):
            raw = payload.skin
        elif isinstance(payload, str):
            raw = payload
        elif hasattr(payload, "skin"):
            raw = str(getattr(payload, "skin", "storybook"))
        else:
            return
        await _apply_skin(raw)

    async def _on_set_language(payload: Any) -> None:
        if isinstance(payload, LanguageChangedPayload):
            raw = payload.language
        elif isinstance(payload, str):
            raw = payload
        elif hasattr(payload, "language"):
            raw = str(getattr(payload, "language", "zh_TW"))
        else:
            return
        next_lang = "en" if str(raw).strip().lower().startswith("en") else "zh_TW"
        components.ui_language = next_lang
        components.config.pet.language = next_lang  # type: ignore[assignment]
        settings_repo.set("ui_language", next_lang)
        await event_bus.publish(
            EventName.LANGUAGE_CHANGED,
            LanguageChangedPayload(language=next_lang),
        )

    def _on_app_quit_requested(_payload: Any) -> None:
        logger.info("APP_QUIT_REQUESTED received; shutting down cleanly")
        components.quit_requested = True
        if components._quit_event is not None:
            components._quit_event.set()
        else:
            shutdown_components(components)

    components._unsubscribers.extend(
        [
            event_bus.subscribe(EventName.TOGGLE_DND, _on_toggle_dnd),
            event_bus.subscribe(EventName.FULLSCREEN_CHANGED, _on_fullscreen_changed),
            event_bus.subscribe(EventName.TOGGLE_MUTE, _on_toggle_mute),
            event_bus.subscribe(EventName.SET_VOLUME, _on_set_volume),
            event_bus.subscribe(EventName.SET_LANGUAGE, _on_set_language),
            event_bus.subscribe(EventName.SET_SKIN, _on_set_skin),
            event_bus.subscribe(EventName.SETTINGS_SAVED, _on_settings_saved),
            event_bus.subscribe(EventName.APP_QUIT_REQUESTED, _on_app_quit_requested),
        ]
    )

    if start_tick:
        start_tick_loop(components)

    return components


async def _run_app_lifecycle(
    components: AppComponents,
    *,
    auto_exit_s: float | None = None,
) -> int:
    """Run the desktop pet UI, Scheduler, and FSM loop inside qasync until quit."""
    quit_event = asyncio.Event()
    components._quit_event = quit_event

    def _on_about_to_quit() -> None:
        components.quit_requested = True
        quit_event.set()

    components.app.aboutToQuit.connect(_on_about_to_quit)

    start_tick_loop(components)
    if components._start_scheduler:
        components.scheduler.start()
    components.fullscreen_monitor.start()
    components.hotkey_manager.register_all()
    await components.nurturing.emit_stats()
    await components.nurturing.emit_daily_summary()
    await components.nurturing.emit_accessories()
    await components.nurturing.emit_daily_quests()
    await components.scheduler.emit_todos()
    await components.memory.emit_memories(components.event_bus)
    await components.event_bus.publish(
        EventName.MUTE_CHANGED,
        MuteChangedPayload(muted=components.sound_muted),
    )
    await components.event_bus.publish(
        EventName.VOLUME_CHANGED,
        VolumePayload(volume=components.sound_volume),
    )
    await components.event_bus.publish(
        EventName.DND_CHANGED,
        DndChangedPayload(enabled=components.dnd_enabled),
    )

    components.window.show()
    components.tray.show()

    auto_exit_task: asyncio.Task[None] | None = None
    if auto_exit_s is not None:
        delay = max(0.05, float(auto_exit_s))

        async def _trigger_auto_exit() -> None:
            await asyncio.sleep(delay)
            await components.event_bus.publish(EventName.APP_QUIT_REQUESTED, None)

        auto_exit_task = components.loop.create_task(
            _trigger_auto_exit(),
            name="auto-exit-smoke",
        )

    try:
        await quit_event.wait()
    finally:
        with contextlib.suppress(RuntimeError, TypeError):
            components.app.aboutToQuit.disconnect(_on_about_to_quit)

        if auto_exit_task is not None and not auto_exit_task.done():
            auto_exit_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await auto_exit_task

        try:
            await components.scheduler.stop()
        except Exception:
            logger.exception("Error stopping Scheduler")

        shutdown_components(components, stop_loop=False)

        if components.tick_task is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await components.tick_task

    return 0


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Desktop AI Pet — Marshmallow (Agent_1)")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Start the app with an in-memory DB, run FSM ticks, and exit cleanly.",
    )
    parser.add_argument(
        "--auto-exit",
        type=float,
        default=None,
        help="Automatically trigger APP_QUIT_REQUESTED after N seconds.",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Optional path to config.yaml.",
    )
    parser.add_argument(
        "--db",
        type=str,
        default=None,
        help="Optional path to SQLite database (or ':memory:').",
    )
    parser.add_argument(
        "--log-file",
        type=str,
        default=None,
        help="Optional path to rotating log file (defaults to data/ai_pet.log when not in smoke-test).",
    )
    parser.add_argument(
        "--workdir",
        type=str,
        default=None,
        help="Optional working directory (used by Windows login auto-start).",
    )
    args, _unknown = parser.parse_known_args(argv)
    return args


def configure_logging(
    log_file: str | Path | None = None,
    *,
    level: int = logging.INFO,
    max_bytes: int = 2 * 1024 * 1024,
    backup_count: int = 3,
) -> Path | None:
    """Configure console + optional UTF-8 rotating file logging (default `data/ai_pet.log`)."""
    root_logger = logging.getLogger()
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    if not root_logger.handlers:
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(formatter)
        root_logger.addHandler(stream_handler)
    root_logger.setLevel(level)

    if log_file is None:
        return None

    target_path = Path(log_file)
    resolved_target = target_path.resolve()
    for existing in root_logger.handlers:
        if isinstance(existing, RotatingFileHandler):
            with contextlib.suppress(Exception):
                if Path(existing.baseFilename).resolve() == resolved_target:
                    return target_path

    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            target_path,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
        return target_path
    except OSError:
        logger.warning("Unable to initialize file logging at %s", target_path, exc_info=True)
        return None


def main(argv: list[str] | None = None) -> int:
    """Application entry point wiring Qt + qasync event loop and graceful shutdown."""
    args = _parse_args(argv)
    if args.workdir:
        workdir_path = Path(args.workdir).expanduser()
        if workdir_path.is_dir():
            os.chdir(workdir_path)
    auto_exit_s: float | None = args.auto_exit
    db_path: str | Path | None = args.db
    if args.smoke_test:
        if auto_exit_s is None:
            auto_exit_s = _DEFAULT_SMOKE_EXIT_S
        if db_path is None:
            db_path = ":memory:"

    resolved_log_file: str | Path | None = args.log_file
    if resolved_log_file is None and not args.smoke_test and str(db_path or "") != ":memory:":
        resolved_log_file = Path("data/ai_pet.log")
    configure_logging(resolved_log_file)

    config_file = args.config if args.config is not None else "config.yaml"
    config = load_config(config_file)
    persist_config_path = None if args.smoke_test else config_file
    components = create_app_components(
        config=config,
        db_path=db_path,
        config_path=persist_config_path,
    )

    exit_code = 0
    try:
        with components.loop:
            exit_code = components.loop.run_until_complete(
                _run_app_lifecycle(components, auto_exit_s=auto_exit_s)
            )
    except KeyboardInterrupt:
        logger.info("Interrupted by user; shutting down")
        shutdown_components(components, stop_loop=False)
        exit_code = 0
    finally:
        shutdown_components(components, stop_loop=False)

    return exit_code


__all__ = [
    "AppComponents",
    "configure_logging",
    "create_app_components",
    "main",
    "shutdown_components",
    "start_tick_loop",
]


if __name__ == "__main__":
    raise SystemExit(main())
