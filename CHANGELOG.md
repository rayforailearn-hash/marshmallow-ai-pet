# Changelog

All notable changes to **Marshmallow Desktop AI Pet (`marshmallow-ai-pet`)** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.3] - 2026-12-06

### Added
- **Option D Hybrid Accessory & Companion Wardrobe**: Upgraded the 5-item wardrobe (`assets/accessories/{storybook,flocked_3d}/` + `ui/accessory_overlay.py`) to skin-matched transparent PNG art and layered Z-order rendering (`behind` → `sprite + head` → `companion`) on an expanded `176×176` single-surface transparent `PetWindow` canvas (`sprite_screen_rect()` keeps bubbles, radial menu, and particles anchored to the inner `128×128` pet):
  - **Warm Stardust Halo (`✨`)** & **Fluffy Cloud Cushion (`☁️`)** rendered behind Marshmallow (cushion auto-hides during `walk` so Marshmallow trots naturally without sliding).
  - **Mini Crown (`👑`)** & **Clover Clip (`🍀`)** skin-matched PNGs locked to pixel-measured per-frame head offsets across all 10 states (`SpriteRenderer.frame_index`), with crown gracefully hidden during `sleeping`.
  - **Floating Music Notes (`🎵`)** hovering cleanly beside Marshmallow without overlapping `Zzz`/`!`/`?` indicators.
  - **Seamless Legacy Save Migration**: `NurturingEngine.parse_accessories_json` automatically migrates v0.4.0–v0.4.2 saved IDs (`glasses → stardust_halo`, `headphones → music_notes`, `scarf → cloud_cushion`).

### Fixed
- **Radial Menu Auto-Closes Chat Bubble & Prevents Click-Through**: Added `EventBus.publish_sync` + `RADIAL_MENU_CLOSED` so right-clicking synchronously hides `ChatBubble`/`TodoBubble` before `RadialMenu` activates, suppresses background replies and petting while the wheel is open, and prevents left-clicking Marshmallow to dismiss the wheel from accidentally reopening `ChatBubble`.
- **Strict Pomodoro Focus Mode**: During an active Pomodoro session, hovering/petting, feeding, radial `feed_pet`, `StatusPanel` pet/feed buttons, pet/feed/reminder sounds, system-health alerts, and sit reminders are locked/muted; due todos/reminders are deferred in SQLite and fire immediately once the Pomodoro finishes (or is manually completed/deleted).
- **3D Flocked Skin Intermittent Disappearance on Windows**: Skipped high-frequency `QWidget.setMask()` (`SetWindowRgn`) calls on Windows `WA_TranslucentBackground` layered windows (preventing DWM surface drops on soft-alpha `flocked_3d` frames) and tightened `FullscreenMonitor` (`detect_windows_fullscreen`) to ignore Windows 11 `QUNS_BUSY` and standard maximized framed windows.

## [0.4.2] - 2026-12-06

### Fixed
- **Fail-Closed Note Symlink Check**: `core/note_service.py:_is_link` now treats `OSError` as a link (fail-closed) instead of silently allowing access; `tools/note_tool.py` reuses the single hardened path resolver.
- **AI Todo Completion Advances Daily Quests**: `ManageTodosTool(action="complete")` now calls `NurturingEngine.record_todo_completed` only on a genuine `pending → done` transition, so AI-completed todos count toward the `focus` quest without double-firing.
- **Bilingual Offline Fallback**: Offline / timeout / usage-limit replies and the offline system-stats report now follow `pet.language` (`en` / `zh_TW`).

### Changed
- **Shared UI Building Blocks**: Added `ui/todo_reminder_widget.py` (`TodoReminderWidget`) shared by `TodoBubble` and `StatusPanel`, and split StatusPanel tabs into `ui/panels/` (`NotesTabWidget`, `MemoriesTabWidget`, `WardrobeQuestsTabWidget`). `status_panel.py` shrank from 2,604 to ~1,520 lines with all public properties and methods preserved.
- **Deduplicated Helpers**: Centralized `normalize_language` / `extract_language_payload` (`core/event_bus.py`), `translate_text`, `select_target_screen`, quick-action prompts, and base QSS (`ui/style_helpers.py`); reused `is_time_in_quiet_hours` in prompts, `elapsed_seconds` / `to_todo_view` across core and tools, and a provider lookup table in `model_factory.py`.
- **Performance**: `get_today_event_counts` now uses an SQL lower bound, and streak days are computed once per interaction (activity-log queries reduced 3× → 1×).
- **Orchestrator**: Unified text, multimodal, and file-drop flows into a single `_execute_agent_turn` helper.

