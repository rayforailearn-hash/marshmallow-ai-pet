# Phase 1 Cross-Module Engineering Contracts

> **Status**: LOCKED (Step 0 / M0)  
> **Owner**: `shiba-tech-lead`  
> **References**: `docs/SDD.md`, `docs/FUNCTIONAL_REQUIREMENTS.md`, `AGENTS.md`

This document locks the exact interfaces, event names, payload schemas, FSM state/priority rules, sprite manifest structure, and DI constructor signatures required for parallel Phase 1 development across `core/`, `assets/`, `ui/`, `tests/`, and `main.py`.

---

## 1. Architectural & Ownership Rules (`AGENTS.md`)

1. **`src/ai_pet/core/` & `src/ai_pet/storage/`**: **ZERO** `PySide6` (or any GUI library) imports. Must run 100% headless in `pytest`.
2. **`src/ai_pet/ui/`**: **ZERO** direct `pydantic_ai` calls or `sqlite3` access. All communication with core/AI goes exclusively through `EventBus`. **ZERO** blocking I/O or `time.sleep()` on the Qt main thread.
3. **Secrets**: **ZERO** hardcoded API keys anywhere. Keys are read dynamically via `config.get_api_key()` from `.env` / environment variables.

---

## 2. Configuration Contract (`src/ai_pet/config.py`)

Already implemented in M0. Downstream modules import:

```python
from ai_pet.config import AppConfig, PetConfig, PetSettings, LLMSettings, AssistantSettings, load_config
```

- `PetConfig` is an alias for `AppConfig`.
- `load_config(config_path="config.yaml", env_path=".env") -> AppConfig`
- `config.get_api_key() -> str | None` resolves `os.getenv(config.llm.api_key_env)`.

---

## 3. `EventBus` Contract (`src/ai_pet/core/event_bus.py`)

### 3.1 `EventName` (`StrEnum`)

```python
from enum import StrEnum

class EventName(StrEnum):
    # FSM & Movement
    STATE_CHANGED = "state_changed"
    REQUEST_STATE = "request_state"
    ROAM_STEP = "roam_step"

    # Desktop Pet Mouse & Care Interactions
    PET_CLICKED = "pet_clicked"
    PET_DOUBLE_CLICKED = "pet_double_clicked"
    PET_PETTED = "pet_petted"
    DRAG_STARTED = "drag_started"
    DRAG_ENDED = "drag_ended"
    FEED_PET = "feed_pet"
    NAP_REQUESTED = "nap_requested"
    WAKE_REQUESTED = "wake_requested"

    # Alerts & AI Replies
    ALERT = "alert"
    ALERT_DISMISSED = "alert_dismissed"
    SHOW_REPLY = "show_reply"

    # Window, Tray & Application Lifecycle
    TOGGLE_VISIBILITY = "toggle_visibility"
    RESET_POSITION = "reset_position"
    TOGGLE_DND = "toggle_dnd"
    DND_CHANGED = "dnd_changed"
    OPEN_CHAT_INPUT = "open_chat_input"
    OPEN_STATUS_PANEL = "open_status_panel"
    OPEN_SETTINGS = "open_settings"
    APP_QUIT_REQUESTED = "app_quit_requested"

    # Phase 2 Readiness (Nurturing)
    STATS_UPDATED = "stats_updated"
```

### 3.2 Payload Dataclasses

All payloads are frozen `@dataclass(frozen=True, slots=True)` exported from `ai_pet.core.event_bus`:

