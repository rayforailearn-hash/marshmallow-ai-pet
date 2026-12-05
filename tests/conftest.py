"""Shared pytest fixtures and headless Qt configuration for Agent_1 tests."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

# Ensure headless Qt offscreen platform before any PySide6 widgets are instantiated.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
import pytest

from ai_pet.config import AppConfig, AssistantSettings, LLMSettings, PetSettings

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Return the repository root directory."""
    return REPO_ROOT


@pytest.fixture(scope="session")
def sprites_dir() -> Path:
    """Return the path to `assets/sprites`."""
    return REPO_ROOT / "assets" / "sprites"


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    """Session-scoped QApplication configured for headless offscreen testing."""
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication(["ai-pet-tests"])
    app.setQuitOnLastWindowClosed(False)
    yield app
    app.processEvents()


def build_app_config(
    *,
    pet: dict[str, Any] | None = None,
    llm: dict[str, Any] | None = None,
    assistant: dict[str, Any] | None = None,
) -> AppConfig:
    """Construct an isolated AppConfig with optional section overrides."""
    return AppConfig(
        pet=PetSettings(**(pet or {})),
        llm=LLMSettings(**(llm or {})),
        assistant=AssistantSettings(**(assistant or {})),
    )


@pytest.fixture
def make_config():
    """Factory fixture producing isolated AppConfig instances."""
    return build_app_config
