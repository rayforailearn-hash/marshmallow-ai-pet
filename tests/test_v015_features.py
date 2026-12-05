"""v0.1.5 feature tests covering #1, #5, #6, and eating-cookie animations."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import wave

from PIL import Image
from PySide6.QtWidgets import QApplication
import pytest

from ai_pet.ai import AgentOrchestrator, MemoryManager
from ai_pet.config import AppConfig, SoundSettings, load_config
from ai_pet.core import (
    AlertPayload,
    BehaviorFSM,
    CreateTodoPayload,
    DndChangedPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    LevelUpPayload,
    MuteChangedPayload,
    NoteService,
    NotesLoadedPayload,
    NurturingEngine,
    PetPettedPayload,
    PetState,
    PomodoroPayload,
    RequestNotesPayload,
    Scheduler,
    ShowReplyPayload,
    SnoozeTodoPayload,
    TodoActionPayload,
    TodoItemView,
    TodosUpdatedPayload,
    TogglePayload,
    UserMessagePayload,
    VolumePayload,
    is_time_in_quiet_hours,
)
from ai_pet.main import create_app_components, shutdown_components
from ai_pet.storage import (
    ActivityLogRepository,
    ConversationRepository,
    Database,
    MemoryRepository,
    PetProfileRepository,
    SettingsRepository,
    TodoRepository,
)
from ai_pet.tools import (
    AppendNoteTool,
    GetSystemStatsTool,
    ManageTodosTool,
    ReadNoteTool,
    ToolRegistry,
)
from ai_pet.ui import (
    ChatBubble,
    MarshmallowTray,
    PetWindow,
    ShibaTray,
    SoundManager,
    SpriteRenderer,
    StatusPanel,
    Tray,
)


class _RecordingSoundBackend:
    """In-memory audio backend for deterministic headless SoundManager tests."""

    def __init__(self) -> None:
        self.played: list[tuple[str, float]] = []

    def play(self, key: str, volume: float) -> bool:
        self.played.append((key, volume))
        return True

    def cleanup(self) -> None:
        pass


def test_eating_sprites_and_six_wav_sounds_valid(repo_root: Path) -> None:
    sprites_dir = repo_root / "assets" / "sprites"
    manifest = json.loads((sprites_dir / "manifest.json").read_text(encoding="utf-8"))
    assert "eating" in manifest["states"]
    eating = manifest["states"]["eating"]
    assert eating["fps"] == 12
    assert eating["loop"] is True
    assert len(eating["frames"]) == 4
    for rel in eating["frames"]:
        png = sprites_dir / rel
        assert png.is_file()
        with Image.open(png) as img:
            assert img.size == (128, 128)
            assert img.mode == "RGBA"
            assert img.getchannel("A").getpixel((0, 0)) == 0

    sounds_dir = repo_root / "assets" / "sounds"
    smanifest = json.loads((sounds_dir / "manifest.json").read_text(encoding="utf-8"))
    expected_keys = {
        "pet",
        "feed",
        "pomodoro_start",
        "pomodoro_done",
        "reminder",
        "level_up",
    }
    sounds_map = smanifest.get("sounds", smanifest)
    for key in expected_keys:
        assert key in sounds_map, f"Missing sound key {key!r} in sounds manifest"
        entry = sounds_map[key]
        filename = entry["file"] if isinstance(entry, dict) and "file" in entry else entry["filename"]
        wav_path = sounds_dir / filename
        assert wav_path.is_file()
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 44100
            assert wf.getnframes() > 0


def test_config_v015_sound_and_pomodoro_defaults(repo_root: Path) -> None:
    cfg = load_config(config_path=repo_root / "config.yaml", env_path=repo_root / ".env.nonexistent")
    assert cfg.pet.name == "棉花糖"
    assert cfg.pet.species == "pomeranian"
    assert cfg.assistant.default_pomodoro_minutes == 25
    assert cfg.assistant.pomodoro_presets == [15, 25, 45]
    assert cfg.sound.enabled is True
    assert cfg.sound.muted is False
    assert cfg.sound.volume == pytest.approx(0.7)
    assert cfg.sound.respect_quiet_hours is True
    assert cfg.sound.quiet_hours_mode == "mute_all"


@pytest.mark.asyncio
async def test_fsm_eating_state_and_quiet_hours_helper() -> None:
    bus = EventBus()
    fsm = BehaviorFSM(bus, enable_roaming=False, quiet_hours=("00:30", "07:30"))
    unsubs = fsm.register_handlers()
    daytime = datetime(2026, 12, 5, 14, 0)
    try:
        assert is_time_in_quiet_hours(("23:30", "07:00"), datetime(2026, 12, 5, 23, 45)) is True
        assert is_time_in_quiet_hours(("23:30", "07:00"), datetime(2026, 12, 5, 12, 0)) is False

        await bus.publish(EventName.FEED_PET, FeedPetPayload(snack="cookie"))
        assert fsm.state == PetState.EATING
        assert fsm.can_transition(PetState.HAPPY) is True
        assert fsm.can_transition(PetState.SPEAKING) is True

        await fsm.tick(3.6, now=daytime)
        assert fsm.state == PetState.IDLE
    finally:
        for u in unsubs:
            u()


@pytest.mark.asyncio
async def test_settings_repo_delete_snooze_and_no_double_pomodoro_xp(tmp_path: Path) -> None:
    db_file = tmp_path / "pet.db"
    db = Database(db_file)
    db.initialize()
    settings = SettingsRepository(db)
    settings.set("sound_muted", "true")
    settings.set("sound_volume", "0.45")
    db.close()

    # Reopen and verify persistence
    db2 = Database(db_file)
    db2.initialize()
    settings2 = SettingsRepository(db2)
    assert settings2.get_bool("sound_muted", False) is True
    assert settings2.get_float("sound_volume", 0.7) == pytest.approx(0.45)

    bus = EventBus()
    nurturing = NurturingEngine(
        PetProfileRepository(db2),
        ActivityLogRepository(db2),
        bus,
        pet_name="棉花糖",
        species="pomeranian",
    )
    todos = TodoRepository(db2)
    sched = Scheduler(bus, nurturing, todos)
    unsubs = nurturing.register_handlers() + sched.register_handlers()

    alerts: list[AlertPayload] = []
    replies: list[ShowReplyPayload] = []
    bus.subscribe(EventName.ALERT, lambda p: alerts.append(p))
    bus.subscribe(EventName.SHOW_REPLY, lambda p: replies.append(p))

    try:
        # Feed emits action="eat"
        ok, _ = await nurturing.feed(snack="cookie")
        assert ok is True
        assert replies[-1].action == "eat"

        # Due reminder -> AlertPayload includes todo_id and snoozable=True
        past = datetime.now() - timedelta(minutes=2)
        rem = todos.create(title="喝水休息", kind="reminder", due_at=past)
        await sched.check_due_reminders()
        assert len(alerts) == 1
        assert alerts[0].todo_id == rem.id
        assert alerts[0].snoozable is True

        # SNOOZE_TODO reschedules as pending reminder
        await bus.publish(EventName.SNOOZE_TODO, SnoozeTodoPayload(todo_id=rem.id, minutes=5, title=rem.title))
        refreshed = [t for t in todos.list_all() if t.id == rem.id][0]
        assert refreshed.status == "pending"
        assert refreshed.kind == "reminder"

        # Pomodoro snooze forces kind="reminder" so +40 XP is NEVER double-awarded
        pomo_due = datetime.now() + timedelta(minutes=25)
        pomo = todos.create(title="專注寫程式", kind="pomodoro", due_at=pomo_due)
        await sched.check_due_reminders(now=pomo_due + timedelta(seconds=5))
        xp_after_first = nurturing.profile.xp
        assert xp_after_first >= 45
        await bus.publish(EventName.SNOOZE_TODO, SnoozeTodoPayload(todo_id=pomo.id, minutes=5, title=pomo.title))
        pomo_after_snooze = [t for t in todos.list_all() if t.id == pomo.id][0]
        assert pomo_after_snooze.kind == "reminder"
        await sched.check_due_reminders(now=datetime.now() + timedelta(minutes=10))
        assert nurturing.profile.xp == xp_after_first

        # DELETE_TODO removes item
        await bus.publish(EventName.DELETE_TODO, TodoActionPayload(todo_id=rem.id))
        assert all(t.id != rem.id for t in todos.list_all())
    finally:
        for u in unsubs:
            u()
        db2.close()


@pytest.mark.asyncio
async def test_note_service_read_note_tool_todo_delete_and_offline_system_stats(tmp_path: Path) -> None:
    notes_file = tmp_path / "notes" / "quick_notes.md"
    bus = EventBus()
    append_tool = AppendNoteTool(notes_file=notes_file)
    read_tool = ReadNoteTool(notes_file=notes_file)
    note_service = NoteService(bus, notes_file=notes_file)
    unsubs = note_service.register_handlers()

    loaded: list[NotesLoadedPayload] = []
    bus.subscribe(EventName.NOTES_LOADED, lambda p: loaded.append(p))

    try:
        res_write = await append_tool.execute(content="買棉花糖小餅乾", title="清單")
        assert res_write["ok"] is True

        # ReadNoteTool list & read + traversal block
        res_list = await read_tool.execute(action="list")
        assert res_list["ok"] is True and "quick_notes.md" in res_list["files"]
        res_read = await read_tool.execute(action="read")
        assert res_read["ok"] is True and "買棉花糖小餅乾" in res_read["content"]
        res_bad = await read_tool.execute(action="read", filename="../escape.md")
        assert res_bad["ok"] is False

        # NoteService async EventBus roundtrip
        await bus.publish(EventName.REQUEST_NOTES, RequestNotesPayload())
        assert len(loaded) == 1
        assert "買棉花糖小餅乾" in loaded[0].content

        # ManageTodosTool delete
        db = Database(":memory:")
        db.initialize()
        todos = TodoRepository(db)
        mt = ManageTodosTool(todos, bus)
        added = await mt.execute(action="add", title="臨時待辦")
        tid = added["item"]["id"]
        deleted = await mt.execute(action="delete", todo_id=tid)
        assert deleted["ok"] is True and todos.list_all() == []

        # AgentOrchestrator offline quick_action="system_stats" direct fallback
        cfg = AppConfig()
        cfg.llm.api_key_env = "NONEXISTENT_KEY_FOR_V015_TEST"
        nurturing = NurturingEngine(PetProfileRepository(db), ActivityLogRepository(db), bus)
        mem = MemoryManager(ConversationRepository(db), MemoryRepository(db))
        reg = ToolRegistry()
        reg.register(GetSystemStatsTool())
        orch = AgentOrchestrator(cfg, bus, nurturing, mem, reg, model=None)
        reply = await orch.handle_user_message("查電腦狀態", quick_action="system_stats")
        assert "CPU" in reply.reply and "記憶體" in reply.reply
        db.close()
    finally:
        for u in unsubs:
            u()


def test_ui_v015_sound_manager_micro_anim_bubble_and_panel(
    qapp: QApplication,
    repo_root: Path,
    tmp_path: Path,
) -> None:
    assert Tray is ShibaTray and Tray is MarshmallowTray
    cfg = AppConfig()
    bus = EventBus()

    # 1. SoundManager: dedup, cooldown, 4-layer gate (mute / DND / quiet_hours)
    backend = _RecordingSoundBackend()
    daytime = datetime(2026, 12, 5, 14, 0)
    nighttime = datetime(2026, 12, 5, 2, 0)
    current_time = [daytime]
    sm = SoundManager(
        bus,
        cfg,
        sounds_dir=repo_root / "assets" / "sounds",
        backend=backend,
        clock=lambda: current_time[0],
    )
    try:
        # Pomodoro completed + pomodoro alert -> deduplicated to 1 sound!
        bus.emit_nowait(EventName.POMODORO_COMPLETED, PomodoroPayload(todo_id=1, title="專注", duration_minutes=25))
        bus.emit_nowait(EventName.ALERT, AlertPayload(title="完成", message="好了", source="pomodoro"))
        assert [k for k, _ in backend.played] == ["pomodoro_done"]

        # Quiet hours mute_all blocks playback
        current_time[0] = nighttime
        bus.emit_nowait(EventName.FEED_PET, FeedPetPayload(snack="cookie"))
        assert len(backend.played) == 1

        # Back to daytime, DND blocks, then off allows feed
        current_time[0] = daytime
        bus.emit_nowait(EventName.DND_CHANGED, DndChangedPayload(enabled=True))
        bus.emit_nowait(EventName.FEED_PET, FeedPetPayload(snack="cookie"))
        assert len(backend.played) == 1

        bus.emit_nowait(EventName.DND_CHANGED, DndChangedPayload(enabled=False))
        bus.emit_nowait(EventName.FEED_PET, FeedPetPayload(snack="cookie"))
        assert backend.played[-1][0] == "feed"

        # Manual mute blocks
        bus.emit_nowait(EventName.MUTE_CHANGED, MuteChangedPayload(muted=True))
        bus.emit_nowait(EventName.LEVEL_UP, LevelUpPayload(new_level=2, total_xp=120))
        assert len(backend.played) == 2
    finally:
        sm.cleanup()

    # 2. PetWindow micro-animations & ParticleOverlay + eating sprite loading
    renderer = SpriteRenderer(sprites_dir=repo_root / "assets" / "sprites")
    renderer.set_state("eating")
    assert renderer.current_state == "eating"
    win = PetWindow(bus, renderer, cfg)
    bubble = ChatBubble(bus, cfg)
    panel = StatusPanel(bus, cfg)

    snoozed: list[SnoozeTodoPayload] = []
    deleted_todos: list[TodoActionPayload] = []
    mute_toggles: list[TogglePayload] = []
    volumes: list[VolumePayload] = []
    notes_reqs: list[RequestNotesPayload] = []
    bus.subscribe(EventName.SNOOZE_TODO, lambda p: snoozed.append(p))
    bus.subscribe(EventName.DELETE_TODO, lambda p: deleted_todos.append(p))
    bus.subscribe(EventName.TOGGLE_MUTE, lambda p: mute_toggles.append(p))
    bus.subscribe(EventName.SET_VOLUME, lambda p: volumes.append(p))
    bus.subscribe(EventName.REQUEST_NOTES, lambda p: notes_reqs.append(p))

    try:
        # Micro-animation + particles triggered on FEED_PET / SHOW_REPLY
        win.show()
        bus.emit_nowait(EventName.FEED_PET, FeedPetPayload(snack="cookie"))
        bus.emit_nowait(EventName.SHOW_REPLY, ShowReplyPayload(reply="好好吃！", emotion="happy", action="eat"))

        # ChatBubble 3 quick buttons + alert Complete / Snooze buttons
        assert bubble.translate_button is not None
        assert bubble.summarize_button is not None
        assert bubble.system_stats_button is not None
        bus.emit_nowait(
            EventName.ALERT,
            AlertPayload(title="提醒", message="該喝水", source="reminder", todo_id=99, item_kind="reminder", snoozable=True),
        )
        assert bubble.alert_snooze_button.isHidden() is False
        bubble.alert_snooze_button.click()
        assert len(snoozed) == 1 and snoozed[0].todo_id == 99 and snoozed[0].minutes == 5

        # StatusPanel custom pomodoro, delete todo, audio controls, notes tab
        panel.pomodoro_minutes_spin.setValue(45)
        created: list[CreateTodoPayload] = []
        bus.subscribe(EventName.CREATE_TODO, lambda p: created.append(p))
        panel.pomodoro_button.click()
        assert created[-1].due_minutes == 45

        bus.emit_nowait(
            EventName.TODOS_UPDATED,
            TodosUpdatedPayload(items=(TodoItemView(id=77, title="要刪的待辦", kind="todo", status="pending"),)),
        )
        panel.todo_list.setCurrentRow(0)
        panel.delete_todo_button.click()
        assert len(deleted_todos) == 1 and deleted_todos[0].todo_id == 77

        panel.mute_button.click()
        assert len(mute_toggles) == 1
        panel.volume_slider.setValue(40)
        assert any(v.volume == pytest.approx(0.4) for v in volumes)

        panel.refresh_notes_button.click()
        assert len(notes_reqs) >= 1
        bus.emit_nowait(
            EventName.NOTES_LOADED,
            NotesLoadedPayload(files=("quick_notes.md",), active_file="quick_notes.md", content="# Hello Marshmallow"),
        )
        assert "Hello Marshmallow" in panel.notes_viewer.toPlainText()
    finally:
        win.cleanup()
        bubble.cleanup()
        panel.cleanup()
        qapp.processEvents()
