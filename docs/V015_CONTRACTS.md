# v0.1.5 Cross-Module Contracts (#1, #5, #6 + Eating Cookie Animation)

> **Status**: LOCKED (Decisions D1–D6 Confirmed by Product Owner)  
> **Reference Discussion**: `meeting_record/2026-12-05_features_1_5_6_discussion.md`

---

## 1. Locked Decisions (D1–D6)
- **D1**: Expand `PetWindow` right-click menu (`summarize_clipboard`, `system_stats` -> 12 keys total) and `ShibaTray` (`toggle_mute` -> 7 keys total); update `tests/test_ui_headless.py`.
- **D2**: Rename "餵骨頭" -> "餵小餅乾", send `FeedPetPayload(snack="cookie")` (keeping `"bone"` in `_SNACK_LABELS` for legacy DB compatibility), AND add a dedicated **`PetState.EATING`** + `assets/sprites/eating/` 4-frame feeding & munching biscuit animation with floating golden biscuit crumbs & mini hearts!
- **D3**: Update `ChatBubble` & `StatusPanel` theme palette to **Marshmallow Pomeranian pastel blue (`#89C4E8` / `#5FA8D3`) + warm cream (`#FFFDF9`) + soft cocoa (`#5A4638`)**.
- **D4**: `quiet_hours_mode="mute_all"` (full silence during `quiet_hours`).
- **D5**: Persist runtime mute/volume/DND preferences in SQLite `app_settings` table via `SettingsRepository`, with `config.yaml` (`SoundSettings`) providing startup defaults.
- **D6**: Expose `action="delete"` in `ManageTodosTool` (requiring `todo_id`) and add read-only `ReadNoteTool` sharing `resolve_note_path()` (strict `allowed_dir` + symlink protection).

---

## 2. `EventBus` Extensions (`src/ai_pet/core/event_bus.py`)
Keep ALL Phase 1–3 events & payload fields intact; extend with defaults only:
- **Extend `AlertPayload`**:
  ```python
  @dataclass(frozen=True, slots=True)
  class AlertPayload:
      title: str
      message: str
      source: str = "system"
      duration_s: float | None = 8.0
      todo_id: int | None = None
      item_kind: str | None = None
      snoozable: bool = False
  ```
- **Extend `FeedPetPayload`**:
  ```python
  @dataclass(frozen=True, slots=True)
  class FeedPetPayload:
      snack: str = "cookie"
  ```
- **New `EventName` entries**:
  - `DELETE_TODO = "delete_todo"` (reuses `TodoActionPayload`)
  - `SNOOZE_TODO = "snooze_todo"` (`SnoozeTodoPayload(todo_id: int, minutes: int = 5, title: str = "")`)
  - `REQUEST_NOTES = "request_notes"` (`RequestNotesPayload(filename: str | None = None)`)
  - `NOTES_LOADED = "notes_loaded"` (`NotesLoadedPayload(files: tuple[str, ...], active_file: str, content: str, truncated: bool = False, error: str | None = None)`)
  - `TOGGLE_MUTE = "toggle_mute"` (reuses `TogglePayload`)
  - `MUTE_CHANGED = "mute_changed"` (`MuteChangedPayload(muted: bool)`)
  - `SET_VOLUME = "set_volume"` (`VolumePayload(volume: float)`)
  - `VOLUME_CHANGED = "volume_changed"` (`VolumePayload(volume: float)`)

---

## 3. Core & Storage Contracts (`src/ai_pet/core/*`, `src/ai_pet/storage/*`)
- **`core/fsm.py`**:
  - Add `PetState.EATING = "eating"` (priority `40`, same tier as `HAPPY`/`SPEAKING`; allow `EATING <-> HAPPY`, `EATING <-> SPEAKING`).
  - `_on_feed_pet`: transition to `PetState.EATING` (`reason="feed_pet"`, `duration_s=3.5`).
  - Export pure helper `is_time_in_quiet_hours(quiet_hours: Sequence[str], now: datetime | None = None) -> bool` for reuse by `SoundManager` without importing FSM instances.
