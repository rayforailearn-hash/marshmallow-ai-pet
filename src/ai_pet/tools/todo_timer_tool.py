"""Todo list and timer/pomodoro assistant tools (SDD §4.5, FR-D02)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
import inspect
import logging
from typing import Any

from ai_pet.core.event_bus import (
    EventBus,
    EventName,
    PomodoroPayload,
    TodoItemView,
    TodosUpdatedPayload,
)
from ai_pet.tools.base import BaseTool, ToolRiskLevel

logger = logging.getLogger(__name__)


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


def _format_due_at(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    return str(value)


def _to_todo_view(record: Any) -> TodoItemView:
    return TodoItemView(
        id=int(record.id),
        title=str(record.title),
        kind=str(getattr(record, "kind", "todo")),
        status=str(getattr(record, "status", "pending")),
        due_at=_format_due_at(getattr(record, "due_at", None)),
    )


def _serialize_todo(record: Any) -> dict[str, Any]:
    return {
        "id": int(record.id),
        "title": str(record.title),
        "kind": str(getattr(record, "kind", "todo")),
        "status": str(getattr(record, "status", "pending")),
        "due_at": _format_due_at(getattr(record, "due_at", None)),
    }


async def _publish_todos_updated(todo_repo: Any, event_bus: EventBus | None) -> None:
    if event_bus is None:
        return
    try:
        all_items = await _maybe_await(todo_repo.list_all(status=None))
        views = tuple(_to_todo_view(item) for item in all_items)
        await event_bus.publish(EventName.TODOS_UPDATED, TodosUpdatedPayload(items=views))
    except Exception:
        logger.exception("Failed to publish TODOS_UPDATED event")


class ManageTodosTool(BaseTool):
    """Create, list, complete, or delete local todo items backed by `TodoRepository`."""

    name = "manage_todos"
    description = (
        "管理本機待辦事項清單，支援新增（add）、列出（list）、標記完成（complete）與刪除（delete）。"
    )
    parameters_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["add", "list", "complete", "delete"],
                "description": (
                    "操作類型：add（新增待辦）、list（查詢待辦）、complete（標記完成）、delete（刪除待辦）"
                ),
            },
            "title": {
                "type": "string",
                "description": "待辦事項標題（action 為 add 時必填）",
            },
            "todo_id": {
                "type": "integer",
                "description": "待辦事項編號 ID（action 為 complete 或 delete 時必填）",
            },
            "status": {
                "type": "string",
                "enum": ["pending", "done", "all"],
                "description": "查詢篩選狀態（action 為 list 時選填，預設為 pending）",
            },
        },
        "required": ["action"],
        "additionalProperties": False,
    }
    risk_level = ToolRiskLevel.SAFE_WRITE
    trait_category = "organizer"

    def __init__(
        self,
        todo_repo: Any,
        event_bus: EventBus | None = None,
    ) -> None:
        self._todo_repo = todo_repo
        self._event_bus = event_bus

    async def execute(
        self,
        *,
        action: str = "list",
        title: str | None = None,
        todo_id: int | None = None,
        status: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Execute add / list / complete / delete against the local TodoRepository."""
        normalized_action = str(action).strip().lower()

        if normalized_action == "add":
            cleaned_title = (title or "").strip()
            if not cleaned_title:
                return {
                    "ok": False,
                    "error": "新增待辦事項時必須提供非空的 title。",
                }
            record = await _maybe_await(
                self._todo_repo.create(title=cleaned_title, kind="todo", due_at=None)
            )
            await _publish_todos_updated(self._todo_repo, self._event_bus)
            return {
                "ok": True,
                "action": "add",
                "item": _serialize_todo(record),
            }

        if normalized_action == "list":
            raw_status = (status or "pending").strip().lower()
            if raw_status == "all":
                repo_status: str | None = None
            elif raw_status in ("pending", "done", "cancelled"):
                repo_status = raw_status
            else:
                return {
                    "ok": False,
                    "error": f"不支援的待辦狀態篩選：{status}",
                }
            records = await _maybe_await(self._todo_repo.list_all(status=repo_status))
            items = [_serialize_todo(r) for r in records]
            return {
                "ok": True,
                "action": "list",
                "status": raw_status,
                "count": len(items),
                "items": items,
            }

        if normalized_action == "complete":
            if todo_id is None or isinstance(todo_id, bool):
                return {
                    "ok": False,
                    "error": "標記待辦完成時必須提供有效的 todo_id。",
                }
            try:
                parsed_id = int(todo_id)
            except (TypeError, ValueError):
                return {
                    "ok": False,
                    "error": f"無效的 todo_id：{todo_id!r}",
                }
            record = await _maybe_await(self._todo_repo.mark_done(parsed_id))
            if record is None:
                return {
                    "ok": False,
                    "error": f"找不到 ID 為 {parsed_id} 的待辦事項。",
                }
            await _publish_todos_updated(self._todo_repo, self._event_bus)
            return {
                "ok": True,
                "action": "complete",
                "item": _serialize_todo(record),
            }

        if normalized_action == "delete":
            if todo_id is None or isinstance(todo_id, bool):
                return {
                    "ok": False,
                    "error": "刪除待辦事項時必須提供有效的 todo_id。",
                }
            try:
                parsed_id = int(todo_id)
            except (TypeError, ValueError):
                return {
                    "ok": False,
                    "error": f"無效的 todo_id：{todo_id!r}",
                }
            deleted = await _maybe_await(self._todo_repo.delete(parsed_id))
            if not deleted:
                return {
                    "ok": False,
                    "error": f"找不到 ID 為 {parsed_id} 的待辦事項。",
                }
            await _publish_todos_updated(self._todo_repo, self._event_bus)
            return {
                "ok": True,
                "action": "delete",
                "todo_id": parsed_id,
            }

        return {
            "ok": False,
            "error": f"不支援的 action：'{action}'（僅支援 add、list、complete、delete）。",
        }


