"""System tray integration for Desktop AI Pet (Marshmallow Pomeranian)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRectF, QSignalBlocker, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ai_pet.config import AppConfig
from ai_pet.core.event_bus import (
    DndChangedPayload,
    EventBus,
    EventName,
    LanguageChangedPayload,
    MuteChangedPayload,
    TogglePayload,
)

_TRAY_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "tooltip": "{name} — 桌面 AI 小夥伴",
        "toggle_visibility": "顯示 / 隱藏寵物",
        "reset_position": "復位至螢幕中央",
        "toggle_dnd": "勿擾模式",
        "toggle_mute": "靜音模式",
        "open_status_panel": "伴侶狀態面板",
        "open_settings": "設定",
        "quit": "安全退出",
    },
    "en": {
        "tooltip": "{name} — Desktop AI Companion",
        "toggle_visibility": "Show / Hide Pet",
        "reset_position": "Reset to Screen Center",
        "toggle_dnd": "Do Not Disturb",
        "toggle_mute": "Mute Sounds",
        "open_status_panel": "Companion Status Panel",
        "open_settings": "Settings",
        "quit": "Quit Safely",
    },
}


def _normalize_language(lang: str | None) -> str:
    return "en" if str(lang or "").strip().lower().startswith("en") else "zh_TW"


def _create_default_tray_icon() -> QIcon:
    """Create a crisp programmatic fluffy white Pomeranian QIcon with a pastel-blue bow."""
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    outline = QPen(QColor("#6E5544"), 1.5)
    outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    outline.setCapStyle(Qt.PenCapStyle.RoundCap)

    fur_white = QColor("#FFFDF8")
    fur_cream = QColor("#FFF4E6")
    ear_pink = QColor("#F6C8C8")
    blush_pink = QColor("#F49CA4")
    bow_blue = QColor("#A9D6EE")
    bow_shade = QColor("#7FBCE0")
    cocoa_dark = QColor("#4A3428")

    # Small rounded Pomeranian ears
    painter.setPen(outline)
    painter.setBrush(fur_white)
    painter.drawEllipse(QRectF(4.5, 4.5, 8.0, 9.0))
    painter.drawEllipse(QRectF(19.5, 4.5, 8.0, 9.0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ear_pink)
    painter.drawEllipse(QRectF(6.5, 6.5, 4.0, 5.0))
    painter.drawEllipse(QRectF(21.5, 6.5, 4.0, 5.0))

    # Fluffy cloud-like round head & puffy cheeks
    painter.setPen(outline)
    painter.setBrush(fur_white)
    painter.drawEllipse(QRectF(3.5, 7.5, 25.0, 21.5))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(QRectF(2.5, 14.5, 8.5, 10.5))
    painter.drawEllipse(QRectF(21.0, 14.5, 8.5, 10.5))

    # Warm cream muzzle puff
    painter.setBrush(fur_cream)
    painter.drawEllipse(QRectF(9.5, 17.5, 13.0, 9.5))

    # Pastel-blue ribbon bow on top-right of head
    bow_pen = QPen(QColor("#6E5544"), 1.1)
    bow_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(bow_pen)
    painter.setBrush(bow_blue)
    bx, by = 21.5, 8.0
    left_bow = QPainterPath()
    left_bow.moveTo(bx, by)
    left_bow.cubicTo(bx - 3.5, by - 3.8, bx - 6.5, by - 0.8, bx - 4.8, by + 2.4)
    left_bow.cubicTo(bx - 3.0, by + 3.2, bx - 1.0, by + 1.4, bx, by)
    painter.drawPath(left_bow)

    right_bow = QPainterPath()
    right_bow.moveTo(bx, by)
    right_bow.cubicTo(bx + 3.5, by - 3.8, bx + 6.5, by - 0.8, bx + 4.8, by + 2.4)
    right_bow.cubicTo(bx + 3.0, by + 3.2, bx + 1.0, by + 1.4, bx, by)
    painter.drawPath(right_bow)

    painter.setBrush(bow_shade)
    painter.drawEllipse(QRectF(bx - 1.6, by - 1.4, 3.2, 2.8))

    # Pink rosy blush
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(blush_pink)
    painter.drawEllipse(QRectF(6.0, 18.5, 4.8, 3.2))
    painter.drawEllipse(QRectF(21.2, 18.5, 4.8, 3.2))

    # Glossy cocoa eyes & tiny nose
    painter.setBrush(cocoa_dark)
    painter.drawEllipse(QRectF(9.8, 14.5, 3.2, 3.4))
    painter.drawEllipse(QRectF(19.0, 14.5, 3.2, 3.4))
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawEllipse(QRectF(10.5, 15.1, 1.1, 1.1))
    painter.drawEllipse(QRectF(19.7, 15.1, 1.1, 1.1))

    painter.setBrush(cocoa_dark)
    painter.drawEllipse(QRectF(14.6, 19.0, 2.8, 2.2))

    painter.end()
    return QIcon(pixmap)


class MarshmallowTray(QObject):
    """Windows system tray icon and menu wired via EventBus."""

    def __init__(
        self,
        event_bus: EventBus,
        config: AppConfig,
        icon: QIcon | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._event_bus = event_bus
        self._config = config
        self._cleaned_up = False

        resolved_icon = (
            icon if (icon is not None and not icon.isNull()) else _create_default_tray_icon()
        )
        self._tray_icon = QSystemTrayIcon(resolved_icon, self)
        self._language: str = _normalize_language(getattr(config.pet, "language", "zh_TW"))

        self._menu = QMenu()
        self._actions_map: dict[str, QAction] = self._build_menu(self._menu)
        self._tray_icon.setContextMenu(self._menu)
        self._tray_icon.activated.connect(self._on_activated)

        self._unsubscribers: list[Callable[[], None]] = [
            self._event_bus.subscribe(EventName.DND_CHANGED, self._on_dnd_changed),
            self._event_bus.subscribe(EventName.MUTE_CHANGED, self._on_mute_changed),
            self._event_bus.subscribe(EventName.LANGUAGE_CHANGED, self._on_language_changed),
        ]
        self._apply_language()

    @property
    def language(self) -> str:
        return self._language

    def set_language(self, language: str) -> str:
        """Switch tray tooltip and all menu item labels to `zh_TW` or `en`."""
        self._language = _normalize_language(language)
        if not self._cleaned_up:
            self._apply_language()
        return self._language

    def _apply_language(self) -> None:
        strings = _TRAY_I18N.get(self._language, _TRAY_I18N["zh_TW"])
        self._tray_icon.setToolTip(strings["tooltip"].format(name=self._config.pet.name))
        for key, action in self._actions_map.items():
            label = strings.get(key)
            if label:
                action.setText(label)

    def update_config(self, config: AppConfig) -> None:
        """Apply updated pet name to the system tray tooltip."""
        self._config = config
        if not self._cleaned_up:
            self._apply_language()

    def _build_menu(self, menu: QMenu) -> dict[str, QAction]:
        actions: dict[str, QAction] = {}

        act_toggle = QAction("顯示 / 隱藏寵物", menu)
        act_toggle.triggered.connect(
            lambda _checked=False: self._event_bus.emit_nowait(
                EventName.TOGGLE_VISIBILITY,
                TogglePayload(enabled=None),
            )
        )
        menu.addAction(act_toggle)
        actions["toggle_visibility"] = act_toggle

        act_reset = QAction("復位至螢幕中央", menu)
        act_reset.triggered.connect(
            lambda _checked=False: self._event_bus.emit_nowait(EventName.RESET_POSITION, None)
        )
        menu.addAction(act_reset)
        actions["reset_position"] = act_reset

        act_dnd = QAction("勿擾模式", menu)
        act_dnd.setCheckable(True)
        act_dnd.setChecked(False)
        act_dnd.triggered.connect(
            lambda _checked=False: self._event_bus.emit_nowait(
                EventName.TOGGLE_DND,
                TogglePayload(enabled=None),
            )
        )
        menu.addAction(act_dnd)
        actions["toggle_dnd"] = act_dnd

        initial_muted = bool(getattr(getattr(self._config, "sound", None), "muted", False))
        act_mute = QAction("靜音模式", menu)
        act_mute.setCheckable(True)
        act_mute.setChecked(initial_muted)
        act_mute.triggered.connect(
            lambda _checked=False: self._event_bus.emit_nowait(
                EventName.TOGGLE_MUTE,
                TogglePayload(enabled=None),
            )
        )
        menu.addAction(act_mute)
        actions["toggle_mute"] = act_mute

        menu.addSeparator()

        act_status = QAction("伴侶狀態面板", menu)
        act_status.triggered.connect(
            lambda _checked=False: self._event_bus.emit_nowait(EventName.OPEN_STATUS_PANEL, None)
        )
        menu.addAction(act_status)
        actions["open_status_panel"] = act_status

        act_settings = QAction("設定", menu)
        act_settings.triggered.connect(
            lambda _checked=False: self._event_bus.emit_nowait(EventName.OPEN_SETTINGS, None)
        )
        menu.addAction(act_settings)
        actions["open_settings"] = act_settings

        menu.addSeparator()

        act_quit = QAction("安全退出", menu)
        act_quit.triggered.connect(
            lambda _checked=False: self._event_bus.emit_nowait(EventName.APP_QUIT_REQUESTED, None)
        )
        menu.addAction(act_quit)
        actions["quit"] = act_quit

        return actions

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._event_bus.emit_nowait(
                EventName.TOGGLE_VISIBILITY,
                TogglePayload(enabled=None),
            )

    def _on_dnd_changed(self, payload: Any) -> None:
        if isinstance(payload, DndChangedPayload):
            enabled = payload.enabled
        elif isinstance(payload, bool):
            enabled = payload
        elif hasattr(payload, "enabled"):
            enabled = bool(payload.enabled)
        else:
            return

        dnd_action = self._actions_map.get("toggle_dnd")
        if dnd_action is not None:
            blocker = QSignalBlocker(dnd_action)
            dnd_action.setChecked(bool(enabled))
            del blocker

    def _on_mute_changed(self, payload: Any) -> None:
        if isinstance(payload, MuteChangedPayload):
            muted = payload.muted
        elif isinstance(payload, bool):
            muted = payload
        elif hasattr(payload, "muted"):
            muted = bool(payload.muted)
        else:
            return

        mute_action = self._actions_map.get("toggle_mute")
        if mute_action is not None:
            blocker = QSignalBlocker(mute_action)
            mute_action.setChecked(bool(muted))
            del blocker

    def _on_language_changed(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, LanguageChangedPayload):
            raw = payload.language
        elif isinstance(payload, str):
            raw = payload
        elif hasattr(payload, "language"):
            raw = str(getattr(payload, "language", "zh_TW"))
        else:
            return
        self.set_language(raw)

    @property
    def tray_icon(self) -> QSystemTrayIcon:
        return self._tray_icon

    @property
    def actions_map(self) -> dict[str, QAction]:
        return dict(self._actions_map)

    def show(self) -> None:
        if not self._cleaned_up:
            self._tray_icon.show()

    def hide(self) -> None:
        self._tray_icon.hide()

    def cleanup(self) -> None:
        """Hide tray icon, dispose menu, and unsubscribe EventBus handlers."""
        if self._cleaned_up:
            return
        self._cleaned_up = True

        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()

        self._tray_icon.hide()
        self._tray_icon.setContextMenu(None)
        self._menu.deleteLater()


ShibaTray = MarshmallowTray
Tray = MarshmallowTray

__all__ = ["MarshmallowTray", "ShibaTray", "Tray"]
