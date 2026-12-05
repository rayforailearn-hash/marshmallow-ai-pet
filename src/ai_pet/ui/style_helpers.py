"""Shared PySide6 stylesheet helpers for crisp cross-DPI Windows 11 form controls."""

from __future__ import annotations

from pathlib import Path


def _resolve_icons_dir() -> Path:
    cwd_icons = Path("assets/icons")
    if cwd_icons.is_dir():
        return cwd_icons.resolve()
    repo_icons = Path(__file__).resolve().parents[2] / "assets" / "icons"
    if repo_icons.is_dir():
        return repo_icons.resolve()
    return cwd_icons.resolve()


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


__all__ = ["build_input_controls_qss"]
