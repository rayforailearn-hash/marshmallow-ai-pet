"""Compact Marshmallow companion status panel with nurturing stats, audio controls, todos, and notes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from PySide6.QtCore import QDateTime, QEvent, QObject, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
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
    AccessoryItemView,
    AddMemoryPayload,
    CreateTodoPayload,
    DailyQuestItemView,
    DailyQuestsPayload,
    DailySummaryPayload,
    DeleteMemoryPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    LanguageChangedPayload,
    LevelUpPayload,
    MemoriesLoadedPayload,
    MemoryItemView,
    MuteChangedPayload,
    NotesLoadedPayload,
    PetPettedPayload,
    PomodoroPayload,
    RequestMemoriesPayload,
    RequestNotesPayload,
    SkinChangedPayload,
    StatsUpdatedPayload,
    TodoActionPayload,
    TodoItemView,
    TodosUpdatedPayload,
    ToggleAccessoryPayload,
    TogglePayload,
    UpdateMemoryPayload,
    VolumePayload,
)
from ai_pet.ui.style_helpers import build_input_controls_qss

_TODO_ID_ROLE = Qt.ItemDataRole.UserRole
_TODO_STATUS_ROLE = Qt.ItemDataRole.UserRole + 1
_MEMORY_ID_ROLE = Qt.ItemDataRole.UserRole
_MEMORY_CATEGORY_ROLE = Qt.ItemDataRole.UserRole + 1
_MEMORY_CONTENT_ROLE = Qt.ItemDataRole.UserRole + 2
_MEMORY_IMPORTANCE_ROLE = Qt.ItemDataRole.UserRole + 3

_MEMORY_CATEGORY_KEYS: tuple[str, ...] = ("preference", "project", "habit", "fact")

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
        "todo_placeholder": "輸入新待辦事項，按 Enter 新增...",
        "add_button": "新增",
        "todo_bell_tooltip": "加入／取消提醒時間（到期自動響鈴）",
        "todo_rem_label": "🔔 提醒時間",
        "todo_rem_clear": "取消提醒",
        "todo_rem_10": "+10分",
        "todo_rem_30": "+30分",
        "todo_rem_60": "+1小時",
        "kind_todo": "待辦",
        "kind_reminder": "提醒",
        "kind_pomodoro": "番茄鐘",
        "status_done": "[已完成]",
        "notes_label": "筆記檔案",
        "refresh_button": "重新整理",
        "notes_placeholder": "尚未載入筆記內容，切換分頁或按「重新整理」即可查看...",
        "notes_error": "讀取筆記失敗：{error}",
        "notes_truncated": "檔案較長，僅顯示最新片段內容。",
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
        "tab_wardrobe": "衣櫥與任務",
        "wardrobe_title": "🎀 棉花糖配飾衣櫥",
        "wardrobe_subtitle": "雙皮膚通用！隨等級、性格徽章與連續陪伴解鎖，點擊即穿戴／卸下。",
        "acc_equipped": "已穿戴 ✓",
        "acc_wear": "點擊穿戴",
        "acc_locked_prefix": "🔒 ",
        "quests_title": "🎯 每日陪伴小任務",
        "quests_progress": "今日進度 {done} / {total}",
        "quests_claim_ready": "🎁 領取今日滿分獎勵 (+{xp} XP ・ 心情補滿)",
        "quests_claim_pending": "完成全部 3 項今日任務即可領取 +{xp} XP 與滿分心情",
        "quests_claim_done": "🎉 今日滿分獎勵已領取！明天再來陪伴棉花糖",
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
        "pomodoro_finishing": "🍅 \"{title}\" finishing soon!",
        "pomodoro_countdown": "🍅 Focusing: {title} — {mm:02d}:{ss:02d} left",
        "level_up_banner": "Yay! {name} reached Lv. {level}!",
        "todo_title": "Todos & Reminders",
        "delete_selected": "Delete",
        "todo_placeholder": "Add a new todo and press Enter...",
        "add_button": "Add",
        "todo_bell_tooltip": "Toggle reminder time (alerts with chime when due)",
        "todo_rem_label": "🔔 Remind At",
        "todo_rem_clear": "No Alert",
        "todo_rem_10": "+10m",
        "todo_rem_30": "+30m",
        "todo_rem_60": "+1h",
        "kind_todo": "Todo",
        "kind_reminder": "Reminder",
        "kind_pomodoro": "Pomodoro",
        "status_done": "[Done]",
        "notes_label": "Note File",
        "refresh_button": "Refresh",
        "notes_placeholder": "No notes loaded yet. Switch tab or click Refresh to view...",
        "notes_error": "Failed to load notes: {error}",
        "notes_truncated": "File is long; showing latest excerpt only.",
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
        "tab_wardrobe": "Wardrobe & Quests",
        "wardrobe_title": "🎀 Marshmallow Wardrobe",
        "wardrobe_subtitle": "Works on both skins! Unlock via levels, trait badges & streaks.",
        "acc_equipped": "Equipped ✓",
        "acc_wear": "Click to wear",
        "acc_locked_prefix": "🔒 ",
        "quests_title": "🎯 Daily Companion Quests",
        "quests_progress": "Today {done} / {total}",
        "quests_claim_ready": "🎁 Claim Daily Bonus (+{xp} XP ・ Full Mood)",
        "quests_claim_pending": "Complete all 3 quests to claim +{xp} XP & full mood",
        "quests_claim_done": "🎉 Daily bonus claimed! See you tomorrow",
    },
}


def _normalize_language(lang: str | None) -> str:
    return "en" if str(lang or "").strip().lower().startswith("en") else "zh_TW"

_KIND_LABELS: dict[str, str] = {
    "todo": "待辦",
    "reminder": "提醒",
    "pomodoro": "番茄鐘",
}

_PANEL_STYLESHEET = """
QWidget#statusPanel {
    background-color: #FFFDF9;
    color: #3D2E25;
}
QFrame#sectionCard {
    background-color: #FFFFFF;
    border: 1.5px solid #D4E6F2;
    border-radius: 12px;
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
QLabel#sectionTitle {
    color: #5A4638;
    font-size: 9.5pt;
    font-weight: 700;
}
QLabel#statLabel, QLabel#affinityLabel, QLabel#volumeLabel {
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
QTabBar::tab {
    background-color: #EDF6FC;
    color: #5A4638;
    border: 1px solid #C6E0F0;
    border-bottom: none;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
    padding: 6px 14px;
    margin-right: 4px;
    font-size: 9pt;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: #5FA8D3;
    color: #FFFDF9;
    border-color: #5FA8D3;
}
QTabBar::tab:hover:!selected {
    background-color: #DCEEF9;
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
QPushButton#actionButton, QPushButton#muteButton, QPushButton#presetButton {
    background-color: #EDF6FC;
    color: #3B5F7A;
    border: 1px solid #C1DFEF;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 9pt;
    font-weight: 600;
}
QPushButton#actionButton:hover, QPushButton#muteButton:hover, QPushButton#presetButton:hover {
    background-color: #DCEEF9;
    border-color: #7CBCE3;
}
QPushButton#muteButton:checked {
    background-color: #FCEBE8;
    color: #9A4133;
    border-color: #E7B2A8;
}
QPushButton#presetButton {
    padding: 3px 8px;
    font-size: 8.5pt;
}
QPushButton#dangerButton {
    background-color: #FFF1EE;
    color: #9E3F31;
    border: 1px solid #E8BBB2;
    border-radius: 7px;
    padding: 3px 9px;
    font-size: 8.5pt;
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
QPushButton#primaryButton {
    background-color: #5FA8D3;
    color: #FFFDF9;
    border: none;
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#primaryButton:hover {
    background-color: #4D98C4;
}
QPushButton#primaryButton:pressed {
    background-color: #3E84AE;
}
QLineEdit#todoInput, QLineEdit#memorySearchInput, QLineEdit#memoryInput, QSpinBox#pomodoroSpin, QSpinBox#memoryImportanceSpin, QComboBox#notesCombo, QComboBox#memoryCategoryCombo, QDateTimeEdit#todoReminderDt {
    background-color: #FFFFFF;
    color: #3D2E25;
    border: 1.5px solid #C4DDF0;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 9pt;
}
QFrame#todoReminderBar {
    background-color: #FFF8EB;
    border: 1px solid #E9CA92;
    border-radius: 8px;
}
QPushButton#todoBellButton {
    background-color: #EDF6FC;
    color: #3B5F7A;
    border: 1.5px solid #C1DFEF;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#todoBellButton:checked {
    background-color: #FFF0CC;
    color: #8A5200;
    border-color: #E0A84B;
}
QLineEdit#todoInput:focus, QLineEdit#memorySearchInput:focus, QLineEdit#memoryInput:focus, QSpinBox#pomodoroSpin:focus, QSpinBox#memoryImportanceSpin:focus, QComboBox#notesCombo:focus, QComboBox#memoryCategoryCombo:focus {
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