| EventName | Payload Type | Exact Fields & Defaults |
|---|---|---|
| `STATE_CHANGED` | `StateChangedPayload` | `previous_state: str`, `current_state: str`, `reason: str = ""`, `effective_visual_state: str = ""`, `is_tired: bool = False` |
| `REQUEST_STATE` | `RequestStatePayload` | `state: str`, `reason: str = ""`, `duration_s: float \| None = None`, `force: bool = False` |
| `ROAM_STEP` | `RoamStepPayload` | `dx: int`, `dy: int = 0`, `facing_right: bool = True` |
| `PET_CLICKED` | `PetInteractionPayload` | `x: int = 0`, `y: int = 0`, `button: str = "left"` |
| `PET_DOUBLE_CLICKED` | `PetInteractionPayload` | `x: int = 0`, `y: int = 0`, `button: str = "left"` |
| `PET_PETTED` | `PetPettedPayload` | `intensity: float = 1.0` |
| `DRAG_STARTED` | `PositionPayload` | `x: int`, `y: int` |
| `DRAG_ENDED` | `PositionPayload` | `x: int`, `y: int` |
| `FEED_PET` | `FeedPetPayload` | `snack: str = "bone"` |
| `ALERT` | `AlertPayload` | `title: str`, `message: str`, `source: str = "system"`, `duration_s: float \| None = 8.0` |
| `SHOW_REPLY` | `ShowReplyPayload` | `reply: str`, `emotion: str = "neutral"`, `action: str = "none"`, `xp_delta: int = 0` |
| `TOGGLE_VISIBILITY` | `TogglePayload` | `enabled: bool \| None = None` (`None` = toggle current) |
| `TOGGLE_DND` | `TogglePayload` | `enabled: bool \| None = None` (`None` = toggle current) |
| `DND_CHANGED` | `DndChangedPayload` | `enabled: bool` |
| `STATS_UPDATED` | `StatsUpdatedPayload` | `level: int`, `xp: int`, `xp_next: int`, `energy: int`, `mood: int`, `affinity: int` |
| `NAP_REQUESTED`, `WAKE_REQUESTED`, `ALERT_DISMISSED`, `RESET_POSITION`, `OPEN_CHAT_INPUT`, `OPEN_STATUS_PANEL`, `OPEN_SETTINGS`, `APP_QUIT_REQUESTED` | `None` | Payload is `None` |

### 3.3 `EventBus` API

```python
EventHandler = Callable[[Any], Any]  # Accepts single argument: payload

class EventBus:
    def __init__(self, loop: asyncio.AbstractEventLoop | None = None) -> None: ...

    def subscribe(
        self,
        event_name: EventName | str,
        handler: EventHandler,
    ) -> Callable[[], None]:
        """Register a sync or async handler(payload). Returns an unsubscribe() callback."""

    def unsubscribe(
        self,
        event_name: EventName | str,
        handler: EventHandler,
    ) -> bool:
        """Remove handler if registered. Returns True if removed."""

    async def publish(
        self,
        event_name: EventName | str,
        payload: Any = None,
    ) -> None:
        """Deliver payload to a snapshot of current subscribers in registration order.
        Sync handlers are called directly; async/awaitable handlers are awaited.
        Exceptions in one handler are logged and isolated from other handlers."""

    def emit_nowait(
        self,
        event_name: EventName | str,
        payload: Any = None,
    ) -> asyncio.Task[None] | None:
        """Sync-safe publisher for Qt UI callbacks.
        - If an asyncio loop is running (via asyncio.get_running_loop() or self._loop),
          schedules `loop.create_task(self.publish(event_name, payload))` with a
          done-callback that logs unhandled exceptions, and returns the Task.
        - If no loop is running (e.g., sync tests or teardown), invokes sync handlers
          immediately and returns None."""

    def clear(self) -> None:
        """Remove all subscribers."""
```

**Convention**: Every subscriber receives **exactly 1 argument** (`payload`). Event name normalization accepts both `EventName` enum members and their string values identically.

---

## 4. `BehaviorFSM` Contract (`src/ai_pet/core/fsm.py`)

### 4.1 `PetState` (`StrEnum`) & Priority Table

Matches `docs/SDD.md` §4.1:
`DRAGGING > ALERT > THINKING / WORKING > SPEAKING / HAPPY > SLEEPING > WALK / IDLE`

```python
class PetState(StrEnum):
    IDLE = "idle"
    WALK = "walk"
    SLEEPING = "sleeping"
    HAPPY = "happy"
    THINKING = "thinking"
    WORKING = "working"
    SPEAKING = "speaking"
    ALERT = "alert"
    DRAGGING = "dragging"

STATE_PRIORITY: dict[PetState, int] = {
    PetState.DRAGGING: 100,
    PetState.ALERT: 80,
    PetState.WORKING: 60,
    PetState.THINKING: 60,
    PetState.SPEAKING: 40,
    PetState.HAPPY: 40,
    PetState.SLEEPING: 20,
    PetState.WALK: 10,
    PetState.IDLE: 0,
}
```

