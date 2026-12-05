"""Desktop UI presentation layer (PySide6) for Desktop AI Pet (Marshmallow)."""

from __future__ import annotations

from ai_pet.ui.chat_bubble import ChatBubble
from ai_pet.ui.particle_overlay import ParticleOverlay
from ai_pet.ui.pet_window import PetWindow
from ai_pet.ui.sound_manager import SoundManager
from ai_pet.ui.sprite_renderer import FSM_TO_SPRITE_STATE, SpriteRenderer
from ai_pet.ui.status_panel import StatusPanel
from ai_pet.ui.tray import MarshmallowTray, ShibaTray, Tray

__all__ = [
    "ChatBubble",
    "FSM_TO_SPRITE_STATE",
    "MarshmallowTray",
    "ParticleOverlay",
    "PetWindow",
    "ShibaTray",
    "SoundManager",
    "SpriteRenderer",
    "StatusPanel",
    "Tray",
]