def _format_todo_text(item: TodoItemView, language: str = "zh_TW") -> str:
    strings = _I18N.get(language, _I18N["zh_TW"])
    kind_label = strings.get(f"kind_{item.kind}", item.kind)
    prefix = f"[{kind_label}] "
    suffix = f" ({item.due_at})" if item.due_at else ""
    if item.status == "done":
        return f"{prefix}{item.title} {strings['status_done']}{suffix}"
    return f"{prefix}{item.title}{suffix}"


class StatusPanel(QWidget):
    """Companion nurturing status window with audio bar, custom Pomodoro, todos, notes, and memories."""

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
        self._todo_items: tuple[TodoItemView, ...] = ()
        self._memory_items: tuple[MemoryItemView, ...] = ()
        self._active_pomodoro_title: str = ""
        self._active_pomodoro_due: datetime | None = None
        self._last_notes_error: str | None = None
        self._last_notes_truncated: bool = False
        self._language: str = _normalize_language(getattr(config.pet, "language", "zh_TW"))
        raw_skin = str(getattr(config.pet, "skin", "storybook")).strip().lower()
        self._skin: str = "flocked_3d" if raw_skin == "flocked_3d" else "storybook"
        self._title_zh: str = ""
        self._title_en: str = ""
        self._badges: tuple[str, ...] = ()
        self._last_daily_summary: DailySummaryPayload = DailySummaryPayload()
        self._last_accessories: AccessoriesUpdatedPayload = AccessoriesUpdatedPayload()
        self._last_daily_quests: DailyQuestsPayload = DailyQuestsPayload()
        self._accessory_buttons: dict[str, QPushButton] = {}
        self._daily_quest_labels: list[QLabel] = []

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
        self.setWindowTitle(f"{config.pet.name} — 伴侶狀態面板")
        self.setMinimumSize(400, 520)
        self.resize(430, 590)
        self.setStyleSheet(_PANEL_STYLESHEET + build_input_controls_qss())

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(14, 14, 14, 14)
        root_layout.setSpacing(10)

        # --------------------------------------------------------------
        # Header: Pet Name + Level Badge + Compact Audio Bar + Banners
        # --------------------------------------------------------------
        header_card = QFrame(self)
        header_card.setObjectName("sectionCard")
        header_vbox = QVBoxLayout(header_card)
        header_vbox.setContentsMargins(12, 10, 12, 10)
        header_vbox.setSpacing(6)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        self._name_label = QLabel(config.pet.name, header_card)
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

        # Milestone title + earned personality badges row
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

        # Daily Companion Summary & Streak strip (#8)
        self._daily_summary_label = QLabel("", header_card)
        self._daily_summary_label.setObjectName("dailySummaryLabel")
        self._daily_summary_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_vbox.addWidget(self._daily_summary_label)

        # Compact audio control row (Mute button + Volume slider 0..100)
        audio_row = QHBoxLayout()
        audio_row.setContentsMargins(0, 0, 0, 0)
        audio_row.setSpacing(8)

        self._mute_button = QPushButton(header_card)
        self._mute_button.setObjectName("muteButton")
        self._mute_button.setCheckable(True)
        self._mute_button.setChecked(self._muted)
        self._update_mute_button_text()
        self._mute_button.clicked.connect(self._on_mute_clicked)
        audio_row.addWidget(self._mute_button)

        self._volume_slider = QSlider(Qt.Orientation.Horizontal, header_card)
        self._volume_slider.setObjectName("volumeSlider")
        self._volume_slider.setRange(0, 100)
        self._volume_slider.setValue(int(round(self._volume * 100)))
        self._volume_slider.setToolTip("調整互動與提醒音效音量")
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

        root_layout.addWidget(header_card)

        # --------------------------------------------------------------
        # TabWidget: 「狀態與待辦」 / 「快速筆記」
        # --------------------------------------------------------------
        self._tab_widget = QTabWidget(self)
        self._tab_widget.setObjectName("statusTabs")
        self._tab_widget.currentChanged.connect(self._on_tab_changed)

        # --- Tab 0: Status & Todos ---
        status_tab = QWidget(self._tab_widget)
        status_tab_layout = QVBoxLayout(status_tab)
        status_tab_layout.setContentsMargins(0, 8, 0, 0)
        status_tab_layout.setSpacing(10)

        # Core Nurturing Stats Card
        stats_card = QFrame(status_tab)
        stats_card.setObjectName("sectionCard")
        stats_layout = QGridLayout(stats_card)
        stats_layout.setContentsMargins(12, 10, 12, 10)
        stats_layout.setHorizontalSpacing(10)
        stats_layout.setVerticalSpacing(8)

        self._xp_title_label = QLabel("經驗值 XP", stats_card)
        self._xp_title_label.setObjectName("statLabel")
        self._xp_bar = QProgressBar(stats_card)
        self._xp_bar.setObjectName("xpBar")
        self._xp_bar.setRange(0, 100)
        self._xp_bar.setValue(0)
        self._xp_bar.setFormat("%v / %m XP")

        self._energy_title_label = QLabel("體力 Energy", stats_card)
        self._energy_title_label.setObjectName("statLabel")
        self._energy_bar = QProgressBar(stats_card)
        self._energy_bar.setObjectName("energyBar")
        self._energy_bar.setRange(0, 100)
        self._energy_bar.setValue(80)
        self._energy_bar.setFormat("%v / 100")

        self._mood_title_label = QLabel("心情 Mood", stats_card)
        self._mood_title_label.setObjectName("statLabel")
        self._mood_bar = QProgressBar(stats_card)
        self._mood_bar.setObjectName("moodBar")
        self._mood_bar.setRange(0, 100)
        self._mood_bar.setValue(80)
        self._mood_bar.setFormat("%v / 100")

        self._affinity_title_label = QLabel("親密度 Affinity", stats_card)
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

        status_tab_layout.addWidget(stats_card)

        # Personality Traits Card
        traits_card = QFrame(status_tab)
        traits_card.setObjectName("sectionCard")
        traits_vbox = QVBoxLayout(traits_card)
        traits_vbox.setContentsMargins(12, 10, 12, 10)
        traits_vbox.setSpacing(6)

        self._traits_title_label = QLabel("性格傾向", traits_card)
        self._traits_title_label.setObjectName("sectionTitle")
        traits_vbox.addWidget(self._traits_title_label)

        traits_row = QHBoxLayout()
        traits_row.setContentsMargins(0, 0, 0, 0)
        traits_row.setSpacing(6)

        self._trait_coder_label = QLabel("極客 Coder: 0", traits_card)
        self._trait_coder_label.setObjectName("traitBadge")
        self._trait_coder_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._trait_scholar_label = QLabel("學者 Scholar: 0", traits_card)
        self._trait_scholar_label.setObjectName("traitBadge")
        self._trait_scholar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._trait_organizer_label = QLabel("效率控 Organizer: 0", traits_card)
        self._trait_organizer_label.setObjectName("traitBadge")
        self._trait_organizer_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        traits_row.addWidget(self._trait_coder_label, 1)
        traits_row.addWidget(self._trait_scholar_label, 1)
        traits_row.addWidget(self._trait_organizer_label, 1)
        traits_vbox.addLayout(traits_row)

        status_tab_layout.addWidget(traits_card)

        # Quick Interaction + Custom Pomodoro Controls
        actions_row = QHBoxLayout()
        actions_row.setContentsMargins(0, 0, 0, 0)
        actions_row.setSpacing(8)

        self._pet_button = QPushButton("摸頭", status_tab)
        self._pet_button.setObjectName("actionButton")
        self._pet_button.clicked.connect(self._on_pet_clicked)

        self._feed_button = QPushButton("餵小餅乾", status_tab)
        self._feed_button.setObjectName("actionButton")
        self._feed_button.clicked.connect(self._on_feed_clicked)

        self._pomodoro_button = QPushButton(f"開始 {default_pomo_mins} 分鐘番茄鐘", status_tab)
        self._pomodoro_button.setObjectName("primaryButton")
        self._pomodoro_button.clicked.connect(self._on_pomodoro_clicked)

        actions_row.addWidget(self._pet_button)
        actions_row.addWidget(self._feed_button)
        actions_row.addWidget(self._pomodoro_button, 1)

        status_tab_layout.addLayout(actions_row)

        pomodoro_cfg_row = QHBoxLayout()
        pomodoro_cfg_row.setContentsMargins(0, 0, 0, 0)
        pomodoro_cfg_row.setSpacing(6)

        self._pomo_label = QLabel("專注時長", status_tab)
        self._pomo_label.setObjectName("statLabel")
        pomodoro_cfg_row.addWidget(self._pomo_label)

        self._pomodoro_minutes_spin = QSpinBox(status_tab)
        self._pomodoro_minutes_spin.setObjectName("pomodoroSpin")
        self._pomodoro_minutes_spin.setRange(1, 1440)
        self._pomodoro_minutes_spin.setSuffix(" 分")
        self._pomodoro_minutes_spin.setValue(default_pomo_mins)
        self._pomodoro_minutes_spin.valueChanged.connect(self._on_pomodoro_minutes_changed)
        pomodoro_cfg_row.addWidget(self._pomodoro_minutes_spin)

        self._pomodoro_preset_values: tuple[int, ...] = tuple(presets)
        preset_buttons: list[QPushButton] = []
        for preset_min in presets:
            btn = QPushButton(f"{preset_min}分", status_tab)
            btn.setObjectName("presetButton")
            btn.clicked.connect(
                lambda _checked=False, m=preset_min: self._pomodoro_minutes_spin.setValue(m)
            )
            pomodoro_cfg_row.addWidget(btn)
            preset_buttons.append(btn)
        self._pomodoro_preset_buttons: tuple[QPushButton, ...] = tuple(preset_buttons)
        pomodoro_cfg_row.addStretch(1)

        status_tab_layout.addLayout(pomodoro_cfg_row)

        # Todos & Reminders Card
        todo_card = QFrame(status_tab)
        todo_card.setObjectName("sectionCard")
        todo_vbox = QVBoxLayout(todo_card)
        todo_vbox.setContentsMargins(12, 10, 12, 10)
        todo_vbox.setSpacing(8)

        todo_header_row = QHBoxLayout()
        todo_header_row.setContentsMargins(0, 0, 0, 0)
        todo_header_row.setSpacing(6)

        self._todo_title_label = QLabel("待辦與提醒", todo_card)
        self._todo_title_label.setObjectName("sectionTitle")
        todo_header_row.addWidget(self._todo_title_label)
        todo_header_row.addStretch(1)

        self._delete_todo_button = QPushButton("刪除選取", todo_card)
        self._delete_todo_button.setObjectName("dangerButton")
        self._delete_todo_button.setEnabled(False)
        self._delete_todo_button.clicked.connect(self._on_delete_todo_clicked)
        todo_header_row.addWidget(self._delete_todo_button)

        todo_vbox.addLayout(todo_header_row)

        todo_input_row = QHBoxLayout()
        todo_input_row.setContentsMargins(0, 0, 0, 0)
        todo_input_row.setSpacing(6)

        self._todo_input = QLineEdit(todo_card)
        self._todo_input.setObjectName("todoInput")
        self._todo_input.setPlaceholderText("輸入新待辦事項，按 Enter 新增...")
        self._todo_input.returnPressed.connect(self._on_add_todo_clicked)
        todo_input_row.addWidget(self._todo_input, 1)

        self._todo_bell_button = QPushButton("🔔", todo_card)
        self._todo_bell_button.setObjectName("todoBellButton")
        self._todo_bell_button.setCheckable(True)
        self._todo_bell_button.setChecked(False)
        self._todo_bell_button.toggled.connect(self._on_todo_bell_toggled)
        todo_input_row.addWidget(self._todo_bell_button)

        self._add_todo_button = QPushButton("新增", todo_card)
        self._add_todo_button.setObjectName("primaryButton")
        self._add_todo_button.clicked.connect(self._on_add_todo_clicked)
        todo_input_row.addWidget(self._add_todo_button)

        todo_vbox.addLayout(todo_input_row)

        self._todo_reminder_bar = QFrame(todo_card)
        self._todo_reminder_bar.setObjectName("todoReminderBar")
        rem_vbox = QVBoxLayout(self._todo_reminder_bar)
        rem_vbox.setContentsMargins(8, 6, 8, 6)
        rem_vbox.setSpacing(5)

        rem_top = QHBoxLayout()
        rem_top.setContentsMargins(0, 0, 0, 0)
        rem_top.setSpacing(5)
        self._todo_rem_label = QLabel("🔔 提醒時間", self._todo_reminder_bar)
        self._todo_rem_label.setObjectName("statLabel")
        rem_top.addWidget(self._todo_rem_label)
        rem_top.addStretch(1)
        self._todo_rem_presets: list[tuple[int, QPushButton]] = []
        for mins in (10, 30, 60):
            pbtn = QPushButton(f"+{mins}分", self._todo_reminder_bar)
            pbtn.setObjectName("presetButton")
            pbtn.clicked.connect(lambda _c=False, m=mins: self._set_todo_reminder_offset(m))
            rem_top.addWidget(pbtn)
            self._todo_rem_presets.append((mins, pbtn))
        rem_vbox.addLayout(rem_top)

        rem_bottom = QHBoxLayout()
        rem_bottom.setContentsMargins(0, 0, 0, 0)
        rem_bottom.setSpacing(6)
        self._todo_reminder_dt = QDateTimeEdit(self._todo_reminder_bar)
        self._todo_reminder_dt.setObjectName("todoReminderDt")
        self._todo_reminder_dt.setDisplayFormat("yyyy-MM-dd HH:mm")
        self._todo_reminder_dt.setCalendarPopup(True)
        self._todo_reminder_dt.setDateTime(QDateTime.currentDateTime().addSecs(1800))
        rem_bottom.addWidget(self._todo_reminder_dt, 1)

        self._todo_rem_clear_button = QPushButton("取消提醒", self._todo_reminder_bar)
        self._todo_rem_clear_button.setObjectName("actionButton")
        self._todo_rem_clear_button.clicked.connect(lambda: self._todo_bell_button.setChecked(False))
        rem_bottom.addWidget(self._todo_rem_clear_button)
        rem_vbox.addLayout(rem_bottom)

        self._todo_reminder_bar.hide()
        todo_vbox.addWidget(self._todo_reminder_bar)

        self._todo_list = QListWidget(todo_card)
        self._todo_list.setObjectName("todoList")
        self._todo_list.itemChanged.connect(self._on_todo_item_changed)
        self._todo_list.itemDoubleClicked.connect(self._on_todo_item_double_clicked)
        self._todo_list.currentItemChanged.connect(self._on_todo_selection_changed)
        self._todo_list.installEventFilter(self)
        todo_vbox.addWidget(self._todo_list, 1)

        status_tab_layout.addWidget(todo_card, 1)

        self._tab_widget.addTab(status_tab, "狀態與待辦")

        # --- Tab 1: Quick Notes (EventBus async read-only viewer) ---
        notes_tab = QWidget(self._tab_widget)
        notes_tab_layout = QVBoxLayout(notes_tab)
        notes_tab_layout.setContentsMargins(0, 8, 0, 0)
        notes_tab_layout.setSpacing(8)

        notes_card = QFrame(notes_tab)
        notes_card.setObjectName("sectionCard")
        notes_vbox = QVBoxLayout(notes_card)
        notes_vbox.setContentsMargins(12, 10, 12, 10)
        notes_vbox.setSpacing(8)

        notes_bar = QHBoxLayout()
        notes_bar.setContentsMargins(0, 0, 0, 0)
        notes_bar.setSpacing(6)

        self._notes_label = QLabel("筆記檔案", notes_card)
        self._notes_label.setObjectName("sectionTitle")
        notes_bar.addWidget(self._notes_label)

        self._notes_combo = QComboBox(notes_card)
        self._notes_combo.setObjectName("notesCombo")
        self._notes_combo.currentTextChanged.connect(self._on_notes_combo_changed)
        notes_bar.addWidget(self._notes_combo, 1)

        self._refresh_notes_button = QPushButton("重新整理", notes_card)
        self._refresh_notes_button.setObjectName("actionButton")
        self._refresh_notes_button.clicked.connect(self._on_refresh_notes_clicked)
        notes_bar.addWidget(self._refresh_notes_button)

        notes_vbox.addLayout(notes_bar)

        self._notes_notice_label = QLabel("", notes_card)
        self._notes_notice_label.setObjectName("notesNoticeLabel")
        self._notes_notice_label.setWordWrap(True)
        self._notes_notice_label.hide()
        notes_vbox.addWidget(self._notes_notice_label)

        self._notes_viewer = QPlainTextEdit(notes_card)
        self._notes_viewer.setObjectName("notesViewer")
        self._notes_viewer.setReadOnly(True)
        self._notes_viewer.setPlaceholderText("尚未載入筆記內容，切換分頁或按「重新整理」即可查看...")
        notes_vbox.addWidget(self._notes_viewer, 1)

        notes_tab_layout.addWidget(notes_card, 1)
        self._tab_widget.addTab(notes_tab, "快速筆記")

        # --- Tab 2: Long-Term Memories (FR-C05 / #9) ---
        memories_tab = QWidget(self._tab_widget)
        memories_tab_layout = QVBoxLayout(memories_tab)
        memories_tab_layout.setContentsMargins(0, 8, 0, 0)
        memories_tab_layout.setSpacing(8)

        memories_card = QFrame(memories_tab)
        memories_card.setObjectName("sectionCard")
        mem_vbox = QVBoxLayout(memories_card)
        mem_vbox.setContentsMargins(12, 10, 12, 10)
        mem_vbox.setSpacing(8)

        mem_search_row = QHBoxLayout()
        mem_search_row.setContentsMargins(0, 0, 0, 0)
        mem_search_row.setSpacing(6)

        self._memory_search_input = QLineEdit(memories_card)
        self._memory_search_input.setObjectName("memorySearchInput")
        self._memory_search_input.setPlaceholderText("搜尋記憶關鍵字或分類...")
        self._memory_search_input.returnPressed.connect(self._on_search_memories_clicked)
        mem_search_row.addWidget(self._memory_search_input, 1)

        self._search_memories_button = QPushButton("搜尋", memories_card)
        self._search_memories_button.setObjectName("actionButton")
        self._search_memories_button.clicked.connect(self._on_search_memories_clicked)
        mem_search_row.addWidget(self._search_memories_button)

        mem_vbox.addLayout(mem_search_row)

        self._memory_list = QListWidget(memories_card)
        self._memory_list.setObjectName("memoryList")
        self._memory_list.currentItemChanged.connect(self._on_memory_selection_changed)
        self._memory_list.installEventFilter(self)
        mem_vbox.addWidget(self._memory_list, 1)

        mem_meta_row = QHBoxLayout()
        mem_meta_row.setContentsMargins(0, 0, 0, 0)
        mem_meta_row.setSpacing(6)

        self._memory_category_combo = QComboBox(memories_card)
        self._memory_category_combo.setObjectName("memoryCategoryCombo")
        for cat_key in _MEMORY_CATEGORY_KEYS:
            self._memory_category_combo.addItem(cat_key, cat_key)
        mem_meta_row.addWidget(self._memory_category_combo, 1)

        self._memory_imp_label = QLabel("重要度", memories_card)
        self._memory_imp_label.setObjectName("statLabel")
        mem_meta_row.addWidget(self._memory_imp_label)

        self._memory_importance_spin = QSpinBox(memories_card)
        self._memory_importance_spin.setObjectName("memoryImportanceSpin")
        self._memory_importance_spin.setRange(1, 5)
        self._memory_importance_spin.setValue(2)
        mem_meta_row.addWidget(self._memory_importance_spin)

        mem_vbox.addLayout(mem_meta_row)

        self._memory_input = QLineEdit(memories_card)
        self._memory_input.setObjectName("memoryInput")
        self._memory_input.setPlaceholderText("輸入新記憶或修改選取的記憶內容...")
        mem_vbox.addWidget(self._memory_input)

        mem_btn_row = QHBoxLayout()
        mem_btn_row.setContentsMargins(0, 0, 0, 0)
        mem_btn_row.setSpacing(6)

        self._add_memory_button = QPushButton("新增記憶", memories_card)
        self._add_memory_button.setObjectName("primaryButton")
        self._add_memory_button.clicked.connect(self._on_add_memory_clicked)
        mem_btn_row.addWidget(self._add_memory_button)

        self._update_memory_button = QPushButton("儲存修改", memories_card)
        self._update_memory_button.setObjectName("actionButton")
        self._update_memory_button.setEnabled(False)
        self._update_memory_button.clicked.connect(self._on_update_memory_clicked)
        mem_btn_row.addWidget(self._update_memory_button)

        self._delete_memory_button = QPushButton("刪除", memories_card)
        self._delete_memory_button.setObjectName("dangerButton")
        self._delete_memory_button.setEnabled(False)
        self._delete_memory_button.clicked.connect(self._on_delete_memory_clicked)
        mem_btn_row.addWidget(self._delete_memory_button)

        mem_vbox.addLayout(mem_btn_row)

        memories_tab_layout.addWidget(memories_card, 1)
        self._tab_widget.addTab(memories_tab, "長期記憶")

        # --- Tab 3: Accessory Wardrobe (N1) & Daily Companion Quests (N2) ---
        wardrobe_tab = QWidget(self._tab_widget)
        wardrobe_tab_layout = QVBoxLayout(wardrobe_tab)
        wardrobe_tab_layout.setContentsMargins(0, 8, 0, 0)
        wardrobe_tab_layout.setSpacing(10)

        # Card 1: Accessory Wardrobe
        wardrobe_card = QFrame(wardrobe_tab)
        wardrobe_card.setObjectName("sectionCard")
        wardrobe_vbox = QVBoxLayout(wardrobe_card)
        wardrobe_vbox.setContentsMargins(12, 10, 12, 10)
        wardrobe_vbox.setSpacing(8)

        self._wardrobe_title_label = QLabel("🎀 棉花糖配飾衣櫥", wardrobe_card)
        self._wardrobe_title_label.setObjectName("sectionTitle")
        wardrobe_vbox.addWidget(self._wardrobe_title_label)

        self._wardrobe_subtitle_label = QLabel("", wardrobe_card)
        self._wardrobe_subtitle_label.setObjectName("wardrobeSubtitle")
        self._wardrobe_subtitle_label.setWordWrap(True)
        wardrobe_vbox.addWidget(self._wardrobe_subtitle_label)

        self._wardrobe_grid = QGridLayout()
        self._wardrobe_grid.setContentsMargins(0, 0, 0, 0)
        self._wardrobe_grid.setHorizontalSpacing(8)
        self._wardrobe_grid.setVerticalSpacing(8)
        self._wardrobe_grid.setColumnStretch(0, 1)
        self._wardrobe_grid.setColumnStretch(1, 1)
        wardrobe_vbox.addLayout(self._wardrobe_grid)

        wardrobe_tab_layout.addWidget(wardrobe_card)

        # Card 2: Daily Companion Quests
        quests_card = QFrame(wardrobe_tab)
        quests_card.setObjectName("sectionCard")
        quests_vbox = QVBoxLayout(quests_card)
        quests_vbox.setContentsMargins(12, 10, 12, 10)
        quests_vbox.setSpacing(8)

        quests_header = QHBoxLayout()
        quests_header.setContentsMargins(0, 0, 0, 0)
        quests_header.setSpacing(6)

        self._quests_title_label = QLabel("🎯 每日陪伴小任務", quests_card)
        self._quests_title_label.setObjectName("sectionTitle")
        quests_header.addWidget(self._quests_title_label)
        quests_header.addStretch(1)

        self._quests_progress_badge = QLabel("今日進度 0 / 3", quests_card)
        self._quests_progress_badge.setObjectName("questProgressBadge")
        quests_header.addWidget(self._quests_progress_badge)

        quests_vbox.addLayout(quests_header)

        self._quests_rows_layout = QVBoxLayout()
        self._quests_rows_layout.setContentsMargins(0, 0, 0, 0)
        self._quests_rows_layout.setSpacing(6)
        quests_vbox.addLayout(self._quests_rows_layout)

        self._claim_quest_reward_button = QPushButton("", quests_card)
        self._claim_quest_reward_button.setObjectName("questRewardButton")
        self._claim_quest_reward_button.setEnabled(False)
        self._claim_quest_reward_button.clicked.connect(self._on_claim_quest_reward_clicked)
        quests_vbox.addWidget(self._claim_quest_reward_button)

        wardrobe_tab_layout.addWidget(quests_card)
        wardrobe_tab_layout.addStretch(1)

        self._tab_widget.addTab(wardrobe_tab, "衣櫥與任務")

        root_layout.addWidget(self._tab_widget, 1)

        # Non-blocking banner & Pomodoro countdown timers
        self._level_up_timer = QTimer(self)
        self._level_up_timer.setSingleShot(True)
        self._level_up_timer.timeout.connect(self._level_up_banner.hide)

        self._pomodoro_timer = QTimer(self)
        self._pomodoro_timer.setInterval(1_000)
        self._pomodoro_timer.timeout.connect(self._update_pomodoro_countdown)

        # Subscribe to EventBus events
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
    # Inspection properties
    # ------------------------------------------------------------------

    @property
    def last_stats(self) -> StatsUpdatedPayload | None:
        return self._last_stats

    @property
    def todo_items(self) -> tuple[TodoItemView, ...]:
        return self._todo_items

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
        return self._todo_input

    @property
    def add_todo_button(self) -> QPushButton:
        return self._add_todo_button

    @property
    def delete_todo_button(self) -> QPushButton:
        return self._delete_todo_button

    @property
    def todo_list(self) -> QListWidget:
        return self._todo_list

    @property
    def mute_button(self) -> QPushButton:
        return self._mute_button

    @property
    def volume_slider(self) -> QSlider:
        return self._volume_slider

    @property
    def notes_combo(self) -> QComboBox:
        return self._notes_combo

    @property
    def refresh_notes_button(self) -> QPushButton:
        return self._refresh_notes_button

    @property
    def notes_viewer(self) -> QPlainTextEdit:
        return self._notes_viewer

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
        return self._last_accessories

    @property
    def last_daily_quests(self) -> DailyQuestsPayload:
        return self._last_daily_quests

    @property
    def accessory_buttons(self) -> dict[str, QPushButton]:
        return dict(self._accessory_buttons)

    @property
    def daily_quest_labels(self) -> tuple[QLabel, ...]:
        return tuple(self._daily_quest_labels)

    @property
    def claim_quest_reward_button(self) -> QPushButton:
        return self._claim_quest_reward_button

    def _t(self, key: str, **kwargs: Any) -> str:
        strings = _I18N.get(self._language, _I18N["zh_TW"])
        template = strings.get(key, _I18N["zh_TW"].get(key, key))
        return template.format(**kwargs) if kwargs else template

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

    def refresh_daily_summary(self, payload: DailySummaryPayload | Any) -> None:
        """Update the daily companion summary & streak strip."""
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

    def _render_accessories(self) -> None:
        items = self._last_accessories.items
        # Rebuild buttons cleanly if catalog IDs changed
        existing_ids = list(self._accessory_buttons.keys())
        incoming_ids = [item.id for item in items]
        if existing_ids != incoming_ids:
            for btn in self._accessory_buttons.values():
                self._wardrobe_grid.removeWidget(btn)
                btn.deleteLater()
            self._accessory_buttons.clear()
            for idx, item in enumerate(items):
                btn = QPushButton(self)
                btn.setObjectName("accessoryButton")
                btn.setCheckable(True)
                btn.clicked.connect(
                    lambda _checked=False, acc_id=item.id: self._on_accessory_clicked(acc_id)
                )
                row, col = divmod(idx, 2)
                self._wardrobe_grid.addWidget(btn, row, col)
                self._accessory_buttons[item.id] = btn

        for item in items:
            btn = self._accessory_buttons.get(item.id)
            if btn is None:
                continue
            name = item.name_en if self._language == "en" else item.name_zh
            hint = item.unlock_hint_en if self._language == "en" else item.unlock_hint_zh
            blocker = QSignalBlocker(btn)
            try:
                if item.unlocked:
                    btn.setEnabled(True)
                    btn.setChecked(item.equipped)
                    status_tag = self._t("acc_equipped") if item.equipped else self._t("acc_wear")
                    btn.setText(f"{name}\n{status_tag}")
                    btn.setToolTip(f"{name} — {status_tag}")
                else:
                    btn.setEnabled(False)
                    btn.setChecked(False)
                    btn.setText(f"{name}\n{self._t('acc_locked_prefix')}{hint}")
                    btn.setToolTip(hint)
            finally:
                del blocker

    def refresh_accessories(self, payload: AccessoriesUpdatedPayload | Any) -> None:
        """Update Marshmallow's wardrobe buttons from `ACCESSORIES_UPDATED`."""
        if self._cleaned_up:
            return
        if isinstance(payload, AccessoriesUpdatedPayload):
            self._last_accessories = payload
        elif isinstance(payload, dict):
            raw_items = payload.get("items", ())
            parsed_items = tuple(
                item
                if isinstance(item, AccessoryItemView)
                else AccessoryItemView(
                    id=str(item.get("id", "")),
                    slot=str(item.get("slot", "")),
                    name_zh=str(item.get("name_zh", "")),
                    name_en=str(item.get("name_en", "")),
                    unlock_hint_zh=str(item.get("unlock_hint_zh", "")),
                    unlock_hint_en=str(item.get("unlock_hint_en", "")),
                    unlocked=bool(item.get("unlocked", False)),
                    equipped=bool(item.get("equipped", False)),
                )
                for item in raw_items
            )
            self._last_accessories = AccessoriesUpdatedPayload(
                items=parsed_items,
                active_ids=tuple(str(x) for x in payload.get("active_ids", ())),
            )
        else:
            self._last_accessories = AccessoriesUpdatedPayload(
                items=tuple(getattr(payload, "items", ())),
                active_ids=tuple(getattr(payload, "active_ids", ())),
            )
        self._render_accessories()

    def _render_daily_quests(self) -> None:
        quests = self._last_daily_quests
        items = quests.items
        done_count = sum(1 for item in items if item.completed)
        total_count = max(len(items), 3)
        self._quests_progress_badge.setText(
            self._t("quests_progress", done=done_count, total=total_count)
        )

        # Sync row labels
        while len(self._daily_quest_labels) > len(items):
            lbl = self._daily_quest_labels.pop()
            self._quests_rows_layout.removeWidget(lbl)
            lbl.deleteLater()
        while len(self._daily_quest_labels) < len(items):
            lbl = QLabel("", self)
            lbl.setObjectName("questRowLabel")
            lbl.setWordWrap(True)
            self._quests_rows_layout.addWidget(lbl)
            self._daily_quest_labels.append(lbl)

        for lbl, item in zip(self._daily_quest_labels, items, strict=True):
            title = item.title_en if self._language == "en" else item.title_zh
            icon = "✅" if item.completed else "⬜"
            lbl.setText(f"{icon}  {title}  ({item.progress}/{item.target})")
            lbl.setProperty("completed", "true" if item.completed else "false")
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)

        reward_xp = max(1, int(quests.reward_xp or 30))
        if quests.reward_claimed:
            self._claim_quest_reward_button.setEnabled(False)
            self._claim_quest_reward_button.setText(self._t("quests_claim_done"))
        elif quests.all_completed:
            self._claim_quest_reward_button.setEnabled(True)
            self._claim_quest_reward_button.setText(
                self._t("quests_claim_ready", xp=reward_xp)
            )
        else:
            self._claim_quest_reward_button.setEnabled(False)
            self._claim_quest_reward_button.setText(
                self._t("quests_claim_pending", xp=reward_xp)
            )

    def refresh_daily_quests(self, payload: DailyQuestsPayload | Any) -> None:
        """Update the Daily Companion Quests card from `DAILY_QUESTS_UPDATED`."""
        if self._cleaned_up:
            return
        if isinstance(payload, DailyQuestsPayload):
            self._last_daily_quests = payload
        elif isinstance(payload, dict):
            raw_items = payload.get("items", ())
            parsed_items = tuple(
                item
                if isinstance(item, DailyQuestItemView)
                else DailyQuestItemView(
                    quest_id=str(item.get("quest_id", "")),
                    title_zh=str(item.get("title_zh", "")),
                    title_en=str(item.get("title_en", "")),
                    progress=int(item.get("progress", 0)),
                    target=int(item.get("target", 1)),
                    completed=bool(item.get("completed", False)),
                )
                for item in raw_items
            )
            self._last_daily_quests = DailyQuestsPayload(
                date_str=str(payload.get("date_str", "")),
                items=parsed_items,
                all_completed=bool(payload.get("all_completed", False)),
                reward_claimed=bool(payload.get("reward_claimed", False)),
                reward_xp=int(payload.get("reward_xp", 30)),
            )
        else:
            self._last_daily_quests = DailyQuestsPayload(
                date_str=str(getattr(payload, "date_str", "")),
                items=tuple(getattr(payload, "items", ())),
                all_completed=bool(getattr(payload, "all_completed", False)),
                reward_claimed=bool(getattr(payload, "reward_claimed", False)),
                reward_xp=int(getattr(payload, "reward_xp", 30)),
            )
        self._render_daily_quests()

    def set_language(self, language: str) -> str:
        """Switch panel language (`'zh_TW'` or `'en'`) and re-render all visible UI text."""
        normalized = _normalize_language(language)
        self._language = normalized
        if not self._cleaned_up:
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

        self._wardrobe_title_label.setText(self._t("wardrobe_title"))
        self._wardrobe_subtitle_label.setText(self._t("wardrobe_subtitle"))
        self._quests_title_label.setText(self._t("quests_title"))
        self._render_accessories()
        self._render_daily_quests()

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
        self._todo_input.setPlaceholderText(self._t("todo_placeholder"))
        self._todo_bell_button.setToolTip(self._t("todo_bell_tooltip"))
        self._todo_rem_label.setText(self._t("todo_rem_label"))
        self._todo_rem_clear_button.setText(self._t("todo_rem_clear"))
        for mins, pbtn in self._todo_rem_presets:
            pbtn.setText(self._t(f"todo_rem_{mins}"))
        self._add_todo_button.setText(self._t("add_button"))

        self._notes_label.setText(self._t("notes_label"))
        self._refresh_notes_button.setText(self._t("refresh_button"))
        self._notes_viewer.setPlaceholderText(self._t("notes_placeholder"))
        if self._last_notes_error:
            self._notes_notice_label.setText(self._t("notes_error", error=self._last_notes_error))
            self._notes_notice_label.show()
        elif self._last_notes_truncated:
            self._notes_notice_label.setText(self._t("notes_truncated"))
            self._notes_notice_label.show()

        self._memory_search_input.setPlaceholderText(self._t("memory_search_placeholder"))
        self._search_memories_button.setText(self._t("search_button"))
        self._memory_imp_label.setText(self._t("memory_importance"))
        self._memory_input.setPlaceholderText(self._t("memory_input_placeholder"))
        self._add_memory_button.setText(self._t("add_memory_button"))
        self._update_memory_button.setText(self._t("update_memory_button"))
        self._delete_memory_button.setText(self._t("delete_button"))

        # Refresh memory category combo labels preserving current selection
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

        # Re-render dynamic list rows & countdown banner in the active language
        if self._todo_items:
            self._rebuild_todo_list_widget()
        if self._memory_items:
            self._rebuild_memory_list_widget()
        if self._active_pomodoro_due is not None:
            self._update_pomodoro_countdown()

    def update_config(self, config: AppConfig) -> None:
        """Apply live configuration changes (pet name, default Pomodoro minutes)."""
        self._config = config
        if self._cleaned_up:
            return
        self.setWindowTitle(self._t("window_title", name=config.pet.name))
        if hasattr(self, "_name_label"):
            self._name_label.setText(f"☁️ {config.pet.name}")
        default_mins = max(1, int(getattr(config.assistant, "default_pomodoro_minutes", 25)))
        self._pomodoro_minutes_spin.setValue(default_mins)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def refresh_stats(self, payload: StatsUpdatedPayload | Any) -> None:
        """Update all nurturing bars, level, affinity, and personality trait counters."""
        if self._cleaned_up:
            return

        if isinstance(payload, StatsUpdatedPayload):
            level = payload.level
            xp = payload.xp
            xp_next = payload.xp_next
            energy = payload.energy
            mood = payload.mood
            affinity = payload.affinity
            trait_coder = getattr(payload, "trait_coder", 0)
            trait_scholar = getattr(payload, "trait_scholar", 0)
            trait_organizer = getattr(payload, "trait_organizer", 0)
            leveled_up = bool(getattr(payload, "leveled_up", False))
            title_zh = str(getattr(payload, "title_zh", "") or "")
            title_en = str(getattr(payload, "title_en", "") or "")
            badges = tuple(str(b) for b in getattr(payload, "badges", ()) or ())
            self._last_stats = payload
        elif isinstance(payload, dict):
            level = int(payload.get("level", 1))
            xp = int(payload.get("xp", 0))
            xp_next = int(payload.get("xp_next", 100))
            energy = int(payload.get("energy", 0))
            mood = int(payload.get("mood", 0))
            affinity = int(payload.get("affinity", 0))
            trait_coder = int(payload.get("trait_coder", 0))
            trait_scholar = int(payload.get("trait_scholar", 0))
            trait_organizer = int(payload.get("trait_organizer", 0))
            leveled_up = bool(payload.get("leveled_up", False))
            title_zh = str(payload.get("title_zh", "") or "")
            title_en = str(payload.get("title_en", "") or "")
            badges = tuple(str(b) for b in payload.get("badges", ()) or ())
        else:
            level = int(getattr(payload, "level", 1))
            xp = int(getattr(payload, "xp", 0))
            xp_next = int(getattr(payload, "xp_next", 100))
            energy = int(getattr(payload, "energy", 0))
            mood = int(getattr(payload, "mood", 0))
            affinity = int(getattr(payload, "affinity", 0))
            trait_coder = int(getattr(payload, "trait_coder", 0))
            trait_scholar = int(getattr(payload, "trait_scholar", 0))
            trait_organizer = int(getattr(payload, "trait_organizer", 0))
            leveled_up = bool(getattr(payload, "leveled_up", False))
            title_zh = str(getattr(payload, "title_zh", "") or "")
            title_en = str(getattr(payload, "title_en", "") or "")
            badges = tuple(str(b) for b in getattr(payload, "badges", ()) or ())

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
        """Rebuild the todo & reminder checklist from TodosUpdatedPayload."""
        if self._cleaned_up:
            return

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

        self._todo_items = tuple(normalized)
        self._rebuild_todo_list_widget()
        self._delete_todo_button.setEnabled(self._todo_list.currentItem() is not None)
        self._sync_pomodoro_from_todos()

    def _rebuild_todo_list_widget(self) -> None:
        blocker = QSignalBlocker(self._todo_list)
        try:
            self._todo_list.clear()
            for item_view in self._todo_items:
                list_item = QListWidgetItem(_format_todo_text(item_view, self._language))
                list_item.setData(_TODO_ID_ROLE, item_view.id)
                list_item.setData(_TODO_STATUS_ROLE, item_view.status)
                flags = (
                    list_item.flags()
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                )
                list_item.setFlags(flags)
                if item_view.status == "done":
                    list_item.setCheckState(Qt.CheckState.Checked)
                else:
                    list_item.setCheckState(Qt.CheckState.Unchecked)
                self._todo_list.addItem(list_item)
        finally:
            del blocker

    @property
    def todo_bell_button(self) -> QPushButton:
        return self._todo_bell_button

    @property
    def todo_reminder_dt(self) -> QDateTimeEdit:
        return self._todo_reminder_dt

    def _on_todo_bell_toggled(self, checked: bool) -> None:
        if checked:
            self._todo_reminder_dt.setDateTime(QDateTime.currentDateTime().addSecs(1800))
            self._todo_reminder_bar.show()
        else:
            self._todo_reminder_bar.hide()

    def _set_todo_reminder_offset(self, minutes: int) -> None:
        target = datetime.now() + timedelta(minutes=max(1, int(minutes)))
        self._todo_reminder_dt.setDateTime(
            QDateTime(target.year, target.month, target.day, target.hour, target.minute, 0)
        )
        if not self._todo_bell_button.isChecked():
            self._todo_bell_button.setChecked(True)

    def add_todo(
        self,
        title: str,
        *,
        kind: str = "todo",
        due_minutes: int | None = None,
        due_at: str | None = None,
    ) -> bool:
        """Emit CREATE_TODO for a non-empty todo title (with optional reminder time)."""
        if self._cleaned_up:
            return False
        cleaned = title.strip()
        if not cleaned:
            return False

        resolved_kind = kind
        resolved_due_at = due_at
        if resolved_due_at is None and due_minutes is None and self._todo_bell_button.isChecked():
            dt_val = self._todo_reminder_dt.dateTime().toPython()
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
        """Emit COMPLETE_TODO for the specified todo_id."""
        if self._cleaned_up:
            return
        self._event_bus.emit_nowait(
            EventName.COMPLETE_TODO,
            TodoActionPayload(todo_id=int(todo_id)),
        )

    def delete_todo(self, todo_id: int) -> None:
        """Emit DELETE_TODO for the specified todo_id."""
        if self._cleaned_up:
            return
        self._event_bus.emit_nowait(
            EventName.DELETE_TODO,
            TodoActionPayload(todo_id=int(todo_id)),
        )

    def delete_selected_todo(self) -> bool:
        """Emit DELETE_TODO for the currently selected list item, if any."""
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

    def request_notes(self, filename: str | None = None) -> None:
        """Emit REQUEST_NOTES to asynchronously load local quick notes."""
        if self._cleaned_up:
            return
        self._event_bus.emit_nowait(
            EventName.REQUEST_NOTES,
            RequestNotesPayload(filename=filename),
        )

    def request_memories(self, query: str = "") -> None:
        """Emit REQUEST_MEMORIES to fetch active long-term memories."""
        if self._cleaned_up:
            return
        self._event_bus.emit_nowait(
            EventName.REQUEST_MEMORIES,
            RequestMemoriesPayload(query=query),
        )

    def refresh_memories(self, payload: MemoriesLoadedPayload | Any) -> None:
        """Rebuild the long-term memories list widget from `MemoriesLoadedPayload`."""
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
        self._rebuild_memory_list_widget()
        has_sel = self._memory_list.currentItem() is not None
        self._update_memory_button.setEnabled(has_sel)
        self._delete_memory_button.setEnabled(has_sel)

    def _rebuild_memory_list_widget(self) -> None:
        blocker = QSignalBlocker(self._memory_list)
        try:
            self._memory_list.clear()
            for item_view in self._memory_items:
                cat_label = self._t(f"cat_{item_view.category}")
                if cat_label == f"cat_{item_view.category}":
                    cat_label = item_view.category
                stars = "★" * max(1, min(5, int(item_view.importance)))
                text = f"[{cat_label} {stars}] {item_view.content}"
                list_item = QListWidgetItem(text)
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
        """Emit ADD_MEMORY for a non-empty memory string."""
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
        """Emit UPDATE_MEMORY for the currently selected memory item."""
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
        """Emit DELETE_MEMORY for the currently selected memory item."""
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
        """Stop timers and unsubscribe all EventBus handlers (idempotent)."""
        if self._cleaned_up:
            return
        self._cleaned_up = True

        self._level_up_timer.stop()
        self._pomodoro_timer.stop()
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()
        self.hide()

    # ------------------------------------------------------------------
    # Qt event filter for Delete key shortcut on todo list
    # ------------------------------------------------------------------

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() == Qt.Key.Key_Delete
        ):
            if watched is self._todo_list and self.delete_selected_todo():
                event.accept()
                return True
            if watched is self._memory_list and self.delete_selected_memory():
                event.accept()
                return True
        return super().eventFilter(watched, event)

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

    def _on_pet_clicked(self) -> None:
        if not self._cleaned_up:
            self._event_bus.emit_nowait(EventName.PET_PETTED, PetPettedPayload(intensity=1.0))

    def _on_feed_clicked(self) -> None:
        if not self._cleaned_up:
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

    def _on_add_todo_clicked(self) -> None:
        self.add_todo(self._todo_input.text())

    def _on_delete_todo_clicked(self) -> None:
        self.delete_selected_todo()

    def _on_todo_selection_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        self._delete_todo_button.setEnabled(current is not None)

    def _on_todo_item_changed(self, item: QListWidgetItem) -> None:
        if self._cleaned_up:
            return
        status = item.data(_TODO_STATUS_ROLE)
        todo_id = item.data(_TODO_ID_ROLE)
        if todo_id is None or status == "done":
            return
        if item.checkState() == Qt.CheckState.Checked:
            item.setData(_TODO_STATUS_ROLE, "done")
            self.complete_todo(int(todo_id))

    def _on_todo_item_double_clicked(self, item: QListWidgetItem) -> None:
        if self._cleaned_up:
            return
        status = item.data(_TODO_STATUS_ROLE)
        todo_id = item.data(_TODO_ID_ROLE)
        if todo_id is None or status == "done":
            return
        blocker = QSignalBlocker(self._todo_list)
        try:
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(_TODO_STATUS_ROLE, "done")
        finally:
            del blocker
        self.complete_todo(int(todo_id))

    def _on_tab_changed(self, index: int) -> None:
        if self._cleaned_up:
            return
        if index == self._NOTES_TAB_INDEX:
            selected = self._notes_combo.currentText().strip() or None
            self.request_notes(selected)
        elif index == self._MEMORIES_TAB_INDEX:
            self.request_memories(self._memory_search_input.text().strip())

    def _on_search_memories_clicked(self) -> None:
        self.request_memories(self._memory_search_input.text().strip())

    def _on_memory_selection_changed(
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

    def _on_add_memory_clicked(self) -> None:
        category = str(self._memory_category_combo.currentData() or "preference")
        importance = int(self._memory_importance_spin.value())
        self.add_memory(self._memory_input.text(), category=category, importance=importance)

    def _on_update_memory_clicked(self) -> None:
        self.update_selected_memory()

    def _on_delete_memory_clicked(self) -> None:
        self.delete_selected_memory()

    def _on_notes_combo_changed(self, filename: str) -> None:
        if self._cleaned_up:
            return
        cleaned = filename.strip()
        if cleaned:
            self.request_notes(cleaned)

    def _on_refresh_notes_clicked(self) -> None:
        selected = self._notes_combo.currentText().strip() or None
        self.request_notes(selected)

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
            selected = self._notes_combo.currentText().strip() or None
            self.request_notes(selected)
        elif self._tab_widget.currentIndex() == self._MEMORIES_TAB_INDEX:
            self.request_memories(self._memory_search_input.text().strip())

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
        if isinstance(payload, LanguageChangedPayload):
            raw = payload.language
        elif isinstance(payload, str):
            raw = payload
        elif hasattr(payload, "language"):
            raw = str(getattr(payload, "language", "zh_TW"))
        else:
            return
        self.set_language(raw)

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
        if self._cleaned_up:
            return
        self.refresh_daily_summary(payload)

    def _on_accessory_clicked(self, accessory_id: str) -> None:
        if self._cleaned_up or not accessory_id:
            return
        self._event_bus.emit_nowait(
            EventName.TOGGLE_ACCESSORY,
            ToggleAccessoryPayload(accessory_id=accessory_id),
        )

    def _on_claim_quest_reward_clicked(self) -> None:
        if self._cleaned_up:
            return
        self._event_bus.emit_nowait(EventName.CLAIM_DAILY_QUEST_REWARD, None)

    def _on_accessories_updated(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        self.refresh_accessories(payload)

    def _on_daily_quests_updated(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        self.refresh_daily_quests(payload)

    def _on_notes_loaded(self, payload: Any) -> None:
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

    def _sync_pomodoro_from_todos(self) -> None:
        now = datetime.now()
        next_title = ""
        next_due: datetime | None = None
        for item in self._todo_items:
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
            self._update_pomodoro_countdown()
            if not self._pomodoro_timer.isActive():
                self._pomodoro_timer.start()
        elif self._active_pomodoro_due is not None:
            self._clear_pomodoro_countdown()

    def _clear_pomodoro_countdown(self) -> None:
        self._active_pomodoro_title = ""
        self._active_pomodoro_due = None
        self._pomodoro_timer.stop()
        self._pomodoro_banner.setText("")
        self._pomodoro_banner.hide()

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
        self._update_pomodoro_countdown()
        if not self._pomodoro_timer.isActive():
            self._pomodoro_timer.start()

    def _on_pomodoro_completed(self, _payload: Any) -> None:
        if not self._cleaned_up:
            self._clear_pomodoro_countdown()


__all__ = ["StatusPanel"]
