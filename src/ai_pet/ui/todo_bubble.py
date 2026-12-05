"""Floating Marshmallow-themed Quick Todo & Reminder dialog anchored beside PetWindow."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from PySide6.QtCore import QDateTime, QEvent, QObject, QPoint, QRect, QRectF, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QGuiApplication, QKeyEvent, QPainter, QPaintEvent, QScreen
from PySide6.QtWidgets import (
    QDateTimeEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ai_pet.config import AppConfig
from ai_pet.core.event_bus import (
    CreateTodoPayload,
    EventBus,
    EventName,
    LanguageChangedPayload,
    TodoActionPayload,
    TodoItemView,
    TodosUpdatedPayload,
)
from ai_pet.ui.style_helpers import build_input_controls_qss

_TODO_ID_ROLE = Qt.ItemDataRole.UserRole
_TODO_STATUS_ROLE = Qt.ItemDataRole.UserRole + 1

_TODO_BUBBLE_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "window_title": "{name} — 待辦與提醒",
        "title": "☑️ 待辦與提醒",
        "pending_badge": "{count} 待完成",
        "filter_all": "全部",
        "filter_pending": "僅待辦",
        "open_panel_tooltip": "開啟完整伴侶狀態面板",
        "close_tooltip": "關閉待辦對話框",
        "input_placeholder": "輸入待辦或提醒內容，按 Enter 新增...",
        "bell_tooltip": "加入／取消提醒時間（到期自動冒泡響鈴）",
        "add": "新增",
        "reminder_label": "🔔 提醒時間",
        "preset_10": "+10分",
        "preset_30": "+30分",
        "preset_60": "+1小時",
        "clear_reminder": "取消提醒",
        "delete_selected": "刪除選取",
        "footer_tip": "有設時間到期會自動響鈴提醒",
        "kind_todo": "待辦",
        "kind_reminder": "提醒",
        "kind_pomodoro": "番茄鐘",
        "status_done": "[已完成]",
        "empty_hint": "目前沒有待辦事項，試試在上方新增一筆吧！",
    },
    "en": {
        "window_title": "{name} — Todos & Reminders",
        "title": "☑️ Todos & Reminders",
        "pending_badge": "{count} pending",
        "filter_all": "All",
        "filter_pending": "Pending",
        "open_panel_tooltip": "Open Full Companion Status Panel",
        "close_tooltip": "Close Todo Dialog",
        "input_placeholder": "Add a todo or reminder, press Enter...",
        "bell_tooltip": "Toggle reminder time (alerts with chime when due)",
        "add": "Add",
        "reminder_label": "🔔 Remind At",
        "preset_10": "+10m",
        "preset_30": "+30m",
        "preset_60": "+1h",
        "clear_reminder": "No Alert",
        "delete_selected": "Delete",
        "footer_tip": "Timed reminders alert with chime & 5m snooze",
        "kind_todo": "Todo",
        "kind_reminder": "Alert",
        "kind_pomodoro": "Pomodoro",
        "status_done": "[Done]",
        "empty_hint": "No todos yet — add one above!",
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
QFrame#reminderBar {
    background-color: #FFF8EB;
    border: 1px solid #E9CA92;
    border-radius: 9px;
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
QLineEdit#todoInput, QDateTimeEdit#reminderDateTime {
    background-color: #FFFFFF;
    color: #3D2E25;
    border: 1.5px solid #C4DDF0;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 9pt;
}
QLineEdit#todoInput:focus, QDateTimeEdit#reminderDateTime:focus {
    border-color: #5FA8D3;
}
QPushButton#primaryButton {
    background-color: #5FA8D3;
    color: #FFFDF9;
    border: none;
    border-radius: 8px;
    padding: 5px 11px;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#primaryButton:hover {
    background-color: #4D98C4;
}
QPushButton#bellButton {
    background-color: #EDF6FC;
    color: #3B5F7A;
    border: 1.5px solid #C1DFEF;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 9.5pt;
    font-weight: 700;
}
QPushButton#bellButton:checked {
    background-color: #FFF0CC;
    color: #8A5200;
    border-color: #E0A84B;
}
QPushButton#actionButton, QPushButton#presetButton {
    background-color: #EDF6FC;
    color: #3B5F7A;
    border: 1px solid #C1DFEF;
    border-radius: 7px;
    padding: 2px 7px;
    font-size: 8.5pt;
    font-weight: 600;
}
QPushButton#actionButton:hover, QPushButton#presetButton:hover {
    background-color: #DCEEF9;
}
QPushButton#presetButton {
    background-color: #FFFFFF;
    color: #7A4B16;
    border-color: #E2BE80;
}
QPushButton#presetButton:hover {
    background-color: #FFEDC8;
}
QPushButton#dangerButton {
    background-color: #FFF1EE;
    color: #9E3F31;
    border: 1px solid #E8BBB2;
    border-radius: 7px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 600;
}
QPushButton#dangerButton:hover {
    background-color: #FDE0DA;
}
QPushButton#dangerButton:disabled {
    background-color: #F5F5F5;
    color: #B0AAA5;
    border-color: #E2DFDC;
}
QPushButton#closeButton {
    background-color: transparent;
    color: #6E5544;
    border: none;
    border-radius: 10px;
    font-size: 11pt;
    font-weight: 700;
    min-width: 20px;
    max-width: 20px;
    min-height: 20px;
    max-height: 20px;
}
QPushButton#closeButton:hover {
    background-color: #E7F4FC;
    color: #3D2E25;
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


def _normalize_language(lang: str | None) -> str:
    return "en" if str(lang or "").strip().lower().startswith("en") else "zh_TW"


def _squared_distance_to_rect(point: QPoint, rect: QRect) -> int:
    cx = max(rect.left(), min(point.x(), rect.right()))
    cy = max(rect.top(), min(point.y(), rect.bottom()))
    dx = point.x() - cx
    dy = point.y() - cy
    return dx * dx + dy * dy


def _format_due_short(due_iso: str | None) -> str:
    if not due_iso:
        return ""
    try:
        dt = datetime.fromisoformat(due_iso)
    except ValueError:
        return due_iso
    today = datetime.now().date()
    if dt.date() == today:
        return f"🔔 {dt.strftime('%H:%M')}"
    return f"🔔 {dt.strftime('%m-%d %H:%M')}"


def _format_todo_row(item: TodoItemView, language: str = "zh_TW") -> str:
    strings = _TODO_BUBBLE_I18N.get(language, _TODO_BUBBLE_I18N["zh_TW"])
    kind_label = strings.get(f"kind_{item.kind}", item.kind)
    prefix = f"[{kind_label}] "
    due_txt = f"  {_format_due_short(item.due_at)}" if item.due_at else ""
    if item.status == "done":
        return f"{prefix}{item.title} {strings['status_done']}{due_txt}"
    return f"{prefix}{item.title}{due_txt}"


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
        self._language: str = _normalize_language(getattr(config.pet, "language", "zh_TW"))
        self._anchor_rect: QRect | None = None
        self._todo_items: tuple[TodoItemView, ...] = ()
        self._show_all: bool = True

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if config.pet.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFixedWidth(self._BUBBLE_WIDTH)
        self.setStyleSheet(_TODO_BUBBLE_STYLESHEET + build_input_controls_qss())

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

        # Input row: QLineEdit + 🔔 toggle + Add button
        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(6)

        self._todo_input = QLineEdit(self._card)
        self._todo_input.setObjectName("todoInput")
        self._todo_input.returnPressed.connect(self._on_add_clicked)
        input_row.addWidget(self._todo_input, 1)

        self._bell_button = QPushButton("🔔", self._card)
        self._bell_button.setObjectName("bellButton")
        self._bell_button.setCheckable(True)
        self._bell_button.setChecked(False)
        self._bell_button.toggled.connect(self._on_bell_toggled)
        input_row.addWidget(self._bell_button)

        self._add_button = QPushButton("", self._card)
        self._add_button.setObjectName("primaryButton")
        self._add_button.clicked.connect(self._on_add_clicked)
        input_row.addWidget(self._add_button)

        card_layout.addLayout(input_row)

        # Collapsible Reminder Time bar
        self._reminder_bar = QFrame(self._card)
        self._reminder_bar.setObjectName("reminderBar")
        rem_vbox = QVBoxLayout(self._reminder_bar)
        rem_vbox.setContentsMargins(8, 6, 8, 6)
        rem_vbox.setSpacing(5)

        rem_top = QHBoxLayout()
        rem_top.setContentsMargins(0, 0, 0, 0)
        rem_top.setSpacing(5)

        self._reminder_label = QLabel("", self._reminder_bar)
        self._reminder_label.setObjectName("reminderLabel")
        rem_top.addWidget(self._reminder_label)
        rem_top.addStretch(1)

        self._preset_buttons: list[tuple[int, QPushButton]] = []
        for mins in (10, 30, 60):
            btn = QPushButton("", self._reminder_bar)
            btn.setObjectName("presetButton")
            btn.clicked.connect(lambda _c=False, m=mins: self.set_reminder_offset_minutes(m))
            rem_top.addWidget(btn)
            self._preset_buttons.append((mins, btn))

        rem_vbox.addLayout(rem_top)

        rem_bottom = QHBoxLayout()
        rem_bottom.setContentsMargins(0, 0, 0, 0)
        rem_bottom.setSpacing(6)

        self._reminder_dt_edit = QDateTimeEdit(self._reminder_bar)
        self._reminder_dt_edit.setObjectName("reminderDateTime")
        self._reminder_dt_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        self._reminder_dt_edit.setCalendarPopup(True)
        self._reminder_dt_edit.setDateTime(QDateTime.currentDateTime().addSecs(1800))
        rem_bottom.addWidget(self._reminder_dt_edit, 1)

        self._clear_reminder_button = QPushButton("", self._reminder_bar)
        self._clear_reminder_button.setObjectName("actionButton")
        self._clear_reminder_button.clicked.connect(lambda: self._bell_button.setChecked(False))
        rem_bottom.addWidget(self._clear_reminder_button)

        rem_vbox.addLayout(rem_bottom)
        self._reminder_bar.hide()
        card_layout.addWidget(self._reminder_bar)

        # Checklist
        self._todo_list = QListWidget(self._card)
        self._todo_list.setObjectName("todoList")
        self._todo_list.setMinimumHeight(140)
        self._todo_list.setMaximumHeight(200)
        self._todo_list.itemChanged.connect(self._on_todo_item_changed)
        self._todo_list.currentItemChanged.connect(self._on_selection_changed)
        self._todo_list.installEventFilter(self)
        card_layout.addWidget(self._todo_list)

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
    # Properties
    # ------------------------------------------------------------------

    @property
    def language(self) -> str:
        return self._language

    @property
    def todo_input(self) -> QLineEdit:
        return self._todo_input

    @property
    def bell_button(self) -> QPushButton:
        return self._bell_button

    @property
    def reminder_bar(self) -> QFrame:
        return self._reminder_bar

    @property
    def reminder_dt_edit(self) -> QDateTimeEdit:
        return self._reminder_dt_edit

    @property
    def add_button(self) -> QPushButton:
        return self._add_button

    @property
    def filter_button(self) -> QPushButton:
        return self._filter_button

    @property
    def delete_button(self) -> QPushButton:
        return self._delete_button

    @property
    def todo_list(self) -> QListWidget:
        return self._todo_list

    @property
    def todo_items(self) -> tuple[TodoItemView, ...]:
        return self._todo_items

    # ------------------------------------------------------------------
    # Localization & Config
    # ------------------------------------------------------------------

    def _t(self, key: str, **kwargs: Any) -> str:
        strings = _TODO_BUBBLE_I18N.get(self._language, _TODO_BUBBLE_I18N["zh_TW"])
        template = strings.get(key, _TODO_BUBBLE_I18N["zh_TW"].get(key, key))
        return template.format(**kwargs) if kwargs else template

    def set_language(self, language: str) -> str:
        self._language = _normalize_language(language)
        if not self._cleaned_up:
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
        self._todo_input.setPlaceholderText(self._t("input_placeholder"))
        self._bell_button.setToolTip(self._t("bell_tooltip"))
        self._add_button.setText(self._t("add"))
        self._reminder_label.setText(self._t("reminder_label"))
        for mins, btn in self._preset_buttons:
            btn.setText(self._t(f"preset_{mins}"))
        self._clear_reminder_button.setText(self._t("clear_reminder"))
        self._delete_button.setText(self._t("delete_selected"))
        self._footer_tip_label.setText(self._t("footer_tip"))
        self._rebuild_todo_list()

    # ------------------------------------------------------------------
    # Positioning & Visibility
    # ------------------------------------------------------------------

    def _select_target_screen(self, point: QPoint) -> QScreen | None:
        screens = QGuiApplication.screens()
        if not screens:
            return QGuiApplication.primaryScreen()
        for screen in screens:
            if screen.availableGeometry().contains(point):
                return screen
        for screen in screens:
            if screen.geometry().contains(point):
                return screen
        return min(
            screens,
            key=lambda scr: _squared_distance_to_rect(point, scr.availableGeometry()),
        )

    def reposition_near(self, pet_rect: QRect) -> None:
        """Anchor beside/above `pet_rect` clamped safely inside screen availableGeometry."""
        if self._cleaned_up:
            return
        self._anchor_rect = QRect(pet_rect)
        self.adjustSize()
        size = self.size()
        screen = self._select_target_screen(pet_rect.center())
        if screen is None:
            return
        avail = screen.availableGeometry()

        # Prefer placing cleanly to the left or right of pet; fall back above if tighter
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
        self._todo_input.setFocus()

    # ------------------------------------------------------------------
    # Actions & Data Refresh
    # ------------------------------------------------------------------

    def set_reminder_offset_minutes(self, minutes: int) -> None:
        """Set the reminder picker to `now + minutes` and ensure the bar is open."""
        mins = max(1, int(minutes))
        target = datetime.now() + timedelta(minutes=mins)
        self._reminder_dt_edit.setDateTime(
            QDateTime(target.year, target.month, target.day, target.hour, target.minute, 0)
        )
        if not self._bell_button.isChecked():
            self._bell_button.setChecked(True)

    def add_todo(self, title: str | None = None) -> bool:
        """Emit CREATE_TODO (as timed reminder when 🔔 is active, otherwise standard todo)."""
        if self._cleaned_up:
            return False
        raw_title = self._todo_input.text() if title is None else title
        cleaned = raw_title.strip()
        if not cleaned:
            return False

        due_at_iso: str | None = None
        kind = "todo"
        if self._bell_button.isChecked():
            dt_val = self._reminder_dt_edit.dateTime().toPython()
            if isinstance(dt_val, datetime):
                due_at_iso = dt_val.replace(second=0, microsecond=0).isoformat()
                kind = "reminder"

        self._todo_input.clear()
        self._event_bus.emit_nowait(
            EventName.CREATE_TODO,
            CreateTodoPayload(title=cleaned, kind=kind, due_at=due_at_iso),
        )
        return True

    def refresh_todos(self, payload: TodosUpdatedPayload | Any) -> None:
        if self._cleaned_up:
            return
        raw_items = payload.items if isinstance(payload, TodosUpdatedPayload) else getattr(payload, "items", ())
        normalized: list[TodoItemView] = []
        for entry in raw_items:
            if isinstance(entry, TodoItemView):
                normalized.append(entry)
            elif isinstance(entry, dict):
                normalized.append(
                    TodoItemView(
                        id=int(entry["id"]),
                        title=str(entry.get("title", "")),
                        kind=str(entry.get("kind", "todo")),
                        status=str(entry.get("status", "pending")),
                        due_at=entry.get("due_at"),
                    )
                )
        self._todo_items = tuple(normalized)
        self._rebuild_todo_list()

    def _rebuild_todo_list(self) -> None:
        pending_count = sum(1 for it in self._todo_items if it.status == "pending")
        self._pending_badge.setText(self._t("pending_badge", count=pending_count))
        self._filter_button.setText(self._t("filter_all") if self._show_all else self._t("filter_pending"))

        visible_items = (
            self._todo_items
            if self._show_all
            else tuple(it for it in self._todo_items if it.status == "pending")
        )
        blocker = QSignalBlocker(self._todo_list)
        try:
            self._todo_list.clear()
            for item_view in visible_items:
                list_item = QListWidgetItem(_format_todo_row(item_view, self._language))
                list_item.setData(_TODO_ID_ROLE, item_view.id)
                list_item.setData(_TODO_STATUS_ROLE, item_view.status)
                list_item.setFlags(
                    list_item.flags()
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                )
                list_item.setCheckState(
                    Qt.CheckState.Checked if item_view.status == "done" else Qt.CheckState.Unchecked
                )
                self._todo_list.addItem(list_item)
        finally:
            del blocker
        self._delete_button.setEnabled(self._todo_list.currentItem() is not None)

    # ------------------------------------------------------------------
    # UI Slots & EventBus Handlers
    # ------------------------------------------------------------------

    def _on_bell_toggled(self, checked: bool) -> None:
        if checked:
            self._reminder_dt_edit.setDateTime(QDateTime.currentDateTime().addSecs(1800))
            self._reminder_bar.show()
        else:
            self._reminder_bar.hide()
        self.adjustSize()
        if self.isVisible() and self._anchor_rect is not None:
            self.reposition_near(self._anchor_rect)

    def _on_add_clicked(self) -> None:
        self.add_todo()

    def _on_filter_clicked(self) -> None:
        self._show_all = not self._show_all
        self._rebuild_todo_list()

    def _on_open_panel_clicked(self) -> None:
        self.hide()
        self._event_bus.emit_nowait(EventName.OPEN_STATUS_PANEL, None)

    def _on_selection_changed(self, current: QListWidgetItem | None, _prev: QListWidgetItem | None) -> None:
        self._delete_button.setEnabled(current is not None)

    def _on_delete_clicked(self) -> None:
        current = self._todo_list.currentItem()
        if current is None:
            return
        todo_id = current.data(_TODO_ID_ROLE)
        if todo_id is not None:
            self._event_bus.emit_nowait(EventName.DELETE_TODO, TodoActionPayload(todo_id=int(todo_id)))

    def _on_todo_item_changed(self, item: QListWidgetItem) -> None:
        if self._cleaned_up:
            return
        todo_id = item.data(_TODO_ID_ROLE)
        prev_status = item.data(_TODO_STATUS_ROLE)
        if todo_id is None:
            return
        if item.checkState() == Qt.CheckState.Checked and prev_status != "done":
            item.setData(_TODO_STATUS_ROLE, "done")
            self._event_bus.emit_nowait(EventName.COMPLETE_TODO, TodoActionPayload(todo_id=int(todo_id)))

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
        if isinstance(payload, LanguageChangedPayload):
            self.set_language(payload.language)
        elif isinstance(payload, str):
            self.set_language(payload)
        elif hasattr(payload, "language"):
            self.set_language(str(getattr(payload, "language", "zh_TW")))

    # ------------------------------------------------------------------
    # Qt Event Overrides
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

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._todo_list and event.type() == QEvent.Type.KeyPress:
            if isinstance(event, QKeyEvent) and event.key() in (
                Qt.Key.Key_Delete,
                Qt.Key.Key_Backspace,
            ):
                self._on_delete_clicked()
                return True
        return super().eventFilter(watched, event)

    def cleanup(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()
        self.hide()


__all__ = ["TodoBubble"]
