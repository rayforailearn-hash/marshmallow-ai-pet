# Phase 2 & Phase 3 Cross-Module Engineering Contracts

> **Status**: LOCKED  
> **Scope**: v0.1 MVP Completion — Phase 2 (Nurturing, SQLite Persistence, Scheduler, Status Panel) + Phase 3 (PydanticAI Multi-Model Brain, Memory, 4 P0 Local Tools, Chat Bubble)  
> **References**: `AGENTS.md`, `docs/SDD.md`, `docs/FUNCTIONAL_REQUIREMENTS.md`, `docs/PHASE1_CONTRACTS.md`

---

## 1. Non-Negotiable Architecture Rules

1. **Backwards compatibility**: All 56 existing Phase 1 tests MUST remain green without breaking existing event signatures or constructor contracts.
2. **Strict headless core & storage**: `src/ai_pet/core/` and `src/ai_pet/storage/` MUST NEVER import `PySide6`.
3. **Strict decoupled UI**: `src/ai_pet/ui/` MUST NEVER import `pydantic_ai` or `sqlite3`. All business/AI communication goes through `EventBus`. ZERO blocking I/O or `time.sleep()`.
4. **Security**:
   - ZERO hardcoded API keys.
   - ZERO arbitrary shell execution tools exposed to the LLM.
   - `append_note` MUST resolve and enforce paths within the configured notes directory (blocking `../` path traversal).
   - `get_clipboard` ONLY reads on explicit invocation and truncates to `config.assistant.max_clipboard_chars`.
   - Unit tests MUST use PydanticAI `TestModel` / `FunctionModel` (never live paid APIs).

---

## 2. `EventBus` Extensions (`src/ai_pet/core/event_bus.py`)

Owned by `shiba-core-engineer`. Keep ALL Phase 1 `EventName` values and payload fields intact; extend with defaults only.

### 2.1 New `EventName` Entries
```python
USER_MESSAGE = "user_message"
AI_THINKING = "ai_thinking"
LEVEL_UP = "level_up"
REQUEST_TODOS = "request_todos"
TODOS_UPDATED = "todos_updated"
CREATE_TODO = "create_todo"
COMPLETE_TODO = "complete_todo"
POMODORO_STARTED = "pomodoro_started"
POMODORO_COMPLETED = "pomodoro_completed"
```

### 2.2 Payload Extensions & New Frozen Dataclasses
- **Extend `ShowReplyPayload`** (backwards-compatible default):
  ```python
  @dataclass(frozen=True, slots=True)
  class ShowReplyPayload:
      reply: str
      emotion: str = "neutral"
      action: str = "none"
      xp_delta: int = 0
      clipboard_text: str | None = None
  ```
- **Extend `StatsUpdatedPayload`** (backwards-compatible defaults):
  ```python
  @dataclass(frozen=True, slots=True)
  class StatsUpdatedPayload:
      level: int
      xp: int
      xp_next: int
      energy: int
      mood: int
      affinity: int
      trait_coder: int = 0
      trait_scholar: int = 0
      trait_organizer: int = 0
      leveled_up: bool = False
      xp_delta: int = 0
      mood_delta: int = 0
      energy_delta: int = 0
  ```
- **New Payloads**:
  ```python
  @dataclass(frozen=True, slots=True)
  class UserMessagePayload:
      text: str
      quick_action: str | None = None

  @dataclass(frozen=True, slots=True)
  class LevelUpPayload:
      new_level: int
      total_xp: int

  @dataclass(frozen=True, slots=True)
  class TodoItemView:
      id: int
      title: str
      kind: str        # "todo" | "reminder" | "pomodoro"
      status: str      # "pending" | "done" | "cancelled"
      due_at: str | None = None

  @dataclass(frozen=True, slots=True)
  class TodosUpdatedPayload:
      items: tuple[TodoItemView, ...] = ()

  @dataclass(frozen=True, slots=True)
  class CreateTodoPayload:
      title: str
      kind: str = "todo"
      due_minutes: int | None = None

  @dataclass(frozen=True, slots=True)
  class TodoActionPayload:
      todo_id: int

  @dataclass(frozen=True, slots=True)
  class PomodoroPayload:
      todo_id: int
      title: str
      duration_minutes: int
  ```

---

## 3. Storage Contract (`src/ai_pet/storage/`)

Owned by `shiba-core-engineer`.

### 3.1 `Database` (`src/ai_pet/storage/database.py`)
```python
class Database:
    def __init__(self, db_path: str | Path = "data/pet.db") -> None: ...
    def initialize(self) -> None: ...   # Creates parent dirs & all 5 SDD §5.1 tables
    def connect(self) -> sqlite3.Connection: ...
    def close(self) -> None: ...
```
Tables matching `docs/SDD.md` §5.1: `pet_profile`, `conversations`, `memories`, `todos_reminders`, `activity_logs`. All queries parameterized.

