"""Transparent, frameless, always-on-top desktop pet window with micro-animations."""

from __future__ import annotations

from collections.abc import Callable, Sequence
import math
import sys
import time
from typing import Any

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QContextMenuEvent,
    QDragEnterEvent,
    QDropEvent,
    QGuiApplication,
    QHideEvent,
    QMouseEvent,
    QMoveEvent,
    QPainter,
    QPaintEvent,
    QPixmap,
    QRegion,
    QScreen,
    QTransform,
)
from PySide6.QtWidgets import QMenu, QWidget

from ai_pet.config import AppConfig
from ai_pet.core.event_bus import (
    AccessoriesUpdatedPayload,
    CreateTodoPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    FileDroppedPayload,
    PetInteractionPayload,
    PetPettedPayload,
    PositionPayload,
    ShowReplyPayload,
    SkinChangedPayload,
    StateChangedPayload,
    TogglePayload,
    UserMessagePayload,
    extract_language_payload,
    normalize_language,
)
from ai_pet.ui.accessory_overlay import draw_accessories
from ai_pet.ui.particle_overlay import ParticleOverlay
from ai_pet.ui.radial_menu import RadialMenu
from ai_pet.ui.sprite_renderer import SpriteRenderer
from ai_pet.ui.style_helpers import QUICK_ACTION_PROMPTS, select_target_screen

_CONTEXT_MENU_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "open_chat_input": "開啟對話氣泡",
        "screenshot_qa": "截圖問答",
        "translate_clipboard": "翻譯剪貼簿",
        "summarize_clipboard": "摘要剪貼簿",
        "system_stats": "查詢系統狀態",
        "start_pomodoro": "{mins} 分鐘番茄鐘",
        "pomodoro_title": "專注番茄鐘",
        "feed_pet": "餵小餅乾",
        "nap_requested": "休息小睡",
        "wake_requested": "叫醒小夥伴",
        "open_status_panel": "伴侶狀態面板",
        "toggle_dnd": "切換勿擾模式",
        "reset_position": "復位至螢幕中央",
        "quit": "安全退出",
        **QUICK_ACTION_PROMPTS["zh_TW"],
    },
    "en": {
        "open_chat_input": "Open Chat Bubble",
        "screenshot_qa": "Screenshot Q&A",
        "translate_clipboard": "Translate Clipboard",
        "summarize_clipboard": "Summarize Clipboard",
        "system_stats": "Check System Status",
        "start_pomodoro": "{mins}m Pomodoro",
        "feed_pet": "Feed Cookie",
        "nap_requested": "Take a Nap",
        "wake_requested": "Wake Up",
        "open_status_panel": "Companion Status Panel",
        "toggle_dnd": "Toggle Do Not Disturb",
        "reset_position": "Reset to Screen Center",
        "quit": "Quit Safely",
        **QUICK_ACTION_PROMPTS["en"],
    },
}


_MICRO_ANIM_DURATIONS_S: dict[str, float] = {
    "nod": 0.65,
    "bounce": 0.80,
    "cheer": 1.10,
    "yawn": 1.30,
    "sweat": 0.55,
    "eat": 1.10,
}


