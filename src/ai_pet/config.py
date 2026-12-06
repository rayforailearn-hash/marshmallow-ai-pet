"""Configuration models and loader for Desktop AI Shiba Pet."""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any, Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator
import yaml

ProviderType = Literal[
    "gemini",
    "deepseek",
    "openai",
    "alibaba",
    "ollama",
    "openai_compatible",
]

LanguageCode = Literal["zh_TW", "en"]
SkinType = Literal["storybook", "flocked_3d"]

DEFAULT_RADIAL_MENU_ACTIONS: tuple[str, ...] = (
    "open_chat_input",
    "screenshot_qa",
    "open_todo_bubble",
    "start_pomodoro",
    "feed_pet",
    "clipboard_group",
    "open_status_panel",
    "more_group",
)

ALL_RADIAL_MENU_ACTIONS: tuple[str, ...] = (
    "open_chat_input",
    "screenshot_qa",
    "open_todo_bubble",
    "start_pomodoro",
    "feed_pet",
    "clipboard_group",
    "open_status_panel",
    "more_group",
    "nap_or_wake",
    "translate_clipboard",
    "summarize_clipboard",
    "system_stats",
    "toggle_skin",
    "toggle_dnd",
    "open_settings",
    "reset_position",
    "quit",
)

_RADIAL_ACTION_SET: frozenset[str] = frozenset(ALL_RADIAL_MENU_ACTIONS)

_TIME_HHMM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d\Z")


class PetSettings(BaseModel):
    """Desktop pet appearance and behavior configuration."""

    name: str = Field(default="棉花糖", min_length=1, max_length=64)
    species: str = Field(default="pomeranian", min_length=1, max_length=64)
    skin: SkinType = "storybook"
    scale: float = Field(default=1.0, ge=0.25, le=4.0)
    always_on_top: bool = True
    enable_roaming: bool = True
    quiet_hours: list[str] = Field(default_factory=lambda: ["00:30", "07:30"])
    language: LanguageCode = "zh_TW"
    auto_start: bool = False
    radial_menu_actions: list[str] = Field(
        default_factory=lambda: list(DEFAULT_RADIAL_MENU_ACTIONS)
    )

    @field_validator("quiet_hours")
    @classmethod
    def _validate_quiet_hours(cls, value: list[str]) -> list[str]:
        if len(value) != 2:
            raise ValueError("quiet_hours must contain exactly 2 [start, end] HH:MM strings")
        for item in value:
            if not _TIME_HHMM_RE.fullmatch(item):
                raise ValueError(f"Invalid HH:MM quiet_hours entry: {item!r}")
        return list(value)

    @field_validator("radial_menu_actions", mode="before")
    @classmethod
    def _validate_radial_menu_actions(cls, value: Any) -> list[str]:
        if value is None or not isinstance(value, (list, tuple)):
            return list(DEFAULT_RADIAL_MENU_ACTIONS)
        cleaned: list[str] = []
        for raw in value:
            key = str(raw).strip()
            if key in _RADIAL_ACTION_SET and key not in cleaned:
                cleaned.append(key)
        if len(cleaned) < 3:
            return list(DEFAULT_RADIAL_MENU_ACTIONS)
        return cleaned[:8]


class LLMSettings(BaseModel):
    """LLM provider and inference configuration."""

    provider: ProviderType = "gemini"
    model: str = Field(default="gemini-2.5-flash", min_length=1)
    base_url: str | None = None
    api_key_env: str = Field(default="GEMINI_API_KEY", min_length=1)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    timeout_seconds: int = Field(default=20, ge=1, le=300)
    max_retries: int = Field(default=2, ge=0, le=10)
    max_context_turns: int = Field(default=12, ge=1, le=100)

    def get_api_key(self) -> str | None:
        """Resolve the configured API key dynamically from environment variables."""
        raw = os.getenv(self.api_key_env)
        if raw is None:
            return None
        stripped = raw.strip()
        return stripped if stripped else None