### 4.2 Design Decision for `tired` State (FR-A03)

`docs/FUNCTIONAL_REQUIREMENTS.md` FR-A03 requires a `tired` sprite animation (`吐舌疲累`), while `SDD.md` §4.1 defines the 9 priority states above. To satisfy both cleanly:

- `BehaviorFSM` maintains `is_tired: bool = False` (updated via `set_tired(bool)` or when Phase 2 reports `energy < 20`).
- `BehaviorFSM.effective_visual_state` resolves to `"tired"` whenever `is_tired is True` and `state in (PetState.IDLE, PetState.WALK)`.
- Higher-priority interactive states (`DRAGGING`, `ALERT`, `THINKING`, `WORKING`, `SPEAKING`, `HAPPY`, `SLEEPING`) still display their own animations normally.

### 4.3 `BehaviorFSM` API & Transition Rules

```python
class BehaviorFSM:
    def __init__(
        self,
        event_bus: EventBus,
        *,
        enable_roaming: bool = True,
        quiet_hours: tuple[str, str] | list[str] = ("00:30", "07:30"),
        roam_interval_s: float = 12.0,
        walk_duration_s: float = 4.0,
        happy_duration_s: float = 3.0,
    ) -> None: ...

    @property
    def state(self) -> PetState: ...

    @property
    def is_tired(self) -> bool: ...

    @property
    def effective_visual_state(self) -> str: ...

    def can_transition(self, target: PetState, *, force: bool = False) -> bool:
        """Transition rules:
        1. force=True -> always True.
        2. target == current -> True (refreshes duration if applicable).
        3. current == DRAGGING -> False (must call release_state(PetState.DRAGGING)).
        4. Same-tier transitions allowed: THINKING <-> WORKING, SPEAKING <-> HAPPY, IDLE <-> WALK.
        5. Otherwise allowed iff STATE_PRIORITY[target] > STATE_PRIORITY[current].
           (Note: SLEEPING -> THINKING is allowed because 60 > 20;
            SLEEPING -> HAPPY on wake/petting is allowed because 40 > 20.)"""

    async def request_state(
        self,
        target: PetState,
        *,
        reason: str = "",
        duration_s: float | None = None,
        force: bool = False,
    ) -> bool:
        """Attempt state transition. Emits EventName.STATE_CHANGED on state change.
        Defaults duration_s to happy_duration_s (3.0s) when entering HAPPY if omitted."""

    async def release_state(
        self,
        expected_state: PetState,
        *,
        reason: str = "released",
    ) -> bool:
        """Release active state (e.g., DRAGGING or ALERT) if state == expected_state.
        Transitions to IDLE (or SLEEPING if currently in quiet_hours) and emits STATE_CHANGED."""

    async def set_tired(self, tired: bool) -> None:
        """Set tired visual flag; emits STATE_CHANGED if effective_visual_state changes."""

    async def tick(self, dt_s: float, *, now: datetime | None = None) -> None:
        """Advance state timers and autonomous behavior:
        1. Decrement timed state duration (HAPPY / WALK / timed ALERT); on expiry -> IDLE.
        2. Check quiet_hours (supports overnight ranges like ["00:30", "07:30"] and
           cross-midnight ranges like ["23:30", "07:00"]): if inside quiet hours and
           state in (IDLE, WALK), transition to SLEEPING.
        3. If enable_roaming and state == IDLE: accumulate roam timer; on roam_interval_s
           transition to WALK for walk_duration_s.
        4. If state == WALK: emit EventName.ROAM_STEP(dx=..., dy=0, facing_right=...)."""
```

**EventBus Wiring Helpers**: `BehaviorFSM` should also expose `register_handlers() -> list[Callable[[], None]]` (or subscribe in `register_handlers()`) to handle `REQUEST_STATE`, `DRAG_STARTED` (`-> DRAGGING`), `DRAG_ENDED` (`release DRAGGING`), `PET_PETTED` / `FEED_PET` (`-> HAPPY`), `NAP_REQUESTED` (`-> SLEEPING`), `WAKE_REQUESTED` (`release SLEEPING`), `ALERT` (`-> ALERT`), `ALERT_DISMISSED` (`release ALERT`).

---

## 5. Sprite Assets (`assets/sprites/manifest.json`) & FSM-to-Sprite Mapping

