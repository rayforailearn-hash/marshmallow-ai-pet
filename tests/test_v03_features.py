"""Comprehensive tests for v0.3.0 Bundle C differentiator features (#7, #8, #4, #3)."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from typing import Any

from PIL import Image
from pydantic_ai.messages import BinaryContent, ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QDropEvent, QKeyEvent, QMouseEvent, QPixmap
from PySide6.QtWidgets import QApplication
import pytest

from ai_pet.ai.memory import MemoryManager
from ai_pet.ai.orchestrator import AgentOrchestrator
from ai_pet.config import AppConfig
from ai_pet.core.event_bus import (
    DailySummaryPayload,
    EventBus,
    EventName,
    FileDroppedPayload,
    ScreenshotCapturedPayload,
    ShowReplyPayload,
    SkinChangedPayload,
    StatsUpdatedPayload,
)
from ai_pet.core.file_reader import FileReadError, read_dropped_file
from ai_pet.core.nurturing import NurturingEngine, compute_milestones
from ai_pet.main import create_app_components, shutdown_components
from ai_pet.storage.database import Database
from ai_pet.storage.repositories import (
    ActivityLogRepository,
    ConversationRepository,
    MemoryRepository,
    PetProfile,
    PetProfileRepository,
    SettingsRepository,
)
from ai_pet.tools.base import ToolRegistry
from ai_pet.ui.chat_bubble import ChatBubble
from ai_pet.ui.hotkey_manager import HotkeyManager
from ai_pet.ui.pet_window import PetWindow
from ai_pet.ui.screenshot_overlay import ScreenshotOverlay
from ai_pet.ui.sprite_renderer import SpriteRenderer
from ai_pet.ui.status_panel import StatusPanel


# ---------------------------------------------------------------------------
# 1. #7 Style D 3D Flocked Sprite Pack & Live Skin Switching
# ---------------------------------------------------------------------------


def test_flocked_3d_sprite_pack_matches_manifest_and_rgba_spec(repo_root: Path) -> None:
    flocked_dir = repo_root / "assets" / "sprites_flocked"
    manifest_path = flocked_dir / "manifest.json"
    assert manifest_path.is_file(), f"Missing {manifest_path}"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["version"] == 1
    assert manifest["canvas_size"] == [128, 128]
    assert manifest["anchor"] == [64, 128]

    expected_states = (
        "idle",
        "walk",
        "happy",
        "thinking",
        "working",
        "sleeping",
        "tired",
        "alert",
        "eating",
        "studying",
    )
    for state_name in expected_states:
        assert state_name in manifest["states"], f"Missing state {state_name!r}"
        entry = manifest["states"][state_name]
        assert entry["loop"] is True
        assert len(entry["frames"]) >= 2
        for rel in entry["frames"]:
            png_path = (flocked_dir / rel).resolve()
            png_path.relative_to(flocked_dir.resolve())
            assert png_path.is_file(), f"Missing sprite {png_path}"
            with Image.open(png_path) as img:
                assert img.format == "PNG"
                assert img.size == (128, 128)
                assert img.mode == "RGBA"
                alpha = img.getchannel("A")
                assert alpha.getpixel((0, 0)) == 0
                assert alpha.tobytes().count(0) > (128 * 128) // 4


@pytest.mark.asyncio
async def test_live_skin_switching_and_sqlite_persistence(
    qapp: QApplication,
    tmp_path: Path,
    make_config,
) -> None:
    db_file = tmp_path / "skin_test.db"
    loop = asyncio.get_running_loop()

    comp1 = create_app_components(
        config=make_config(pet={"skin": "storybook"}),
        app=qapp,
        loop=loop,
        start_tick=False,
        start_scheduler=False,
        db_path=db_file,
    )
    try:
        assert comp1.pet_skin == "storybook"
        assert comp1.renderer.sprites_dir.name == "sprites"
        assert comp1.renderer.is_using_fallback() is False

        # Switch skin via EventBus (as StatusPanel one-click button does)
        await comp1.event_bus.publish(
            EventName.SET_SKIN,
            SkinChangedPayload(skin="flocked_3d"),
        )
        assert comp1.pet_skin == "flocked_3d"
        assert comp1.renderer.sprites_dir.name == "sprites_flocked"
        assert comp1.renderer.is_using_fallback() is False
        assert comp1.status_panel.skin == "flocked_3d"
        assert comp1.settings_dialog.skin_combo.currentData() == "flocked_3d"
        assert comp1.settings_repo.get("pet_skin") == "flocked_3d"
    finally:
        shutdown_components(comp1, stop_loop=False)
        qapp.processEvents()

    # Restart with same DB -> flocked_3d skin must persist automatically
    comp2 = create_app_components(
        config=make_config(pet={"skin": "storybook"}),
        app=qapp,
        loop=loop,
        start_tick=False,
        start_scheduler=False,
        db_path=db_file,
    )
    try:
        assert comp2.pet_skin == "flocked_3d"
        assert comp2.renderer.sprites_dir.name == "sprites_flocked"
        assert comp2.status_panel.skin == "flocked_3d"
    finally:
        shutdown_components(comp2, stop_loop=False)
        qapp.processEvents()


# ---------------------------------------------------------------------------
# 2. #7 Milestones & Badges + #8 Daily Companion Summary & Streak
# ---------------------------------------------------------------------------


def test_compute_milestones_titles_and_badges() -> None:
    p1 = PetProfile(level=1, affinity=5, trait_coder=1, trait_scholar=0, trait_organizer=0)
    zh1, en1, b1 = compute_milestones(p1)
    assert zh1 == "軟綿小奶球"
    assert en1 == "Fluffy Cloud Pup"
    assert b1 == ()

    p5 = PetProfile(level=5, affinity=35, trait_coder=4, trait_scholar=3, trait_organizer=3)
    zh5, en5, b5 = compute_milestones(p5)
    assert zh5 == "貼心書桌守護者"
    assert en5 == "Loyal Desk Guardian"
    assert b5 == ("coder", "scholar", "organizer", "affinity", "veteran")

    p12 = PetProfile(level=12)
    zh12, en12, _ = compute_milestones(p12)
    assert zh12 == "傳說棉花糖大師"
    assert en12 == "Legendary Marshmallow Master"


@pytest.mark.asyncio
async def test_daily_summary_streak_and_status_panel_display(qapp: QApplication) -> None:
    db = Database(":memory:")
    db.initialize()
    bus = EventBus()
    profile_repo = PetProfileRepository(db)
    activity_repo = ActivityLogRepository(db)

    ref_today = date(2026, 12, 5)
    # 3-day consecutive streak: Dec 3, Dec 4, Dec 5 (+ an older gap on Dec 1)
    activity_repo.add("ai_chat", "old", created_at=datetime(2026, 12, 1, 10, 0))
    activity_repo.add("pet", "day1", created_at=datetime(2026, 12, 3, 9, 0))
    activity_repo.add("feed", "day2", created_at=datetime(2026, 12, 4, 11, 0))
    activity_repo.add("pomodoro", "25m:寫文件", created_at=datetime(2026, 12, 5, 14, 0))
    activity_repo.add("pomodoro", "15m", created_at=datetime(2026, 12, 5, 15, 0))
    activity_repo.add("pet", "intensity=1.0", created_at=datetime(2026, 12, 5, 16, 0))
    # Passive decay ticks must NOT inflate interactions or streak
    activity_repo.add("offline_decay", "ticks=2", created_at=datetime(2026, 12, 5, 8, 0))

    summary = activity_repo.get_daily_summary(today=ref_today)
    assert summary.date_str == "2026-12-05"
    assert summary.today_pomodoros == 2
    assert summary.today_focus_minutes == 40
    assert summary.today_interactions == 3
    assert summary.streak_days == 3

    # On Dec 6 before first interaction, yesterday's 3-day streak is still preserved
    next_day = activity_repo.get_daily_summary(today=ref_today + timedelta(days=1))
    assert next_day.today_interactions == 0
    assert next_day.streak_days == 3

    # On Dec 7 (missed Dec 6), streak resets to 0
    gap_day = activity_repo.get_daily_summary(today=ref_today + timedelta(days=2))
    assert gap_day.streak_days == 0

    # End-to-end StatusPanel rendering in both zh_TW and en
    nurturing = NurturingEngine(profile_repo, activity_repo, bus)
    nurturing.profile.level = 5
    nurturing.profile.trait_coder = 3
    nurturing.profile.affinity = 35
    profile_repo.save(nurturing.profile)

    panel = StatusPanel(bus, AppConfig())
    try:
        await nurturing.emit_stats()
        await nurturing.emit_daily_summary(today=ref_today)

        assert "貼心書桌守護者" in panel.milestone_title_text
        assert "極客" in panel.badges_text
        assert "摯友" in panel.badges_text
        assert "連續 3 天" in panel.daily_summary_text
        assert "40 分" in panel.daily_summary_text

        panel.set_language("en")
        assert "Loyal Desk Guardian" in panel.milestone_title_text
        assert "Coder" in panel.badges_text
        assert "3d Streak" in panel.daily_summary_text
        assert "40m" in panel.daily_summary_text
    finally:
        panel.cleanup()
        panel.close()
        db.close()
        qapp.processEvents()


# ---------------------------------------------------------------------------
# 3. #4 Safe Drag-and-Drop File Reader & PetWindow / Orchestrator Flow
# ---------------------------------------------------------------------------


def test_file_reader_supports_text_code_pdf_image_and_enforces_safety(tmp_path: Path) -> None:
    md_file = tmp_path / "notes.md"
    md_file.write_text("# Hello\n" + ("A" * 500), encoding="utf-8")
    doc_md = read_dropped_file(md_file, max_chars=250)
    assert doc_md.kind == "text"
    assert doc_md.truncated is True
    assert len(doc_md.text_content) == 250

    py_file = tmp_path / "sample.py"
    py_file.write_text("def greet(name: str) -> str:\n    return f'Hi {name}'\n", encoding="utf-8")
    doc_py = read_dropped_file(py_file)
    assert doc_py.kind == "code"
    assert "def greet" in doc_py.text_content

    # Lightweight uncompressed PDF fallback
    pdf_file = tmp_path / "mini.pdf"
    pdf_file.write_bytes(b"%PDF-1.4\nBT (Hello Marshmallow PDF) Tj ET\n%%EOF")
    doc_pdf = read_dropped_file(pdf_file)
    assert doc_pdf.kind == "pdf"
    assert "Hello Marshmallow PDF" in doc_pdf.text_content

    # Valid PNG image
    png_file = tmp_path / "chart.png"
    Image.new("RGBA", (32, 32), (255, 200, 120, 255)).save(png_file, format="PNG")
    doc_img = read_dropped_file(png_file)
    assert doc_img.kind == "image"
    assert doc_img.mime_type == "image/png"
    assert doc_img.image_bytes.startswith(b"\x89PNG")

    # Unsupported executable blocked strictly
    exe_file = tmp_path / "malware.exe"
    exe_file.write_bytes(b"MZ\x90\x00")
    with pytest.raises(FileReadError) as exc_info:
        read_dropped_file(exe_file)
    assert exc_info.value.code == "unsupported"

    # Empty file rejected
    empty_file = tmp_path / "empty.txt"
    empty_file.write_text("", encoding="utf-8")
    with pytest.raises(FileReadError) as empty_info:
        read_dropped_file(empty_file)
    assert empty_info.value.code == "empty"


def test_pet_window_accepts_file_drop_and_emits_event(
    qapp: QApplication,
    sprites_dir: Path,
    tmp_path: Path,
    make_config,
) -> None:
    bus = EventBus()
    dropped: list[FileDroppedPayload] = []
    bus.subscribe(EventName.FILE_DROPPED, dropped.append)

    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.0)
    win = PetWindow(bus, renderer, make_config())
    try:
        assert win.acceptDrops() is True
        sample = tmp_path / "readme.md"
        sample.write_text("# Sample", encoding="utf-8")

        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(sample))])
        drop_ev = QDropEvent(
            QPointF(32, 32),
            Qt.DropAction.CopyAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        win.dropEvent(drop_ev)
        assert len(dropped) == 1
        assert Path(dropped[0].file_path).resolve() == sample.resolve()
    finally:
        win.cleanup()
        win.close()
        qapp.processEvents()


# ---------------------------------------------------------------------------
# 4. #3 Screenshot Overlay, 3rd Global Hotkey & Multimodal AI Orchestrator
# ---------------------------------------------------------------------------


def test_hotkey_manager_registers_screenshot_shortcut_and_dispatches(qapp: QApplication) -> None:
    del qapp
    bus = EventBus()
    triggered: list[object] = []
    bus.subscribe(EventName.REQUEST_SCREENSHOT, triggered.append)

    registered_ids: dict[int, tuple[int, int]] = {}
    mgr = HotkeyManager(
        bus,
        enabled=True,
        hotkey_chat="Ctrl+Shift+Space",
        hotkey_todo="Ctrl+Shift+T",
        hotkey_screenshot="Ctrl+Shift+S",
        register_fn=lambda hid, mod, vk: (registered_ids.__setitem__(hid, (mod, vk)) or True),
        unregister_fn=lambda hid: (registered_ids.pop(hid, None) is not None),
    )
    try:
        res = mgr.register_all()
        assert res["screenshot"] is True
        assert mgr.registered_hotkeys["screenshot"] == "Ctrl+Shift+S"

        assert mgr.handle_hotkey_id(HotkeyManager._SCREENSHOT_ID) is True
        assert len(triggered) == 1

        res2 = mgr.reconfigure(hotkey_screenshot="Ctrl+Alt+S")
        assert res2["screenshot"] is True
        assert mgr.registered_hotkeys["screenshot"] == "Ctrl+Alt+S"
    finally:
        mgr.cleanup()


def test_screenshot_overlay_drag_capture_and_escape_cancel(qapp: QApplication) -> None:
    bus = EventBus()
    captured: list[ScreenshotCapturedPayload] = []
    bus.subscribe(EventName.SCREENSHOT_CAPTURED, captured.append)

    def _fake_capture() -> QPixmap:
        pix = QPixmap(300, 200)
        pix.fill(QColor("#FFF8EE"))
        return pix

    overlay = ScreenshotOverlay(bus, language="zh_TW", capture_fn=_fake_capture)
    try:
        # Never captures in background before explicit REQUEST_SCREENSHOT
        assert overlay.is_capturing is False

        # Trigger -> press Esc -> cancelled cleanly with 0 emitted payloads
        bus.emit_nowait(EventName.REQUEST_SCREENSHOT, None)
        assert overlay.is_capturing is True
        overlay.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        assert overlay.is_capturing is False
        assert len(captured) == 0

        # Trigger -> drag select (20, 20) -> (140, 100) -> emits valid PNG bytes
        bus.emit_nowait(EventName.REQUEST_SCREENSHOT, None)
        assert overlay.is_capturing is True

        p1 = QPoint(20, 20)
        p2 = QPoint(140, 100)
        overlay.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                QPointF(p1),
                QPointF(p1),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        overlay.mouseMoveEvent(
            QMouseEvent(
                QEvent.Type.MouseMove,
                QPointF(p2),
                QPointF(p2),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        overlay.mouseReleaseEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                QPointF(p2),
                QPointF(p2),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )

        assert overlay.is_capturing is False
        assert len(captured) == 1
        assert captured[0].mime_type == "image/png"
        assert captured[0].image_bytes.startswith(b"\x89PNG")
        assert captured[0].width >= 100
        assert captured[0].height >= 70
    finally:
        overlay.cleanup()
        overlay.close()
        qapp.processEvents()


def test_chat_bubble_screenshot_button_and_i18n(qapp: QApplication, make_config) -> None:
    bus = EventBus()
    requested: list[object] = []
    bus.subscribe(EventName.REQUEST_SCREENSHOT, requested.append)

    bubble = ChatBubble(bus, make_config())
    try:
        assert bubble.screenshot_button.text() == "截圖問答"
        bubble.set_language("en")
        assert bubble.screenshot_button.text() == "Snip Q&A"
        bubble.screenshot_button.click()
        assert len(requested) == 1
    finally:
        bubble.cleanup()
        bubble.close()
        qapp.processEvents()


@pytest.mark.asyncio
async def test_orchestrator_file_drop_screenshot_multimodal_and_non_vision_fallback(
    tmp_path: Path,
) -> None:
    db = Database(":memory:")
    db.initialize()
    bus = EventBus()
    replies: list[ShowReplyPayload] = []
    bus.subscribe(EventName.SHOW_REPLY, replies.append)

    nurturing = NurturingEngine(PetProfileRepository(db), ActivityLogRepository(db), bus)
    memory = MemoryManager(ConversationRepository(db), MemoryRepository(db))
    registry = ToolRegistry()

    seen_binary_parts: list[BinaryContent] = []

    def _vision_mock(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        del info
        for msg in messages:
            for part in getattr(msg, "parts", ()):
                content = getattr(part, "content", None)
                if isinstance(content, (list, tuple)):
                    for item in content:
                        if isinstance(item, BinaryContent):
                            seen_binary_parts.append(item)
        payload = json.dumps(
            {
                "reply": "汪！我看懂這段內容囉，已經幫主人整理好重點！",
                "emotion": "proud",
                "action": "nod",
                "memory_candidate": None,
            },
            ensure_ascii=False,
        )
        return ModelResponse(parts=[TextPart(content=payload)])

    orchestrator = AgentOrchestrator(
        AppConfig(),
        bus,
        nurturing,
        memory,
        registry,
        model=FunctionModel(_vision_mock),
    )
    unsubs = orchestrator.register_handlers()

    try:
        # 1. Code file drop -> rewards coder trait + XP
        py_file = tmp_path / "helper.py"
        py_file.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        await bus.publish(EventName.FILE_DROPPED, FileDroppedPayload(file_path=str(py_file)))
        assert nurturing.profile.trait_coder >= 1
        assert len(replies) == 1
        assert replies[-1].xp_delta == 15

        # 2. Screenshot captured -> sends BinaryContent(image/png) + rewards scholar & coder
        buf_file = tmp_path / "snip.png"
        Image.new("RGB", (64, 48), (20, 40, 80)).save(buf_file, format="PNG")
        png_bytes = buf_file.read_bytes()
        await bus.publish(
            EventName.SCREENSHOT_CAPTURED,
            ScreenshotCapturedPayload(
                image_bytes=png_bytes,
                mime_type="image/png",
                width=64,
                height=48,
            ),
        )
        assert len(seen_binary_parts) == 1
        assert seen_binary_parts[0].media_type == "image/png"
        assert seen_binary_parts[0].data == png_bytes
        assert nurturing.profile.trait_scholar >= 1

        # 3. Non-vision model error -> graceful bilingual guidance, zero crash
        def _non_vision_mock(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
            del messages, info
            raise RuntimeError("This model does not support image input / multimodal vision")

        cfg_en = AppConfig()
        cfg_en.pet.language = "en"
        orch_text_only = AgentOrchestrator(
            cfg_en,
            bus,
            nurturing,
            memory,
            registry,
            model=FunctionModel(_non_vision_mock),
        )
        fallback_reply = await orch_text_only.handle_screenshot_captured(
            ScreenshotCapturedPayload(
                image_bytes=png_bytes,
                mime_type="image/png",
                width=64,
                height=48,
            )
        )
        assert "vision-capable model" in fallback_reply.reply
        assert fallback_reply.emotion == "curious"
    finally:
        for unsub in unsubs:
            unsub()
        db.close()
