"""Shared PySide6 theme QSS, screen geometry, and bilingual UI helper utilities."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QGuiApplication, QScreen

QUICK_ACTION_PROMPTS: dict[str, dict[str, str]] = {
    "zh_TW": {
        "prompt_translate": "請幫我翻譯目前剪貼簿裡的文字，並把結果寫回剪貼簿",
        "prompt_summarize": "請幫我摘要目前剪貼簿裡的重點內容",
        "prompt_system_stats": "幫我查看目前電腦的系統資源狀態",
        "pomodoro_title": "專注番茄鐘",
    },
    "en": {
        "prompt_translate": "Please translate the text currently in my clipboard and write the result back to the clipboard.",
        "prompt_summarize": "Please summarize the key points of the text currently in my clipboard.",
        "prompt_system_stats": "Please check my computer's current system resource status.",
        "pomodoro_title": "Focus Pomodoro",
    },
}


def translate_text(
    i18n_table: Mapping[str, Mapping[str, str]],
    language: str,
    key: str,
    **kwargs: Any,
) -> str:
    """Look up localized UI text from `i18n_table` with `zh_TW` fallback and format args."""
    strings = i18n_table.get(language, i18n_table["zh_TW"])
    template = strings.get(key, i18n_table["zh_TW"].get(key, key))
    return template.format(**kwargs) if kwargs else template


def squared_distance_to_rect(point: QPoint, rect: QRect) -> int:
    """Return squared Euclidean distance from `point` to the nearest point inside `rect`."""
    cx = max(rect.left(), min(point.x(), rect.right()))
    cy = max(rect.top(), min(point.y(), rect.bottom()))
    dx = point.x() - cx
    dy = point.y() - cy
    return dx * dx + dy * dy


def select_target_screen(point: QPoint) -> QScreen | None:
    """Pick the screen containing `point`, or the nearest available screen."""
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
        key=lambda scr: squared_distance_to_rect(point, scr.availableGeometry()),
    )


def _resolve_icons_dir() -> Path:
    cwd_icons = Path("assets/icons")
    if cwd_icons.is_dir():
        return cwd_icons.resolve()
    repo_icons = Path(__file__).resolve().parents[2] / "assets" / "icons"
    if repo_icons.is_dir():
        return repo_icons.resolve()
    return cwd_icons.resolve()


def build_marshmallow_base_qss() -> str:
    """Return shared pastel sky-blue & warm-cream Marshmallow widget QSS rules."""
    return """
QFrame#sectionCard {
    background-color: #FFFFFF;
    border: 1.5px solid #D4E6F2;
    border-radius: 12px;
}
QLabel#sectionTitle {
    color: #5A4638;
    font-size: 9.5pt;
    font-weight: 700;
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
QPushButton#closeButton {
    background: transparent;
    color: #8C735B;
    border: none;
    font-size: 11pt;
    font-weight: 700;
    padding: 0px 4px;
}
QPushButton#closeButton:hover {
    color: #3D2E25;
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
"""


def build_input_controls_qss() -> str:
    """Return QSS styling SpinBox/DoubleSpinBox/ComboBox buttons cleanly on Windows 11.

    Explicitly styles `::up-button`, `::down-button`, `::up-arrow`, `::down-arrow`, and
    `::drop-down` with crisp antialiased PNG icons so Qt6's Windows 11 theme never falls
    back to blank vertical rectangles when rounded borders are applied.
    """
    icons_dir = _resolve_icons_dir()
    up_url = (icons_dir / "arrow_up.png").as_posix()
    down_url = (icons_dir / "arrow_down.png").as_posix()
    chev_url = (icons_dir / "chevron_down.png").as_posix()

    return f"""
QSpinBox, QDoubleSpinBox {{
    padding-right: 26px;
    min-height: 22px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 22px;
    border-left: 1px solid #C4DDF0;
    border-bottom: 1px solid #D8E9F5;
    border-top-right-radius: 6px;
    background-color: #EDF6FC;
    margin: 1px 1px 0px 0px;
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover {{
    background-color: #DCEEF9;
}}
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed {{
    background-color: #C3E1F5;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 22px;
    border-left: 1px solid #C4DDF0;
    border-bottom-right-radius: 6px;
    background-color: #EDF6FC;
    margin: 0px 1px 1px 0px;
}}
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
    background-color: #DCEEF9;
}}
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {{
    background-color: #C3E1F5;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url("{up_url}");
    width: 10px;
    height: 10px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url("{down_url}");
    width: 10px;
    height: 10px;
}}
QComboBox, QDateTimeEdit {{
    padding-right: 28px;
    min-height: 22px;
}}
QComboBox::drop-down, QDateTimeEdit::drop-down {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 24px;
    border-left: 1px solid #C4DDF0;
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
    background-color: #EDF6FC;
    margin: 1px 1px 1px 0px;
}}
QComboBox::drop-down:hover, QDateTimeEdit::drop-down:hover {{
    background-color: #DCEEF9;
}}
QComboBox::down-arrow, QDateTimeEdit::down-arrow {{
    image: url("{chev_url}");
    width: 12px;
    height: 12px;
}}
"""


__all__ = [
    "QUICK_ACTION_PROMPTS",
    "build_input_controls_qss",
    "build_marshmallow_base_qss",
    "select_target_screen",
    "squared_distance_to_rect",
    "translate_text",
]
