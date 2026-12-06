"""Long-Term Memories CRUD tab for StatusPanel (FR-C05)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ai_pet.core.event_bus import (
    AddMemoryPayload,
    DeleteMemoryPayload,
    EventBus,
    EventName,
    MemoriesLoadedPayload,
    MemoryItemView,
    RequestMemoriesPayload,
    UpdateMemoryPayload,
    normalize_language,
)
from ai_pet.ui.style_helpers import translate_text

_MEMORY_ID_ROLE = Qt.ItemDataRole.UserRole
_MEMORY_CATEGORY_ROLE = Qt.ItemDataRole.UserRole + 1
_MEMORY_CONTENT_ROLE = Qt.ItemDataRole.UserRole + 2
_MEMORY_IMPORTANCE_ROLE = Qt.ItemDataRole.UserRole + 3

_MEMORY_CATEGORY_KEYS: tuple[str, ...] = ("preference", "project", "habit", "fact")

_MEMORIES_TAB_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "memory_search_placeholder": "搜尋記憶關鍵字或分類...",
        "search_button": "搜尋",
        "memory_importance": "重要度",
        "memory_input_placeholder": "輸入新記憶或修改選取的記憶內容...",
        "add_memory_button": "新增記憶",
        "update_memory_button": "儲存修改",
        "delete_button": "刪除",
        "cat_preference": "偏好",
        "cat_project": "專案",
        "cat_habit": "習慣",
        "cat_fact": "資訊",
    },
    "en": {
        "memory_search_placeholder": "Search memories by keyword or category...",
        "search_button": "Search",
        "memory_importance": "Priority",
        "memory_input_placeholder": "Enter a new memory or edit selected entry...",
        "add_memory_button": "Add Memory",
        "update_memory_button": "Save Changes",
        "delete_button": "Delete",
        "cat_preference": "Preference",
        "cat_project": "Project",
        "cat_habit": "Habit",
        "cat_fact": "Fact",
    },
}


class MemoriesTabWidget(QWidget):
    """Long-term memory search & CRUD tab communicating via EventBus."""

    def __init__(
        self,
        event_bus: EventBus,
        *,
        language: str = "zh_TW",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._event_bus = event_bus
        self._cleaned_up = False
        self._language = normalize_language(language)
        self._memory_items: tuple[MemoryItemView, ...] = ()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(8)

        card = QFrame(self)
        card.setObjectName("sectionCard")
        mem_vbox = QVBoxLayout(card)
        mem_vbox.setContentsMargins(12, 10, 12, 10)
        mem_vbox.setSpacing(8)

        search_row = QHBoxLayout()
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(6)

        self._memory_search_input = QLineEdit(card)
        self._memory_search_input.setObjectName("memorySearchInput")
        self._memory_search_input.returnPressed.connect(self._on_search_clicked)
        search_row.addWidget(self._memory_search_input, 1)

        self._search_memories_button = QPushButton("", card)
        self._search_memories_button.setObjectName("actionButton")
        self._search_memories_button.clicked.connect(self._on_search_clicked)
        search_row.addWidget(self._search_memories_button)

        mem_vbox.addLayout(search_row)

        self._memory_list = QListWidget(card)
        self._memory_list.setObjectName("memoryList")
        self._memory_list.currentItemChanged.connect(self._on_selection_changed)
        self._memory_list.installEventFilter(self)
        mem_vbox.addWidget(self._memory_list, 1)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(6)

        self._memory_category_combo = QComboBox(card)
        self._memory_category_combo.setObjectName("memoryCategoryCombo")
        for cat_key in _MEMORY_CATEGORY_KEYS:
            self._memory_category_combo.addItem(cat_key, cat_key)
        meta_row.addWidget(self._memory_category_combo, 1)

        self._memory_imp_label = QLabel("", card)
        self._memory_imp_label.setObjectName("statLabel")
        meta_row.addWidget(self._memory_imp_label)

        self._memory_importance_spin = QSpinBox(card)
        self._memory_importance_spin.setObjectName("memoryImportanceSpin")
        self._memory_importance_spin.setRange(1, 5)
        self._memory_importance_spin.setValue(2)
        meta_row.addWidget(self._memory_importance_spin)

        mem_vbox.addLayout(meta_row)

        self._memory_input = QLineEdit(card)
        self._memory_input.setObjectName("memoryInput")
        mem_vbox.addWidget(self._memory_input)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(6)

        self._add_memory_button = QPushButton("", card)
        self._add_memory_button.setObjectName("primaryButton")
        self._add_memory_button.clicked.connect(self._on_add_clicked)
        btn_row.addWidget(self._add_memory_button)

        self._update_memory_button = QPushButton("", card)
        self._update_memory_button.setObjectName("actionButton")
        self._update_memory_button.setEnabled(False)
        self._update_memory_button.clicked.connect(self._on_update_clicked)
        btn_row.addWidget(self._update_memory_button)

        self._delete_memory_button = QPushButton("", card)
        self._delete_memory_button.setObjectName("dangerButton")
        self._delete_memory_button.setEnabled(False)
        self._delete_memory_button.clicked.connect(self._on_delete_clicked)
        btn_row.addWidget(self._delete_memory_button)

        mem_vbox.addLayout(btn_row)
        layout.addWidget(card, 1)

        self._apply_language()

    @property
    def memory_items(self) -> tuple[MemoryItemView, ...]:
        return self._memory_items

    @property
    def memory_list(self) -> QListWidget:
        return self._memory_list

    @property
    def memory_search_input(self) -> QLineEdit:
        return self._memory_search_input

    @property
    def memory_input(self) -> QLineEdit:
        return self._memory_input

    @property
    def memory_category_combo(self) -> QComboBox:
        return self._memory_category_combo

    @property
    def memory_importance_spin(self) -> QSpinBox:
        return self._memory_importance_spin

    @property
    def add_memory_button(self) -> QPushButton:
        return self._add_memory_button

    @property
    def update_memory_button(self) -> QPushButton:
        return self._update_memory_button

    @property
    def delete_memory_button(self) -> QPushButton:
        return self._delete_memory_button

    def _t(self, key: str, **kwargs: Any) -> str:
        return translate_text(_MEMORIES_TAB_I18N, self._language, key, **kwargs)

    def set_language(self, language: str) -> None:
        self._language = normalize_language(language)
        if not self._cleaned_up:
            self._apply_language()

    def _apply_language(self) -> None:
        self._memory_search_input.setPlaceholderText(self._t("memory_search_placeholder"))
        self._search_memories_button.setText(self._t("search_button"))
        self._memory_imp_label.setText(self._t("memory_importance"))
        self._memory_input.setPlaceholderText(self._t("memory_input_placeholder"))
        self._add_memory_button.setText(self._t("add_memory_button"))
        self._update_memory_button.setText(self._t("update_memory_button"))
        self._delete_memory_button.setText(self._t("delete_button"))

        current_cat = self._memory_category_combo.currentData()
        blocker = QSignalBlocker(self._memory_category_combo)
        try:
            for idx, cat_key in enumerate(_MEMORY_CATEGORY_KEYS):
                cat_label = self._t(f"cat_{cat_key}")
                display = f"{cat_label} ({cat_key})" if self._language == "zh_TW" else cat_label
                self._memory_category_combo.setItemText(idx, display)
            if current_cat is not None:
                found = self._memory_category_combo.findData(current_cat)
                if found >= 0:
                    self._memory_category_combo.setCurrentIndex(found)
        finally:
            del blocker

        if self._memory_items:
            self._rebuild_list()

    def request_memories(self, query: str = "") -> None:
        if self._cleaned_up:
            return
        self._event_bus.emit_nowait(
            EventName.REQUEST_MEMORIES,
            RequestMemoriesPayload(query=query),
        )

    def request_current(self) -> None:
        self.request_memories(self._memory_search_input.text().strip())

    def refresh_memories(self, payload: MemoriesLoadedPayload | Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, MemoriesLoadedPayload):
            raw_items = payload.items
        elif isinstance(payload, dict):
            raw_items = payload.get("items", ())
        else:
            raw_items = getattr(payload, "items", ())

        normalized: list[MemoryItemView] = []
        for entry in raw_items:
            if isinstance(entry, MemoryItemView):
                normalized.append(entry)
            elif isinstance(entry, dict):
                normalized.append(
                    MemoryItemView(
                        id=int(entry["id"]),
                        category=str(entry.get("category", "preference")),
                        content=str(entry.get("content", "")),
                        importance=int(entry.get("importance", 1)),
                        created_at=str(entry.get("created_at", "")),
                    )
                )
            else:
                normalized.append(
                    MemoryItemView(
                        id=int(getattr(entry, "id", 0)),
                        category=str(getattr(entry, "category", "preference")),
                        content=str(getattr(entry, "content", "")),
                        importance=int(getattr(entry, "importance", 1)),
                        created_at=str(getattr(entry, "created_at", "")),
                    )
                )

        self._memory_items = tuple(normalized)
        self._rebuild_list()
        has_sel = self._memory_list.currentItem() is not None
        self._update_memory_button.setEnabled(has_sel)
        self._delete_memory_button.setEnabled(has_sel)

    def _rebuild_list(self) -> None:
        blocker = QSignalBlocker(self._memory_list)
        try:
            self._memory_list.clear()
            for item_view in self._memory_items:
                cat_label = self._t(f"cat_{item_view.category}")
                if cat_label == f"cat_{item_view.category}":
                    cat_label = item_view.category
                stars = "★" * max(1, min(5, int(item_view.importance)))
                list_item = QListWidgetItem(f"[{cat_label} {stars}] {item_view.content}")
                list_item.setData(_MEMORY_ID_ROLE, item_view.id)
                list_item.setData(_MEMORY_CATEGORY_ROLE, item_view.category)
                list_item.setData(_MEMORY_CONTENT_ROLE, item_view.content)
                list_item.setData(_MEMORY_IMPORTANCE_ROLE, item_view.importance)
                self._memory_list.addItem(list_item)
        finally:
            del blocker

    def add_memory(
        self,
        content: str,
        *,
        category: str = "preference",
        importance: int = 2,
    ) -> bool:
        if self._cleaned_up:
            return False
        cleaned = content.strip()
        if len(cleaned) < 2:
            return False
        self._memory_input.clear()
        self._event_bus.emit_nowait(
            EventName.ADD_MEMORY,
            AddMemoryPayload(
                content=cleaned,
                category=category,
                importance=max(1, min(5, int(importance))),
            ),
        )
        return True

    def update_selected_memory(self) -> bool:
        if self._cleaned_up:
            return False
        current = self._memory_list.currentItem()
        if current is None:
            return False
        mem_id = current.data(_MEMORY_ID_ROLE)
        cleaned = self._memory_input.text().strip()
        if mem_id is None or len(cleaned) < 2:
            return False
        category = str(self._memory_category_combo.currentData() or "preference")
        importance = int(self._memory_importance_spin.value())
        self._event_bus.emit_nowait(
            EventName.UPDATE_MEMORY,
            UpdateMemoryPayload(
                memory_id=int(mem_id),
                content=cleaned,
                category=category,
                importance=importance,
            ),
        )
        return True

    def delete_selected_memory(self) -> bool:
        if self._cleaned_up:
            return False
        current = self._memory_list.currentItem()
        if current is None:
            return False
        mem_id = current.data(_MEMORY_ID_ROLE)
        if mem_id is None:
            return False
        self._event_bus.emit_nowait(
            EventName.DELETE_MEMORY,
            DeleteMemoryPayload(memory_id=int(mem_id)),
        )
        return True

    def cleanup(self) -> None:
        self._cleaned_up = True

    def _on_search_clicked(self) -> None:
        self.request_current()

    def _on_selection_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        has_sel = current is not None
        self._update_memory_button.setEnabled(has_sel)
        self._delete_memory_button.setEnabled(has_sel)
        if current is None:
            return
        content = str(current.data(_MEMORY_CONTENT_ROLE) or "")
        category = str(current.data(_MEMORY_CATEGORY_ROLE) or "preference")
        importance = int(current.data(_MEMORY_IMPORTANCE_ROLE) or 2)
        self._memory_input.setText(content)
        cat_idx = self._memory_category_combo.findData(category)
        if cat_idx >= 0:
            self._memory_category_combo.setCurrentIndex(cat_idx)
        self._memory_importance_spin.setValue(max(1, min(5, importance)))

    def _on_add_clicked(self) -> None:
        category = str(self._memory_category_combo.currentData() or "preference")
        importance = int(self._memory_importance_spin.value())
        self.add_memory(self._memory_input.text(), category=category, importance=importance)

    def _on_update_clicked(self) -> None:
        self.update_selected_memory()

    def _on_delete_clicked(self) -> None:
        self.delete_selected_memory()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched is self._memory_list
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() == Qt.Key.Key_Delete
            and self.delete_selected_memory()
        ):
            event.accept()
            return True
        return super().eventFilter(watched, event)


__all__ = ["MemoriesTabWidget"]
