"""Compact Marshmallow companion status panel with nurturing stats, audio controls, todos, and notes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QComboBox,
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
    AddMemoryPayload,
    CreateTodoPayload,
    DeleteMemoryPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    LevelUpPayload,
    MemoriesLoadedPayload,
    MemoryItemView,
    MuteChangedPayload,
    NotesLoadedPayload,
    PetPettedPayload,
    PomodoroPayload,
    RequestMemoriesPayload,
    RequestNotesPayload,
    StatsUpdatedPayload,
    TodoActionPayload,
    TodoItemView,
    TodosUpdatedPayload,
    TogglePayload,
    UpdateMemoryPayload,
    VolumePayload,
)

_TODO_ID_ROLE = Qt.ItemDataRole.UserRole
_TODO_STATUS_ROLE = Qt.ItemDataRole.UserRole + 1
_MEMORY_ID_ROLE = Qt.ItemDataRole.UserRole
_MEMORY_CATEGORY_ROLE = Qt.ItemDataRole.UserRole + 1
_MEMORY_CONTENT_ROLE = Qt.ItemDataRole.UserRole + 2
_MEMORY_IMPORTANCE_ROLE = Qt.ItemDataRole.UserRole + 3

_MEMORY_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("preference", "偏好"),
    ("project", "專案"),
    ("habit", "習慣"),
    ("fact", "資訊"),
)
_MEMORY_CATEGORY_LABELS: dict[str, str] = dict(_MEMORY_CATEGORIES)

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
QLineEdit#todoInput, QLineEdit#memorySearchInput, QLineEdit#memoryInput, QSpinBox#pomodoroSpin, QSpinBox#memoryImportanceSpin, QComboBox#notesCombo, QComboBox#memoryCategoryCombo {
    background-color: #FFFFFF;
    color: #3D2E25;
    border: 1.5px solid #C4DDF0;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 9pt;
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
"""


def _format_todo_text(item: TodoItemView) -> str:
    kind_label = _KIND_LABELS.get(item.kind, item.kind)
    prefix = f"[{kind_label}] "
    suffix = f" ({item.due_at})" if item.due_at else ""
    if item.status == "done":
        return f"{prefix}{item.title} [已完成]{suffix}"
    return f"{prefix}{item.title}{suffix}"


