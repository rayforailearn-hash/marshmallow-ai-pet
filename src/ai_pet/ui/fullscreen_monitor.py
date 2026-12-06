"""Windows fullscreen application detector for automatic Do-Not-Disturb (#13).

Uses Win32 ctypes (`SHQueryUserNotificationState` + foreground monitor rect check)
with zero third-party dependencies and an injectable detector for deterministic testing.
"""

from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes
import logging
import os
import sys

from PySide6.QtCore import QObject, QTimer

from ai_pet.core.event_bus import EventBus, EventName, FullscreenChangedPayload

logger = logging.getLogger(__name__)

# Win32 QUERY_USER_NOTIFICATION_STATE values
# NOTE: Deliberately exclude QUNS_BUSY (2) because Windows 11 returns QUNS_BUSY for
# Focus Assist / secondary-monitor windows / UWP states, which caused Marshmallow
# to disappear unexpectedly during normal desktop work.
_QUNS_RUNNING_D3D_FULL_SCREEN = 3
_QUNS_PRESENTATION_MODE = 4
_FULLSCREEN_QUNS = frozenset({_QUNS_RUNNING_D3D_FULL_SCREEN, _QUNS_PRESENTATION_MODE})
_GWL_STYLE = -16
_WS_CAPTION = 0x00C00000
_DWMWA_EXTENDED_FRAME_BOUNDS = 9

_MONITOR_DEFAULTTONEAREST = 2
_IGNORED_SHELL_CLASSES = frozenset(
    {
        "progman",
        "workerw",
        "shell_traywnd",
        "shell_secondarytraywnd",
        "windows.ui.core.corewindow",
    }
)


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _is_own_process_window(user32: object, hwnd: int) -> bool:
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))  # type: ignore[attr-defined]
    return int(pid.value) == os.getpid()


def detect_windows_fullscreen() -> bool:
    """Return True if another application is currently running fullscreen on Windows.

    Safe on non-Windows platforms and under headless/offscreen Qt environments.
    """
    if sys.platform != "win32":
        return False
    if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen":
        return False

    try:
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32

        hwnd = int(user32.GetForegroundWindow())
        if hwnd and _is_own_process_window(user32, hwnd):
            return False

        # 1. Official Windows notification state API (covers D3D games, videos, presentations)
        quns = ctypes.c_int(0)
        hr = int(shell32.SHQueryUserNotificationState(ctypes.byref(quns)))
        if hr == 0 and int(quns.value) in _FULLSCREEN_QUNS:
            return True

        # 2. Foreground window bounds check (covers borderless fullscreen browsers/players)
        if not hwnd:
            return False
        if bool(user32.IsIconic(hwnd)):
            return False

        # Ignore normal maximized framed windows (e.g. Chrome/VS Code/IDE with auto-hide taskbar)
        style = int(user32.GetWindowLongW(hwnd, _GWL_STYLE))
        if bool(user32.IsZoomed(hwnd)) and (style & _WS_CAPTION) == _WS_CAPTION:
            return False

        class_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_buf, 256)
        if class_buf.value.strip().lower() in _IGNORED_SHELL_CLASSES:
            return False

        win_rect = wintypes.RECT()
        got_rect = False
        try:
            dwmapi = ctypes.windll.dwmapi
            hr_dwm = int(
                dwmapi.DwmGetWindowAttribute(
                    hwnd,
                    ctypes.c_uint(_DWMWA_EXTENDED_FRAME_BOUNDS),
                    ctypes.byref(win_rect),
                    ctypes.sizeof(win_rect),
                )
            )
            got_rect = hr_dwm == 0
        except Exception:
            got_rect = False
        if not got_rect and not user32.GetWindowRect(hwnd, ctypes.byref(win_rect)):
            return False

        hmon = user32.MonitorFromWindow(hwnd, _MONITOR_DEFAULTTONEAREST)
        if not hmon:
            return False

        mon_info = _MONITORINFO()
        mon_info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mon_info)):
            return False

        m = mon_info.rcMonitor
        tol = 2
        covers_monitor = (
            win_rect.left <= m.left + tol
            and win_rect.top <= m.top + tol
            and win_rect.right >= m.right - tol
            and win_rect.bottom >= m.bottom - tol
        )
        return bool(covers_monitor)
    except Exception:
        logger.debug("Windows fullscreen detection failed; assuming non-fullscreen", exc_info=True)
        return False


class FullscreenMonitor(QObject):
    """Polls fullscreen state via QTimer and publishes `FULLSCREEN_CHANGED` on transitions."""

    def __init__(
        self,
        event_bus: EventBus,
        *,
        enabled: bool = True,
        poll_interval_s: float = 2.0,
        detector: Callable[[], bool] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._event_bus = event_bus
        self._enabled = bool(enabled)
        self._poll_interval_s = max(0.5, float(poll_interval_s))
        self._detector = detector if detector is not None else detect_windows_fullscreen
        self._is_fullscreen = False
        self._cleaned_up = False

        self._timer = QTimer(self)
        self._timer.setInterval(max(200, int(self._poll_interval_s * 1000)))
        self._timer.timeout.connect(self.poll_once)

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def is_fullscreen(self) -> bool:
        return self._is_fullscreen

    def start(self) -> None:
        """Start periodic fullscreen polling when enabled."""
        if self._cleaned_up or not self._enabled:
            return
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        """Stop periodic fullscreen polling."""
        if self._timer.isActive():
            self._timer.stop()

    def reconfigure(
        self,
        *,
        enabled: bool | None = None,
        poll_interval_s: float | None = None,
    ) -> None:
        """Apply updated runtime settings safely."""
        if self._cleaned_up:
            return
        if poll_interval_s is not None:
            self._poll_interval_s = max(0.5, float(poll_interval_s))
            self._timer.setInterval(max(200, int(self._poll_interval_s * 1000)))

        if enabled is not None:
            new_enabled = bool(enabled)
            if new_enabled != self._enabled:
                self._enabled = new_enabled
                if not self._enabled:
                    self.stop()
                    if self._is_fullscreen:
                        self._is_fullscreen = False
                        self._event_bus.emit_nowait(
                            EventName.FULLSCREEN_CHANGED,
                            FullscreenChangedPayload(active=False, reason="disabled"),
                        )
                else:
                    self.start()

    def poll_once(self) -> bool:
        """Run one detection tick and emit `FULLSCREEN_CHANGED` on transitions."""
        if self._cleaned_up or not self._enabled:
            return False
        try:
            detected = bool(self._detector())
        except Exception:
            logger.debug("Fullscreen detector callback raised; ignoring tick", exc_info=True)
            return self._is_fullscreen

        if detected != self._is_fullscreen:
            self._is_fullscreen = detected
            reason = "fullscreen_app" if detected else "exited_fullscreen"
            self._event_bus.emit_nowait(
                EventName.FULLSCREEN_CHANGED,
                FullscreenChangedPayload(active=detected, reason=reason),
            )
        return self._is_fullscreen

    def cleanup(self) -> None:
        """Stop polling and release timers cleanly."""
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self.stop()
        if self._is_fullscreen:
            self._is_fullscreen = False


__all__ = ["FullscreenMonitor", "detect_windows_fullscreen"]