### 5.1 Directory & Image Specification

- Root directory: `assets/sprites/`
- Required state subdirectories (all 8):
  `idle`, `walk`, `happy`, `thinking`, `working`, `sleeping`, `tired`, `alert`
- File naming: `assets/sprites/{state}/frame_01.png`, `frame_02.png`, ...
- Canvas size: **`128 x 128` px**, RGBA transparent PNG.
- Anchor: **`[64, 128]`** (bottom-center paw baseline) consistent across all states and frames.
- Visual contrast: Dark outline (`#2D1B12` or equivalent) around silhouette for readability on both dark and light desktop wallpapers.
- `walk` frames face **right**; UI mirrors horizontally when walking left.

### 5.2 `assets/sprites/manifest.json` Schema

```json
{
  "version": 1,
  "canvas_size": [128, 128],
  "anchor": [64, 128],
  "states": {
    "idle": {
      "frames": ["idle/frame_01.png", "idle/frame_02.png", "idle/frame_03.png"],
      "fps": 5,
      "loop": true,
      "anchor": [64, 128]
    },
    "walk": {
      "frames": ["walk/frame_01.png", "walk/frame_02.png", "walk/frame_03.png", "walk/frame_04.png"],
      "fps": 12,
      "loop": true,
      "anchor": [64, 128]
    },
    "happy": {
      "frames": ["happy/frame_01.png", "happy/frame_02.png", "happy/frame_03.png"],
      "fps": 12,
      "loop": true,
      "anchor": [64, 128]
    },
    "thinking": {
      "frames": ["thinking/frame_01.png", "thinking/frame_02.png"],
      "fps": 12,
      "loop": true,
      "anchor": [64, 128]
    },
    "working": {
      "frames": ["working/frame_01.png", "working/frame_02.png"],
      "fps": 12,
      "loop": true,
      "anchor": [64, 128]
    },
    "sleeping": {
      "frames": ["sleeping/frame_01.png", "sleeping/frame_02.png"],
      "fps": 4,
      "loop": true,
      "anchor": [64, 128]
    },
    "tired": {
      "frames": ["tired/frame_01.png", "tired/frame_02.png"],
      "fps": 5,
      "loop": true,
      "anchor": [64, 128]
    },
    "alert": {
      "frames": ["alert/frame_01.png", "alert/frame_02.png"],
      "fps": 14,
      "loop": true,
      "anchor": [64, 128]
    }
  }
}
```

- **FPS bounds (SDD §7.2)**: `idle`, `sleeping`, `tired` MUST be in `4..6` FPS; `walk`, `happy`, `thinking`, `working`, `alert` MUST be in `12..15` FPS.
- **Frame paths** in `"frames"` MUST be relative to `assets/sprites/`.

### 5.3 FSM `PetState` -> Sprite Key Mapping

```python
FSM_TO_SPRITE_STATE: dict[str, str] = {
    "idle": "idle",        # overridden to "tired" when is_tired=True
    "walk": "walk",        # overridden to "tired" when is_tired=True
    "sleeping": "sleeping",
    "happy": "happy",
    "thinking": "thinking",
    "working": "working",
    "speaking": "happy",
    "alert": "alert",
    "dragging": "alert",
}
```

---

## 6. `BaseTool` & `ToolRiskLevel` Contract (Phase 3 Readiness, SDD §4.5)

Reserved interface for `src/ai_pet/tools/base.py` (do NOT implement in Phase 1):

```python
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any

class ToolRiskLevel(str, Enum):
    READ_ONLY = "read_only"
    SAFE_WRITE = "safe_write"
    CONFIRM_REQUIRED = "confirm"

class BaseTool(ABC):
    name: str
    description: str
    parameters_schema: dict[str, Any]
    risk_level: ToolRiskLevel = ToolRiskLevel.READ_ONLY
    trait_category: str = "general"  # "coder" | "scholar" | "organizer" | "general"

    @abstractmethod
    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        """Execute tool asynchronously and return JSON-serializable result dict."""
```

---

## 7. Phase 1 UI & `main.py` Dependency Injection Contract

### 7.1 `SpriteRenderer` (`src/ai_pet/ui/sprite_renderer.py`)

