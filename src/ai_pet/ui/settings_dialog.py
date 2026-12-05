"""Graphical Marshmallow Settings Window (FR-E02 / #12) with live zh_TW / en i18n.

Opens on `EventName.OPEN_SETTINGS`, lets users configure Pet, AI Model, Assistant/Hotkeys,
and Sound settings without editing YAML manually, and NEVER displays or writes API keys.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from pydantic import ValidationError

from ai_pet.config import (
    ALL_RADIAL_MENU_ACTIONS,
    AppConfig,
    DEFAULT_RADIAL_MENU_ACTIONS,
    is_api_key_configured,
)
from ai_pet.core.event_bus import (
    EventBus,
    EventName,
    LanguageChangedPayload,
    SettingsSavedPayload,
    SkinChangedPayload,
)
from ai_pet.ui.radial_menu import RADIAL_ACTION_LABELS
from ai_pet.ui.style_helpers import build_input_controls_qss

_SKIN_KEYS: tuple[str, ...] = ("storybook", "flocked_3d")

_PROVIDER_KEYS: tuple[str, ...] = (
    "deepseek",
    "gemini",
    "openai",
    "alibaba",
    "ollama",
    "openai_compatible",
)

_QUIET_MODE_KEYS: tuple[str, ...] = ("mute_all", "alerts_only")

_SETTINGS_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "window_title": "{name} — 偏好設定",
        "header_title": "☁️ {name}偏好設定",
        "close": "關閉",
        "save": "儲存並套用",
        "tab_pet": "外觀與作息",
        "tab_llm": "AI 模型",
        "tab_assistant": "小幫手與快捷鍵",
        "tab_sound": "音效與免打擾",
        "tab_radial": "轉盤選單",
        # Radial tab
        "radial_hint": "勾選 3～8 個想放上右鍵泡泡轉盤的功能（順時針自 12 點鐘排列）。未勾選的功能仍可於控制面板、托盤或對話指令中使用。",
        "radial_count": "已選 {count} / 8 格",
        "radial_up": "上移 ↑",
        "radial_down": "下移 ↓",
        "radial_reset": "還原預設 8 格",
        "radial_count_err": "右鍵轉盤必須勾選 3 至 8 個項目（目前選取了 {count} 個）。",
        # Pet tab
        "lbl_pet_name": "寵物名稱",
        "lbl_skin": "外觀皮膚",
        "skin_storybook": "繪本水彩博美（Storybook）",
        "skin_flocked_3d": "3D 植絨公仔博美（Flocked 3D）",
        "lbl_language": "介面語言",
        "lbl_scale": "視窗縮放倍率",
        "lbl_always_on_top": "置頂顯示",
        "chk_always_on_top": "永遠顯示於最上層（Always on Top）",
        "lbl_roaming": "自主漫步",
        "chk_roaming": "允許閒置時自動在桌面漫步",
        "lbl_auto_start": "開機自動啟動",
        "chk_auto_start": "Windows 登入時自動啟動棉花糖",
        "lbl_quiet_hours": "夜間安靜時段",
        "quiet_to": "至",
        # LLM tab
        "lbl_provider": "模型供應商",
        "prov_deepseek": "DeepSeek (deepseek)",
        "prov_gemini": "Google Gemini (gemini)",
        "prov_openai": "OpenAI (openai)",
        "prov_alibaba": "阿里雲 Qwen / DashScope (alibaba)",
        "prov_ollama": "本機 Ollama（免金鑰） (ollama)",
        "prov_openai_compatible": "自訂 OpenAI 相容端點 (openai_compatible)",
        "lbl_model": "模型名稱",
        "lbl_base_url": "自訂 Base URL",
        "ph_base_url": "留空使用預設端點；Ollama 例：http://localhost:11434/v1",
        "lbl_api_key_env": "金鑰環境變數名稱",
        "lbl_key_status": "金鑰偵測狀態",
        "key_ollama": "ℹ️ 本機 Ollama 模式無需外部 API 金鑰。",
        "key_ok": "✅ 環境變數 {env} 已設定（出於安全考量不顯示金鑰內容）",
        "key_missing": "⚠️ 尚未偵測到 {env}，請於根目錄 .env 填入後重啟或切換供應商。",
        "unset": "(未填寫)",
        "lbl_temperature": "溫度（Temperature）",
        "lbl_timeout": "請求逾時",
        "suf_seconds": " 秒",
        "lbl_context_turns": "短期記憶輪數",
        "suf_turns": " 輪",
        # Assistant tab
        "lbl_pomo_default": "預設番茄鐘時長",
        "suf_minutes": " 分鐘",
        "lbl_fs_dnd": "全螢幕免打擾",
        "chk_fs_dnd": "偵測全螢幕遊戲／影片／簡報時自動免打擾",
        "lbl_fs_hide": "全螢幕自動隱藏",
        "chk_fs_hide": "全螢幕自動免打擾時暫時隱藏寵物視窗",
        "lbl_hotkeys": "全域快捷鍵",
        "chk_hotkeys": "啟用 Windows 全域快捷鍵喚醒",
        "lbl_hotkey_chat": "對話喚醒快捷鍵",
        "lbl_hotkey_todo": "面板喚醒快捷鍵",
        "lbl_hotkey_screenshot": "截圖問答快捷鍵",
        "lbl_proactive_care": "主動關懷",
        "chk_proactive_care": "啟用系統高負載與久坐伸展溫柔提醒",
        "lbl_sit_reminder": "久坐提醒間隔",
        "suf_sit_minutes": " 分鐘（0=停用）",
        "wl_title": "安全白名單啟動項目（別名 → 本機路徑或 https:// 網址）",
        "ph_wl_alias": "別名（如 docs）",
        "ph_wl_target": "https://... 或本機檔案／資料夾路徑",
        "btn_add": "新增",
        "btn_remove": "移除",
        # Sound tab
        "lbl_sound_enabled": "音效總開關",
        "chk_sound_enabled": "啟用輕量互動與提醒音效",
        "lbl_sound_volume": "預設音量",
        "lbl_sound_quiet": "夜間靜音",
        "chk_sound_quiet": "夜間安靜時段遵守靜音規則",
        "lbl_sound_quiet_mode": "夜間靜音模式",
        "qmode_mute_all": "全靜音（互動與提醒皆靜音）",
        "qmode_alerts_only": "僅靜音主動提醒（保留手動互動音效）",
        # Validation / save banners
        "validation_err": "設定驗證失敗（{loc}）：{msg}",
        "saved_ok": "已儲存設定並即時套用完成！",
        "saved_restart": "已儲存設定並套用！（部分外觀項目 {fields} 將於下次啟動完全生效）",
    },
    "en": {
        "window_title": "{name} — Preferences",
        "header_title": "☁️ {name} Preferences",
        "close": "Close",
        "save": "Save & Apply",
        "tab_pet": "Appearance & Schedule",
        "tab_llm": "AI Model",
        "tab_assistant": "Assistant & Hotkeys",
        "tab_sound": "Sound & DND",
        "tab_radial": "Radial Menu",
        # Radial tab
        "radial_hint": "Check 3–8 actions to pin on the right-click bubble wheel (clockwise from 12 o'clock). Unchecked actions stay accessible via Status Panel, Tray, or Chat.",
        "radial_count": "Selected: {count} / 8",
        "radial_up": "Move Up ↑",
        "radial_down": "Move Down ↓",
        "radial_reset": "Reset Defaults",
        "radial_count_err": "Please select between 3 and 8 radial menu actions (currently {count}).",
        # Pet tab
        "lbl_pet_name": "Pet Name",
        "lbl_skin": "Pet Skin",
        "skin_storybook": "Storybook Watercolor (storybook)",
        "skin_flocked_3d": "3D Flocked Figurine (flocked_3d)",
        "lbl_language": "Interface Language",
        "lbl_scale": "Window Scale",
        "lbl_always_on_top": "Always on Top",
        "chk_always_on_top": "Keep pet window above all normal windows",
        "lbl_roaming": "Auto Roaming",
        "chk_roaming": "Allow pet to stroll across desktop while idle",
        "lbl_auto_start": "Launch at Startup",
        "chk_auto_start": "Start Marshmallow automatically when Windows signs in",
        "lbl_quiet_hours": "Quiet Hours",
        "quiet_to": "to",
        # LLM tab
        "lbl_provider": "Model Provider",
        "prov_deepseek": "DeepSeek (deepseek)",
        "prov_gemini": "Google Gemini (gemini)",
        "prov_openai": "OpenAI (openai)",
        "prov_alibaba": "Alibaba Qwen / DashScope (alibaba)",
        "prov_ollama": "Local Ollama (no key required) (ollama)",
        "prov_openai_compatible": "Custom OpenAI-Compatible Endpoint (openai_compatible)",
        "lbl_model": "Model Name",
        "lbl_base_url": "Custom Base URL",
        "ph_base_url": "Leave blank for default; e.g. http://localhost:11434/v1 for Ollama",
        "lbl_api_key_env": "API Key Env Variable",
        "lbl_key_status": "API Key Status",
        "key_ollama": "ℹ️ Local Ollama mode does not require an external API key.",
        "key_ok": "✅ Environment variable {env} is configured (secret value hidden for safety)",
        "key_missing": "⚠️ {env} not detected. Set it in root .env and restart or switch provider.",
        "unset": "(unset)",
        "lbl_temperature": "Temperature",
        "lbl_timeout": "Request Timeout",
        "suf_seconds": " s",
        "lbl_context_turns": "Short-Term Context",
        "suf_turns": " turns",
        # Assistant tab
        "lbl_pomo_default": "Default Pomodoro",
        "suf_minutes": " min",
        "lbl_fs_dnd": "Fullscreen Auto-DND",
        "chk_fs_dnd": "Auto enable DND during fullscreen games, videos, or presentations",
        "lbl_fs_hide": "Hide on Fullscreen",
        "chk_fs_hide": "Temporarily hide pet window during fullscreen Auto-DND",
        "lbl_hotkeys": "Global Hotkeys",
        "chk_hotkeys": "Enable Windows global wake-up hotkeys",
        "lbl_hotkey_chat": "Chat Hotkey",
        "lbl_hotkey_todo": "Status Panel Hotkey",
        "lbl_hotkey_screenshot": "Screenshot Q&A Hotkey",
        "lbl_proactive_care": "Proactive Care",
        "chk_proactive_care": "Gentle alerts for sustained high load and stretch breaks",
        "lbl_sit_reminder": "Stretch Interval",
        "suf_sit_minutes": " min (0=off)",
        "wl_title": "Whitelisted Launcher Items (alias → local path or https:// URL)",
        "ph_wl_alias": "Alias (e.g. docs)",
        "ph_wl_target": "https://... or local file/folder path",
        "btn_add": "Add",
        "btn_remove": "Remove",
        # Sound tab
        "lbl_sound_enabled": "Sound Effects",
        "chk_sound_enabled": "Enable lightweight interaction & reminder sounds",
        "lbl_sound_volume": "Default Volume",
        "lbl_sound_quiet": "Quiet Hours Mute",
        "chk_sound_quiet": "Respect quiet hours mute policy",
        "lbl_sound_quiet_mode": "Quiet Hours Mode",
        "qmode_mute_all": "Mute all (silence both interactions and alerts)",
        "qmode_alerts_only": "Alerts only (keep manual interaction sounds)",
        # Validation / save banners
        "validation_err": "Validation failed ({loc}): {msg}",
        "saved_ok": "Settings saved and applied live!",
        "saved_restart": "Settings saved and applied! ({fields} will fully apply on next launch)",
    },
}

_SETTINGS_STYLESHEET = """
QWidget#settingsDialog {
    background-color: #FFFDF9;
    color: #3D2E25;
}
QLabel#settingsTitle {
    color: #3D2E25;
    font-size: 12pt;
    font-weight: 700;
}
QLabel#keyStatusOk {
    color: #2B7A4B;
    font-size: 8.5pt;
    font-weight: 600;
}
QLabel#keyStatusWarn {
    color: #B45309;
    font-size: 8.5pt;
    font-weight: 600;
}
QLabel#keyStatusInfo {
    color: #3B5F7A;
    font-size: 8.5pt;
    font-weight: 600;
}
QLabel#errorBanner {
    background-color: #FFF1EE;
    color: #9E3F31;
    border: 1px solid #E8BBB2;
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 8.5pt;
}
QLabel#savedBanner {
    background-color: #EBF7EE;
    color: #266A43;
    border: 1px solid #B7E0C4;
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 8.5pt;
}
QTabWidget#settingsTabs::pane {
    border: 1.5px solid #D4E6F2;
    border-radius: 10px;
    background-color: #FFFFFF;
}
QTabWidget#settingsTabs QTabBar::tab {
    background-color: #EDF6FC;
    color: #4D6C84;
    border: 1px solid #C4DDF0;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 6px 12px;
    margin-right: 3px;
    font-size: 9pt;
    font-weight: 600;
}
QTabWidget#settingsTabs QTabBar::tab:selected {
    background-color: #5FA8D3;
    color: #FFFDF9;
    border-color: #5FA8D3;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget {
    background-color: #FFFDF9;
    color: #3D2E25;
    border: 1.5px solid #C4DDF0;
    border-radius: 7px;
    padding: 4px 8px;
    font-size: 9pt;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #5FA8D3;
}
QPushButton#primaryButton {
    background-color: #5FA8D3;
    color: #FFFDF9;
    border: none;
    border-radius: 8px;
    padding: 7px 16px;
    font-size: 9.5pt;
    font-weight: 700;
}
QPushButton#primaryButton:hover {
    background-color: #4D98C4;
}
QPushButton#actionButton {
    background-color: #EDF6FC;
    color: #3B5F7A;
    border: 1px solid #C1DFEF;
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 9pt;
    font-weight: 600;
}
QPushButton#actionButton:hover {
    background-color: #DCEEF9;
}
QPushButton#dangerButton {
    background-color: #FFF1EE;
    color: #9E3F31;
    border: 1px solid #E8BBB2;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 8.5pt;
    font-weight: 600;
}
"""


def _normalize_language(lang: str | None) -> str:
    return "en" if str(lang or "").strip().lower().startswith("en") else "zh_TW"


class SettingsDialog(QWidget):
    """Non-modal graphical settings window wired strictly through EventBus."""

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
        self._whitelist_map: dict[str, str] = {}
        self._language: str = _normalize_language(getattr(config.pet, "language", "zh_TW"))

        self.setObjectName("settingsDialog")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumSize(460, 520)
        self.resize(520, 580)
        self.setStyleSheet(_SETTINGS_STYLESHEET + build_input_controls_qss())

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        self._header_label = QLabel("", self)
        self._header_label.setObjectName("settingsTitle")
        root.addWidget(self._header_label)

        self._error_banner = QLabel("", self)
        self._error_banner.setObjectName("errorBanner")
        self._error_banner.setWordWrap(True)
        self._error_banner.hide()
        root.addWidget(self._error_banner)

        self._saved_banner = QLabel("", self)
        self._saved_banner.setObjectName("savedBanner")
        self._saved_banner.setWordWrap(True)
        self._saved_banner.hide()
        root.addWidget(self._saved_banner)

        self._tabs = QTabWidget(self)
        self._tabs.setObjectName("settingsTabs")
        root.addWidget(self._tabs, 1)

        self._build_pet_tab()
        self._build_llm_tab()
        self._build_assistant_tab()
        self._build_sound_tab()
        self._build_radial_tab()

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        self._cancel_button = QPushButton("", self)
        self._cancel_button.setObjectName("actionButton")
        self._cancel_button.clicked.connect(self.hide)
        btn_row.addWidget(self._cancel_button)

        self._save_button = QPushButton("", self)
        self._save_button.setObjectName("primaryButton")
        self._save_button.clicked.connect(self.save_settings)
        btn_row.addWidget(self._save_button)
        root.addLayout(btn_row)

        self.load_from_config(config)
        self._apply_language()

        self._unsubscribers: list[Callable[[], None]] = [
            self._event_bus.subscribe(EventName.OPEN_SETTINGS, self._on_open_settings),
            self._event_bus.subscribe(EventName.LANGUAGE_CHANGED, self._on_language_changed),
            self._event_bus.subscribe(EventName.SKIN_CHANGED, self._on_skin_changed),
        ]

    # ------------------------------------------------------------------
    # Translation helper
    # ------------------------------------------------------------------

    @property
    def language(self) -> str:
        return self._language

    def _t(self, key: str, **kwargs: Any) -> str:
        strings = _SETTINGS_I18N.get(self._language, _SETTINGS_I18N["zh_TW"])
        template = strings.get(key, _SETTINGS_I18N["zh_TW"].get(key, key))
        return template.format(**kwargs) if kwargs else template

    def set_language(self, language: str) -> str:
        """Switch every label, tab, checkbox, combo item, and button to `zh_TW` or `en`."""
        self._language = _normalize_language(language)
        if not self._cleaned_up:
            blocker = QSignalBlocker(self._language_combo)
            try:
                idx = self._language_combo.findData(self._language)
                if idx >= 0:
                    self._language_combo.setCurrentIndex(idx)
            finally:
                del blocker
            self._apply_language()
        return self._language

    def _apply_language(self) -> None:
        name = self._config.pet.name
        self.setWindowTitle(self._t("window_title", name=name))
        self._header_label.setText(self._t("header_title", name=name))
        self._cancel_button.setText(self._t("close"))
        self._save_button.setText(self._t("save"))

        self._tabs.setTabText(0, self._t("tab_pet"))
        self._tabs.setTabText(1, self._t("tab_llm"))
        self._tabs.setTabText(2, self._t("tab_assistant"))
        self._tabs.setTabText(3, self._t("tab_sound"))
        self._tabs.setTabText(4, self._t("tab_radial"))

        # Tab 0: Pet
        self._lbl_pet_name.setText(self._t("lbl_pet_name"))
        self._lbl_skin.setText(self._t("lbl_skin"))
        skin_blocker = QSignalBlocker(self._skin_combo)
        try:
            for idx, skin_key in enumerate(_SKIN_KEYS):
                self._skin_combo.setItemText(idx, self._t(f"skin_{skin_key}"))
        finally:
            del skin_blocker
        self._lbl_language.setText(self._t("lbl_language"))
        self._lbl_scale.setText(self._t("lbl_scale"))
        self._lbl_always_on_top.setText(self._t("lbl_always_on_top"))
        self._always_on_top_check.setText(self._t("chk_always_on_top"))
        self._lbl_roaming.setText(self._t("lbl_roaming"))
        self._roaming_check.setText(self._t("chk_roaming"))
        self._lbl_auto_start.setText(self._t("lbl_auto_start"))
        self._auto_start_check.setText(self._t("chk_auto_start"))
        self._lbl_quiet_hours.setText(self._t("lbl_quiet_hours"))
        self._quiet_to_label.setText(self._t("quiet_to"))

        # Tab 1: LLM
        self._lbl_provider.setText(self._t("lbl_provider"))
        blocker = QSignalBlocker(self._provider_combo)
        try:
            for idx, prov_key in enumerate(_PROVIDER_KEYS):
                self._provider_combo.setItemText(idx, self._t(f"prov_{prov_key}"))
        finally:
            del blocker
        self._lbl_model.setText(self._t("lbl_model"))
        self._lbl_base_url.setText(self._t("lbl_base_url"))
        self._base_url_input.setPlaceholderText(self._t("ph_base_url"))
        self._lbl_api_key_env.setText(self._t("lbl_api_key_env"))
        self._lbl_key_status.setText(self._t("lbl_key_status"))
        self._lbl_temperature.setText(self._t("lbl_temperature"))
        self._lbl_timeout.setText(self._t("lbl_timeout"))
        self._timeout_spin.setSuffix(self._t("suf_seconds"))
        self._lbl_context_turns.setText(self._t("lbl_context_turns"))
        self._context_turns_spin.setSuffix(self._t("suf_turns"))
        self._refresh_key_status_label()

        # Tab 2: Assistant
        self._lbl_pomo_default.setText(self._t("lbl_pomo_default"))
        self._pomodoro_default_spin.setSuffix(self._t("suf_minutes"))
        self._lbl_fs_dnd.setText(self._t("lbl_fs_dnd"))
        self._fullscreen_dnd_check.setText(self._t("chk_fs_dnd"))
        self._lbl_fs_hide.setText(self._t("lbl_fs_hide"))
        self._fullscreen_hide_check.setText(self._t("chk_fs_hide"))
        self._lbl_hotkeys.setText(self._t("lbl_hotkeys"))
        self._hotkeys_enabled_check.setText(self._t("chk_hotkeys"))
        self._lbl_hotkey_chat.setText(self._t("lbl_hotkey_chat"))
        self._lbl_hotkey_todo.setText(self._t("lbl_hotkey_todo"))
        self._lbl_hotkey_screenshot.setText(self._t("lbl_hotkey_screenshot"))
        self._lbl_proactive_care.setText(self._t("lbl_proactive_care"))
        self._proactive_care_check.setText(self._t("chk_proactive_care"))
        self._lbl_sit_reminder.setText(self._t("lbl_sit_reminder"))
        self._sit_reminder_spin.setSuffix(self._t("suf_sit_minutes"))
        self._wl_title_label.setText(self._t("wl_title"))
        self._wl_alias_input.setPlaceholderText(self._t("ph_wl_alias"))
        self._wl_target_input.setPlaceholderText(self._t("ph_wl_target"))
        self._wl_add_button.setText(self._t("btn_add"))
        self._wl_remove_button.setText(self._t("btn_remove"))

        # Tab 3: Sound
        self._lbl_sound_enabled.setText(self._t("lbl_sound_enabled"))
        self._sound_enabled_check.setText(self._t("chk_sound_enabled"))
        self._lbl_sound_volume.setText(self._t("lbl_sound_volume"))
        self._lbl_sound_quiet.setText(self._t("lbl_sound_quiet"))
        self._sound_quiet_check.setText(self._t("chk_sound_quiet"))
        self._lbl_sound_quiet_mode.setText(self._t("lbl_sound_quiet_mode"))
        q_blocker = QSignalBlocker(self._sound_quiet_mode_combo)
        try:
            for idx, mode_key in enumerate(_QUIET_MODE_KEYS):
                self._sound_quiet_mode_combo.setItemText(idx, self._t(f"qmode_{mode_key}"))
        finally:
            del q_blocker

        # Tab 4: Radial Menu Customizer
        self._radial_hint_label.setText(self._t("radial_hint"))
        self._radial_up_button.setText(self._t("radial_up"))
        self._radial_down_button.setText(self._t("radial_down"))
        self._radial_reset_button.setText(self._t("radial_reset"))
        self._refresh_radial_list_labels()
        self._update_radial_count_label()

    # ------------------------------------------------------------------
    # Tab builders
    # ------------------------------------------------------------------

    def _build_pet_tab(self) -> None:
        tab = QWidget(self._tabs)
        form = QFormLayout(tab)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self._lbl_pet_name = QLabel("", tab)
        self._pet_name_input = QLineEdit(tab)
        form.addRow(self._lbl_pet_name, self._pet_name_input)

        self._lbl_skin = QLabel("", tab)
        self._skin_combo = QComboBox(tab)
        for skin_key in _SKIN_KEYS:
            self._skin_combo.addItem(skin_key, skin_key)
        form.addRow(self._lbl_skin, self._skin_combo)

        self._lbl_language = QLabel("", tab)
        self._language_combo = QComboBox(tab)
        self._language_combo.addItem("繁體中文 (Traditional Chinese)", "zh_TW")
        self._language_combo.addItem("English", "en")
        self._language_combo.currentIndexChanged.connect(self._on_language_combo_changed)
        form.addRow(self._lbl_language, self._language_combo)

        self._lbl_scale = QLabel("", tab)
        self._scale_spin = QDoubleSpinBox(tab)
        self._scale_spin.setRange(0.5, 2.5)
        self._scale_spin.setSingleStep(0.1)
        self._scale_spin.setDecimals(2)
        form.addRow(self._lbl_scale, self._scale_spin)

        self._lbl_always_on_top = QLabel("", tab)
        self._always_on_top_check = QCheckBox("", tab)
        form.addRow(self._lbl_always_on_top, self._always_on_top_check)

        self._lbl_roaming = QLabel("", tab)
        self._roaming_check = QCheckBox("", tab)
        form.addRow(self._lbl_roaming, self._roaming_check)

        self._lbl_auto_start = QLabel("", tab)
        self._auto_start_check = QCheckBox("", tab)
        form.addRow(self._lbl_auto_start, self._auto_start_check)

        self._lbl_quiet_hours = QLabel("", tab)
        quiet_row = QHBoxLayout()
        self._quiet_start_input = QLineEdit(tab)
        self._quiet_start_input.setPlaceholderText("00:30")
        self._quiet_start_input.setMaximumWidth(90)
        self._quiet_to_label = QLabel("", tab)
        self._quiet_end_input = QLineEdit(tab)
        self._quiet_end_input.setPlaceholderText("07:30")
        self._quiet_end_input.setMaximumWidth(90)
        quiet_row.addWidget(self._quiet_start_input)
        quiet_row.addWidget(self._quiet_to_label)
        quiet_row.addWidget(self._quiet_end_input)
        quiet_row.addStretch(1)
        form.addRow(self._lbl_quiet_hours, quiet_row)

        self._tabs.addTab(tab, "")

    def _build_llm_tab(self) -> None:
        tab = QWidget(self._tabs)
        form = QFormLayout(tab)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self._lbl_provider = QLabel("", tab)
        self._provider_combo = QComboBox(tab)
        for key in _PROVIDER_KEYS:
            self._provider_combo.addItem(key, key)
        self._provider_combo.currentIndexChanged.connect(self._refresh_key_status_label)
        form.addRow(self._lbl_provider, self._provider_combo)

        self._lbl_model = QLabel("", tab)
        self._model_input = QLineEdit(tab)
        self._model_input.setPlaceholderText("deepseek-chat / gemini-3.5-flash-lite / qwen2.5")
        form.addRow(self._lbl_model, self._model_input)

        self._lbl_base_url = QLabel("", tab)
        self._base_url_input = QLineEdit(tab)
        form.addRow(self._lbl_base_url, self._base_url_input)

        self._lbl_api_key_env = QLabel("", tab)
        self._api_key_env_input = QLineEdit(tab)
        self._api_key_env_input.setPlaceholderText("DEEPSEEK_API_KEY / GEMINI_API_KEY")
        self._api_key_env_input.textChanged.connect(self._refresh_key_status_label)
        form.addRow(self._lbl_api_key_env, self._api_key_env_input)

        self._lbl_key_status = QLabel("", tab)
        self._key_status_label = QLabel("", tab)
        self._key_status_label.setWordWrap(True)
        form.addRow(self._lbl_key_status, self._key_status_label)

        self._lbl_temperature = QLabel("", tab)
        self._temperature_spin = QDoubleSpinBox(tab)
        self._temperature_spin.setRange(0.0, 2.0)
        self._temperature_spin.setSingleStep(0.1)
        self._temperature_spin.setDecimals(2)
        form.addRow(self._lbl_temperature, self._temperature_spin)

        self._lbl_timeout = QLabel("", tab)
        self._timeout_spin = QSpinBox(tab)
        self._timeout_spin.setRange(5, 180)
        form.addRow(self._lbl_timeout, self._timeout_spin)

        self._lbl_context_turns = QLabel("", tab)
        self._context_turns_spin = QSpinBox(tab)
        self._context_turns_spin.setRange(1, 50)
        form.addRow(self._lbl_context_turns, self._context_turns_spin)

        self._tabs.addTab(tab, "")

    def _build_assistant_tab(self) -> None:
        tab = QWidget(self._tabs)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        form = QFormLayout()
        form.setSpacing(8)

        self._lbl_pomo_default = QLabel("", tab)
        self._pomodoro_default_spin = QSpinBox(tab)
        self._pomodoro_default_spin.setRange(1, 180)
        form.addRow(self._lbl_pomo_default, self._pomodoro_default_spin)

        self._lbl_fs_dnd = QLabel("", tab)
        self._fullscreen_dnd_check = QCheckBox("", tab)
        form.addRow(self._lbl_fs_dnd, self._fullscreen_dnd_check)

        self._lbl_fs_hide = QLabel("", tab)
        self._fullscreen_hide_check = QCheckBox("", tab)
        form.addRow(self._lbl_fs_hide, self._fullscreen_hide_check)

        self._lbl_hotkeys = QLabel("", tab)
        self._hotkeys_enabled_check = QCheckBox("", tab)
        form.addRow(self._lbl_hotkeys, self._hotkeys_enabled_check)

        self._lbl_hotkey_chat = QLabel("", tab)
        self._hotkey_chat_input = QLineEdit(tab)
        self._hotkey_chat_input.setPlaceholderText("Ctrl+Shift+Space")
        form.addRow(self._lbl_hotkey_chat, self._hotkey_chat_input)

        self._lbl_hotkey_todo = QLabel("", tab)
        self._hotkey_todo_input = QLineEdit(tab)
        self._hotkey_todo_input.setPlaceholderText("Ctrl+Shift+T")
        form.addRow(self._lbl_hotkey_todo, self._hotkey_todo_input)

        self._lbl_hotkey_screenshot = QLabel("", tab)
        self._hotkey_screenshot_input = QLineEdit(tab)
        self._hotkey_screenshot_input.setPlaceholderText("Ctrl+Shift+S")
        form.addRow(self._lbl_hotkey_screenshot, self._hotkey_screenshot_input)

        self._lbl_proactive_care = QLabel("", tab)
        self._proactive_care_check = QCheckBox("", tab)
        form.addRow(self._lbl_proactive_care, self._proactive_care_check)

        self._lbl_sit_reminder = QLabel("", tab)
        self._sit_reminder_spin = QSpinBox(tab)
        self._sit_reminder_spin.setRange(0, 240)
        form.addRow(self._lbl_sit_reminder, self._sit_reminder_spin)

        layout.addLayout(form)

        sep = QFrame(tab)
        sep.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(sep)

        self._wl_title_label = QLabel("", tab)
        layout.addWidget(self._wl_title_label)

        wl_add_row = QHBoxLayout()
        self._wl_alias_input = QLineEdit(tab)
        self._wl_alias_input.setMaximumWidth(120)
        self._wl_target_input = QLineEdit(tab)
        self._wl_add_button = QPushButton("", tab)
        self._wl_add_button.setObjectName("actionButton")
        self._wl_add_button.clicked.connect(self._on_add_whitelist_clicked)
        self._wl_remove_button = QPushButton("", tab)
        self._wl_remove_button.setObjectName("dangerButton")
        self._wl_remove_button.clicked.connect(self._on_remove_whitelist_clicked)
        wl_add_row.addWidget(self._wl_alias_input)
        wl_add_row.addWidget(self._wl_target_input, 1)
        wl_add_row.addWidget(self._wl_add_button)
        wl_add_row.addWidget(self._wl_remove_button)
        layout.addLayout(wl_add_row)

        self._whitelist_list = QListWidget(tab)
        self._whitelist_list.setMaximumHeight(95)
        layout.addWidget(self._whitelist_list)

        self._tabs.addTab(tab, "")

    def _build_sound_tab(self) -> None:
        tab = QWidget(self._tabs)
        form = QFormLayout(tab)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self._lbl_sound_enabled = QLabel("", tab)
        self._sound_enabled_check = QCheckBox("", tab)
        form.addRow(self._lbl_sound_enabled, self._sound_enabled_check)

        self._lbl_sound_volume = QLabel("", tab)
        vol_row = QHBoxLayout()
        self._sound_volume_slider = QSlider(Qt.Orientation.Horizontal, tab)
        self._sound_volume_slider.setRange(0, 100)
        self._sound_volume_label = QLabel("70%", tab)
        self._sound_volume_slider.valueChanged.connect(
            lambda v: self._sound_volume_label.setText(f"{int(v)}%")
        )
        vol_row.addWidget(self._sound_volume_slider, 1)
        vol_row.addWidget(self._sound_volume_label)
        form.addRow(self._lbl_sound_volume, vol_row)

        self._lbl_sound_quiet = QLabel("", tab)
        self._sound_quiet_check = QCheckBox("", tab)
        form.addRow(self._lbl_sound_quiet, self._sound_quiet_check)

        self._lbl_sound_quiet_mode = QLabel("", tab)
        self._sound_quiet_mode_combo = QComboBox(tab)
        for key in _QUIET_MODE_KEYS:
            self._sound_quiet_mode_combo.addItem(key, key)
        form.addRow(self._lbl_sound_quiet_mode, self._sound_quiet_mode_combo)

        self._tabs.addTab(tab, "")

    def _build_radial_tab(self) -> None:
        tab = QWidget(self._tabs)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        self._radial_hint_label = QLabel("", tab)
        self._radial_hint_label.setWordWrap(True)
        layout.addWidget(self._radial_hint_label)

        bar_row = QHBoxLayout()
        bar_row.setContentsMargins(0, 0, 0, 0)
        bar_row.setSpacing(6)

        self._radial_count_label = QLabel("", tab)
        self._radial_count_label.setObjectName("keyStatusInfo")
        bar_row.addWidget(self._radial_count_label)
        bar_row.addStretch(1)

        self._radial_up_button = QPushButton("", tab)
        self._radial_up_button.setObjectName("actionButton")
        self._radial_up_button.clicked.connect(self._on_radial_move_up)
        bar_row.addWidget(self._radial_up_button)

        self._radial_down_button = QPushButton("", tab)
        self._radial_down_button.setObjectName("actionButton")
        self._radial_down_button.clicked.connect(self._on_radial_move_down)
        bar_row.addWidget(self._radial_down_button)

        self._radial_reset_button = QPushButton("", tab)
        self._radial_reset_button.setObjectName("actionButton")
        self._radial_reset_button.clicked.connect(self._on_radial_reset)
        bar_row.addWidget(self._radial_reset_button)

        layout.addLayout(bar_row)

        self._radial_list = QListWidget(tab)
        self._radial_list.setObjectName("radialActionsList")
        self._radial_list.itemChanged.connect(self._on_radial_item_changed)
        layout.addWidget(self._radial_list, 1)

        self._tabs.addTab(tab, "")

    # ------------------------------------------------------------------
    # Inspection properties
    # ------------------------------------------------------------------

    @property
    def tabs(self) -> QTabWidget:
        return self._tabs

    @property
    def radial_list(self) -> QListWidget:
        return self._radial_list

    @property
    def radial_move_up_button(self) -> QPushButton:
        return self._radial_up_button

    @property
    def radial_move_down_button(self) -> QPushButton:
        return self._radial_down_button

    @property
    def radial_reset_button(self) -> QPushButton:
        return self._radial_reset_button

    def selected_radial_actions(self) -> list[str]:
        """Return checked radial menu action keys in their current clockwise list order."""
        selected: list[str] = []
        for idx in range(self._radial_list.count()):
            item = self._radial_list.item(idx)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                key = str(item.data(Qt.ItemDataRole.UserRole) or "")
                if key:
                    selected.append(key)
        return selected

    def _radial_action_description(self, key: str) -> str:
        table = RADIAL_ACTION_LABELS.get(self._language, RADIAL_ACTION_LABELS["zh_TW"])
        return table.get(f"desc_{key}", table.get(key, key))

    def _populate_radial_list(self, active_actions: list[str] | tuple[str, ...]) -> None:
        ordered_active = [k for k in active_actions if k in ALL_RADIAL_MENU_ACTIONS]
        if len(ordered_active) < 3:
            ordered_active = list(DEFAULT_RADIAL_MENU_ACTIONS)
        active_set = set(ordered_active)
        ordered_all = [*ordered_active, *(k for k in ALL_RADIAL_MENU_ACTIONS if k not in active_set)]

        blocker = QSignalBlocker(self._radial_list)
        try:
            self._radial_list.clear()
            for key in ordered_all:
                item = QListWidgetItem(self._radial_action_description(key))
                item.setData(Qt.ItemDataRole.UserRole, key)
                item.setFlags(
                    item.flags()
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                )
                item.setCheckState(
                    Qt.CheckState.Checked if key in active_set else Qt.CheckState.Unchecked
                )
                self._radial_list.addItem(item)
        finally:
            del blocker
        self._update_radial_count_label()

    def _refresh_radial_list_labels(self) -> None:
        blocker = QSignalBlocker(self._radial_list)
        try:
            for idx in range(self._radial_list.count()):
                item = self._radial_list.item(idx)
                if item is not None:
                    key = str(item.data(Qt.ItemDataRole.UserRole) or "")
                    item.setText(self._radial_action_description(key))
        finally:
            del blocker

    def _update_radial_count_label(self) -> None:
        count = len(self.selected_radial_actions())
        self._radial_count_label.setText(self._t("radial_count", count=count))
        obj_name = "keyStatusOk" if 3 <= count <= 8 else "keyStatusWarn"
        self._radial_count_label.setObjectName(obj_name)
        style = self._radial_count_label.style()
        if style is not None:
            style.unpolish(self._radial_count_label)
            style.polish(self._radial_count_label)

    def _on_radial_item_changed(self, _item: QListWidgetItem) -> None:
        self._update_radial_count_label()

    def _on_radial_move_up(self) -> None:
        row = self._radial_list.currentRow()
        if row <= 0:
            return
        blocker = QSignalBlocker(self._radial_list)
        try:
            item = self._radial_list.takeItem(row)
            self._radial_list.insertItem(row - 1, item)
            self._radial_list.setCurrentRow(row - 1)
        finally:
            del blocker

    def _on_radial_move_down(self) -> None:
        row = self._radial_list.currentRow()
        if row < 0 or row >= self._radial_list.count() - 1:
            return
        blocker = QSignalBlocker(self._radial_list)
        try:
            item = self._radial_list.takeItem(row)
            self._radial_list.insertItem(row + 1, item)
            self._radial_list.setCurrentRow(row + 1)
        finally:
            del blocker

    def _on_radial_reset(self) -> None:
        self._populate_radial_list(DEFAULT_RADIAL_MENU_ACTIONS)

    @property
    def pet_name_input(self) -> QLineEdit:
        return self._pet_name_input

    @property
    def language_combo(self) -> QComboBox:
        return self._language_combo

    @property
    def skin_combo(self) -> QComboBox:
        return self._skin_combo

    @property
    def hotkey_screenshot_input(self) -> QLineEdit:
        return self._hotkey_screenshot_input

    @property
    def auto_start_check(self) -> QCheckBox:
        return self._auto_start_check

    @property
    def provider_combo(self) -> QComboBox:
        return self._provider_combo

    @property
    def model_input(self) -> QLineEdit:
        return self._model_input

    @property
    def key_status_label(self) -> QLabel:
        return self._key_status_label

    @property
    def save_button(self) -> QPushButton:
        return self._save_button

    @property
    def error_banner(self) -> QLabel:
        return self._error_banner

    @property
    def whitelist_list(self) -> QListWidget:
        return self._whitelist_list

    # ------------------------------------------------------------------
    # Data sync & saving
    # ------------------------------------------------------------------

    def load_from_config(self, config: AppConfig) -> None:
        """Populate all form controls from `config`."""
        self._config = config
        self._error_banner.hide()
        self._saved_banner.hide()

        # Pet
        self._pet_name_input.setText(config.pet.name)
        skin_idx = self._skin_combo.findData(getattr(config.pet, "skin", "storybook"))
        if skin_idx >= 0:
            self._skin_combo.setCurrentIndex(skin_idx)
        blocker = QSignalBlocker(self._language_combo)
        try:
            lang_idx = self._language_combo.findData(self._language)
            if lang_idx >= 0:
                self._language_combo.setCurrentIndex(lang_idx)
        finally:
            del blocker
        self._scale_spin.setValue(float(config.pet.scale))
        self._always_on_top_check.setChecked(bool(config.pet.always_on_top))
        self._roaming_check.setChecked(bool(config.pet.enable_roaming))
        self._auto_start_check.setChecked(bool(getattr(config.pet, "auto_start", False)))
        self._quiet_start_input.setText(config.pet.quiet_hours[0])
        self._quiet_end_input.setText(config.pet.quiet_hours[1])

        # LLM
        prov_idx = self._provider_combo.findData(config.llm.provider)
        if prov_idx >= 0:
            self._provider_combo.setCurrentIndex(prov_idx)
        self._model_input.setText(config.llm.model)
        self._base_url_input.setText(config.llm.base_url or "")
        self._api_key_env_input.setText(config.llm.api_key_env)
        self._temperature_spin.setValue(float(config.llm.temperature))
        self._timeout_spin.setValue(int(config.llm.timeout_seconds))
        self._context_turns_spin.setValue(int(config.llm.max_context_turns))
        self._refresh_key_status_label()

        # Assistant
        self._pomodoro_default_spin.setValue(int(config.assistant.default_pomodoro_minutes))
        self._fullscreen_dnd_check.setChecked(bool(config.assistant.fullscreen_auto_dnd))
        self._fullscreen_hide_check.setChecked(bool(config.assistant.fullscreen_hide_pet))
        self._hotkeys_enabled_check.setChecked(bool(config.assistant.hotkeys_enabled))
        self._hotkey_chat_input.setText(config.assistant.hotkey_chat)
        self._hotkey_todo_input.setText(config.assistant.hotkey_todo)
        self._hotkey_screenshot_input.setText(
            getattr(config.assistant, "hotkey_screenshot", "Ctrl+Shift+S")
        )
        self._proactive_care_check.setChecked(bool(config.assistant.proactive_care_enabled))
        self._sit_reminder_spin.setValue(int(config.assistant.sit_reminder_minutes))

        self._whitelist_map = dict(config.assistant.app_whitelist)
        self._rebuild_whitelist_widget()

        # Sound
        self._sound_enabled_check.setChecked(bool(config.sound.enabled))
        vol_pct = int(round(max(0.0, min(1.0, float(config.sound.volume))) * 100))
        self._sound_volume_slider.setValue(vol_pct)
        self._sound_volume_label.setText(f"{vol_pct}%")
        self._sound_quiet_check.setChecked(bool(config.sound.respect_quiet_hours))
        mode_idx = self._sound_quiet_mode_combo.findData(config.sound.quiet_hours_mode)
        if mode_idx >= 0:
            self._sound_quiet_mode_combo.setCurrentIndex(mode_idx)

        # Radial Menu
        self._populate_radial_list(
            getattr(config.pet, "radial_menu_actions", DEFAULT_RADIAL_MENU_ACTIONS)
        )

        self._apply_language()

    def _on_language_combo_changed(self, _index: int) -> None:
        if self._cleaned_up:
            return
        selected = _normalize_language(str(self._language_combo.currentData() or "zh_TW"))
        if selected != self._language:
            self.set_language(selected)
            self._event_bus.emit_nowait(
                EventName.SET_LANGUAGE,
                LanguageChangedPayload(language=selected),
            )

    def _refresh_key_status_label(self) -> None:
        provider = str(self._provider_combo.currentData() or "deepseek")
        env_name = self._api_key_env_input.text().strip()
        if provider == "ollama":
            self._key_status_label.setObjectName("keyStatusInfo")
            self._key_status_label.setText(self._t("key_ollama"))
        elif is_api_key_configured(env_name):
            self._key_status_label.setObjectName("keyStatusOk")
            self._key_status_label.setText(self._t("key_ok", env=env_name))
        else:
            self._key_status_label.setObjectName("keyStatusWarn")
            self._key_status_label.setText(
                self._t("key_missing", env=env_name or self._t("unset"))
            )
        style = self._key_status_label.style()
        if style is not None:
            style.unpolish(self._key_status_label)
            style.polish(self._key_status_label)

    def _rebuild_whitelist_widget(self) -> None:
        self._whitelist_list.clear()
        for alias in sorted(self._whitelist_map):
            target = self._whitelist_map[alias]
            item = QListWidgetItem(f"{alias}  →  {target}")
            item.setData(Qt.ItemDataRole.UserRole, alias)
            self._whitelist_list.addItem(item)

    def _on_add_whitelist_clicked(self) -> None:
        alias = self._wl_alias_input.text().strip()
        target = self._wl_target_input.text().strip()
        if not alias or not target:
            return
        self._whitelist_map[alias] = target
        self._wl_alias_input.clear()
        self._wl_target_input.clear()
        self._rebuild_whitelist_widget()

    def _on_remove_whitelist_clicked(self) -> None:
        current = self._whitelist_list.currentItem()
        if current is None:
            return
        alias = str(current.data(Qt.ItemDataRole.UserRole) or "")
        if alias in self._whitelist_map:
            self._whitelist_map.pop(alias, None)
            self._rebuild_whitelist_widget()

    def build_config_from_form(self) -> AppConfig:
        """Build and validate a fresh `AppConfig` from current UI input values."""
        base_data = self._config.model_dump(mode="python")

        base_data["pet"].update(
            {
                "name": self._pet_name_input.text().strip(),
                "skin": str(self._skin_combo.currentData() or getattr(self._config.pet, "skin", "storybook")),
                "language": _normalize_language(
                    str(self._language_combo.currentData() or self._language)
                ),
                "scale": round(float(self._scale_spin.value()), 2),
                "always_on_top": bool(self._always_on_top_check.isChecked()),
                "enable_roaming": bool(self._roaming_check.isChecked()),
                "auto_start": bool(self._auto_start_check.isChecked()),
                "radial_menu_actions": self.selected_radial_actions(),
                "quiet_hours": [
                    self._quiet_start_input.text().strip(),
                    self._quiet_end_input.text().strip(),
                ],
            }
        )

        raw_base_url = self._base_url_input.text().strip()
        base_data["llm"].update(
            {
                "provider": str(self._provider_combo.currentData() or self._config.llm.provider),
                "model": self._model_input.text().strip(),
                "base_url": raw_base_url if raw_base_url else None,
                "api_key_env": self._api_key_env_input.text().strip() or "DEEPSEEK_API_KEY",
                "temperature": round(float(self._temperature_spin.value()), 2),
                "timeout_seconds": int(self._timeout_spin.value()),
                "max_context_turns": int(self._context_turns_spin.value()),
            }
        )

        base_data["assistant"].update(
            {
                "default_pomodoro_minutes": int(self._pomodoro_default_spin.value()),
                "fullscreen_auto_dnd": bool(self._fullscreen_dnd_check.isChecked()),
                "fullscreen_hide_pet": bool(self._fullscreen_hide_check.isChecked()),
                "hotkeys_enabled": bool(self._hotkeys_enabled_check.isChecked()),
                "hotkey_chat": self._hotkey_chat_input.text().strip(),
                "hotkey_todo": self._hotkey_todo_input.text().strip(),
                "hotkey_screenshot": self._hotkey_screenshot_input.text().strip(),
                "proactive_care_enabled": bool(self._proactive_care_check.isChecked()),
                "sit_reminder_minutes": int(self._sit_reminder_spin.value()),
                "app_whitelist": dict(self._whitelist_map),
            }
        )

        base_data["sound"].update(
            {
                "enabled": bool(self._sound_enabled_check.isChecked()),
                "volume": round(float(self._sound_volume_slider.value()) / 100.0, 2),
                "respect_quiet_hours": bool(self._sound_quiet_check.isChecked()),
                "quiet_hours_mode": str(
                    self._sound_quiet_mode_combo.currentData() or self._config.sound.quiet_hours_mode
                ),
            }
        )

        return AppConfig.model_validate(base_data)

    def save_settings(self) -> bool:
        """Validate form fields and publish `SETTINGS_SAVED` on EventBus."""
        if self._cleaned_up:
            return False
        self._error_banner.hide()
        self._saved_banner.hide()
        radial_count = len(self.selected_radial_actions())
        if radial_count < 3 or radial_count > 8:
            self._error_banner.setText(self._t("radial_count_err", count=radial_count))
            self._error_banner.show()
            return False
        try:
            new_cfg = self.build_config_from_form()
        except ValidationError as exc:
            first_err = exc.errors()[0] if exc.errors() else {"msg": str(exc)}
            loc = ".".join(str(p) for p in first_err.get("loc", ()))
            msg = str(first_err.get("msg", "Invalid setting"))
            self._error_banner.setText(self._t("validation_err", loc=loc, msg=msg))
            self._error_banner.show()
            return False

        restart_fields: list[str] = []
        if new_cfg.pet.scale != self._config.pet.scale:
            restart_fields.append("pet.scale")
        if new_cfg.pet.always_on_top != self._config.pet.always_on_top:
            restart_fields.append("pet.always_on_top")

        self._config = new_cfg
        self._event_bus.emit_nowait(
            EventName.SETTINGS_SAVED,
            SettingsSavedPayload(
                config=new_cfg,
                restart_required_fields=tuple(restart_fields),
            ),
        )
        if restart_fields:
            self._saved_banner.setText(
                self._t("saved_restart", fields=", ".join(restart_fields))
            )
        else:
            self._saved_banner.setText(self._t("saved_ok"))
        self._saved_banner.show()
        return True

    def _on_open_settings(self, _payload: Any) -> None:
        if self._cleaned_up:
            return
        self.load_from_config(self._config)
        self.show()
        self.raise_()
        self.activateWindow()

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

    def _on_skin_changed(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, SkinChangedPayload):
            skin = payload.skin
        elif isinstance(payload, str):
            skin = payload
        elif hasattr(payload, "skin"):
            skin = str(getattr(payload, "skin", "storybook"))
        else:
            return
        normalized = "flocked_3d" if str(skin).strip().lower() == "flocked_3d" else "storybook"
        self._config.pet.skin = normalized  # type: ignore[assignment]
        idx = self._skin_combo.findData(normalized)
        if idx >= 0:
            self._skin_combo.setCurrentIndex(idx)

    def cleanup(self) -> None:
        """Unsubscribe EventBus listeners and hide window cleanly."""
        if self._cleaned_up:
            return
        self._cleaned_up = True
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()
        self.hide()


__all__ = ["SettingsDialog"]
