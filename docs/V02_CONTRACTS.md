# v0.2 跨模組介面契約（組合 A 收尾＋組合 B 完整化）

> **適用範圍**：`#13` Windows 全螢幕自動免打擾、`#14` Windows 全域快捷鍵喚醒、`#15` SQLite Schema 遷移與冷卻持久化、`#9` 長期記憶管理面板、`#10` 系統狀態與久坐主動關懷、`#2` 白名單安全啟動器、`#12` 圖形化設定視窗  
> **架構鐵律**：`ui/` 禁止 import `pydantic_ai`、`sqlite3` 或呼叫 `time.sleep`；`core/` 與 `storage/` 禁止 import `PySide6` 或 `qasync`。

---

## 1. 設定契約（`src/ai_pet/config.py`）

### `AssistantSettings` 擴充欄位（全數附向後相容預設值）
- `fullscreen_auto_dnd: bool = True`
- `fullscreen_hide_pet: bool = True`
- `fullscreen_poll_seconds: float = Field(default=2.0, ge=0.5, le=30.0)`
- `hotkeys_enabled: bool = True`
- `hotkey_chat: str = "Ctrl+Shift+Space"`
- `hotkey_todo: str = "Ctrl+Shift+T"`
- `proactive_care_enabled: bool = True`
- `system_health_interval_seconds: int = Field(default=60, ge=10, le=3600)`
- `system_cpu_threshold: float = Field(default=90.0, ge=50.0, le=100.0)`
- `system_mem_threshold: float = Field(default=90.0, ge=50.0, le=100.0)`
- `sit_reminder_minutes: int = Field(default=60, ge=0, le=480)`（`0` 代表停用久坐提醒）

### 設定儲存與金鑰狀態工具函式
- `save_config(config: AppConfig, config_path: str | Path = "config.yaml") -> Path`
  - 以原子暫存檔替換寫入 UTF-8 YAML，**絕不將真實 API Key 寫入 YAML**（僅保留 `api_key_env` 變數名稱）。
- `is_api_key_configured(api_key_env: str) -> bool`
  - 檢查環境變數是否存在且非空白，僅回傳布林值，不回傳或記錄金鑰內容。

---

## 2. EventBus 擴充契約（`src/ai_pet/core/event_bus.py`）

### 新增 `EventName`
| 事件名 | 方向 | Payload 型別 | 用途 |
| :--- | :--- | :--- | :--- |
| `FULLSCREEN_CHANGED` | UI (`FullscreenMonitor`) → `main.py` | `FullscreenChangedPayload` | Windows 前景進入／離開全螢幕通知 |
| `REQUEST_MEMORIES` | UI (`StatusPanel`) → `MemoryManager` | `RequestMemoriesPayload` | 請求長期記憶清單（可帶搜尋關鍵字） |
| `MEMORIES_LOADED` | `MemoryManager` → UI (`StatusPanel`) | `MemoriesLoadedPayload` | 回傳長期記憶唯讀快照清單 |
| `ADD_MEMORY` | UI (`StatusPanel`) → `MemoryManager` | `AddMemoryPayload` | 手動新增一筆長期記憶 |
| `UPDATE_MEMORY` | UI (`StatusPanel`) → `MemoryManager` | `UpdateMemoryPayload` | 編輯既有長期記憶內容／分類／重要度 |
| `DELETE_MEMORY` | UI (`StatusPanel`) → `MemoryManager` | `DeleteMemoryPayload` | 停用（軟刪除）一筆長期記憶 |
| `SETTINGS_SAVED` | UI (`SettingsDialog`) → `main.py` | `SettingsSavedPayload` | 使用者在圖形化設定視窗儲存新設定 |

### 新增 Frozen Dataclass Payloads
- `FullscreenChangedPayload(active: bool, reason: str = "")`
- `MemoryItemView(id: int, category: str, content: str, importance: int, created_at: str)`
- `RequestMemoriesPayload(query: str = "")`
- `MemoriesLoadedPayload(items: tuple[MemoryItemView, ...] = ())`
- `AddMemoryPayload(content: str, category: str = "preference", importance: int = 1)`
- `UpdateMemoryPayload(memory_id: int, content: str, category: str = "preference", importance: int = 1)`
- `DeleteMemoryPayload(memory_id: int)`
- `SettingsSavedPayload(config: Any, restart_required_fields: tuple[str, ...] = ())`

### 有效勿擾狀態規則（`#13`）
- `main.py` 分別維護 `manual_dnd_enabled`（持久保存於 SQLite `dnd_enabled`）與 `fullscreen_active`（僅執行期狀態）。
- `effective_dnd = manual_dnd_enabled or (config.assistant.fullscreen_auto_dnd and fullscreen_active)`。
- 進入全螢幕且 `fullscreen_hide_pet=True` 時，僅在寵物原本可見的情況下暫時隱藏，離開全螢幕時恢復可見（不覆蓋使用者手動隱藏狀態）。

