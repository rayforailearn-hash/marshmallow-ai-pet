"""Base tool abstraction and registry for Desktop AI Shiba Pet.

All local assistant skills inherit from `BaseTool` and are managed via `ToolRegistry`.
No arbitrary shell execution or `eval` tools are permitted.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum
import logging
from typing import Any

logger = logging.getLogger(__name__)


class ToolRiskLevel(StrEnum):
    """Permission tier for local assistant tools (SDD §4.5)."""

    READ_ONLY = "read_only"
    SAFE_WRITE = "safe_write"
    CONFIRM_REQUIRED = "confirm"


class BaseTool(ABC):
    """Abstract base class implemented by every local assistant tool."""

    name: str
    description: str
    parameters_schema: dict[str, Any] = {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }
    risk_level: ToolRiskLevel = ToolRiskLevel.READ_ONLY
    trait_category: str = "general"

    @abstractmethod
    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        """Run the tool asynchronously and return a JSON-serializable result dict."""


class ToolRegistry:
    """Registry and safe async executor for `BaseTool` instances."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        """Register a tool by its unique `name`."""
        if not isinstance(tool, BaseTool):
            raise TypeError(f"Expected BaseTool instance, got {type(tool).__name__}")
        name = getattr(tool, "name", "").strip()
        if not name:
            raise ValueError("Tool must define a non-empty 'name'")
        self._tools[name] = tool

    def unregister(self, name: str) -> bool:
        """Remove a registered tool by name. Returns True if removed."""
        return self._tools.pop(name, None) is not None

    def get(self, name: str) -> BaseTool | None:
        """Look up a registered tool by name."""
        return self._tools.get(name)

    def list_tools(self) -> list[BaseTool]:
        """Return all registered tools in registration order."""
        return list(self._tools.values())

    async def execute(self, name: str, **kwargs: Any) -> dict[str, Any]:
        """Safely execute a registered tool, catching exceptions into error dicts."""
        tool = self._tools.get(name)
        if tool is None:
            return {
                "ok": False,
                "error": f"找不到名為 '{name}' 的工具。",
            }

        try:
            result = await tool.execute(**kwargs)
        except Exception as exc:
            logger.exception("Tool '%s' raised an unexpected error", name)
            return {
                "ok": False,
                "error": f"工具 '{name}' 執行失敗：{exc}",
            }

        if not isinstance(result, dict):
            return {"ok": True, "result": result}
        return result


__all__ = [
    "BaseTool",
    "ToolRegistry",
    "ToolRiskLevel",
]