- **`storage/database.py` & `storage/repositories.py`**:
  - Update `pet_profile` DDL default to `'棉花糖'` / `'pomeranian'`.
  - Add 6th table `app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)`.
  - Add `SettingsRepository(db)` (`get(key, default=None)`, `set(key, value)`, `get_bool(key, default)`, `get_float(key, default)`).
  - Add `TodoRepository.reschedule(todo_id: int, due_at: datetime, *, kind: str | None = None) -> TodoReminderRecord | None` (sets `status='pending'`, updates `due_at` and optionally `kind`).
- **`core/scheduler.py`**:
  - Fix line 183 hardcoded `"柴柴"` -> dynamic `pet_name`.
  - In `check_due_reminders()`: keep `mark_done(item.id)` first, include `todo_id=record.id`, `item_kind=record.kind`, `snoozable=(record.kind == "reminder")`, `duration_s=30.0` in `AlertPayload`.
  - Handle `DELETE_TODO` (`todo_repo.delete` + `emit_todos()`) and `SNOOZE_TODO` (`todo_repo.reschedule(todo_id, now + timedelta(minutes=minutes), kind="reminder")` -> guarantees Pomodoro is NEVER double-rewarded `+40 XP`, emits `TODOS_UPDATED`, `ALERT_DISMISSED`, and friendly confirmation `SHOW_REPLY`).
- **`core/nurturing.py`**:
  - Update default `pet_name="棉花糖"`, `species="pomeranian"`, `_SNACK_LABELS` (`"cookie": "香酥小餅乾"`, `"biscuit": "小餅乾"`, `"bone": "小骨頭餅乾"`, etc.), soften `"汪"` replies to fluffy Marshmallow Pomeranian tone, emit `action="eat"` on `feed()` success (`action="none"` on cooldown).
  - Sync `name` when config name changes cleanly? Keep existing `species` sync intact.
- **`core/note_service.py`**:
  - Pure headless async service (NO `PySide6`) sharing strict path safety (`resolve_note_path`: blocks `\x00`, absolute paths, symlinks, and traversal outside `allowed_dir`).
  - Subscribes to `REQUEST_NOTES`, reads up to 64 KB / latest 300 lines via `asyncio.to_thread()`, publishes `NOTES_LOADED`.

---

## 4. AI & Tools Contracts (`src/ai_pet/ai/*`, `src/ai_pet/tools/*`)
- **`tools/note_tool.py`**:
  - Export shared `resolve_note_path(allowed_dir, default_file, filename)` with symlink check (`is_symlink()` on path and parents inside `allowed_dir`) + `is_relative_to(allowed_dir)`.
  - Add `ReadNoteTool` (`name="read_note"`, `READ_ONLY`, `scholar`, supports `action="list"` or `"read"`, `filename`, `max_chars=3000`).
- **`tools/todo_timer_tool.py`**:
  - Extend `ManageTodosTool` with `action="delete"` (requires `todo_id`, calls `todo_repo.delete(parsed_id)`, publishes `TODOS_UPDATED`).
- **`ai/schemas.py`**:
  - Add `"eat"` to `ActionType` (`Literal["none", "nod", "bounce", "yawn", "cheer", "sweat", "eat"]`); update `PetAgentDeps` default `pet_name="棉花糖"`, `species="pomeranian"`.
- **`ai/prompt.py` & `ai/orchestrator.py`**:
  - Remove lingering `"汪"` defaults in `orchestrator.py` and refine `prompt.py` for Pomeranian.
  - When `quick_action == "system_stats"` and `agent is None` (or LLM fails), execute `tool_registry.execute("get_system_stats")` directly offline and return formatted local hardware summary!

---

## 5. Assets Contracts (`assets/sprites/`, `assets/sounds/`)
- **`assets/sprites/eating/`**: 4 frames (`frame_01.png`..`frame_04.png`), `128x128` RGBA transparent, `[64, 128]` anchor, 12 FPS, `loop: true`, 0 green spill pixels; add `"eating"` to `assets/sprites/manifest.json`.
- **`assets/sounds/`**: 6 clean CC0 synthesized PCM 16-bit 44100 Hz Mono `.wav` files (`pet_soft.wav`, `feed_crunch.wav`, `pomodoro_start.wav`, `pomodoro_done.wav`, `reminder_bell.wav`, `level_up.wav`) + `assets/sounds/manifest.json`.

---

