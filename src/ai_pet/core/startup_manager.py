"""Windows login auto-start manager using HKCU Run registry key (zero third-party deps).

This module is strictly headless and must NEVER import PySide6 or any GUI library.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
import os
from pathlib import Path
import sys

logger = logging.getLogger(__name__)

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_REG_NAME = "MarshmallowAIPet"

ReadRegistryFn = Callable[[str], str | None]
WriteRegistryFn = Callable[[str, str], bool]
DeleteRegistryFn = Callable[[str], bool]


def _resolve_silent_python(python_executable: str | Path | None = None) -> Path:
    """Prefer `pythonw.exe` next to `python.exe` so Windows login does not flash a console."""
    exe = Path(python_executable) if python_executable is not None else Path(sys.executable)
    if sys.platform == "win32" and exe.name.lower() == "python.exe":
        candidate = exe.with_name("pythonw.exe")
        if candidate.is_file():
            return candidate
    return exe


def build_startup_command(
    *,
    python_executable: str | Path | None = None,
    workdir: str | Path | None = None,
    config_path: str | Path | None = None,
    frozen: bool | None = None,
) -> str:
    """Build a safely quoted Windows startup command line."""
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else bool(frozen)
    resolved_workdir = Path(workdir).resolve() if workdir is not None else Path.cwd().resolve()

    if is_frozen:
        exe = Path(python_executable) if python_executable is not None else Path(sys.executable)
        parts = [f'"{exe}"', "--workdir", f'"{resolved_workdir}"']
    else:
        py_exe = _resolve_silent_python(python_executable)
        parts = [f'"{py_exe}"', "-m", "ai_pet.main", "--workdir", f'"{resolved_workdir}"']

    if config_path is not None:
        cfg = Path(config_path)
        if not cfg.is_absolute():
            cfg = (resolved_workdir / cfg).resolve()
        parts.extend(["--config", f'"{cfg}"'])

    return " ".join(parts)


def _is_winreg_allowed() -> bool:
    if sys.platform != "win32":
        return False
    if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen":
        return False
    return True


def _default_read_reg(name: str) -> str | None:
    if not _is_winreg_allowed():
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            value, _reg_type = winreg.QueryValueEx(key, name)
            return str(value) if value else None
    except FileNotFoundError:
        return None
    except OSError:
        logger.debug("Failed reading Windows startup registry key %r", name, exc_info=True)
        return None


def _default_write_reg(name: str, command: str) -> bool:
    if not _is_winreg_allowed():
        return False
    try:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
        return True
    except OSError:
        logger.warning("Failed writing Windows startup registry key %r", name, exc_info=True)
        return False


def _default_delete_reg(name: str) -> bool:
    if not _is_winreg_allowed():
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_REG_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, name)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        logger.warning("Failed deleting Windows startup registry key %r", name, exc_info=True)
        return False


class StartupManager:
    """Manages Windows user-level auto-start registration with injectable test backends."""

    def __init__(
        self,
        *,
        app_name: str = APP_REG_NAME,
        workdir: str | Path | None = None,
        config_path: str | Path | None = None,
        python_executable: str | Path | None = None,
        read_fn: ReadRegistryFn | None = None,
        write_fn: WriteRegistryFn | None = None,
        delete_fn: DeleteRegistryFn | None = None,
    ) -> None:
        self._app_name = app_name
        self._workdir = Path(workdir).resolve() if workdir is not None else Path.cwd().resolve()
        self._config_path = Path(config_path) if config_path is not None else None
        self._python_executable = python_executable
        self._read_fn = read_fn if read_fn is not None else _default_read_reg
        self._write_fn = write_fn if write_fn is not None else _default_write_reg
        self._delete_fn = delete_fn if delete_fn is not None else _default_delete_reg

    @property
    def app_name(self) -> str:
        return self._app_name

    def get_command(self) -> str:
        """Build the startup command string that would be registered."""
        return build_startup_command(
            python_executable=self._python_executable,
            workdir=self._workdir,
            config_path=self._config_path,
        )

    def is_enabled(self) -> bool:
        """Return True if the startup registry value is currently present."""
        return bool(self._read_fn(self._app_name))

    def set_enabled(self, enabled: bool) -> bool:
        """Enable or disable Windows login auto-start; returns True on success."""
        if enabled:
            command = self.get_command()
            ok = bool(self._write_fn(self._app_name, command))
            if ok:
                logger.info("Registered Windows auto-start entry %r", self._app_name)
            return ok
        ok = bool(self._delete_fn(self._app_name))
        if ok:
            logger.info("Removed Windows auto-start entry %r", self._app_name)
        return ok


__all__ = [
    "APP_REG_NAME",
    "RUN_REG_PATH",
    "StartupManager",
    "build_startup_command",
]
