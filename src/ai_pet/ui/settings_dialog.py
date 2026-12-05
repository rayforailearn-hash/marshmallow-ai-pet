"""Graphical Marshmallow Settings Window (FR-E02 / #12).

Opens on `EventName.OPEN_SETTINGS`, lets users configure Pet, AI Model, Assistant/Hotkeys,
and Sound settings without editing YAML manually, and NEVER displays or writes API keys.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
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

from ai_pet.config import AppConfig, is_api_key_configured
from ai_pet.core.event_bus import EventBus, EventName, SettingsSavedPayload

_PROVIDERS: tuple[tuple[str, str, str], ...] = (
    ("deepseek", "DeepSeek", "DEEPSEEK_API_KEY"),
    ("gemini", "Google Gemini", "GEMINI_API_KEY"),
    ("openai", "OpenAI", "OPENAI_API_KEY"),
    ("alibaba", "阿里雲 Qwen (DashScope)", "DASHSCOPE_API_KEY"),
    ("ollama", "本機 Ollama（免金鑰）", "OLLAMA_API_KEY"),
    ("openai_compatible", "自訂 OpenAI 相容端點", "OPENAI_API_KEY"),
)

_QUIET_SOUND_MODES: tuple[tuple[str, str], ...] = (
    ("mute_all", "全靜音（互動與提醒皆靜音）"),
    ("alerts_only", "僅靜音主動提醒（保留手動互動音效）"),
)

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

        self.setObjectName("settingsDialog")
        self.setWindowTitle(f"{config.pet.name} — 偏好設定")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumSize(460, 500)
        self.resize(500, 560)
        self.setStyleSheet(_SETTINGS_STYLESHEET)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        header = QLabel("☁️ 棉花糖偏好設定", self)
        header.setObjectName("settingsTitle")
        root.addWidget(header)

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

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        self._cancel_button = QPushButton("關閉", self)
        self._cancel_button.setObjectName("actionButton")
        self._cancel_button.clicked.connect(self.hide)
        btn_row.addWidget(self._cancel_button)

        self._save_button = QPushButton("儲存並套用", self)
        self._save_button.setObjectName("primaryButton")
        self._save_button.clicked.connect(self.save_settings)
        btn_row.addWidget(self._save_button)
        root.addLayout(btn_row)

        self.load_from_config(config)

        self._unsubscribers: list[Callable[[], None]] = [
            self._event_bus.subscribe(EventName.OPEN_SETTINGS, self._on_open_settings),
        ]

    # ------------------------------------------------------------------
    # Tab builders
    # ------------------------------------------------------------------

    def _build_pet_tab(self) -> None:
        tab = QWidget(self._tabs)
        form = QFormLayout(tab)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self._pet_name_input = QLineEdit(tab)
        form.addRow("寵物名稱", self._pet_name_input)

        self._scale_spin = QDoubleSpinBox(tab)
        self._scale_spin.setRange(0.5, 2.5)
        self._scale_spin.setSingleStep(0.1)
        self._scale_spin.setDecimals(2)
        form.addRow("視窗縮放倍率", self._scale_spin)

        self._always_on_top_check = QCheckBox("永遠顯示於最上層（Always on Top）", tab)
        form.addRow("置頂顯示", self._always_on_top_check)

        self._roaming_check = QCheckBox("允許閒置時自動在桌面漫步", tab)
        form.addRow("自主漫步", self._roaming_check)

        quiet_row = QHBoxLayout()
        self._quiet_start_input = QLineEdit(tab)
        self._quiet_start_input.setPlaceholderText("00:30")
        self._quiet_start_input.setMaximumWidth(90)
        self._quiet_end_input = QLineEdit(tab)
        self._quiet_end_input.setPlaceholderText("07:30")
        self._quiet_end_input.setMaximumWidth(90)
        quiet_row.addWidget(self._quiet_start_input)
        quiet_row.addWidget(QLabel("至", tab))
        quiet_row.addWidget(self._quiet_end_input)
        quiet_row.addStretch(1)
        form.addRow("夜間安靜時段", quiet_row)

        self._tabs.addTab(tab, "外觀與作息")

    def _build_llm_tab(self) -> None:
        tab = QWidget(self._tabs)
        form = QFormLayout(tab)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self._provider_combo = QComboBox(tab)
        for key, label, _default_env in _PROVIDERS:
            self._provider_combo.addItem(f"{label} ({key})", key)
        self._provider_combo.currentIndexChanged.connect(self._refresh_key_status_label)
        form.addRow("模型供應商", self._provider_combo)

        self._model_input = QLineEdit(tab)
        self._model_input.setPlaceholderText("deepseek-chat / gemini-3.5-flash-lite / qwen2.5")
        form.addRow("模型名稱", self._model_input)

        self._base_url_input = QLineEdit(tab)
        self._base_url_input.setPlaceholderText("留空使用預設端點；Ollama 例：http://localhost:11434/v1")
        form.addRow("自訂 Base URL", self._base_url_input)

        self._api_key_env_input = QLineEdit(tab)
        self._api_key_env_input.setPlaceholderText("DEEPSEEK_API_KEY / GEMINI_API_KEY")
        self._api_key_env_input.textChanged.connect(self._refresh_key_status_label)
        form.addRow("金鑰環境變數名稱", self._api_key_env_input)

        self._key_status_label = QLabel("", tab)
        self._key_status_label.setWordWrap(True)
        form.addRow("金鑰偵測狀態", self._key_status_label)

        self._temperature_spin = QDoubleSpinBox(tab)
        self._temperature_spin.setRange(0.0, 2.0)
        self._temperature_spin.setSingleStep(0.1)
        self._temperature_spin.setDecimals(2)
        form.addRow("溫度（Temperature）", self._temperature_spin)

        self._timeout_spin = QSpinBox(tab)
        self._timeout_spin.setRange(5, 180)
        self._timeout_spin.setSuffix(" 秒")
        form.addRow("請求逾時", self._timeout_spin)

        self._context_turns_spin = QSpinBox(tab)
        self._context_turns_spin.setRange(1, 50)
        self._context_turns_spin.setSuffix(" 輪")
        form.addRow("短期記憶輪數", self._context_turns_spin)

        self._tabs.addTab(tab, "AI 模型")

    def _build_assistant_tab(self) -> None:
        tab = QWidget(self._tabs)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        form = QFormLayout()
        form.setSpacing(8)

        self._pomodoro_default_spin = QSpinBox(tab)
        self._pomodoro_default_spin.setRange(1, 180)
        self._pomodoro_default_spin.setSuffix(" 分鐘")
        form.addRow("預設番茄鐘時長", self._pomodoro_default_spin)

        self._fullscreen_dnd_check = QCheckBox("偵測全螢幕遊戲／影片／簡報時自動免打擾", tab)
        form.addRow("全螢幕免打擾", self._fullscreen_dnd_check)

        self._fullscreen_hide_check = QCheckBox("全螢幕自動免打擾時暫時隱藏棉花糖視窗", tab)
        form.addRow("全螢幕自動隱藏", self._fullscreen_hide_check)

        self._hotkeys_enabled_check = QCheckBox("啟用 Windows 全域快捷鍵喚醒", tab)
        form.addRow("全域快捷鍵", self._hotkeys_enabled_check)

        self._hotkey_chat_input = QLineEdit(tab)
        self._hotkey_chat_input.setPlaceholderText("Ctrl+Shift+Space")
        form.addRow("對話喚醒快捷鍵", self._hotkey_chat_input)

        self._hotkey_todo_input = QLineEdit(tab)
        self._hotkey_todo_input.setPlaceholderText("Ctrl+Shift+T")
        form.addRow("面板喚醒快捷鍵", self._hotkey_todo_input)

        self._proactive_care_check = QCheckBox("啟用系統高負載與久坐伸展溫柔提醒", tab)
        form.addRow("主動關懷", self._proactive_care_check)

        self._sit_reminder_spin = QSpinBox(tab)
        self._sit_reminder_spin.setRange(0, 240)
        self._sit_reminder_spin.setSuffix(" 分鐘（0=停用）")
        form.addRow("久坐提醒間隔", self._sit_reminder_spin)

        layout.addLayout(form)

        sep = QFrame(tab)
        sep.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(sep)

        wl_title = QLabel("安全白名單啟動項目（別名 → 本機路徑或 https:// 網址）", tab)
        layout.addWidget(wl_title)

        wl_add_row = QHBoxLayout()
        self._wl_alias_input = QLineEdit(tab)
        self._wl_alias_input.setPlaceholderText("別名（如 docs）")
        self._wl_alias_input.setMaximumWidth(120)
        self._wl_target_input = QLineEdit(tab)
        self._wl_target_input.setPlaceholderText("https://... 或本機檔案／資料夾路徑")
        self._wl_add_button = QPushButton("新增", tab)
        self._wl_add_button.setObjectName("actionButton")
        self._wl_add_button.clicked.connect(self._on_add_whitelist_clicked)
        self._wl_remove_button = QPushButton("移除", tab)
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

        self._tabs.addTab(tab, "小幫手與快捷鍵")

    def _build_sound_tab(self) -> None:
        tab = QWidget(self._tabs)
        form = QFormLayout(tab)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self._sound_enabled_check = QCheckBox("啟用輕量互動與提醒音效", tab)
        form.addRow("音效總開關", self._sound_enabled_check)

        vol_row = QHBoxLayout()
        self._sound_volume_slider = QSlider(Qt.Orientation.Horizontal, tab)
        self._sound_volume_slider.setRange(0, 100)
        self._sound_volume_label = QLabel("70%", tab)
        self._sound_volume_slider.valueChanged.connect(
            lambda v: self._sound_volume_label.setText(f"{int(v)}%")
        )
        vol_row.addWidget(self._sound_volume_slider, 1)
        vol_row.addWidget(self._sound_volume_label)
        form.addRow("預設音量", vol_row)

        self._sound_quiet_check = QCheckBox("夜間安靜時段遵守靜音規則", tab)
        form.addRow("夜間靜音", self._sound_quiet_check)

        self._sound_quiet_mode_combo = QComboBox(tab)
        for key, label in _QUIET_SOUND_MODES:
            self._sound_quiet_mode_combo.addItem(label, key)
        form.addRow("夜間靜音模式", self._sound_quiet_mode_combo)

        self._tabs.addTab(tab, "音效與免打擾")

    # ------------------------------------------------------------------
    # Inspection properties
    # ------------------------------------------------------------------

    @property
    def tabs(self) -> QTabWidget:
        return self._tabs

    @property
    def pet_name_input(self) -> QLineEdit:
        return self._pet_name_input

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
        self.setWindowTitle(f"{config.pet.name} — 偏好設定")
        self._error_banner.hide()
        self._saved_banner.hide()

        # Pet
        self._pet_name_input.setText(config.pet.name)
        self._scale_spin.setValue(float(config.pet.scale))
        self._always_on_top_check.setChecked(bool(config.pet.always_on_top))
        self._roaming_check.setChecked(bool(config.pet.enable_roaming))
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

    def _refresh_key_status_label(self) -> None:
        provider = str(self._provider_combo.currentData() or "deepseek")
        env_name = self._api_key_env_input.text().strip()
        if provider == "ollama":
            self._key_status_label.setObjectName("keyStatusInfo")
            self._key_status_label.setText("ℹ️ 本機 Ollama 模式無需外部 API 金鑰。")
        elif is_api_key_configured(env_name):
            self._key_status_label.setObjectName("keyStatusOk")
            self._key_status_label.setText(f"✅ 環境變數 {env_name} 已設定（出於安全考量不顯示金鑰內容）")
        else:
            self._key_status_label.setObjectName("keyStatusWarn")
            self._key_status_label.setText(
                f"⚠️ 尚未偵測到 {env_name or '(未填寫)'}，請於根目錄 .env 填入後重啟或切換供應商。"
            )
        self._key_status_label.style().unpolish(self._key_status_label)
        self._key_status_label.style().polish(self._key_status_label)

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
                "scale": round(float(self._scale_spin.value()), 2),
                "always_on_top": bool(self._always_on_top_check.isChecked()),
                "enable_roaming": bool(self._roaming_check.isChecked()),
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
        try:
            new_cfg = self.build_config_from_form()
        except ValidationError as exc:
            first_err = exc.errors()[0] if exc.errors() else {"msg": str(exc)}
            loc = ".".join(str(p) for p in first_err.get("loc", ()))
            msg = str(first_err.get("msg", "設定格式不正確"))
            self._error_banner.setText(f"設定驗證失敗（{loc}）：{msg}")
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
                f"已儲存設定並套用！（部分外觀項目 {', '.join(restart_fields)} 將於下次啟動完全生效）"
            )
        else:
            self._saved_banner.setText("已儲存設定並即時套用完成！")
        self._saved_banner.show()
        return True

    def _on_open_settings(self, _payload: Any) -> None:
        if self._cleaned_up:
            return
        self.load_from_config(self._config)
        self.show()
        self.raise_()
        self.activateWindow()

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
