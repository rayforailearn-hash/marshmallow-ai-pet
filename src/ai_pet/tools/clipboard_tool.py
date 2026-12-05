"""Clipboard read/write assistant tools (SDD §4.5, FR-D01).

Security & privacy rules:
- Never polls or watches the clipboard in the background; reads ONLY when invoked.
- Truncates returned clipboard text to `max_chars` to prevent token explosions.
- Zero PySide6 dependency; supports injected callbacks (e.g. Qt clipboard adapter)
  with safe Windows Win32 ctypes + in-memory fallback.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import ctypes
from ctypes import wintypes
import inspect
import logging
import sys
from typing import Any

from ai_pet.tools.base import BaseTool, ToolRiskLevel

logger = logging.getLogger(__name__)

_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002

# Module-level in-memory fallback buffer for headless/non-Win32 environments.
_MEMORY_CLIPBOARD: str = ""


def _win32_read_clipboard() -> str:
    """Read UTF-16 text from the Windows clipboard using ctypes with 64-bit safe types."""
    if sys.platform != "win32":
        return _MEMORY_CLIPBOARD

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE

    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    if not user32.OpenClipboard(None):
        return _MEMORY_CLIPBOARD

    try:
        if not user32.IsClipboardFormatAvailable(_CF_UNICODETEXT):
            return ""
        handle = user32.GetClipboardData(_CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _win32_write_clipboard(text: str) -> None:
    """Write UTF-16 text to the Windows clipboard using ctypes with 64-bit safe types."""
    global _MEMORY_CLIPBOARD
    _MEMORY_CLIPBOARD = text

    if sys.platform != "win32":
        return

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL

    encoded = text.encode("utf-16-le") + b"\x00\x00"
    if not user32.OpenClipboard(None):
        raise OSError("無法開啟系統剪貼簿（可能正被其他程式鎖定）")

    try:
        user32.EmptyClipboard()
        hglobal = kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(encoded))
        if not hglobal:
            raise MemoryError("配置剪貼簿記憶體失敗")
        ptr = kernel32.GlobalLock(hglobal)
        if not ptr:
            kernel32.GlobalFree(hglobal)
            raise MemoryError("鎖定剪貼簿記憶體失敗")
        try:
            ctypes.memmove(ptr, encoded, len(encoded))
        finally:
            kernel32.GlobalUnlock(hglobal)

        if not user32.SetClipboardData(_CF_UNICODETEXT, hglobal):
            kernel32.GlobalFree(hglobal)
            raise OSError("寫入系統剪貼簿失敗")
    finally:
        user32.CloseClipboard()


async def _invoke_callback(func: Callable[..., Any], *args: Any) -> Any:
    """Invoke a sync or async callback on the current thread (Qt-safe)."""
    result = func(*args)
    if inspect.isawaitable(result):
        return await result
    return result


class GetClipboardTool(BaseTool):
    """Read current clipboard text on explicit user request with length truncation."""

    name = "get_clipboard"
    description = (
        "讀取目前系統剪貼簿中的純文字內容（僅於使用者明確要求讀取、翻譯、摘要或解釋剪貼簿文字時呼叫；"
        "過長內容會自動截斷）。"
    )
    parameters_schema: dict[str, Any] = {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }
    risk_level = ToolRiskLevel.READ_ONLY
    trait_category = "scholar"

    def __init__(
        self,
        *,
        max_chars: int = 4000,
        reader: Callable[[], Any] | None = None,
    ) -> None:
        self._max_chars = max(1, int(max_chars))
        self._reader = reader

    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        """Read clipboard text and truncate cleanly to `max_chars`."""
        try:
            if self._reader is not None:
                raw = await _invoke_callback(self._reader)
            else:
                raw = await asyncio.to_thread(_win32_read_clipboard)
        except Exception as exc:
            logger.warning("Failed to read clipboard: %s", exc)
            return {
                "ok": False,
                "error": f"讀取剪貼簿失敗：{exc}",
                "text": "",
            }

        text = "" if raw is None else str(raw)
        original_length = len(text)
        if not text:
            return {
                "ok": True,
                "text": "",
                "empty": True,
                "truncated": False,
                "original_length": 0,
                "max_chars": self._max_chars,
            }

        truncated = original_length > self._max_chars
        returned_text = text[: self._max_chars] if truncated else text

        return {
            "ok": True,
            "text": returned_text,
            "empty": False,
            "truncated": truncated,
            "original_length": original_length,
            "returned_length": len(returned_text),
            "max_chars": self._max_chars,
        }


class SetClipboardTool(BaseTool):
    """Write processed text back to the system clipboard."""

    name = "set_clipboard"
    description = "將翻譯、摘要或整理完成的純文字寫入系統剪貼簿，方便使用者直接貼上。"
    parameters_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "要寫入剪貼簿的純文字內容",
            },
        },
        "required": ["text"],
        "additionalProperties": False,
    }
    risk_level = ToolRiskLevel.SAFE_WRITE
    trait_category = "scholar"

    def __init__(
        self,
        *,
        writer: Callable[[str], Any] | None = None,
        max_chars: int = 100000,
    ) -> None:
        self._writer = writer
        self._max_chars = max(1, int(max_chars))

    async def execute(self, *, text: Any = None, **kwargs: Any) -> dict[str, Any]:
        """Write `text` into the clipboard safely."""
        if text is None or not isinstance(text, str):
            return {
                "ok": False,
                "error": "請提供有效的純文字內容（text）以寫入剪貼簿。",
            }

        payload = text[: self._max_chars]
        try:
            if self._writer is not None:
                await _invoke_callback(self._writer, payload)
            else:
                await asyncio.to_thread(_win32_write_clipboard, payload)
        except Exception as exc:
            logger.warning("Failed to write clipboard: %s", exc)
            return {
                "ok": False,
                "error": f"寫入剪貼簿失敗：{exc}",
            }

        return {
            "ok": True,
            "written_chars": len(payload),
            "text": payload,
        }


__all__ = [
    "GetClipboardTool",
    "SetClipboardTool",
]