### Removed
- Dead code: `MemoryManager.clear_history`, `ToolRegistry.unregister`, `_DUE_REMINDER_KINDS`, unused UI prompt/label constants.

## [0.4.1] - 2026-12-06

### Fixed
- **Per-Skin, Per-State Accessory Alignment & Natural Blending**: Re-calibrated `src/ai_pet/ui/accessory_overlay.py` using pixel-measured eye, ear, crown, and neck landmarks across all 10 animation states for both **Storybook** and **3D Flocked** skins. Added 3/4-perspective foreshortening, head-tilt tracking (including tilted `thinking`, front-facing `alert`, and curled `sleeping`), soft fur contact shadows, refined slim eyewear rims that keep eyes clear, and automatic suppression of vector glasses on states with built-in glasses (`studying`, `storybook/working`).
- **Natural Alternating-Stride Walking Animation**: Replaced the static bobbing walk frames for both **Storybook** (`assets/sprites/walk/`) and **3D Flocked** (`assets/sprites_flocked/walk/`) skins with genuine 4-frame alternating-paw trotting cycles played smoothly on twos (`12 FPS`, 6 pose changes/sec) with head-level stabilization and zero green fringe.

## [0.4.0] - 2026-12-06

### Added
- **Dual-Skin Vector Accessory Wardrobe (`N1`)**: Activated SQLite `pet_profile.active_accessories_json` with 5 unlockable crisp `QPainter` vector accessories (`src/ai_pet/ui/accessory_overlay.py`) — Round Glasses (`👓`), Cream Headphones (`🎧`), Clover Clip (`🍀`), Cozy Scarf (`🧣`), and Mini Crown (`👑`) — aligned for both **Storybook** and **3D Flocked** skins, synchronized with horizontal flipping, sleeping posture, micro-animations, and window alpha hit-masks, with slot-exclusivity (`head` slot swaps `clover` ↔ `crown`) and SQLite persistence across restarts.
- **Daily Companion Quests & Completion Bonus (`N2`)**: Added 3 zero-stress daily quests tracked live from `activity_logs` (pet/feed once, complete 1 Pomodoro or todo, chat/ask once) plus a once-per-day completion reward (`+30 XP`, full mood refill to `100`, `+5 affinity`, and celebratory cheer animation/particles) persisted by date in `app_settings`.
- **4th Status Panel Tab (`Wardrobe & Quests`)**: Added a dedicated bilingual (`zh_TW` / `en`) **Wardrobe & Quests** tab in `StatusPanel` with 2-column accessory equip/unlock pills, live daily quest progress badges, and the Daily Bonus claim CTA button.
- **Automated Engineering Quality Gates (`Q1`, `Q2`, `Q3`)**: Configured `ruff` (`E`, `F`, `W`, `B`, `I`, `UP`), `mypy` static type checking on `config.py`, `core/`, and `storage/`, and `pytest-cov` (`--cov-fail-under=75`, currently ~79.4% across **123 passing tests**) in `pyproject.toml` and `.github/workflows/ci.yml`.

## [0.3.2] - 2026-12-06

### Added
- **Floating Quick Todo & Reminder Dialog (`TodoBubble`)**: Added `src/ai_pet/ui/todo_bubble.py` anchored beside Marshmallow with quick todo entry, check-to-complete, delete, pending/all filter, live `zh_TW`/`en` sync, and a collapsible `🔔` reminder time bar (`+10m` / `+30m` / `+1h` presets + calendar `QDateTimeEdit`). Pinned `open_todo_bubble` (`Todos`) into the default 8-slot radial wheel (moving `nap_or_wake` cleanly into `More ▸`).
- **Scheduled Exact-Time Reminders in UI & Scheduler**: Extended `CreateTodoPayload` with optional ISO `due_at`, upgraded `Scheduler` to automatically schedule timed reminders that fire alerts with chime + 5-min snooze, and added the same collapsible `🔔` reminder time bar to `StatusPanel`.
- **Test Coverage**: Expanded automated test suite to **116 passing tests** including `tests/test_todo_bubble.py` and UI control regression tests.

