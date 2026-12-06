"""Local Markdown quick-note tools with strict path traversal & symlink protection (SDD §4.5, §7, FR-D04)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime
import logging
from pathlib import Path
from typing import Any

from ai_pet.core.note_service import (
    list_safe_note_files,
    read_note_tail_chars_sync,
    resolve_note_path,
)
from ai_pet.tools.base import BaseTool, ToolRiskLevel

logger = logging.getLogger(__name__)

_DEFAULT_READ_CHARS = 3000
_MAX_READ_CHARS = 8000


def _append_text_sync(target: Path, entry: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(entry)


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
                files = list(await asyncio.to_thread(list_safe_note_files, self._allowed_dir))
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
                content, truncated = await asyncio.to_thread(
                    read_note_tail_chars_sync, target, limit
                )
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