class AssistantSettings(BaseModel):
    """Assistant tools and local privacy boundaries."""

    notes_file: str = Field(default="data/quick_notes.md", min_length=1)
    max_clipboard_chars: int = Field(default=4000, ge=100, le=100000)
    app_whitelist: dict[str, str] = Field(default_factory=dict)
    default_pomodoro_minutes: int = Field(default=25, ge=1, le=1440)
    pomodoro_presets: list[int] = Field(default_factory=lambda: [15, 25, 45])
    fullscreen_auto_dnd: bool = True
    fullscreen_hide_pet: bool = True
    fullscreen_poll_seconds: float = Field(default=2.0, ge=0.5, le=30.0)
    hotkeys_enabled: bool = True
    hotkey_chat: str = Field(default="Ctrl+Shift+Space", max_length=64)
    hotkey_todo: str = Field(default="Ctrl+Shift+T", max_length=64)
    hotkey_screenshot: str = Field(default="Ctrl+Shift+S", max_length=64)
    proactive_care_enabled: bool = True
    system_health_interval_seconds: int = Field(default=60, ge=10, le=3600)
    system_cpu_threshold: float = Field(default=90.0, ge=50.0, le=100.0)
    system_mem_threshold: float = Field(default=90.0, ge=50.0, le=100.0)
    sit_reminder_minutes: int = Field(default=60, ge=0, le=480)

    @field_validator("app_whitelist", mode="before")
    @classmethod
    def _coerce_none_whitelist(cls, value: Any) -> Any:
        return {} if value is None else value

    @field_validator("pomodoro_presets")
    @classmethod
    def _validate_pomodoro_presets(cls, value: list[int]) -> list[int]:
        cleaned = [int(v) for v in value if 1 <= int(v) <= 1440]
        return cleaned if cleaned else [15, 25, 45]


QuietHoursSoundMode = Literal["mute_all", "alerts_only"]


class SoundSettings(BaseModel):
    """Lightweight sound effect playback and quiet-hours mute settings."""

    enabled: bool = True
    muted: bool = False
    volume: float = Field(default=0.7, ge=0.0, le=1.0)
    respect_quiet_hours: bool = True
    quiet_hours_mode: QuietHoursSoundMode = "mute_all"


class AppConfig(BaseModel):
    """Root application configuration matching SDD §5.2 and v0.1.5 extensions."""

    pet: PetSettings = Field(default_factory=PetSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    assistant: AssistantSettings = Field(default_factory=AssistantSettings)
    sound: SoundSettings = Field(default_factory=SoundSettings)

    def get_api_key(self) -> str | None:
        """Convenience wrapper returning the active LLM API key from environment."""
        return self.llm.get_api_key()


# Alias aligned with architecture docs referencing PetConfig
PetConfig = AppConfig


def load_config(
    config_path: str | Path | None = "config.yaml",
    env_path: str | Path | None = ".env",
) -> AppConfig:
    """Load `.env` (if present) and parse `config.yaml` with SDD §5.2 defaults.

    If `config_path` does not exist or is None, returns default `AppConfig()`.
    Partial sections or null sub-mappings cleanly fall back to defaults.
    """
    if env_path is not None:
        env_file = Path(env_path)
        if env_file.is_file():
            load_dotenv(dotenv_path=env_file, override=False)

    if config_path is None:
        return AppConfig()

    cfg_file = Path(config_path)
    if not cfg_file.is_file():
        return AppConfig()

    raw_text = cfg_file.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw_text)
    if parsed is None:
        return AppConfig()
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected mapping at root of {cfg_file}, got {type(parsed).__name__}")

    normalized: dict[str, Any] = {}
    for section in ("pet", "llm", "assistant", "sound"):
        if section in parsed and parsed[section] is not None:
            if not isinstance(parsed[section], dict):
                raise ValueError(
                    f"Expected mapping for config section '{section}', "
                    f"got {type(parsed[section]).__name__}"
                )
            normalized[section] = parsed[section]

    return AppConfig.model_validate(normalized)


def is_api_key_configured(api_key_env: str) -> bool:
    """Return True if the environment variable named `api_key_env` is set and non-empty.

    Never returns or logs the secret value itself.
    """
    env_name = (api_key_env or "").strip()
    if not env_name:
        return False
    raw = os.getenv(env_name)
    return bool(raw and raw.strip())


def save_config(
    config: AppConfig,
    config_path: str | Path = "config.yaml",
) -> Path:
    """Persist `AppConfig` cleanly to UTF-8 YAML via atomic temp-file replacement.

    API keys are NEVER written to YAML; only `llm.api_key_env` variable names are stored.
    """
    target = Path(config_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = config.model_dump(mode="json")
    rendered = yaml.safe_dump(
        payload,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    )
    tmp_path = target.with_suffix(target.suffix + ".tmp")
    tmp_path.write_text(rendered, encoding="utf-8")
    tmp_path.replace(target)
    return target


__all__ = [
    "ALL_RADIAL_MENU_ACTIONS",
    "AppConfig",
    "AssistantSettings",
    "DEFAULT_RADIAL_MENU_ACTIONS",
    "LLMSettings",
    "LanguageCode",
    "PetConfig",
    "PetSettings",
    "ProviderType",
    "QuietHoursSoundMode",
    "SkinType",
    "SoundSettings",
    "is_api_key_configured",
    "load_config",
    "save_config",
]