### 3.2 Domain Models & Repositories (`src/ai_pet/storage/repositories.py`)
Dataclasses: `PetProfile`, `ConversationRecord`, `MemoryRecord`, `TodoReminderRecord`, `ActivityLogRecord`.

- `PetProfileRepository(db)`:
  - `get_or_create(name: str = "柴柴", species: str = "shiba_inu") -> PetProfile`
  - `save(profile: PetProfile) -> PetProfile`
- `ConversationRepository(db)`:
  - `add(role: str, content: str, emotion: str = "neutral", tool_calls_json: str | None = None) -> ConversationRecord`
  - `list_recent(limit: int = 24) -> list[ConversationRecord]` (oldest-to-newest order)
  - `clear() -> None`
- `MemoryRepository(db)`:
  - `add(content: str, category: str = "preference", importance: int = 1) -> MemoryRecord | None` (deduplicates active entries case-insensitively)
  - `list_active(limit: int = 20) -> list[MemoryRecord]`
  - `deactivate(memory_id: int) -> bool`
- `TodoRepository(db)`:
  - `create(title: str, kind: str = "todo", due_at: datetime | None = None) -> TodoReminderRecord`
  - `list_all(status: str | None = None) -> list[TodoReminderRecord]`
  - `list_due_reminders(now: datetime | None = None) -> list[TodoReminderRecord]`
  - `mark_done(todo_id: int) -> TodoReminderRecord | None`
  - `delete(todo_id: int) -> bool`
- `ActivityLogRepository(db)`:
  - `add(event_type: str, detail: str = "", xp_delta: int = 0, mood_delta: int = 0, energy_delta: int = 0) -> ActivityLogRecord`
  - `list_recent(limit: int = 50) -> list[ActivityLogRecord]`

---

## 4. Core Engine Contracts (`src/ai_pet/core/`)

Owned by `shiba-core-engineer`.

### 4.1 `NurturingEngine` (`src/ai_pet/core/nurturing.py`)
```python
def xp_for_next_level(level: int) -> int:
    return math.floor(100 * (max(1, level) ** 1.3))
```
- Constructor: `NurturingEngine(profile_repo, activity_repo, event_bus, *, pet_name="柴柴", species="shiba_inu", pet_cooldown_s=180.0, feed_cooldown_s=1800.0)`
- Properties/Methods:
  - `profile -> PetProfile`
  - `apply_offline_decay(now: datetime | None = None) -> PetProfile` (every 30m: energy `-2`, mood `-1`; floor protection: decay never pushes energy below 20 or mood below 30)
  - `async def pet(intensity: float = 1.0, *, now: datetime | None = None) -> tuple[bool, PetProfile]` (cooldown 3m; ready -> `mood +8, xp +5, affinity +2`; publishes `STATS_UPDATED` and friendly `SHOW_REPLY`)
  - `async def feed(snack: str = "bone", *, now: datetime | None = None) -> tuple[bool, PetProfile]` (cooldown 30m; ready -> `energy +25, mood +10, xp +5, affinity +3`; publishes `STATS_UPDATED` and friendly `SHOW_REPLY`)
  - `async def apply_ai_chat_reward(detail: str = "chat") -> tuple[PetProfile, int]` (`energy -2, mood +2, xp +8, affinity +2`, returns `(profile, xp_delta)`)
  - `async def apply_tool_reward(traits: Sequence[str] = (), detail: str = "tool_use") -> tuple[PetProfile, int]` (`energy -4, mood +3, xp +15, affinity +3`, increments matching trait counters, returns `(profile, xp_delta)`)
  - `async def apply_pomodoro_reward(duration_minutes: int = 25, title: str = "") -> tuple[PetProfile, int]` (`>= 25m` -> `energy +10, mood +15, xp +40, affinity +8, trait_organizer +2`; shorter -> proportional `xp=max(10, duration_minutes)`)
  - `async def apply_decay_tick(now: datetime | None = None) -> PetProfile`
  - `async def emit_stats(leveled_up: bool = False, xp_delta: int = 0, mood_delta: int = 0, energy_delta: int = 0) -> None`
  - `register_handlers() -> list[Callable[[], None]]` (handles `PET_PETTED`, `FEED_PET`, `POMODORO_COMPLETED`, `OPEN_STATUS_PANEL`)

### 4.2 `Scheduler` (`src/ai_pet/core/scheduler.py`)
- Constructor: `Scheduler(event_bus, nurturing_engine, todo_repo, *, decay_interval_s=1800.0, reminder_check_s=1.0)`
- Methods:
  - `async def check_due_reminders(now: datetime | None = None) -> list[TodoReminderRecord]` (marks due pending reminders/pomodoros done, emits `ALERT`, emits `POMODORO_COMPLETED` for pomodoros, emits `TODOS_UPDATED`)
  - `async def emit_todos() -> None` (publishes `TODOS_UPDATED` with current pending + recent items)
  - `register_handlers() -> list[Callable[[], None]]` (handles `REQUEST_TODOS`, `CREATE_TODO`, `COMPLETE_TODO`, `OPEN_STATUS_PANEL`, `DND_CHANGED`)
  - `start() -> None` / `async def stop() -> None`

