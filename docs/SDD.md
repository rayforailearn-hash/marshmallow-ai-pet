# 桌面 AI 寵物 — 系統設計文件（SDD）

> **文件版本**：v0.1.5（博美「棉花糖」現況同步）  
> **關聯文件**：[FUNCTIONAL_REQUIREMENTS.md](FUNCTIONAL_REQUIREMENTS.md)、[V015_CONTRACTS.md](V015_CONTRACTS.md)  
> **目標平台**：Windows 10/11（Python 3.11+ / PySide6 + qasync）  
> **AI 框架與模型**：PydanticAI（預設 DeepSeek `deepseek-chat`，支援 Google Gemini / OpenAI / Qwen / Ollama / OpenAI-compatible）  
> **寵物角色**：雪白繪本風博美犬「棉花糖」（`pomeranian`，風格 B；風格 D 3D 植絨博美保留於 `assets/concepts/pomeranian_style_d_backup.jpg`）

---

## 1. 系統目標與設計原則

本系統設計針對「個人自用初版 MVP」最佳化開發效率，同時保留長期擴充至 v1.0 的架構彈性：

1. **表現層與邏輯層解耦**：動畫視窗不直接呼叫 LLM 或讀寫資料庫，所有狀態變更透過核心引擎與事件流驅動。
2. **全程非同步（Non-blocking UI）**：LLM 推理、工具執行、定時排程均在背景非同步執行，確保桌面寵物動畫與拖曳永遠順暢。
3. **LLM 供應商無關（Provider-Agnostic）**：透過統一介面封裝 OpenAI / Gemini / Claude / Ollama，未來更換模型零侵入。
4. **工具可插拔與安全沙箱**：每個桌面小幫手技能皆實作統一 `BaseTool` 介面，具備明確權限分級與白名單保護。
5. **降級韌性（Graceful Degradation）**：即使斷網或 API 額度用盡，養成互動、番茄鐘、系統查詢與離線台詞仍可正常運作。

---

## 2. 技術選型決策（ADR）

### ADR-001：初版開發框架選擇

| 評估維度 | 方案 A：Python 3.11+ & PySide6（推薦初版） | 方案 B：Tauri (Rust + TypeScript/HTML) |
| :--- | :--- | :--- |
| **開發速度** | 極快，單一語言搞定 GUI + 本機工具 + AI SDK | 中等，需同時維護 Rust 後端與前端頁面 |
| **本機工具擴充** | 極佳（`psutil`、剪貼簿、截圖、檔案處理生態成熟） | 需透過 Tauri Plugin 或自寫 Rust Command |
| **記憶體佔用** | 中低（約 80～140 MB） | 極低（約 30～60 MB） |
| **動畫與 UI 美觀度** | 足夠（支援透明去背視窗、PNG 序列幀、QSS 樣式） | 極佳（完整 CSS / Canvas / SVG / PixiJS 能力） |
| **適合情境** | **v0.1 快速做出可玩原型、自己寫各種本機腳本技能** | 未來若要對外發佈輕量商業/開源軟體 |

> **定案結論**：採用 **Python 3.11+ / PySide6** 搭配 **PydanticAI**（預設 `deepseek-chat`，可隨時透過 `config.yaml` 切換 Google Gemini / OpenAI / Qwen / 本機 Ollama），角色升級為 **2D 雪白繪本風博美犬「棉花糖」（`pomeranian`）**（向下相容 `shiba_inu`）。核心引擎、狀態機、資料表與工具系統皆與表現層解耦，未來可自由替換前端、外觀皮膚或模型供應商。

### 核心相依套件（Python + PydanticAI 方案）

* **桌面視窗與系統整合**：`PySide6`（Qt6 透明無邊框視窗、系統托盤、計時器、剪貼簿）
* **非同步事件迴圈**：`qasync`（將 Python `asyncio` 與 Qt 事件迴圈無縫整合）
* **AI 客戶端與 Agent 框架**：`pydantic-ai-slim[google,openai]`（一次涵蓋 Gemini 原生支援、DeepSeek / Qwen / OpenAI / Ollama 與任意 OpenAI 相容端點；原生支援強型別 Structured Output、Tool Calling、Dependency Injection 與未來 MCP 整合）
* **資料驗證與設定**：`pydantic`、`pydantic-settings`、`PyYAML`、`python-dotenv`
* **持久化儲存**：內建 `sqlite3`（或 `aiosqlite`）
* **系統資訊監控**：`psutil`
* **截圖（P1）**：`mss` + `Pillow`

