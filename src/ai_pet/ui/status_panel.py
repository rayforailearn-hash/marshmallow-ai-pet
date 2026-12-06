"""Compact Marshmallow companion status panel shell composing modular tab widgets."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ai_pet.config import AppConfig
from ai_pet.core.event_bus import (
    AccessoriesUpdatedPayload,
    CreateTodoPayload,
    DailyQuestsPayload,
    DailySummaryPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    LanguageChangedPayload,
    LevelUpPayload,
    MemoriesLoadedPayload,
    MemoryItemView,
    MuteChangedPayload,
    PetPettedPayload,
    PomodoroPayload,
    SkinChangedPayload,
    StatsUpdatedPayload,
    TodoItemView,
    TodosUpdatedPayload,
    TogglePayload,
    VolumePayload,
    extract_language_payload,
    normalize_language,
)
from ai_pet.ui.panels import (
    MemoriesTabWidget,
    NotesTabWidget,
    WardrobeQuestsTabWidget,
)
from ai_pet.ui.style_helpers import (
    build_input_controls_qss,
    build_marshmallow_base_qss,
    translate_text,
)
from ai_pet.ui.todo_reminder_widget import TodoReminderWidget

_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "window_title": "{name} — 伴侶狀態面板",
        "lang_button": "🌐 EN",
        "lang_tooltip": "切換介面語言（繁體中文 / English）",
        "mute_on": "🔇 已靜音",
        "mute_off": "🔊 音效",
        "volume_tooltip": "調整互動與提醒音效音量",
        "tab_status": "狀態與待辦",
        "tab_notes": "快速筆記",
        "tab_memories": "長期記憶",
        "tab_wardrobe": "衣櫥與任務",
        "xp_label": "經驗值 XP",
        "energy_label": "體力 Energy",
        "mood_label": "心情 Mood",
        "affinity_label": "親密度 Affinity",
        "traits_title": "性格傾向",
        "trait_coder": "極客 Coder: {val}",
        "trait_scholar": "學者 Scholar: {val}",
        "trait_organizer": "效率控 Organizer: {val}",
        "pet_button": "摸頭",
        "feed_button": "餵小餅乾",
        "pomodoro_start": "開始 {mins} 分鐘番茄鐘",
        "pomodoro_duration": "專注時長",
        "pomodoro_spin_suffix": " 分",
        "pomodoro_preset": "{mins}分",
        "pomodoro_default_title": "專注番茄鐘",
        "pomodoro_finishing": "🍅 「{title}」即將完成！",
        "pomodoro_countdown": "🍅 專注中：{title} — 剩餘 {mm:02d}:{ss:02d}",
        "level_up_banner": "恭喜！{name} 升到 Lv. {level} 囉！",
        "todo_title": "待辦與提醒",
        "delete_selected": "刪除選取",
        "skin_storybook": "🎨 繪本風",
        "skin_flocked_3d": "🧸 3D 植絨",
        "skin_tooltip": "一鍵切換外觀皮膚（繪本水彩博美 ↔ 3D 植絨公仔博美）",
        "default_title": "軟綿小奶球",
        "streak_summary": "🔥 連續 {streak} 天 ｜ 🍅 今日 {pomos} 顆（{mins} 分）｜ ✨ 互動 {interactions} 次",
        "badge_coder": "💻 極客",
        "badge_scholar": "📚 學者",
        "badge_organizer": "🗓️ 效率控",
        "badge_affinity": "💛 摯友",
        "badge_veteran": "⭐ 資深夥伴",
        "no_badges": "多互動解鎖性格徽章 ✨",
    },
    "en": {
        "window_title": "{name} — Companion Status",
        "lang_button": "🌐 中文",
        "lang_tooltip": "Switch interface language (English / 繁體中文)",
        "mute_on": "🔇 Muted",
        "mute_off": "🔊 Sound",
        "volume_tooltip": "Adjust interaction & alert sound volume",
        "tab_status": "Status & Todos",
        "tab_notes": "Quick Notes",
        "tab_memories": "Memories",
        "tab_wardrobe": "Wardrobe & Quests",
        "xp_label": "XP",
        "energy_label": "Energy",
        "mood_label": "Mood",
        "affinity_label": "Affinity",
        "traits_title": "Personality Traits",
        "trait_coder": "Coder: {val}",
        "trait_scholar": "Scholar: {val}",
        "trait_organizer": "Organizer: {val}",
        "pet_button": "Pet",
        "feed_button": "Feed Cookie",
        "pomodoro_start": "Start {mins}m Pomodoro",
        "pomodoro_duration": "Focus",
        "pomodoro_spin_suffix": " min",
        "pomodoro_preset": "{mins}m",
        "pomodoro_default_title": "Focus Pomodoro",
        "pomodoro_finishing": '🍅 "{title}" finishing soon!',
        "pomodoro_countdown": "🍅 Focusing: {title} — {mm:02d}:{ss:02d} left",
        "level_up_banner": "Yay! {name} reached Lv. {level}!",
        "todo_title": "Todos & Reminders",
        "delete_selected": "Delete",
        "skin_storybook": "🎨 Storybook",
        "skin_flocked_3d": "🧸 3D Flocked",
        "skin_tooltip": "One-click skin switch (Storybook ↔ 3D Flocked Pomeranian)",
        "default_title": "Fluffy Cloud Pup",
        "streak_summary": "🔥 {streak}d Streak | 🍅 {pomos} Pomodoros ({mins}m) | ✨ {interactions} Acts",
        "badge_coder": "💻 Coder",
        "badge_scholar": "📚 Scholar",
        "badge_organizer": "🗓️ Organizer",
        "badge_affinity": "💛 Bestie",
        "badge_veteran": "⭐ Veteran",
        "no_badges": "Interact more to unlock badges ✨",
    },
}

_PANEL_STYLESHEET = """
QWidget#statusPanel {
    background-color: #FFFDF9;
    color: #3D2E25;
}
QLabel#petTitleLabel {
    color: #3D2E25;
    font-size: 13pt;
    font-weight: 700;
}
QLabel#levelBadge {
    background-color: #5FA8D3;
    color: #FFFDF9;
    border-radius: 9px;
    padding: 2px 10px;
    font-size: 9.5pt;
    font-weight: 700;
}
QLabel#levelUpBanner {
    background-color: #FFF2C9;
    color: #7A4B00;
    border: 1px solid #E6B95E;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 9pt;
    font-weight: 700;
}
QLabel#pomodoroBanner {
    background-color: #FFEFE2;
    color: #A44417;
    border: 1px solid #E6A074;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 9.5pt;
    font-weight: 700;
}
QLabel#milestoneTitleLabel {
    color: #6B4F37;
    font-size: 8.5pt;
    font-weight: 700;
}
QLabel#badgesLabel {
    color: #4A6B82;
    font-size: 8pt;
    font-weight: 600;
}
QLabel#dailySummaryLabel {
    background-color: #FFF7E8;
    color: #7A4B16;
    border: 1px solid #EBD0A0;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 8.5pt;
    font-weight: 600;
}
QLabel#statLabel, QLabel#affinityLabel, QLabel#volumeLabel, QLabel#reminderLabel {
    color: #5A4638;
    font-size: 9pt;
    font-weight: 600;
}
QLabel#notesNoticeLabel {
    color: #7A5C43;
    background-color: #F4F9FD;
    border: 1px solid #D4E6F2;
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 8.5pt;
}
QLabel#traitBadge {
    background-color: #EDF6FC;
    color: #3B5F7A;
    border: 1px solid #C1DFEF;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 8.5pt;
    font-weight: 600;
}
QTabWidget#statusTabs::pane {
    border: none;
    background: transparent;
}
QProgressBar {
    background-color: #F1F6FA;
    border: 1px solid #CDE0EE;
    border-radius: 7px;
    text-align: center;
    color: #3D2E25;
    font-size: 8.5pt;
    font-weight: 600;
    min-height: 18px;
}
QProgressBar#xpBar::chunk {
    background-color: #7CBCE3;
    border-radius: 6px;
}
QProgressBar#energyBar::chunk {
    background-color: #78BC7E;
    border-radius: 6px;
}
QProgressBar#moodBar::chunk {
    background-color: #F49CA4;
    border-radius: 6px;
}
QPushButton#muteButton:checked {
    background-color: #FCEBE8;
    color: #9A4133;
    border-color: #E7B2A8;
}
QLineEdit#todoInput, QLineEdit#memorySearchInput, QLineEdit#memoryInput, QSpinBox#pomodoroSpin, QSpinBox#memoryImportanceSpin, QComboBox#notesCombo, QComboBox#memoryCategoryCombo, QDateTimeEdit#todoReminderDt {
    background-color: #FFFFFF;
    color: #3D2E25;
    border: 1.5px solid #C4DDF0;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 9pt;
}
QLineEdit#todoInput:focus, QLineEdit#memorySearchInput:focus, QLineEdit#memoryInput:focus, QSpinBox#pomodoroSpin:focus, QSpinBox#memoryImportanceSpin:focus, QComboBox#notesCombo:focus, QComboBox#memoryCategoryCombo:focus, QDateTimeEdit#todoReminderDt:focus {
    border-color: #5FA8D3;
}
QSlider#volumeSlider::groove:horizontal {
    height: 6px;
    background: #DFEEF8;
    border-radius: 3px;
}
QSlider#volumeSlider::sub-page:horizontal {
    background: #7CBCE3;
    border-radius: 3px;
}
QSlider#volumeSlider::handle:horizontal {
    background: #5FA8D3;
    border: 1.5px solid #FFFDF9;
    width: 14px;
    height: 14px;
    margin: -4px 0;
    border-radius: 7px;
}
QListWidget#todoList, QListWidget#memoryList, QPlainTextEdit#notesViewer {
    background-color: #FFFDF9;
    border: 1px solid #D4E6F2;
    border-radius: 8px;
    padding: 4px;
    font-size: 9pt;
    color: #3D2E25;
}
QListWidget#todoList::item, QListWidget#memoryList::item {
    padding: 4px 6px;
    border-radius: 6px;
}
QListWidget#todoList::item:hover, QListWidget#memoryList::item:hover {
    background-color: #EDF6FC;
}
QListWidget#todoList::item:selected, QListWidget#memoryList::item:selected {
    background-color: #D7ECF9;
    color: #2B485E;
}
QLabel#wardrobeSubtitle {
    color: #7A6454;
    font-size: 8.5pt;
}
QPushButton#accessoryButton {
    background-color: #F4F9FD;
    color: #3D2E25;
    border: 1.5px solid #C6DFEE;
    border-radius: 10px;
    padding: 7px 10px;
    font-size: 8.8pt;
    font-weight: 600;
    text-align: left;
}
QPushButton#accessoryButton:hover:enabled {
    background-color: #E3F2FB;
    border-color: #5FA8D3;
}
QPushButton#accessoryButton:checked {
    background-color: #E2F4FF;
    color: #1F5B7F;
    border: 2px solid #5FA8D3;
}
QPushButton#accessoryButton:disabled {
    background-color: #F6F5F3;
    color: #9A8F86;
    border: 1px dashed #D7CFC8;
}
QLabel#questProgressBadge {
    background-color: #EDF6FC;
    color: #3B5F7A;
    border: 1px solid #C1DFEF;
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 8.5pt;
    font-weight: 700;
}
QLabel#questRowLabel {
    background-color: #FFFDF9;
    color: #4A372B;
    border: 1px solid #DFECF4;
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 9pt;
    font-weight: 600;
}
QLabel#questRowLabel[completed="true"] {
    background-color: #EEF9F0;
    color: #276738;
    border-color: #A8DDB2;
}
QPushButton#questRewardButton {
    background-color: #F4A640;
    color: #FFFDF9;
    border: none;
    border-radius: 9px;
    padding: 8px 12px;
    font-size: 9.2pt;
    font-weight: 700;
}
QPushButton#questRewardButton:hover:enabled {
    background-color: #E5942B;
}
QPushButton#questRewardButton:disabled {
    background-color: #F2EFEA;
    color: #8C7D70;
    border: 1px solid #DFD7CE;
}
"""


class StatusPanel(QWidget):
    """Companion nurturing status window with audio bar, Pomodoro, todos, notes, memories & wardrobe."""

    _LEVEL_UP_BANNER_MS: int = 5_000
    _NOTES_TAB_INDEX: int = 1
    _MEMORIES_TAB_INDEX: int = 2
    _WARDROBE_TAB_INDEX: int = 3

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
        self._last_stats: StatsUpdatedPayload | None = None
        self._last_traits: tuple[int, int, int] = (0, 0, 0)
        self._active_pomodoro_title: str = ""
        self._active_pomodoro_due: datetime | None = None
        self._language: str = normalize_language(getattr(config.pet, "language", "zh_TW"))
        raw_skin = str(getattr(config.pet, "skin", "storybook")).strip().lower()
        self._skin: str = "flocked_3d" if raw_skin == "flocked_3d" else "storybook"
        self._title_zh: str = ""
        self._title_en: str = ""
        self._badges: tuple[str, ...] = ()
        self._last_daily_summary: DailySummaryPayload = DailySummaryPayload()

        sound_cfg = getattr(config, "sound", None)
        self._muted: bool = bool(getattr(sound_cfg, "muted", False))
        initial_volume = float(getattr(sound_cfg, "volume", 0.7))
        self._volume: float = max(0.0, min(1.0, initial_volume))

        default_pomo_mins = max(
            1,
            min(1440, int(getattr(config.assistant, "default_pomodoro_minutes", 25))),
        )
        raw_presets = getattr(config.assistant, "pomodoro_presets", [15, 25, 45])
        presets = [int(v) for v in raw_presets if 1 <= int(v) <= 1440] or [15, 25, 45]

        self.setObjectName("statusPanel")
        self.setWindowFlags(Qt.WindowType.Window)
        self.setMinimumSize(400, 520)
        self.resize(430, 590)
        self.setStyleSheet(
            build_marshmallow_base_qss() + _PANEL_STYLESHEET + build_input_controls_qss()
        )

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(14, 14, 14, 14)
        root_layout.setSpacing(10)

        # Header Card
        root_layout.addWidget(self._build_header_card(config.pet.name))

        # Tabs
        self._tab_widget = QTabWidget(self)
        self._tab_widget.setObjectName("statusTabs")
        self._tab_widget.currentChanged.connect(self._on_tab_changed)

        self._tab_widget.addTab(
            self._build_status_tab(default_pomo_mins, presets),
            "",
        )

        self._notes_tab = NotesTabWidget(
            event_bus, language=self._language, parent=self._tab_widget
        )
        self._tab_widget.addTab(self._notes_tab, "")

        self._memories_tab = MemoriesTabWidget(
            event_bus, language=self._language, parent=self._tab_widget
        )
        self._tab_widget.addTab(self._memories_tab, "")

        self._wardrobe_tab = WardrobeQuestsTabWidget(
            event_bus, language=self._language, parent=self._tab_widget
        )
        self._tab_widget.addTab(self._wardrobe_tab, "")

        root_layout.addWidget(self._tab_widget, 1)

        # Timers
        self._level_up_timer = QTimer(self)
        self._level_up_timer.setSingleShot(True)
        self._level_up_timer.timeout.connect(self._level_up_banner.hide)

        self._pomodoro_timer = QTimer(self)
        self._pomodoro_timer.setInterval(1_000)
        self._pomodoro_timer.timeout.connect(self._update_pomodoro_countdown)

        # EventBus Subscriptions
        self._unsubscribers: list[Callable[[], None]] = [
            self._event_bus.subscribe(EventName.OPEN_STATUS_PANEL, self._on_open_status_panel),
            self._event_bus.subscribe(EventName.STATS_UPDATED, self._on_stats_updated),
            self._event_bus.subscribe(EventName.TODOS_UPDATED, self._on_todos_updated),
            self._event_bus.subscribe(EventName.LEVEL_UP, self._on_level_up),
            self._event_bus.subscribe(EventName.POMODORO_STARTED, self._on_pomodoro_started),
            self._event_bus.subscribe(EventName.POMODORO_COMPLETED, self._on_pomodoro_completed),
            self._event_bus.subscribe(EventName.NOTES_LOADED, self._on_notes_loaded),
            self._event_bus.subscribe(EventName.MEMORIES_LOADED, self._on_memories_loaded),
            self._event_bus.subscribe(EventName.MUTE_CHANGED, self._on_mute_changed),
            self._event_bus.subscribe(EventName.VOLUME_CHANGED, self._on_volume_changed),
            self._event_bus.subscribe(EventName.LANGUAGE_CHANGED, self._on_language_changed),
            self._event_bus.subscribe(EventName.SKIN_CHANGED, self._on_skin_changed),
            self._event_bus.subscribe(
                EventName.DAILY_SUMMARY_UPDATED, self._on_daily_summary_updated
            ),
            self._event_bus.subscribe(
                EventName.ACCESSORIES_UPDATED, self._on_accessories_updated
            ),
            self._event_bus.subscribe(
                EventName.DAILY_QUESTS_UPDATED, self._on_daily_quests_updated
            ),
        ]

        self._apply_language()

    # ------------------------------------------------------------------
    # Layout builders
    # ------------------------------------------------------------------

    def _build_header_card(self, pet_name: str) -> QFrame:
        header_card = QFrame(self)
        header_card.setObjectName("sectionCard")
        header_vbox = QVBoxLayout(header_card)
        header_vbox.setContentsMargins(12, 10, 12, 10)
        header_vbox.setSpacing(6)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        self._name_label = QLabel(pet_name, header_card)
        self._name_label.setObjectName("petTitleLabel")
        header_row.addWidget(self._name_label)
        header_row.addStretch(1)

        self._level_label = QLabel("Lv. 1", header_card)
        self._level_label.setObjectName("levelBadge")
        header_row.addWidget(self._level_label)

        self._skin_button = QPushButton(header_card)
        self._skin_button.setObjectName("presetButton")
        self._skin_button.clicked.connect(self._on_skin_clicked)
        header_row.addWidget(self._skin_button)

        self._language_button = QPushButton(header_card)
        self._language_button.setObjectName("presetButton")
        self._language_button.clicked.connect(self._on_language_clicked)
        header_row.addWidget(self._language_button)
        header_vbox.addLayout(header_row)

        milestone_row = QHBoxLayout()
        milestone_row.setContentsMargins(0, 0, 0, 0)
        milestone_row.setSpacing(6)
        self._milestone_title_label = QLabel("", header_card)
        self._milestone_title_label.setObjectName("milestoneTitleLabel")
        milestone_row.addWidget(self._milestone_title_label)

        self._badges_label = QLabel("", header_card)
        self._badges_label.setObjectName("badgesLabel")
        self._badges_label.setWordWrap(True)
        milestone_row.addWidget(self._badges_label, 1)
        header_vbox.addLayout(milestone_row)

        self._daily_summary_label = QLabel("", header_card)
        self._daily_summary_label.setObjectName("dailySummaryLabel")
        self._daily_summary_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_vbox.addWidget(self._daily_summary_label)

        audio_row = QHBoxLayout()
        audio_row.setContentsMargins(0, 0, 0, 0)
        audio_row.setSpacing(8)

        self._mute_button = QPushButton(header_card)
        self._mute_button.setObjectName("muteButton")
        self._mute_button.setCheckable(True)
        self._mute_button.setChecked(self._muted)
        self._mute_button.clicked.connect(self._on_mute_clicked)
        audio_row.addWidget(self._mute_button)

        self._volume_slider = QSlider(Qt.Orientation.Horizontal, header_card)
        self._volume_slider.setObjectName("volumeSlider")
        self._volume_slider.setRange(0, 100)
        self._volume_slider.setValue(int(round(self._volume * 100)))
        self._volume_slider.valueChanged.connect(self._on_volume_slider_changed)
        audio_row.addWidget(self._volume_slider, 1)

        self._volume_label = QLabel(f"{int(round(self._volume * 100))}%", header_card)
        self._volume_label.setObjectName("volumeLabel")
        self._volume_label.setMinimumWidth(34)
        self._volume_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        audio_row.addWidget(self._volume_label)
        header_vbox.addLayout(audio_row)

        self._level_up_banner = QLabel("", header_card)
        self._level_up_banner.setObjectName("levelUpBanner")
        self._level_up_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._level_up_banner.hide()
        header_vbox.addWidget(self._level_up_banner)

        self._pomodoro_banner = QLabel("", header_card)
        self._pomodoro_banner.setObjectName("pomodoroBanner")
        self._pomodoro_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pomodoro_banner.hide()
        header_vbox.addWidget(self._pomodoro_banner)

        return header_card

    def _build_status_tab(self, default_pomo_mins: int, presets: list[int]) -> QWidget:
        status_tab = QWidget(self._tab_widget)
        layout = QVBoxLayout(status_tab)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(10)

        # Stats Card
        stats_card = QFrame(status_tab)
        stats_card.setObjectName("sectionCard")
        stats_layout = QGridLayout(stats_card)
        stats_layout.setContentsMargins(12, 10, 12, 10)
        stats_layout.setHorizontalSpacing(10)
        stats_layout.setVerticalSpacing(8)

        self._xp_title_label = QLabel("", stats_card)
        self._xp_title_label.setObjectName("statLabel")
        self._xp_bar = QProgressBar(stats_card)
        self._xp_bar.setObjectName("xpBar")
        self._xp_bar.setRange(0, 100)
        self._xp_bar.setValue(0)
        self._xp_bar.setFormat("%v / %m XP")

        self._energy_title_label = QLabel("", stats_card)
        self._energy_title_label.setObjectName("statLabel")
        self._energy_bar = QProgressBar(stats_card)
        self._energy_bar.setObjectName("energyBar")
        self._energy_bar.setRange(0, 100)
        self._energy_bar.setValue(80)
        self._energy_bar.setFormat("%v / 100")

        self._mood_title_label = QLabel("", stats_card)
        self._mood_title_label.setObjectName("statLabel")
        self._mood_bar = QProgressBar(stats_card)
        self._mood_bar.setObjectName("moodBar")
        self._mood_bar.setRange(0, 100)
        self._mood_bar.setValue(80)
        self._mood_bar.setFormat("%v / 100")

        self._affinity_title_label = QLabel("", stats_card)
        self._affinity_title_label.setObjectName("statLabel")
        self._affinity_label = QLabel("0", stats_card)
        self._affinity_label.setObjectName("affinityLabel")

        stats_layout.addWidget(self._xp_title_label, 0, 0)
        stats_layout.addWidget(self._xp_bar, 0, 1)
        stats_layout.addWidget(self._energy_title_label, 1, 0)
        stats_layout.addWidget(self._energy_bar, 1, 1)
        stats_layout.addWidget(self._mood_title_label, 2, 0)
        stats_layout.addWidget(self._mood_bar, 2, 1)
        stats_layout.addWidget(self._affinity_title_label, 3, 0)
        stats_layout.addWidget(self._affinity_label, 3, 1)
        stats_layout.setColumnStretch(1, 1)
        layout.addWidget(stats_card)

        # Traits Card
        traits_card = QFrame(status_tab)
        traits_card.setObjectName("sectionCard")
        traits_vbox = QVBoxLayout(traits_card)
        traits_vbox.setContentsMargins(12, 10, 12, 10)
        traits_vbox.setSpacing(6)

        self._traits_title_label = QLabel("", traits_card)
        self._traits_title_label.setObjectName("sectionTitle")
        traits_vbox.addWidget(self._traits_title_label)

        traits_row = QHBoxLayout()
        traits_row.setContentsMargins(0, 0, 0, 0)
        traits_row.setSpacing(6)
        self._trait_coder_label = QLabel("", traits_card)
        self._trait_scholar_label = QLabel("", traits_card)
        self._trait_organizer_label = QLabel("", traits_card)
        for lbl in (
            self._trait_coder_label,
            self._trait_scholar_label,
            self._trait_organizer_label,
        ):
            lbl.setObjectName("traitBadge")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            traits_row.addWidget(lbl, 1)
        traits_vbox.addLayout(traits_row)
        layout.addWidget(traits_card)

        # Quick Interaction + Pomodoro Controls
        actions_row = QHBoxLayout()
        actions_row.setContentsMargins(0, 0, 0, 0)
        actions_row.setSpacing(8)

        self._pet_button = QPushButton("", status_tab)
        self._pet_button.setObjectName("actionButton")
        self._pet_button.clicked.connect(self._on_pet_clicked)

        self._feed_button = QPushButton("", status_tab)
        self._feed_button.setObjectName("actionButton")
        self._feed_button.clicked.connect(self._on_feed_clicked)

        self._pomodoro_button = QPushButton("", status_tab)
        self._pomodoro_button.setObjectName("primaryButton")
        self._pomodoro_button.clicked.connect(self._on_pomodoro_clicked)

        actions_row.addWidget(self._pet_button)
        actions_row.addWidget(self._feed_button)
        actions_row.addWidget(self._pomodoro_button, 1)
        layout.addLayout(actions_row)

        pomo_row = QHBoxLayout()
        pomo_row.setContentsMargins(0, 0, 0, 0)
        pomo_row.setSpacing(6)

        self._pomo_label = QLabel("", status_tab)
        self._pomo_label.setObjectName("statLabel")
        pomo_row.addWidget(self._pomo_label)

        self._pomodoro_minutes_spin = QSpinBox(status_tab)
        self._pomodoro_minutes_spin.setObjectName("pomodoroSpin")
        self._pomodoro_minutes_spin.setRange(1, 1440)
        self._pomodoro_minutes_spin.setValue(default_pomo_mins)
        self._pomodoro_minutes_spin.valueChanged.connect(self._on_pomodoro_minutes_changed)
        pomo_row.addWidget(self._pomodoro_minutes_spin)

        self._pomodoro_preset_values: tuple[int, ...] = tuple(presets)
        preset_buttons: list[QPushButton] = []
        for preset_min in presets:
            btn = QPushButton("", status_tab)
            btn.setObjectName("presetButton")
            btn.clicked.connect(
                lambda _checked=False, m=preset_min: self._pomodoro_minutes_spin.setValue(m)
            )
            pomo_row.addWidget(btn)
            preset_buttons.append(btn)
        self._pomodoro_preset_buttons: tuple[QPushButton, ...] = tuple(preset_buttons)
        pomo_row.addStretch(1)
        layout.addLayout(pomo_row)

        # Todos & Reminders Card (composes shared TodoReminderWidget)
        todo_card = QFrame(status_tab)
        todo_card.setObjectName("sectionCard")
        todo_vbox = QVBoxLayout(todo_card)
        todo_vbox.setContentsMargins(12, 10, 12, 10)
        todo_vbox.setSpacing(8)

        todo_header_row = QHBoxLayout()
        todo_header_row.setContentsMargins(0, 0, 0, 0)
        todo_header_row.setSpacing(6)

        self._todo_title_label = QLabel("", todo_card)
        self._todo_title_label.setObjectName("sectionTitle")
        todo_header_row.addWidget(self._todo_title_label)
        todo_header_row.addStretch(1)

        self._delete_todo_button = QPushButton("", todo_card)
        self._delete_todo_button.setObjectName("dangerButton")
        self._delete_todo_button.setEnabled(False)
        self._delete_todo_button.clicked.connect(self._on_delete_todo_clicked)
        todo_header_row.addWidget(self._delete_todo_button)
        todo_vbox.addLayout(todo_header_row)

        self._todo_widget = TodoReminderWidget(
            self._event_bus,
            language=self._language,
            compact_due=False,
            double_click_completes=True,
            allow_backspace_delete=False,
            parent=todo_card,
        )
        self._todo_widget.selection_changed.connect(self._delete_todo_button.setEnabled)
        todo_vbox.addWidget(self._todo_widget, 1)

        layout.addWidget(todo_card, 1)
        return status_tab

    # ------------------------------------------------------------------
    # Inspection properties (100% backward-compatible surface)
    # ------------------------------------------------------------------

    @property
    def last_stats(self) -> StatsUpdatedPayload | None:
        return self._last_stats

    @property
    def todo_items(self) -> tuple[TodoItemView, ...]:
        return self._todo_widget.todo_items

    @property
    def level_text(self) -> str:
        return self._level_label.text()

    @property
    def tab_widget(self) -> QTabWidget:
        return self._tab_widget

    @property
    def xp_bar(self) -> QProgressBar:
        return self._xp_bar

    @property
    def energy_bar(self) -> QProgressBar:
        return self._energy_bar

    @property
    def mood_bar(self) -> QProgressBar:
        return self._mood_bar

    @property
    def affinity_text(self) -> str:
        return self._affinity_label.text()

    @property
    def trait_coder_text(self) -> str:
        return self._trait_coder_label.text()

    @property
    def trait_scholar_text(self) -> str:
        return self._trait_scholar_label.text()

    @property
    def trait_organizer_text(self) -> str:
        return self._trait_organizer_label.text()

    @property
    def pet_button(self) -> QPushButton:
        return self._pet_button

    @property
    def feed_button(self) -> QPushButton:
        return self._feed_button

    @property
    def pomodoro_button(self) -> QPushButton:
        return self._pomodoro_button

    @property
    def pomodoro_minutes_spin(self) -> QSpinBox:
        return self._pomodoro_minutes_spin

    @property
    def pomodoro_preset_buttons(self) -> tuple[QPushButton, ...]:
        return self._pomodoro_preset_buttons

    @property
    def todo_input(self) -> QLineEdit:
        return self._todo_widget.todo_input

    @property
    def add_todo_button(self) -> QPushButton:
        return self._todo_widget.add_button

    @property
    def delete_todo_button(self) -> QPushButton:
        return self._delete_todo_button

    @property
    def todo_list(self) -> QListWidget:
        return self._todo_widget.todo_list

    @property
    def todo_bell_button(self) -> QPushButton:
        return self._todo_widget.bell_button

    @property
    def todo_reminder_dt(self) -> QDateTimeEdit:
        return self._todo_widget.reminder_dt_edit

    @property
    def mute_button(self) -> QPushButton:
        return self._mute_button

    @property
    def volume_slider(self) -> QSlider:
        return self._volume_slider

    @property
    def notes_combo(self) -> QComboBox:
        return self._notes_tab.notes_combo

    @property
    def refresh_notes_button(self) -> QPushButton:
        return self._notes_tab.refresh_notes_button

    @property
    def notes_viewer(self) -> QPlainTextEdit:
        return self._notes_tab.notes_viewer

    @property
    def memory_items(self) -> tuple[MemoryItemView, ...]:
        return self._memories_tab.memory_items

    @property
    def memory_list(self) -> QListWidget:
        return self._memories_tab.memory_list

    @property
    def memory_search_input(self) -> QLineEdit:
        return self._memories_tab.memory_search_input

    @property
    def memory_input(self) -> QLineEdit:
        return self._memories_tab.memory_input

    @property
    def memory_category_combo(self) -> QComboBox:
        return self._memories_tab.memory_category_combo

    @property
    def memory_importance_spin(self) -> QSpinBox:
        return self._memories_tab.memory_importance_spin

    @property
    def add_memory_button(self) -> QPushButton:
        return self._memories_tab.add_memory_button

    @property
    def update_memory_button(self) -> QPushButton:
        return self._memories_tab.update_memory_button

    @property
    def delete_memory_button(self) -> QPushButton:
        return self._memories_tab.delete_memory_button

    @property
    def language(self) -> str:
        return self._language

    @property
    def language_button(self) -> QPushButton:
        return self._language_button

    @property
    def skin(self) -> str:
        return self._skin

    @property
    def skin_button(self) -> QPushButton:
        return self._skin_button

    @property
    def milestone_title_text(self) -> str:
        return self._milestone_title_label.text()

    @property
    def badges_text(self) -> str:
        return self._badges_label.text()

    @property
    def daily_summary_text(self) -> str:
        return self._daily_summary_label.text()

    @property
    def last_daily_summary(self) -> DailySummaryPayload:
        return self._last_daily_summary

    @property
    def last_accessories(self) -> AccessoriesUpdatedPayload:
        return self._wardrobe_tab.last_accessories

    @property
    def last_daily_quests(self) -> DailyQuestsPayload:
        return self._wardrobe_tab.last_daily_quests

    @property
    def accessory_buttons(self) -> dict[str, QPushButton]:
        return self._wardrobe_tab.accessory_buttons

    @property
    def daily_quest_labels(self) -> tuple[QLabel, ...]:
        return self._wardrobe_tab.daily_quest_labels

    @property
    def claim_quest_reward_button(self) -> QPushButton:
        return self._wardrobe_tab.claim_quest_reward_button

    # ------------------------------------------------------------------
    # Localization & Config
    # ------------------------------------------------------------------

    def _t(self, key: str, **kwargs: Any) -> str:
        return translate_text(_I18N, self._language, key, **kwargs)

    def set_skin(self, skin: str) -> str:
        """Update displayed skin button state (`storybook` or `flocked_3d`)."""
        self._skin = "flocked_3d" if str(skin).strip().lower() == "flocked_3d" else "storybook"
        if not self._cleaned_up:
            self._update_skin_button_text()
        return self._skin

    def _update_skin_button_text(self) -> None:
        key = "skin_flocked_3d" if self._skin == "flocked_3d" else "skin_storybook"
        self._skin_button.setText(self._t(key))
        self._skin_button.setToolTip(self._t("skin_tooltip"))

    def _render_milestones(self) -> None:
        if self._language == "en":
            title = self._title_en or self._t("default_title")
        else:
            title = self._title_zh or self._t("default_title")
        self._milestone_title_label.setText(f"🏅 {title}")

        if self._badges:
            rendered = "  ".join(self._t(f"badge_{b}") for b in self._badges)
            self._badges_label.setText(rendered)
        else:
            self._badges_label.setText(self._t("no_badges"))

    def _render_daily_summary(self) -> None:
        s = self._last_daily_summary
        self._daily_summary_label.setText(
            self._t(
                "streak_summary",
                streak=max(0, int(s.streak_days)),
                pomos=max(0, int(s.today_pomodoros)),
                mins=max(0, int(s.today_focus_minutes)),
                interactions=max(0, int(s.today_interactions)),
            )
        )

    def set_language(self, language: str) -> str:
        """Switch panel language (`'zh_TW'` or `'en'`) and re-render all visible UI text."""
        self._language = normalize_language(language)
        if not self._cleaned_up:
            self._todo_widget.set_language(self._language)
            self._notes_tab.set_language(self._language)
            self._memories_tab.set_language(self._language)
            self._wardrobe_tab.set_language(self._language)
            self._apply_language()
        return self._language

    def _apply_language(self) -> None:
        self.setWindowTitle(self._t("window_title", name=self._config.pet.name))
        self._language_button.setText(self._t("lang_button"))
        self._language_button.setToolTip(self._t("lang_tooltip"))
        self._update_skin_button_text()
        self._render_milestones()
        self._render_daily_summary()
        self._update_mute_button_text()
        self._volume_slider.setToolTip(self._t("volume_tooltip"))

        self._tab_widget.setTabText(0, self._t("tab_status"))
        self._tab_widget.setTabText(self._NOTES_TAB_INDEX, self._t("tab_notes"))
        self._tab_widget.setTabText(self._MEMORIES_TAB_INDEX, self._t("tab_memories"))
        self._tab_widget.setTabText(self._WARDROBE_TAB_INDEX, self._t("tab_wardrobe"))

        self._xp_title_label.setText(self._t("xp_label"))
        self._energy_title_label.setText(self._t("energy_label"))
        self._mood_title_label.setText(self._t("mood_label"))
        self._affinity_title_label.setText(self._t("affinity_label"))

        self._traits_title_label.setText(self._t("traits_title"))
        coder, scholar, organizer = self._last_traits
        self._trait_coder_label.setText(self._t("trait_coder", val=coder))
        self._trait_scholar_label.setText(self._t("trait_scholar", val=scholar))
        self._trait_organizer_label.setText(self._t("trait_organizer", val=organizer))

        self._pet_button.setText(self._t("pet_button"))
        self._feed_button.setText(self._t("feed_button"))
        self._pomo_label.setText(self._t("pomodoro_duration"))
        self._pomodoro_minutes_spin.setSuffix(self._t("pomodoro_spin_suffix"))
        self._pomodoro_button.setText(
            self._t("pomodoro_start", mins=int(self._pomodoro_minutes_spin.value()))
        )
        for btn, preset_min in zip(
            self._pomodoro_preset_buttons, self._pomodoro_preset_values, strict=True
        ):
            btn.setText(self._t("pomodoro_preset", mins=preset_min))

        self._todo_title_label.setText(self._t("todo_title"))
        self._delete_todo_button.setText(self._t("delete_selected"))

        if self._active_pomodoro_due is not None:
            self._update_pomodoro_countdown()

    def update_config(self, config: AppConfig) -> None:
        """Apply live configuration changes (pet name, default Pomodoro minutes)."""
        self._config = config
        if self._cleaned_up:
            return
        self.setWindowTitle(self._t("window_title", name=config.pet.name))
        self._name_label.setText(f"☁️ {config.pet.name}")
        default_mins = max(1, int(getattr(config.assistant, "default_pomodoro_minutes", 25)))
        self._pomodoro_minutes_spin.setValue(default_mins)

    # ------------------------------------------------------------------
    # Public API (data refresh & forwarding methods)
    # ------------------------------------------------------------------

    def refresh_daily_summary(self, payload: DailySummaryPayload | Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, DailySummaryPayload):
            self._last_daily_summary = payload
        elif isinstance(payload, dict):
            self._last_daily_summary = DailySummaryPayload(
                date_str=str(payload.get("date_str", "")),
                today_focus_minutes=int(payload.get("today_focus_minutes", 0)),
                today_pomodoros=int(payload.get("today_pomodoros", 0)),
                today_interactions=int(payload.get("today_interactions", 0)),
                streak_days=int(payload.get("streak_days", 0)),
            )
        else:
            self._last_daily_summary = DailySummaryPayload(
                date_str=str(getattr(payload, "date_str", "")),
                today_focus_minutes=int(getattr(payload, "today_focus_minutes", 0)),
                today_pomodoros=int(getattr(payload, "today_pomodoros", 0)),
                today_interactions=int(getattr(payload, "today_interactions", 0)),
                streak_days=int(getattr(payload, "streak_days", 0)),
            )
        self._render_daily_summary()

    def refresh_accessories(self, payload: AccessoriesUpdatedPayload | Any) -> None:
        if not self._cleaned_up:
            self._wardrobe_tab.refresh_accessories(payload)

    def refresh_daily_quests(self, payload: DailyQuestsPayload | Any) -> None:
        if not self._cleaned_up:
            self._wardrobe_tab.refresh_daily_quests(payload)

    def refresh_stats(self, payload: StatsUpdatedPayload | Any) -> None:
        if self._cleaned_up:
            return

        if isinstance(payload, StatsUpdatedPayload):
            self._last_stats = payload
            getter = lambda name, default: getattr(payload, name, default)  # noqa: E731
        elif isinstance(payload, dict):
            getter = lambda name, default: payload.get(name, default)  # noqa: E731
        else:
            getter = lambda name, default: getattr(payload, name, default)  # noqa: E731

        level = int(getter("level", 1))
        xp = int(getter("xp", 0))
        xp_next = int(getter("xp_next", 100))
        energy = int(getter("energy", 0))
        mood = int(getter("mood", 0))
        affinity = int(getter("affinity", 0))
        trait_coder = int(getter("trait_coder", 0))
        trait_scholar = int(getter("trait_scholar", 0))
        trait_organizer = int(getter("trait_organizer", 0))
        leveled_up = bool(getter("leveled_up", False))
        title_zh = str(getter("title_zh", "") or "")
        title_en = str(getter("title_en", "") or "")
        badges = tuple(str(b) for b in (getter("badges", ()) or ()))

        safe_xp_next = max(1, xp_next)
        self._level_label.setText(f"Lv. {max(1, level)}")
        self._xp_bar.setRange(0, safe_xp_next)
        self._xp_bar.setValue(max(0, min(xp, safe_xp_next)))
        self._xp_bar.setFormat(f"{max(0, xp)} / {safe_xp_next} XP")

        self._energy_bar.setRange(0, 100)
        self._energy_bar.setValue(max(0, min(100, energy)))
        self._mood_bar.setRange(0, 100)
        self._mood_bar.setValue(max(0, min(100, mood)))

        self._affinity_label.setText(str(max(0, affinity)))
        self._last_traits = (max(0, trait_coder), max(0, trait_scholar), max(0, trait_organizer))
        self._trait_coder_label.setText(self._t("trait_coder", val=self._last_traits[0]))
        self._trait_scholar_label.setText(self._t("trait_scholar", val=self._last_traits[1]))
        self._trait_organizer_label.setText(self._t("trait_organizer", val=self._last_traits[2]))

        if title_zh or title_en or badges:
            self._title_zh = title_zh
            self._title_en = title_en
            self._badges = badges
            self._render_milestones()

        if leveled_up:
            self._show_level_up_banner(max(1, level))

    def refresh_todos(self, payload: TodosUpdatedPayload | Any) -> None:
        if self._cleaned_up:
            return
        self._todo_widget.refresh_todos(payload)
        self._sync_pomodoro_from_todos()

    def add_todo(
        self,
        title: str,
        *,
        kind: str = "todo",
        due_minutes: int | None = None,
        due_at: str | None = None,
    ) -> bool:
        if self._cleaned_up:
            return False
        return self._todo_widget.add_todo(
            title, kind=kind, due_minutes=due_minutes, due_at=due_at
        )

    def complete_todo(self, todo_id: int) -> None:
        if not self._cleaned_up:
            self._todo_widget.complete_todo(todo_id)

    def delete_todo(self, todo_id: int) -> None:
        if not self._cleaned_up:
            self._todo_widget.delete_todo(todo_id)

    def delete_selected_todo(self) -> bool:
        if self._cleaned_up:
            return False
        return self._todo_widget.delete_selected()

    def request_notes(self, filename: str | None = None) -> None:
        if not self._cleaned_up:
            self._notes_tab.request_notes(filename)

    def request_memories(self, query: str = "") -> None:
        if not self._cleaned_up:
            self._memories_tab.request_memories(query)

    def refresh_memories(self, payload: MemoriesLoadedPayload | Any) -> None:
        if not self._cleaned_up:
            self._memories_tab.refresh_memories(payload)

    def add_memory(
        self,
        content: str,
        *,
        category: str = "preference",
        importance: int = 2,
    ) -> bool:
        if self._cleaned_up:
            return False
        return self._memories_tab.add_memory(content, category=category, importance=importance)

    def update_selected_memory(self) -> bool:
        if self._cleaned_up:
            return False
        return self._memories_tab.update_selected_memory()

    def delete_selected_memory(self) -> bool:
        if self._cleaned_up:
            return False
        return self._memories_tab.delete_selected_memory()

    def cleanup(self) -> None:
        """Stop timers and unsubscribe all EventBus handlers (idempotent)."""
        if self._cleaned_up:
            return
        self._cleaned_up = True

        self._todo_widget.cleanup()
        self._notes_tab.cleanup()
        self._memories_tab.cleanup()
        self._wardrobe_tab.cleanup()
        self._level_up_timer.stop()
        self._pomodoro_timer.stop()
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()
        self.hide()

    # ------------------------------------------------------------------
    # Internal UI slots
    # ------------------------------------------------------------------

    def _update_mute_button_text(self) -> None:
        self._mute_button.setText(self._t("mute_on") if self._muted else self._t("mute_off"))

    def _on_language_clicked(self) -> None:
        if self._cleaned_up:
            return
        next_lang = "en" if self._language == "zh_TW" else "zh_TW"
        self.set_language(next_lang)
        self._event_bus.emit_nowait(
            EventName.SET_LANGUAGE,
            LanguageChangedPayload(language=next_lang),
        )

    def _show_level_up_banner(self, new_level: int) -> None:
        self._level_up_banner.setText(
            self._t("level_up_banner", name=self._config.pet.name, level=new_level)
        )
        self._level_up_banner.show()
        self._level_up_timer.start(self._LEVEL_UP_BANNER_MS)

    def _on_mute_clicked(self) -> None:
        if not self._cleaned_up:
            self._event_bus.emit_nowait(EventName.TOGGLE_MUTE, TogglePayload(enabled=None))

    def _on_volume_slider_changed(self, value: int) -> None:
        if self._cleaned_up:
            return
        clamped = max(0, min(100, int(value)))
        self._volume = clamped / 100.0
        self._volume_label.setText(f"{clamped}%")
        self._event_bus.emit_nowait(EventName.SET_VOLUME, VolumePayload(volume=self._volume))

    def _set_pomodoro_interaction_locked(self, locked: bool) -> None:
        is_locked = bool(locked)
        if not self._cleaned_up:
            self._pet_button.setEnabled(not is_locked)
            self._feed_button.setEnabled(not is_locked)

    def _on_pet_clicked(self) -> None:
        if not self._cleaned_up and self._active_pomodoro_due is None:
            self._event_bus.emit_nowait(EventName.PET_PETTED, PetPettedPayload(intensity=1.0))

    def _on_feed_clicked(self) -> None:
        if not self._cleaned_up and self._active_pomodoro_due is None:
            self._event_bus.emit_nowait(EventName.FEED_PET, FeedPetPayload(snack="cookie"))

    def _on_pomodoro_minutes_changed(self, minutes: int) -> None:
        self._pomodoro_button.setText(self._t("pomodoro_start", mins=int(minutes)))

    def _on_pomodoro_clicked(self) -> None:
        if not self._cleaned_up:
            minutes = max(1, int(self._pomodoro_minutes_spin.value()))
            self._event_bus.emit_nowait(
                EventName.CREATE_TODO,
                CreateTodoPayload(
                    title=self._t("pomodoro_default_title"),
                    kind="pomodoro",
                    due_minutes=minutes,
                ),
            )

    def _on_delete_todo_clicked(self) -> None:
        self.delete_selected_todo()

    def _on_todo_item_double_clicked(self, item: Any) -> None:
        self._todo_widget._on_todo_item_double_clicked(item)

    def _on_tab_changed(self, index: int) -> None:
        if self._cleaned_up:
            return
        if index == self._NOTES_TAB_INDEX:
            self._notes_tab.request_current()
        elif index == self._MEMORIES_TAB_INDEX:
            self._memories_tab.request_current()

    # ------------------------------------------------------------------
    # EventBus handlers
    # ------------------------------------------------------------------

    def _on_open_status_panel(self, _payload: Any) -> None:
        if self._cleaned_up:
            return
        self.show()
        self.raise_()
        self.activateWindow()
        self._event_bus.emit_nowait(EventName.REQUEST_TODOS, None)
        if self._tab_widget.currentIndex() == self._NOTES_TAB_INDEX:
            self._notes_tab.request_current()
        elif self._tab_widget.currentIndex() == self._MEMORIES_TAB_INDEX:
            self._memories_tab.request_current()

    def _on_memories_loaded(self, payload: Any) -> None:
        self.refresh_memories(payload)

    def _on_stats_updated(self, payload: Any) -> None:
        self.refresh_stats(payload)

    def _on_todos_updated(self, payload: Any) -> None:
        self.refresh_todos(payload)

    def _on_level_up(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, LevelUpPayload):
            new_level = payload.new_level
        elif isinstance(payload, dict):
            new_level = int(payload.get("new_level", 1))
        else:
            new_level = int(getattr(payload, "new_level", 1))

        self._level_label.setText(f"Lv. {max(1, new_level)}")
        self._show_level_up_banner(max(1, new_level))

    def _on_mute_changed(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, MuteChangedPayload):
            muted = payload.muted
        elif isinstance(payload, bool):
            muted = payload
        elif hasattr(payload, "muted"):
            muted = bool(payload.muted)
        else:
            return

        self._muted = bool(muted)
        blocker = QSignalBlocker(self._mute_button)
        try:
            self._mute_button.setChecked(self._muted)
            self._update_mute_button_text()
        finally:
            del blocker

    def _on_volume_changed(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, VolumePayload):
            raw_vol = payload.volume
        elif isinstance(payload, (int, float)):
            raw_vol = float(payload)
        elif hasattr(payload, "volume"):
            raw_vol = float(payload.volume)
        else:
            return

        clamped = max(0.0, min(1.0, float(raw_vol)))
        self._volume = clamped
        pct = int(round(clamped * 100))
        blocker = QSignalBlocker(self._volume_slider)
        try:
            self._volume_slider.setValue(pct)
            self._volume_label.setText(f"{pct}%")
        finally:
            del blocker

    def _on_language_changed(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        lang = extract_language_payload(payload)
        if lang is not None:
            self.set_language(lang)

    def _on_skin_clicked(self) -> None:
        if self._cleaned_up:
            return
        next_skin = "flocked_3d" if self._skin == "storybook" else "storybook"
        self.set_skin(next_skin)
        self._event_bus.emit_nowait(
            EventName.SET_SKIN,
            SkinChangedPayload(skin=next_skin),
        )

    def _on_skin_changed(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, SkinChangedPayload):
            raw = payload.skin
        elif isinstance(payload, str):
            raw = payload
        elif hasattr(payload, "skin"):
            raw = str(getattr(payload, "skin", "storybook"))
        else:
            return
        self.set_skin(raw)

    def _on_daily_summary_updated(self, payload: Any) -> None:
        if not self._cleaned_up:
            self.refresh_daily_summary(payload)

    def _on_accessories_updated(self, payload: Any) -> None:
        if not self._cleaned_up:
            self.refresh_accessories(payload)

    def _on_daily_quests_updated(self, payload: Any) -> None:
        if not self._cleaned_up:
            self.refresh_daily_quests(payload)

    def _on_notes_loaded(self, payload: Any) -> None:
        if not self._cleaned_up:
            self._notes_tab.handle_notes_loaded(payload)

    # ------------------------------------------------------------------
    # Pomodoro countdown banner
    # ------------------------------------------------------------------

    def _sync_pomodoro_from_todos(self) -> None:
        now = datetime.now()
        next_title = ""
        next_due: datetime | None = None
        for item in self.todo_items:
            if item.kind != "pomodoro" or item.status != "pending" or not item.due_at:
                continue
            try:
                parsed = datetime.fromisoformat(item.due_at)
            except ValueError:
                continue
            if parsed <= now:
                continue
            if next_due is None or parsed < next_due:
                next_due = parsed
                next_title = item.title

        if next_due is not None:
            self._active_pomodoro_title = next_title
            self._active_pomodoro_due = next_due
            self._set_pomodoro_interaction_locked(True)
            self._update_pomodoro_countdown()
            if not self._pomodoro_timer.isActive():
                self._pomodoro_timer.start()
        elif self._active_pomodoro_due is not None:
            self._clear_pomodoro_countdown()
        else:
            self._set_pomodoro_interaction_locked(False)

    def _clear_pomodoro_countdown(self) -> None:
        self._active_pomodoro_title = ""
        self._active_pomodoro_due = None
        self._pomodoro_timer.stop()
        self._pomodoro_banner.setText("")
        self._pomodoro_banner.hide()
        self._set_pomodoro_interaction_locked(False)

    def _update_pomodoro_countdown(self) -> None:
        if self._cleaned_up or self._active_pomodoro_due is None:
            self._clear_pomodoro_countdown()
            return
        remaining = int((self._active_pomodoro_due - datetime.now()).total_seconds())
        if remaining <= 0:
            self._pomodoro_banner.setText(
                self._t("pomodoro_finishing", title=self._active_pomodoro_title)
            )
            self._pomodoro_banner.show()
            return
        mins, secs = divmod(remaining, 60)
        self._pomodoro_banner.setText(
            self._t(
                "pomodoro_countdown",
                title=self._active_pomodoro_title,
                mm=mins,
                ss=secs,
            )
        )
        self._pomodoro_banner.show()

    def _on_pomodoro_started(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, PomodoroPayload):
            title = payload.title
            duration = max(1, int(payload.duration_minutes))
        elif isinstance(payload, dict):
            title = str(payload.get("title", "專注番茄鐘"))
            duration = max(1, int(payload.get("duration_minutes", 25)))
        else:
            title = str(getattr(payload, "title", "專注番茄鐘"))
            duration = max(1, int(getattr(payload, "duration_minutes", 25)))

        self._active_pomodoro_title = title
        self._active_pomodoro_due = datetime.now() + timedelta(minutes=duration)
        self._set_pomodoro_interaction_locked(True)
        self._update_pomodoro_countdown()
        if not self._pomodoro_timer.isActive():
            self._pomodoro_timer.start()

    def _on_pomodoro_completed(self, _payload: Any) -> None:
        if not self._cleaned_up:
            self._clear_pomodoro_countdown()


__all__ = ["StatusPanel"]
