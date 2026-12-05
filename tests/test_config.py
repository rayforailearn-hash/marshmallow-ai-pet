"""Tests for configuration loading, validation, env key lookup, and secret hygiene."""

from __future__ import annotations

from pathlib import Path
import re

from pydantic import ValidationError
import pytest

from ai_pet.config import (
    AppConfig,
    AssistantSettings,
    LLMSettings,
    PetConfig,
    PetSettings,
    load_config,
)

# Common secret / API key prefixes that must never appear hardcoded in repo files.
_FORBIDDEN_KEY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"sk-proj-[A-Za-z0-9_-]{20,}"),
    re.compile(r"gsk_[A-Za-z0-9]{20,}"),
)


def test_default_config_yaml_matches_sdd_5_2(repo_root: Path) -> None:
    cfg = load_config(
        config_path=repo_root / "config.yaml",
        env_path=repo_root / ".env.nonexistent",
    )

    assert PetConfig is AppConfig
    assert cfg.pet.name == "棉花糖"
    assert cfg.pet.species == "pomeranian"
    assert cfg.pet.scale == 1.0
    assert cfg.pet.always_on_top is True
    assert cfg.pet.enable_roaming is True
    assert cfg.pet.quiet_hours == ["00:30", "07:30"]

    assert cfg.llm.provider == "deepseek"
    assert cfg.llm.model == "deepseek-chat"
    assert cfg.llm.base_url is None
    assert cfg.llm.api_key_env == "DEEPSEEK_API_KEY"
    assert cfg.llm.temperature == 0.7
    assert cfg.llm.timeout_seconds == 20
    assert cfg.llm.max_retries == 2
    assert cfg.llm.max_context_turns == 12

    # Pydantic model defaults still follow SDD §5.2 baseline
    default_cfg = AppConfig()
    assert default_cfg.llm.provider == "gemini"
    assert default_cfg.llm.model == "gemini-2.5-flash"
    assert default_cfg.llm.api_key_env == "GEMINI_API_KEY"

    assert cfg.assistant.notes_file == "data/quick_notes.md"
    assert cfg.assistant.max_clipboard_chars == 4000
    assert cfg.assistant.app_whitelist == {}


def test_load_config_fallbacks_for_missing_empty_and_partial(tmp_path: Path) -> None:
    # Missing file falls back to defaults
    missing_cfg = load_config(config_path=tmp_path / "does_not_exist.yaml", env_path=None)
    assert missing_cfg == AppConfig()

    # None path falls back to defaults
    none_cfg = load_config(config_path=None, env_path=None)
    assert none_cfg == AppConfig()

    # Empty / null YAML falls back to defaults
    empty_file = tmp_path / "empty.yaml"
    empty_file.write_text("# empty config\n", encoding="utf-8")
    assert load_config(config_path=empty_file, env_path=None) == AppConfig()

    # Partial sections + null sub-mappings cleanly fall back to defaults
    partial_file = tmp_path / "partial.yaml"
    partial_file.write_text(
        "pet:\n"
        "  name: 豆柴\n"
        "llm: null\n"
        "assistant:\n"
        "  app_whitelist: null\n",
        encoding="utf-8",
    )
    partial_cfg = load_config(config_path=partial_file, env_path=None)
    assert partial_cfg.pet.name == "豆柴"
    assert partial_cfg.pet.quiet_hours == ["00:30", "07:30"]
    assert partial_cfg.llm.provider == "gemini"
    assert partial_cfg.llm.model == "gemini-2.5-flash"
    assert partial_cfg.assistant.app_whitelist == {}
    assert partial_cfg.assistant.notes_file == "data/quick_notes.md"


def test_load_config_rejects_non_mapping_root_or_section(tmp_path: Path) -> None:
    bad_root = tmp_path / "bad_root.yaml"
    bad_root.write_text("- item1\n- item2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Expected mapping at root"):
        load_config(config_path=bad_root, env_path=None)

    bad_section = tmp_path / "bad_section.yaml"
    bad_section.write_text("pet: not_a_dict\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Expected mapping for config section 'pet'"):
        load_config(config_path=bad_section, env_path=None)


@pytest.mark.parametrize("bad_provider", ["claude", "bedrock", "", "GEMINI"])
def test_validation_rejects_invalid_provider(bad_provider: str) -> None:
    with pytest.raises(ValidationError):
        LLMSettings(provider=bad_provider)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "bad_quiet_hours",
    [
        [],
        ["00:30"],
        ["00:30", "07:30", "12:00"],
        ["24:00", "07:30"],
        ["00:60", "07:30"],
        ["0:30", "07:30"],
        ["invalid", "07:30"],
        ["00:30\n", "07:30"],
        ["\n00:30", "07:30"],
        ["00:30", "07:30\n"],
        ["00:30\r\n", "07:30"],
    ],
)
def test_validation_rejects_bad_quiet_hours(bad_quiet_hours: list[str]) -> None:
    with pytest.raises(ValidationError):
        PetSettings(quiet_hours=bad_quiet_hours)


def test_validation_rejects_out_of_range_numeric_fields() -> None:
    with pytest.raises(ValidationError):
        PetSettings(scale=0.1)
    with pytest.raises(ValidationError):
        LLMSettings(temperature=2.5)
    with pytest.raises(ValidationError):
        AssistantSettings(max_clipboard_chars=10)


def test_dynamic_get_api_key_via_monkeypatch(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = AppConfig()
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert cfg.get_api_key() is None

    monkeypatch.setenv("GEMINI_API_KEY", "   ")
    assert cfg.get_api_key() is None

    monkeypatch.setenv("GEMINI_API_KEY", " test-gemini-key-123 ")
    assert cfg.get_api_key() == "test-gemini-key-123"

    deepseek_cfg = AppConfig(
        llm=LLMSettings(
            provider="deepseek",
            model="deepseek-chat",
            api_key_env="DEEPSEEK_API_KEY",
        )
    )
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert deepseek_cfg.get_api_key() is None
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-key-xyz")
    assert deepseek_cfg.get_api_key() == "ds-key-xyz"


def test_load_config_reads_env_file_without_overriding_existing_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "GEMINI_API_KEY=from-dotenv-file\nDEEPSEEK_API_KEY=ds-from-dotenv\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GEMINI_API_KEY", "already-set-in-env")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    cfg = load_config(config_path=None, env_path=env_file)
    assert cfg.get_api_key() == "already-set-in-env"

    ds_cfg = AppConfig(llm=LLMSettings(provider="deepseek", api_key_env="DEEPSEEK_API_KEY"))
    assert ds_cfg.get_api_key() == "ds-from-dotenv"


def test_zero_hardcoded_api_keys_in_src_and_config(repo_root: Path) -> None:
    files_to_scan = list((repo_root / "src").rglob("*.py")) + [repo_root / "config.yaml"]
    assert files_to_scan, "Expected source files and config.yaml to exist"

    for path in files_to_scan:
        content = path.read_text(encoding="utf-8")
        for pattern in _FORBIDDEN_KEY_PATTERNS:
            match = pattern.search(content)
            assert match is None, f"Potential hardcoded API key found in {path}: {match.group(0)}"

    config_text = (repo_root / "config.yaml").read_text(encoding="utf-8")
    assert "api_key:" not in config_text