---

## 3. 系統整體架構

```mermaid
flowchart TB
    subgraph UI["Presentation Layer（桌面表現層 / PySide6）"]
        Win["PetWindow\n透明去背置頂視窗"]
        Sprite["SpriteRenderer\n幀動畫播放器"]
        Bubble["ChatBubble / InputPopup\n氣泡回覆與對話輸入"]
        Menu["Tray & ContextMenu\n托盤與右鍵選單"]
        Panel["StatusPanel\n養成數值與待辦面板"]
    end

    subgraph Core["Core Engine Layer（核心業務層）"]
        Bus["EventBus\n內部事件匯流排"]
        FSM["BehaviorFSM\n行為與動畫狀態機"]
        Nurture["NurturingEngine\n養成數值 / 成長 / 傾向引擎"]
        Sched["Scheduler\n時間衰減 / 番茄鐘 / 系統監控"]
    end

    subgraph AI["AI & Agent Layer（AI 與工具層）"]
        Orchestrator["AgentOrchestrator\n對話與工具呼叫協調器"]
        Prompt["PromptComposer\n人設 + 狀態 + 記憶組裝"]
        LLM["ModelFactory (PydanticAI)\nGemini / DeepSeek / OpenAI / Ollama"]
        Memory["MemoryManager\n短期上下文 + 長期記憶"]
        Tools["ToolRegistry & Executor\n安全白名單工具執行器"]
    end

    subgraph Infra["Storage & OS Layer（儲存與系統層）"]
        DB[("SQLite\n狀態/記憶/待辦/日誌")]
        Cfg["Config & .env\n本機設定與金鑰"]
        OS["OS Adapters\n剪貼簿 / psutil / 檔案 / 音效"]
    end

    UI <--> Bus
    Bus <--> FSM
    Bus <--> Nurture
    Sched --> Bus
    Bus <--> Orchestrator

    Orchestrator --> Prompt
    Orchestrator --> LLM
    Orchestrator --> Memory
    Orchestrator --> Tools

    Nurture <--> DB
    Memory <--> DB
    Sched <--> DB
    Tools <--> OS
    Tools <--> DB
    LLM --> Cfg
```

---

## 4. 核心模組詳細設計

### 4.1 行為與動畫狀態機（Behavior FSM）

為了讓寵物表現自然且不會出現動畫衝突，採用具優先權的有限狀態機管理狀態轉移：

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> WALK : 閒置隨機漫遊計時觸發
    WALK --> IDLE : 到達目標點 / 遇邊界

    IDLE --> SLEEPING : 體力 < 20 或 深夜作息觸發
    SLEEPING --> IDLE : 休息回復 / 使用者喚醒

    IDLE --> HAPPY : 摸頭 / 餵食 / 完成任務
    WALK --> HAPPY : 摸頭 / 餵食
    HAPPY --> IDLE : 動畫播放結束 (3s)

    IDLE --> THINKING : 使用者發起 AI 對話或工具呼叫
    WALK --> THINKING : 使用者發起 AI 對話
    SLEEPING --> THINKING : 使用者強制喚醒提問
    THINKING --> WORKING : LLM 觸發本地 Tool Calling
    WORKING --> THINKING : 工具執行完畢回傳結果
    THINKING --> SPEAKING : 收到回覆與情緒標籤
    SPEAKING --> IDLE : 氣泡自動收起

    IDLE --> ALERT : 番茄鐘到期 / 待辦提醒 / CPU 過高
    ALERT --> IDLE : 使用者確認提醒