## 6. UI Contracts (`src/ai_pet/ui/*`)
- **`ui/sprite_renderer.py`**: add `"eating": "eating"` to `FSM_TO_SPRITE_STATE`, redraw `_generate_fallback_frames()` as fluffy white Pomeranian with pastel blue bow (including biscuit-holding pose for `"eating"`).
- **`ui/tray.py`**: rename class to `MarshmallowTray` with aliases `ShibaTray = MarshmallowTray`, `Tray = MarshmallowTray`; redraw default tray icon as fluffy white Pomeranian with pastel blue bow; tooltip `f"{config.pet.name} — 桌面 AI 小夥伴"`; add checkable `"toggle_mute"` action (7 actions total in `actions_map`) synced with `MUTE_CHANGED`.
- **`ui/particle_overlay.py` & `ui/pet_window.py`**:
  - Add click-through `ParticleOverlay(QWidget)` (`FramelessWindowHint | Tool | WindowStaysOnTopHint | WindowTransparentForInput`, `WA_TransparentForMouseEvents`, 192×192 following `PetWindow.position_changed`).
  - `PetWindow` subscribes to `SHOW_REPLY` & `FEED_PET`: runs safe in-canvas `QPainter` micro-animations (`nod`, `bounce`, `cheer`, `yawn`, `sweat`, `eat`) without calling `move()`, syncs `_update_window_mask()`, and spawns vector particles (`bounce` hearts, `cheer` stars, `yawn` Zzz, `sweat` drop, `eat` golden biscuit crumbs + pink hearts!) on a single on-demand 30 FPS `QTimer` (stopped & hidden when idle).
  - Add `"summarize_clipboard"` and `"system_stats"` to `PetWindow.create_context_menu()` (12 keys total), Chinese friendly menu labels, `feed_pet` sends `FeedPetPayload(snack="cookie")`.
- **`ui/chat_bubble.py`**:
  - Update palette to Marshmallow pastel blue (`#89C4E8` / `#5FA8D3`) + warm cream (`#FFFDF9`) + soft cocoa (`#5A4638`); greeting without `"汪！"`.
  - Expand `quick_row` with 3 buttons:「翻譯剪貼簿」「摘要剪貼簿」「系統狀態」.
  - Add `alert_action_row` (hidden outside alert mode):「完成 ✓」(`COMPLETE_TODO` + `ALERT_DISMISSED`) and when `snoozable=True`,「延後 5 分鐘」(`SNOOZE_TODO(todo_id, 5)` + `ALERT_DISMISSED`). Emit `ALERT_DISMISSED` on alert auto-hide timeout too!
- **`ui/status_panel.py`**:
  - Update palette to Marshmallow pastel blue + warm cream; rename feed button to「餵小餅乾」(`snack="cookie"`).
  - Add compact audio bar (mute toggle button + volume slider synced via `TOGGLE_MUTE` / `MUTE_CHANGED` / `SET_VOLUME` / `VOLUME_CHANGED`).
  - Add `QTabWidget` with 2 tabs:「狀態與待辦」(preserving all existing inspection properties `xp_bar`, `todo_list`, `pomodoro_button`, etc., plus custom Pomodoro `QSpinBox` + presets `[15, 25, 45]` + 「刪除選取」button + `Delete` key shortcut; fix `_sync_pomodoro_from_todos()` clearing when `next_due is None`) and「快速筆記」(file selector + read-only `QPlainTextEdit` + Refresh button using `REQUEST_NOTES` / `NOTES_LOADED`).
- **`ui/sound_manager.py`**:
  - `SoundManager(event_bus, config, sounds_dir="assets/sounds", *, backend=None)` using `PySide6.QtMultimedia.QSoundEffect` (injectable backend for deterministic headless tests).
  - Subscribes to `POMODORO_STARTED`, `POMODORO_COMPLETED`, `ALERT` (ignores `source=="pomodoro"` for deduplication!), `PET_PETTED` (1.5s cooldown), `FEED_PET`, `LEVEL_UP`, `DND_CHANGED`, `MUTE_CHANGED`, `VOLUME_CHANGED`.
  - 4-layer gate: `enabled and not muted and not dnd_enabled and volume > 0 and not quiet_hours_blocked`. Graceful no-op if files missing or no audio device.