def _compute_micro_transform(
    action: str,
    progress: float,
    width: int,
    height: int,
    *,
    anchor_x: float | None = None,
    anchor_y: float | None = None,
) -> QTransform:
    """Compute safe in-canvas QPainter transform anchored at sprite bottom-center (feet)."""
    p = max(0.0, min(1.0, progress))
    dx = 0.0
    dy = 0.0
    sx = 1.0
    sy = 1.0
    rot_deg = 0.0

    if action == "nod":
        # Gentle two-beat nod squash
        wave = math.sin(2.0 * math.pi * p)
        amp = 1.0 if p < 0.5 else 0.55
        dip = max(0.0, wave) * amp
        dy = 3.5 * dip
        sy = 1.0 - 0.06 * dip
        sx = 1.0 + 0.03 * dip
    elif action == "bounce":
        # Squash takeoff -> elastic hop -> soft landing
        if p < 0.18:
            t = math.sin((p / 0.18) * math.pi)
            sx = 1.0 + 0.06 * t
            sy = 1.0 - 0.08 * t
        elif p < 0.68:
            t = (p - 0.18) / 0.50
            arc = math.sin(t * math.pi)
            dy = -8.0 * arc
            sx = 1.0 - 0.04 * arc
            sy = 1.0 + 0.04 * arc
        else:
            t = (p - 0.68) / 0.32
            settle = math.sin(t * math.pi) * (1.0 - t * 0.5)
            sx = 1.0 + 0.04 * settle
            sy = 1.0 - 0.05 * settle
    elif action == "cheer":
        # Double joyful hop with light tilt wiggle
        hop = abs(math.sin(2.0 * math.pi * p))
        dy = -9.0 * hop
        rot_deg = 5.0 * math.sin(4.0 * math.pi * p) * (1.0 - 0.25 * p)
        sx = 1.0 - 0.03 * hop
        sy = 1.0 + 0.04 * hop
    elif action == "yawn":
        # Slow relaxed stretch & breath
        stretch = math.sin(math.pi * p)
        sy = 1.0 + 0.04 * stretch - 0.02 * math.sin(2.0 * math.pi * p)
        sx = 1.0 - 0.025 * stretch
    elif action == "sweat":
        # Quick startled horizontal micro-shake
        dx = -3.0 * math.sin(4.0 * math.pi * p) * (1.0 - p)
    elif action == "eat":
        # Rhythmic happy munching bounce (3 cheerful chews)
        chew = abs(math.sin(3.0 * math.pi * p))
        sy = 1.0 - 0.055 * chew
        sx = 1.0 + 0.045 * chew
        dy = -2.5 * max(0.0, math.sin(3.0 * math.pi * p))
        rot_deg = 2.5 * math.sin(3.0 * math.pi * p)

    cx = anchor_x if anchor_x is not None else (width * 0.5)
    cy = anchor_y if anchor_y is not None else float(height)
    transform = QTransform()
    transform.translate(cx + dx, cy + dy)
    if abs(rot_deg) > 1e-3:
        transform.rotate(rot_deg)
    if abs(sx - 1.0) > 1e-3 or abs(sy - 1.0) > 1e-3:
        transform.scale(sx, sy)
    transform.translate(-cx, -cy)
    return transform


