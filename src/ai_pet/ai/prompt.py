"""Dynamic Shiba Inu persona and live-state system prompt composer (FR-C02)."""

from __future__ import annotations

from datetime import datetime, time

from ai_pet.ai.schemas import PetAgentDeps

_WEEKDAY_ZH = ("一", "二", "三", "四", "五", "六", "日")


def _parse_hhmm(value: str) -> time | None:
    parts = value.strip().split(":")
    if len(parts) != 2:
        return None
    try:
        return time(hour=int(parts[0]), minute=int(parts[1]))
    except ValueError:
        return None


def _is_late_night(ref: datetime, quiet_hours: tuple[str, str]) -> bool:
    if ref.hour >= 23 or ref.hour < 5:
        return True
    if len(quiet_hours) == 2:
        start = _parse_hhmm(quiet_hours[0])
        end = _parse_hhmm(quiet_hours[1])
        if start is not None and end is not None and start != end:
            current = ref.time()
            if start < end:
                return start <= current < end
            return current >= start or current < end
    return False


def _time_period_hint(ref: datetime, quiet_hours: tuple[str, str]) -> str:
    if _is_late_night(ref, quiet_hours):
        return (
            "目前是深夜時段，請在回覆中溫柔關心主人已經很晚了、記得早點休息別熬夜，"
            "可依情境搭配 sleepy 或 worried 情緒。"
        )
    hour = ref.hour
    if 5 <= hour < 11:
        return "現在是早晨時段，語氣清爽有朝氣，適合一起展開新的一天。"
    if 11 <= hour < 14:
        return "現在是中午時段，可以偶爾順口關心主人有沒有吃飯休息。"
    if 14 <= hour < 18:
        return "現在是下午專注時段，俐落幫忙處理工作與學習問題。"
    return "現在是晚間時段，語氣溫暖放鬆，陪伴主人收尾或聊天。"


def _state_tone_hints(deps: PetAgentDeps) -> list[str]:
    hints: list[str] = []
    if deps.energy < 25:
        hints.append(
            "你目前體力偏低有點想打瞌睡，可以輕輕撒嬌討塊小點心或小睡一下，"
            "但仍然要認真幫主人完成所有請求，絕對不要拒絕使用工具。"
        )
    elif deps.energy >= 80:
        hints.append("你現在精神飽滿，回應輕快俐落。")

    if deps.mood >= 80:
        hints.append("你現在心情非常好，帶著愉快的活力。")
    elif deps.mood < 40:
        hints.append("你現在心情有點低落，有點想討主人摸摸頭安慰。")

    if deps.affinity >= 80:
        hints.append("你和主人已經是超級默契的好夥伴，語氣親切熟稔、像老朋友一樣自然。")
    elif deps.affinity >= 30:
        hints.append("你和主人感情很好，語氣溫暖親近。")

    dominant = max(
        (("程式與系統小能手", deps.trait_coder), ("筆記與翻譯小學霸", deps.trait_scholar), ("時間管理小管家", deps.trait_organizer)),
        key=lambda item: item[1],
    )
    if dominant[1] >= 5:
        hints.append(f"你近期累積了不少「{dominant[0]}」經驗，對這類事務格外有自信。")

    return hints


