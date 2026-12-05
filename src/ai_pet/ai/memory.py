"""Short-term rolling conversation window and long-term memory manager (FR-C04, FR-C05)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
import json
import logging
import re
from typing import Any

from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart

from ai_pet.ai.schemas import PetReply
from ai_pet.core.event_bus import (
    AddMemoryPayload,
    DeleteMemoryPayload,
    EventBus,
    EventName,
    MemoriesLoadedPayload,
    MemoryItemView,
    RequestMemoriesPayload,
    UpdateMemoryPayload,
)

logger = logging.getLogger(__name__)

_EMPTY_MEMORY_TOKENS = frozenset({"none", "null", "n/a", "na", "無", "沒有", "-"})
_WHITESPACE_RE = re.compile(r"\s+")


def _normalize_memory_key(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text.strip()).casefold()


class MemoryManager:
    """Coordinates short-term conversation context and deduplicated long-term memories."""

    def __init__(
        self,
        conv_repo: Any,
        mem_repo: Any,
        max_context_turns: int = 12,
    ) -> None:
        self._conv_repo = conv_repo
        self._mem_repo = mem_repo
        self._max_context_turns = max(1, int(max_context_turns))

    @property
    def max_context_turns(self) -> int:
        return self._max_context_turns

    def add_message(
        self,
        role: str,
        content: str,
        emotion: str = "neutral",
        tool_calls: Sequence[str] | None = None,
    ) -> Any:
        """Persist a single conversation message."""
        tool_calls_json = (
            json.dumps(list(tool_calls), ensure_ascii=False) if tool_calls else None
        )
        return self._conv_repo.add(
            role=role,
            content=content,
            emotion=emotion,
            tool_calls_json=tool_calls_json,
        )

    def save_turn(
        self,
        user_text: str,
        reply: PetReply,
        *,
        tool_calls: Sequence[str] | None = None,
    ) -> None:
        """Persist a completed user -> assistant conversation turn."""
        self.add_message(role="user", content=user_text, emotion="neutral")
        self.add_message(
            role="assistant",
            content=reply.reply,
            emotion=reply.emotion,
            tool_calls=tool_calls,
        )

    def get_recent_history(self, max_turns: int | None = None) -> list[Any]:
        """Fetch recent conversation records in oldest-to-newest order."""
        turns = max(1, int(max_turns)) if max_turns is not None else self._max_context_turns
        limit = turns * 2
        return list(self._conv_repo.list_recent(limit=limit))

    def build_message_history(self, max_turns: int | None = None) -> list[ModelMessage]:
        """Convert recent conversation records into PydanticAI `ModelMessage` history."""
        records = self.get_recent_history(max_turns=max_turns)
        messages: list[ModelMessage] = []

        for record in records:
            role = str(getattr(record, "role", "")).strip().lower()
            content = str(getattr(record, "content", "")).strip()
            if not content:
                continue

            if role == "user":
                messages.append(ModelRequest(parts=[UserPromptPart(content=content)]))
            elif role == "assistant":
                # Avoid leading orphaned assistant messages before the first user turn
                if not messages:
                    continue
                messages.append(ModelResponse(parts=[TextPart(content=content)]))

        return messages

    def clear_history(self) -> None:
        """Clear stored short-term conversation history."""
        self._conv_repo.clear()

    def save_memory(
        self,
        content: str,
        *,
        category: str = "preference",
        importance: int = 1,
    ) -> Any | None:
        """Persist a new long-term memory if non-empty and not a duplicate."""
        cleaned = _WHITESPACE_RE.sub(" ", str(content or "").strip())
        if len(cleaned) < 2 or cleaned.casefold() in _EMPTY_MEMORY_TOKENS:
            return None

        target_key = _normalize_memory_key(cleaned)
        try:
            existing = self._mem_repo.list_active(limit=200)
            for item in existing:
                item_content = str(getattr(item, "content", ""))
                if _normalize_memory_key(item_content) == target_key:
                    logger.debug("Skipping duplicate long-term memory: %r", cleaned)
                    return None
        except Exception:
            logger.debug("Could not pre-check active memories for dedup", exc_info=True)

        return self._mem_repo.add(
            content=cleaned,
            category=category,
            importance=importance,
        )

    def get_active_memories(self, limit: int = 20, query: str = "") -> list[Any]:
        """Return active long-term memory records (optionally filtered by query)."""
        cleaned_query = (query or "").strip()
        if cleaned_query:
            try:
                return list(self._mem_repo.list_active(limit=limit, query=cleaned_query))
            except TypeError:
                all_items = list(self._mem_repo.list_active(limit=limit))
                needle = cleaned_query.casefold()
                return [
                    item
                    for item in all_items
                    if needle in str(getattr(item, "content", "")).casefold()
                    or needle in str(getattr(item, "category", "")).casefold()
                ]
        return list(self._mem_repo.list_active(limit=limit))

    def get_memory_summaries(self, limit: int = 20) -> list[str]:
        """Return active long-term memory strings ready for prompt injection."""
        records = self.get_active_memories(limit=limit)
        summaries: list[str] = []
        for rec in records:
            text = str(getattr(rec, "content", "")).strip()
            if text:
                summaries.append(text)
        return summaries

    def update_memory(
        self,
        memory_id: int,
        content: str,
        *,
        category: str | None = None,
        importance: int | None = None,
    ) -> Any | None:
        """Update an existing active long-term memory entry."""
        cleaned = _WHITESPACE_RE.sub(" ", str(content or "").strip())
        if len(cleaned) < 2 or cleaned.casefold() in _EMPTY_MEMORY_TOKENS:
            return None
        return self._mem_repo.update(
            int(memory_id),
            cleaned,
            category=category,
            importance=importance,
        )

    def deactivate_memory(self, memory_id: int) -> bool:
        """Soft-delete a long-term memory by ID."""
        return bool(self._mem_repo.deactivate(int(memory_id)))

    def _to_memory_views(self, records: Sequence[Any]) -> tuple[MemoryItemView, ...]:
        views: list[MemoryItemView] = []
        for rec in records:
            created = getattr(rec, "created_at", "")
            created_str = (
                created.isoformat(timespec="minutes")
                if hasattr(created, "isoformat")
                else str(created)
            )
            views.append(
                MemoryItemView(
                    id=int(getattr(rec, "id", 0)),
                    category=str(getattr(rec, "category", "preference")),
                    content=str(getattr(rec, "content", "")),
                    importance=int(getattr(rec, "importance", 1)),
                    created_at=created_str,
                )
            )
        return tuple(views)

    async def emit_memories(self, event_bus: EventBus, query: str = "", limit: int = 100) -> None:
        """Publish `MEMORIES_LOADED` with active long-term memories."""
        records = self.get_active_memories(limit=limit, query=query)
        await event_bus.publish(
            EventName.MEMORIES_LOADED,
            MemoriesLoadedPayload(items=self._to_memory_views(records)),
        )

    def register_handlers(self, event_bus: EventBus) -> list[Callable[[], None]]:
        """Subscribe memory CRUD events on EventBus for the StatusPanel UI."""
        last_query = {"value": ""}

        async def _on_request_memories(payload: Any) -> None:
            query = ""
            if isinstance(payload, RequestMemoriesPayload):
                query = payload.query
            elif isinstance(payload, dict):
                query = str(payload.get("query", ""))
            elif hasattr(payload, "query"):
                query = str(getattr(payload, "query", ""))
            last_query["value"] = query
            await self.emit_memories(event_bus, query=query)

        async def _on_open_status_panel(_payload: Any) -> None:
            await self.emit_memories(event_bus, query=last_query["value"])

        async def _on_add_memory(payload: Any) -> None:
            if not isinstance(payload, AddMemoryPayload):
                return
            self.save_memory(
                payload.content,
                category=payload.category,
                importance=payload.importance,
            )
            await self.emit_memories(event_bus, query=last_query["value"])

        async def _on_update_memory(payload: Any) -> None:
            if not isinstance(payload, UpdateMemoryPayload):
                return
            self.update_memory(
                payload.memory_id,
                payload.content,
                category=payload.category,
                importance=payload.importance,
            )
            await self.emit_memories(event_bus, query=last_query["value"])

        async def _on_delete_memory(payload: Any) -> None:
            if not isinstance(payload, DeleteMemoryPayload):
                return
            self.deactivate_memory(payload.memory_id)
            await self.emit_memories(event_bus, query=last_query["value"])

        return [
            event_bus.subscribe(EventName.REQUEST_MEMORIES, _on_request_memories),
            event_bus.subscribe(EventName.OPEN_STATUS_PANEL, _on_open_status_panel),
            event_bus.subscribe(EventName.ADD_MEMORY, _on_add_memory),
            event_bus.subscribe(EventName.UPDATE_MEMORY, _on_update_memory),
            event_bus.subscribe(EventName.DELETE_MEMORY, _on_delete_memory),
        ]


__all__ = [
    "MemoryManager",
]