class PetWindow(QWidget):
    """Floating transparent desktop window displaying the animated Marshmallow pet."""

    position_changed = Signal(QRect)

    _CANVAS_PAD_PX: int = 24
    _DRAG_THRESHOLD_PX: int = 5
    _RUB_MIN_STEP_PX: int = 4
    _RUB_WINDOW_S: float = 1.2
    _RUB_REQUIRED_REVERSALS: int = 2
    _RUB_MIN_DISTANCE_PX: int = 20
    _PET_COOLDOWN_S: float = 2.0
    _MICRO_TIMER_INTERVAL_MS: int = 33
    _SAME_ACTION_DEBOUNCE_S: float = 0.25

    def __init__(
        self,
        event_bus: EventBus,
        renderer: SpriteRenderer,
        config: AppConfig,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._event_bus = event_bus
        self._renderer = renderer
        self._config = config
        self._cleaned_up = False
        self._last_emitted_geometry: QRect | None = None
        self._current_fsm_state: str = "idle"
        self._pomodoro_active: bool = False

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if config.pet.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setWindowTitle(config.pet.name)

        self.setFixedSize(self._canvas_size())

        # Click-through vector particle overlay centered on PetWindow
        self._particle_overlay = ParticleOverlay(always_on_top=config.pet.always_on_top)
        # Floating orbit bubble radial menu (right-click)
        self._current_skin: str = str(getattr(config.pet, "skin", "storybook"))
        self._active_accessories: tuple[str, ...] = ()
        self._radial_menu = RadialMenu(event_bus, config)

        # Mouse interaction state
        self._left_pressed = False
        self._is_dragging = False
        self._suppress_next_release_click = False
        self._press_global_pos = QPoint()
        self._drag_offset = QPoint()

        # Petting (cursor rub) state
        self._last_hover_x: int | None = None
        self._last_hover_dir: int = 0
        self._rub_reversals: int = 0
        self._rub_distance: int = 0
        self._rub_window_start: float = 0.0
        self._last_petted_at: float = float("-inf")

        # Micro-animation state (on-demand 30 FPS QTimer; zero idle CPU)
        self._micro_action: str | None = None
        self._micro_elapsed_s: float = 0.0
        self._micro_duration_s: float = 0.0
        self._micro_last_tick_at: float = 0.0
        self._micro_transform: QTransform | None = None
        self._transformed_pixmap: QPixmap | None = None

        self._micro_anim_timer = QTimer(self)
        self._micro_anim_timer.setInterval(self._MICRO_TIMER_INTERVAL_MS)
        self._micro_anim_timer.timeout.connect(self._on_micro_anim_tick)

        # Active context menu reference & language
        self._context_menu: QMenu | None = None
        self._language: str = normalize_language(getattr(config.pet, "language", "zh_TW"))

        # Non-blocking sprite frame QTimer
        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._on_anim_tick)
        self._sync_anim_timer()

        # Subscribe to EventBus events
        self._unsubscribers: list[Callable[[], None]] = [
            self._event_bus.subscribe(EventName.STATE_CHANGED, self._on_state_changed),
            self._event_bus.subscribe(EventName.ROAM_STEP, self._on_roam_step),
            self._event_bus.subscribe(EventName.TOGGLE_VISIBILITY, self._on_toggle_visibility),
            self._event_bus.subscribe(EventName.RESET_POSITION, self._on_reset_position),
            self._event_bus.subscribe(EventName.SHOW_REPLY, self._on_show_reply),
            self._event_bus.subscribe(EventName.FEED_PET, self._on_feed_pet),
            self._event_bus.subscribe(EventName.LANGUAGE_CHANGED, self._on_language_changed),
            self._event_bus.subscribe(EventName.SKIN_CHANGED, self._on_skin_changed),
            self._event_bus.subscribe(EventName.ACCESSORIES_UPDATED, self._on_accessories_updated),
            self._event_bus.subscribe(EventName.POMODORO_STARTED, self._on_pomodoro_started),
            self._event_bus.subscribe(EventName.POMODORO_COMPLETED, self._on_pomodoro_completed),
            self._event_bus.subscribe(EventName.TODOS_UPDATED, self._on_todos_updated),
            self._event_bus.subscribe(EventName.OPEN_CHAT_INPUT, self._on_close_radial_menu),
            self._event_bus.subscribe(EventName.OPEN_TODO_BUBBLE, self._on_close_radial_menu),
        ]

        self._update_window_mask()
        self.center_on_primary_screen()

    @property
    def particle_overlay(self) -> ParticleOverlay:
        return self._particle_overlay

    @property
    def radial_menu(self) -> RadialMenu:
        return self._radial_menu

    @property
    def active_micro_action(self) -> str | None:
        return self._micro_action

    @property
    def active_accessories(self) -> tuple[str, ...]:
        return self._active_accessories

    def set_active_accessories(self, active_ids: Sequence[str]) -> tuple[str, ...]:
        """Update equipped vector accessories and repaint/re-mask immediately."""
        normalized = tuple(
            str(item).strip().lower() for item in active_ids if str(item).strip()
        )
        if normalized == self._active_accessories:
            return self._active_accessories
        self._active_accessories = normalized
        if not self._cleaned_up:
            self._rebuild_transformed_pixmap()
            self._update_window_mask()
            self.update()
        return self._active_accessories

    def _sync_anim_timer(self) -> None:
        if self._cleaned_up:
            return
        fps = max(1, self._renderer.current_fps())
        interval_ms = max(16, round(1000 / fps))
        self._anim_timer.setInterval(interval_ms)
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def _on_anim_tick(self) -> None:
        if self._cleaned_up:
            return
        if self._renderer.advance_frame():
            self._rebuild_transformed_pixmap()
            self._update_window_mask()
            self.update()

    def _canvas_padding(self) -> tuple[int, int]:
        frame = self._renderer.frame_size()
        pad_x = max(0, round(frame.width() * (self._CANVAS_PAD_PX / 128.0)))
        pad_y = max(0, round(frame.height() * (self._CANVAS_PAD_PX / 128.0)))
        return pad_x, pad_y

    def _canvas_size(self) -> QSize:
        frame = self._renderer.frame_size()
        pad_x, pad_y = self._canvas_padding()
        return QSize(frame.width() + pad_x * 2, frame.height() + pad_y * 2)

    def sprite_local_rect(self) -> QRectF:
        """Inner sprite rectangle inside the expanded PetWindow transparent canvas."""
        frame = self._renderer.frame_size()
        pad_x, pad_y = self._canvas_padding()
        return QRectF(float(pad_x), float(pad_y), float(frame.width()), float(frame.height()))

    def sprite_screen_rect(self) -> QRect:
        """Global screen rectangle of Marshmallow's inner sprite for UI bubble/menu anchoring."""
        frame = self._renderer.frame_size()
        pad_x, pad_y = self._canvas_padding()
        return QRect(self.pos() + QPoint(pad_x, pad_y), frame)

    def _rebuild_transformed_pixmap(self) -> None:
        if self._micro_transform is None and not self._active_accessories:
            self._transformed_pixmap = None
            return
        base = self._renderer.current_pixmap()
        if base.isNull():
            self._transformed_pixmap = None
            return
        pad_x, pad_y = self._canvas_padding()
        sprite_rect = self.sprite_local_rect()
        visual_state = self._renderer.current_state
        facing_right = self._renderer.facing_right
        frame_index = self._renderer.frame_index

        rendered = QPixmap(self.size())
        rendered.fill(Qt.GlobalColor.transparent)
        painter = QPainter(rendered)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 1. Behind layer (warm stardust halo & fluffy cloud cushion stay grounded under paws)
        if self._active_accessories:
            draw_accessories(
                painter,
                sprite_rect,
                self._active_accessories,
                visual_state=visual_state,
                facing_right=facing_right,
                skin=self._current_skin,
                frame_index=frame_index,
                layer="behind",
            )

        # 2. Sprite frame + head PNG accessories locked together under active micro-transform
        painter.save()
        if self._micro_transform is not None:
            painter.setTransform(self._micro_transform)
        painter.drawPixmap(pad_x, pad_y, base)
        if self._active_accessories:
            draw_accessories(
                painter,
                sprite_rect,
                self._active_accessories,
                visual_state=visual_state,
                facing_right=facing_right,
                skin=self._current_skin,
                frame_index=frame_index,
                layer="head",
            )
        painter.restore()

        # 3. Companion floating props hovering beside Marshmallow in outer canvas margin
        if self._active_accessories:
            draw_accessories(
                painter,
                sprite_rect,
                self._active_accessories,
                visual_state=visual_state,
                facing_right=facing_right,
                skin=self._current_skin,
                frame_index=frame_index,
                layer="companion",
            )

        painter.end()
        self._transformed_pixmap = rendered

    def _update_window_mask(self) -> None:
        # On Windows, WA_TranslucentBackground uses a WS_EX_LAYERED per-pixel alpha surface
        # whose alpha == 0 pixels are natively click-through. Calling SetWindowRgn via
        # QWidget.setMask() at 12-30 FPS collides with DWM UpdateLayeredWindow (especially on
        # soft-alpha flocked_3d sprites), clipping fuzzy fur edges and causing intermittent
        # surface disappearance.
        if sys.platform == "win32" and self.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground):
            return
        pixmap = (
            self._transformed_pixmap
            if self._transformed_pixmap is not None
            else self._renderer.current_pixmap()
        )
        if pixmap.isNull():
            return
        mask = pixmap.mask()
        if mask.isNull():
            return
        region = QRegion(mask)
        if not region.isEmpty():
            self.setMask(region)

    def _stop_micro_animation(self) -> None:
        was_active = self._micro_action is not None or self._micro_transform is not None
        self._micro_anim_timer.stop()
        self._micro_action = None
        self._micro_elapsed_s = 0.0
        self._micro_duration_s = 0.0
        self._micro_transform = None
        if not self._cleaned_up:
            self._rebuild_transformed_pixmap()
            if was_active:
                self._update_window_mask()
                self.update()
        else:
            self._transformed_pixmap = None

    def trigger_micro_animation(self, action: str) -> bool:
        """Start a safe in-canvas micro-animation and spawn click-through particles."""
        if self._cleaned_up:
            return False
        key = (action or "").strip().lower()
        duration = _MICRO_ANIM_DURATIONS_S.get(key)
        if duration is None:
            return False
        # Skip while dragging or hidden to avoid floating particles / conflicting transforms
        if self._is_dragging or self._current_fsm_state == "dragging" or not self.isVisible():
            return False
        # Avoid double-burst when FEED_PET and SHOW_REPLY(action="eat") arrive back-to-back
        if (
            self._micro_action == key
            and self._micro_anim_timer.isActive()
            and self._micro_elapsed_s < self._SAME_ACTION_DEBOUNCE_S
        ):
            return False

        self._micro_action = key
        self._micro_elapsed_s = 0.0
        self._micro_duration_s = duration
        self._micro_last_tick_at = time.monotonic()
        sprite_rect = self.sprite_local_rect()
        self._micro_transform = _compute_micro_transform(
            key,
            0.0,
            int(sprite_rect.width()),
            int(sprite_rect.height()),
            anchor_x=sprite_rect.center().x(),
            anchor_y=sprite_rect.bottom(),
        )
        self._rebuild_transformed_pixmap()
        self._update_window_mask()
        self.update()

        if not self._micro_anim_timer.isActive():
            self._micro_anim_timer.start()

        self._particle_overlay.follow_rect(self.sprite_screen_rect())
        self._particle_overlay.spawn(key)
        return True

    def step_micro_animation(self, dt: float = 1.0 / 30.0) -> None:
        """Advance the active geometric micro-animation by `dt` seconds."""
        if self._cleaned_up or self._micro_action is None:
            self._stop_micro_animation()
            return
        if self._is_dragging or not self.isVisible():
            self._stop_micro_animation()
            self._particle_overlay.clear()
            return

        self._micro_elapsed_s += max(0.001, min(0.1, float(dt)))
        if self._micro_elapsed_s >= self._micro_duration_s:
            self._stop_micro_animation()
            return

        progress = self._micro_elapsed_s / max(0.01, self._micro_duration_s)
        sprite_rect = self.sprite_local_rect()
        self._micro_transform = _compute_micro_transform(
            self._micro_action,
            progress,
            int(sprite_rect.width()),
            int(sprite_rect.height()),
            anchor_x=sprite_rect.center().x(),
            anchor_y=sprite_rect.bottom(),
        )
        self._rebuild_transformed_pixmap()
        self._update_window_mask()
        self.update()

    def _on_micro_anim_tick(self) -> None:
        now = time.monotonic()
        dt = now - self._micro_last_tick_at if self._micro_last_tick_at > 0.0 else (1.0 / 30.0)
        self._micro_last_tick_at = now
        self.step_micro_animation(dt)

    def _select_target_screen(self, pos: QPoint) -> QScreen | None:
        pet_center = pos + QPoint(self.width() // 2, self.height() // 2)
        return select_target_screen(pet_center)

    @property
    def language(self) -> str:
        return self._language

    def set_language(self, language: str) -> str:
        """Switch right-click context menu & radial bubble menu labels to `zh_TW` or `en`."""
        self._language = normalize_language(language)
        self._radial_menu.set_language(self._language)
        return self._language

    def update_config(self, config: AppConfig) -> None:
        """Apply updated runtime configuration (Pomodoro minutes, custom radial actions)."""
        self._config = config
        self._current_skin = str(getattr(config.pet, "skin", self._current_skin))
        self._radial_menu.update_config(config)

    def clamp_position(self, pos: QPoint) -> QPoint:
        """Clamp window top-left position inside nearest screen's availableGeometry."""
        screen = self._select_target_screen(pos)
        if screen is None:
            return QPoint(pos)
        avail = screen.availableGeometry()
        min_x = avail.left()
        min_y = avail.top()
        max_x = max(min_x, avail.left() + avail.width() - self.width())
        max_y = max(min_y, avail.top() + avail.height() - self.height())
        clamped_x = max(min_x, min(pos.x(), max_x))
        clamped_y = max(min_y, min(pos.y(), max_y))
        return QPoint(clamped_x, clamped_y)

    def _emit_position_changed(self, *, force: bool = False) -> None:
        if self._cleaned_up:
            return
        rect = self.sprite_screen_rect()
        self._particle_overlay.follow_rect(rect)
        if force or self._last_emitted_geometry != rect:
            self._last_emitted_geometry = QRect(rect)
            self.position_changed.emit(QRect(rect))

    def _move_and_notify(self, target_pos: QPoint) -> None:
        self.move(target_pos)
        self._emit_position_changed(force=True)

    def center_on_primary_screen(self) -> None:
        """Center the pet window on the primary screen's available geometry."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            screens = QGuiApplication.screens()
            screen = screens[0] if screens else None
        if screen is None:
            return
        avail = screen.availableGeometry()
        x = avail.left() + (avail.width() - self.width()) // 2
        y = avail.top() + (avail.height() - self.height()) // 2
        self._move_and_notify(self.clamp_position(QPoint(x, y)))

    def _clear_context_menu(self, menu: QMenu) -> None:
        if self._context_menu is menu:
            self._context_menu = None

    def create_context_menu(self) -> QMenu:
        """Create context menu with EventBus-wired actions (12 keys total)."""
        if self._context_menu is not None:
            prev_menu = self._context_menu
            self._context_menu = None
            try:
                prev_menu.close()
            except RuntimeError:
                pass

        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        menu.destroyed.connect(lambda _obj=None, m=menu: self._clear_context_menu(m))

        default_pomodoro_mins = max(
            1,
            int(getattr(self._config.assistant, "default_pomodoro_minutes", 25)),
        )
        strings = _CONTEXT_MENU_I18N.get(self._language, _CONTEXT_MENU_I18N["zh_TW"])

        action_specs: list[tuple[str, str, EventName, Any]] = [
            ("open_chat_input", strings["open_chat_input"], EventName.OPEN_CHAT_INPUT, None),
            ("screenshot_qa", strings["screenshot_qa"], EventName.REQUEST_SCREENSHOT, None),
            (
                "translate_clipboard",
                strings["translate_clipboard"],
                EventName.USER_MESSAGE,
                UserMessagePayload(
                    text=strings["prompt_translate"],
                    quick_action="translate_clipboard",
                ),
            ),
            (
                "summarize_clipboard",
                strings["summarize_clipboard"],
                EventName.USER_MESSAGE,
                UserMessagePayload(
                    text=strings["prompt_summarize"],
                    quick_action="summarize_clipboard",
                ),
            ),
            (
                "system_stats",
                strings["system_stats"],
                EventName.USER_MESSAGE,
                UserMessagePayload(
                    text=strings["prompt_system_stats"],
                    quick_action="system_stats",
                ),
            ),
            (
                "start_pomodoro",
                strings["start_pomodoro"].format(mins=default_pomodoro_mins),
                EventName.CREATE_TODO,
                CreateTodoPayload(
                    title=strings["pomodoro_title"],
                    kind="pomodoro",
                    due_minutes=default_pomodoro_mins,
                ),
            ),
            ("feed_pet", strings["feed_pet"], EventName.FEED_PET, FeedPetPayload(snack="cookie")),
            ("nap_requested", strings["nap_requested"], EventName.NAP_REQUESTED, None),
            ("wake_requested", strings["wake_requested"], EventName.WAKE_REQUESTED, None),
            ("open_status_panel", strings["open_status_panel"], EventName.OPEN_STATUS_PANEL, None),
            ("toggle_dnd", strings["toggle_dnd"], EventName.TOGGLE_DND, TogglePayload(enabled=None)),
            ("reset_position", strings["reset_position"], EventName.RESET_POSITION, None),
            ("quit", strings["quit"], EventName.APP_QUIT_REQUESTED, None),
        ]

        for idx, (key, label, event_name, payload) in enumerate(action_specs):
            if idx in (5, 9, 12):
                menu.addSeparator()
            action = QAction(label, menu)
            action.setObjectName(key)
            action.setData(key)
            if key == "feed_pet" and self._is_focus_locked():
                action.setEnabled(False)
            action.triggered.connect(
                lambda _checked=False, ev=event_name, pl=payload: self._event_bus.emit_nowait(
                    ev, pl
                )
            )
            menu.addAction(action)

        self._context_menu = menu
        return menu

    def _is_focus_locked(self) -> bool:
        """Return True while an active Pomodoro session locks petting/feeding."""
        return self._pomodoro_active or self._current_fsm_state == "studying"

    def _reset_petting_tracker(self) -> None:
        self._last_hover_x = None
        self._last_hover_dir = 0
        self._rub_reversals = 0
        self._rub_distance = 0
        self._rub_window_start = 0.0

    def _open_context_menu(self, global_pos: QPoint) -> None:
        del global_pos
        if self._cleaned_up:
            return
        self._reset_petting_tracker()
        if self._radial_menu.isVisible():
            self._radial_menu.close_menu()
            return
        # Synchronously close ChatBubble / TodoBubble BEFORE opening and activating RadialMenu
        self._event_bus.publish_sync(EventName.RADIAL_MENU_OPENED, None)
        self._radial_menu.open_around(
            self.sprite_screen_rect(),
            current_state=self._current_fsm_state,
            current_skin=self._current_skin,
            pomodoro_active=self._is_focus_locked(),
        )

    def _track_petting(self, local_x: int) -> None:
        if self._is_focus_locked() or self._radial_menu.isVisible():
            self._reset_petting_tracker()
            return
        now = time.monotonic()
        if self._last_hover_x is None:
            self._last_hover_x = local_x
            self._rub_window_start = now
            return

        dx = local_x - self._last_hover_x
        if abs(dx) < self._RUB_MIN_STEP_PX:
            return

        if now - self._rub_window_start > self._RUB_WINDOW_S:
            self._rub_reversals = 0
            self._rub_distance = 0
            self._rub_window_start = now
            self._last_hover_dir = 0

        direction = 1 if dx > 0 else -1
        if self._last_hover_dir != 0 and direction != self._last_hover_dir:
            self._rub_reversals += 1
        self._last_hover_dir = direction
        self._last_hover_x = local_x
        self._rub_distance += abs(dx)

        if (
            self._rub_reversals >= self._RUB_REQUIRED_REVERSALS
            and self._rub_distance >= self._RUB_MIN_DISTANCE_PX
            and (now - self._last_petted_at) >= self._PET_COOLDOWN_S
        ):
            intensity = min(2.0, max(0.5, self._rub_distance / 80.0))
            self._last_petted_at = now
            self._rub_reversals = 0
            self._rub_distance = 0
            self._rub_window_start = now
            self._event_bus.emit_nowait(
                EventName.PET_PETTED,
                PetPettedPayload(intensity=intensity),
            )

    # ------------------------------------------------------------------
    # EventBus handlers
    # ------------------------------------------------------------------

    def _on_state_changed(self, payload: Any) -> None:
        if isinstance(payload, StateChangedPayload):
            raw_state = payload.current_state
            target_state = payload.effective_visual_state or payload.current_state
        elif isinstance(payload, dict):
            raw_state = str(payload.get("current_state", "idle"))
            target_state = payload.get("effective_visual_state") or raw_state
        elif hasattr(payload, "effective_visual_state") or hasattr(payload, "current_state"):
            raw_state = str(getattr(payload, "current_state", "idle"))
            target_state = getattr(payload, "effective_visual_state", "") or raw_state
        else:
            raw_state = str(payload)
            target_state = raw_state

        self._current_fsm_state = str(raw_state).strip().lower()
        if self._current_fsm_state == "dragging":
            self._stop_micro_animation()
            self._particle_overlay.clear()

        self._renderer.set_state(target_state)
        self._sync_anim_timer()
        self._rebuild_transformed_pixmap()
        self._update_window_mask()
        self.update()

    def _on_roam_step(self, payload: Any) -> None:
        dx = int(getattr(payload, "dx", 0))
        dy = int(getattr(payload, "dy", 0))
        facing_right = bool(getattr(payload, "facing_right", True))

        self._renderer.set_facing_right(facing_right)
        target_pos = self.clamp_position(self.pos() + QPoint(dx, dy))
        self._move_and_notify(target_pos)
        self._rebuild_transformed_pixmap()
        self._update_window_mask()
        self.update()

    def _on_toggle_visibility(self, payload: Any) -> None:
        enabled: bool | None = None
        if isinstance(payload, TogglePayload):
            enabled = payload.enabled
        elif isinstance(payload, bool):
            enabled = payload
        elif hasattr(payload, "enabled"):
            enabled = payload.enabled

        visible = bool(enabled) if enabled is not None else not self.isVisible()
        self.setVisible(visible)
        if visible:
            self.raise_()
        else:
            self._stop_micro_animation()
            self._particle_overlay.clear()

    def _on_reset_position(self, _payload: Any) -> None:
        self.center_on_primary_screen()

    def _on_show_reply(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, ShowReplyPayload):
            action = payload.action
        elif isinstance(payload, dict):
            action = str(payload.get("action", "none"))
        else:
            action = str(getattr(payload, "action", "none"))
        self.trigger_micro_animation(action)

    def _on_feed_pet(self, _payload: Any) -> None:
        if self._cleaned_up or self._is_focus_locked():
            return
        self.trigger_micro_animation("eat")

    def _on_pomodoro_started(self, _payload: Any) -> None:
        self._pomodoro_active = True
        self._reset_petting_tracker()

    def _on_pomodoro_completed(self, _payload: Any) -> None:
        self._pomodoro_active = False

    def _on_todos_updated(self, payload: Any) -> None:
        if not hasattr(payload, "items"):
            return
        items = getattr(payload, "items", ())
        self._pomodoro_active = any(
            getattr(item, "kind", "") == "pomodoro"
            and getattr(item, "status", "") == "pending"
            for item in items
        )
        if self._pomodoro_active:
            self._reset_petting_tracker()

    def _on_language_changed(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        lang = extract_language_payload(payload)
        if lang is not None:
            self.set_language(lang)

    def refresh_sprites(self) -> None:
        """Resize/re-mask/repaint after `SpriteRenderer.reload_sprites()` switches skins."""
        if self._cleaned_up:
            return
        new_size = self._canvas_size()
        if new_size != self.size():
            self.setFixedSize(new_size)
        self._sync_anim_timer()
        self._rebuild_transformed_pixmap()
        self._update_window_mask()
        self.update()

    def _on_skin_changed(self, payload: Any) -> None:
        if isinstance(payload, SkinChangedPayload):
            skin = payload.skin
        elif isinstance(payload, str):
            skin = payload
        elif hasattr(payload, "skin"):
            skin = str(getattr(payload, "skin", self._current_skin))
        else:
            skin = self._current_skin
        self._current_skin = "flocked_3d" if str(skin).strip().lower() == "flocked_3d" else "storybook"
        self._radial_menu.set_skin(self._current_skin)
        self.refresh_sprites()

    def _on_accessories_updated(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, AccessoriesUpdatedPayload):
            active_ids = payload.active_ids
        elif isinstance(payload, dict):
            active_ids = tuple(str(x) for x in payload.get("active_ids", ()))
        elif hasattr(payload, "active_ids"):
            active_ids = tuple(str(x) for x in getattr(payload, "active_ids", ()))
        else:
            return
        self.set_active_accessories(active_ids)

    def _on_close_radial_menu(self, _payload: Any) -> None:
        if not self._cleaned_up:
            self._radial_menu.close_menu()

    # ------------------------------------------------------------------
    # Qt event overrides
    # ------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform,
            self._transformed_pixmap is not None,
        )
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        if self._transformed_pixmap is not None:
            if not self._transformed_pixmap.isNull():
                painter.drawPixmap(0, 0, self._transformed_pixmap)
        else:
            pixmap = self._renderer.current_pixmap()
            if not pixmap.isNull():
                pad_x, pad_y = self._canvas_padding()
                painter.drawPixmap(pad_x, pad_y, pixmap)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            dismissed_radial = False
            if self._radial_menu.isVisible():
                self._radial_menu.close_menu()
                dismissed_radial = True
            elif self._radial_menu.was_recently_closed():
                dismissed_radial = True
            self._left_pressed = True
            self._is_dragging = False
            self._suppress_next_release_click = dismissed_radial
            global_pt = event.globalPosition().toPoint()
            self._press_global_pos = global_pt
            self._drag_offset = global_pt - self.pos()
            event.accept()
            return

        if event.button() == Qt.MouseButton.RightButton:
            self._open_context_menu(event.globalPosition().toPoint())
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        global_pt = event.globalPosition().toPoint()
        local_pt = event.position().toPoint()

        if self._left_pressed and (event.buttons() & Qt.MouseButton.LeftButton):
            delta = global_pt - self._press_global_pos
            if not self._is_dragging and (
                abs(delta.x()) >= self._DRAG_THRESHOLD_PX
                or abs(delta.y()) >= self._DRAG_THRESHOLD_PX
            ):
                self._is_dragging = True
                self._stop_micro_animation()
                self._particle_overlay.clear()
                self._radial_menu.close_menu()
                self._event_bus.emit_nowait(
                    EventName.DRAG_STARTED,
                    PositionPayload(x=self.pos().x(), y=self.pos().y()),
                )

            if self._is_dragging:
                clamped = self.clamp_position(global_pt - self._drag_offset)
                self._move_and_notify(clamped)
            event.accept()
            return

        self._track_petting(local_pt.x())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._left_pressed:
            was_dragging = self._is_dragging
            self._left_pressed = False
            self._is_dragging = False
            if was_dragging:
                self._event_bus.emit_nowait(
                    EventName.DRAG_ENDED,
                    PositionPayload(x=self.pos().x(), y=self.pos().y()),
                )
            elif self._suppress_next_release_click:
                self._suppress_next_release_click = False
            else:
                local_pt = event.position().toPoint()
                self._event_bus.emit_nowait(
                    EventName.PET_CLICKED,
                    PetInteractionPayload(x=local_pt.x(), y=local_pt.y(), button="left"),
                )
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._left_pressed = False
            self._is_dragging = False
            self._suppress_next_release_click = True
            local_pt = event.position().toPoint()
            self._event_bus.emit_nowait(
                EventName.PET_DOUBLE_CLICKED,
                PetInteractionPayload(x=local_pt.x(), y=local_pt.y(), button="left"),
            )
            event.accept()
            return

        super().mouseDoubleClickEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if mime is not None and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and url.toLocalFile():
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        mime = event.mimeData()
        if mime is not None and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile():
                    local_path = url.toLocalFile()
                    if local_path:
                        self._event_bus.emit_nowait(
                            EventName.FILE_DROPPED,
                            FileDroppedPayload(file_path=local_path),
                        )
                        event.acceptProposedAction()
                        return
        event.ignore()

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        self._emit_position_changed(force=False)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._stop_micro_animation()
        self._particle_overlay.clear()
        self._radial_menu.close_menu()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        if event.reason() != QContextMenuEvent.Reason.Mouse:
            self._open_context_menu(event.globalPos())
        event.accept()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.cleanup()
        super().closeEvent(event)

    def cleanup(self) -> None:
        """Stop all internal QTimers, clean up ParticleOverlay & RadialMenu, and unsubscribe."""
        if self._cleaned_up:
            return
        self._cleaned_up = True

        self._anim_timer.stop()
        self._micro_anim_timer.stop()
        self._micro_action = None
        self._micro_transform = None
        self._transformed_pixmap = None

        self._radial_menu.cleanup()
        self._radial_menu.close()
        self._particle_overlay.cleanup()
        self._particle_overlay.close()

        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()

        if self._context_menu is not None:
            menu = self._context_menu
            self._context_menu = None
            try:
                menu.close()
            except RuntimeError:
                pass


__all__ = ["PetWindow"]
