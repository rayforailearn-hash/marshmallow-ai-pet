"""Windows global hotkey registration and Qt native event filter (#14).

Uses Win32 `RegisterHotKey`/`UnregisterHotKey` + `QAbstractNativeEventFilter` so zero
third-party dependencies or background blocking threads are required.
"""

from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes
import logging
import os
import sys
from typing import Any

from PySide6.QtCore import QAbstractNativeEventFilter
from PySide6.QtWidgets import QApplication

from ai_pet.core.event_bus import EventBus, EventName

logger = logging.getLogger(__name__)

WM_HOTKEY = 0x0312

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_MODIFIER_MAP: dict[str, int] = {
    "alt": MOD_ALT,
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "meta": MOD_WIN,
    "super": MOD_WIN,
}

_SPECIAL_VK_MAP: dict[str, int] = {
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "insert": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
}

for _fn_idx in range(1, 13):
    _SPECIAL_VK_MAP[f"f{_fn_idx}"] = 0x6F + _fn_idx

RegisterBackend = Callable[[int, int, int], bool]
UnregisterBackend = Callable[[int], bool]


def parse_hotkey(combo: str) -> tuple[int, int] | None:
    """Parse a human-readable hotkey like `Ctrl+Shift+Space` into `(modifiers, vk)`.

    Requires at least one modifier key so normal typing keys are never hijacked.
    Returns None if the shortcut string is empty or invalid.
    """
    raw = (combo or "").strip()
    if not raw:
        return None

    parts = [part.strip().lower() for part in raw.split("+") if part.strip()]
    if len(parts) < 2:
        return None

    modifiers = 0
    vk: int | None = None
    for part in parts:
        if part in _MODIFIER_MAP:
            modifiers |= _MODIFIER_MAP[part]
            continue
        if vk is not None:
            return None
        if part in _SPECIAL_VK_MAP:
            vk = _SPECIAL_VK_MAP[part]
        elif len(part) == 1 and ("a" <= part <= "z" or "0" <= part <= "9"):
            vk = ord(part.upper())
        else:
            return None

    if modifiers == 0 or vk is None:
        return None
    return modifiers | MOD_NOREPEAT, vk


def _default_win32_register(hotkey_id: int, modifiers: int, vk: int) -> bool:
    if sys.platform != "win32":
        return False
    if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen":
        return False
    try:
        return bool(ctypes.windll.user32.RegisterHotKey(None, int(hotkey_id), int(modifiers), int(vk)))
    except Exception:
        logger.debug("RegisterHotKey raised for id=%s", hotkey_id, exc_info=True)
        return False


def _default_win32_unregister(hotkey_id: int) -> bool:
    if sys.platform != "win32":
        return False
    if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen":
        return False
    try:
        return bool(ctypes.windll.user32.UnregisterHotKey(None, int(hotkey_id)))
    except Exception:
        logger.debug("UnregisterHotKey raised for id=%s", hotkey_id, exc_info=True)
        return False


class _Win32HotkeyEventFilter(QAbstractNativeEventFilter):
    """Qt native event filter forwarding Win32 `WM_HOTKEY` messages to HotkeyManager."""

    def __init__(self, on_hotkey_id: Callable[[int], bool]) -> None:
        super().__init__()
        self._on_hotkey_id = on_hotkey_id

    def nativeEventFilter(self, event_type: Any, message: Any) -> tuple[bool, int]:
        try:
            et = bytes(event_type).decode("ascii", errors="ignore")
        except Exception:
            et = str(event_type)
        if et not in ("windows_generic_MSG", "windows_dispatcher_MSG"):
            return False, 0

        try:
            msg = wintypes.MSG.from_address(int(message))
        except Exception:
            return False, 0

        if int(msg.message) == WM_HOTKEY:
            hotkey_id = int(msg.wParam)
            if self._on_hotkey_id(hotkey_id):
                return True, 0
        return False, 0


