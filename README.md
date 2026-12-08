<p align="center">
  <img src="docs/media/marshmallow_preview.gif" alt="Marshmallow Desktop AI Pet — Dual Skins, Layered Wardrobe & Animations Preview" width="640" />
</p>

# Marshmallow Desktop AI Pet (`marshmallow-ai-pet`)

**English** | [繁體中文](README.zh-TW.md)

[![CI](https://github.com/rayforailearn-hash/marshmallow-ai-pet/actions/workflows/ci.yml/badge.svg)](https://github.com/rayforailearn-hash/marshmallow-ai-pet/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](pyproject.toml)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6.svg)](#requirements--quick-start)

A Windows desktop AI companion that blends a **practical local desktop assistant** with a **cozy nurturing pet game**.

Meet **Marshmallow (棉花糖)**—a fluffy white storybook-style Pomeranian wearing a pastel sky-blue bow. She peacefully roams, naps, and keeps you company on your desktop; whenever you need a hand, she translates or summarizes your clipboard, records and previews Markdown quick notes, manages todos and Pomodoro focus sessions, checks system resources, launches whitelisted apps or URLs, and levels up with unique personality traits as you work together.

> **Current Version**: `v0.4.3` (see [CHANGELOG.md](CHANGELOG.md); 130 automated tests, `ruff` + `mypy` + `pytest-cov` CI gates)

---

## Table of Contents

- [Key Features](#key-features)
- [Desktop Controls & Shortcuts](#desktop-controls--shortcuts)
- [Nurturing & Progression System](#nurturing--progression-system)
- [Requirements & Quick Start](#requirements--quick-start)
- [Multi-Model Configuration (`config.yaml`)](#multi-model-configuration-configyaml)
- [Architecture & Security Boundaries](#architecture--security-boundaries)
- [Project Structure](#project-structure)
- [Testing & Verification](#testing--verification)
- [Documentation & Roadmap](#documentation--roadmap)
- [License](#license)

---

## Key Features

### 1. Cozy Desktop Pet & Multi-Layered Feedback
- **Frameless, Transparent, Always-on-Top Window**: Powered by PySide6 (Qt6) + `qasync` with pixel-accurate alpha hit-testing (transparent areas never block underlying apps), multi-monitor boundary clamping, and Windows system tray integration.
- **Dual Switchable Pet Skins — 10 States, 33 Frames Each** (`128×128` RGBA PNGs):
  - **Storybook Watercolor (`assets/sprites/`)** & **3D Flocked Figurine (`assets/sprites_flocked/`)** — switch live with one click in `StatusPanel` (`🎨 Storybook` ↔ `🧸 3D Flocked`) or `SettingsDialog` (persisted in SQLite).
  - States: `idle`, `walk`, `happy`, `thinking`, `working`, `studying` (round glasses reading at a desk during Pomodoros), `sleeping`, `tired`, `alert`, and `eating` (munching cookies/biscuits).
- **Drag-and-Drop File Q&A & Screen-Region Multimodal Screenshot Q&A**:
  - **Drag & Drop Files** (`.md`, `.txt`, `.py`, `.json`, `.pdf`, `.png`/`.jpg`/`.webp`) directly onto Marshmallow for safe read-only summarization, code explanation, or image analysis (never executes dropped files).
  - **Screenshot Q&A (`Ctrl+Shift+S`, context menu, or Chat Bubble `Snip Q&A`)**: Privacy-first user-triggered region snipping (`Esc` to cancel) sent via PydanticAI `BinaryContent` to vision-capable models (with graceful guidance on text-only models).
- **Milestones, Badges & Daily Companion Streak**:
  - 5 bilingual level milestone titles (`Fluffy Cloud Pup` → `Legendary Marshmallow Master`), unlockable personality badges (`Coder`, `Scholar`, `Organizer`, `Bestie`, `Veteran`), and a daily summary bar tracking today's focus minutes, completed Pomodoros, interactions, and consecutive active streak days.
- **In-Canvas Micro-Animations & Click-Through Particles**: Structured AI `action` hints and feeding interactions drive `nod`, `bounce`, `cheer`, `yawn`, `sweat`, and `eat` micro-animations paired with a click-through `ParticleOverlay` (hearts, sparkles, golden cookie crumbs, sweat drops, and `Zzz`) without jittering the chat bubble.
- **6 Lightweight CC0 Sound Effects** (`assets/sounds/manifest.json`, ~353 KB total):
  - `pet`, `feed`, `pomodoro_start`, `pomodoro_done`, `reminder`, and `level_up`.
  - 4-layer audio gate: global enable toggle, user mute, Do-Not-Disturb (DND), and quiet hours (`quiet_hours`). Mute, volume, and manual DND states persist in SQLite across restarts.

### 2. Multi-Model AI Brain & 8 Safe Local Assistant Tools
- **Provider-Agnostic Agent Architecture**: Built on `pydantic-ai` with typed structured output (`PetReply`) driving dialogue, emotion, micro-action, and trait growth. Switch freely between **DeepSeek, Google Gemini, OpenAI, Alibaba Qwen, local Ollama, or any OpenAI-compatible endpoint** via the Settings window or `config.yaml`.
- **Short-Term Context & Long-Term Memory**: Automatically stores rolling conversation history and user preference memories in SQLite, injected into Marshmallow's dynamic persona prompt—and fully searchable/editable in the Status Panel.
- **8 Built-In Safe Local Tools (`ToolRegistry`)**:
  1. `get_clipboard`: Reads clipboard text strictly on explicit user trigger/request (with length truncation).
  2. `set_clipboard`: Writes translated or processed text back to the clipboard.
  3. `append_note`: Appends timestamped Markdown notes into `data/quick_notes.md`.
  4. `read_note`: Read-only viewer for recent notes (sharing strict sandbox path validation).
  5. `manage_todos`: Adds, lists, completes, or deletes todos and reminders.
  6. `set_timer`: Starts customizable Pomodoro focus timers or countdown reminders.
  7. `get_system_stats`: Queries CPU, memory, and disk utilization via `psutil`.
  8. `launch_app`: Strict whitelist launcher that opens only pre-configured aliases pointing to `http(s)://` URLs or existing local paths.
- **Offline & Error Graceful Degradation**: Missing API keys, offline state, or HTTP 401/403/404/429 errors never crash the app—clear diagnostics are displayed, and the **System Status** quick action falls back to direct local offline execution.

### 3. Companion Panel, Graphical Settings & Windows Productivity Integration
- **4-Tab Companion Status Panel** (pastel sky-blue & warm cream Marshmallow theme + top mute/volume bar + one-click **Chinese / English (`🌐 EN` / `🌐 中文`)** language switcher persisted in SQLite):
  - **Status & Todos**: Level, XP bar, Energy / Mood / Affinity, personality traits (`Coder` / `Scholar` / `Organizer`), live `MM:SS` Pomodoro countdown banner, `15 / 25 / 45` min presets + custom duration spinbox, and todo checklist with collapsible `🔔` reminder scheduling & delete support.
  - **Quick Notes**: Async read-only viewer for `data/quick_notes.md` with one-click refresh.
  - **Long-Term Memories**: Search, add, edit category/importance, and delete stored personal preferences.
  - **Wardrobe & Quests**: Toggle 5 unlockable skin-matched layered accessories (`✨` Stardust Halo, `☁️` Fluffy Cloud Cushion, `🍀` Clover Clip, `👑` Mini Crown, `🎵` Floating Music Notes) persisted in SQLite, and track 3 zero-stress Daily Companion Quests with a once-per-day `+30 XP` & full-mood completion bonus.
- **Graphical Settings Window (`SettingsDialog`)**: Accessible from the system tray—update pet name/quiet hours, switch AI providers/models, manage the app whitelist, customize hotkeys, and adjust audio without hand-editing YAML. Only displays a read-only environment-variable detection badge for API keys (never echoes or writes secret values).
- **Windows Fullscreen Auto-DND & Global Hotkeys**:
  - Automatically detects fullscreen games, videos, or presentations via Win32 APIs (`SHQueryUserNotificationState` + foreground monitor bounds) to enter DND and optionally hide the pet window, restoring cleanly on exit without overriding manual DND.
  - Global Windows hotkeys powered by Win32 `RegisterHotKey` + Qt native event filter (zero extra dependencies): **`Ctrl+Shift+Space`** opens the chat bubble and **`Ctrl+Shift+T`** opens the status & todo panel from any app.
- **Non-Intrusive Proactive Care & Storage Resilience**:
  - Gentle alerts after sustained high CPU/RAM spikes (15-min cooldown) and optional 60-minute stretch/hydration reminders—always honoring DND, fullscreen auto-DND, and quiet hours.
  - Idempotent SQLite `PRAGMA user_version` schema migrations, cross-restart persisted petting/feeding cooldowns, and UTF-8 rotating logs at `data/ai_pet.log`.

---

## Desktop Controls & Shortcuts

### Mouse Gestures
| Action | Effect |
| :--- | :--- |
| **Left-click Marshmallow** | Open / toggle the floating chat bubble |
| **Double-click Marshmallow** | Open the Companion Status Panel |
| **Left-click & drag** | Move Marshmallow anywhere on screen (clamped to visible monitor bounds) |
| **Rub cursor back and forth over pet** | Pet Marshmallow (triggers happy animation, particles, soft chime, and stats) |
| **Drag & drop a local file onto pet** | Safe read-only file Q&A (summarizes `.md`/`.txt`/`.pdf`, explains code, or analyzes images) |
| **Right-click Marshmallow** | Open / toggle the Floating Orbit Bubble Radial Menu (`Esc` or empty-center click closes) |

### Global Windows Hotkeys (Configurable)
| Shortcut | Action |
| :--- | :--- |
| **`Ctrl+Shift+Space`** | Wake up the floating AI chat bubble from any window |
| **`Ctrl+Shift+T`** | Open the Companion Status & Todo Panel |
| **`Ctrl+Shift+S`** | Trigger screen-region Screenshot Q&A overlay (`Esc` to cancel) |

### Right-Click Floating Orbit Bubble Menu (Customizable 3–8 Slots)
- **Default 8-Slot Ring**: 6 direct bubbles (`Chat`, `Snip Q&A`, `Todos` opening the floating Quick Todo & Reminder dialog with collapsible `🔔` time picker, `Pomodoro`, `Feed`, `Status`) + 2 outer-arc submenu groups (`Clipboard ▸` → Translate / Summarize; `More ▸` → dynamic `Nap / Wake`, System Status, Switch Skin, DND, Preferences, Quit).
- **Corner-Safe & Customizable**: Automatically shifts inside screen bounds when near corners or the taskbar, and lets you pick & reorder 3–8 pinned bubbles in **Preferences → Radial Menu** (`config.yaml`: `pet.radial_menu_actions`).

### Chat Bubble Quick Actions
- **4 Quick Buttons**: `Translate Clipboard`, `Summarize Clipboard`, `System Status`, and `Snip Q&A`
- **Reminder / Pomodoro Action Bar**: Click **`Complete`** or **`Snooze`** directly on due alerts (snoozed Pomodoros convert to standard reminders so focus XP is never double-awarded)

### System Tray (`MarshmallowTray`)
Right-click the tray icon anytime to Show/Hide Marshmallow, Open Chat, Open Status Panel, Toggle Mute, Toggle DND, Open Settings, Reset Position, or Quit Safely.

---

## Nurturing & Progression System

| Interaction | Energy | Mood | Affinity | XP | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Pet Marshmallow** | `0` | `+8` | `+2` | `+5` | 3-min cooldown (persisted across restarts; animations still play during cooldown) |
| **Feed Cookie** | `+25` | `+10` | `+3` | `+5` | 30-min cooldown; plays `eating` cookie animation, crumb particles & crunch SFX |
| **Standard AI Chat** | `-2` | `+2` | `+2` | `+8` | Awarded on each completed AI conversation turn |
| **Local Assistant Tool Use** | `-4` | `+3` | `+3` | `+15` | Builds personality traits (`coder` / `scholar` / `organizer`) by tool category |
| **Complete Pomodoro (≥ 25 min)** | `+10` | `+15` | `+8` | `+40` | `organizer +2` (shorter Pomodoros scale proportionally, min `+10 XP`, `organizer +1`) |

- **Level-Up Curve**: XP required for the next level is $\lfloor 100 \times \text{level}^{1.3} \rfloor$, triggering a celebration banner, chime, and particle burst.
- **Natural & Offline Decay**: Every 30 minutes, Energy `-2` (floor `20`) and Mood `-1` (floor `30`)—gentle floor protection ensures your companion is never harshly penalized for time away.

---

## Requirements & Quick Start

### 1. System Requirements
- **OS**: Windows 10 / 11 (64-bit)
- **Python**: `3.11+` (`3.12` recommended)

### 2. Clone, Create Virtual Environment & Install
```powershell
git clone https://github.com/rayforailearn-hash/marshmallow-ai-pet.git
cd marshmallow-ai-pet

# Create virtual environment
python -m venv .venv

# Upgrade pip and install package + test dependencies in editable mode
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

### 3. Configure Your API Key (`.env`)
Copy the template file and fill in the key for your chosen LLM provider (**never commit `.env` to version control**):

```powershell
Copy-Item .env.example .env
```

Edit `.env` to match `llm.api_key_env` in `config.yaml` (DeepSeek by default):
```env
DEEPSEEK_API_KEY=your_api_key_here
# Or for Gemini / OpenAI / Alibaba Qwen:
# GEMINI_API_KEY=
# OPENAI_API_KEY=
# DASHSCOPE_API_KEY=
```

### 4. Launch the Application
```powershell
# Option 1: Installed CLI entry point
.\.venv\Scripts\ai-pet.exe

# Option 2: Python module invocation
.\.venv\Scripts\python.exe -m ai_pet.main
```

#### CLI Flags
```powershell
# Use a custom config or SQLite database path
.\.venv\Scripts\python.exe -m ai_pet.main --config config.yaml --db data/pet.db

# Headless smoke test (uses :memory: DB and exits cleanly after startup)
.\.venv\Scripts\python.exe -m ai_pet.main --smoke-test
```

---

## Multi-Model Configuration (`config.yaml`)

Configuration lives in [config.yaml](config.yaml) and can also be edited live via the graphical **Settings** window in the system tray.

### Supported LLM Providers

| Provider | `llm.provider` | Example `llm.model` | `llm.api_key_env` | `llm.base_url` |
| :--- | :--- | :--- | :--- | :--- |
| **DeepSeek (Default)** | `deepseek` | `deepseek-chat` | `DEEPSEEK_API_KEY` | `null` |
| **Google Gemini** | `gemini` | `gemini-3.5-flash-lite` | `GEMINI_API_KEY` | `null` |
| **OpenAI** | `openai` | `gpt-4o-mini` | `OPENAI_API_KEY` | `null` |
| **Alibaba Qwen** | `alibaba` | `qwen-max` | `DASHSCOPE_API_KEY` | `null` |
| **Local Ollama** | `ollama` | `qwen2.5` | `""` (no key needed) | `http://localhost:11434/v1` |
| **Custom OpenAI-Compatible** | `openai_compatible` | Endpoint model ID | Custom env var name | Your API Base URL |

### Example Settings Snippet
```yaml
pet:
  name: "棉花糖"
  species: "pomeranian"          # pomeranian | shiba_inu
  scale: 1.0
  always_on_top: true
  enable_roaming: true
  quiet_hours: ["00:30", "07:30"]

assistant:
  notes_file: "data/quick_notes.md"
  max_clipboard_chars: 4000
  app_whitelist: {}              # e.g. {"docs": "https://docs.python.org/3/"}
  default_pomodoro_minutes: 25
  pomodoro_presets: [15, 25, 45]
  fullscreen_auto_dnd: true
  fullscreen_hide_pet: true
  hotkeys_enabled: true
  hotkey_chat: "Ctrl+Shift+Space"
  hotkey_todo: "Ctrl+Shift+T"

sound:
  enabled: true
  muted: false
  volume: 0.7
  respect_quiet_hours: true
  quiet_hours_mode: "mute_all"   # mute_all | alerts_only
```

---

## Architecture & Security Boundaries

### Event-Driven Decoupled Architecture
The PySide6 UI and headless backend communicate strictly through an async `EventBus`:

```mermaid
flowchart LR
    UI["UI Layer (PySide6)<br/>PetWindow / ChatBubble / StatusPanel / SettingsDialog / Tray / SoundManager / Hotkeys"]
    BUS["EventBus (asyncio + qasync)"]
    CORE["Core Layer (Pure Headless)<br/>BehaviorFSM / NurturingEngine / Scheduler / NoteService"]
    AI["AI & Tools Layer (PydanticAI)<br/>AgentOrchestrator / MemoryManager / 8 Local Tools"]
    DB["Storage Layer<br/>SQLite WAL (data/pet.db) + data/quick_notes.md"]

    UI <--> BUS
    BUS <--> CORE
    BUS <--> AI
    CORE --> DB
    AI --> DB
```

- **Strict Layer Isolation (verified by AST tests)**:
  - `src/ai_pet/ui/` never imports `pydantic_ai` or `sqlite3`, and never performs blocking I/O or `time.sleep` on the Qt main thread.
  - `src/ai_pet/core/` and `src/ai_pet/storage/` never import `PySide6` or `qasync`, keeping core logic 100% headless-testable.

### Privacy & Security Red Lines
1. **Zero Hardcoded Secrets**: API keys are loaded strictly from `.env` environment variables; `.gitignore` excludes `.env` and `data/`.
2. **No Arbitrary Shell Execution**: No `subprocess`/`eval`/shell tool is exposed to the LLM; `launch_app` accepts only pre-configured whitelist aliases.
3. **Sandboxed Note Path Validation**: `resolve_note_path()` guards against path traversal (`..`) and symlinks/junctions so note reads/writes never escape `data/`.
4. **On-Demand Clipboard Access**: Clipboard content is read only when explicitly triggered by the user—never polled in the background.

---

## Project Structure

```text
marshmallow-ai-pet/
├── README.md                  # English overview (default)
├── README.zh-TW.md            # Traditional Chinese overview (繁體中文)
├── CHANGELOG.md               # Version release notes
├── LICENSE                    # MIT License
├── config.yaml                # Main app, LLM, Pomodoro, hotkey & sound config
├── pyproject.toml             # Package metadata, dependencies & CLI entry point
├── .env.example               # API key environment variable template
├── .github/workflows/ci.yml   # GitHub Actions CI workflow
├── src/ai_pet/
│   ├── main.py                # Entry point, DI wiring, rotating logs & qasync lifecycle
│   ├── config.py              # Pydantic config loader, validator & atomic saver
│   ├── core/                  # EventBus, BehaviorFSM, NurturingEngine, Scheduler, NoteService
│   ├── storage/               # SQLite WAL connection, schema migrations & 6 repositories
│   ├── ai/                    # Multi-model factory, PetReply schema, persona prompt, MemoryManager, Orchestrator
│   ├── tools/                 # 8 safe local tools (including LaunchAppTool) & ToolRegistry
│   └── ui/                    # PetWindow, ParticleOverlay, ChatBubble, StatusPanel, SettingsDialog, SoundManager, FullscreenMonitor, HotkeyManager, Tray
├── assets/
│   ├── sprites/               # 9-state, 29-frame transparent Pomeranian PNGs + manifest.json
│   ├── sounds/                # 6 CC0 procedural WAV effects + manifest.json
│   └── concepts/              # Marshmallow concept artwork
├── data/                      # Local runtime files (pet.db, quick_notes.md, ai_pet.log — gitignored)
├── tests/                     # 94 pytest unit & integration tests (fully mocked, zero API cost)
└── docs/                      # Requirements, SDD & cross-module interface contracts
```

---

## Testing & Verification

All tests run offline using PydanticAI `TestModel` / `FunctionModel` mocks and Qt `offscreen` mode (**zero live API cost**), including AST layer-isolation checks and secret-hygiene scans. See [QA_CHECKLIST.md](docs/QA_CHECKLIST.md) for the complete automated commands and Windows manual UAT checklist.

```powershell
# Run full test suite (116 tests)
$env:QT_QPA_PLATFORM='offscreen'
.\.venv\Scripts\python.exe -m pytest -v

# Run application startup smoke test
$env:QT_QPA_PLATFORM='offscreen'
.\.venv\Scripts\python.exe -m ai_pet.main --smoke-test
```

---

## Documentation & Roadmap

- **Specifications, Contracts & QA** (Traditional Chinese):
  - [FUNCTIONAL_REQUIREMENTS.md](docs/FUNCTIONAL_REQUIREMENTS.md)
  - [SDD.md](docs/SDD.md)
  - [V015_CONTRACTS.md](docs/V015_CONTRACTS.md)
  - [V02_CONTRACTS.md](docs/V02_CONTRACTS.md)
  - [V03_CONTRACTS.md](docs/V03_CONTRACTS.md)
  - [QA_CHECKLIST.md](docs/QA_CHECKLIST.md) (Automated + Windows Manual UAT Checklist)
- **Release History**: [CHANGELOG.md](CHANGELOG.md)

### Upcoming Ideas (`v0.4+ / v1.0`)
- Standalone Windows installer / portable `.exe` packaging
- Voice interaction (push-to-talk ASR + cute TTS)
- MCP Client external tool ecosystem (Calendar, Email, Notion)

---

## License

This project is licensed under the [MIT License](LICENSE). Procedurally synthesized sound assets under `assets/sounds/` are released under CC0-1.0.