```python
class SpriteRenderer:
    def __init__(
        self,
        sprites_dir: str | Path = "assets/sprites",
        scale: float = 1.0,
    ) -> None: ...

    @property
    def available_states(self) -> list[str]: ...
    @property
    def current_state(self) -> str: ...
    @property
    def facing_right(self) -> bool: ...

    def set_state(self, state: str, *, facing_right: bool | None = None) -> None:
        """Map FSM/visual state via FSM_TO_SPRITE_STATE, reset frame index if state changed."""
    def set_facing_right(self, facing_right: bool) -> None: ...
    def advance_frame(self) -> bool: ...
    def current_pixmap(self) -> QPixmap: ...
    def current_fps(self) -> int: ...
    def frame_size(self) -> QSize: ...
    def is_using_fallback(self, state: str | None = None) -> bool: ...
```

- Preloads all PNG frames listed in `manifest.json` into memory on construction.
- If `manifest.json` is absent/invalid or any state lacks valid PNG frames, generates clean `QPainter` Shiba placeholder `QPixmap` frames (never raises `FileNotFoundError` in fallback mode).

### 7.2 `PetWindow` (`src/ai_pet/ui/pet_window.py`)

```python
class PetWindow(QWidget):
    def __init__(
        self,
        event_bus: EventBus,
        renderer: SpriteRenderer,
        config: AppConfig,
        parent: QWidget | None = None,
    ) -> None: ...
```

- **Window flags**: `FramelessWindowHint | Tool` (+ `WindowStaysOnTopHint` if `config.pet.always_on_top`), `WA_TranslucentBackground = True`.
- **Boundary clamping**: `clamp_position(pos: QPoint) -> QPoint` constrains `(x, y)` inside the nearest/target screen's `availableGeometry()` so the pet never leaves visible screen bounds on single or multi-monitor setups. `center_on_primary_screen() -> None` centers the pet on the primary screen.
- **Mouse interactions**:
  - Left press + move: emits `DRAG_STARTED`, drags window with boundary clamping, emits `DRAG_ENDED` on release.
  - Left click (without drag): emits `PET_CLICKED`; double-click emits `PET_DOUBLE_CLICKED`.
  - Rapid horizontal cursor rub across pet: emits `PET_PETTED` (throttled so it doesn't spam every pixel).
  - Right click: opens context menu (Feed Snack -> `FEED_PET`, Take a Nap -> `NAP_REQUESTED`, Wake Up -> `WAKE_REQUESTED`, Status Panel -> `OPEN_STATUS_PANEL`, Toggle DND -> `TOGGLE_DND`, Reset Position -> `RESET_POSITION`, Exit -> `APP_QUIT_REQUESTED`).
- **Lifecycle**: `cleanup() -> None` stops all internal `QTimer`s and unsubscribes from `EventBus`.

### 7.3 `ShibaTray` / `Tray` (`src/ai_pet/ui/tray.py`)

```python
class ShibaTray(QObject):
    def __init__(
        self,
        event_bus: EventBus,
        config: AppConfig,
        icon: QIcon | None = None,
        parent: QObject | None = None,
    ) -> None: ...

    @property
    def tray_icon(self) -> QSystemTrayIcon: ...
    @property
    def actions_map(self) -> dict[str, QAction]: ...

    def show(self) -> None: ...
    def hide(self) -> None: ...
    def cleanup(self) -> None: ...

Tray = ShibaTray
```

Required menu action keys in `actions_map`:
`"toggle_visibility"`, `"reset_position"`, `"toggle_dnd"`, `"open_status_panel"`, `"open_settings"`, `"quit"`.

### 7.4 `src/ai_pet/main.py` Wiring Contract (Step 2)

```python
def create_app_components(config: AppConfig | None = None) -> AppComponents: ...
def main() -> int: ...
```

`main.py` initializes `QApplication` + `qasync.QEventLoop`, instantiates `EventBus(loop=loop)`, `BehaviorFSM`, `SpriteRenderer`, `PetWindow`, and `ShibaTray`, starts a non-blocking periodic `BehaviorFSM.tick(...)` task/timer, displays `PetWindow` + `ShibaTray`, and handles `APP_QUIT_REQUESTED` with clean teardown (`window.cleanup()`, `tray.cleanup()`, cancelling tick task, stopping loop).