```

**狀態優先權（由高至低）**：
`DRAGGING (100)` > `ALERT (80)` > `WORKING (70)` > `THINKING (60)` > `SPEAKING / HAPPY / EATING (40)` > `SLEEPING (20)` > `WALK (10)` > `IDLE (0)`（其中 `EATING` 由 `FEED_PET` 觸發，預設 3.5 秒自動結束回復待機）

---

### 4.2 養成數值與成長引擎（Nurturing Engine）

#### 核心數值定義
* `energy`（體力）：`0 ~ 100`，預設 `80`
* `mood`（心情）：`0 ~ 100`，預設 `80`
* `affinity`（親密度）：`0 ~ ∞`，隨日常互動與任務累積
* `level`（等級）：起始 `1`
* `xp`（經驗值）：升級所需門檻公式為：
  $$XP_{\text{next}}(\text{level}) = \lfloor 100 \times \text{level}^{1.3} \rfloor$$

#### 行為與數值變化表

| 觸發事件 | Energy | Mood | XP | Affinity | 冷卻 / 備註 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| 摸頭（Petting） | `0` | `+8` | `+5` | `+2` | 冷卻 3 分鐘（避免刷分） |
| 餵食 / 點心（Feed） | `+25` | `+10` | `+5` | `+3` | 冷卻 30 分鐘 |
| 一般 AI 問答 | `-2` | `+2` | `+8` | `+2` | 每次有效對話 |
| 執行實用小工具（剪貼簿/筆記等） | `-4` | `+3` | `+15` | `+3` | 依工具類別累加傾向值 |
| 完成一次番茄鐘（>= 25 分鐘） | `+10` | `+15` | `+40` | `+8` | 獎勵專注陪伴 |
| 時間自然衰減（每 30 分鐘） | `-2` | `-1` | `0` | `0` | 離線上限最多扣至 Energy 20、Mood 30 |

#### 性格傾向追蹤（P1 預留欄位）
每次呼叫工具累積對應維度分數，用於升級時決定外觀配件或語氣微調：
* `trait_coder`：程式解釋、除錯、系統監控
* `trait_scholar`：翻譯、摘要、快速筆記
* `trait_organizer`：待辦清單、番茄鐘、行程提醒

---

### 4.3 AI 對話與工具呼叫資料流

```mermaid
sequenceDiagram
    actor User as 使用者
    participant UI as PetWindow / Bubble
    participant Orch as AgentOrchestrator
    participant Mem as MemoryManager
    participant LLM as PydanticAI Agent / Model
    participant Tool as ToolExecutor
    participant Nurt as NurturingEngine

    User->>UI: 輸入「幫我翻譯剛複製的文字，並設 25 分鐘番茄鐘」
    UI->>Orch: dispatch_user_message(text)
    Orch->>UI: Event: STATE_CHANGED(THINKING)
    Orch->>Mem: 取得短期對話 + 相關長期記憶
    Orch->>Nurt: 取得當前數值與人設狀態
    Orch->>LLM: agent.run(prompt, deps=PetAgentDeps, message_history=...)

    LLM-->>Orch: 觸發 Tool Call: [get_clipboard(), set_timer(25m)]
    Orch->>UI: Event: STATE_CHANGED(WORKING)
    Orch->>Tool: 執行 get_clipboard & set_timer
    Tool-->>LLM: 回傳工具結果 (clipboard text, timer_id)

    LLM-->>Orch: PetReply(reply, emotion="happy", action="nod", memory_candidate=None)

    Orch->>Nurt: apply_reward(action="tool_use", traits=["scholar", "organizer"])
    Orch->>Mem: 儲存對話歷史與新記憶（若有）
    Orch->>UI: Event: SHOW_REPLY(reply, emotion, xp_delta=+15)
    UI-->>User: 氣泡顯示翻譯結果 + 開心動畫 + 經驗值浮動提示
```

---

### 4.4 PydanticAI 輸出契約與降級機制

利用 **PydanticAI** 的 `output_type` 直接綁定 Pydantic `BaseModel`（搭配 `deps_type=PetAgentDeps` 注入寵物狀態、資料庫與工具權限），確保每次回覆都能穩定驅動柴犬表情與動作：

```python
from typing import Literal
from pydantic import BaseModel, Field

class PetReply(BaseModel):
    reply: str = Field(description="給使用者的繁體中文自然對話回覆")
    emotion: Literal[
        "neutral", "happy", "excited", "sleepy", "tired", "curious", "proud", "worried"
    ] = "neutral"
    action: Literal["none", "nod", "bounce", "yawn", "cheer", "sweat", "eat"] = "none"
    memory_candidate: str | None = Field(
        default=None,
        description="若對話包含值得長期記住的使用者偏好，簡短記錄一句；否則為 null",
    )