---

## 5. AI & Tools Contracts (`src/ai_pet/ai/`, `src/ai_pet/tools/`)

Owned by `shiba-ai-engineer`.

### 5.1 Tools (`src/ai_pet/tools/`)
- `base.py`: `ToolRiskLevel`, `BaseTool`, `ToolRegistry` (`register(tool)`, `get(name)`, `list_tools()`, `execute(name, **kwargs)`).
- `clipboard_tool.py`: `GetClipboardTool` (`get_clipboard`), `SetClipboardTool` (`set_clipboard`). Accept optional `reader: Callable[[], str]` and `writer: Callable[[str], None]` callbacks (defaulting to safe Win32 / tkinter-free fallback or injected Qt clipboard adapter from `main.py`).
- `todo_timer_tool.py`: `ManageTodosTool` (`manage_todos`: action `add|list|complete`), `SetTimerTool` (`set_timer`: `minutes: int`, `title: str`, `kind: Literal["reminder", "pomodoro"]`).
- `system_tool.py`: `GetSystemStatsTool` (`get_system_stats`, using `psutil`).
- `note_tool.py`: `AppendNoteTool` (`append_note`: validates path strictly inside `notes_dir` using `Path.resolve().is_relative_to(...)`).

### 5.2 PydanticAI Brain (`src/ai_pet/ai/`)
- `schemas.py`: `PetReply`, `PetAgentDeps` (matches `SDD.md` §4.4).
- `model_factory.py`: `create_model(llm: LLMSettings) -> Model | str | None` supporting `gemini`, `deepseek`, `openai`, `alibaba`, `ollama`, `openai_compatible`. Returns `None` gracefully when required cloud API key is missing.
- `prompt.py`: `build_system_prompt(deps: PetAgentDeps, now: datetime | None = None) -> str`.
- `memory.py`: `MemoryManager(conv_repo, mem_repo, max_context_turns=12)`.
- `orchestrator.py`: `AgentOrchestrator(config, event_bus, nurturing_engine, memory_manager, tool_registry, *, model=None)`:
  - `async def handle_user_message(text: str, quick_action: str | None = None) -> PetReply`
  - `register_handlers() -> list[Callable[[], None]]` (subscribes to `USER_MESSAGE`).
  - Uses PydanticAI `Agent` with `UsageLimits(request_limit=4)`, `asyncio.wait_for(..., timeout=config.llm.timeout_seconds)`, graceful offline Shiba fallback on missing key / timeout / network / validation error, awards XP via `NurturingEngine`, saves turn & `memory_candidate` via `MemoryManager`, and publishes `SHOW_REPLY`.

---

## 6. UI Contracts (`src/ai_pet/ui/`)

Owned by `shiba-ui-engineer`.

### 6.1 `ChatBubble` (`src/ai_pet/ui/chat_bubble.py`)
- Constructor: `ChatBubble(event_bus: EventBus, config: AppConfig, parent: QWidget | None = None)`
- Frameless, always-on-top, rounded floating widget positioned near `PetWindow`.
- Subscribes to `OPEN_CHAT_INPUT`, `PET_CLICKED`, `PET_DOUBLE_CLICKED`, `SHOW_REPLY`, `ALERT`, `AI_THINKING`.
- Exposes `open_input()`, `show_reply(payload: ShowReplyPayload)`, `reposition_near(anchor_rect: QRect)`, `submit_text(text: str)`, `cleanup()`.
- Includes 1-click "複製" button (copies `clipboard_text` or `reply` to `QApplication.clipboard()`).

### 6.2 `StatusPanel` (`src/ai_pet/ui/status_panel.py`)
- Constructor: `StatusPanel(event_bus: EventBus, config: AppConfig, parent: QWidget | None = None)`
- Displays Level, XP progress, Energy, Mood, Affinity, Personality Traits (`coder`, `scholar`, `organizer`), quick action buttons (摸頭 / 餵骨頭 / 25 分鐘番茄鐘), and Todo/Reminder list with add & complete controls.
- Subscribes to `OPEN_STATUS_PANEL`, `STATS_UPDATED`, `TODOS_UPDATED`, `LEVEL_UP`.
- Exposes `refresh_stats(payload: StatsUpdatedPayload)`, `refresh_todos(payload: TodosUpdatedPayload)`, `cleanup()`.

### 6.3 `PetWindow` Updates (`src/ai_pet/ui/pet_window.py`)
- Adds Qt signal `position_changed = Signal(QRect)` emitted when window moves so `ChatBubble` follows seamlessly.
- Adds context menu actions for `open_chat_input` ("對話氣泡"), `translate_clipboard` ("翻譯剪貼簿"), and `start_pomodoro` ("開始 25 分鐘番茄鐘") while preserving all Phase 1 action keys.
