"""Local safe assistant tools package for Desktop AI Pet."""

from ai_pet.tools.base import BaseTool, ToolRegistry, ToolRiskLevel
from ai_pet.tools.clipboard_tool import GetClipboardTool, SetClipboardTool
from ai_pet.tools.launcher_tool import LaunchAppTool
from ai_pet.tools.note_tool import AppendNoteTool, ReadNoteTool, resolve_note_path
from ai_pet.tools.system_tool import GetSystemStatsTool
from ai_pet.tools.todo_timer_tool import ManageTodosTool, SetTimerTool

__all__ = [
    "AppendNoteTool",
    "BaseTool",
    "GetClipboardTool",
    "GetSystemStatsTool",
    "LaunchAppTool",
    "ManageTodosTool",
    "ReadNoteTool",
    "SetClipboardTool",
    "SetTimerTool",
    "ToolRegistry",
    "ToolRiskLevel",
    "resolve_note_path",
]
