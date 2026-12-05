"""PydanticAI structured output and dependency schemas (SDD §4.4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

EmotionType = Literal[
    "neutral",
    "happy",
    "excited",
    "sleepy",
    "tired",
    "curious",
    "proud",
    "worried",
]

ActionType = Literal[
    "none",
    "nod",
    "bounce",
    "yawn",
    "cheer",
    "sweat",
    "eat",
]


class PetReply(BaseModel):
    """Structured reply produced by the desktop pet AI agent to drive text & animation."""

    reply: str = Field(description="給使用者的繁體中文自然對話回覆")
    emotion: EmotionType = "neutral"
    action: ActionType = "none"
    memory_candidate: str | None = Field(
        default=None,
        description="若對話包含值得長期記住的使用者偏好，簡短記錄一句；否則為 null",
    )


@dataclass
class PetAgentDeps:
    """Runtime dependency bundle injected into PydanticAI prompts and tools."""

    pet_name: str = "棉花糖"
    species: str = "pomeranian"
    level: int = 1
    xp: int = 0
    energy: int = 80
    mood: int = 80
    affinity: int = 0
    trait_coder: int = 0
    trait_scholar: int = 0
    trait_organizer: int = 0
    memories: list[str] = field(default_factory=list)
    quiet_hours: tuple[str, str] = ("00:30", "07:30")
    language: str = "zh_TW"
    quick_action: str | None = None
    used_tools: list[str] = field(default_factory=list)
    used_traits: list[str] = field(default_factory=list)
    last_clipboard_output: str | None = None
    event_bus: Any | None = None
    config: Any | None = None


__all__ = [
    "ActionType",
    "EmotionType",
    "PetAgentDeps",
    "PetReply",
]
