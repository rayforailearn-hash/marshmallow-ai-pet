"""Desktop UI presentation layer (PySide6) for Desktop AI Pet (Marshmallow)."""

from __future__ import annotations

from ai_pet.ui.accessory_overlay import SUPPORTED_ACCESSORIES, draw_accessories
from ai_pet.ui.chat_bubble import ChatBubble
from ai_pet.ui.fullscreen_monitor import FullscreenMonitor
from ai_pet.ui.hotkey_manager import HotkeyManager
from ai_pet.ui.particle_overlay import ParticleOverlay
from ai_pet.ui.pet_window import PetWindow
from ai_pet.ui.radial_menu import BubbleNode, RadialMenu
from ai_pet.ui.screenshot_overlay import ScreenshotOverlay
from ai_pet.ui.settings_dialog import SettingsDialog
from ai_pet.ui.sound_manager import SoundBackend, SoundManager
from ai_pet.ui.sprite_renderer import FSM_TO_SPRITE_STATE, SpriteRenderer
from ai_pet.ui.status_panel import StatusPanel
from ai_pet.ui.todo_bubble import TodoBubble
from ai_pet.ui.todo_reminder_widget import TodoReminderWidget
from ai_pet.ui.tray import MarshmallowTray, ShibaTray, Tray

__all__ = [
    "BubbleNode",
    "ChatBubble",
    "FSM_TO_SPRITE_STATE",
    "FullscreenMonitor",
    "HotkeyManager",
    "MarshmallowTray",
    "ParticleOverlay",
    "PetWindow",
    "RadialMenu",
    "SUPPORTED_ACCESSORIES",
    "ScreenshotOverlay",
    "SettingsDialog",
    "ShibaTray",
    "SoundBackend",
    "SoundManager",
    "SpriteRenderer",
    "StatusPanel",
    "TodoBubble",
    "TodoReminderWidget",
    "Tray",
    "draw_accessories",
]
