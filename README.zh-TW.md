# 棉花糖 Desktop AI Pet（`marshmallow-ai-pet`）

[English](README.md) | **繁體中文**

[![CI](https://github.com/rayforailearn-hash/marshmallow-ai-pet/actions/workflows/ci.yml/badge.svg)](https://github.com/rayforailearn-hash/marshmallow-ai-pet/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](pyproject.toml)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6.svg)](#環境需求與快速開始)

結合「**實用桌面 AI 小幫手**」與「**桌面養成陪伴遊戲**」的 Windows 桌面寵物應用程式。

<p align="center">
  <img src="assets/concepts/pomeranian_style_b_primary.jpg" alt="棉花糖 Marshmallow 博美犬形象預覽" width="320" />
</p>

主角是戴著淡天藍蝴蝶結的雪白繪本風博美犬 **「棉花糖」（Marshmallow）**——平常安靜待在你的桌面上陪你工作、漫步與打盹；需要時隨時幫你翻譯與摘要剪貼簿、記錄與翻閱 Markdown 筆記、管理待辦與番茄鐘專注計時、查看電腦資源狀態、以白名單開啟常用程式或網址，並透過每日互動逐漸成長與累積專屬性格。

> **目前版本**：`v0.4.3`（詳見 [CHANGELOG.md](CHANGELOG.md)；130 項自動化測試＋`ruff`／`mypy`／`pytest-cov` 品質閘門）

---

## 目錄

- [核心特色與功能一覽](#核心特色與功能一覽)
- [桌面互動與操作指南](#桌面互動與操作指南)
- [養成數值與成長機制](#養成數值與成長機制)
- [環境需求與快速開始](#環境需求與快速開始)
- [多模型切換與設定指南（config.yaml）](#多模型切換與設定指南configyaml)
- [系統架構與安全設計](#系統架構與安全設計)
- [專案目錄結構](#專案目錄結構)
- [測試與驗證](#測試與驗證)
- [相關文件與開發路線圖](#相關文件與開發路線圖)

---

## 核心特色與功能一覽

### 1. 療癒系桌面寵物與多層次回饋
- **無邊框透明置頂視窗**：基於 PySide6 (Qt6) + `qasync`，像素級 Alpha 遮罩，點透明處不擋下層視窗操作，支援多螢幕邊界防跑出與系統托盤常駐。
- **雙外觀皮膚一鍵切換 — 各 10 種狀態、33 幀去背精靈動畫**（`128×128` RGBA PNG）：
  - **繪本水彩博美（`assets/sprites/`）**與 **3D 植絨公仔博美（`assets/sprites_flocked/`）**，可於狀態面板（`🎨 繪本風` ↔ `🧸 3D 植絨`）或偏好設定即時熱切換並持久化於 SQLite。
  - 完整 10 種狀態：`idle`、`walk`、`happy`、`thinking`、`working`、`studying`（番茄鐘戴圓框眼鏡坐書桌看書）、`sleeping`、`tired`、`alert`、`eating`（啃餅乾）。
- **拖放檔案解讀與螢幕框選截圖多模態問答**：
  - **拖放檔案給棉花糖**：直接將 `.md`、`.txt`、`.py`、`.json`、`.pdf` 或圖片拖到棉花糖視窗上，安全唯讀解析並自動摘要重點、解釋程式碼或分析圖片（絕不執行拖入檔案）。
  - **螢幕框選截圖問答（`Ctrl+Shift+S`／右鍵選單／氣泡快捷鈕）**：僅於使用者主動觸發時框選畫面區域（`Esc` 隨時取消），透過 PydanticAI `BinaryContent` 交給支援視覺的模型解析報錯、外文或圖表（純文字模型自動友善提示）。
- **性格里程碑稱號、徽章與每日陪伴 Streak**：
  - 內建 5 階中英雙語等級稱號（`軟綿小奶球` → `傳說棉花糖大師`）與 5 種解鎖徽章（`極客`、`學者`、`效率控`、`摯友`、`資深夥伴`），並在狀態面板即時顯示今日專注分鐘、已完成番茄鐘數、互動次數與連續陪伴天數。
- **畫布內微動畫與穿透粒子特效**：依 AI 結構化回覆的 `action` 或餵食事件觸發 `nod`、`bounce`、`cheer`、`yawn`、`sweat`、`eat` 動作；搭配滑鼠完全穿透的 `ParticleOverlay` 飄出愛心、星星、餅乾碎屑、水滴與 `Zzz`，且不改動視窗座標、避免氣泡抖動。
- **6 組輕量 CC0 療癒音效**（`assets/sounds/manifest.json`，約 353 KB）：
  - `pet`（撫摸雙音撥弦）、`feed`（餅乾酥脆咀嚼＋亮音）、`pomodoro_start`（馬林巴雙擊）、`pomodoro_done`（卡林巴和弦）、`reminder`（輕柔桌鈴）、`level_up`（五音琶音）。
  - 內建四層門控：總開關、使用者靜音、勿擾模式（DND）、夜間安靜時段（`quiet_hours`）；靜音、音量與勿擾狀態皆持久化於 SQLite，重開機自動恢復。

### 2. AI 智慧對話與 8 項安全本機小幫手工具
- **多模型可插拔架構**：採用 `pydantic-ai`，透過結構化輸出（`PetReply`）一次決定對話文字、寵物情緒、動作與技能標籤，並可透過圖形化設定視窗或 `config.yaml` 自由切換 **DeepSeek / Google Gemini / OpenAI / 阿里雲 Qwen / 本機 Ollama / 相容 OpenAI 端點**。
- **長期記憶與短程上下文**：自動保存對話歷史與使用者偏好記憶（`memories` 資料表），注入動態人設 System Prompt，並可在狀態面板「長期記憶」分頁搜尋、新增、編輯或刪除。
- **內建 8 項安全本機工具（ToolRegistry）**：
  1. `get_clipboard`：讀取目前剪貼簿文字（僅在使用者主動觸發或明確詢問時呼叫，自動截斷超長內容）。
  2. `set_clipboard`：將翻譯或處理後的文字寫回剪貼簿。
  3. `append_note`：將快速筆記附加寫入 `data/quick_notes.md`。
  4. `read_note`：唯讀查看最新筆記內容（與狀態面板共用安全路徑驗證）。
  5. `manage_todos`：新增、列出、標記完成或刪除待辦事項與提醒。
  6. `set_timer`：啟動自訂分鐘數的番茄鐘或倒數計時提醒。
  7. `get_system_stats`：透過 `psutil` 查詢 CPU、記憶體與磁碟使用率。
  8. `launch_app`：白名單安全啟動器，嚴格僅允許透過使用者預先配置的別名啟動常用程式、資料夾或 `http(s)://` 網址。
- **斷網與異常降級**：無網路或 API 金鑰異常時不會閃退，會顯示清楚的錯誤診斷提示（如 HTTP 401/403/404/429），且「查詢系統狀態」快捷動作支援**離線本機直查**。

### 3. 伴侶狀態面板、圖形化設定與桌面效率整合
- **伴侶狀態面板（4 分頁＋中英切換）**：採用淡天藍與奶油白的「棉花糖繪本風」配色，內含頂部**快速靜音鍵＋音量滑桿＋`🌐 EN / 🌐 中文` 一鍵語言切換（持久化於 SQLite）**與四分頁設計：
  - **狀態與待辦分頁**：等級、經驗條、體力／心情／親密度、三大性格傾向、進行中番茄鐘即時 `MM:SS` 倒數、預設按鈕（`15 / 25 / 45` 分）與自訂分鐘數啟動、待辦清單（含折疊式 `🔔` 提醒時間設定）勾選與刪除。
  - **快速筆記分頁**：非同步讀取 `data/quick_notes.md` 與即時重新整理。
  - **長期記憶分頁**：搜尋關鍵字、手動新增、修改分類／重要度與刪除棉花糖記住的個人偏好。
  - **衣櫥與任務分頁**：穿戴／卸下 5 款雙皮膚通用向量配飾（`👓` 圓框眼鏡、`🎧` 奶油耳機、`🍀` 四葉草髮夾、`🧣` 溫暖小圍巾、`👑` 迷你皇冠）並持久化於 SQLite，同時追蹤 3 項每日陪伴小任務與每日一次 `+30 XP`＋滿分心情獎勵。
- **圖形化偏好設定視窗（`SettingsDialog`）**：從系統托盤「設定」開啟，免手改 `config.yaml` 即可調整寵物名稱／作息、切換 AI 模型供應商、編輯安全白名單、設定全域快捷鍵與音量，並只顯示環境變數金鑰偵測狀態（絕不回顯或寫出金鑰明文）。
- **Windows 全螢幕自動免打擾與全域快捷鍵**：
  - 偵測全螢幕遊戲、影片或簡報時自動進入免打擾並可暫時隱藏寵物視窗，離開全螢幕自動恢復（不覆蓋手動勿擾偏好）。
  - 預設支援 **`Ctrl+Shift+Space`**（任意視窗直接喚醒對話氣泡）與 **`Ctrl+Shift+T`**（快速開啟狀態與待辦面板），可於設定自訂或關閉。
- **非干擾式主動關懷與資料韌性**：
  - 系統 CPU/記憶體連續偏高時（附 15 分鐘冷卻）以及連續工作滿 60 分鐘時溫柔冒泡提醒，全程遵守勿擾模式、全螢幕免打擾與夜間安靜時段。
  - SQLite 導入 `PRAGMA user_version` 冪等版本遷移，摸頭／餵食冷卻時間持久化保存，並自動寫入 UTF-8 輪替日誌檔 `data/ai_pet.log`。

---

## 桌面互動與操作指南

### 滑鼠基本互動
| 操作 | 效果 |
| :--- | :--- |
| **左鍵單擊棉花糖** | 開啟／切換浮動對話氣泡 |
| **左鍵雙擊棉花糖** | 開啟伴侶狀態面板 |
| **左鍵按住拖曳** | 自由移動棉花糖至桌面任意位置（自動限制於螢幕可視範圍內） |
| **滑鼠在棉花糖身上來回輕搓** | 撫摸互動（觸發開心狀態、粒子特效、音效與養成數值） |
| **將本機檔案拖放至棉花糖身上** | 安全唯讀檔案解讀（摘要 `.md`/`.txt`/`.pdf`、解釋程式碼或分析圖片） |
| **右鍵點擊棉花糖** | 開啟／收合「懸浮圓形泡泡轉盤選單」（點圓心／空白或按 `Esc` 收合） |

### 全域快捷鍵（可自訂）
| 快捷鍵 | 功能 |
| :--- | :--- |
| **`Ctrl+Shift+Space`** | 任意視窗喚醒浮動 AI 對話氣泡 |
| **`Ctrl+Shift+T`** | 快速開啟伴侶狀態與待辦面板 |
| **`Ctrl+Shift+S`** | 觸發螢幕框選截圖問答（`Esc` 可取消） |

### 右鍵懸浮泡泡轉盤選單（支援自訂 3～8 格）
- **預設 8 格配置**：6 顆直達泡泡（`對話`、`截圖問答`、`待辦` 開啟含 `🔔` 提醒時間的浮動待辦對話框、`番茄鐘`、`餵餅乾`、`狀態`）＋ 2 顆外圈延伸子選單（`剪貼簿 ▸` 展開翻譯／摘要；`更多 ▸` 展開依睡眠狀態自動切換的 `小睡／叫醒`、系統、換皮膚、勿擾、設定、安全退出）。
- **邊角防裁切與自由自訂**：靠近螢幕邊角或工作列時自動內推至安全區，且可於「偏好設定 → 轉盤選單」（`config.yaml`: `pet.radial_menu_actions`）自由勾選並調整 3～8 項常用功能順序。

### 對話氣泡快捷操作
- **輸入區上方 4 顆直達鈕**：`翻譯剪貼簿`、`摘要剪貼簿`、`系統狀態`、`截圖問答`
- **到期提醒／番茄鐘操作條**：提醒彈出時可直接點選 **`完成`** 或 **`延後 10 分鐘`**（番茄鐘延後後僅提醒，不重複發放經驗值）

### Windows 系統托盤（`MarshmallowTray`）
右鍵托盤圖示可隨時操作：顯示／隱藏棉花糖、開啟對話、伴侶狀態面板、切換靜音、切換勿擾模式、偏好設定、復位至螢幕中央、安全退出。

---

## 養成數值與成長機制

| 互動行為 | 體力 | 心情 | 親密度 | 經驗值（XP） | 備註 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **撫摸棉花糖** | `0` | `+8` | `+2` | `+5` | 冷卻 3 分鐘（冷卻內仍會有可愛回應與動畫，但不重複給值） |
| **餵小餅乾** | `+25` | `+10` | `+3` | `+5` | 冷卻 30 分鐘；觸發 `eating` 吃餅乾動畫、碎屑粒子與酥脆音效 |
| **一般 AI 對話** | `-2` | `+2` | `+2` | `+8` | 每次成功完成 AI 對話自動結算 |
| **呼叫本機小幫手工具** | `-4` | `+3` | `+3` | `+15` | 依工具任務累積性格傾向（`coder` / `scholar` / `organizer`） |
| **完成番茄鐘（≥ 25 分）** | `+10` | `+15` | `+8` | `+40` | 整理性格 `+2`（未滿 25 分鐘依時長比例縮放，XP 保底 `+10`、整理性格 `+1`） |

- **升級公式**：升至下一級所需經驗值為 $\lfloor 100 \times \text{level}^{1.3} \rfloor$，升級時觸發慶祝通知、升級音效與粒子特效。
- **離線與閒置自然衰減**：每 30 分鐘體力 `-2`（保底 `20`）、心情 `-1`（保底 `30`），不會因一段時間沒開程式就過度懲罰。

---

## 環境需求與快速開始

### 1. 環境需求
- **作業系統**：Windows 10 / 11（64-bit）
- **Python**：`3.11+`（建議 `3.12`）

### 2. 下載專案、建立虛擬環境並安裝依賴
```powershell
git clone https://github.com/rayforailearn-hash/marshmallow-ai-pet.git
cd marshmallow-ai-pet

# 建立虛擬環境
python -m venv .venv

# 升級 pip 並以可編輯模式安裝本專案與測試依賴
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

### 3. 設定 API 金鑰（`.env`）
複製範本檔案並填入你使用的模型供應商金鑰（**切勿將 `.env` 提交至版本控制**）：

```powershell
Copy-Item .env.example .env
```

編輯 `.env`，依 `config.yaml` 中設定的 `llm.api_key_env` 填入對應金鑰（例如預設 DeepSeek）：
```env
DEEPSEEK_API_KEY=你的金鑰
# 若改用 Gemini / OpenAI / 阿里雲 Qwen，請填入對應變數：
# GEMINI_API_KEY=
# OPENAI_API_KEY=
# DASHSCOPE_API_KEY=
```

### 4. 啟動應用程式
```powershell
# 方式一：透過安裝好的指令啟動
.\.venv\Scripts\ai-pet.exe

# 方式二：透過 Python 模組啟動
.\.venv\Scripts\python.exe -m ai_pet.main
```

#### 支援的命令列參數
```powershell
# 指定自訂設定檔或資料庫路徑
.\.venv\Scripts\python.exe -m ai_pet.main --config config.yaml --db data/pet.db

# 煙霧測試（使用記憶體資料庫並於啟動後自動安全退出）
.\.venv\Scripts\python.exe -m ai_pet.main --smoke-test
```

---

## 多模型切換與設定指南（`config.yaml`）

設定檔位於專案根目錄的 [config.yaml](config.yaml)（也可透過系統托盤「設定」以圖形化介面修改）。

### 常見 LLM 供應商設定範例

| 供應商 | `llm.provider` | `llm.model` 範例 | `llm.api_key_env` | `llm.base_url` |
| :--- | :--- | :--- | :--- | :--- |
| **DeepSeek（目前預設）** | `deepseek` | `deepseek-chat` | `DEEPSEEK_API_KEY` | `null` |
| **Google Gemini** | `gemini` | `gemini-3.5-flash-lite` | `GEMINI_API_KEY` | `null` |
| **OpenAI** | `openai` | `gpt-4o-mini` | `OPENAI_API_KEY` | `null` |
| **阿里雲 Qwen** | `alibaba` | `qwen-max` | `DASHSCOPE_API_KEY` | `null` |
| **本機 Ollama** | `ollama` | `qwen2.5` | `""`（免金鑰） | `http://localhost:11434/v1` |
| **自訂 OpenAI 相容端點** | `openai_compatible` | 依端點模型名 | 自訂環境變數名 | 你的 API Base URL |

### 其他常用設定區段
```yaml
pet:
  name: "棉花糖"                 # 寵物名字
  species: "pomeranian"          # pomeranian（雪白繪本博美）| shiba_inu
  scale: 1.0                     # 顯示縮放倍率
  always_on_top: true            # 永遠置頂
  enable_roaming: true           # 是否允許自動桌面漫步
  quiet_hours: ["00:30", "07:30"] # 夜間安靜時段

assistant:
  notes_file: "data/quick_notes.md"
  max_clipboard_chars: 4000
  default_pomodoro_minutes: 25
  pomodoro_presets: [15, 25, 45]
  fullscreen_auto_dnd: true
  fullscreen_hide_pet: true
  hotkeys_enabled: true
  hotkey_chat: "Ctrl+Shift+Space"
  hotkey_todo: "Ctrl+Shift+T"

sound:
  enabled: true                  # 啟用音效
  muted: false                   # 預設是否靜音（執行期切換會存至 SQLite）
  volume: 0.7                    # 預設音量（0.0 ~ 1.0）
  respect_quiet_hours: true      # 夜間安靜時段自動靜音
  quiet_hours_mode: "mute_all"   # mute_all | alerts_only
```

---

## 系統架構與安全設計

### 跨層事件驅動架構
所有 UI 與後端核心完全透過非同步 `EventBus` 解耦：

```mermaid
flowchart LR
    UI["UI 層 (PySide6)<br/>PetWindow / ChatBubble / StatusPanel / SettingsDialog / Tray / SoundManager / Hotkeys"]
    BUS["EventBus (asyncio + qasync)"]
    CORE["Core 層 (純 Headless)<br/>BehaviorFSM / NurturingEngine / Scheduler / NoteService"]
    AI["AI & Tools 層 (PydanticAI)<br/>AgentOrchestrator / MemoryManager / 8 Local Tools"]
    DB["Storage 層<br/>SQLite WAL (data/pet.db) + data/quick_notes.md"]

    UI <--> BUS
    BUS <--> CORE
    BUS <--> AI
    CORE --> DB
    AI --> DB
```

- **單一真相與嚴格邊界**：
  - `src/ai_pet/ui/` 禁止直接呼叫 PydanticAI 或讀寫 SQLite，亦禁止於 Qt 主執行緒阻塞 I/O 或呼叫 `time.sleep`。
  - `src/ai_pet/core/` 與 `src/ai_pet/storage/` 禁止 import `PySide6`，可於純 Headless 環境獨立測試。

### 隱私與安全紅線
1. **零硬編碼金鑰**：所有 API Key 一律由 `.env` 環境變數注入，`.gitignore` 已排除 `.env` 與 `data/pet.db`。
2. **無任意 Shell 執行能力**：未對 LLM 暴露 `subprocess`、`eval` 或任意指令執行工具；`launch_app` 嚴格限定白名單別名。
3. **嚴格筆記沙盒路徑**：`resolve_note_path()` 統一防禦路徑穿越（`..`）與符號連結／目錄連接點（symlink / junction），確保讀寫限制於專案 `data/` 目錄內。
4. **剪貼簿按需讀取**：僅於使用者明確點擊「翻譯剪貼簿／摘要剪貼簿」或主動在對話中要求時讀取，不進行背景監聽。

---

## 專案目錄結構

```text
marshmallow-ai-pet/
├── README.md                  # 英文版專案總覽（GitHub 預設顯示）
├── README.zh-TW.md            # 本文件：繁體中文版功能簡介與使用手冊
├── CHANGELOG.md               # 版本更新紀錄
├── LICENSE                    # MIT 授權條款
├── config.yaml                # 主設定檔（寵物外觀、LLM 供應商、番茄鐘、快捷鍵與音效）
├── pyproject.toml             # 專案相依套件與 CLI 入口定義
├── .env.example               # 環境變數金鑰範本
├── .github/workflows/ci.yml   # GitHub Actions 自動測試流程
├── src/ai_pet/
│   ├── main.py                # 應用程式入口、DI 組裝、輪替日誌與 qasync 生命週期管理
│   ├── config.py              # Pydantic 設定載入、驗證與原子保存
│   ├── core/                  # EventBus、BehaviorFSM、NurturingEngine、Scheduler、NoteService
│   ├── storage/               # SQLite WAL 連線、Schema 版本遷移與 6 張資料表 Repositories
│   ├── ai/                    # 多模型工廠、PetReply Schema、人設 Prompt、MemoryManager、Orchestrator
│   ├── tools/                 # 8 項安全本機工具（含 LaunchAppTool 白名單啟動器）與 ToolRegistry
│   └── ui/                    # PetWindow、ParticleOverlay、ChatBubble、StatusPanel、SettingsDialog、SoundManager、FullscreenMonitor、HotkeyManager、Tray
├── assets/
│   ├── sprites/               # 棉花糖 9 狀態 29 幀去背 PNG 與 manifest.json
│   ├── sounds/                # 6 組 CC0 療癒 WAV 音效與 manifest.json
│   └── concepts/              # 棉花糖角色概念預覽圖
├── data/                      # 本機執行期資料（pet.db、quick_notes.md、ai_pet.log，不入版控）
├── tests/                     # pytest 單元與整合測試（94 項，全採 Mock，不耗真實 API）
└── docs/                      # 需求規格、系統設計與各階段介面契約
```

---

## 測試與驗證

所有測試皆使用 PydanticAI `TestModel` / `FunctionModel` 與 Qt `offscreen` 模式執行，**不消耗真實 API 額度**，並包含 AST 跨層隔離檢查與金鑰衛生檢查。完整自動化驗證指令與 Windows 實機人工驗收勾選單詳見 [QA_CHECKLIST.md](docs/QA_CHECKLIST.md)。

```powershell
# 執行完整測試套件（共 116 項測試）
$env:QT_QPA_PLATFORM='offscreen'
.\.venv\Scripts\python.exe -m pytest -v

# 執行應用啟動煙霧測試
$env:QT_QPA_PLATFORM='offscreen'
.\.venv\Scripts\python.exe -m ai_pet.main --smoke-test
```

---

## 相關文件與開發路線圖

- **工程規格、契約與驗收標準**：
  - [FUNCTIONAL_REQUIREMENTS.md](docs/FUNCTIONAL_REQUIREMENTS.md)（功能需求規格）
  - [SDD.md](docs/SDD.md)（系統設計文件）
  - [V015_CONTRACTS.md](docs/V015_CONTRACTS.md)（v0.1.5 跨模組介面契約）
  - [V02_CONTRACTS.md](docs/V02_CONTRACTS.md)（v0.2 跨模組介面契約）
  - [V03_CONTRACTS.md](docs/V03_CONTRACTS.md)（v0.3 跨模組介面契約）
  - [QA_CHECKLIST.md](docs/QA_CHECKLIST.md)（自動化指令＋實機人工驗收勾選單）
- **版本紀錄**：[CHANGELOG.md](CHANGELOG.md)

### 後續規劃方向（v0.4+ / v1.0）
- **安裝發行體驗**：Windows 單檔打包（`.exe` / 安裝精靈）與自動更新提示
- **長期生態（v1.0）**：MCP Client 外部工具整合（行事曆、信箱、Notion）與語音互動（ASR/TTS）

---

## 授權條款（License）

本專案採用 [MIT License](LICENSE) 授權；`assets/sounds/` 下之程式合成音效採用 CC0-1.0。