### Fixed
- **Windows 11 SpinBox / ComboBox / DateTimeEdit Buttons**: Added crisp antialiased vector arrow icons (`assets/icons/arrow_up.png`, `arrow_down.png`, `chevron_down.png`) and shared `style_helpers.py` QSS so Qt6 rounded form controls never render blank double-boxes on Windows 11.
- **Wider Radial Wheel Clearance & Auto-Hide Mutual Exclusion**: Expanded `RadialMenu` orbit radius (`92px → 112px`, outer submenu `152px → 174px`) for breathing room around Marshmallow, and added `EventName.RADIAL_MENU_OPENED` so opening the radial menu, chat bubble, or todo bubble automatically hides the others to prevent overlap.

## [0.3.1] - 2026-12-06

### Added
- **Floating Orbit Bubble Radial Menu (`RadialMenu`)**: Replaced the right-click context list with a cozy frosted-cream floating circular bubble ring (`src/ai_pet/ui/radial_menu.py`) featuring custom crisp vector icons, pastel sky-blue hover glow, click-to-open / click-to-select ergonomics (`Esc` or empty-center click closes), dynamic `Nap / Wake` adaptation, and automatic screen-corner anti-clipping.
- **Outer-Arc Submenus (`Clipboard ▸` & `More ▸`)**: Clicking a submenu group smoothly fans secondary pastel-blue sub-bubbles along an outer arc while keeping the main ring visible and safely clamped inside `availableGeometry()`.
- **Customizable Radial Wheel in Preferences**: Added `pet.radial_menu_actions` in `config.yaml` and a dedicated **Radial Menu** 5th tab in `SettingsDialog` allowing users to pin 3–8 preferred actions, reorder them clockwise (Move Up / Move Down), or reset to the 8-slot default with full `zh_TW` / `en` bilingual sync.
- **Test Coverage**: Expanded automated headless test suite to **111 passing tests** including `tests/test_radial_menu.py`.

## [0.3.0] - 2026-12-05

### Added
- **Dual Pet Skins & One-Click Skin Switcher (`#7`)**: Added a complete 10-state, 33-frame transparent 3D flocked cream Pomeranian sprite pack (`assets/sprites_flocked/manifest.json`) alongside the default storybook watercolor skin (`assets/sprites/`), hot-swappable live via `SpriteRenderer.reload_sprites()`, the Status Panel skin button (`🎨 Storybook` ↔ `🧸 3D Flocked`), or `SettingsDialog`, with SQLite persistence (`pet_skin`).
- **Personality Milestone Titles & Trait Badges (`#7`)**: Added 5 bilingual level milestone titles (`Fluffy Cloud Pup` → `Legendary Marshmallow Master`) and unlockable trait/affinity badges (`Coder`, `Scholar`, `Organizer`, `Bestie`, `Veteran`) rendered live in `StatusPanel`.
- **Daily Companion Summary & Consecutive Streak (`#8`)**: Added `ActivityLogRepository.get_daily_summary()` and `EventName.DAILY_SUMMARY_UPDATED` displaying today's focus minutes, completed Pomodoros, interactions, and consecutive active companion streak days in `StatusPanel` (excluding passive decay ticks).
- **Drag-and-Drop File Q&A (`#4`)**: Enabled drag-and-drop onto `PetWindow` backed by a safe read-only `core/file_reader.py` parser for Markdown, plain text, source code, PDFs, and images (size/character bounded, never executes dropped files), automatically summarizing documents, explaining code, or analyzing images via `AgentOrchestrator`.
- **Screen-Region Multimodal Screenshot Q&A (`#3`)**: Added a privacy-first `ScreenshotOverlay` triggered strictly on explicit user action (`Ctrl+Shift+S` global hotkey, right-click menu, or `ChatBubble` Snip Q&A button; `Esc` / right-click cancels), sending cropped PNG bytes through PydanticAI `BinaryContent` to vision-capable models with graceful bilingual fallback guidance for text-only models.
- **Test Coverage**: Expanded automated headless test suite to **107 passing tests** including `tests/test_v03_features.py`.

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
