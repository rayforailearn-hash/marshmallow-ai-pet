"""Phase 3 tests for model_factory, safe local tools, MemoryManager, prompt, and AgentOrchestrator.

All LLM tests strictly use PydanticAI `TestModel` / `FunctionModel` — ZERO live paid API calls.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.models.test import TestModel
import pytest

from ai_pet.ai.memory import MemoryManager
from ai_pet.ai.model_factory import create_model
from ai_pet.ai.orchestrator import AgentOrchestrator
from ai_pet.ai.prompt import build_system_prompt
from ai_pet.ai.schemas import PetAgentDeps, PetReply
from ai_pet.config import LLMSettings
from ai_pet.core.event_bus import (
    EventBus,
    EventName,
    PomodoroPayload,
    RequestStatePayload,
    ShowReplyPayload,
    TodosUpdatedPayload,
    UserMessagePayload,
)
from ai_pet.core.fsm import PetState
from ai_pet.core.nurturing import NurturingEngine
from ai_pet.storage.database import Database
from ai_pet.storage.repositories import (
    ActivityLogRepository,
    ConversationRepository,
    MemoryRepository,
    PetProfileRepository,
    TodoRepository,
)
from ai_pet.tools.base import ToolRegistry
from ai_pet.tools.clipboard_tool import GetClipboardTool, SetClipboardTool
from ai_pet.tools.note_tool import AppendNoteTool
from ai_pet.tools.system_tool import GetSystemStatsTool
from ai_pet.tools.todo_timer_tool import ManageTodosTool, SetTimerTool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _clear_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "ALIBABA_API_KEY",
        "DASHSCOPE_API_KEY",
        "OLLAMA_BASE_URL",
        "CUSTOM_LLM_KEY",
    ):
        monkeypatch.delenv(var, raising=False)


def _has_tool_return(messages: list[ModelMessage], tool_name: str | None = None) -> bool:
    for msg in messages:
        if isinstance(msg, ModelRequest):
            for part in msg.parts:
                if isinstance(part, ToolReturnPart):
                    if tool_name is None or part.tool_name == tool_name:
                        return True
    return False


def _output_tool_name(info: AgentInfo) -> str:
    assert info.output_tools, "Expected structured output tool (PetReply) in AgentInfo"
    return info.output_tools[0].name


def _build_orchestrator_env(
    make_config,
    tmp_path: Path,
    *,
    model: Any = None,
    llm_overrides: dict[str, Any] | None = None,
    clipboard_initial: str = "Hello Shiba world!",
    clock: datetime | None = None,
) -> dict[str, Any]:
    db = Database(":memory:")
    db.initialize()
    bus = EventBus()
    profile_repo = PetProfileRepository(db)
    conv_repo = ConversationRepository(db)
    mem_repo = MemoryRepository(db)
    todo_repo = TodoRepository(db)
    activity_repo = ActivityLogRepository(db)

    cfg = make_config(
        llm=llm_overrides or {},
        assistant={
            "notes_file": str(tmp_path / "notes" / "quick_notes.md"),
            "max_clipboard_chars": 200,
        },
    )

    nurturing = NurturingEngine(profile_repo, activity_repo, bus, pet_name=cfg.pet.name)
    memory = MemoryManager(conv_repo, mem_repo, max_context_turns=cfg.llm.max_context_turns)

    clip_state = {"text": clipboard_initial}

    def _read_clip() -> str:
        return clip_state["text"]

    def _write_clip(val: str) -> None:
        clip_state["text"] = val

    registry = ToolRegistry()
    registry.register(GetClipboardTool(max_chars=cfg.assistant.max_clipboard_chars, reader=_read_clip))
    registry.register(SetClipboardTool(writer=_write_clip))
    registry.register(ManageTodosTool(todo_repo, bus))
    registry.register(SetTimerTool(todo_repo, bus, clock=(lambda: clock) if clock else None))
    registry.register(GetSystemStatsTool(cpu_sample_interval=0.0))
    registry.register(
        AppendNoteTool(
            notes_file=cfg.assistant.notes_file,
            clock=(lambda: clock) if clock else None,
        )
    )

    orchestrator = AgentOrchestrator(
        cfg,
        bus,
        nurturing,
        memory,
        registry,
        model=model,
        clock=(lambda: clock) if clock else None,
    )

    return {
        "db": db,
        "bus": bus,
        "config": cfg,
        "nurturing": nurturing,
        "memory": memory,
        "todo_repo": todo_repo,
        "activity_repo": activity_repo,
        "registry": registry,
        "orchestrator": orchestrator,
        "clip_state": clip_state,
    }


# ---------------------------------------------------------------------------
# 1. model_factory.py tests
# ---------------------------------------------------------------------------


def test_model_factory_all_providers_and_missing_key_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_llm_env(monkeypatch)

    # Cloud providers return None gracefully when API key is missing or whitespace
    for provider, env_var, model_name in (
        ("gemini", "GEMINI_API_KEY", "gemini-2.5-flash"),
        ("deepseek", "DEEPSEEK_API_KEY", "deepseek-chat"),
        ("openai", "OPENAI_API_KEY", "gpt-4o-mini"),
        ("alibaba", "DASHSCOPE_API_KEY", "qwen-plus"),
    ):
        llm_missing = LLMSettings(provider=provider, model=model_name, api_key_env=env_var)
        assert create_model(llm_missing) is None

        monkeypatch.setenv(env_var, "   ")
        assert create_model(llm_missing) is None

    # Gemini with key -> GoogleModel
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    gemini_model = create_model(
        LLMSettings(provider="gemini", model="gemini-2.5-flash", api_key_env="GEMINI_API_KEY")
    )
    assert isinstance(gemini_model, GoogleModel)
    assert gemini_model.model_name == "gemini-2.5-flash"

    # DeepSeek with key -> OpenAIChatModel
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake-deepseek-key")
    deepseek_model = create_model(
        LLMSettings(provider="deepseek", model="deepseek-chat", api_key_env="DEEPSEEK_API_KEY")
    )
    assert isinstance(deepseek_model, OpenAIChatModel)
    assert deepseek_model.model_name == "deepseek-chat"

    # OpenAI with key -> OpenAIChatModel
    monkeypatch.setenv("OPENAI_API_KEY", "fake-openai-key")
    openai_model = create_model(
        LLMSettings(provider="openai", model="gpt-4o-mini", api_key_env="OPENAI_API_KEY")
    )
    assert isinstance(openai_model, OpenAIChatModel)
    assert openai_model.model_name == "gpt-4o-mini"

    # Alibaba (Qwen) with key -> OpenAIChatModel
    monkeypatch.setenv("DASHSCOPE_API_KEY", "fake-qwen-key")
    alibaba_model = create_model(
        LLMSettings(provider="alibaba", model="qwen-plus", api_key_env="DASHSCOPE_API_KEY")
    )
    assert isinstance(alibaba_model, OpenAIChatModel)
    assert alibaba_model.model_name == "qwen-plus"

    # Ollama works WITHOUT any API key (uses default base_url or OLLAMA_BASE_URL)
    _clear_llm_env(monkeypatch)
    ollama_model = create_model(
        LLMSettings(provider="ollama", model="qwen2.5:7b", api_key_env="UNUSED_KEY")
    )
    assert isinstance(ollama_model, OpenAIChatModel)
    assert ollama_model.model_name == "qwen2.5:7b"

    # openai_compatible requires base_url; returns None without it, OpenAIChatModel with it
    compat_no_url = LLMSettings(
        provider="openai_compatible",
        model="local-llm",
        base_url=None,
        api_key_env="CUSTOM_LLM_KEY",
    )
    assert create_model(compat_no_url) is None

    monkeypatch.setenv("CUSTOM_LLM_KEY", "fake-custom-key")
    compat_with_url = LLMSettings(
        provider="openai_compatible",
        model="local-llm",
        base_url="http://127.0.0.1:8000/v1",
        api_key_env="CUSTOM_LLM_KEY",
    )
    compat_model = create_model(compat_with_url)
    assert isinstance(compat_model, OpenAIChatModel)
    assert compat_model.model_name == "local-llm"


# ---------------------------------------------------------------------------
# 2. AppendNoteTool security & Markdown tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_append_note_tool_writes_markdown_and_blocks_path_traversal(tmp_path: Path) -> None:
    notes_dir = tmp_path / "safe_notes"
    default_file = notes_dir / "quick_notes.md"
    fixed_time = datetime(2026, 12, 4, 15, 30, 45)
    tool = AppendNoteTool(notes_file=default_file, clock=lambda: fixed_time)

    # Empty content rejected
    res_empty = await tool.execute(content="   ")
    assert res_empty["ok"] is False
    assert not default_file.exists()

    # Normal write without title
    res1 = await tool.execute(content="記得買柴犬零食")
    assert res1["ok"] is True
    assert res1["timestamp"] == "2026-12-04 15:30:45"
    assert default_file.is_file()

    # Normal write with title (appends, does not overwrite)
    res2 = await tool.execute(content="確認 Phase 3 測試覆蓋率", title="開發靈感")
    assert res2["ok"] is True
    text = default_file.read_text(encoding="utf-8")
    assert "- **[2026-12-04 15:30:45]** 記得買柴犬零食" in text
    assert "## [2026-12-04 15:30:45] 開發靈感" in text
    assert "確認 Phase 3 測試覆蓋率" in text

    # Valid relative subdirectory inside allowed_dir succeeds
    res_sub = await tool.execute(content="子目錄筆記", filename="daily/2026-12-04.md")
    assert res_sub["ok"] is True
    sub_file = notes_dir / "daily" / "2026-12-04.md"
    assert sub_file.is_file()
    assert "子目錄筆記" in sub_file.read_text(encoding="utf-8")

    # Path traversal & unsafe targets MUST be blocked with NO files created outside notes_dir
    outside_target = tmp_path / "secret.md"
    abs_target = tmp_path / "abs_escape.md"
    attack_filenames = [
        "../secret.md",
        "sub/../../secret.md",
        "..\\secret.md",
        str(abs_target),
        "/etc/passwd",
        "C:\\Windows\\system32\\evil.md",
        "note\x00.md",
        "../\x00evil.md",
        ".",
    ]
    for bad_name in attack_filenames:
        res_bad = await tool.execute(content="should not write", filename=bad_name)
        assert res_bad["ok"] is False, f"Expected path attack {bad_name!r} to be blocked"

    assert not outside_target.exists()
    assert not abs_target.exists()


# ---------------------------------------------------------------------------
# 3. GetClipboardTool & SetClipboardTool tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_clipboard_tools_empty_truncation_and_callbacks() -> None:
    buffer = {"text": ""}

    # Empty clipboard
    get_tool = GetClipboardTool(max_chars=50, reader=lambda: buffer["text"])
    res_empty = await get_tool.execute()
    assert res_empty["ok"] is True
    assert res_empty["empty"] is True
    assert res_empty["text"] == ""
    assert res_empty["truncated"] is False

    # None reader return also treated as empty
    get_none = GetClipboardTool(max_chars=50, reader=lambda: None)
    res_none = await get_none.execute()
    assert res_none["ok"] is True
    assert res_none["empty"] is True

    # SetClipboardTool writes via injected callback & rejects non-string
    set_tool = SetClipboardTool(writer=lambda value: buffer.__setitem__("text", value))
    assert (await set_tool.execute(text=None))["ok"] is False
    assert (await set_tool.execute(text=12345))["ok"] is False

    long_text = "A" * 120
    res_set = await set_tool.execute(text=long_text)
    assert res_set["ok"] is True
    assert res_set["written_chars"] == 120
    assert buffer["text"] == long_text

    # Overlong clipboard text truncated cleanly to max_chars
    res_trunc = await get_tool.execute()
    assert res_trunc["ok"] is True
    assert res_trunc["empty"] is False
    assert res_trunc["truncated"] is True
    assert res_trunc["original_length"] == 120
    assert res_trunc["returned_length"] == 50
    assert res_trunc["text"] == "A" * 50

    # Async callbacks also supported
    async def _async_reader() -> str:
        return "async clip"

    async def _async_writer(value: str) -> None:
        buffer["text"] = value

    assert (await GetClipboardTool(max_chars=50, reader=_async_reader).execute())["text"] == "async clip"
    assert (await SetClipboardTool(writer=_async_writer).execute(text="written async"))["ok"] is True
    assert buffer["text"] == "written async"


# ---------------------------------------------------------------------------
# 4. ManageTodosTool & SetTimerTool tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_manage_todos_and_set_timer_tools_publish_events() -> None:
    db = Database(":memory:")
    db.initialize()
    bus = EventBus()
    todo_repo = TodoRepository(db)

    todo_events: list[TodosUpdatedPayload] = []
    pomo_events: list[PomodoroPayload] = []
    bus.subscribe(EventName.TODOS_UPDATED, todo_events.append)
    bus.subscribe(EventName.POMODORO_STARTED, pomo_events.append)

    fixed_now = datetime(2026, 12, 4, 14, 0, 0)
    manage_tool = ManageTodosTool(todo_repo, bus)
    timer_tool = SetTimerTool(todo_repo, bus, clock=lambda: fixed_now)

    try:
        # ManageTodosTool: add, list, complete + validation
        assert (await manage_tool.execute(action="add", title="   "))["ok"] is False
        assert (await manage_tool.execute(action="invalid"))["ok"] is False
        assert (await manage_tool.execute(action="complete", todo_id=None))["ok"] is False
        assert (await manage_tool.execute(action="complete", todo_id=9999))["ok"] is False

        added = await manage_tool.execute(action="add", title="檢查測試覆蓋率")
        assert added["ok"] is True
        todo_id = added["item"]["id"]
        assert len(todo_events) == 1
        assert len(todo_events[-1].items) == 1

        listed = await manage_tool.execute(action="list", status="pending")
        assert listed["ok"] is True
        assert listed["count"] == 1
        assert listed["items"][0]["title"] == "檢查測試覆蓋率"

        completed = await manage_tool.execute(action="complete", todo_id=todo_id)
        assert completed["ok"] is True
        assert completed["item"]["status"] == "done"
        assert len(todo_events) == 2

        listed_done = await manage_tool.execute(action="list", status="done")
        assert listed_done["count"] == 1

        # SetTimerTool: validation, reminder, pomodoro
        assert (await timer_tool.execute(minutes=0, title="too short", kind="reminder"))["ok"] is False
        assert (await timer_tool.execute(minutes=1441, title="too long", kind="reminder"))["ok"] is False
        assert (await timer_tool.execute(minutes=5, title="bad", kind="alarm"))["ok"] is False

        rem = await timer_tool.execute(minutes=10, title="起來喝水", kind="reminder")
        assert rem["ok"] is True
        assert rem["kind"] == "reminder"
        assert rem["due_at"] == (fixed_now + timedelta(minutes=10)).isoformat(timespec="seconds")
        assert pomo_events == []  # reminder does NOT emit POMODORO_STARTED

        pomo = await timer_tool.execute(minutes=25, title="寫單元測試", kind="pomodoro")
        assert pomo["ok"] is True
        assert pomo["kind"] == "pomodoro"
        assert len(pomo_events) == 1
        assert pomo_events[0].todo_id == pomo["todo_id"]
        assert pomo_events[0].title == "寫單元測試"
        assert pomo_events[0].duration_minutes == 25
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 5. GetSystemStatsTool tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_system_stats_tool_returns_valid_schema() -> None:
    tool = GetSystemStatsTool(cpu_sample_interval=0.0)
    result = await tool.execute()

    assert result["ok"] is True
    assert isinstance(result["cpu_percent"], float)
    assert 0.0 <= result["cpu_percent"] <= 100.0
    assert isinstance(result["cpu_count"], int) and result["cpu_count"] >= 1

    mem = result["memory"]
    assert 0.0 <= mem["percent"] <= 100.0
    assert mem["total_gb"] > 0
    assert mem["used_gb"] >= 0
    assert mem["available_gb"] >= 0

    disk = result["disk"]
    assert "path" in disk
    if "error" not in disk:
        assert 0.0 <= disk["percent"] <= 100.0
        assert disk["total_gb"] > 0
        assert disk["free_gb"] >= 0

    battery = result["battery"]
    assert isinstance(battery["present"], bool)


# ---------------------------------------------------------------------------
# 6. Prompt & MemoryManager tests
# ---------------------------------------------------------------------------


def test_build_system_prompt_reflects_state_time_and_memories() -> None:
    deps = PetAgentDeps(
        pet_name="豆柴",
        level=4,
        xp=88,
        energy=18,
        mood=32,
        affinity=85,
        trait_coder=6,
        memories=["主人正在開發 Agent_1"],
        quiet_hours=("00:30", "07:30"),
        quick_action="translate_clipboard",
    )
    prompt = build_system_prompt(deps, now=datetime(2026, 12, 4, 1, 15))
    assert "豆柴" in prompt
    assert "Lv.4" in prompt
    assert "18/100" in prompt
    assert "深夜時段" in prompt
    assert "體力偏低" in prompt
    assert "心情有點低落" in prompt
    assert "主人正在開發 Agent_1" in prompt
    assert "translate_clipboard" in prompt
    assert "程式與系統小能手" in prompt


# ---------------------------------------------------------------------------
# 7. AgentOrchestrator tests (TestModel & FunctionModel — ZERO real API calls)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_orchestrator_normal_chat_awards_xp_and_saves_memory(
    make_config,
    tmp_path: Path,
) -> None:
    test_model = TestModel(
        call_tools=[],
        custom_output_args={
            "reply": "汪！你好呀主人，今天一起加油吧！",
            "emotion": "happy",
            "action": "bounce",
            "memory_candidate": "主人喜歡早上喝無糖拿鐵",
        },
    )
    env = _build_orchestrator_env(
        make_config,
        tmp_path,
        model=test_model,
        clock=datetime(2026, 12, 4, 10, 0),
    )
    bus: EventBus = env["bus"]
    orchestrator: AgentOrchestrator = env["orchestrator"]
    nurturing: NurturingEngine = env["nurturing"]
    memory: MemoryManager = env["memory"]

    thinking_events: list[Any] = []
    state_requests: list[RequestStatePayload] = []
    replies: list[ShowReplyPayload] = []
    bus.subscribe(EventName.AI_THINKING, thinking_events.append)
    bus.subscribe(EventName.REQUEST_STATE, state_requests.append)
    bus.subscribe(EventName.SHOW_REPLY, replies.append)

    unsubs = orchestrator.register_handlers()
    try:
        # Trigger end-to-end via USER_MESSAGE event
        await bus.publish(EventName.USER_MESSAGE, UserMessagePayload(text="早安柴柴，我早上喜歡喝無糖拿鐵"))

        assert len(thinking_events) == 1
        assert state_requests[0].state == PetState.THINKING.value
        assert state_requests[-1].state == PetState.HAPPY.value

        assert len(replies) == 1
        assert replies[0].reply == "汪！你好呀主人，今天一起加油吧！"
        assert replies[0].emotion == "happy"
        assert replies[0].action == "bounce"
        assert replies[0].xp_delta == 8

        # Nurturing stats updated (AI chat: energy -2, mood +2, xp +8, affinity +2)
        assert nurturing.profile.xp == 8
        assert nurturing.profile.energy == 78
        assert nurturing.profile.mood == 82
        assert nurturing.profile.affinity == 2

        # Conversation history and memory_candidate persisted
        history = memory.get_recent_history()
        assert len(history) == 2
        assert history[0].role == "user"
        assert history[1].role == "assistant"
        assert "主人喜歡早上喝無糖拿鐵" in memory.get_memory_summaries()
    finally:
        for unsub in unsubs:
            unsub()
        env["db"].close()


@pytest.mark.asyncio
async def test_orchestrator_tool_calling_triggers_working_xp_and_traits(
    make_config,
    tmp_path: Path,
) -> None:
    def _tool_calling_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not _has_tool_return(messages, "get_system_stats"):
            return ModelResponse(
                parts=[ToolCallPart(tool_name="get_system_stats", args={})]
            )
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name=_output_tool_name(info),
                    args={
                        "reply": "汪！幫你查好電腦狀態囉，目前運作很順暢！",
                        "emotion": "proud",
                        "action": "cheer",
                        "memory_candidate": None,
                    },
                )
            ]
        )

    env = _build_orchestrator_env(
        make_config,
        tmp_path,
        model=FunctionModel(_tool_calling_model),
        clock=datetime(2026, 12, 4, 15, 0),
    )
    bus: EventBus = env["bus"]
    orchestrator: AgentOrchestrator = env["orchestrator"]
    nurturing: NurturingEngine = env["nurturing"]

    state_requests: list[RequestStatePayload] = []
    replies: list[ShowReplyPayload] = []
    bus.subscribe(EventName.REQUEST_STATE, state_requests.append)
    bus.subscribe(EventName.SHOW_REPLY, replies.append)

    try:
        reply = await orchestrator.handle_user_message("我電腦現在很卡嗎？")
        assert isinstance(reply, PetReply)
        assert reply.emotion == "proud"

        requested_states = [req.state for req in state_requests]
        assert PetState.THINKING.value in requested_states
        assert PetState.WORKING.value in requested_states
        assert requested_states[-1] == PetState.HAPPY.value

        # Tool reward: xp +15, energy -4, mood +3, affinity +3, trait_coder +1
        assert replies[-1].xp_delta == 15
        assert nurturing.profile.xp == 15
        assert nurturing.profile.energy == 76
        assert nurturing.profile.mood == 83
        assert nurturing.profile.affinity == 3
        assert nurturing.profile.trait_coder == 1
    finally:
        env["db"].close()


@pytest.mark.asyncio
async def test_orchestrator_clipboard_tool_populates_clipboard_text_and_scholar_trait(
    make_config,
    tmp_path: Path,
) -> None:
    def _translate_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not _has_tool_return(messages, "get_clipboard"):
            return ModelResponse(parts=[ToolCallPart(tool_name="get_clipboard", args={})])
        if not _has_tool_return(messages, "set_clipboard"):
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="set_clipboard",
                        args={"text": "你好，柴犬世界！"},
                    )
                ]
            )
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name=_output_tool_name(info),
                    args={
                        "reply": "翻譯完成囉：「你好，柴犬世界！」並已幫你寫回剪貼簿。",
                        "emotion": "happy",
                        "action": "nod",
                        "memory_candidate": None,
                    },
                )
            ]
        )

    env = _build_orchestrator_env(
        make_config,
        tmp_path,
        model=FunctionModel(_translate_model),
        clipboard_initial="Hello Shiba world!",
    )
    replies: list[ShowReplyPayload] = []
    env["bus"].subscribe(EventName.SHOW_REPLY, replies.append)

    try:
        await env["orchestrator"].handle_user_message("", quick_action="translate_clipboard")
        assert env["clip_state"]["text"] == "你好，柴犬世界！"
        assert replies[-1].clipboard_text == "你好，柴犬世界！"
        assert replies[-1].xp_delta == 15
        assert env["nurturing"].profile.trait_scholar == 1
    finally:
        env["db"].close()


@pytest.mark.asyncio
async def test_orchestrator_offline_degradation_when_api_key_missing(
    make_config,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_llm_env(monkeypatch)
    env = _build_orchestrator_env(
        make_config,
        tmp_path,
        model=None,
        llm_overrides={"provider": "gemini", "api_key_env": "GEMINI_API_KEY"},
    )
    replies: list[ShowReplyPayload] = []
    env["bus"].subscribe(EventName.SHOW_REPLY, replies.append)

    try:
        reply = await env["orchestrator"].handle_user_message("嗨柴柴，今天天氣如何？")
        assert isinstance(reply, PetReply)
        assert reply.emotion == "tired"
        assert "離線模式" in reply.reply
        assert "GEMINI_API_KEY" in reply.reply

        assert len(replies) == 1
        assert replies[0].xp_delta == 0
        # Degraded turn does NOT award XP or save bogus conversation history
        assert env["nurturing"].profile.xp == 0
        assert env["memory"].get_recent_history() == []
    finally:
        env["db"].close()


@pytest.mark.asyncio
async def test_orchestrator_timeout_degradation_does_not_crash(
    make_config,
    tmp_path: Path,
) -> None:
    async def _slow_model(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        await asyncio.sleep(5.0)
        raise AssertionError("Should have timed out before completing sleep")

    env = _build_orchestrator_env(
        make_config,
        tmp_path,
        model=FunctionModel(_slow_model),
        llm_overrides={"timeout_seconds": 1},
    )
    replies: list[ShowReplyPayload] = []
    env["bus"].subscribe(EventName.SHOW_REPLY, replies.append)

    try:
        reply = await env["orchestrator"].handle_user_message("這會逾時")
        assert isinstance(reply, PetReply)
        assert reply.emotion == "tired"
        assert reply.action == "sweat"
        assert "逾時" in reply.reply
        assert replies[-1].xp_delta == 0
        assert env["nurturing"].profile.xp == 0
    finally:
        env["db"].close()


@pytest.mark.asyncio
async def test_orchestrator_usage_limit_degradation_stops_tool_loop(
    make_config,
    tmp_path: Path,
) -> None:
    calls = {"count": 0}

    def _infinite_tool_loop(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        calls["count"] += 1
        return ModelResponse(parts=[ToolCallPart(tool_name="get_clipboard", args={})])

    env = _build_orchestrator_env(
        make_config,
        tmp_path,
        model=FunctionModel(_infinite_tool_loop),
    )
    replies: list[ShowReplyPayload] = []
    env["bus"].subscribe(EventName.SHOW_REPLY, replies.append)

    try:
        reply = await env["orchestrator"].handle_user_message("無限查工具測試")
        assert isinstance(reply, PetReply)
        assert reply.emotion == "tired"
        assert reply.action == "sweat"
        assert "頭暈" in reply.reply
        assert calls["count"] <= 4
        assert replies[-1].xp_delta == 0
        assert env["nurturing"].profile.xp == 0
    finally:
        env["db"].close()


@pytest.mark.asyncio
async def test_orchestrator_runtime_error_degrades_gracefully(
    make_config,
    tmp_path: Path,
) -> None:
    def _failing_model(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        raise RuntimeError("Simulated API 503 outage")

    env = _build_orchestrator_env(
        make_config,
        tmp_path,
        model=FunctionModel(_failing_model),
    )
    replies: list[ShowReplyPayload] = []
    env["bus"].subscribe(EventName.SHOW_REPLY, replies.append)

    try:
        reply = await env["orchestrator"].handle_user_message("連線異常測試")
        assert isinstance(reply, PetReply)
        assert reply.emotion == "tired"
        assert "連不上" in reply.reply
        assert replies[-1].xp_delta == 0
        assert env["nurturing"].profile.xp == 0
    finally:
        env["db"].close()
