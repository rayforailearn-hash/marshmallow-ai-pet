"""SQLite persistence package for Desktop AI Shiba Pet.

This package is strictly headless and must NEVER import PySide6 or any GUI library.
"""

from __future__ import annotations

from ai_pet.storage.database import Database
from ai_pet.storage.repositories import (
    ActivityLogRecord,
    ActivityLogRepository,
    ConversationRecord,
    ConversationRepository,
    MemoryRecord,
    MemoryRepository,
    PetProfile,
    PetProfileRepository,
    SettingsRepository,
    TodoReminderRecord,
    TodoRepository,
)

__all__ = [
    "ActivityLogRecord",
    "ActivityLogRepository",
    "ConversationRecord",
    "ConversationRepository",
    "Database",
    "MemoryRecord",
    "MemoryRepository",
    "PetProfile",
    "PetProfileRepository",
    "SettingsRepository",
    "TodoReminderRecord",
    "TodoRepository",
]
