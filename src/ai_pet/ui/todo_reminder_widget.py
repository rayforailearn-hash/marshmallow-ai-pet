"""Reusable Todo & Reminder widget shared by TodoBubble and StatusPanel."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from PySide6.QtCore import QDateTime, QEvent, QObject, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QKeyEvent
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

from ai_pet.core.event_bus import (
    CreateTodoPayload,
    EventBus,
    EventName,
    TodoActionPayload,
    TodoItemView,
    TodosUpdatedPayload,
    normalize_language,
)
from ai_pet.ui.style_helpers import translate_text

_TODO_ID_ROLE = Qt.ItemDataRole.UserRole
_TODO_STATUS_ROLE = Qt.ItemDataRole.UserRole + 1

_TODO_WIDGET_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "input_placeholder": "輸入待辦或提醒內容，按 Enter 新增...",
        "bell_tooltip": "加入／取消提醒時間（到期自動響鈴）",
        "add": "新增",
        "reminder_label": "🔔 提醒時間",
        "preset_10": "+10分",
        "preset_30": "+30分",
        "preset_60": "+1小時",
        "clear_reminder": "取消提醒",
        "kind_todo": "待辦",
        "kind_reminder": "提醒",
        "kind_pomodoro": "番茄鐘",
        "status_done": "[已完成]",
    },
    "en": {
        "input_placeholder": "Add a todo or reminder, press Enter...",
        "bell_tooltip": "Toggle reminder time (alerts with chime when due)",
        "add": "Add",
        "reminder_label": "🔔 Remind At",
        "preset_10": "+10m",
        "preset_30": "+30m",
        "preset_60": "+1h",
        "clear_reminder": "No Alert",
        "kind_todo": "Todo",
        "kind_reminder": "Reminder",
        "kind_pomodoro": "Pomodoro",
        "status_done": "[Done]",
    },
}


def _format_due_short(due_iso: str | None) -> str:
    if not due_iso:
        return ""
    try:
        dt = datetime.fromisoformat(due_iso)
    except ValueError:
        return due_iso
    if dt.date() == datetime.now().date():
        return f"🔔 {dt.strftime('%H:%M')}"
    return f"🔔 {dt.strftime('%m-%d %H:%M')}"


def normalize_todo_items(payload: TodosUpdatedPayload | Any) -> tuple[TodoItemView, ...]:
    """Normalize a TodosUpdatedPayload, dict, or duck-typed object into TodoItemView tuples."""
    if isinstance(payload, TodosUpdatedPayload):
        raw_items = payload.items
    elif isinstance(payload, dict):
        raw_items = payload.get("items", ())
    else:
        raw_items = getattr(payload, "items", ())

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
        else:
            normalized.append(
                TodoItemView(
                    id=int(getattr(entry, "id", 0)),
                    title=str(getattr(entry, "title", "")),
                    kind=str(getattr(entry, "kind", "todo")),
                    status=str(getattr(entry, "status", "pending")),
                    due_at=getattr(entry, "due_at", None),
                )
            )
    return tuple(normalized)


def format_todo_row(
    item: TodoItemView,
    language: str = "zh_TW",
    *,
    compact_due: bool = True,
) -> str:
    """Format a single TodoItemView row with localized kind badge, done marker, and due time."""
    lang = normalize_language(language)
    strings = _TODO_WIDGET_I18N.get(lang, _TODO_WIDGET_I18N["zh_TW"])
    kind_label = strings.get(f"kind_{item.kind}", item.kind)
    prefix = f"[{kind_label}] "
    if item.due_at:
        due_txt = f"  {_format_due_short(item.due_at)}" if compact_due else f" ({item.due_at})"
    else:
        due_txt = ""
    if item.status == "done":
        return f"{prefix}{item.title} {strings['status_done']}{due_txt}"
    return f"{prefix}{item.title}{due_txt}"


class TodoReminderWidget(QWidget):
    """Shared Todo input, collapsible 🔔 reminder time bar, and checkable list widget."""

    reminder_bar_toggled = Signal(bool)
    selection_changed = Signal(bool)
    todos_refreshed = Signal()

    def __init__(
        self,
        event_bus: EventBus,
        *,
        language: str = "zh_TW",
        compact_due: bool = True,
        double_click_completes: bool = False,
        allow_backspace_delete: bool = True,
        list_min_height: int | None = None,
        list_max_height: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._event_bus = event_bus
        self._cleaned_up = False
        self._language = normalize_language(language)
        self._compact_due = compact_due
        self._double_click_completes = double_click_completes
        self._allow_backspace_delete = allow_backspace_delete
        self._todo_items: tuple[TodoItemView, ...] = ()
        self._show_all = True

        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(8)

        # Input row: QLineEdit + 🔔 toggle + Add button
        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(6)

        self._todo_input = QLineEdit(self)
        self._todo_input.setObjectName("todoInput")
        self._todo_input.returnPressed.connect(self._on_add_clicked)
        input_row.addWidget(self._todo_input, 1)

        self._bell_button = QPushButton("🔔", self)
        self._bell_button.setObjectName("todoBellButton")
        self._bell_button.setCheckable(True)
        self._bell_button.setChecked(False)
        self._bell_button.toggled.connect(self._on_bell_toggled)
        input_row.addWidget(self._bell_button)

        self._add_button = QPushButton("", self)
        self._add_button.setObjectName("primaryButton")
        self._add_button.clicked.connect(self._on_add_clicked)
        input_row.addWidget(self._add_button)

        vbox.addLayout(input_row)

        # Collapsible Reminder Time bar
        self._reminder_bar = QFrame(self)
        self._reminder_bar.setObjectName("todoReminderBar")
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
        self._reminder_dt_edit.setObjectName("todoReminderDt")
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
        vbox.addWidget(self._reminder_bar)

        # Checklist
        self._todo_list = QListWidget(self)
        self._todo_list.setObjectName("todoList")
        if list_min_height is not None:
            self._todo_list.setMinimumHeight(list_min_height)
        if list_max_height is not None:
            self._todo_list.setMaximumHeight(list_max_height)
        self._todo_list.itemChanged.connect(self._on_todo_item_changed)
        if self._double_click_completes:
            self._todo_list.itemDoubleClicked.connect(self._on_todo_item_double_clicked)
        self._todo_list.currentItemChanged.connect(self._on_selection_changed)
        self._todo_list.installEventFilter(self)
        vbox.addWidget(self._todo_list, 1)

        self._apply_language()

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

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
    def todo_list(self) -> QListWidget:
        return self._todo_list

    @property
    def todo_items(self) -> tuple[TodoItemView, ...]:
        return self._todo_items

    @property
    def show_all(self) -> bool:
        return self._show_all

    @property
    def pending_count(self) -> int:
        return sum(1 for it in self._todo_items if it.status == "pending")

    # ------------------------------------------------------------------
    # Localization & Filtering
    # ------------------------------------------------------------------

    def _t(self, key: str, **kwargs: Any) -> str:
        return translate_text(_TODO_WIDGET_I18N, self._language, key, **kwargs)

    def set_language(self, language: str) -> str:
        self._language = normalize_language(language)
        if not self._cleaned_up:
            self._apply_language()
        return self._language

    def _apply_language(self) -> None:
        self._todo_input.setPlaceholderText(self._t("input_placeholder"))
        self._bell_button.setToolTip(self._t("bell_tooltip"))
        self._add_button.setText(self._t("add"))
        self._reminder_label.setText(self._t("reminder_label"))
        for mins, btn in self._preset_buttons:
            btn.setText(self._t(f"preset_{mins}"))
        self._clear_reminder_button.setText(self._t("clear_reminder"))
        self._rebuild_list()

    def set_show_all(self, show_all: bool) -> None:
        self._show_all = bool(show_all)
        if not self._cleaned_up:
            self._rebuild_list()

    # ------------------------------------------------------------------
    # Actions & Data Refresh
    # ------------------------------------------------------------------

    def set_reminder_offset_minutes(self, minutes: int) -> None:
        """Set the reminder picker to `now + minutes` and ensure the reminder bar is open."""
        mins = max(1, int(minutes))
        target = datetime.now() + timedelta(minutes=mins)
        self._reminder_dt_edit.setDateTime(
            QDateTime(target.year, target.month, target.day, target.hour, target.minute, 0)
        )
        if not self._bell_button.isChecked():
            self._bell_button.setChecked(True)

    def add_todo(
        self,
        title: str | None = None,
        *,
        kind: str = "todo",
        due_minutes: int | None = None,
        due_at: str | None = None,
    ) -> bool:
        """Emit CREATE_TODO (promoting to timed reminder when 🔔 is checked)."""
        if self._cleaned_up:
            return False
        raw_title = self._todo_input.text() if title is None else title
        cleaned = raw_title.strip()
        if not cleaned:
            return False

        resolved_kind = kind
        resolved_due_at = due_at
        if resolved_due_at is None and due_minutes is None and self._bell_button.isChecked():
            dt_val = self._reminder_dt_edit.dateTime().toPython()
            if isinstance(dt_val, datetime):
                resolved_due_at = dt_val.replace(second=0, microsecond=0).isoformat()
                if resolved_kind == "todo":
                    resolved_kind = "reminder"

        self._todo_input.clear()
        self._event_bus.emit_nowait(
            EventName.CREATE_TODO,
            CreateTodoPayload(
                title=cleaned,
                kind=resolved_kind,
                due_minutes=due_minutes,
                due_at=resolved_due_at,
            ),
        )
        return True

    def complete_todo(self, todo_id: int) -> None:
        if not self._cleaned_up:
            self._event_bus.emit_nowait(
                EventName.COMPLETE_TODO,
                TodoActionPayload(todo_id=int(todo_id)),
            )

    def delete_todo(self, todo_id: int) -> None:
        if not self._cleaned_up:
            self._event_bus.emit_nowait(
                EventName.DELETE_TODO,
                TodoActionPayload(todo_id=int(todo_id)),
            )

    def delete_selected(self) -> bool:
        """Emit DELETE_TODO for the currently selected todo item, if any."""
        if self._cleaned_up:
            return False
        current = self._todo_list.currentItem()
        if current is None:
            return False
        todo_id = current.data(_TODO_ID_ROLE)
        if todo_id is None:
            return False
        self.delete_todo(int(todo_id))
        return True

    def refresh_todos(self, payload: TodosUpdatedPayload | Any) -> None:
        if self._cleaned_up:
            return
        self._todo_items = normalize_todo_items(payload)
        self._rebuild_list()
        self.todos_refreshed.emit()

    def _rebuild_list(self) -> None:
        visible_items = (
            self._todo_items
            if self._show_all
            else tuple(it for it in self._todo_items if it.status == "pending")
        )
        blocker = QSignalBlocker(self._todo_list)
        try:
            self._todo_list.clear()
            for item_view in visible_items:
                text = format_todo_row(
                    item_view,
                    self._language,
                    compact_due=self._compact_due,
                )
                list_item = QListWidgetItem(text)
                list_item.setData(_TODO_ID_ROLE, item_view.id)
                list_item.setData(_TODO_STATUS_ROLE, item_view.status)
                list_item.setFlags(
                    list_item.flags()
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                )
                list_item.setCheckState(
                    Qt.CheckState.Checked
                    if item_view.status == "done"
                    else Qt.CheckState.Unchecked
                )
                self._todo_list.addItem(list_item)
        finally:
            del blocker
        self.selection_changed.emit(self._todo_list.currentItem() is not None)

    def cleanup(self) -> None:
        self._cleaned_up = True

    # ------------------------------------------------------------------
    # Internal UI Slots & Event Filter
    # ------------------------------------------------------------------

    def _on_bell_toggled(self, checked: bool) -> None:
        if checked:
            self._reminder_dt_edit.setDateTime(QDateTime.currentDateTime().addSecs(1800))
            self._reminder_bar.show()
        else:
            self._reminder_bar.hide()
        self.reminder_bar_toggled.emit(checked)

    def _on_add_clicked(self) -> None:
        self.add_todo()

    def _on_selection_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        self.selection_changed.emit(current is not None)

    def _on_todo_item_changed(self, item: QListWidgetItem) -> None:
        if self._cleaned_up:
            return
        todo_id = item.data(_TODO_ID_ROLE)
        prev_status = item.data(_TODO_STATUS_ROLE)
        if todo_id is None or prev_status == "done":
            return
        if item.checkState() == Qt.CheckState.Checked:
            item.setData(_TODO_STATUS_ROLE, "done")
            self.complete_todo(int(todo_id))

    def _on_todo_item_double_clicked(self, item: QListWidgetItem) -> None:
        if self._cleaned_up:
            return
        todo_id = item.data(_TODO_ID_ROLE)
        prev_status = item.data(_TODO_STATUS_ROLE)
        if todo_id is None or prev_status == "done":
            return
        blocker = QSignalBlocker(self._todo_list)
        try:
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(_TODO_STATUS_ROLE, "done")
        finally:
            del blocker
        self.complete_todo(int(todo_id))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._todo_list and event.type() == QEvent.Type.KeyPress:
            if isinstance(event, QKeyEvent):
                delete_keys = (
                    (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)
                    if self._allow_backspace_delete
                    else (Qt.Key.Key_Delete,)
                )
                if event.key() in delete_keys and self.delete_selected():
                    event.accept()
                    return True
        return super().eventFilter(watched, event)


__all__ = [
    "TodoReminderWidget",
    "format_todo_row",
    "normalize_todo_items",
]
