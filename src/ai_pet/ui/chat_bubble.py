"""Floating Marshmallow-themed chat bubble, quick actions, alerts, and +XP badge."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QKeyEvent, QPainter, QPaintEvent, QScreen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ai_pet.config import AppConfig
from ai_pet.core.event_bus import (
    AlertPayload,
    EventBus,
    EventName,
    LanguageChangedPayload,
    ShowReplyPayload,
    SnoozeTodoPayload,
    TodoActionPayload,
    UserMessagePayload,
)

_EMOTION_LABELS_BY_LANG: dict[str, dict[str, str]] = {
    "zh_TW": {
        "neutral": "待機",
        "happy": "開心",
        "excited": "興奮",
        "sleepy": "想睡",
        "tired": "累累",
        "curious": "好奇",
        "proud": "得意",
        "worried": "擔心",
        "thinking": "思考中",
        "alert": "提醒",
    },
    "en": {
        "neutral": "Idle",
        "happy": "Happy",
        "excited": "Excited",
        "sleepy": "Sleepy",
        "tired": "Tired",
        "curious": "Curious",
        "proud": "Proud",
        "worried": "Worried",
        "thinking": "Thinking",
        "alert": "Alert",
    },
}
_EMOTION_LABELS: dict[str, str] = _EMOTION_LABELS_BY_LANG["zh_TW"]

_BUBBLE_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "window_title": "{name} — 對話氣泡",
        "copy": "複製",
        "copied": "已複製",
        "copy_tooltip": "一鍵複製回覆或翻譯結果到剪貼簿",
        "close_tooltip": "關閉對話氣泡",
        "alert_complete": "完成 ✓",
        "alert_snooze": "延後 5 分鐘",
        "input_placeholder": "和{name}說點什麼...",
        "send": "送出",
        "translate": "翻譯剪貼簿",
        "translate_tooltip": "請{name}讀取並翻譯目前剪貼簿文字",
        "summarize": "摘要剪貼簿",
        "summarize_tooltip": "請{name}摘要目前剪貼簿文字重點",
        "system_stats": "系統狀態",
        "system_stats_tooltip": "查詢本機 CPU、記憶體與電量狀態",
        "screenshot": "截圖問答",
        "screenshot_tooltip": "框選螢幕區域問{name}（報錯／翻譯／圖表）",
        "thinking_default": "{name}思考中...",
        "welcome_greeting": "嗨嗨！我是{name}，有什麼我可以幫忙的嗎？",
        "prompt_translate": "請幫我翻譯目前剪貼簿裡的文字，並把結果寫回剪貼簿",
        "prompt_summarize": "請幫我摘要目前剪貼簿裡的重點內容",
        "prompt_system_stats": "幫我查看目前電腦的系統資源狀態",
    },
    "en": {
        "window_title": "{name} — Chat Bubble",
        "copy": "Copy",
        "copied": "Copied",
        "copy_tooltip": "Copy reply or translated text to clipboard",
        "close_tooltip": "Close chat bubble",
        "alert_complete": "Complete ✓",
        "alert_snooze": "Snooze 5 min",
        "input_placeholder": "Say something to {name}...",
        "send": "Send",
        "translate": "Translate Clipboard",
        "translate_tooltip": "Ask {name} to read and translate clipboard text",
        "summarize": "Summarize Clipboard",
        "summarize_tooltip": "Ask {name} to summarize clipboard text",
        "system_stats": "System Status",
        "system_stats_tooltip": "Check local CPU, memory, and battery status",
        "screenshot": "Snip Q&A",
        "screenshot_tooltip": "Select a screen region to ask {name} (errors, text, charts)",
        "thinking_default": "{name} is thinking...",
        "welcome_greeting": "Hi! I'm {name}, how can I help you today?",
        "prompt_translate": "Please translate the text currently in my clipboard and write the result back to the clipboard.",
        "prompt_summarize": "Please summarize the key points of the text currently in my clipboard.",
        "prompt_system_stats": "Please check my computer's current system resource status.",
    },
}

_TRANSLATE_CLIPBOARD_PROMPT = _BUBBLE_I18N["zh_TW"]["prompt_translate"]
_SUMMARIZE_CLIPBOARD_PROMPT = _BUBBLE_I18N["zh_TW"]["prompt_summarize"]
_SYSTEM_STATS_PROMPT = _BUBBLE_I18N["zh_TW"]["prompt_system_stats"]


def _normalize_language(lang: str | None) -> str:
    return "en" if str(lang or "").strip().lower().startswith("en") else "zh_TW"

_BUBBLE_STYLESHEET = """
QFrame#bubbleCard {
    background-color: #FFFDF9;
    border: 2px solid #6E5544;
    border-radius: 14px;
}
QFrame#bubbleCard[alertMode="true"] {
    background-color: #FFF7EB;
    border: 2px solid #D96B27;
}
QLabel#petNameLabel {
    color: #3D2E25;
    font-size: 10pt;
    font-weight: 700;
}
QLabel#emotionBadge {
    background-color: #E7F4FC;
    color: #3B5F7A;
    border: 1px solid #B7DCF2;
    border-radius: 8px;
    padding: 1px 7px;
    font-size: 8.5pt;
    font-weight: 600;
}
QLabel#xpBadge {
    background-color: #FFF0C4;
    color: #7A4B00;
    border: 1px solid #E6B95E;
    border-radius: 8px;
    padding: 1px 7px;
    font-size: 8.5pt;
    font-weight: 700;
}
QScrollArea#replyScrollArea {
    background: transparent;
    border: none;
}
QLabel#replyLabel {
    color: #3D2E25;
    font-size: 9.5pt;
    background: transparent;
    padding: 2px 2px;
}
QLineEdit#chatInputEdit {
    background-color: #FFFFFF;
    color: #3D2E25;
    border: 1.5px solid #C4DDF0;
    border-radius: 8px;
    padding: 5px 8px;
    font-size: 9.5pt;
}
QLineEdit#chatInputEdit:focus {
    border: 1.5px solid #5FA8D3;
}
QPushButton#sendButton {
    background-color: #5FA8D3;
    color: #FFFDF9;
    border: none;
    border-radius: 8px;
    padding: 5px 12px;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#sendButton:hover {
    background-color: #4D98C4;
}
QPushButton#sendButton:pressed {
    background-color: #3E84AE;
}
QPushButton#translateButton,
QPushButton#summarizeButton,
QPushButton#systemStatsButton,
QPushButton#screenshotButton,
QPushButton#copyButton {
    background-color: #EDF6FC;
    color: #3B5F7A;
    border: 1px solid #C1DFEF;
    border-radius: 7px;
    padding: 3px 8px;
    font-size: 8.5pt;
    font-weight: 600;
}
QPushButton#translateButton:hover,
QPushButton#summarizeButton:hover,
QPushButton#systemStatsButton:hover,
QPushButton#screenshotButton:hover,
QPushButton#copyButton:hover {
    background-color: #DCEEF9;
    border-color: #7CBCE3;
}
QPushButton#copyButton:disabled {
    background-color: #F4F7FA;
    color: #A2B5C4;
    border-color: #DFEAEF;
}
QPushButton#alertCompleteButton {
    background-color: #5FA8D3;
    color: #FFFDF9;
    border: none;
    border-radius: 8px;
    padding: 4px 11px;
    font-size: 8.5pt;
    font-weight: 700;
}
QPushButton#alertCompleteButton:hover {
    background-color: #4D98C4;
}
QPushButton#alertSnoozeButton {
    background-color: #FFF0D9;
    color: #7A4512;
    border: 1px solid #E5B883;
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 8.5pt;
    font-weight: 600;
}
QPushButton#alertSnoozeButton:hover {
    background-color: #FFE4BF;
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
"""


def _squared_distance_to_rect(point: QPoint, rect: QRect) -> int:
    cx = max(rect.left(), min(point.x(), rect.right()))
    cy = max(rect.top(), min(point.y(), rect.bottom()))
    dx = point.x() - cx
    dy = point.y() - cy
    return dx * dx + dy * dy


class ChatBubble(QWidget):
    """Frameless, always-on-top rounded chat bubble anchored near PetWindow."""

    _BUBBLE_WIDTH: int = 352
    _SHADOW_MARGIN: int = 8
    _ANCHOR_GAP: int = 8
    _MIN_REPLY_HEIGHT: int = 34
    _MAX_REPLY_HEIGHT: int = 170
    _DEFAULT_AUTO_HIDE_MS: int = 10_000
    _XP_BADGE_HIDE_MS: int = 4_500
    _COPY_FEEDBACK_MS: int = 1_500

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

        self._anchor_rect: QRect | None = None
        self._last_reply_text: str = ""
        self._last_clipboard_text: str | None = None
        self._is_thinking: bool = False
        self._active_alert: bool = False
        self._active_alert_todo_id: int | None = None
        self._active_alert_title: str = ""
        self._active_alert_snoozable: bool = False

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if config.pet.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setWindowTitle(f"{config.pet.name} — 對話氣泡")
        self.setFixedWidth(self._BUBBLE_WIDTH)
        self.setStyleSheet(_BUBBLE_STYLESHEET)

        # Build UI hierarchy
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(
            self._SHADOW_MARGIN,
            self._SHADOW_MARGIN,
            self._SHADOW_MARGIN,
            self._SHADOW_MARGIN,
        )
        outer_layout.setSpacing(0)

        self._card = QFrame(self)
        self._card.setObjectName("bubbleCard")
        self._card.setProperty("alertMode", False)
        outer_layout.addWidget(self._card)

        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(8)

        # Header row: pet name, emotion tag, +XP badge, copy button, close button
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(6)

        self._name_label = QLabel(config.pet.name, self._card)
        self._name_label.setObjectName("petNameLabel")
        header_row.addWidget(self._name_label)

        self._emotion_label = QLabel(_EMOTION_LABELS["neutral"], self._card)
        self._emotion_label.setObjectName("emotionBadge")
        header_row.addWidget(self._emotion_label)

        self._xp_label = QLabel("", self._card)
        self._xp_label.setObjectName("xpBadge")
        self._xp_label.hide()
        header_row.addWidget(self._xp_label)

        header_row.addStretch(1)

        self._copy_button = QPushButton("複製", self._card)
        self._copy_button.setObjectName("copyButton")
        self._copy_button.setToolTip("一鍵複製回覆或翻譯結果到剪貼簿")
        self._copy_button.setEnabled(False)
        self._copy_button.clicked.connect(self._on_copy_clicked)
        header_row.addWidget(self._copy_button)

        self._close_button = QPushButton("×", self._card)
        self._close_button.setObjectName("closeButton")
        self._close_button.setToolTip("關閉對話氣泡")
        self._close_button.clicked.connect(self._on_close_clicked)
        header_row.addWidget(self._close_button)

        card_layout.addLayout(header_row)

        # Reply display area (word-wrapping + scrollable)
        self._reply_scroll = QScrollArea(self._card)
        self._reply_scroll.setObjectName("replyScrollArea")
        self._reply_scroll.setWidgetResizable(True)
        self._reply_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._reply_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._reply_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._reply_scroll.setMinimumHeight(self._MIN_REPLY_HEIGHT)
        self._reply_scroll.setMaximumHeight(self._MAX_REPLY_HEIGHT)

        self._reply_label = QLabel(self._reply_scroll)
        self._reply_label.setObjectName("replyLabel")
        self._reply_label.setWordWrap(True)
        self._reply_label.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        self._reply_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._reply_label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        self._reply_scroll.setWidget(self._reply_label)
        card_layout.addWidget(self._reply_scroll)

        # Alert action row (hidden by default; shown only during ALERT mode)
        self._alert_action_row = QWidget(self._card)
        self._alert_action_row.setObjectName("alertActionRow")
        alert_row_layout = QHBoxLayout(self._alert_action_row)
        alert_row_layout.setContentsMargins(0, 0, 0, 0)
        alert_row_layout.setSpacing(8)

        self._alert_complete_button = QPushButton("完成 ✓", self._alert_action_row)
        self._alert_complete_button.setObjectName("alertCompleteButton")
        self._alert_complete_button.clicked.connect(self._on_alert_complete_clicked)
        alert_row_layout.addWidget(self._alert_complete_button)

        self._alert_snooze_button = QPushButton("延後 5 分鐘", self._alert_action_row)
        self._alert_snooze_button.setObjectName("alertSnoozeButton")
        self._alert_snooze_button.clicked.connect(self._on_alert_snooze_clicked)
        self._alert_snooze_button.hide()
        alert_row_layout.addWidget(self._alert_snooze_button)

        alert_row_layout.addStretch(1)
        self._alert_action_row.hide()
        card_layout.addWidget(self._alert_action_row)

        # Input row: QLineEdit + Send button
        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(6)

        self._input_edit = QLineEdit(self._card)
        self._input_edit.setObjectName("chatInputEdit")
        self._input_edit.setPlaceholderText(f"和{config.pet.name}說點什麼...")
        self._input_edit.returnPressed.connect(self._on_submit_clicked)
        self._input_edit.textEdited.connect(self._on_input_edited)
        input_row.addWidget(self._input_edit, stretch=1)

        self._send_button = QPushButton("送出", self._card)
        self._send_button.setObjectName("sendButton")
        self._send_button.clicked.connect(self._on_submit_clicked)
        input_row.addWidget(self._send_button)

        card_layout.addLayout(input_row)

        # Quick action row: Translate clipboard, Summarize clipboard, System stats
        quick_row = QHBoxLayout()
        quick_row.setContentsMargins(0, 0, 0, 0)
        quick_row.setSpacing(6)

        self._translate_button = QPushButton("翻譯剪貼簿", self._card)
        self._translate_button.setObjectName("translateButton")
        self._translate_button.setToolTip(f"請{config.pet.name}讀取並翻譯目前剪貼簿文字")
        self._translate_button.clicked.connect(self._on_translate_clipboard_clicked)
        quick_row.addWidget(self._translate_button)

        self._summarize_button = QPushButton("摘要剪貼簿", self._card)
        self._summarize_button.setObjectName("summarizeButton")
        self._summarize_button.setToolTip(f"請{config.pet.name}摘要目前剪貼簿文字重點")
        self._summarize_button.clicked.connect(self._on_summarize_clipboard_clicked)
        quick_row.addWidget(self._summarize_button)

        self._system_stats_button = QPushButton("系統狀態", self._card)
        self._system_stats_button.setObjectName("systemStatsButton")
        self._system_stats_button.setToolTip("查詢本機 CPU、記憶體與電量狀態")
        self._system_stats_button.clicked.connect(self._on_system_stats_clicked)
        quick_row.addWidget(self._system_stats_button)

        self._screenshot_button = QPushButton("截圖問答", self._card)
        self._screenshot_button.setObjectName("screenshotButton")
        self._screenshot_button.setToolTip(f"框選螢幕區域問{config.pet.name}（報錯／翻譯／圖表）")
        self._screenshot_button.clicked.connect(self._on_screenshot_clicked)
        quick_row.addWidget(self._screenshot_button)

        quick_row.addStretch(1)

        card_layout.addLayout(quick_row)

        # Non-blocking timers
        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self._on_auto_hide_timeout)

        self._xp_hide_timer = QTimer(self)
        self._xp_hide_timer.setSingleShot(True)
        self._xp_hide_timer.timeout.connect(self._xp_label.hide)

        self._copy_feedback_timer = QTimer(self)
        self._copy_feedback_timer.setSingleShot(True)
        self._copy_feedback_timer.timeout.connect(self._reset_copy_button_label)

        self._language: str = _normalize_language(getattr(config.pet, "language", "zh_TW"))
        self._current_emotion_key: str = "neutral"

        # Subscribe to EventBus events
        self._unsubscribers: list[Callable[[], None]] = [
            self._event_bus.subscribe(EventName.OPEN_CHAT_INPUT, self._on_open_chat_input),
            self._event_bus.subscribe(EventName.RADIAL_MENU_OPENED, self._on_radial_menu_opened),
            self._event_bus.subscribe(EventName.OPEN_TODO_BUBBLE, self._on_radial_menu_opened),
            self._event_bus.subscribe(EventName.PET_CLICKED, self._on_pet_clicked),
            self._event_bus.subscribe(EventName.PET_DOUBLE_CLICKED, self._on_pet_double_clicked),
            self._event_bus.subscribe(EventName.SHOW_REPLY, self._on_show_reply),
            self._event_bus.subscribe(EventName.ALERT, self._on_alert),
            self._event_bus.subscribe(EventName.AI_THINKING, self._on_ai_thinking),
            self._event_bus.subscribe(EventName.LANGUAGE_CHANGED, self._on_language_changed),
        ]

        self._apply_language()
        self._fit_bubble_size()

    # ------------------------------------------------------------------
    # Properties for clean inspection & testing
    # ------------------------------------------------------------------

    @property
    def reply_text(self) -> str:
        return self._reply_label.text()

    @property
    def emotion_text(self) -> str:
        return self._emotion_label.text()

    @property
    def xp_badge_text(self) -> str:
        return self._xp_label.text()

    @property
    def is_thinking(self) -> bool:
        return self._is_thinking

    @property
    def input_edit(self) -> QLineEdit:
        return self._input_edit

    @property
    def copy_button(self) -> QPushButton:
        return self._copy_button

    @property
    def send_button(self) -> QPushButton:
        return self._send_button

    @property
    def translate_button(self) -> QPushButton:
        return self._translate_button

    @property
    def summarize_button(self) -> QPushButton:
        return self._summarize_button

    @property
    def system_stats_button(self) -> QPushButton:
        return self._system_stats_button

    @property
    def screenshot_button(self) -> QPushButton:
        return self._screenshot_button

    @property
    def alert_action_row(self) -> QWidget:
        return self._alert_action_row

    @property
    def alert_complete_button(self) -> QPushButton:
        return self._alert_complete_button

    @property
    def alert_snooze_button(self) -> QPushButton:
        return self._alert_snooze_button

    @property
    def language(self) -> str:
        return self._language

    def _t(self, key: str, **kwargs: Any) -> str:
        strings = _BUBBLE_I18N.get(self._language, _BUBBLE_I18N["zh_TW"])
        template = strings.get(key, _BUBBLE_I18N["zh_TW"].get(key, key))
        return template.format(**kwargs) if kwargs else template

    def set_language(self, language: str) -> str:
        """Switch chat bubble labels, placeholders, and emotion tags to `zh_TW` or `en`."""
        self._language = _normalize_language(language)
        if not self._cleaned_up:
            self._apply_language()
        return self._language

    def update_config(self, config: AppConfig) -> None:
        """Apply updated pet name at runtime."""
        self._config = config
        if not self._cleaned_up:
            self._name_label.setText(config.pet.name)
            self._apply_language()

    def _apply_language(self) -> None:
        name = self._config.pet.name
        self.setWindowTitle(self._t("window_title", name=name))
        self._set_emotion(self._current_emotion_key)
        if not self._copy_feedback_timer.isActive():
            self._copy_button.setText(self._t("copy"))
        self._copy_button.setToolTip(self._t("copy_tooltip"))
        self._close_button.setToolTip(self._t("close_tooltip"))
        self._alert_complete_button.setText(self._t("alert_complete"))
        self._alert_snooze_button.setText(self._t("alert_snooze"))
        self._input_edit.setPlaceholderText(self._t("input_placeholder", name=name))
        self._send_button.setText(self._t("send"))
        self._translate_button.setText(self._t("translate"))
        self._translate_button.setToolTip(self._t("translate_tooltip", name=name))
        self._summarize_button.setText(self._t("summarize"))
        self._summarize_button.setToolTip(self._t("summarize_tooltip", name=name))
        self._system_stats_button.setText(self._t("system_stats"))
        self._system_stats_button.setToolTip(self._t("system_stats_tooltip"))
        self._screenshot_button.setText(self._t("screenshot"))
        self._screenshot_button.setToolTip(self._t("screenshot_tooltip", name=name))

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def open_input(self) -> None:
        """Show the chat bubble, position near the pet, and focus the input box."""
        if self._cleaned_up:
            return
        self._auto_hide_timer.stop()
        if not self._reply_label.text().strip():
            self._clear_alert_state()
            self._set_emotion("neutral")
            self._reply_label.setText(self._t("welcome_greeting", name=self._config.pet.name))
        self._fit_bubble_size()
        if self._anchor_rect is not None:
            self.reposition_near(self._anchor_rect)
        self.show()
        self.raise_()
        self.activateWindow()
        self._input_edit.setFocus()

    def show_reply(self, payload: ShowReplyPayload | Any) -> None:
        """Render a pet reply, emotion badge, optional +XP badge, and copy button."""
        if self._cleaned_up:
            return

        if isinstance(payload, ShowReplyPayload):
            reply = payload.reply
            emotion = payload.emotion
            xp_delta = payload.xp_delta
            clipboard_text = getattr(payload, "clipboard_text", None)
        elif isinstance(payload, dict):
            reply = str(payload.get("reply", ""))
            emotion = str(payload.get("emotion", "neutral"))
            xp_delta = int(payload.get("xp_delta", 0) or 0)
            clipboard_text = payload.get("clipboard_text")
        else:
            reply = str(getattr(payload, "reply", payload or ""))
            emotion = str(getattr(payload, "emotion", "neutral"))
            xp_delta = int(getattr(payload, "xp_delta", 0) or 0)
            clipboard_text = getattr(payload, "clipboard_text", None)

        self._is_thinking = False
        self._clear_alert_state()

        self._last_reply_text = reply
        self._last_clipboard_text = (
            str(clipboard_text) if clipboard_text is not None and str(clipboard_text) else None
        )
        self._reply_label.setText(reply)
        self._set_emotion(emotion)

        copyable = bool(self._last_clipboard_text or self._last_reply_text.strip())
        self._copy_button.setEnabled(copyable)
        self._reset_copy_button_label()

        if xp_delta > 0:
            self._xp_label.setText(f"+{xp_delta} XP")
            self._xp_label.show()
            self._xp_hide_timer.start(self._XP_BADGE_HIDE_MS)
        else:
            self._xp_hide_timer.stop()
            self._xp_label.setText("")
            self._xp_label.hide()

        self._fit_bubble_size()
        if self._anchor_rect is not None:
            self.reposition_near(self._anchor_rect)
        self.show()
        self.raise_()

        if not self._input_edit.hasFocus() and not self._input_edit.text().strip():
            self._auto_hide_timer.start(self._DEFAULT_AUTO_HIDE_MS)
        else:
            self._auto_hide_timer.stop()

    def submit_text(self, text: str, *, quick_action: str | None = None) -> bool:
        """Emit USER_MESSAGE for non-empty user input and show thinking state."""
        if self._cleaned_up:
            return False
        cleaned = text.strip()
        if not cleaned:
            return False

        self._input_edit.clear()
        self._show_thinking_state()
        self._event_bus.emit_nowait(
            EventName.USER_MESSAGE,
            UserMessagePayload(text=cleaned, quick_action=quick_action),
        )
        return True

    def copy_last_reply(self) -> str:
        """Copy clipboard_text (if provided) or reply text to QApplication clipboard."""
        target = self._last_clipboard_text if self._last_clipboard_text else self._last_reply_text
        if not target:
            return ""
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(target)
        self._copy_button.setText(self._t("copied"))
        self._copy_feedback_timer.start(self._COPY_FEEDBACK_MS)
        return target

    def reposition_near(self, anchor_rect: QRect) -> None:
        """Position bubble near pet anchor_rect while clamping strictly inside screen bounds."""
        self._anchor_rect = QRect(anchor_rect)
        screen = self._select_target_screen(self._anchor_rect.center())
        w = self.width()
        h = self.height()

        if screen is None:
            x = self._anchor_rect.center().x() - w // 2
            y = self._anchor_rect.top() - h - self._ANCHOR_GAP
            self.move(x, y)
            return

        avail = screen.availableGeometry()
        gap = self._ANCHOR_GAP
        avail_right = avail.left() + avail.width()
        avail_bottom = avail.top() + avail.height()

        # Preferred: centered above the pet
        cand_x = self._anchor_rect.center().x() - w // 2
        cand_y = self._anchor_rect.top() - h - gap

        if cand_y < avail.top():
            # Try right side of the pet
            if self._anchor_rect.right() + gap + w <= avail_right:
                cand_x = self._anchor_rect.right() + gap
                cand_y = self._anchor_rect.center().y() - h // 2
            # Else try left side of the pet
            elif self._anchor_rect.left() - gap - w >= avail.left():
                cand_x = self._anchor_rect.left() - gap - w
                cand_y = self._anchor_rect.center().y() - h // 2
            # Else place below the pet
            else:
                cand_x = self._anchor_rect.center().x() - w // 2
                cand_y = self._anchor_rect.bottom() + gap

        min_x = avail.left()
        min_y = avail.top()
        max_x = max(min_x, avail_right - w)
        max_y = max(min_y, avail_bottom - h)

        clamped_x = max(min_x, min(cand_x, max_x))
        clamped_y = max(min_y, min(cand_y, max_y))
        self.move(clamped_x, clamped_y)

    def cleanup(self) -> None:
        """Stop all internal timers, unsubscribe EventBus handlers, and hide bubble."""
        if self._cleaned_up:
            return
        self._cleaned_up = True

        self._auto_hide_timer.stop()
        self._xp_hide_timer.stop()
        self._copy_feedback_timer.stop()

        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()
        self.hide()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _clear_alert_state(self) -> None:
        self._active_alert = False
        self._active_alert_todo_id = None
        self._active_alert_title = ""
        self._active_alert_snoozable = False
        self._alert_action_row.hide()
        self._alert_snooze_button.hide()
        self._set_alert_mode(False)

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

    def _set_emotion(self, emotion: str) -> None:
        key = (emotion or "neutral").strip().lower()
        self._current_emotion_key = key
        labels = _EMOTION_LABELS_BY_LANG.get(self._language, _EMOTION_LABELS)
        self._emotion_label.setText(labels.get(key, key))

    def _set_alert_mode(self, enabled: bool) -> None:
        if bool(self._card.property("alertMode")) != enabled:
            self._card.setProperty("alertMode", enabled)
            style = self._card.style()
            if style is not None:
                style.unpolish(self._card)
                style.polish(self._card)

    def _fit_bubble_size(self) -> None:
        inner_width = self._BUBBLE_WIDTH - (self._SHADOW_MARGIN * 2) - 28
        text_height = self._reply_label.heightForWidth(max(120, inner_width))
        if text_height <= 0:
            text_height = self._reply_label.sizeHint().height()
        clamped_h = max(self._MIN_REPLY_HEIGHT, min(self._MAX_REPLY_HEIGHT, text_height + 10))
        self._reply_scroll.setFixedHeight(clamped_h)
        self.adjustSize()

    def _show_thinking_state(self, hint: str | None = None) -> None:
        self._is_thinking = True
        self._clear_alert_state()
        self._auto_hide_timer.stop()
        self._xp_hide_timer.stop()
        self._xp_label.hide()
        self._set_emotion("thinking")
        thinking_text = (
            hint.strip()
            if hint and hint.strip()
            else self._t("thinking_default", name=self._config.pet.name)
        )
        self._reply_label.setText(thinking_text)
        self._fit_bubble_size()
        if self._anchor_rect is not None:
            self.reposition_near(self._anchor_rect)
        self.show()
        self.raise_()

    def _reset_copy_button_label(self) -> None:
        self._copy_feedback_timer.stop()
        self._copy_button.setText(self._t("copy"))

    # ------------------------------------------------------------------
    # UI slots
    # ------------------------------------------------------------------

    def _on_submit_clicked(self) -> None:
        self.submit_text(self._input_edit.text())

    def _on_translate_clipboard_clicked(self) -> None:
        self.submit_text(self._t("prompt_translate"), quick_action="translate_clipboard")

    def _on_summarize_clipboard_clicked(self) -> None:
        self.submit_text(self._t("prompt_summarize"), quick_action="summarize_clipboard")

    def _on_system_stats_clicked(self) -> None:
        self.submit_text(self._t("prompt_system_stats"), quick_action="system_stats")

    def _on_screenshot_clicked(self) -> None:
        if self._cleaned_up:
            return
        self._auto_hide_timer.stop()
        self.hide()
        self._event_bus.emit_nowait(EventName.REQUEST_SCREENSHOT, None)

    def _on_copy_clicked(self) -> None:
        self.copy_last_reply()

    def _on_alert_complete_clicked(self) -> None:
        if self._cleaned_up:
            return
        self._auto_hide_timer.stop()
        todo_id = self._active_alert_todo_id
        self._clear_alert_state()
        self.hide()
        if todo_id is not None:
            self._event_bus.emit_nowait(
                EventName.COMPLETE_TODO,
                TodoActionPayload(todo_id=int(todo_id)),
            )
        self._event_bus.emit_nowait(EventName.ALERT_DISMISSED, None)

    def _on_alert_snooze_clicked(self) -> None:
        if self._cleaned_up:
            return
        self._auto_hide_timer.stop()
        todo_id = self._active_alert_todo_id
        title = self._active_alert_title
        self._clear_alert_state()
        self.hide()
        if todo_id is not None:
            self._event_bus.emit_nowait(
                EventName.SNOOZE_TODO,
                SnoozeTodoPayload(todo_id=int(todo_id), minutes=5, title=title),
            )
        self._event_bus.emit_nowait(EventName.ALERT_DISMISSED, None)

    def _on_close_clicked(self) -> None:
        self._auto_hide_timer.stop()
        was_alert = self._active_alert
        self._clear_alert_state()
        self.hide()
        if was_alert:
            self._event_bus.emit_nowait(EventName.ALERT_DISMISSED, None)

    def _on_input_edited(self, _text: str) -> None:
        self._auto_hide_timer.stop()

    def _on_auto_hide_timeout(self) -> None:
        if self._cleaned_up or self._is_thinking:
            return
        if self._input_edit.hasFocus() or self._input_edit.text().strip():
            return
        was_alert = self._active_alert
        self._clear_alert_state()
        self.hide()
        if was_alert:
            self._event_bus.emit_nowait(EventName.ALERT_DISMISSED, None)

    # ------------------------------------------------------------------
    # EventBus handlers
    # ------------------------------------------------------------------

    def _on_open_chat_input(self, _payload: Any) -> None:
        self.open_input()

    def _on_radial_menu_opened(self, _payload: Any) -> None:
        if self._cleaned_up:
            return
        self._auto_hide_timer.stop()
        if self.isVisible():
            self.hide()

    def _on_pet_clicked(self, _payload: Any) -> None:
        self.open_input()

    def _on_pet_double_clicked(self, _payload: Any) -> None:
        self.open_input()

    def _on_show_reply(self, payload: Any) -> None:
        self.show_reply(payload)

    def _on_alert(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, AlertPayload):
            title = payload.title
            message = payload.message
            duration_s = payload.duration_s
            todo_id = getattr(payload, "todo_id", None)
            snoozable = bool(getattr(payload, "snoozable", False))
        elif isinstance(payload, dict):
            title = str(payload.get("title", "提醒"))
            message = str(payload.get("message", ""))
            duration_s = payload.get("duration_s", 8.0)
            todo_id = payload.get("todo_id")
            snoozable = bool(payload.get("snoozable", False))
        else:
            title = str(getattr(payload, "title", "提醒"))
            message = str(getattr(payload, "message", payload or ""))
            duration_s = getattr(payload, "duration_s", 8.0)
            todo_id = getattr(payload, "todo_id", None)
            snoozable = bool(getattr(payload, "snoozable", False))

        self._is_thinking = False
        self._active_alert = True
        self._active_alert_todo_id = int(todo_id) if todo_id is not None else None
        self._active_alert_title = title
        self._active_alert_snoozable = bool(snoozable and self._active_alert_todo_id is not None)
        self._set_alert_mode(True)
        self._set_emotion("alert")
        self._xp_hide_timer.stop()
        self._xp_label.hide()

        self._alert_complete_button.show()
        self._alert_snooze_button.setVisible(self._active_alert_snoozable)
        self._alert_action_row.show()

        combined = f"【{title}】\n{message}" if title and message else (title or message)
        self._last_reply_text = combined
        self._last_clipboard_text = None
        self._reply_label.setText(combined)
        self._copy_button.setEnabled(bool(combined.strip()))
        self._reset_copy_button_label()

        self._fit_bubble_size()
        if self._anchor_rect is not None:
            self.reposition_near(self._anchor_rect)
        self.show()
        self.raise_()

        if duration_s is not None and float(duration_s) > 0:
            if not self._input_edit.hasFocus() and not self._input_edit.text().strip():
                self._auto_hide_timer.start(max(1000, int(float(duration_s) * 1000)))
        else:
            self._auto_hide_timer.stop()

    def _on_ai_thinking(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        hint: str | None = None
        if isinstance(payload, str):
            hint = payload
        elif isinstance(payload, dict) and payload.get("message"):
            hint = str(payload["message"])
        elif hasattr(payload, "message") and getattr(payload, "message"):
            hint = str(getattr(payload, "message"))
        self._show_thinking_state(hint)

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

    # ------------------------------------------------------------------
    # Qt event overrides
    # ------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        card_rect = QRectF(self._card.geometry())
        painter.setPen(Qt.PenStyle.NoPen)
        for offset, alpha in ((4.0, 13), (2.5, 20), (1.0, 26)):
            shadow_rect = card_rect.adjusted(-offset + 1.0, -offset + 2.0, offset + 1.0, offset + 2.5)
            painter.setBrush(QColor(61, 46, 37, alpha))
            painter.drawRoundedRect(shadow_rect, 16.0, 16.0)
        painter.end()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._on_close_clicked()
            event.accept()
            return
        super().keyPressEvent(event)


__all__ = ["ChatBubble"]
