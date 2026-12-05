"""Local Markdown quick-note tools with strict path traversal & symlink protection (SDD §4.5, §7, FR-D04)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime
import logging
import os
from pathlib import Path
from typing import Any

from ai_pet.tools.base import BaseTool, ToolRiskLevel

logger = logging.getLogger(__name__)

_DEFAULT_READ_CHARS = 3000
_MAX_READ_CHARS = 8000


def _is_link(path: Path) -> bool:
    """Return True if *path* is a symlink or Windows NTFS junction point."""
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        if callable(is_junction) and is_junction():
            return True
    except OSError:
        return True
    return False


def _has_symlink_component(base_dir: Path, rel_path: Path) -> bool:
    """Check *rel_path* and every parent component under *base_dir* for symlinks."""
    current = base_dir
    for part in rel_path.parts:
        current = current / part
        if _is_link(current):
            return True
    return False


def resolve_note_path(
    allowed_dir: Path,
    default_file: Path,
    filename: str | None = None,
) -> tuple[Path | None, str | None]:
    """Resolve and verify a note path strictly inside *allowed_dir* with symlink protection.

    Blocks:
    - NUL characters (`\\x00`)
    - Absolute paths, drive letters, and root-anchored paths
    - Path traversal outside `allowed_dir`
    - Symlinks / junctions on the target path or any parent directory under `allowed_dir`
    - Directory targets
    """
    raw_allowed = Path(allowed_dir)
    base_dir = raw_allowed.resolve()

    if filename is None or not str(filename).strip():
        raw_default = Path(default_file)
        if _is_link(raw_default):
            return None, "安全攔截：禁止存取符號連結（Symlink）路徑。"

        rel_default: Path | None = None
        for root_ref in (raw_allowed, base_dir, raw_allowed.absolute()):
            try:
                rel_default = raw_default.relative_to(root_ref)
                break
            except ValueError:
                try:
                    rel_default = raw_default.absolute().relative_to(root_ref)
                    break
                except ValueError:
                    continue

        if rel_default is not None and _has_symlink_component(base_dir, rel_default):
            return None, "安全攔截：禁止存取符號連結（Symlink）路徑。"

        candidate = raw_default.resolve()
    else:
        raw_name = str(filename).strip()
        if "\x00" in raw_name:
            return None, "安全攔截：檔名包含非法空字元。"

        rel = Path(raw_name)
        if rel.is_absolute() or rel.drive or rel.root:
            return None, "安全攔截：禁止使用絕對路徑，僅允許筆記資料夾內的相對檔名。"

        if _has_symlink_component(base_dir, rel):
            return None, "安全攔截：禁止存取符號連結（Symlink）路徑。"

        norm_path = Path(os.path.normpath(str(base_dir / rel)))
        if not norm_path.is_relative_to(base_dir) or norm_path == base_dir:
            return (
                None,
                "安全攔截：目標路徑超出允許的筆記資料目錄範圍（已阻擋路徑穿越）。",
            )

        norm_rel = norm_path.relative_to(base_dir)
        if _has_symlink_component(base_dir, norm_rel):
            return None, "安全攔截：禁止存取符號連結（Symlink）路徑。"

        candidate = norm_path.resolve()

    if not candidate.is_relative_to(base_dir) or candidate == base_dir:
        return (
            None,
            "安全攔截：目標路徑超出允許的筆記資料目錄範圍（已阻擋路徑穿越）。",
        )

    if candidate.exists() and candidate.is_dir():
        return None, "目標路徑為資料夾而非檔案，無法存取筆記。"

    return candidate, None


def _append_text_sync(target: Path, entry: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(entry)


def _list_markdown_files_sync(allowed_dir: Path) -> list[str]:
    if not allowed_dir.exists() or not allowed_dir.is_dir():
        return []

    found: list[str] = []

    def _walk(directory: Path) -> None:
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return
        for entry in entries:
            if _is_link(entry):
                continue
            if entry.is_dir():
                _walk(entry)
            elif entry.is_file() and entry.suffix.lower() == ".md":
                try:
                    resolved = entry.resolve()
                except OSError:
                    continue
                if resolved.is_relative_to(allowed_dir):
                    found.append(entry.relative_to(allowed_dir).as_posix())

    _walk(allowed_dir)
    return sorted(found)


def _read_tail_sync(target: Path, max_chars: int) -> tuple[str, bool]:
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


class AppendNoteTool(BaseTool):
    """Append timestamped Markdown notes strictly within the configured notes directory."""

    name = "append_note"
    description = (
        "將帶時間戳的 Markdown 快速筆記或靈感追加寫入本機指定的筆記檔案中"
        "（僅允許寫入設定的筆記資料夾內）。"
    )
    parameters_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "content": {
                "type": "string",
                "description": "要追加記錄的筆記正文內容（支援 Markdown）",
            },
            "title": {
                "type": "string",
                "description": "選填的筆記小標題或主題標籤",
            },
            "filename": {
                "type": "string",
                "description": "選填的子筆記檔名（僅限設定資料夾內相對路徑，省略時寫入預設筆記檔）",
            },
        },
        "required": ["content"],
        "additionalProperties": False,
    }
    risk_level = ToolRiskLevel.SAFE_WRITE
    trait_category = "scholar"

    def __init__(
        self,
        notes_file: str | Path = "data/quick_notes.md",
        *,
        allowed_dir: str | Path | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._default_file = Path(notes_file)
        base_dir = Path(allowed_dir) if allowed_dir is not None else self._default_file.parent
        self._allowed_dir = base_dir.resolve()
        self._clock = clock

    @property
    def allowed_dir(self) -> Path:
        """Resolved directory boundary enforced for all note writes."""
        return self._allowed_dir

    def _resolve_target_path(self, filename: str | None) -> tuple[Path | None, str | None]:
        """Resolve and verify target path strictly resides inside `allowed_dir`."""
        return resolve_note_path(self._allowed_dir, self._default_file, filename)

    async def execute(
        self,
        *,
        content: str = "",
        title: str | None = None,
        filename: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Validate path safety and append a timestamped Markdown entry asynchronously."""
        cleaned_content = str(content).strip() if content is not None else ""
        if not cleaned_content:
            return {
                "ok": False,
                "error": "筆記內容（content）不可為空。",
            }

        target, error = self._resolve_target_path(filename)
        if error is not None or target is None:
            logger.warning("Blocked unsafe append_note target %r: %s", filename, error)
            return {
                "ok": False,
                "error": error or "無效的筆記路徑。",
            }

        now = self._clock() if self._clock is not None else datetime.now()
        timestamp = now.strftime("%Y-%m-%d %H:%M:%S")
        cleaned_title = (title or "").strip()

        if cleaned_title:
            entry = f"\n## [{timestamp}] {cleaned_title}\n\n{cleaned_content}\n"
        else:
            entry = f"\n- **[{timestamp}]** {cleaned_content}\n"

        try:
            await asyncio.to_thread(_append_text_sync, target, entry)
        except Exception as exc:
            logger.exception("Failed to append note to %s", target)
            return {
                "ok": False,
                "error": f"寫入筆記失敗：{exc}",
            }

        return {
            "ok": True,
            "path": str(target),
            "filename": target.name,
            "timestamp": timestamp,
            "written_chars": len(entry),
        }


