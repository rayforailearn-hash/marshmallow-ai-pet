# v0.3.0 跨模組介面契約（組合 C：`#7`、`#8`、`#4`、`#3`）

> **適用範圍**：`#7` 性格里程碑＋風格 D 3D 植絨博美皮膚切換、`#8` 每日陪伴總結與 Streak、`#4` 拖放檔案解讀、`#3` 螢幕框選截圖多模態問答  
> **架構鐵律**：`ui/` 禁止 import `pydantic_ai`、`sqlite3` 或呼叫 `time.sleep`；`core/` 與 `storage/` 禁止 import `PySide6` 或 `qasync`。

---

## 1. 設定契約（`src/ai_pet/config.py`）
- `SkinType = Literal["storybook", "flocked_3d"]`
- `PetSettings.skin: SkinType = "storybook"`（預設繪本博美風格 B；可一鍵切換 `"flocked_3d"` 風格 D 3D 植絨博美）
- `AssistantSettings.hotkey_screenshot: str = "Ctrl+Shift+S"`（全域快捷鍵觸發螢幕框選截圖問答）

---

## 2. EventBus 擴充契約（`src/ai_pet/core/event_bus.py`）
| 事件名 | 方向 | Payload 型別 | 用途 |
| :--- | :--- | :--- | :--- |
| `SET_SKIN` | UI → `main.py` | `SkinChangedPayload(skin: str)` | 請求切換寵物外觀皮膚並持久化至 SQLite |
| `SKIN_CHANGED` | `main.py` → UI | `SkinChangedPayload(skin: str)` | 廣播最新生效皮膚 |
| `DAILY_SUMMARY_UPDATED` | `NurturingEngine` → `StatusPanel` | `DailySummaryPayload` | 推送今日專注分鐘、番茄鐘數、互動次數與連續天數 |
| `FILE_DROPPED` | `PetWindow` → `AgentOrchestrator` | `FileDroppedPayload(file_path: str)` | 拖放本機檔案至寵物視窗觸發解讀 |
| `REQUEST_SCREENSHOT` | UI / Hotkey → `ScreenshotOverlay` | `None` | 使用者主動觸發螢幕區域框選截圖 |
| `SCREENSHOT_CAPTURED` | `ScreenshotOverlay` → `AgentOrchestrator` | `ScreenshotCapturedPayload(image_bytes: bytes, mime_type: str, width: int, height: int, prompt: str)` | 傳遞框選區域 PNG 位元組進行多模態問答 |

### `StatsUpdatedPayload` 向後相容擴充欄位
- `title_zh: str = ""`、`title_en: str = ""`
- `badges: tuple[str, ...] = ()`（例如 `("coder", "scholar", "organizer", "affinity")`）

---

## 3. 模組邊界與安全規則
1. **皮膚包目錄**：`"storybook"` → `assets/sprites/`；`"flocked_3d"` → `assets/sprites_flocked/`，皆遵守 `128×128` RGBA 去背 PNG 與 `manifest.json` 規格。
2. **拖放檔案安全（`core/file_reader.py`）**：僅讀取純文字／程式碼／PDF 文字／圖片（上限 12,000 字元、圖片上限 8 MB），絕不執行拖入的檔案或腳本。
3. **截圖隱私邊界（`ui/screenshot_overlay.py`）**：嚴格僅在使用者主動點選或按下快捷鍵時擷取畫面，支援 `Esc` 隨時取消，絕不於背景自動錄製或上傳。
4. **多模態模型容錯（`ai/orchestrator.py`）**：透過 PydanticAI `BinaryContent` 傳送圖片；若當前模型不支援視覺輸入（如純文字模型），友善提示使用者至設定切換支援視覺的模型（如 Gemini / GPT-4o-mini），不崩潰。