```

* **自動重試與跨模型相容**：
  * Gemini / OpenAI 等支援原生 Schema 的模型自動走原生結構化輸出；若日後切換至 DeepSeek 推理模型或小參數 Ollama 本機模型，PydanticAI 可切換為 `ToolOutput` / `PromptedOutput` 模式並於驗證失敗時自動回饋重試。
* **離線與失敗降級**：當 API Key 缺失、斷網、逾時或重試仍失敗時，`AgentOrchestrator` 捕捉例外並回傳本機預設柴犬台詞（`emotion="tired"`），絕不鎖死桌面或輸入框。

---

### 4.5 工具系統介面設計（Tool Plugin Architecture）

所有本機小幫手技能統一繼承 `BaseTool` 抽象基類並註冊至 `ToolRegistry`，再透過統一轉接層綁定至 PydanticAI `Agent`（透過 `RunContext[PetAgentDeps]` 存取資料庫、設定與安全檢查），日後亦可透過 PydanticAI 原生 MCP Client 擴充外部工具：

```python
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any

class ToolRiskLevel(str, Enum):
    READ_ONLY = "read_only"          # 如查系統狀態、讀待辦、讀剪貼簿 -> 直接執行
    SAFE_WRITE = "safe_write"        # 如寫入專屬筆記檔、新增待辦/計時 -> 直接執行
    CONFIRM_REQUIRED = "confirm"     # 如啟動外部程式或開啟白名單路徑 -> 視設定確認

class BaseTool(ABC):
    name: str
    description: str
    parameters_schema: dict[str, Any]   # JSON Schema，直接轉交給 LLM Function Calling
    risk_level: ToolRiskLevel = ToolRiskLevel.READ_ONLY
    trait_category: str = "general"     # coder / scholar / organizer

    @abstractmethod
    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        """執行工具並回傳可序列化給 LLM 閱讀的結果字典"""