class ReadNoteTool(BaseTool):
    """Read-only tool to list or read Markdown notes strictly inside the allowed notes directory."""

    name = "read_note"
    description = (
        "唯讀查詢本機筆記資料夾內的 Markdown 筆記檔案清單（list）或讀取指定筆記檔尾端內容（read）。"
    )
    parameters_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["list", "read"],
                "description": "操作類型：list（列出筆記資料夾內所有 .md 檔名）或 read（讀取筆記尾端內容），預設為 read",
            },
            "filename": {
                "type": "string",
                "description": "選填的筆記相對檔名（action 為 read 時省略則讀取預設筆記檔）",
            },
            "max_chars": {
                "type": "integer",
                "minimum": 1,
                "maximum": _MAX_READ_CHARS,
                "description": f"最多回傳字元數（預設 {_DEFAULT_READ_CHARS}，上限 {_MAX_READ_CHARS}）",
            },
        },
        "additionalProperties": False,
    }
    risk_level = ToolRiskLevel.READ_ONLY
    trait_category = "scholar"

    def __init__(
        self,
        notes_file: str | Path = "data/quick_notes.md",
        *,
        allowed_dir: str | Path | None = None,
    ) -> None:
        self._default_file = Path(notes_file)
        base_dir = Path(allowed_dir) if allowed_dir is not None else self._default_file.parent
        self._allowed_dir = base_dir.resolve()

    @property
    def allowed_dir(self) -> Path:
        """Resolved directory boundary enforced for all note reads."""
        return self._allowed_dir

    async def execute(
        self,
        *,
        action: str = "read",
        filename: str | None = None,
        max_chars: int = _DEFAULT_READ_CHARS,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """List or read notes asynchronously with strict path & symlink validation."""
        normalized_action = str(action or "read").strip().lower()

        if normalized_action == "list":
            try:
                files = await asyncio.to_thread(_list_markdown_files_sync, self._allowed_dir)
            except Exception as exc:
                logger.exception("Failed to list note files in %s", self._allowed_dir)
                return {
                    "ok": False,
                    "error": f"列出筆記檔案失敗：{exc}",
                }
            return {
                "ok": True,
                "action": "list",
                "files": files,
                "count": len(files),
            }

        if normalized_action == "read":
            if isinstance(max_chars, bool):
                return {
                    "ok": False,
                    "error": f"無效的 max_chars：{max_chars!r}",
                }
            try:
                limit = int(max_chars)
            except (TypeError, ValueError):
                return {
                    "ok": False,
                    "error": f"無效的 max_chars：{max_chars!r}",
                }
            limit = max(1, min(limit, _MAX_READ_CHARS))

            target, error = resolve_note_path(self._allowed_dir, self._default_file, filename)
            if error is not None or target is None:
                logger.warning("Blocked unsafe read_note target %r: %s", filename, error)
                return {
                    "ok": False,
                    "error": error or "無效的筆記路徑。",
                }

            if not target.exists():
                return {
                    "ok": False,
                    "error": f"找不到筆記檔案：{target.name}",
                }

            try:
                content, truncated = await asyncio.to_thread(_read_tail_sync, target, limit)
            except Exception as exc:
                logger.exception("Failed to read note %s", target)
                return {
                    "ok": False,
                    "error": f"讀取筆記失敗：{exc}",
                }

            rel_display = target.relative_to(self._allowed_dir).as_posix()
            return {
                "ok": True,
                "action": "read",
                "filename": rel_display,
                "path": str(target),
                "content": content,
                "returned_chars": len(content),
                "truncated": truncated,
            }

        return {
            "ok": False,
            "error": f"不支援的 action：'{action}'（僅支援 list、read）。",
        }


__all__ = [
    "AppendNoteTool",
    "ReadNoteTool",
    "resolve_note_path",
]