class SetTimerTool(BaseTool):
    """Schedule a countdown reminder or Pomodoro focus timer."""

    name = "set_timer"
    description = (
        "設定倒數提醒（reminder）或專注番茄鐘（pomodoro），到時會自動通知使用者並給予專注獎勵。"
    )
    parameters_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "minutes": {
                "type": "integer",
                "minimum": 1,
                "maximum": 1440,
                "description": "倒數分鐘數（1～1440 分鐘，標準番茄鐘為 25 分鐘）",
            },
            "title": {
                "type": "string",
                "description": "提醒事項內容或番茄鐘專注主題",
            },
            "kind": {
                "type": "string",
                "enum": ["reminder", "pomodoro"],
                "description": "計時類型：reminder（一般提醒）或 pomodoro（番茄鐘），預設為 reminder",
            },
        },
        "required": ["minutes", "title"],
        "additionalProperties": False,
    }
    risk_level = ToolRiskLevel.SAFE_WRITE
    trait_category = "organizer"

    def __init__(
        self,
        todo_repo: Any,
        event_bus: EventBus | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._todo_repo = todo_repo
        self._event_bus = event_bus
        self._clock = clock

    async def execute(
        self,
        *,
        minutes: int = 25,
        title: str = "",
        kind: str = "reminder",
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Persist a reminder or pomodoro entry and emit EventBus notifications."""
        try:
            duration = int(minutes)
        except (TypeError, ValueError):
            return {
                "ok": False,
                "error": f"minutes 必須為整數分鐘數，收到：{minutes!r}",
            }

        if duration < 1 or duration > 1440:
            return {
                "ok": False,
                "error": "計時時間需介於 1 至 1440 分鐘之間。",
            }

        normalized_kind = str(kind).strip().lower()
        if normalized_kind not in ("reminder", "pomodoro"):
            return {
                "ok": False,
                "error": f"不支援的計時類型 '{kind}'（僅支援 reminder 或 pomodoro）。",
            }

        cleaned_title = str(title).strip()
        if not cleaned_title:
            cleaned_title = "專注番茄鐘" if normalized_kind == "pomodoro" else "倒數提醒"

        now = self._clock() if self._clock is not None else datetime.now()
        due_at = now + timedelta(minutes=duration)

        record = await _maybe_await(
            self._todo_repo.create(
                title=cleaned_title,
                kind=normalized_kind,
                due_at=due_at,
            )
        )

        await _publish_todos_updated(self._todo_repo, self._event_bus)

        if normalized_kind == "pomodoro" and self._event_bus is not None:
            await self._event_bus.publish(
                EventName.POMODORO_STARTED,
                PomodoroPayload(
                    todo_id=int(record.id),
                    title=str(record.title),
                    duration_minutes=duration,
                ),
            )

        return {
            "ok": True,
            "todo_id": int(record.id),
            "title": str(record.title),
            "kind": normalized_kind,
            "minutes": duration,
            "due_at": due_at.isoformat(timespec="seconds"),
        }


__all__ = [
    "ManageTodosTool",
    "SetTimerTool",
]
