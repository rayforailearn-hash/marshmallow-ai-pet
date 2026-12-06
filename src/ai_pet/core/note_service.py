"""Pure headless async note listing/reading service with strict path safety.

This module is strictly headless and must NEVER import PySide6 or any GUI library.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import os
from pathlib import Path
from typing import Any

from ai_pet.core.event_bus import (
    EventBus,
    EventName,
    NotesLoadedPayload,
    RequestNotesPayload,
)

logger = logging.getLogger(__name__)

MAX_PREVIEW_BYTES = 65_536  # 64 KB
MAX_PREVIEW_LINES = 300


def _is_link(path: Path) -> bool:
    """Return True if `path` is a symlink or Windows directory junction (fail-closed)."""
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        if callable(is_junction) and is_junction():
            return True
    except OSError:
        return True
    return False


def resolve_note_path(
    allowed_dir: Path,
    default_file: Path,
    filename: str | None = None,
) -> tuple[Path | None, str | None]:
    """Resolve and strictly validate a note path inside `allowed_dir`.

    Protections enforced:
    1. Rejects null bytes (`\\x00`).
    2. Rejects absolute paths, drive letters, and UNC/rooted paths.
    3. Rejects `..` path traversal and any target resolving outside `allowed_dir`.
    4. Checks every intermediate component inside `allowed_dir` (and the leaf)
       to block symlink and Windows junction escapes.
    5. Rejects directories (only file targets are permitted).
    """
    raw_allowed = Path(allowed_dir)
    allowed_root = raw_allowed.resolve()

    if filename is None or not str(filename).strip():
        default_path = Path(default_file)
        if "\x00" in str(default_path):
            return None, "安全攔截：檔名包含非法空字元。"

        default_abs = default_path if default_path.is_absolute() else (Path.cwd() / default_path)
        allowed_abs = raw_allowed if raw_allowed.is_absolute() else (Path.cwd() / raw_allowed)

        cur = default_abs
        while cur != allowed_abs and cur != allowed_root:
            if _is_link(cur):
                return None, "安全攔截：禁止透過符號連結存取筆記。"
            try:
                if cur.resolve() == allowed_root:
                    break
            except OSError:
                pass
            parent = cur.parent
            if parent == cur:
                break
            cur = parent

        candidate = default_abs.resolve()
    else:
        raw_name = str(filename).strip()
        if "\x00" in raw_name:
            return None, "安全攔截：檔名包含非法空字元。"

        rel = Path(raw_name)
        if rel.is_absolute() or rel.drive or rel.root:
            return None, "安全攔截：禁止使用絕對路徑，僅允許筆記資料夾內的相對檔名。"

        current = allowed_root
        for part in rel.parts:
            if part in ("", "."):
                continue
            if part == "..":
                return (
                    None,
                    "安全攔截：目標路徑超出允許的筆記資料目錄範圍（已阻擋路徑穿越）。",
                )
            current = current / part
            if _is_link(current):
                return None, "安全攔截：禁止透過符號連結存取筆記。"

        candidate = (allowed_root / rel).resolve()

    if _is_link(candidate):
        return None, "安全攔截：禁止透過符號連結存取筆記。"

    if not candidate.is_relative_to(allowed_root) or candidate == allowed_root:
        return (
            None,
            "安全攔截：目標路徑超出允許的筆記資料目錄範圍（已阻擋路徑穿越）。",
        )

    if candidate.exists() and candidate.is_dir():
        return None, "目標路徑為資料夾而非檔案，無法讀取或寫入筆記。"

    return candidate, None


def list_safe_note_files(
    allowed_dir: Path,
    default_file: Path | None = None,
) -> tuple[str, ...]:
    """List safe `.md` note files inside `allowed_dir`, ignoring symlinks/junctions."""
    allowed_root = Path(allowed_dir).resolve()
    if not allowed_root.exists() or not allowed_root.is_dir():
        return ()

    discovered: list[str] = []
    for dirpath, dirnames, filenames in os.walk(allowed_root, followlinks=False):
        root_path = Path(dirpath)
        # Never descend into symlinks or Windows directory junctions
        dirnames[:] = sorted(
            d for d in dirnames if not _is_link(root_path / d)
        )
        for fname in sorted(filenames):
            if not fname.lower().endswith(".md"):
                continue
            full_path = root_path / fname
            if _is_link(full_path):
                continue
            try:
                resolved = full_path.resolve()
                if not resolved.is_relative_to(allowed_root) or not resolved.is_file():
                    continue
                rel_posix = resolved.relative_to(allowed_root).as_posix()
            except OSError:
                continue
            discovered.append(rel_posix)

    discovered = sorted(set(discovered))

    if default_file is not None:
        default_target, err = resolve_note_path(allowed_root, default_file, None)
        if err is None and default_target is not None:
            try:
                default_rel = default_target.relative_to(allowed_root).as_posix()
                if default_rel in discovered:
                    discovered.remove(default_rel)
                    discovered.insert(0, default_rel)
            except ValueError:
                pass

    return tuple(discovered)


def _read_note_preview_sync(
    target: Path,
    *,
    max_bytes: int = MAX_PREVIEW_BYTES,
    max_lines: int = MAX_PREVIEW_LINES,
) -> tuple[str, bool]:
    """Read up to the latest `max_bytes` and `max_lines` from a UTF-8 note file."""
    size = target.stat().st_size
    truncated = False

    if size > max_bytes:
        truncated = True
        with target.open("rb") as fh:
            fh.seek(size - max_bytes)
            raw = fh.read(max_bytes)
        text = raw.decode("utf-8", errors="replace")
        # Drop potentially partial first line when seeking mid-file
        if "\n" in text:
            _, _, rest = text.partition("\n")
            if rest:
                text = rest
    else:
        raw = target.read_bytes()
        text = raw.decode("utf-8", errors="replace")

    lines = text.splitlines()
    if len(lines) > max_lines:
        text = "\n".join(lines[-max_lines:])
        truncated = True

    return text, truncated


def read_note_tail_chars_sync(target: Path, max_chars: int) -> tuple[str, bool]:
    """Read up to the last `max_chars` characters of a UTF-8 file safely."""
    file_size = target.stat().st_size
    max_bytes = max_chars * 4 + 16

    if file_size <= max_bytes:
        text = target.read_text(encoding="utf-8", errors="replace")
        if len(text) > max_chars:
            return text[-max_chars:], True
        return text, False

    with target.open("rb") as fh:
        fh.seek(max(0, file_size - max_bytes))
        raw = fh.read()

    # Skip any leading UTF-8 continuation bytes after mid-character seek.
    offset = 0
    while offset < len(raw) and (raw[offset] & 0xC0) == 0x80:
        offset += 1
    decoded = raw[offset:].decode("utf-8", errors="replace")
    return decoded[-max_chars:], True


class NoteService:
    """Headless async EventBus service for listing and previewing local Markdown notes."""

    def __init__(
        self,
        event_bus: EventBus,
        notes_file: str | Path = "data/quick_notes.md",
        *,
        allowed_dir: str | Path | None = None,
        max_bytes: int = MAX_PREVIEW_BYTES,
        max_lines: int = MAX_PREVIEW_LINES,
    ) -> None:
        self._event_bus = event_bus
        self._default_file = Path(notes_file)
        base_dir = Path(allowed_dir) if allowed_dir is not None else self._default_file.parent
        self._allowed_dir = base_dir.resolve()
        self._max_bytes = max(1, int(max_bytes))
        self._max_lines = max(1, int(max_lines))

    @property
    def allowed_dir(self) -> Path:
        """Resolved directory boundary enforced for all note reads."""
        return self._allowed_dir

    @property
    def default_file(self) -> Path:
        """Configured default quick-notes file path."""
        return self._default_file

    def _load_notes_sync(self, filename: str | None = None) -> NotesLoadedPayload:
        files = list_safe_note_files(self._allowed_dir, self._default_file)
        explicit_name = filename.strip() if isinstance(filename, str) and filename.strip() else None

        target, error = resolve_note_path(self._allowed_dir, self._default_file, explicit_name)
        if error is not None or target is None:
            logger.warning("Blocked unsafe note preview request %r: %s", filename, error)
            return NotesLoadedPayload(
                files=files,
                active_file=explicit_name or self._default_file.name,
                content="",
                truncated=False,
                error=error or "無效的筆記路徑。",
            )

        try:
            active_rel = target.relative_to(self._allowed_dir).as_posix()
        except ValueError:
            active_rel = target.name

        if not target.exists():
            if explicit_name is not None:
                return NotesLoadedPayload(
                    files=files,
                    active_file=active_rel,
                    content="",
                    truncated=False,
                    error=f"找不到筆記檔案：{active_rel}",
                )
            return NotesLoadedPayload(
                files=files,
                active_file=active_rel,
                content="",
                truncated=False,
                error=None,
            )

        try:
            content, truncated = _read_note_preview_sync(
                target,
                max_bytes=self._max_bytes,
                max_lines=self._max_lines,
            )
        except Exception as exc:
            logger.exception("Failed to read note file %s", target)
            return NotesLoadedPayload(
                files=files,
                active_file=active_rel,
                content="",
                truncated=False,
                error=f"讀取筆記失敗：{exc}",
            )

        return NotesLoadedPayload(
            files=files,
            active_file=active_rel,
            content=content,
            truncated=truncated,
            error=None,
        )

    async def load_notes(self, filename: str | None = None) -> NotesLoadedPayload:
        """Asynchronously list safe `.md` files and preview the requested note."""
        return await asyncio.to_thread(self._load_notes_sync, filename)

    def register_handlers(self) -> list[Callable[[], None]]:
        """Subscribe `REQUEST_NOTES` on the EventBus and return unsubscribe callbacks."""

        async def _on_request_notes(payload: Any) -> None:
            filename: str | None = None
            if isinstance(payload, RequestNotesPayload):
                filename = payload.filename
            elif isinstance(payload, str):
                filename = payload
            result = await self.load_notes(filename=filename)
            await self._event_bus.publish(EventName.NOTES_LOADED, result)

        return [
            self._event_bus.subscribe(EventName.REQUEST_NOTES, _on_request_notes),
        ]


__all__ = [
    "MAX_PREVIEW_BYTES",
    "MAX_PREVIEW_LINES",
    "NoteService",
    "list_safe_note_files",
    "read_note_tail_chars_sync",
    "resolve_note_path",
]
