"""Style 2 Floating Orbit Bubble radial menu with Option B outer-arc submenus.

Pure PySide6 vector widget:
- Click-to-open (right-click on pet) -> click bubble to trigger -> click center/outside or Esc to close.
- Supports user-customizable main ring actions (3..8 slots) via `config.pet.radial_menu_actions`.
- Automatically clamps main ring + expanded outer submenu arc within the active screen's
  `availableGeometry()` so bubbles are never clipped at screen corners or behind the taskbar.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math
import time

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QScreen,
)
from PySide6.QtWidgets import QWidget

from ai_pet.config import ALL_RADIAL_MENU_ACTIONS, DEFAULT_RADIAL_MENU_ACTIONS, AppConfig
from ai_pet.core.event_bus import (
    CreateTodoPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    SkinChangedPayload,
    TogglePayload,
    UserMessagePayload,
    normalize_language,
)
from ai_pet.ui.style_helpers import QUICK_ACTION_PROMPTS, select_target_screen, translate_text

SUBMENU_GROUPS: dict[str, tuple[str, ...]] = {
    "clipboard_group": ("translate_clipboard", "summarize_clipboard"),
    "more_group": ("nap_or_wake", "system_stats", "toggle_skin", "toggle_dnd", "open_settings", "quit"),
}

RADIAL_ACTION_LABELS: dict[str, dict[str, str]] = {
    "zh_TW": {
        "open_chat_input": "對話",
        "screenshot_qa": "截圖問答",
        "open_todo_bubble": "待辦",
        "start_pomodoro": "番茄鐘",
        "feed_pet": "餵餅乾",
        "clipboard_group": "剪貼簿▸",
        "nap_or_wake": "小睡",
        "nap_or_wake__wake": "叫醒",
        "open_status_panel": "狀態",
        "more_group": "更多▸",
        "translate_clipboard": "翻譯",
        "summarize_clipboard": "摘要",
        "system_stats": "系統",
        "toggle_skin": "換皮膚",
        "toggle_dnd": "勿擾",
        "open_settings": "設定",
        "reset_position": "復位",
        "quit": "退出",
        # Full descriptive names for SettingsDialog customizer
        "desc_open_chat_input": "開啟對話氣泡",
        "desc_screenshot_qa": "螢幕框選截圖問答",
        "desc_open_todo_bubble": "開啟浮動待辦與提醒對話框",
        "desc_start_pomodoro": "開始專注番茄鐘",
        "desc_feed_pet": "餵小餅乾",
        "desc_clipboard_group": "剪貼簿子選單（翻譯／摘要）",
        "desc_nap_or_wake": "小睡／叫醒（自動依狀態切換）",
        "desc_open_status_panel": "開啟伴侶狀態面板",
        "desc_more_group": "更多子選單（小睡／系統／皮膚／勿擾／設定／退出）",
        "desc_translate_clipboard": "翻譯剪貼簿",
        "desc_summarize_clipboard": "摘要剪貼簿",
        "desc_system_stats": "查詢系統狀態",
        "desc_toggle_skin": "一鍵切換皮膚（繪本風 ↔ 3D 植絨）",
        "desc_toggle_dnd": "切換勿擾模式",
        "desc_open_settings": "開啟偏好設定視窗",
        "desc_reset_position": "復位至螢幕中央",
        "desc_quit": "安全退出",
        # Prompts (shared via QUICK_ACTION_PROMPTS)
        **QUICK_ACTION_PROMPTS["zh_TW"],
    },
    "en": {
        "open_chat_input": "Chat",
        "screenshot_qa": "Snip Q&A",
        "open_todo_bubble": "Todos",
        "start_pomodoro": "Pomodoro",
        "feed_pet": "Feed",
        "clipboard_group": "Clip ▸",
        "nap_or_wake": "Nap",
        "nap_or_wake__wake": "Wake",
        "open_status_panel": "Status",
        "more_group": "More ▸",
        "translate_clipboard": "Translate",
        "summarize_clipboard": "Summary",
        "system_stats": "System",
        "toggle_skin": "Skin",
        "toggle_dnd": "DND",
        "open_settings": "Settings",
        "reset_position": "Center",
        "quit": "Quit",
        # Full descriptive names for SettingsDialog customizer
        "desc_open_chat_input": "Open Chat Bubble",
        "desc_screenshot_qa": "Screen Region Snip Q&A",
        "desc_open_todo_bubble": "Open Floating Todo & Reminder Dialog",
        "desc_start_pomodoro": "Start Focus Pomodoro",
        "desc_feed_pet": "Feed Cookie",
        "desc_clipboard_group": "Clipboard Submenu (Translate / Summarize)",
        "desc_nap_or_wake": "Nap / Wake Up (auto-adapts)",
        "desc_open_status_panel": "Open Companion Status Panel",
        "desc_more_group": "More Submenu (Nap / System / Skin / DND / Settings / Quit)",
        "desc_translate_clipboard": "Translate Clipboard",
        "desc_summarize_clipboard": "Summarize Clipboard",
        "desc_system_stats": "Check System Status",
        "desc_toggle_skin": "Switch Skin (Storybook ↔ 3D Flocked)",
        "desc_toggle_dnd": "Toggle Do Not Disturb",
        "desc_open_settings": "Open Preferences",
        "desc_reset_position": "Reset to Screen Center",
        "desc_quit": "Quit Safely",
        # Prompts (shared via QUICK_ACTION_PROMPTS)
        **QUICK_ACTION_PROMPTS["en"],
    },
}


def _ease_out_back(t: float) -> float:
    p = max(0.0, min(1.0, t))
    c1 = 1.35
    c3 = c1 + 1.0
    return 1.0 + c3 * ((p - 1.0) ** 3) + c1 * ((p - 1.0) ** 2)


def _ease_out_cubic(t: float) -> float:
    p = max(0.0, min(1.0, t))
    return 1.0 - ((1.0 - p) ** 3)


@dataclass(slots=True)
class BubbleNode:
    """Geometry and metadata for a single circular bubble in the radial menu."""

    key: str
    label: str
    center: QPointF
    radius: float
    angle_deg: float
    is_group: bool = False
    is_sub: bool = False


def _draw_action_icon(
    painter: QPainter,
    key: str,
    cx: float,
    cy: float,
    color: QColor,
    *,
    is_sleeping: bool = False,
) -> None:
    """Draw a crisp antialiased vector icon centered at `(cx, cy)` (~18x18 px)."""
    painter.save()
    painter.translate(cx, cy)

    pen = QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if key == "open_chat_input":
        # Speech bubble + 3 dots
        painter.drawRoundedRect(QRectF(-8.5, -7.0, 17.0, 11.5), 4.0, 4.0)
        tail = QPainterPath()
        tail.moveTo(-3.5, 4.5)
        tail.lineTo(-6.0, 8.0)
        tail.lineTo(0.5, 4.5)
        painter.drawPath(tail)
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        for dx in (-4.0, 0.0, 4.0):
            painter.drawEllipse(QPointF(dx, -1.2), 1.3, 1.3)

    elif key == "screenshot_qa":
        # Snipping viewfinder corners + scissor blades
        for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            painter.drawLine(QPointF(sx * 8.0, sy * 3.5), QPointF(sx * 8.0, sy * 7.5))
            painter.drawLine(QPointF(sx * 4.0, sy * 7.5), QPointF(sx * 8.0, sy * 7.5))
        painter.drawLine(QPointF(-3.5, -3.5), QPointF(3.5, 3.5))
        painter.drawLine(QPointF(3.5, -3.5), QPointF(-3.5, 3.5))

    elif key == "open_todo_bubble":
        # Rounded checkbox with crisp checkmark
        painter.drawRoundedRect(QRectF(-7.2, -7.2, 14.4, 14.4), 3.0, 3.0)
        chk = QPainterPath()
        chk.moveTo(-3.8, 0.2)
        chk.lineTo(-1.0, 3.2)
        chk.lineTo(4.2, -3.0)
        painter.drawPath(chk)

    elif key == "start_pomodoro":
        # Tomato timer clock
        painter.drawEllipse(QPointF(0.0, 1.0), 7.2, 6.8)
        painter.drawLine(QPointF(0.0, -5.8), QPointF(0.0, -8.5))
        painter.drawLine(QPointF(-2.5, -7.2), QPointF(2.5, -7.2))
        painter.drawLine(QPointF(0.0, 1.0), QPointF(0.0, -2.5))
        painter.drawLine(QPointF(0.0, 1.0), QPointF(3.2, 2.5))

    elif key == "feed_pet":
        # Cute bone biscuit
        painter.drawRoundedRect(QRectF(-6.0, -3.0, 12.0, 6.0), 2.5, 2.5)
        for sx in (-6.5, 6.5):
            for sy in (-2.5, 2.5):
                painter.drawEllipse(QPointF(sx, sy), 2.4, 2.4)

    elif key in ("clipboard_group", "summarize_clipboard"):
        # Clipboard board + lines
        painter.drawRoundedRect(QRectF(-6.5, -6.5, 13.0, 14.5), 2.2, 2.2)
        painter.drawRoundedRect(QRectF(-3.2, -8.5, 6.4, 3.2), 1.2, 1.2)
        painter.drawLine(QPointF(-3.2, -1.0), QPointF(3.2, -1.0))
        painter.drawLine(QPointF(-3.2, 2.5), QPointF(3.2, 2.5))
        if key == "summarize_clipboard":
            painter.drawLine(QPointF(-3.2, 5.5), QPointF(1.2, 5.5))

    elif key == "translate_clipboard":
        # Globe icon
        painter.drawEllipse(QPointF(0.0, 0.0), 7.5, 7.5)
        painter.drawEllipse(QPointF(0.0, 0.0), 3.6, 7.5)
        painter.drawLine(QPointF(-7.2, 0.0), QPointF(7.2, 0.0))

    elif key == "nap_or_wake":
        if is_sleeping:
            # Sun (Wake up)
            painter.drawEllipse(QPointF(0.0, 0.0), 4.0, 4.0)
            for idx in range(8):
                rad = idx * math.pi / 4.0
                painter.drawLine(
                    QPointF(math.cos(rad) * 6.0, math.sin(rad) * 6.0),
                    QPointF(math.cos(rad) * 8.4, math.sin(rad) * 8.4),
                )
        else:
            # Crescent moon (Nap)
            path = QPainterPath()
            path.moveTo(2.5, -7.2)
            path.cubicTo(-5.5, -6.5, -7.5, 2.0, -1.5, 6.8)
            path.cubicTo(3.5, 8.5, 7.5, 5.0, 7.2, 2.5)
            path.cubicTo(3.5, 4.5, -0.5, 2.0, 0.2, -2.5)
            path.cubicTo(0.6, -5.0, 1.6, -6.2, 2.5, -7.2)
            painter.drawPath(path)

    elif key == "open_status_panel":
        # Rising bar chart
        painter.drawRoundedRect(QRectF(-7.2, 1.0, 3.6, 6.2), 1.0, 1.0)
        painter.drawRoundedRect(QRectF(-1.8, -3.0, 3.6, 10.2), 1.0, 1.0)
        painter.drawRoundedRect(QRectF(3.6, -6.8, 3.6, 14.0), 1.0, 1.0)

    elif key == "more_group":
        # Three crisp horizontal dots
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        for dx in (-5.5, 0.0, 5.5):
            painter.drawEllipse(QPointF(dx, 0.0), 2.1, 2.1)

    elif key == "system_stats":
        # Monitor + heartbeat line
        painter.drawRoundedRect(QRectF(-8.0, -6.5, 16.0, 11.0), 2.0, 2.0)
        painter.drawLine(QPointF(-3.5, 7.5), QPointF(3.5, 7.5))
        painter.drawLine(QPointF(0.0, 4.5), QPointF(0.0, 7.5))
        pulse = QPainterPath()
        pulse.moveTo(-5.5, -1.0)
        pulse.lineTo(-2.5, -1.0)
        pulse.lineTo(-1.0, -4.0)
        pulse.lineTo(1.2, 2.0)
        pulse.lineTo(2.8, -1.0)
        pulse.lineTo(5.5, -1.0)
        painter.drawPath(pulse)

    elif key == "toggle_skin":
        # Four-point sparkle star (skin switch)
        star = QPainterPath()
        star.moveTo(0.0, -8.2)
        star.quadTo(1.4, -1.4, 8.2, 0.0)
        star.quadTo(1.4, 1.4, 0.0, 8.2)
        star.quadTo(-1.4, 1.4, -8.2, 0.0)
        star.quadTo(-1.4, -1.4, 0.0, -8.2)
        painter.drawPath(star)

    elif key == "toggle_dnd":
        # Bell with diagonal slash
        painter.drawArc(QRectF(-5.5, -7.0, 11.0, 12.0), 0, 180 * 16)
        painter.drawLine(QPointF(-5.5, -1.0), QPointF(-6.8, 4.2))
        painter.drawLine(QPointF(5.5, -1.0), QPointF(6.8, 4.2))
        painter.drawLine(QPointF(-7.2, 4.2), QPointF(7.2, 4.2))
        painter.drawLine(QPointF(-7.0, -7.0), QPointF(7.0, 7.0))

    elif key == "open_settings":
        # Gear circle + 6 ticks
        painter.drawEllipse(QPointF(0.0, 0.0), 4.0, 4.0)
        for idx in range(6):
            rad = idx * math.pi / 3.0
            painter.drawLine(
                QPointF(math.cos(rad) * 5.2, math.sin(rad) * 5.2),
                QPointF(math.cos(rad) * 8.0, math.sin(rad) * 8.0),
            )

    elif key == "reset_position":
        # Target crosshair
        painter.drawEllipse(QPointF(0.0, 0.0), 5.8, 5.8)
        painter.drawLine(QPointF(-8.2, 0.0), QPointF(-3.8, 0.0))
        painter.drawLine(QPointF(3.8, 0.0), QPointF(8.2, 0.0))
        painter.drawLine(QPointF(0.0, -8.2), QPointF(0.0, -3.8))
        painter.drawLine(QPointF(0.0, 3.8), QPointF(0.0, 8.2))

    elif key == "quit":
        # Power symbol
        painter.drawArc(QRectF(-6.5, -5.8, 13.0, 13.0), 130 * 16, 280 * 16)
        painter.drawLine(QPointF(0.0, -8.2), QPointF(0.0, -1.0))

    painter.restore()


class RadialMenu(QWidget):
    """Floating Orbit Bubble radial menu (Style 2) with outer-arc submenus (Option B)."""

    _CANVAS_SIZE: int = 456
    _MAIN_RADIUS: float = 112.0
    _MAIN_BUBBLE_R: float = 29.0
    _SUB_RADIUS: float = 174.0
    _SUB_BUBBLE_R: float = 26.0
    _EDGE_MARGIN: int = 10
    _OPEN_ANIM_DURATION_S: float = 0.18
    _SUB_ANIM_DURATION_S: float = 0.16

    def __init__(
        self,
        event_bus: EventBus,
        config: AppConfig,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._event_bus = event_bus
        self._config = config
        self._cleaned_up = False
        self._language: str = normalize_language(getattr(config.pet, "language", "zh_TW"))
        self._actions: list[str] = self._normalize_actions(
            getattr(config.pet, "radial_menu_actions", DEFAULT_RADIAL_MENU_ACTIONS)
        )

        self._current_fsm_state: str = "idle"
        self._current_skin: str = str(getattr(config.pet, "skin", "storybook"))
        self._pomodoro_active: bool = False
        self._last_closed_at: float = float("-inf")
        self._anchor_pet_rect: QRect | None = None

        self._main_nodes: list[BubbleNode] = []
        self._sub_nodes: list[BubbleNode] = []
        self._active_group: str | None = None
        self._hovered_key: str | None = None

        # Lightweight non-blocking animation state (zero idle CPU)
        self._open_progress: float = 1.0
        self._sub_progress: float = 1.0
        self._open_anim_start: float = 0.0
        self._sub_anim_start: float = 0.0
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._on_anim_tick)

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if config.pet.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(self._CANVAS_SIZE, self._CANVAS_SIZE)

    # ------------------------------------------------------------------
    # Inspection properties
    # ------------------------------------------------------------------

    @property
    def language(self) -> str:
        return self._language

    @property
    def actions(self) -> tuple[str, ...]:
        return tuple(self._actions)

    @property
    def active_group(self) -> str | None:
        return self._active_group

    @property
    def main_bubbles(self) -> tuple[BubbleNode, ...]:
        return tuple(self._main_nodes)

    @property
    def sub_bubbles(self) -> tuple[BubbleNode, ...]:
        return tuple(self._sub_nodes)

    @property
    def hovered_key(self) -> str | None:
        return self._hovered_key

    # ------------------------------------------------------------------
    # Configuration & i18n
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_actions(raw_actions: Sequence[str] | None) -> list[str]:
        valid_set = frozenset(ALL_RADIAL_MENU_ACTIONS)
        cleaned: list[str] = []
        if raw_actions:
            for item in raw_actions:
                key = str(item).strip()
                if key in valid_set and key not in cleaned:
                    cleaned.append(key)
        if len(cleaned) < 3:
            return list(DEFAULT_RADIAL_MENU_ACTIONS)
        return cleaned[:8]

    def set_actions(self, actions: Sequence[str]) -> None:
        self._actions = self._normalize_actions(actions)
        if self._active_group is not None and self._active_group not in self._actions:
            self._active_group = None
            self._sub_nodes.clear()
        if self.isVisible():
            self._rebuild_layout()
            self._position_safely()
            self.update()

    def set_language(self, language: str) -> str:
        self._language = normalize_language(language)
        if self.isVisible():
            self._rebuild_layout()
            self.update()
        return self._language

    def update_config(self, config: AppConfig) -> None:
        self._config = config
        self._current_skin = str(getattr(config.pet, "skin", self._current_skin))
        self.set_actions(getattr(config.pet, "radial_menu_actions", DEFAULT_RADIAL_MENU_ACTIONS))

    def set_skin(self, skin: str) -> None:
        self._current_skin = "flocked_3d" if str(skin).strip().lower() == "flocked_3d" else "storybook"

    def _label_for(self, key: str) -> str:
        lookup = "nap_or_wake__wake" if (key == "nap_or_wake" and self._current_fsm_state == "sleeping") else key
        return translate_text(RADIAL_ACTION_LABELS, self._language, lookup)

    def _prompt(self, key: str) -> str:
        return translate_text(RADIAL_ACTION_LABELS, self._language, key)

    # ------------------------------------------------------------------
    # Lifecycle & Layout
    # ------------------------------------------------------------------

    def open_around(
        self,
        pet_rect: QRect,
        *,
        current_state: str = "idle",
        current_skin: str | None = None,
        pomodoro_active: bool = False,
    ) -> None:
        """Open the floating orbit bubble ring around `pet_rect` with corner anti-clipping."""
        if self._cleaned_up:
            return
        self._anchor_pet_rect = QRect(pet_rect)
        self._current_fsm_state = str(current_state or "idle").strip().lower()
        self._pomodoro_active = bool(pomodoro_active) or (self._current_fsm_state == "studying")
        if current_skin is not None:
            self.set_skin(current_skin)
        self._active_group = None
        self._hovered_key = None

        self._rebuild_layout()
        self._position_safely()

        self._open_progress = 0.0
        self._sub_progress = 1.0
        self._open_anim_start = time.monotonic()
        if not self._anim_timer.isActive():
            self._anim_timer.start()

        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.PopupFocusReason)
        self.update()

    def is_action_disabled(self, key: str) -> bool:
        """Return True if `key` is temporarily locked (e.g., feeding during Pomodoro focus)."""
        return self._pomodoro_active and key == "feed_pet"

    def was_recently_closed(self, window_s: float = 0.25) -> bool:
        """Return True if the menu was dismissed within the last `window_s` seconds."""
        return (time.monotonic() - self._last_closed_at) <= max(0.0, float(window_s))

    def close_menu(self) -> None:
        """Close the radial menu and clear any active submenu state."""
        was_visible = self.isVisible()
        self._anim_timer.stop()
        self._active_group = None
        self._sub_nodes.clear()
        self._hovered_key = None
        if was_visible:
            self._last_closed_at = time.monotonic()
        self.hide()
        if was_visible and not self._cleaned_up:
            self._event_bus.publish_sync(EventName.RADIAL_MENU_CLOSED, None)

    def _select_target_screen(self, point: QPoint) -> QScreen | None:
        return select_target_screen(point)

    def _rebuild_layout(self) -> None:
        center_xy = self._CANVAS_SIZE * 0.5
        self._main_nodes.clear()
        self._sub_nodes.clear()

        count = max(1, len(self._actions))
        step_deg = 360.0 / count
        active_parent_node: BubbleNode | None = None

        for idx, key in enumerate(self._actions):
            angle_deg = -90.0 + idx * step_deg
            rad = math.radians(angle_deg)
            bx = center_xy + math.cos(rad) * self._MAIN_RADIUS
            by = center_xy + math.sin(rad) * self._MAIN_RADIUS
            node = BubbleNode(
                key=key,
                label=self._label_for(key),
                center=QPointF(bx, by),
                radius=self._MAIN_BUBBLE_R,
                angle_deg=angle_deg,
                is_group=(key in SUBMENU_GROUPS),
                is_sub=False,
            )
            self._main_nodes.append(node)
            if self._active_group == key:
                active_parent_node = node

        if active_parent_node is not None and self._active_group in SUBMENU_GROUPS:
            children = SUBMENU_GROUPS[self._active_group]
            child_count = len(children)
            # Clean non-overlapping angular spread along the outer radius
            spread_deg = 26.0 if child_count <= 2 else (22.0 if child_count <= 5 else 21.0)
            start_deg = active_parent_node.angle_deg - ((child_count - 1) * spread_deg) * 0.5
            for c_idx, child_key in enumerate(children):
                c_deg = start_deg + c_idx * spread_deg
                c_rad = math.radians(c_deg)
                sx = center_xy + math.cos(c_rad) * self._SUB_RADIUS
                sy = center_xy + math.sin(c_rad) * self._SUB_RADIUS
                self._sub_nodes.append(
                    BubbleNode(
                        key=child_key,
                        label=self._label_for(child_key),
                        center=QPointF(sx, sy),
                        radius=self._SUB_BUBBLE_R,
                        angle_deg=c_deg,
                        is_group=False,
                        is_sub=True,
                    )
                )

    def _active_local_bounds(self) -> QRect:
        """Return tight bounding box (in widget-local coords) covering all visible bubbles."""
        nodes = [*self._main_nodes, *self._sub_nodes]
        if not nodes:
            return QRect(0, 0, self._CANVAS_SIZE, self._CANVAS_SIZE)
        pad = 8.0
        min_x = min(n.center.x() - n.radius - pad for n in nodes)
        max_x = max(n.center.x() + n.radius + pad for n in nodes)
        min_y = min(n.center.y() - n.radius - pad for n in nodes)
        max_y = max(n.center.y() + n.radius + pad for n in nodes)
        return QRect(
            math.floor(min_x),
            math.floor(min_y),
            math.ceil(max_x - min_x),
            math.ceil(max_y - min_y),
        )

    def _position_safely(self) -> None:
        """Center on pet and auto-shift inward so ALL visible bubbles stay inside availableGeometry."""
        if self._anchor_pet_rect is None:
            return
        pet_center = self._anchor_pet_rect.center()
        target_x = pet_center.x() - self._CANVAS_SIZE // 2
        target_y = pet_center.y() - self._CANVAS_SIZE // 2

        screen = self._select_target_screen(pet_center)
        if screen is not None:
            avail = screen.availableGeometry()
            local_bounds = self._active_local_bounds()

            min_win_x = avail.left() + self._EDGE_MARGIN - local_bounds.left()
            max_win_x = avail.right() - self._EDGE_MARGIN - local_bounds.right()
            min_win_y = avail.top() + self._EDGE_MARGIN - local_bounds.top()
            max_win_y = avail.bottom() - self._EDGE_MARGIN - local_bounds.bottom()

            if min_win_x <= max_win_x:
                target_x = max(min_win_x, min(target_x, max_win_x))
            else:
                target_x = avail.center().x() - self._CANVAS_SIZE // 2

            if min_win_y <= max_win_y:
                target_y = max(min_win_y, min(target_y, max_win_y))
            else:
                target_y = avail.center().y() - self._CANVAS_SIZE // 2

        self.move(int(target_x), int(target_y))

    def visible_screen_rect(self) -> QRect:
        """Global screen bounding rect of all currently visible bubbles (for tests/inspection)."""
        local = self._active_local_bounds()
        return QRect(self.pos() + local.topLeft(), local.size())

    # ------------------------------------------------------------------
    # Interaction & Action Dispatch
    # ------------------------------------------------------------------

    def _hit_test(self, pos: QPointF) -> BubbleNode | None:
        # Check outer sub-bubbles first, then main ring bubbles
        for node in (*self._sub_nodes, *self._main_nodes):
            dx = pos.x() - node.center.x()
            dy = pos.y() - node.center.y()
            hit_r = node.radius + 3.0
            if (dx * dx + dy * dy) <= (hit_r * hit_r):
                return node
        return None

    def toggle_group(self, group_key: str) -> bool:
        """Expand or collapse an Option B outer-arc submenu group."""
        if group_key not in SUBMENU_GROUPS:
            return False
        if self._active_group == group_key:
            self._active_group = None
            self._sub_nodes.clear()
            self._rebuild_layout()
            self._position_safely()
            self.update()
            return False

        self._active_group = group_key
        self._rebuild_layout()
        self._position_safely()
        self._sub_progress = 0.0
        self._sub_anim_start = time.monotonic()
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()
        return True

    def trigger_action_key(self, key: str) -> bool:
        """Dispatch the EventBus action for `key` (or toggle submenu if `key` is a group)."""
        if self._cleaned_up:
            return False
        if self.is_action_disabled(key):
            return False
        if key in SUBMENU_GROUPS:
            self.toggle_group(key)
            return True

        valid_actions = frozenset(
            {
                "open_chat_input",
                "screenshot_qa",
                "open_todo_bubble",
                "start_pomodoro",
                "feed_pet",
                "nap_or_wake",
                "open_status_panel",
                "translate_clipboard",
                "summarize_clipboard",
                "system_stats",
                "toggle_skin",
                "toggle_dnd",
                "open_settings",
                "reset_position",
                "quit",
            }
        )
        if key not in valid_actions:
            return False

        # Close radial menu FIRST so RADIAL_MENU_CLOSED reaches ChatBubble/TodoBubble
        # before the dispatched action opens any dialog or triggers an AI reply.
        self.close_menu()

        default_pomo = max(1, int(getattr(self._config.assistant, "default_pomodoro_minutes", 25)))
        if key == "open_chat_input":
            self._event_bus.emit_nowait(EventName.OPEN_CHAT_INPUT, None)
        elif key == "screenshot_qa":
            self._event_bus.emit_nowait(EventName.REQUEST_SCREENSHOT, None)
        elif key == "open_todo_bubble":
            self._event_bus.emit_nowait(EventName.OPEN_TODO_BUBBLE, None)
        elif key == "start_pomodoro":
            self._event_bus.emit_nowait(
                EventName.CREATE_TODO,
                CreateTodoPayload(
                    title=self._prompt("pomodoro_title"),
                    kind="pomodoro",
                    due_minutes=default_pomo,
                ),
            )
        elif key == "feed_pet":
            self._event_bus.emit_nowait(EventName.FEED_PET, FeedPetPayload(snack="cookie"))
        elif key == "nap_or_wake":
            if self._current_fsm_state == "sleeping":
                self._event_bus.emit_nowait(EventName.WAKE_REQUESTED, None)
            else:
                self._event_bus.emit_nowait(EventName.NAP_REQUESTED, None)
        elif key == "open_status_panel":
            self._event_bus.emit_nowait(EventName.OPEN_STATUS_PANEL, None)
        elif key == "translate_clipboard":
            self._event_bus.emit_nowait(
                EventName.USER_MESSAGE,
                UserMessagePayload(
                    text=self._prompt("prompt_translate"),
                    quick_action="translate_clipboard",
                ),
            )
        elif key == "summarize_clipboard":
            self._event_bus.emit_nowait(
                EventName.USER_MESSAGE,
                UserMessagePayload(
                    text=self._prompt("prompt_summarize"),
                    quick_action="summarize_clipboard",
                ),
            )
        elif key == "system_stats":
            self._event_bus.emit_nowait(
                EventName.USER_MESSAGE,
                UserMessagePayload(
                    text=self._prompt("prompt_system_stats"),
                    quick_action="system_stats",
                ),
            )
        elif key == "toggle_skin":
            next_skin = "flocked_3d" if self._current_skin == "storybook" else "storybook"
            self._current_skin = next_skin
            self._event_bus.emit_nowait(EventName.SET_SKIN, SkinChangedPayload(skin=next_skin))
        elif key == "toggle_dnd":
            self._event_bus.emit_nowait(EventName.TOGGLE_DND, TogglePayload(enabled=None))
        elif key == "open_settings":
            self._event_bus.emit_nowait(EventName.OPEN_SETTINGS, None)
        elif key == "reset_position":
            self._event_bus.emit_nowait(EventName.RESET_POSITION, None)
        elif key == "quit":
            self._event_bus.emit_nowait(EventName.APP_QUIT_REQUESTED, None)
        return True

    # ------------------------------------------------------------------
    # Animation tick & Painting
    # ------------------------------------------------------------------

    def _on_anim_tick(self) -> None:
        now = time.monotonic()
        still_running = False

        if self._open_progress < 1.0:
            elapsed = now - self._open_anim_start
            self._open_progress = min(1.0, elapsed / self._OPEN_ANIM_DURATION_S)
            if self._open_progress < 1.0:
                still_running = True

        if self._sub_progress < 1.0:
            elapsed = now - self._sub_anim_start
            self._sub_progress = min(1.0, elapsed / self._SUB_ANIM_DURATION_S)
            if self._sub_progress < 1.0:
                still_running = True

        if not still_running:
            self._anim_timer.stop()
        self.update()

    def _draw_bubble(
        self,
        painter: QPainter,
        node: BubbleNode,
        *,
        draw_center: QPointF,
        scale: float,
        opacity: float,
        is_highlighted: bool,
    ) -> None:
        painter.save()
        painter.setOpacity(max(0.0, min(1.0, opacity)))

        r = node.radius * scale
        rect = QRectF(draw_center.x() - r, draw_center.y() - r, r * 2.0, r * 2.0)

        # Ambient shadow / hover glow
        painter.setPen(Qt.PenStyle.NoPen)
        if is_highlighted:
            painter.setBrush(QColor(95, 168, 211, 78))
            painter.drawEllipse(rect.adjusted(-4.0, -4.0, 4.0, 4.0))
        else:
            painter.setBrush(QColor(95, 72, 54, 34))
            painter.drawEllipse(rect.translated(0.0, 2.5).adjusted(-1.0, -1.0, 1.0, 1.0))

        # Bubble body fill & border
        if is_highlighted:
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            grad.setColorAt(0.0, QColor("#5FA8D3"))
            grad.setColorAt(1.0, QColor("#7EC2E8"))
            painter.setBrush(grad)
            painter.setPen(QPen(QColor("#4A94C2"), 1.6))
            fg_color = QColor("#FFFFFF")
        elif node.is_sub:
            painter.setBrush(QColor(238, 247, 253, 248))
            painter.setPen(QPen(QColor("#9ACBE8"), 1.5))
            fg_color = QColor("#2B526E")
        else:
            painter.setBrush(QColor(255, 253, 249, 246))
            painter.setPen(QPen(QColor("#D8C7B8"), 1.5))
            fg_color = QColor("#4A372B")

        painter.drawEllipse(rect)

        # Crisp vector icon in upper half
        icon_y = draw_center.y() - (6.0 * scale)
        _draw_action_icon(
            painter,
            node.key,
            draw_center.x(),
            icon_y,
            fg_color,
            is_sleeping=(self._current_fsm_state == "sleeping"),
        )

        # Compact centered label below icon
        painter.setPen(fg_color)
        font_pt = 7.5 if node.is_sub else 8.0
        font = QFont("Microsoft JhengHei UI", 8, QFont.Weight.DemiBold)
        font.setPointSizeF(font_pt)
        painter.setFont(font)
        label_rect = QRectF(
            draw_center.x() - r + 2.0,
            draw_center.y() + (4.0 * scale),
            (r * 2.0) - 4.0,
            16.0,
        )
        painter.drawText(label_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, node.label)

        painter.restore()

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        origin = QPointF(self._CANVAS_SIZE * 0.5, self._CANVAS_SIZE * 0.5)
        open_eased = _ease_out_back(self._open_progress)
        sub_eased = _ease_out_cubic(self._sub_progress)

        # Draw main ring bubbles
        for node in self._main_nodes:
            disabled = self.is_action_disabled(node.key)
            is_active_parent = (self._active_group == node.key) and not disabled
            is_hovered = (self._hovered_key == node.key) and not disabled
            highlighted = is_active_parent or is_hovered
            dimmed = disabled or ((self._active_group is not None) and (not highlighted))

            dx = node.center.x() - origin.x()
            dy = node.center.y() - origin.y()
            draw_pt = QPointF(origin.x() + dx * open_eased, origin.y() + dy * open_eased)
            scale = (1.10 if highlighted else 1.0) * (0.72 + 0.28 * min(1.0, self._open_progress))
            base_opacity = 0.40 if disabled else (0.55 if dimmed else 1.0)
            opacity = base_opacity * min(1.0, self._open_progress * 1.4)

            self._draw_bubble(
                painter,
                node,
                draw_center=draw_pt,
                scale=scale,
                opacity=opacity,
                is_highlighted=highlighted,
            )

        # Draw active outer-arc submenu bubbles (Option B)
        if self._sub_nodes and self._active_group is not None:
            parent_node = next((n for n in self._main_nodes if n.key == self._active_group), None)
            sub_origin = parent_node.center if parent_node is not None else origin
            for node in self._sub_nodes:
                disabled = self.is_action_disabled(node.key)
                is_hovered = (self._hovered_key == node.key) and not disabled
                dx = node.center.x() - sub_origin.x()
                dy = node.center.y() - sub_origin.y()
                draw_pt = QPointF(sub_origin.x() + dx * sub_eased, sub_origin.y() + dy * sub_eased)
                scale = (1.10 if is_hovered else 1.0) * (0.75 + 0.25 * sub_eased)
                self._draw_bubble(
                    painter,
                    node,
                    draw_center=draw_pt,
                    scale=scale,
                    opacity=(0.40 if disabled else 1.0) * sub_eased,
                    is_highlighted=is_hovered,
                )

        painter.end()

    # ------------------------------------------------------------------
    # Qt Event Overrides
    # ------------------------------------------------------------------

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        hit = self._hit_test(event.position())
        new_hover = hit.key if (hit is not None and not self.is_action_disabled(hit.key)) else None
        if new_hover != self._hovered_key:
            self._hovered_key = new_hover
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if new_hover is not None
                else Qt.CursorShape.ArrowCursor
            )
            self.update()
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.close_menu()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._hit_test(event.position())
            if hit is None:
                self.close_menu()
            else:
                self.trigger_action_key(hit.key)
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            if self._active_group is not None:
                self._active_group = None
                self._sub_nodes.clear()
                self._rebuild_layout()
                self._position_safely()
                self.update()
            else:
                self.close_menu()
            event.accept()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
            if self.isVisible():
                self.close_menu()
        super().changeEvent(event)

    def cleanup(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self.close_menu()


__all__ = [
    "BubbleNode",
    "RADIAL_ACTION_LABELS",
    "RadialMenu",
    "SUBMENU_GROUPS",
]