```

#### v0.1.5 內建工具清單（共 7 項）

| 工具名稱 | 風險等級 | 傾向類別 | 說明 |
| :--- | :--- | :--- | :--- |
| `get_clipboard` | `READ_ONLY` | `scholar` | 讀取目前剪貼簿文字（上限截斷 4000 字避免爆 Token） |
| `set_clipboard` | `SAFE_WRITE` | `scholar` | 將處理後的結果寫回剪貼簿 |
| `manage_todos` | `SAFE_WRITE` | `organizer` | 新增 / 查詢 / 標記完成 / 刪除本機待辦事項 |
| `set_timer` | `SAFE_WRITE` | `organizer` | 設定倒數提醒或番茄鐘（到時透過 EventBus 觸發 `ALERT`） |
| `get_system_stats` | `READ_ONLY` | `coder` | 透過 `psutil` 取得 CPU、RAM、磁碟與電池資訊（支援離線直查） |
| `append_note` | `SAFE_WRITE` | `scholar` | 附加時間戳筆記到指定的本機 Markdown 檔案（含路徑穿越與 symlink 防護） |
| `read_note` | `READ_ONLY` | `scholar` | 唯讀查看快速筆記最新內容（共用 `resolve_note_path()` 安全檢查） |

---

## 5. 資料模型與儲存設計

本系統採用單檔本機 **SQLite**（`data/pet.db`）儲存結構化狀態，搭配 `config.yaml` 與 `.env` 存放設定。

### 5.1 實體關聯圖（ER Diagram）

```mermaid
erDiagram
    PET_PROFILE {
        int id PK
        string name
        string species
        int level
        int xp
        int energy
        int mood
        int affinity
        int trait_coder
        int trait_scholar
        int trait_organizer
        string active_accessories_json
        datetime last_tick_at
        datetime updated_at
    }

    CONVERSATIONS {
        int id PK
        string role
        string content
        string emotion
        string tool_calls_json
        datetime created_at
    }

    MEMORIES {
        int id PK
        string category
        string content
        int importance
        bool is_active
        datetime created_at
    }

    TODOS_REMINDERS {
        int id PK
        string title
        string kind
        string status
        datetime due_at
        datetime created_at
    }

    ACTIVITY_LOGS {
        int id PK
        string event_type
        string detail
        int xp_delta
        int mood_delta
        int energy_delta
        datetime created_at
    }

    APP_SETTINGS {
        string key PK
        string value
        datetime updated_at
    }

    PET_PROFILE ||--o{ ACTIVITY_LOGS : records
```

### 5.2 設定檔結構範例（`config.yaml`）

```yaml
pet:
  name: "棉花糖"                  # 可於設定中自由改名
  species: "pomeranian"           # pomeranian（雪白繪本博美，風格 B）| shiba_inu
  scale: 1.0
  always_on_top: true
  enable_roaming: true
  quiet_hours: ["00:30", "07:30"]

llm:
  provider: "deepseek"            # gemini | deepseek | openai | alibaba | ollama | openai_compatible
  model: "deepseek-chat"          # 例：deepseek-chat / gemini-3.5-flash-lite / qwen-max / qwen2.5
  base_url: null                  # 自訂端點時填寫（如 Ollama / LM Studio / 中轉站）
  api_key_env: "DEEPSEEK_API_KEY" # 對應 .env 中的環境變數名稱（換 Gemini 時改 GEMINI_API_KEY）
  temperature: 0.7
  timeout_seconds: 20
  max_retries: 2
  max_context_turns: 12

assistant:
  notes_file: "data/quick_notes.md"
  max_clipboard_chars: 4000
  app_whitelist: {}               # 例如 {"music": "C:/.../Spotify.exe"}
  default_pomodoro_minutes: 25
  pomodoro_presets: [15, 25, 45]

sound:
  enabled: true
  muted: false
  volume: 0.7
  respect_quiet_hours: true
  quiet_hours_mode: "mute_all"    # mute_all | alerts_only
```

金鑰透過 `.env` 注入（如 `GEMINI_API_KEY=...`、`DEEPSEEK_API_KEY=...`），加入 `.gitignore` 不進版控。

---

## 6. 建議專案目錄結構

```text
Agent_1/
├── docs/
│   ├── FUNCTIONAL_REQUIREMENTS.md   # 功能需求清單
│   ├── SDD.md                       # 系統設計文件
│   └── AGENT_ORGANIZATION.md        # Agent 開發團隊組織與 System Prompts
├── assets/
│   ├── sprites/                     # 寵物精靈動畫圖檔（依狀態分資料夾或 Sprite Sheet）
│   └── sounds/                      # 輕量提示音效（番茄鐘/互動）
├── data/                            # 執行期本機資料（加入 .gitignore）
│   ├── pet.db                       # SQLite 資料庫
│   ├── quick_notes.md               # 預設快速筆記檔
│   └── ai_pet.log                   # 自動輪替執行日誌（UTF-8）
├── src/
│   └── ai_pet/
│       ├── main.py                  # 應用程式進入點（初始化 Qt + qasync + 日誌）
│       ├── config.py                # Pydantic 設定載入器
│       ├── core/
│       │   ├── event_bus.py         # 內部事件匯流排
│       │   ├── fsm.py               # 行為與動畫狀態機（含 EATING）
│       │   ├── nurturing.py         # 養成數值、衰減與升級公式
│       │   ├── scheduler.py         # 背景定時器（衰減、提醒、系統巡檢）
│       │   └── note_service.py      # Headless 筆記非同步讀取服務
│       ├── ai/
│       │   ├── model_factory.py     # PydanticAI 多模型工廠（DeepSeek/Gemini/OpenAI/Ollama）
│       │   ├── orchestrator.py      # PydanticAI Agent 協調器、結構化輸出與降級處理
│       │   ├── schemas.py           # PetReply / PetAgentDeps Pydantic 模型定義
│       │   ├── prompt.py            # 博美「棉花糖」人設與即時狀態動態 Prompt 組裝
│       │   └── memory.py            # 短期上下文與長期記憶管理
│       ├── tools/
│       │   ├── base.py              # BaseTool 抽象與 ToolRegistry
│       │   ├── clipboard_tool.py    # 剪貼簿讀寫
│       │   ├── todo_timer_tool.py   # 待辦（含刪除）與番茄鐘
│       │   ├── system_tool.py       # 系統資源監控
│       │   └── note_tool.py         # 快速筆記寫入與唯讀檢視（共用安全路徑驗證）
│       ├── storage/
│       │   ├── database.py          # SQLite WAL 連線與 Schema 管理
│       │   └── repositories.py      # 6 張資料表 CRUD 封裝（含 SettingsRepository）
│       └── ui/
│           ├── pet_window.py        # 透明置頂主視窗、畫布內微動畫與滑鼠事件
│           ├── particle_overlay.py  # 滑鼠穿透粒子特效層
│           ├── sprite_renderer.py   # 9 狀態 29 幀動畫引擎
│           ├── chat_bubble.py       # 氣泡回覆、快捷按鈕與提醒操作條
│           ├── status_panel.py      # 雙分頁狀態面板（狀態待辦＋快速筆記＋音量列）
│           ├── sound_manager.py     # 輕量音效播放與四層門控
│           └── tray.py              # MarshmallowTray 系統托盤與選單
├── tests/                           # 單元測試（養成公式、FSM、工具、DB）
├── config.yaml                      # 預設設定檔
├── .env.example                     # 環境變數範本
├── pyproject.toml                   # 套件依賴定義
└── .gitignore
```

---

## 7. 安全性、效能與容錯設計

1. **安全邊界**：
   * 嚴禁直接暴露任意 `run_shell` 工具給 LLM。
   * 筆記寫入限定於設定檔指定的資料夾內，驗證路徑防止 Path Traversal。
   * 剪貼簿內容僅於使用者明確要求時讀取，背景不監聽剪貼簿。
2. **效能最佳化**：
   * Sprite 圖片於啟動時預載並快取於記憶體，避免重複磁碟 I/O。
   * 動畫 FPS 依狀態動態調整：走路/互動 `12～15 FPS`，待機/睡覺 `4～6 FPS`。
   * 偵測到全螢幕視窗（P1）時降低刷新與暫停主動冒泡。
3. **容錯機制**：
   * LLM 呼叫設 `timeout_seconds`（預設 20 秒）與最多 1 次重試；失敗時回傳預設可愛錯誤台詞並恢復 `IDLE`，不鎖死輸入框。
   * 單輪對話限制最多連續 3 次 Tool Calling 迴圈，避免模型陷入無限呼叫工具死循環。

---

## 8. 開發階段規劃（實作路線圖）

| 階段 | 目標交付物 | 驗證方式 |
| :--- | :--- | :--- |
| **Phase 1：桌面骨架** | 透明置頂視窗、拖曳、邊界防呆、精靈動畫播放、系統托盤、右鍵選單 | 寵物可在桌面自由拖曳、閒置漫遊並正常切換基礎動畫 |
| **Phase 2：養成循環** | SQLite 初始化、數值引擎、摸頭/餵食互動、時間衰減、狀態面板 | 互動後數值正確變化，重開程式後資料完整保留 |
| **Phase 3：AI 與工具** | PydanticAI ModelFactory、AgentOrchestrator、氣泡輸入框、4 個 P0 本機工具 | 可自然語言翻譯剪貼簿、設番茄鐘、查系統資源、記筆記並獲得 XP |
| **Phase 4：記憶與打磨** | 長期記憶萃取/管理、個性傾向解鎖、全域快捷鍵、截圖問答、勿擾模式 | 日常開機常駐使用一週無明顯卡頓或崩潰 |

---

## 9. 已定案決策紀錄

* **技術棧**：Python 3.11+（開發環境 3.12）+ PySide6 + `qasync` + SQLite WAL
* **AI 框架與模型**：**PydanticAI**（`pydantic-ai-slim[google,openai]`），目前預設 DeepSeek（`deepseek-chat`），可透過 `config.yaml` 無痛切換 Google Gemini / OpenAI / Qwen / Ollama
* **寵物外型與風格**：雪白繪本風博美犬「**棉花糖**」（風格 B，淡天藍蝴蝶結，9 狀態 29 幀去背動畫）；風格 D 3D 植絨博美保留於 `assets/concepts/pomeranian_style_d_backup.jpg` 作為未來外觀皮膚備案
* **實作進度**：Phase 1–3（v0.1 MVP）、v0.1.5（`#1`、`#5`、`#6`＋吃餅乾動畫＋輪替日誌）與 **v0.2（組合 A `#13`/`#14` ＋ 組合 B `#15`/`#9`/`#10`/`#2`/`#12`）** 均已完成並通過 94 項自動化測試，後續將進入 v0.3+ 組合 C 擴展。
