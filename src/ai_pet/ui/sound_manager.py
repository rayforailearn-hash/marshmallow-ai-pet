"""Non-blocking lightweight sound effect manager backed by PySide6 QSoundEffect."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
import json
import logging
from pathlib import Path
import time
from typing import Any, Protocol

from PySide6.QtCore import QObject, QUrl

from ai_pet.config import AppConfig
from ai_pet.core.event_bus import (
    AlertPayload,
    DndChangedPayload,
    EventBus,
    EventName,
    MuteChangedPayload,
    VolumePayload,
)
from ai_pet.core.fsm import is_time_in_quiet_hours

logger = logging.getLogger(__name__)

DEFAULT_SOUND_FILES: dict[str, str] = {
    "pet": "pet_soft.wav",
    "feed": "feed_crunch.wav",
    "pomodoro_start": "pomodoro_start.wav",
    "pomodoro_done": "pomodoro_done.wav",
    "reminder": "reminder_bell.wav",
    "level_up": "level_up.wav",
}

_ALERT_ONLY_QUIET_KEYS: frozenset[str] = frozenset({"reminder", "pomodoro_done"})


class SoundBackend(Protocol):
    """Minimal sound playback backend protocol for dependency injection in tests."""

    def play(self, key: str, volume: float) -> Any: ...


class _QtSoundEffectBackend:
    """Preloaded Qt6 QSoundEffect pool with graceful degradation on missing files/devices."""

    def __init__(
        self,
        sounds_dir: Path,
        sound_files: dict[str, str],
        parent: QObject | None = None,
    ) -> None:
        self._effects: dict[str, Any] = {}
        self._available = False

        try:
            from PySide6.QtMultimedia import QMediaDevices, QSoundEffect
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.warning("PySide6.QtMultimedia unavailable; sound playback disabled: %s", exc)
            return

        try:
            outputs = QMediaDevices.audioOutputs()
        except Exception as exc:
            logger.warning("Unable to query audio output devices; disabling sound playback: %s", exc)
            return

        if not outputs:
            logger.warning("No audio output devices detected; sound playback will be skipped.")
            return

        root_resolved = sounds_dir.resolve()
        for key, rel_name in sound_files.items():
            if not isinstance(rel_name, str) or not rel_name.strip():
                continue
            candidate = (sounds_dir / rel_name).resolve()
            try:
                candidate.relative_to(root_resolved)
            except ValueError:
                logger.warning("Skipping out-of-bounds sound path %r for key %r", rel_name, key)
                continue
            if not candidate.is_file():
                logger.warning("Sound asset missing for key %r: %s", key, candidate)
                continue
            try:
                effect = QSoundEffect(parent)
                effect.setSource(QUrl.fromLocalFile(str(candidate)))
                effect.setLoopCount(1)
                self._effects[key] = effect
            except Exception as exc:
                logger.warning("Failed to preload sound %r from %s: %s", key, candidate, exc)

        self._available = bool(self._effects)

    @property
    def loaded_keys(self) -> tuple[str, ...]:
        return tuple(self._effects.keys())

    def play(self, key: str, volume: float) -> bool:
        if not self._available:
            return False
        effect = self._effects.get(key)
        if effect is None:
            return False
        try:
            effect.setMuted(False)
            effect.setVolume(max(0.0, min(1.0, float(volume))))
            effect.play()
            return True
        except Exception as exc:
            logger.warning("Failed to play sound %r: %s", key, exc)
            return False

    def cleanup(self) -> None:
        for effect in self._effects.values():
            try:
                effect.stop()
                effect.deleteLater()
            except Exception:
                pass
        self._effects.clear()
        self._available = False


def _resolve_sound_manifest(sounds_dir: Path) -> dict[str, str]:
    mapping = dict(DEFAULT_SOUND_FILES)
    manifest_path = sounds_dir / "manifest.json"
    if not manifest_path.is_file():
        return mapping
    try:
        parsed = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to parse sound manifest %s: %s", manifest_path, exc)
        return mapping

    raw_sounds = parsed.get("sounds") if isinstance(parsed, dict) else None
    if isinstance(raw_sounds, dict):
        for key, entry in raw_sounds.items():
            if isinstance(entry, str) and entry.strip():
                mapping[str(key)] = entry.strip()
            elif isinstance(entry, dict) and isinstance(entry.get("file"), str):
                fname = entry["file"].strip()
                if fname:
                    mapping[str(key)] = fname
    return mapping


class SoundManager(QObject):
    """EventBus-driven non-blocking sound effect coordinator with 4-layer mute gating."""

    _PET_COOLDOWN_S: float = 1.5

    def __init__(
        self,
        event_bus: EventBus,
        config: AppConfig,
        sounds_dir: str | Path = "assets/sounds",
        *,
        backend: SoundBackend | None = None,
        clock: Callable[[], datetime | float] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._event_bus = event_bus
        self._config = config
        self._sounds_dir = Path(sounds_dir)
        self._clock = clock
        self._cleaned_up = False

        sound_cfg = getattr(config, "sound", None)
        self._muted: bool = bool(getattr(sound_cfg, "muted", False))
        self._volume: float = max(0.0, min(1.0, float(getattr(sound_cfg, "volume", 0.7))))
        self._dnd_enabled: bool = False
        self._pomodoro_active: bool = False
        self._last_pet_sound_at: float = float("-inf")

        if backend is not None:
            self._backend: Any = backend
        else:
            sound_files = _resolve_sound_manifest(self._sounds_dir)
            self._backend = _QtSoundEffectBackend(self._sounds_dir, sound_files, parent=self)

        self._unsubscribers: list[Callable[[], None]] = [
            self._event_bus.subscribe(EventName.POMODORO_STARTED, self._on_pomodoro_started),
            self._event_bus.subscribe(EventName.POMODORO_COMPLETED, self._on_pomodoro_completed),
            self._event_bus.subscribe(EventName.TODOS_UPDATED, self._on_todos_updated),
            self._event_bus.subscribe(EventName.ALERT, self._on_alert),
            self._event_bus.subscribe(EventName.PET_PETTED, self._on_pet_petted),
            self._event_bus.subscribe(EventName.FEED_PET, self._on_feed_pet),
            self._event_bus.subscribe(EventName.LEVEL_UP, self._on_level_up),
            self._event_bus.subscribe(EventName.DND_CHANGED, self._on_dnd_changed),
            self._event_bus.subscribe(EventName.MUTE_CHANGED, self._on_mute_changed),
            self._event_bus.subscribe(EventName.VOLUME_CHANGED, self._on_volume_changed),
        ]

    @property
    def muted(self) -> bool:
        return self._muted

    @property
    def volume(self) -> float:
        return self._volume

    @property
    def dnd_enabled(self) -> bool:
        return self._dnd_enabled

    @property
    def loaded_keys(self) -> tuple[str, ...]:
        keys = getattr(self._backend, "loaded_keys", None)
        if keys is not None:
            return tuple(keys)
        return tuple(DEFAULT_SOUND_FILES.keys())

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)

    def set_volume(self, volume: float) -> None:
        self._volume = max(0.0, min(1.0, float(volume)))

    def set_dnd(self, enabled: bool) -> None:
        self._dnd_enabled = bool(enabled)

    def update_config(self, config: AppConfig) -> None:
        """Apply updated SoundSettings / quiet_hours at runtime."""
        self._config = config
        sound_cfg = getattr(config, "sound", None)
        if sound_cfg is not None:
            self._volume = max(0.0, min(1.0, float(getattr(sound_cfg, "volume", self._volume))))

    def _now_datetime(self) -> datetime:
        if self._clock is not None:
            val = self._clock()
            if isinstance(val, datetime):
                return val
        return datetime.now()

    def _now_monotonic(self) -> float:
        if self._clock is not None:
            val = self._clock()
            if isinstance(val, datetime):
                return val.timestamp()
            if isinstance(val, (int, float)):
                return float(val)
        return time.monotonic()

    def _is_quiet_hours_blocked(self, sound_key: str) -> bool:
        sound_cfg = getattr(self._config, "sound", None)
        respect_quiet = bool(getattr(sound_cfg, "respect_quiet_hours", True))
        if not respect_quiet:
            return False
        quiet_hours = getattr(self._config.pet, "quiet_hours", ())
        if not is_time_in_quiet_hours(quiet_hours, self._now_datetime()):
            return False
        mode = str(getattr(sound_cfg, "quiet_hours_mode", "mute_all")).strip().lower()
        if mode == "alerts_only":
            return sound_key in _ALERT_ONLY_QUIET_KEYS
        # Default D4 ("mute_all"): silence all sounds during quiet hours
        return True

    def should_play(self, sound_key: str) -> bool:
        """Evaluate the 4-layer sound gate before triggering playback."""
        if self._cleaned_up:
            return False
        sound_cfg = getattr(self._config, "sound", None)
        enabled = bool(getattr(sound_cfg, "enabled", True))
        if not enabled:
            return False
        if self._muted or self._dnd_enabled:
            return False
        if self._volume <= 0.0:
            return False
        if self._is_quiet_hours_blocked(sound_key):
            return False
        return True

    def play(self, sound_key: str) -> bool:
        """Play a sound key through the configured backend if all gates allow it."""
        if not self.should_play(sound_key):
            return False
        try:
            result = self._backend.play(sound_key, self._volume)
            return True if result is None else bool(result)
        except Exception as exc:
            logger.warning("Sound backend failed for key %r: %s", sound_key, exc)
            return False

    # ------------------------------------------------------------------
    # EventBus handlers
    # ------------------------------------------------------------------

    def _on_pomodoro_started(self, _payload: Any) -> None:
        self._pomodoro_active = True
        self.play("pomodoro_start")

    def _on_pomodoro_completed(self, _payload: Any) -> None:
        self._pomodoro_active = False
        self.play("pomodoro_done")

    def _on_todos_updated(self, payload: Any) -> None:
        if not hasattr(payload, "items"):
            return
        items = getattr(payload, "items", ())
        self._pomodoro_active = any(
            getattr(item, "kind", "") == "pomodoro"
            and getattr(item, "status", "") == "pending"
            for item in items
        )

    def _on_alert(self, payload: Any) -> None:
        if isinstance(payload, AlertPayload):
            source = payload.source
        elif isinstance(payload, dict):
            source = str(payload.get("source", "system"))
        else:
            source = str(getattr(payload, "source", "system"))
        # Deduplicate with POMODORO_COMPLETED (which emits both POMODORO_COMPLETED and ALERT(source="pomodoro"))
        if str(source).strip().lower() == "pomodoro":
            return
        if self._pomodoro_active:
            return
        self.play("reminder")

    def _on_pet_petted(self, _payload: Any) -> None:
        if self._pomodoro_active:
            return
        now = self._now_monotonic()
        if (now - self._last_pet_sound_at) < self._PET_COOLDOWN_S:
            return
        if self.play("pet"):
            self._last_pet_sound_at = now

    def _on_feed_pet(self, _payload: Any) -> None:
        if self._pomodoro_active:
            return
        self.play("feed")

    def _on_level_up(self, _payload: Any) -> None:
        self.play("level_up")

    def _on_dnd_changed(self, payload: Any) -> None:
        if isinstance(payload, DndChangedPayload):
            self.set_dnd(payload.enabled)
        elif isinstance(payload, bool):
            self.set_dnd(payload)
        elif hasattr(payload, "enabled"):
            self.set_dnd(bool(payload.enabled))

    def _on_mute_changed(self, payload: Any) -> None:
        if isinstance(payload, MuteChangedPayload):
            self.set_muted(payload.muted)
        elif isinstance(payload, bool):
            self.set_muted(payload)
        elif hasattr(payload, "muted"):
            self.set_muted(bool(payload.muted))

    def _on_volume_changed(self, payload: Any) -> None:
        if isinstance(payload, VolumePayload):
            self.set_volume(payload.volume)
        elif isinstance(payload, (int, float)):
            self.set_volume(float(payload))
        elif hasattr(payload, "volume"):
            self.set_volume(float(payload.volume))

    def cleanup(self) -> None:
        """Unsubscribe all EventBus handlers and dispose preloaded sound resources."""
        if self._cleaned_up:
            return
        self._cleaned_up = True

        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()

        cleanup_fn = getattr(self._backend, "cleanup", None)
        if callable(cleanup_fn):
            cleanup_fn()


__all__ = ["DEFAULT_SOUND_FILES", "SoundBackend", "SoundManager"]
