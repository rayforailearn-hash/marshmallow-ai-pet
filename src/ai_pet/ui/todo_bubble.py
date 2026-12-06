"""Floating Marshmallow-themed Quick Todo & Reminder dialog anchored beside PetWindow."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QDateTimeEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ai_pet.config import AppConfig
from ai_pet.core.event_bus import (
    EventBus,
    EventName,
    TodoItemView,
    TodosUpdatedPayload,
    extract_language_payload,
    normalize_language,
)
from ai_pet.ui.style_helpers import (
    build_input_controls_qss,
    build_marshmallow_base_qss,
    select_target_screen,
    translate_text,
)
from ai_pet.ui.todo_reminder_widget import TodoReminderWidget

_TODO_BUBBLE_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "window_title": "{name} — 待辦與提醒",
        "title": "☑️ 待辦與提醒",
        "pending_badge": "{count} 待完成",
        "filter_all": "全部",
        "filter_pending": "僅待辦",
        "open_panel_tooltip": "開啟完整伴侶狀態面板",
        "close_tooltip": "關閉待辦對話框",
        "delete_selected": "刪除選取",
        "footer_tip": "有設時間到期會自動響鈴提醒",
    },
    "en": {
        "window_title": "{name} — Todos & Reminders",
        "title": "☑️ Todos & Reminders",
        "pending_badge": "{count} pending",
        "filter_all": "All",
        "filter_pending": "Pending",
        "open_panel_tooltip": "Open Full Companion Status Panel",
        "close_tooltip": "Close Todo Dialog",
        "delete_selected": "Delete",
        "footer_tip": "Timed reminders alert with chime & 5m snooze",
    },
}

_TODO_BUBBLE_STYLESHEET = """
QFrame#todoCard {
    background-color: #FFFDF9;
    border: 2px solid #6E5544;
    border-radius: 14px;
}
QLabel#todoHeaderTitle {
    color: #3D2E25;
    font-size: 10pt;
    font-weight: 700;
}
QLabel#pendingBadge {
    background-color: #E7F4FC;
    color: #3B5F7A;
    border: 1px solid #B7DCF2;
    border-radius: 8px;
    padding: 1px 8px;
    font-size: 8.5pt;
    font-weight: 700;
}
QLabel#reminderLabel {
    color: #8A5200;
    font-size: 8.5pt;
    font-weight: 700;
}
QLabel#footerTip {
    color: #7A6658;
    font-size: 8pt;
}
QLineEdit#todoInput, QDateTimeEdit#todoReminderDt {
    background-color: #FFFFFF;
    color: #3D2E25;
    border: 1.5px solid #C4DDF0;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 9pt;
}
QLineEdit#todoInput:focus, QDateTimeEdit#todoReminderDt:focus {
    border-color: #5FA8D3;
}
QPushButton#presetButton {
    background-color: #FFFFFF;
    color: #7A4B16;
    border-color: #E2BE80;
}
QPushButton#presetButton:hover {
    background-color: #FFEDC8;
}
QPushButton#closeButton {
    border-radius: 10px;
    min-width: 20px;
    max-width: 20px;
    min-height: 20px;
    max-height: 20px;
}
QPushButton#closeButton:hover {
    background-color: #E7F4FC;
}
QListWidget#todoList {
    background-color: #FFFFFF;
    border: 1px solid #D4E6F2;
    border-radius: 8px;
    padding: 3px;
    font-size: 9pt;
    color: #3D2E25;
}
QListWidget#todoList::item {
    padding: 4px 6px;
    border-radius: 6px;
}
QListWidget#todoList::item:hover {
    background-color: #EDF6FC;
}
QListWidget#todoList::item:selected {
    background-color: #D7ECF9;
    color: #2B485E;
}
"""


class TodoBubble(QWidget):
    """Frameless floating Quick Todo & Reminder dialog anchored near PetWindow."""

    _BUBBLE_WIDTH: int = 382
    _SHADOW_MARGIN: int = 8
    _ANCHOR_GAP: int = 8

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
        self._anchor_rect: QRect | None = None

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if config.pet.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFixedWidth(self._BUBBLE_WIDTH)
        self.setStyleSheet(
            build_marshmallow_base_qss() + _TODO_BUBBLE_STYLESHEET + build_input_controls_qss()
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(
            self._SHADOW_MARGIN,
            self._SHADOW_MARGIN,
            self._SHADOW_MARGIN,
            self._SHADOW_MARGIN,
        )
        outer.setSpacing(0)

        self._card = QFrame(self)
        self._card.setObjectName("todoCard")
        outer.addWidget(self._card)

        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(8)

        # Header row
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(6)

        self._title_label = QLabel("", self._card)
        self._title_label.setObjectName("todoHeaderTitle")
        header_row.addWidget(self._title_label)

        self._pending_badge = QLabel("", self._card)
        self._pending_badge.setObjectName("pendingBadge")
        header_row.addWidget(self._pending_badge)

        header_row.addStretch(1)

        self._filter_button = QPushButton("", self._card)
        self._filter_button.setObjectName("actionButton")
        self._filter_button.clicked.connect(self._on_filter_clicked)
        header_row.addWidget(self._filter_button)

        self._open_panel_button = QPushButton("↗", self._card)
        self._open_panel_button.setObjectName("actionButton")
        self._open_panel_button.clicked.connect(self._on_open_panel_clicked)
        header_row.addWidget(self._open_panel_button)

        self._close_button = QPushButton("×", self._card)
        self._close_button.setObjectName("closeButton")
        self._close_button.clicked.connect(self.hide)
        header_row.addWidget(self._close_button)

        card_layout.addLayout(header_row)

        # Shared Todo + collapsible 🔔 reminder widget
        self._todo_widget = TodoReminderWidget(
            event_bus,
            language=self._language,
            compact_due=True,
            double_click_completes=False,
            allow_backspace_delete=True,
            list_min_height=140,
            list_max_height=200,
            parent=self._card,
        )
        self._todo_widget.reminder_bar_toggled.connect(self._on_reminder_bar_toggled)
        self._todo_widget.selection_changed.connect(self._on_selection_changed)
        self._todo_widget.todos_refreshed.connect(self._update_header_counters)
        card_layout.addWidget(self._todo_widget)

        # Footer row
        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(0, 0, 0, 0)
        footer_row.setSpacing(6)

        self._footer_tip_label = QLabel("", self._card)
        self._footer_tip_label.setObjectName("footerTip")
        footer_row.addWidget(self._footer_tip_label, 1)

        self._delete_button = QPushButton("", self._card)
        self._delete_button.setObjectName("dangerButton")
        self._delete_button.setEnabled(False)
        self._delete_button.clicked.connect(self._on_delete_clicked)
        footer_row.addWidget(self._delete_button)

        card_layout.addLayout(footer_row)

        self._unsubscribers: list[Callable[[], None]] = [
            self._event_bus.subscribe(EventName.OPEN_TODO_BUBBLE, self._on_open_todo_bubble),
            self._event_bus.subscribe(EventName.TODOS_UPDATED, self._on_todos_updated),
            self._event_bus.subscribe(EventName.RADIAL_MENU_OPENED, self._on_hide_requested),
            self._event_bus.subscribe(EventName.OPEN_CHAT_INPUT, self._on_hide_requested),
            self._event_bus.subscribe(EventName.LANGUAGE_CHANGED, self._on_language_changed),
        ]

        self._apply_language()
        self.adjustSize()

    # ------------------------------------------------------------------
    # Properties (forwarded cleanly to TodoReminderWidget)
    # ------------------------------------------------------------------

    @property
    def language(self) -> str:
        return self._language

    @property
    def todo_input(self) -> QLineEdit:
        return self._todo_widget.todo_input

    @property
    def bell_button(self) -> QPushButton:
        return self._todo_widget.bell_button

    @property
    def reminder_bar(self) -> QFrame:
        return self._todo_widget.reminder_bar

    @property
    def reminder_dt_edit(self) -> QDateTimeEdit:
        return self._todo_widget.reminder_dt_edit

    @property
    def add_button(self) -> QPushButton:
        return self._todo_widget.add_button

    @property
    def filter_button(self) -> QPushButton:
        return self._filter_button

    @property
    def delete_button(self) -> QPushButton:
        return self._delete_button

    @property
    def todo_list(self) -> QListWidget:
        return self._todo_widget.todo_list

    @property
    def todo_items(self) -> tuple[TodoItemView, ...]:
        return self._todo_widget.todo_items

    # ------------------------------------------------------------------
    # Localization & Config
    # ------------------------------------------------------------------

    def _t(self, key: str, **kwargs: Any) -> str:
        return translate_text(_TODO_BUBBLE_I18N, self._language, key, **kwargs)

    def set_language(self, language: str) -> str:
        self._language = normalize_language(language)
        if not self._cleaned_up:
            self._todo_widget.set_language(self._language)
            self._apply_language()
        return self._language

    def update_config(self, config: AppConfig) -> None:
        self._config = config
        if not self._cleaned_up:
            self._apply_language()

    def _apply_language(self) -> None:
        self.setWindowTitle(self._t("window_title", name=self._config.pet.name))
        self._title_label.setText(self._t("title"))
        self._open_panel_button.setToolTip(self._t("open_panel_tooltip"))
        self._close_button.setToolTip(self._t("close_tooltip"))
        self._delete_button.setText(self._t("delete_selected"))
        self._footer_tip_label.setText(self._t("footer_tip"))
        self._update_header_counters()

    def _update_header_counters(self) -> None:
        self._pending_badge.setText(
            self._t("pending_badge", count=self._todo_widget.pending_count)
        )
        self._filter_button.setText(
            self._t("filter_all") if self._todo_widget.show_all else self._t("filter_pending")
        )

    # ------------------------------------------------------------------
    # Positioning & Visibility
    # ------------------------------------------------------------------

    def reposition_near(self, pet_rect: QRect) -> None:
        """Anchor beside/above `pet_rect` clamped safely inside screen availableGeometry."""
        if self._cleaned_up:
            return
        self._anchor_rect = QRect(pet_rect)
        self.adjustSize()
        size = self.size()
        screen = select_target_screen(pet_rect.center())
        if screen is None:
            return
        avail = screen.availableGeometry()

        if pet_rect.left() - self._ANCHOR_GAP - size.width() >= avail.left():
            x = pet_rect.left() - self._ANCHOR_GAP - size.width()
            y = pet_rect.center().y() - size.height() // 2
        elif pet_rect.right() + self._ANCHOR_GAP + size.width() <= avail.right():
            x = pet_rect.right() + self._ANCHOR_GAP
            y = pet_rect.center().y() - size.height() // 2
        else:
            x = pet_rect.center().x() - size.width() // 2
            y = pet_rect.top() - size.height() - self._ANCHOR_GAP

        min_x = avail.left()
        max_x = max(min_x, avail.right() - size.width())
        min_y = avail.top()
        max_y = max(min_y, avail.bottom() - size.height())
        self.move(max(min_x, min(x, max_x)), max(min_y, min(y, max_y)))

    def open_dialog(self) -> None:
        if self._cleaned_up:
            return
        self._event_bus.emit_nowait(EventName.REQUEST_TODOS, None)
        self.adjustSize()
        if self._anchor_rect is not None:
            self.reposition_near(self._anchor_rect)
        self.show()
        self.raise_()
        self.activateWindow()
        self._todo_widget.todo_input.setFocus()

    # ------------------------------------------------------------------
    # Actions & Data Refresh
    # ------------------------------------------------------------------

    def set_reminder_offset_minutes(self, minutes: int) -> None:
        self._todo_widget.set_reminder_offset_minutes(minutes)

    def add_todo(self, title: str | None = None) -> bool:
        if self._cleaned_up:
            return False
        return self._todo_widget.add_todo(title)

    def refresh_todos(self, payload: TodosUpdatedPayload | Any) -> None:
        if self._cleaned_up:
            return
        self._todo_widget.refresh_todos(payload)

    # ------------------------------------------------------------------
    # UI Slots & EventBus Handlers
    # ------------------------------------------------------------------

    def _on_reminder_bar_toggled(self, _checked: bool) -> None:
        self.adjustSize()
        if self.isVisible() and self._anchor_rect is not None:
            self.reposition_near(self._anchor_rect)

    def _on_filter_clicked(self) -> None:
        self._todo_widget.set_show_all(not self._todo_widget.show_all)
        self._update_header_counters()

    def _on_open_panel_clicked(self) -> None:
        self.hide()
        self._event_bus.emit_nowait(EventName.OPEN_STATUS_PANEL, None)

    def _on_selection_changed(self, has_selection: bool) -> None:
        self._delete_button.setEnabled(has_selection)

    def _on_delete_clicked(self) -> None:
        self._todo_widget.delete_selected()

    def _on_open_todo_bubble(self, _payload: Any) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.open_dialog()

    def _on_todos_updated(self, payload: Any) -> None:
        self.refresh_todos(payload)

    def _on_hide_requested(self, _payload: Any) -> None:
        if not self._cleaned_up and self.isVisible():
            self.hide()

    def _on_language_changed(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        lang = extract_language_payload(payload)
        if lang is not None:
            self.set_language(lang)

    # ------------------------------------------------------------------
    # Qt Event Overrides & Lifecycle
    # ------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        shadow_rect = QRectF(self._card.geometry()).adjusted(0.0, 2.0, 0.0, 4.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(82, 58, 38, 36))
        painter.drawRoundedRect(shadow_rect, 15.0, 15.0)
        painter.end()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def cleanup(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._todo_widget.cleanup()
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()


__all__ = ["TodoBubble"]