class HotkeyManager:
    """Manages global Windows shortcuts mapped to EventBus UI wake-up events."""

    _CHAT_ID = 0xA101
    _TODO_ID = 0xA102
    _SCREENSHOT_ID = 0xA103

    def __init__(
        self,
        event_bus: EventBus,
        app: QApplication | None = None,
        *,
        enabled: bool = True,
        hotkey_chat: str = "Ctrl+Shift+Space",
        hotkey_todo: str = "Ctrl+Shift+T",
        hotkey_screenshot: str = "Ctrl+Shift+S",
        register_fn: RegisterBackend | None = None,
        unregister_fn: UnregisterBackend | None = None,
    ) -> None:
        self._event_bus = event_bus
        self._app = app
        self._enabled = bool(enabled)
        self._hotkey_chat = hotkey_chat
        self._hotkey_todo = hotkey_todo
        self._hotkey_screenshot = hotkey_screenshot
        self._register_fn = register_fn if register_fn is not None else _default_win32_register
        self._unregister_fn = (
            unregister_fn if unregister_fn is not None else _default_win32_unregister
        )

        self._registered: dict[int, tuple[str, EventName]] = {}
        self._failed: dict[str, str] = {}
        self._event_filter: _Win32HotkeyEventFilter | None = None
        self._cleaned_up = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def registered_hotkeys(self) -> dict[str, str]:
        """Map of logical action name ('chat' / 'todo' / 'screenshot') to active hotkey combo."""
        id_to_name = {
            self._CHAT_ID: "chat",
            self._TODO_ID: "todo",
            self._SCREENSHOT_ID: "screenshot",
        }
        result: dict[str, str] = {}
        for hid, (combo, _ev) in self._registered.items():
            result[id_to_name.get(hid, str(hid))] = combo
        return result

    @property
    def failed_hotkeys(self) -> dict[str, str]:
        """Map of logical action name to combo string that failed registration."""
        return dict(self._failed)

    def _install_filter(self) -> None:
        if self._event_filter is not None:
            return
        if self._app is None:
            return
        self._event_filter = _Win32HotkeyEventFilter(self.handle_hotkey_id)
        self._app.installNativeEventFilter(self._event_filter)

    def _remove_filter(self) -> None:
        if self._event_filter is None:
            return
        if self._app is not None:
            try:
                self._app.removeNativeEventFilter(self._event_filter)
            except RuntimeError:
                pass
        self._event_filter = None

    def register_all(self) -> dict[str, bool]:
        """Register configured global hotkeys; returns per-action success status."""
        if self._cleaned_up:
            return {"chat": False, "todo": False, "screenshot": False}

        self.unregister_all()
        self._failed.clear()
        if not self._enabled:
            return {"chat": False, "todo": False, "screenshot": False}

        self._install_filter()
        results: dict[str, bool] = {}
        specs = (
            ("chat", self._CHAT_ID, self._hotkey_chat, EventName.OPEN_CHAT_INPUT),
            ("todo", self._TODO_ID, self._hotkey_todo, EventName.OPEN_STATUS_PANEL),
            ("screenshot", self._SCREENSHOT_ID, self._hotkey_screenshot, EventName.REQUEST_SCREENSHOT),
        )
        for name, hid, combo, event_name in specs:
            cleaned = (combo or "").strip()
            if not cleaned:
                results[name] = False
                continue
            parsed = parse_hotkey(cleaned)
            if parsed is None:
                logger.warning("Invalid global hotkey syntax for %s: %r", name, cleaned)
                self._failed[name] = cleaned
                results[name] = False
                continue

            modifiers, vk = parsed
            ok = False
            try:
                ok = bool(self._register_fn(hid, modifiers, vk))
            except Exception:
                logger.warning("Failed to register global hotkey %s (%s)", name, cleaned, exc_info=True)
                ok = False

            if ok:
                self._registered[hid] = (cleaned, event_name)
                results[name] = True
            else:
                self._failed[name] = cleaned
                results[name] = False
                logger.info("Global hotkey %s (%s) unavailable or skipped", name, cleaned)

        return results

    def unregister_all(self) -> None:
        """Unregister all currently active global hotkeys."""
        for hid in list(self._registered):
            try:
                self._unregister_fn(hid)
            except Exception:
                logger.debug("UnregisterHotKey failed for id=%s", hid, exc_info=True)
        self._registered.clear()

    def reconfigure(
        self,
        *,
        enabled: bool | None = None,
        hotkey_chat: str | None = None,
        hotkey_todo: str | None = None,
        hotkey_screenshot: str | None = None,
    ) -> dict[str, bool]:
        """Update shortcut settings and re-register active hotkeys."""
        if self._cleaned_up:
            return {"chat": False, "todo": False, "screenshot": False}
        if enabled is not None:
            self._enabled = bool(enabled)
        if hotkey_chat is not None:
            self._hotkey_chat = str(hotkey_chat)
        if hotkey_todo is not None:
            self._hotkey_todo = str(hotkey_todo)
        if hotkey_screenshot is not None:
            self._hotkey_screenshot = str(hotkey_screenshot)
        return self.register_all()

    def handle_hotkey_id(self, hotkey_id: int) -> bool:
        """Dispatch a received Win32 hotkey ID onto EventBus."""
        if self._cleaned_up:
            return False
        entry = self._registered.get(int(hotkey_id))
        if entry is None:
            return False
        _combo, event_name = entry
        self._event_bus.emit_nowait(event_name, None)
        return True

    def cleanup(self) -> None:
        """Unregister all hotkeys and remove Qt native event filter cleanly."""
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self.unregister_all()
        self._remove_filter()


__all__ = [
    "HotkeyManager",
    "MOD_ALT",
    "MOD_CONTROL",
    "MOD_NOREPEAT",
    "MOD_SHIFT",
    "MOD_WIN",
    "WM_HOTKEY",
    "parse_hotkey",
]