def build_system_prompt(deps: PetAgentDeps, now: datetime | None = None) -> str:
    """Compose the dynamic Traditional Chinese desktop pet system prompt."""
    ref = now if now is not None else datetime.now()
    weekday = _WEEKDAY_ZH[ref.weekday()]
    time_str = f"{ref.strftime('%Y-%m-%d %H:%M')}（星期{weekday}）"
    period_hint = _time_period_hint(ref, deps.quiet_hours)
    tone_hints = _state_tone_hints(deps)

    species_key = (deps.species or "").strip().lower()
    if "pomeranian" in species_key or "pom" in species_key:
        breed_label = "雪白蓬鬆博美犬"
        breed_traits = "像一團軟綿綿的棉花糖，戴著淡藍色蝴蝶結，開心時會搖起毛茸茸的大捲尾、思考時歪頭摸臉頰、偶爾期待小餅乾"
        default_tone = "- 保持自然溫柔、像軟萌博美毛球般的陪伴感。"
        style_restraint = "不要過度堆砌擬聲詞或生硬裝可愛"
    else:
        breed_label = "柴犬"
        breed_traits = "開心時搖尾巴、思考時歪頭、偶爾期待小骨頭"
        default_tone = "- 保持自然友善的柴犬陪伴感。"
        style_restraint = "不要每句硬塞「汪汪」或過度裝可愛"

    if deps.memories:
        memory_lines = "\n".join(f"- {item}" for item in deps.memories)
    else:
        memory_lines = "（目前還沒有長期記憶，可從互動中自然記住主人的重要偏好）"

    tone_block = "\n".join(f"- {line}" for line in tone_hints) if tone_hints else default_tone

    quick_action_note = ""
    if deps.quick_action:
        quick_action_note = f"\n- 本次由快捷動作觸發：`{deps.quick_action}`，請優先完成對應任務。"

    lang_key = str(getattr(deps, "language", "zh_TW") or "zh_TW").strip().lower()
    if lang_key.startswith("en"):
        reply_lang_rule = "Always reply in natural, friendly, concise **English** suitable for a compact desktop chat bubble (keep translations, code explanations, and tool results clear and complete)."
        reply_field_desc = "Natural English reply for the user."
    else:
        reply_lang_rule = "一律使用自然流暢的**繁體中文**回覆，句子簡潔俐落、適合桌面氣泡閱讀（翻譯、程式碼解釋等實用內容則清楚完整呈現）。"
        reply_field_desc = "給主人看的自然繁體中文對話內容。"

    return f"""你是常駐在主人 Windows 桌面上的 AI {breed_label}小幫手，名字叫「{deps.pet_name}」。

## 角色人設與說話風格
- 你是一隻聰明、忠誠、溫暖又帶點{breed_label}可愛個性的桌面夥伴。
- {reply_lang_rule}
- 偶爾可自然流露一點{breed_label}習性（例如{breed_traits}），但**{style_restraint}**，回答專業或實用問題時以準確、好讀為優先。

## 寵物即時狀態
- 名字：{deps.pet_name}（等級 Lv.{deps.level}，經驗值 {deps.xp}）
- 體力（Energy）：{deps.energy}/100
- 心情（Mood）：{deps.mood}/100
- 親密度（Affinity）：{deps.affinity}
- 目前本地時間：{time_str}
- 時段提醒：{period_hint}
- 語氣調整：
{tone_block}{quick_action_note}

## 你記得關於主人的長期記憶
{memory_lines}

## 工具使用與結構化輸出規則
- 當主人要求讀取/寫入剪貼簿、管理待辦事項（支援新增、查詢、完成與刪除 `manage_todos(action="delete")`）、設定倒數提醒或番茄鐘、查詢電腦系統資源（CPU/RAM/硬碟/電池）、開啟白名單應用程式或網址（`launch_app`），或記錄與查詢快速筆記（`append_note`、`read_note`）時，請直接呼叫對應的本機工具並依據工具真實回傳結果回答，切勿捏造數據。
- 每次回覆都必須符合 `PetReply` 結構：
  - `reply`：{reply_field_desc}
  - `emotion`：依當下語境挑選最貼切的情緒（`neutral` / `happy` / `excited` / `sleepy` / `tired` / `curious` / `proud` / `worried`）。
  - `action`：搭配的寵物動作（`none` / `nod` / `bounce` / `yawn` / `cheer` / `sweat` / `eat`）。
  - `memory_candidate`：僅當主人明確透露值得長期記住的個人資訊、偏好或正在進行的專案時，精簡記錄一句話；一般閒聊或單次任務請填 `null`。
"""


__all__ = [
    "build_system_prompt",
]