class StatusPanel(QWidget):
    """Companion nurturing status window with audio bar, custom Pomodoro, todos, notes, and memories."""

    _LEVEL_UP_BANNER_MS: int = 5_000
    _NOTES_TAB_INDEX: int = 1
    _MEMORIES_TAB_INDEX: int = 2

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
        self._todo_items: tuple[TodoItemView, ...] = ()
        self._memory_items: tuple[MemoryItemView, ...] = ()
        self._active_pomodoro_title: str = ""
        self._active_pomodoro_due: datetime | None = None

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
        self.setStyleSheet(_PANEL_STYLESHEET)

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

        header_vbox.addLayout(header_row)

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

        xp_title = QLabel("經驗值 XP", stats_card)
        xp_title.setObjectName("statLabel")
        self._xp_bar = QProgressBar(stats_card)
        self._xp_bar.setObjectName("xpBar")
        self._xp_bar.setRange(0, 100)
        self._xp_bar.setValue(0)
        self._xp_bar.setFormat("%v / %m XP")

        energy_title = QLabel("體力 Energy", stats_card)
        energy_title.setObjectName("statLabel")
        self._energy_bar = QProgressBar(stats_card)
        self._energy_bar.setObjectName("energyBar")
        self._energy_bar.setRange(0, 100)
        self._energy_bar.setValue(80)
        self._energy_bar.setFormat("%v / 100")

        mood_title = QLabel("心情 Mood", stats_card)
        mood_title.setObjectName("statLabel")
        self._mood_bar = QProgressBar(stats_card)
        self._mood_bar.setObjectName("moodBar")
        self._mood_bar.setRange(0, 100)
        self._mood_bar.setValue(80)
        self._mood_bar.setFormat("%v / 100")

        affinity_title = QLabel("親密度 Affinity", stats_card)
        affinity_title.setObjectName("statLabel")
        self._affinity_label = QLabel("0", stats_card)
        self._affinity_label.setObjectName("affinityLabel")

        stats_layout.addWidget(xp_title, 0, 0)
        stats_layout.addWidget(self._xp_bar, 0, 1)
        stats_layout.addWidget(energy_title, 1, 0)
        stats_layout.addWidget(self._energy_bar, 1, 1)
        stats_layout.addWidget(mood_title, 2, 0)
        stats_layout.addWidget(self._mood_bar, 2, 1)
        stats_layout.addWidget(affinity_title, 3, 0)
        stats_layout.addWidget(self._affinity_label, 3, 1)
        stats_layout.setColumnStretch(1, 1)

        status_tab_layout.addWidget(stats_card)

        # Personality Traits Card
        traits_card = QFrame(status_tab)
        traits_card.setObjectName("sectionCard")
        traits_vbox = QVBoxLayout(traits_card)
        traits_vbox.setContentsMargins(12, 10, 12, 10)
        traits_vbox.setSpacing(6)

        traits_title = QLabel("性格傾向", traits_card)
        traits_title.setObjectName("sectionTitle")
        traits_vbox.addWidget(traits_title)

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

        pomo_label = QLabel("專注時長", status_tab)
        pomo_label.setObjectName("statLabel")
        pomodoro_cfg_row.addWidget(pomo_label)

        self._pomodoro_minutes_spin = QSpinBox(status_tab)
        self._pomodoro_minutes_spin.setObjectName("pomodoroSpin")
        self._pomodoro_minutes_spin.setRange(1, 1440)
        self._pomodoro_minutes_spin.setSuffix(" 分")
        self._pomodoro_minutes_spin.setValue(default_pomo_mins)
        self._pomodoro_minutes_spin.valueChanged.connect(self._on_pomodoro_minutes_changed)
        pomodoro_cfg_row.addWidget(self._pomodoro_minutes_spin)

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

        todo_title = QLabel("待辦與提醒", todo_card)
        todo_title.setObjectName("sectionTitle")
        todo_header_row.addWidget(todo_title)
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

        self._add_todo_button = QPushButton("新增", todo_card)
        self._add_todo_button.setObjectName("primaryButton")
        self._add_todo_button.clicked.connect(self._on_add_todo_clicked)
        todo_input_row.addWidget(self._add_todo_button)

        todo_vbox.addLayout(todo_input_row)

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

        notes_label = QLabel("筆記檔案", notes_card)
        notes_label.setObjectName("sectionTitle")
        notes_bar.addWidget(notes_label)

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
        for cat_key, cat_label in _MEMORY_CATEGORIES:
            self._memory_category_combo.addItem(f"{cat_label} ({cat_key})", cat_key)
        mem_meta_row.addWidget(self._memory_category_combo, 1)

        imp_label = QLabel("重要度", memories_card)
        imp_label.setObjectName("statLabel")
        mem_meta_row.addWidget(imp_label)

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
        ]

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

    def update_config(self, config: AppConfig) -> None:
        """Apply live configuration changes (pet name, default Pomodoro minutes)."""
        self._config = config
        if self._cleaned_up:
            return
        self.setWindowTitle(f"{config.pet.name} — 伴侶狀態面板")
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
        self._trait_coder_label.setText(f"極客 Coder: {max(0, trait_coder)}")
        self._trait_scholar_label.setText(f"學者 Scholar: {max(0, trait_scholar)}")
        self._trait_organizer_label.setText(f"效率控 Organizer: {max(0, trait_organizer)}")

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

        blocker = QSignalBlocker(self._todo_list)
        try:
            self._todo_list.clear()
            for item_view in self._todo_items:
                list_item = QListWidgetItem(_format_todo_text(item_view))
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

        self._delete_todo_button.setEnabled(self._todo_list.currentItem() is not None)
        self._sync_pomodoro_from_todos()

    def add_todo(self, title: str, *, kind: str = "todo", due_minutes: int | None = None) -> bool:
        """Emit CREATE_TODO for a non-empty todo title."""
        if self._cleaned_up:
            return False
        cleaned = title.strip()
        if not cleaned:
            return False
        self._todo_input.clear()
        self._event_bus.emit_nowait(
            EventName.CREATE_TODO,
            CreateTodoPayload(title=cleaned, kind=kind, due_minutes=due_minutes),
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
        blocker = QSignalBlocker(self._memory_list)
        try:
            self._memory_list.clear()
            for item_view in self._memory_items:
                cat_label = _MEMORY_CATEGORY_LABELS.get(item_view.category, item_view.category)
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

        has_sel = self._memory_list.currentItem() is not None
        self._update_memory_button.setEnabled(has_sel)
        self._delete_memory_button.setEnabled(has_sel)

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
        self._mute_button.setText("🔇 已靜音" if self._muted else "🔊 音效")

    def _show_level_up_banner(self, new_level: int) -> None:
        self._level_up_banner.setText(f"恭喜！{self._config.pet.name} 升到 Lv. {new_level} 囉！")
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
        self._pomodoro_button.setText(f"開始 {int(minutes)} 分鐘番茄鐘")

    def _on_pomodoro_clicked(self) -> None:
        if not self._cleaned_up:
            minutes = max(1, int(self._pomodoro_minutes_spin.value()))
            self._event_bus.emit_nowait(
                EventName.CREATE_TODO,
                CreateTodoPayload(title="專注番茄鐘", kind="pomodoro", due_minutes=minutes),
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

        if error:
            self._notes_notice_label.setText(f"讀取筆記失敗：{error}")
            self._notes_notice_label.show()
            self._notes_viewer.setPlainText("")
        else:
            if truncated:
                self._notes_notice_label.setText("檔案較長，僅顯示最新片段內容。")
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
            self._pomodoro_banner.setText(f"🍅 「{self._active_pomodoro_title}」即將完成！")
            self._pomodoro_banner.show()
            return
        mins, secs = divmod(remaining, 60)
        self._pomodoro_banner.setText(
            f"🍅 專注中：{self._active_pomodoro_title} — 剩餘 {mins:02d}:{secs:02d}"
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