---

## 3. Storage 與 Core 契約（`#15`、`#9`、`#10`）

### `Database`（`src/ai_pet/storage/database.py`）
- `CURRENT_SCHEMA_VERSION = 2`
- `get_schema_version() -> int`：讀取 `PRAGMA user_version`。
- `initialize()`：執行冪等 Migration（`v0 → v1` 基礎五表與索引、`v1 → v2` 確保 `app_settings` 表與索引並升級 `PRAGMA user_version = 2`），保留既有資料零遺失。

### `MemoryRepository`（`src/ai_pet/storage/repositories.py`）
- `list_active(limit: int = 20, query: str = "") -> list[MemoryRecord]`：支援不分大小寫關鍵字篩選（維持原預設呼叫相容）。
- `update(memory_id: int, content: str, category: str | None = None, importance: int | None = None) -> MemoryRecord | None`：更新指定啟用中記憶。

### `NurturingEngine`（`src/ai_pet/core/nurturing.py`）
- 建構子新增選用參數 `settings_repo: SettingsRepository | None = None`。
- 初始化時自動從 `settings_repo` 還原 `last_pet_at` 與 `last_feed_at`；成功摸頭／餵食後寫回 SQLite，重啟不重置冷卻。
- 新增 `sync_profile_identity(name: str, species: str | None = None) -> PetProfile`：同步寵物名稱與品種變更至資料庫與記憶體。

### `Scheduler`（`src/ai_pet/core/scheduler.py`）
- 支援 `proactive_care_enabled`、`system_health_interval_s`、`cpu_threshold`、`mem_threshold`、`sit_reminder_minutes`、`quiet_hours`、`reconfigure(...)`。
- `check_system_health(..., require_sustained: bool = False)`：連續偏高兩次（或測試明確指定 `require_sustained=False`）才主動發出提醒，並套用 15 分鐘冷卻且遵守 `dnd_enabled` 與 `quiet_hours`。
- `check_sit_reminder(now: datetime | None = None) -> bool`：累計連續工作時間達 `sit_reminder_minutes` 時溫柔冒泡提醒起身伸展與喝水，同樣遵守 `dnd_enabled`、`quiet_hours` 與冷卻。

---

## 4. AI 與 Tools 契約（`#9`、`#2`）

### `MemoryManager`（`src/ai_pet/ai/memory.py`）
- 新增 `register_handlers(event_bus: EventBus) -> list[Callable[[], None]]`：訂閱 `REQUEST_MEMORIES`、`OPEN_STATUS_PANEL`、`ADD_MEMORY`、`UPDATE_MEMORY`、`DELETE_MEMORY`，操作 `MemoryRepository` 後廣播 `MEMORIES_LOADED`。

### `LaunchAppTool`（`src/ai_pet/tools/launcher_tool.py`）
- `name = "launch_app"`、`risk_level = ToolRiskLevel.CONFIRM_REQUIRED`、`trait_category = "organizer"`。
- 參數：`action: "launch" | "list"`（預設 `"launch"`）、`alias: str = ""`。
- 安全規則：
  1. 僅允許從 `config.assistant.app_whitelist` 查找預先設定的別名，**絕不接受 LLM 傳入任意路徑或命令字串**。
  2. 僅允許 `http://` / `https://` 網址或驗證存在的本機檔案／資料夾（以 `shell=False` / `os.startfile` 啟動，禁止 `javascript:` / `file:` / Shell 注入字元）。
  3. 支援注入 `url_opener` / `path_opener` 回呼，供單元測試無副作用驗證。

---

## 5. UI 模組契約（`#13`、`#14`、`#9`、`#12`）

- `FullscreenMonitor`（`src/ai_pet/ui/fullscreen_monitor.py`）：`QTimer` 非阻塞輪詢 Win32 全螢幕狀態（`SHQueryUserNotificationState`＋前景視窗矩形備援，排除桌布與本程式自身視窗），支援注入 `detector` 回呼供測試。
- `HotkeyManager`（`src/ai_pet/ui/hotkey_manager.py`）：透過 Win32 `RegisterHotKey`＋Qt `QAbstractNativeEventFilter`（無額外相依套件、零背景阻塞執行緒），預設綁定 `Ctrl+Shift+Space` → `OPEN_CHAT_INPUT`、`Ctrl+Shift+T` → `OPEN_STATUS_PANEL`，支援 `reconfigure()` 與 `cleanup()`，並支援注入測試後端。
- `StatusPanel`（`src/ai_pet/ui/status_panel.py`）：新增第 3 分頁「長期記憶」，純透過 `EventBus` 進行搜尋、新增、編輯與刪除。
- `SettingsDialog`（`src/ai_pet/ui/settings_dialog.py`）：由 `OPEN_SETTINGS` 開啟，4 分頁表單，僅顯示 API Key 環境變數設定狀態（絕不回顯金鑰內容），儲存時發送 `SETTINGS_SAVED`。
