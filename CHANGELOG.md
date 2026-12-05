# Changelog

All notable changes to **Marshmallow Desktop AI Pet (`marshmallow-ai-pet`)** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.1] - 2026-12-05

### Added
- **Pomodoro Study-at-Desk Animation (`studying`)**: Added 4-frame transparent sprite animation (`assets/sprites/studying/frame_01..04.png`) showing Marshmallow wearing round scholarly glasses sitting at a cozy wooden desk reading and turning pages of an open book, backed by a dedicated `PetState.STUDYING` FSM baseline (priority 25) that persists throughout active Pomodoro sessions and resumes seamlessly after petting, feeding, dragging, or quick chat interruptions.
- **Full-App Bilingual Support (`zh_TW` / `en`)**: Added live Chinese/English switching from `StatusPanel` (`🌐 EN` / `🌐 中文`) or `SettingsDialog` that simultaneously updates `StatusPanel`, `SettingsDialog` (all 4 tabs), `ChatBubble`, `PetWindow` right-click menu, `MarshmallowTray`, built-in nurturing/Pomodoro replies, and AI system prompt language, persisted in SQLite via `EventName.SET_LANGUAGE` / `EventName.LANGUAGE_CHANGED`.
- **Windows Login Auto-Start (`StartupManager`)**: Added a `Launch at Startup` toggle in `SettingsDialog` (`pet.auto_start`) backed by `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` using `pythonw.exe` (no console flash) and `--workdir` path resolution.
- **Bilingual Documentation**: Made English [README.md](README.md) the default with a top language switcher linking to Traditional Chinese [README.zh-TW.md](README.zh-TW.md).

### Changed
- Translated `CHANGELOG.md` into English for international open-source readability.

## [0.2.0] - 2026-12-05

### Added
- **Windows Fullscreen Auto-DND (`#13`)**: Automatically detects fullscreen games, videos, and presentations via Win32 `SHQueryUserNotificationState` and foreground monitor bounds to mute alerts and optionally hide the pet window, cleanly restoring on exit without overriding manual DND.
- **Windows Global Hotkeys (`#14`)**: Registers global shortcuts via Win32 `RegisterHotKey` + Qt `QAbstractNativeEventFilter` (zero extra dependencies)—defaulting to `Ctrl+Shift+Space` (chat bubble) and `Ctrl+Shift+T` (companion status & todo panel).
- **Graphical Settings Window (`#12`)**: 4-tab non-modal settings dialog (Appearance & Schedule, AI Model, Assistant & Hotkeys, Sound & DND) with live apply and atomic `config.yaml` persistence; displays read-only environment-variable detection badges for API keys without ever showing or writing secret values.
- **Long-Term Memory Manager (`#9`)**: Added a 3rd "Long-Term Memories" tab to the Status Panel for searching, adding, editing (content/category/importance), and deleting stored user preferences over `EventBus`.
- **Proactive System Health & Sit Reminders (`#10`)**: Gentle notifications on sustained high CPU/RAM load (15-minute cooldown) and continuous active work intervals (60-minute default), fully respecting DND, fullscreen auto-DND, and quiet hours.
- **Whitelisted App & URL Launcher (`#2`)**: Added the 8th local assistant tool (`launch_app`) restricted strictly to user-configured whitelist aliases (`http(s)://` URLs or existing local files/folders, never arbitrary shell execution).
- **SQLite Schema Migrations & Cooldown Persistence (`#15`)**: Added idempotent `PRAGMA user_version = 2` migrations, persisted petting/feeding cooldowns across restarts, pet name sync, and UTF-8 rotating file logs at `data/ai_pet.log`.
- **Open-Source Foundation**: Added MIT `LICENSE`, `README.md`, `CHANGELOG.md`, `.gitattributes`, and GitHub Actions CI running 94 mocked pytest tests on Windows (Python 3.11 & 3.12).

## [0.1.5] - 2026-12-05

### Added
- **Marshmallow Pomeranian Visual Upgrade**: 9-state, 29-frame transparent storybook-style Pomeranian sprites (adding a 4-frame `eating` cookie animation) and a pastel sky-blue & warm cream UI palette.
- **In-Canvas Micro-Animations & Click-Through Particles**: Action-driven `nod`, `bounce`, `cheer`, `yawn`, `sweat`, and `eat` micro-animations paired with a click-through `ParticleOverlay` (hearts, sparkles, golden biscuit crumbs, sweat drops, and `Zzz`).
- **6 Lightweight CC0 Sound Effects & 4-Layer Audio Gate**: Procedural WAV SFX for petting, feeding, Pomodoro start/complete, reminders, and level-up, gated by global toggle, mute, DND, and quiet hours with SQLite persistence.
- **Productivity & Quick Notes Enhancements**: 3 quick-action buttons and reminder Complete/Snooze controls in `ChatBubble`, custom Pomodoro duration spinbox + live `MM:SS` countdown banner + async Quick Notes viewer tab in `StatusPanel`, read-only `read_note` tool, and todo deletion in `manage_todos`.

### Fixed
- Enabled offline direct local fallback for the System Status quick action and improved HTTP 401/403/404/429 error diagnostics.
- Forced snoozed Pomodoro alerts to reschedule as standard reminders so `+40 XP` focus rewards are never double-awarded.

## [0.1.0] - 2026-12-04

### Added
- Initial MVP desktop companion: PySide6 frameless transparent always-on-top window, multi-monitor clamping, priority `BehaviorFSM`, async `EventBus`, `NurturingEngine` with offline decay, background `Scheduler`, and SQLite WAL storage layer.
- Provider-agnostic PydanticAI model factory (Google Gemini, DeepSeek, OpenAI, Alibaba Qwen, Ollama, and OpenAI-compatible endpoints) with typed `PetReply` structured output.
- 6 core safe local assistant tools (clipboard read/write, todo management, timer/Pomodoro, system resource stats, and quick note appending) with headless mocked `pytest` coverage.
