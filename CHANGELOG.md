# Changelog

All notable changes to **Marshmallow Desktop AI Pet (`marshmallow-ai-pet`)** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Default English [README.md](README.md) with language switcher to Traditional Chinese [README.zh-TW.md](README.zh-TW.md).

## [0.2.0] - 2026-12-05

### Added
- **Windows 全螢幕自動免打擾（`#13`）**：透過 Win32 `SHQueryUserNotificationState` 與前景視窗偵測自動進入免打擾並可暫時隱藏寵物視窗，離開全螢幕自動恢復，不覆蓋使用者手動勿擾設定。
- **Windows 全域快捷鍵喚醒（`#14`）**：透過 Win32 `RegisterHotKey` 與 Qt 原生事件過濾器，支援全域快捷鍵 `Ctrl+Shift+Space`（開啟對話氣泡）與 `Ctrl+Shift+T`（開啟伴侶狀態面板）。
- **圖形化偏好設定視窗（`#12`）**：4 分頁設定介面（外觀與作息、AI 模型、小幫手與快捷鍵、音效與免打擾），免手改 `config.yaml` 即可即時套用並原子保存；API Key 僅顯示環境變數偵測狀態，不回顯或寫出金鑰明文。
- **長期記憶管理面板（`#9`）**：伴侶狀態面板新增第 3 分頁「長期記憶」，支援關鍵字搜尋、手動新增、修改分類／重要度與刪除。
- **系統狀態與久坐主動關懷（`#10`）**：CPU/記憶體連續偏高（附 15 分鐘冷卻）與連續工作滿 60 分鐘自動溫柔提醒，全程遵守勿擾模式、全螢幕免打擾與夜間安靜時段。
- **白名單安全啟動器（`#2`）**：新增第 8 項本機工具 `launch_app`，嚴格僅允許以別名啟動 `config.yaml` 中預先配置的 `http(s)://` 網址或本機既有路徑。
- **SQLite Schema 版本遷移與冷卻持久化（`#15`）**：導入 `PRAGMA user_version = 2` 冪等遷移、摸頭／餵食冷卻跨重啟保存、寵物改名同步，以及 UTF-8 輪替日誌 `data/ai_pet.log`。
- **開源專案基礎建設**：新增 `LICENSE`（MIT）、`README.md`、`CHANGELOG.md`、`.gitattributes` 與 GitHub Actions CI（自動執行 94 項 Mock 測試）。

## [0.1.5] - 2026-12-05

### Added
- **博美犬「棉花糖」形象升級**：9 狀態 29 幀去背繪本風精靈動畫（新增 4 幀 `eating` 吃小餅乾動畫）與淡天藍奶油白配色主題。
- **畫布內微動畫與滑鼠穿透粒子特效**：依回覆動作觸發 `nod`、`bounce`、`cheer`、`yawn`、`sweat`、`eat` 與愛心／星星／餅乾碎屑粒子。
- **6 組輕量 CC0 療癒音效與四層門控**：撫摸、餵餅乾、番茄鐘開始／完成、提醒與升級音效，支援狀態面板音量滑桿、托盤靜音與勿擾／夜間靜音持久化。
- **效率與筆記互動升級**：對話氣泡 3 顆快捷直達鈕與提醒「完成／延後 10 分鐘」操作條、狀態面板自訂分鐘數番茄鐘與即時倒數、「快速筆記」閱讀分頁、`read_note` 唯讀工具與 `manage_todos` 刪除功能。

### Fixed
- 修正離線狀態下「查詢系統狀態」快捷按鈕改走本機直查，並強化 HTTP 401/403/404/429 錯誤診斷提示。
- 確保延後番茄鐘強制轉為一般提醒，避免重複發放 `+40 XP`。

## [0.1.0] - 2026-12-04

### Added
- 初版 MVP 完整架構：PySide6 無邊框透明置頂桌寵、多螢幕邊界防呆、優先權有限狀態機（`BehaviorFSM`）、非同步 `EventBus`、`NurturingEngine` 養成與離線衰減、背景排程器（`Scheduler`）、SQLite WAL 儲存層。
- PydanticAI 多模型工廠（支援 Google Gemini、DeepSeek、OpenAI、阿里雲 Qwen、本機 Ollama 與 OpenAI 相容端點）與結構化輸出 `PetReply`。
- 6 項基礎安全本機工具（剪貼簿讀寫、待辦管理、計時器／番茄鐘、系統資源監控、快速筆記寫入）與 `pytest` 無頭自動化測試套件。
