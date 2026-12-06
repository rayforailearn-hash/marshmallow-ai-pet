"""Quick Notes read-only viewer tab for StatusPanel (EventBus async)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ai_pet.core.event_bus import (
    EventBus,
    EventName,
    NotesLoadedPayload,
    RequestNotesPayload,
    normalize_language,
)
from ai_pet.ui.style_helpers import translate_text

_NOTES_TAB_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "notes_label": "筆記檔案",
        "refresh_button": "重新整理",
        "notes_placeholder": "尚未載入筆記內容，切換分頁或按「重新整理」即可查看...",
        "notes_error": "讀取筆記失敗：{error}",
        "notes_truncated": "檔案較長，僅顯示最新片段內容。",
    },
    "en": {
        "notes_label": "Note File",
        "refresh_button": "Refresh",
        "notes_placeholder": "No notes loaded yet. Switch tab or click Refresh to view...",
        "notes_error": "Failed to load notes: {error}",
        "notes_truncated": "File is long; showing latest excerpt only.",
    },
}


class NotesTabWidget(QWidget):
    """Read-only quick notes viewer tab communicating exclusively via EventBus."""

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
        self._last_notes_error: str | None = None
        self._last_notes_truncated = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(8)

        card = QFrame(self)
        card.setObjectName("sectionCard")
        vbox = QVBoxLayout(card)
        vbox.setContentsMargins(12, 10, 12, 10)
        vbox.setSpacing(8)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(6)

        self._notes_label = QLabel("", card)
        self._notes_label.setObjectName("sectionTitle")
        bar.addWidget(self._notes_label)

        self._notes_combo = QComboBox(card)
        self._notes_combo.setObjectName("notesCombo")
        self._notes_combo.currentTextChanged.connect(self._on_notes_combo_changed)
        bar.addWidget(self._notes_combo, 1)

        self._refresh_notes_button = QPushButton("", card)
        self._refresh_notes_button.setObjectName("actionButton")
        self._refresh_notes_button.clicked.connect(self._on_refresh_clicked)
        bar.addWidget(self._refresh_notes_button)

        vbox.addLayout(bar)

        self._notes_notice_label = QLabel("", card)
        self._notes_notice_label.setObjectName("notesNoticeLabel")
        self._notes_notice_label.setWordWrap(True)
        self._notes_notice_label.hide()
        vbox.addWidget(self._notes_notice_label)

        self._notes_viewer = QPlainTextEdit(card)
        self._notes_viewer.setObjectName("notesViewer")
        self._notes_viewer.setReadOnly(True)
        vbox.addWidget(self._notes_viewer, 1)

        layout.addWidget(card, 1)
        self._apply_language()

    @property
    def notes_combo(self) -> QComboBox:
        return self._notes_combo

    @property
    def refresh_notes_button(self) -> QPushButton:
        return self._refresh_notes_button

    @property
    def notes_viewer(self) -> QPlainTextEdit:
        return self._notes_viewer

    def _t(self, key: str, **kwargs: Any) -> str:
        return translate_text(_NOTES_TAB_I18N, self._language, key, **kwargs)

    def set_language(self, language: str) -> None:
        self._language = normalize_language(language)
        if not self._cleaned_up:
            self._apply_language()

    def _apply_language(self) -> None:
        self._notes_label.setText(self._t("notes_label"))
        self._refresh_notes_button.setText(self._t("refresh_button"))
        self._notes_viewer.setPlaceholderText(self._t("notes_placeholder"))
        if self._last_notes_error:
            self._notes_notice_label.setText(self._t("notes_error", error=self._last_notes_error))
            self._notes_notice_label.show()
        elif self._last_notes_truncated:
            self._notes_notice_label.setText(self._t("notes_truncated"))
            self._notes_notice_label.show()

    def request_notes(self, filename: str | None = None) -> None:
        """Emit REQUEST_NOTES to asynchronously load local quick notes."""
        if self._cleaned_up:
            return
        self._event_bus.emit_nowait(
            EventName.REQUEST_NOTES,
            RequestNotesPayload(filename=filename),
        )

    def request_current(self) -> None:
        selected = self._notes_combo.currentText().strip() or None
        self.request_notes(selected)

    def handle_notes_loaded(self, payload: NotesLoadedPayload | Any) -> None:
        """Update file selector and text viewer from a `NOTES_LOADED` payload."""
        if self._cleaned_up:
            return
        if isinstance(payload, NotesLoadedPayload):
            files = tuple(payload.files)
            active_file = payload.active_file
            content = payload.content
            truncated = payload.truncated
            error = payload.error
        elif isinstance(payload, dict):
            files = tuple(str(f) for f in payload.get("files", ()))
            active_file = str(payload.get("active_file", ""))
            content = str(payload.get("content", ""))
            truncated = bool(payload.get("truncated", False))
            error = payload.get("error")
        else:
            files = tuple(str(f) for f in getattr(payload, "files", ()))
            active_file = str(getattr(payload, "active_file", ""))
            content = str(getattr(payload, "content", ""))
            truncated = bool(getattr(payload, "truncated", False))
            error = getattr(payload, "error", None)

        blocker = QSignalBlocker(self._notes_combo)
        try:
            self._notes_combo.clear()
            for fname in files:
                self._notes_combo.addItem(fname)
            if active_file:
                idx = self._notes_combo.findText(active_file)
                if idx >= 0:
                    self._notes_combo.setCurrentIndex(idx)
                else:
                    self._notes_combo.addItem(active_file)
                    self._notes_combo.setCurrentText(active_file)
        finally:
            del blocker

        self._last_notes_error = str(error) if error else None
        self._last_notes_truncated = bool(truncated) and not error
        if error:
            self._notes_notice_label.setText(self._t("notes_error", error=error))
            self._notes_notice_label.show()
            self._notes_viewer.setPlainText("")
        else:
            if truncated:
                self._notes_notice_label.setText(self._t("notes_truncated"))
                self._notes_notice_label.show()
            else:
                self._notes_notice_label.hide()
            self._notes_viewer.setPlainText(content)

    def cleanup(self) -> None:
        self._cleaned_up = True

    def _on_notes_combo_changed(self, filename: str) -> None:
        if self._cleaned_up:
            return
        cleaned = filename.strip()
        if cleaned:
            self.request_notes(cleaned)

    def _on_refresh_clicked(self) -> None:
        self.request_current()


__all__ = ["NotesTabWidget"]
