"""PydanticAI Agent orchestrator, tool binding, and offline degradation (SDD §4.3-4.4)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime
import logging
from typing import Any

from pydantic_ai import Agent, BinaryContent, RunContext, Tool, UsageLimits
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings

from ai_pet.ai.memory import MemoryManager
from ai_pet.ai.model_factory import create_model
from ai_pet.ai.prompt import build_system_prompt
from ai_pet.ai.schemas import PetAgentDeps, PetReply
from ai_pet.config import AppConfig
from ai_pet.core.event_bus import (
    EventBus,
    EventName,
    FileDroppedPayload,
    RequestStatePayload,
    ScreenshotCapturedPayload,
    ShowReplyPayload,
    UserMessagePayload,
)
from ai_pet.core.file_reader import FileReadError, read_dropped_file
from ai_pet.core.fsm import PetState
from ai_pet.tools.base import BaseTool, ToolRegistry

logger = logging.getLogger(__name__)

_VALID_TRAITS = frozenset({"coder", "scholar", "organizer"})

_QUICK_ACTION_DEFAULT_PROMPTS: dict[str, str] = {
    "translate_clipboard": "請讀取目前系統剪貼簿中的文字，並幫我翻譯成自然流暢的繁體中文。",
    "summarize_clipboard": "請讀取目前系統剪貼簿中的文字，並幫我整理成重點摘要。",
    "start_pomodoro": "請幫我設定一個 25 分鐘的專注番茄鐘（kind='pomodoro'）。",
    "system_stats": "請幫我查詢目前電腦的 CPU、記憶體、硬碟與電池狀態。",
}


class AgentOrchestrator:
    """Coordinates user messages, PydanticAI agent runs, tools, memory, and nurturing."""

    def __init__(
        self,
        config: AppConfig,
        event_bus: EventBus,
        nurturing_engine: Any,
        memory_manager: MemoryManager,
        tool_registry: ToolRegistry,
        *,
        model: Model | str | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._config = config
        self._event_bus = event_bus
        self._nurturing_engine = nurturing_engine
        self._memory_manager = memory_manager
        self._tool_registry = tool_registry
        self._injected_model = model
        self._model: Model | str | None = (
            model if model is not None else create_model(config.llm)
        )
        self._clock = clock
        self._agent: Agent[PetAgentDeps, PetReply] | None = None
        self._agent_tool_signature: tuple[str, ...] = ()
        self._run_lock = asyncio.Lock()

    @property
    def model(self) -> Model | str | None:
        return self._model

    def update_config(self, config: AppConfig) -> None:
        """Apply updated AppConfig and refresh the LLM model/agent on next turn."""
        llm_changed = config.llm.model_dump() != self._config.llm.model_dump()
        self._config = config
        if llm_changed and self._injected_model is None:
            self._model = create_model(self._config.llm)
            self._agent = None
            self._agent_tool_signature = ()

    def _build_pydantic_tools(self) -> list[Tool[PetAgentDeps]]:
        """Adapt every `BaseTool` in `ToolRegistry` into a PydanticAI `Tool`."""
        bound_tools: list[Tool[PetAgentDeps]] = []
        for registered_tool in self._tool_registry.list_tools():
            bound_tools.append(self._adapt_tool(registered_tool))
        return bound_tools

    def _adapt_tool(self, tool: BaseTool) -> Tool[PetAgentDeps]:
        tool_name = tool.name
        trait_category = getattr(tool, "trait_category", "general")

        async def _executor(ctx: RunContext[PetAgentDeps], **kwargs: Any) -> dict[str, Any]:
            await self._event_bus.publish(
                EventName.REQUEST_STATE,
                RequestStatePayload(
                    state=PetState.WORKING.value,
                    reason=f"tool:{tool_name}",
                ),
            )
            ctx.deps.used_tools.append(tool_name)
            if trait_category in _VALID_TRAITS:
                ctx.deps.used_traits.append(trait_category)

            result = await self._tool_registry.execute(tool_name, **kwargs)

            if (
                tool_name == "set_clipboard"
                and result.get("ok")
                and isinstance(result.get("text"), str)
            ):
                ctx.deps.last_clipboard_output = result["text"]

            await self._event_bus.publish(
                EventName.REQUEST_STATE,
                RequestStatePayload(
                    state=PetState.THINKING.value,
                    reason=f"tool_done:{tool_name}",
                ),
            )
            return result

        return Tool.from_schema(
            function=_executor,
            name=tool_name,
            description=tool.description,
            json_schema=tool.parameters_schema,
            takes_ctx=True,
        )

    def _ensure_agent(self) -> Agent[PetAgentDeps, PetReply] | None:
        """Build or refresh the PydanticAI `Agent` when a model is available."""
        if self._model is None:
            if self._injected_model is None:
                self._model = create_model(self._config.llm)
            if self._model is None:
                return None

        current_sig = tuple(t.name for t in self._tool_registry.list_tools())
        if self._agent is not None and self._agent_tool_signature == current_sig:
            return self._agent

        agent: Agent[PetAgentDeps, PetReply] = Agent(
            self._model,
            deps_type=PetAgentDeps,
            output_type=PetReply,
            retries=max(1, int(self._config.llm.max_retries)),
            model_settings=ModelSettings(temperature=self._config.llm.temperature),
            tools=self._build_pydantic_tools(),
        )

        clock = self._clock

        @agent.system_prompt
        def _inject_shiba_persona(ctx: RunContext[PetAgentDeps]) -> str:
            now = clock() if clock is not None else None
            return build_system_prompt(ctx.deps, now=now)

        self._agent = agent
        self._agent_tool_signature = current_sig
        return self._agent

    def _build_deps(self, quick_action: str | None = None) -> PetAgentDeps:
        profile = getattr(self._nurturing_engine, "profile", None)
        try:
            memories = self._memory_manager.get_memory_summaries(limit=20)
        except Exception:
            logger.exception("Failed to load long-term memories")
            memories = []

        quiet_hours_cfg = self._config.pet.quiet_hours
        quiet_hours: tuple[str, str] = (
            (quiet_hours_cfg[0], quiet_hours_cfg[1])
            if len(quiet_hours_cfg) == 2
            else ("00:30", "07:30")
        )

        return PetAgentDeps(
            pet_name=str(getattr(profile, "name", self._config.pet.name)),
            species=str(getattr(profile, "species", self._config.pet.species)),
            level=int(getattr(profile, "level", 1)),
            xp=int(getattr(profile, "xp", 0)),
            energy=int(getattr(profile, "energy", 80)),
            mood=int(getattr(profile, "mood", 80)),
            affinity=int(getattr(profile, "affinity", 0)),
            trait_coder=int(getattr(profile, "trait_coder", 0)),
            trait_scholar=int(getattr(profile, "trait_scholar", 0)),
            trait_organizer=int(getattr(profile, "trait_organizer", 0)),
            memories=memories,
            quiet_hours=quiet_hours,
            language=str(getattr(self._config.pet, "language", "zh_TW")),
            quick_action=quick_action,
            event_bus=self._event_bus,
            config=self._config,
        )

    @staticmethod
    def _coerce_reply(output: Any) -> PetReply:
        if isinstance(output, PetReply):
            return output
        if isinstance(output, dict):
            return PetReply.model_validate(output)
        text = str(output).strip() or "嗯？我剛剛稍微恍神了一下，可以再說一次嗎？"
        return PetReply(reply=text, emotion="neutral", action="nod")

    def _offline_reply(self, reason: str, *, exc: Exception | None = None) -> PetReply:
        pet_name = self._config.pet.name
        if reason == "no_model":
            msg = (
                f"嗚…{pet_name}現在處於離線模式喔！還沒偵測到 {self._config.llm.api_key_env} 金鑰"
                "（或可改用本機 Ollama）。不過摸頭、餵食、待辦與番茄鐘都還是可以正常使用喔！"
            )
            return PetReply(reply=msg, emotion="tired", action="yawn")
        if reason == "timeout":
            msg = (
                f"呼…{pet_name}想得太久逾時了，網路或模型現在有點慢，稍後再試一次好嗎？"
            )
            return PetReply(reply=msg, emotion="tired", action="sweat")
        if reason == "usage_limit":
            msg = (
                f"嗚哇…{pet_name}剛剛查工具查到頭暈打結了！可以換個更具體的方式告訴我嗎？"
            )
            return PetReply(reply=msg, emotion="tired", action="sweat")

        if exc is not None:
            raw_err = str(exc)
            lower_err = raw_err.lower()
            status_code = getattr(exc, "status_code", None)
            if (
                status_code == 403
                or "service_disabled" in lower_err
                or "has not been used in project" in lower_err
                or "permission_denied" in lower_err
            ):
                msg = (
                    f"嗚嗚…{pet_name}被 API 擋下來了（HTTP 403 權限拒絕）："
                    f"目前金鑰所屬專案尚未啟用 {self._config.llm.provider} API，或金鑰權限不足。"
                    f"請前往供應商控制台啟用 API 後再試一次喔！"
                )
                return PetReply(reply=msg, emotion="worried", action="sweat")
            if (
                status_code == 401
                or "invalid_api_key" in lower_err
                or "api key not valid" in lower_err
                or "authentication" in type(exc).__name__.lower()
            ):
                msg = (
                    f"嗚嗚…{pet_name}驗證金鑰失敗（HTTP 401）："
                    f"請檢查 `.env` 中的 {self._config.llm.api_key_env} 是否正確有效。"
                )
                return PetReply(reply=msg, emotion="worried", action="sweat")
            if status_code == 429 or "resource_exhausted" in lower_err or "rate limit" in lower_err:
                msg = (
                    f"呼…{pet_name}遇到 API 頻率或額度上限（HTTP 429），稍等一下或換個模型再試試看喔！"
                )
                return PetReply(reply=msg, emotion="tired", action="sweat")
            if status_code == 404 or "not_found" in lower_err:
                msg = (
                    f"咦？找不到模型「{self._config.llm.model}」（HTTP 404），"
                    "請檢查 config.yaml 裡的 llm.model 設定是否正確。"
                )
                return PetReply(reply=msg, emotion="curious", action="sweat")

        msg = (
            f"嗚嗚，{pet_name}剛剛連不上大腦雲端，先休息喘口氣！等等網路恢復再陪你聊喔。"
        )
        return PetReply(reply=msg, emotion="tired", action="yawn")

    async def _offline_system_stats_reply(self) -> PetReply | None:
        """Query local hardware metrics directly when LLM is unavailable."""
        result = await self._tool_registry.execute("get_system_stats")
        if not isinstance(result, dict) or not result.get("ok"):
            return None

        pet_name = self._config.pet.name
        cpu_pct = result.get("cpu_percent")
        cpu_cnt = result.get("cpu_count")
        mem = result.get("memory") or {}
        disk = result.get("disk") or {}
        battery = result.get("battery") or {}

        lines = [f"（離線本機查詢）{pet_name}幫你看了目前的電腦狀態："]
        if isinstance(cpu_pct, (int, float)):
            core_text = f"（{cpu_cnt} 核心）" if cpu_cnt else ""
            lines.append(f"• CPU：{float(cpu_pct):.1f}%{core_text}")

        if isinstance(mem, dict) and isinstance(mem.get("percent"), (int, float)):
            used_gb = float(mem.get("used_gb", 0.0))
            total_gb = float(mem.get("total_gb", 0.0))
            lines.append(
                f"• 記憶體（RAM）：{float(mem['percent']):.1f}%（已用 {used_gb:.2f} / {total_gb:.2f} GB）"
            )

        if isinstance(disk, dict):
            disk_path = disk.get("path", "-")
            if "error" in disk:
                lines.append(f"• 磁碟（{disk_path}）：讀取失敗（{disk['error']}）")
            elif isinstance(disk.get("percent"), (int, float)):
                free_gb = float(disk.get("free_gb", 0.0))
                total_gb = float(disk.get("total_gb", 0.0))
                lines.append(
                    f"• 磁碟（{disk_path}）：已用 {float(disk['percent']):.1f}%（剩餘 {free_gb:.2f} / {total_gb:.2f} GB）"
                )

        if isinstance(battery, dict) and battery.get("present"):
            plugged = "充電中" if battery.get("power_plugged") else "未接電源"
            mins = battery.get("minutes_left")
            extra = f"，約剩 {mins} 分鐘" if isinstance(mins, int) else ""
            batt_pct = float(battery.get("percent", 0.0))
            lines.append(f"• 電池電量：{batt_pct:.1f}%（{plugged}{extra}）")
        else:
            lines.append("• 電池電量：桌面供電（無內建電池）")

        return PetReply(
            reply="\n".join(lines),
            emotion="neutral",
            action="nod",
        )

    async def _degraded_reply(
        self,
        reason: str,
        *,
        exc: Exception | None = None,
        quick_action: str | None = None,
    ) -> PetReply:
        if quick_action == "system_stats":
            local_stats = await self._offline_system_stats_reply()
            if local_stats is not None:
                return local_stats
        return self._offline_reply(reason, exc=exc)

    async def _finish_state_for_reply(self, reply: PetReply) -> None:
        if reply.emotion in ("happy", "excited", "proud"):
            target = PetState.HAPPY.value
            duration_s = 3.0
        else:
            target = PetState.SPEAKING.value
            duration_s = 4.0

        await self._event_bus.publish(
            EventName.REQUEST_STATE,
            RequestStatePayload(
                state=target,
                reason="ai_reply",
                duration_s=duration_s,
                force=True,
            ),
        )

    async def handle_user_message(
        self,
        text: str,
        quick_action: str | None = None,
    ) -> PetReply:
        """Process a user chat turn end-to-end with timeout and offline degradation."""
        async with self._run_lock:
            cleaned_text = (text or "").strip()
            if not cleaned_text and quick_action:
                cleaned_text = _QUICK_ACTION_DEFAULT_PROMPTS.get(
                    quick_action,
                    f"請幫我執行快捷任務：{quick_action}",
                )

            if not cleaned_text:
                empty_reply = PetReply(
                    reply="嗯？主人好像還沒輸入內容呢，想聊什麼或要我幫忙做什麼呢？",
                    emotion="curious",
                    action="nod",
                )
                await self._event_bus.publish(
                    EventName.SHOW_REPLY,
                    ShowReplyPayload(
                        reply=empty_reply.reply,
                        emotion=empty_reply.emotion,
                        action=empty_reply.action,
                        xp_delta=0,
                    ),
                )
                return empty_reply

            await self._event_bus.publish(EventName.AI_THINKING, None)
            await self._event_bus.publish(
                EventName.REQUEST_STATE,
                RequestStatePayload(
                    state=PetState.THINKING.value,
                    reason="user_message",
                ),
            )

            deps = self._build_deps(quick_action=quick_action)
            agent = self._ensure_agent()

            degraded = False
            reply: PetReply

            if agent is None:
                degraded = True
                reply = await self._degraded_reply("no_model", quick_action=quick_action)
            else:
                try:
                    history = self._memory_manager.build_message_history()
                except Exception:
                    logger.exception("Failed to read conversation history")
                    history = []

                try:
                    run_result = await asyncio.wait_for(
                        agent.run(
                            cleaned_text,
                            deps=deps,
                            message_history=history or None,
                            usage_limits=UsageLimits(request_limit=4),
                        ),
                        timeout=float(self._config.llm.timeout_seconds),
                    )
                    reply = self._coerce_reply(run_result.output)
                except (TimeoutError, asyncio.TimeoutError):
                    logger.warning(
                        "LLM request timed out after %ss",
                        self._config.llm.timeout_seconds,
                    )
                    degraded = True
                    reply = await self._degraded_reply("timeout", quick_action=quick_action)
                except UsageLimitExceeded:
                    logger.warning("LLM agent exceeded request_limit=4")
                    degraded = True
                    reply = await self._degraded_reply("usage_limit", quick_action=quick_action)
                except Exception as exc:
                    logger.exception("LLM agent execution failed; falling back to offline reply")
                    degraded = True
                    reply = await self._degraded_reply("error", exc=exc, quick_action=quick_action)

            xp_delta = 0
            if not degraded:
                try:
                    self._memory_manager.save_turn(
                        cleaned_text,
                        reply,
                        tool_calls=deps.used_tools,
                    )
                    if reply.memory_candidate:
                        self._memory_manager.save_memory(reply.memory_candidate)
                except Exception:
                    logger.exception("Failed to persist conversation or memory candidate")

                try:
                    if deps.used_tools:
                        unique_traits = list(dict.fromkeys(deps.used_traits))
                        _, xp_delta = await self._nurturing_engine.apply_tool_reward(
                            traits=unique_traits,
                            detail=",".join(deps.used_tools),
                        )
                    else:
                        _, xp_delta = await self._nurturing_engine.apply_ai_chat_reward(
                            detail="ai_chat",
                        )
                except Exception:
                    logger.exception("Failed to apply nurturing reward after AI reply")
                    xp_delta = 0

            clipboard_text: str | None = deps.last_clipboard_output
            if clipboard_text is None and (
                quick_action in ("translate_clipboard", "summarize_clipboard")
                or "get_clipboard" in deps.used_tools
            ):
                clipboard_text = reply.reply

            await self._finish_state_for_reply(reply)
            await self._event_bus.publish(
                EventName.SHOW_REPLY,
                ShowReplyPayload(
                    reply=reply.reply,
                    emotion=reply.emotion,
                    action=reply.action,
                    xp_delta=xp_delta,
                    clipboard_text=clipboard_text,
                ),
            )
            return reply

    def _is_english(self) -> bool:
        return str(getattr(self._config.pet, "language", "zh_TW")).strip().lower().startswith("en")

    @staticmethod
    def _is_non_vision_error(exc: Exception) -> bool:
        msg = f"{type(exc).__name__}: {exc}".lower()
        markers = (
            "vision",
            "multimodal",
            "image_url",
            "binarycontent",
            "does not support image",
            "not support image",
            "images are not supported",
            "unsupported media",
            "unsupported content",
            "invalid content type",
            "cannot process image",
        )
        return any(m in msg for m in markers)

    def _non_vision_fallback_reply(self) -> PetReply:
        pet_name = self._config.pet.name
        model_name = self._config.llm.model
        if self._is_english():
            msg = (
                f"Oops! The current model ({model_name}) does not support image input. "
                f"Please switch to a vision-capable model (such as Gemini gemini-2.5-flash or OpenAI gpt-4o-mini) "
                f"in Settings so {pet_name} can read screenshots and images!"
            )
        else:
            msg = (
                f"嗚哇…目前設定的模型（{model_name}）不支援圖片／視覺輸入喔！"
                f"請到「設定 → AI 模型」切換成支援視覺的模型（例如 Gemini gemini-2.5-flash 或 OpenAI gpt-4o-mini），"
                f"{pet_name}就能幫你看懂截圖與圖片了！"
            )
        return PetReply(reply=msg, emotion="curious", action="sweat")

    def _file_error_reply(self, exc: FileReadError) -> PetReply:
        pet_name = self._config.pet.name
        is_en = self._is_english()
        if exc.code == "unsupported":
            msg = (
                f"Hmm~ {pet_name} can't safely read this file type yet ({exc}). "
                "Try dropping .md, .txt, .py, .json, .pdf, or an image!"
                if is_en
                else f"咦？{pet_name}暫時不支援讀取這種檔案格式喔（{exc}）。可以拖入 .md、.txt、.py、.json、.pdf 或圖片檔！"
            )
        elif exc.code == "too_large":
            msg = (
                f"Whoa, that file is a bit too big for {pet_name} to carry! Please try a smaller file or use Screenshot Q&A."
                if is_en
                else f"哇，這個檔案太大了，{pet_name}搬不動啦！可以試試較小的檔案，或改用「截圖問答」喔！"
            )
        elif exc.code == "pdf_no_text":
            msg = (
                f"{pet_name} couldn't find extractable text in that PDF (it may be scanned or compressed). "
                "Try using Screenshot Q&A (Ctrl+Shift+S) on the page instead!"
                if is_en
                else f"{pet_name}從這份 PDF 裡讀不到純文字（可能是掃描檔或壓縮格式），建議直接用「截圖問答（Ctrl+Shift+S）」框選頁面讓我幫你看！"
            )
        elif exc.code == "empty":
            msg = (
                f"This file looks empty—nothing for {pet_name} to read!"
                if is_en
                else f"這個檔案好像是空的，裡面沒有文字可以讀喔！"
            )
        else:
            msg = (
                f"Sorry, {pet_name} couldn't read that file: {exc}"
                if is_en
                else f"嗚…{pet_name}沒辦法讀取這個檔案：{exc}"
            )
        return PetReply(reply=msg, emotion="curious", action="sweat")

    async def _run_multimodal_query(
        self,
        *,
        prompt_text: str,
        image_bytes: bytes,
        mime_type: str,
        user_log_text: str,
        traits: tuple[str, ...],
        detail: str,
    ) -> PetReply:
        """Run a vision-enabled PydanticAI query with graceful non-vision & offline fallbacks."""
        async with self._run_lock:
            await self._event_bus.publish(EventName.AI_THINKING, None)
            await self._event_bus.publish(
                EventName.REQUEST_STATE,
                RequestStatePayload(
                    state=PetState.THINKING.value,
                    reason=detail,
                ),
            )

            deps = self._build_deps(quick_action=detail)
            agent = self._ensure_agent()
            degraded = False
            reply: PetReply

            if agent is None:
                degraded = True
                reply = self._offline_reply("no_model")
            else:
                try:
                    history = self._memory_manager.build_message_history()
                except Exception:
                    logger.exception("Failed to read conversation history")
                    history = []

                user_input: list[Any] = [
                    prompt_text,
                    BinaryContent(data=image_bytes, media_type=mime_type or "image/png"),
                ]
                try:
                    run_result = await asyncio.wait_for(
                        agent.run(
                            user_input,
                            deps=deps,
                            message_history=history or None,
                            usage_limits=UsageLimits(request_limit=4),
                        ),
                        timeout=float(self._config.llm.timeout_seconds),
                    )
                    reply = self._coerce_reply(run_result.output)
                except (TimeoutError, asyncio.TimeoutError):
                    degraded = True
                    reply = self._offline_reply("timeout")
                except UsageLimitExceeded:
                    degraded = True
                    reply = self._offline_reply("usage_limit")
                except Exception as exc:
                    degraded = True
                    if self._is_non_vision_error(exc):
                        logger.warning("Current model rejected multimodal image input: %s", exc)
                        reply = self._non_vision_fallback_reply()
                    else:
                        logger.exception("Multimodal LLM run failed")
                        reply = self._offline_reply("error", exc=exc)

            xp_delta = 0
            if not degraded:
                try:
                    self._memory_manager.save_turn(user_log_text, reply, tool_calls=deps.used_tools)
                    if reply.memory_candidate:
                        self._memory_manager.save_memory(reply.memory_candidate)
                except Exception:
                    logger.exception("Failed to persist multimodal conversation turn")

                try:
                    merged_traits = list(dict.fromkeys([*traits, *deps.used_traits]))
                    _, xp_delta = await self._nurturing_engine.apply_tool_reward(
                        traits=merged_traits,
                        detail=detail,
                    )
                except Exception:
                    logger.exception("Failed to apply multimodal nurturing reward")
                    xp_delta = 0

            await self._finish_state_for_reply(reply)
            await self._event_bus.publish(
                EventName.SHOW_REPLY,
                ShowReplyPayload(
                    reply=reply.reply,
                    emotion=reply.emotion,
                    action=reply.action,
                    xp_delta=xp_delta,
                ),
            )
            return reply

    async def handle_file_dropped(self, file_path: str) -> PetReply:
        """Read a user-dropped local file safely and summarize/explain it."""
        try:
            doc = read_dropped_file(file_path)
        except FileReadError as exc:
            reply = self._file_error_reply(exc)
            await self._event_bus.publish(
                EventName.SHOW_REPLY,
                ShowReplyPayload(
                    reply=reply.reply,
                    emotion=reply.emotion,
                    action=reply.action,
                    xp_delta=0,
                ),
            )
            return reply

        is_en = self._is_english()
        if doc.kind == "image":
            prompt = (
                f"The user dropped an image file named `{doc.file_name}`. "
                "Please describe what you see, highlight key text/errors/diagrams if any, and give a concise helpful explanation."
                if is_en
                else f"主人剛拖了一個圖片檔 `{doc.file_name}` 給你。請仔細看圖中的內容（若有錯誤訊息、外文或圖表請重點解析），用精簡清楚的方式幫主人解讀！"
            )
            return await self._run_multimodal_query(
                prompt_text=prompt,
                image_bytes=doc.image_bytes,
                mime_type=doc.mime_type,
                user_log_text=f"[Image Dropped: {doc.file_name}]",
                traits=("scholar",),
                detail="file_image_qa",
            )

        trunc_note = (
            " (Note: content was truncated to 12,000 characters.)"
            if doc.truncated and is_en
            else ("（註：檔案較長，僅擷取前 12,000 字元。）" if doc.truncated else "")
        )
        if doc.kind == "code":
            prompt = (
                f"The user dropped a code file `{doc.file_name}`.{trunc_note}\n"
                f"Please briefly explain what this code does, its key structure, and any notable issues or improvements:\n\n"
                f"```\n{doc.text_content}\n```"
                if is_en
                else f"主人剛拖了一個程式碼檔案 `{doc.file_name}` 給你。{trunc_note}\n"
                f"請精簡說明這段程式的主要功能、關鍵結構，以及值得注意的細節或改善建議：\n\n"
                f"```\n{doc.text_content}\n```"
            )
            reward_traits = ("coder",)
        else:
            prompt = (
                f"The user dropped a document `{doc.file_name}`.{trunc_note}\n"
                f"Please summarize the key points clearly in concise bullet points:\n\n"
                f"{doc.text_content}"
                if is_en
                else f"主人剛拖了一份文件 `{doc.file_name}` 給你。{trunc_note}\n"
                f"請用精簡條列的方式幫主人摘要核心重點：\n\n"
                f"{doc.text_content}"
            )
            reward_traits = ("scholar",)

        async with self._run_lock:
            await self._event_bus.publish(EventName.AI_THINKING, None)
            await self._event_bus.publish(
                EventName.REQUEST_STATE,
                RequestStatePayload(state=PetState.THINKING.value, reason="file_dropped"),
            )
            deps = self._build_deps(quick_action="file_dropped")
            agent = self._ensure_agent()
            degraded = False
            reply: PetReply

            if agent is None:
                degraded = True
                reply = self._offline_reply("no_model")
            else:
                try:
                    history = self._memory_manager.build_message_history()
                except Exception:
                    history = []
                try:
                    run_result = await asyncio.wait_for(
                        agent.run(
                            prompt,
                            deps=deps,
                            message_history=history or None,
                            usage_limits=UsageLimits(request_limit=4),
                        ),
                        timeout=float(self._config.llm.timeout_seconds),
                    )
                    reply = self._coerce_reply(run_result.output)
                except (TimeoutError, asyncio.TimeoutError):
                    degraded = True
                    reply = self._offline_reply("timeout")
                except UsageLimitExceeded:
                    degraded = True
                    reply = self._offline_reply("usage_limit")
                except Exception as exc:
                    logger.exception("File drop LLM run failed")
                    degraded = True
                    reply = self._offline_reply("error", exc=exc)

            xp_delta = 0
            if not degraded:
                try:
                    self._memory_manager.save_turn(
                        f"[File Dropped: {doc.file_name}]",
                        reply,
                        tool_calls=deps.used_tools,
                    )
                    if reply.memory_candidate:
                        self._memory_manager.save_memory(reply.memory_candidate)
                except Exception:
                    logger.exception("Failed to save file-drop conversation turn")

                try:
                    merged_traits = list(dict.fromkeys([*reward_traits, *deps.used_traits]))
                    _, xp_delta = await self._nurturing_engine.apply_tool_reward(
                        traits=merged_traits,
                        detail=f"file_drop:{doc.extension}",
                    )
                except Exception:
                    xp_delta = 0

            await self._finish_state_for_reply(reply)
            await self._event_bus.publish(
                EventName.SHOW_REPLY,
                ShowReplyPayload(
                    reply=reply.reply,
                    emotion=reply.emotion,
                    action=reply.action,
                    xp_delta=xp_delta,
                ),
            )
            return reply

    async def handle_screenshot_captured(self, payload: ScreenshotCapturedPayload) -> PetReply:
        """Analyze a user-selected screen snip via a vision-capable model."""
        if not payload.image_bytes:
            msg = (
                "Oops, the screenshot looks empty. Please try snipping again!"
                if self._is_english()
                else "咦？截圖好像是空的呢，可以再框選一次嗎？"
            )
            reply = PetReply(reply=msg, emotion="curious", action="sweat")
            await self._event_bus.publish(
                EventName.SHOW_REPLY,
                ShowReplyPayload(
                    reply=reply.reply,
                    emotion=reply.emotion,
                    action=reply.action,
                    xp_delta=0,
                ),
            )
            return reply

        custom_prompt = (payload.prompt or "").strip()
        if custom_prompt:
            prompt = custom_prompt
        elif self._is_english():
            prompt = (
                "The user selected this screen region for Q&A. "
                "If it shows an error or code, diagnose it and suggest a fix; "
                "if it shows foreign text, translate and explain it; "
                "if it shows a chart or UI, summarize the key insights concisely."
            )
        else:
            prompt = (
                "主人剛框選了這塊螢幕截圖想問你問題！"
                "如果圖裡是報錯訊息或程式碼，請精準解釋原因與修復方式；"
                "如果是外文內容，請自然翻譯並整理重點；"
                "如果是圖表或介面，請幫主人精簡摘要核心資訊！"
            )

        return await self._run_multimodal_query(
            prompt_text=prompt,
            image_bytes=payload.image_bytes,
            mime_type=payload.mime_type or "image/png",
            user_log_text=f"[Screenshot Q&A {payload.width}x{payload.height}]",
            traits=("scholar", "coder"),
            detail="screenshot_qa",
        )

    def register_handlers(self) -> list[Callable[[], None]]:
        """Subscribe orchestrator handlers on the EventBus."""

        async def _on_user_message(payload: Any) -> None:
            if isinstance(payload, UserMessagePayload):
                text = payload.text
                quick_action = payload.quick_action
            elif isinstance(payload, dict):
                text = str(payload.get("text", ""))
                quick_action = payload.get("quick_action")
            elif isinstance(payload, str):
                text = payload
                quick_action = None
            else:
                logger.warning("Ignoring invalid USER_MESSAGE payload: %r", payload)
                return

            await self.handle_user_message(text=text, quick_action=quick_action)

        async def _on_file_dropped(payload: Any) -> None:
            if isinstance(payload, FileDroppedPayload):
                file_path = payload.file_path
            elif isinstance(payload, dict):
                file_path = str(payload.get("file_path", ""))
            elif isinstance(payload, str):
                file_path = payload
            else:
                return
            if file_path.strip():
                await self.handle_file_dropped(file_path.strip())

        async def _on_screenshot_captured(payload: Any) -> None:
            if isinstance(payload, ScreenshotCapturedPayload):
                await self.handle_screenshot_captured(payload)

        return [
            self._event_bus.subscribe(EventName.USER_MESSAGE, _on_user_message),
            self._event_bus.subscribe(EventName.FILE_DROPPED, _on_file_dropped),
            self._event_bus.subscribe(EventName.SCREENSHOT_CAPTURED, _on_screenshot_captured),
        ]


__all__ = [
    "AgentOrchestrator",
]
