"""Headless Qt tests for src/ai_pet/ui/ (AST isolation, SpriteRenderer, PetWindow, ShibaTray)."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
import pytest

from ai_pet.core.event_bus import (
    AlertPayload,
    CreateTodoPayload,
    DndChangedPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    LevelUpPayload,
    PetInteractionPayload,
    PetPettedPayload,
    PositionPayload,
    RoamStepPayload,
    ShowReplyPayload,
    StateChangedPayload,
    StatsUpdatedPayload,
    TodoActionPayload,
    TodoItemView,
    TodosUpdatedPayload,
    TogglePayload,
    UserMessagePayload,
)
from ai_pet.ui.chat_bubble import ChatBubble
from ai_pet.ui.pet_window import PetWindow
from ai_pet.ui.sprite_renderer import DEFAULT_SPRITE_STATES, FSM_TO_SPRITE_STATE, SpriteRenderer
from ai_pet.ui.status_panel import StatusPanel
from ai_pet.ui.tray import ShibaTray, Tray

_FORBIDDEN_UI_MODULES = ("pydantic_ai", "google", "openai", "sqlite3")


def _make_mouse_event(
    event_type: QEvent.Type,
    local_pos: QPoint,
    global_pos: QPoint,
    button: Qt.MouseButton,
    buttons: Qt.MouseButton,
) -> QMouseEvent:
    return QMouseEvent(
        event_type,
        QPointF(local_pos),
        QPointF(global_pos),
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )


def test_ui_modules_have_zero_forbidden_imports_and_no_time_sleep(repo_root: Path) -> None:
    ui_files = sorted((repo_root / "src" / "ai_pet" / "ui").glob("*.py"))
    assert ui_files, "Expected ui/*.py modules to exist"

    for py_file in ui_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_mod = alias.name.split(".", 1)[0]
                    assert root_mod not in _FORBIDDEN_UI_MODULES, (
                        f"Forbidden import {alias.name!r} in UI module {py_file}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                root_mod = node.module.split(".", 1)[0]
                assert root_mod not in _FORBIDDEN_UI_MODULES, (
                    f"Forbidden from-import {node.module!r} in UI module {py_file}"
                )
                if node.module == "time":
                    imported_names = {alias.name for alias in node.names}
                    assert "sleep" not in imported_names, (
                        f"Forbidden time.sleep import in UI module {py_file}"
                    )
            elif isinstance(node, ast.Call):
                func = node.func
                if (
                    isinstance(func, ast.Attribute)
                    and func.attr == "sleep"
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "time"
                ):
                    raise AssertionError(f"Forbidden time.sleep() call in UI module {py_file}")


# ---------------------------------------------------------------------------
# SpriteRenderer tests
# ---------------------------------------------------------------------------


def test_sprite_renderer_preloads_all_8_states_and_maps_fsm_states(
    qapp: QApplication,
    sprites_dir: Path,
) -> None:
    del qapp
    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.0)

    assert renderer.is_using_fallback() is False
    for state_name in DEFAULT_SPRITE_STATES:
        assert state_name in renderer.available_states
        assert renderer.is_using_fallback(state_name) is False

    assert renderer.current_state == "idle"
    assert renderer.current_fps() == 5
    assert renderer.frame_size() == QSize(128, 128)
    assert not renderer.current_pixmap().isNull()

    # FSM_TO_SPRITE_STATE mapping
    assert FSM_TO_SPRITE_STATE["speaking"] == "happy"
    assert FSM_TO_SPRITE_STATE["dragging"] == "alert"

    renderer.set_state("speaking")
    assert renderer.current_state == "happy"
    assert renderer.current_fps() == 12

    renderer.set_state("dragging")
    assert renderer.current_state == "alert"
    assert renderer.current_fps() == 14

    renderer.set_state("sleeping")
    assert renderer.current_state == "sleeping"
    assert renderer.current_fps() == 4

    # advance_frame cycles frames
    first_img = renderer.current_pixmap().toImage()
    assert renderer.advance_frame() is True
    second_img = renderer.current_pixmap().toImage()
    assert first_img != second_img


def test_sprite_renderer_horizontal_flip_and_scaling(
    qapp: QApplication,
    sprites_dir: Path,
) -> None:
    del qapp
    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.5)
    assert renderer.frame_size() == QSize(192, 192)
    assert renderer.current_pixmap().size() == QSize(192, 192)

    renderer.set_state("walk", facing_right=True)
    right_img = renderer.current_pixmap().toImage()

    renderer.set_facing_right(False)
    assert renderer.facing_right is False
    left_img = renderer.current_pixmap().toImage()

    assert right_img != left_img


def test_sprite_renderer_missing_dir_and_bad_manifest_use_fallback(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    del qapp
    missing_renderer = SpriteRenderer(sprites_dir=tmp_path / "missing_sprites", scale=1.0)
    assert missing_renderer.is_using_fallback() is True
    for state_name in DEFAULT_SPRITE_STATES:
        missing_renderer.set_state(state_name)
        assert missing_renderer.is_using_fallback(state_name) is True
        pix = missing_renderer.current_pixmap()
        assert not pix.isNull()
        assert pix.size() == QSize(128, 128)

    # Path traversal in manifest.json should be skipped and fall back cleanly
    bad_dir = tmp_path / "bad_sprites"
    bad_dir.mkdir()
    manifest = {
        "version": 1,
        "canvas_size": [128, 128],
        "anchor": [64, 128],
        "states": {
            "idle": {"frames": ["../outside.png"], "fps": 5, "loop": True},
        },
    }
    (bad_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    fallback_renderer = SpriteRenderer(sprites_dir=bad_dir, scale=1.0)
    assert fallback_renderer.is_using_fallback("idle") is True
    assert not fallback_renderer.current_pixmap().isNull()


# ---------------------------------------------------------------------------
# PetWindow tests
# ---------------------------------------------------------------------------


def test_pet_window_flags_and_screen_boundary_clamping(
    qapp: QApplication,
    sprites_dir: Path,
    make_config,
) -> None:
    bus = EventBus()
    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.0)
    cfg = make_config(pet={"always_on_top": True})
    win = PetWindow(bus, renderer, cfg)

    try:
        flags = win.windowFlags()
        assert bool(flags & Qt.WindowType.FramelessWindowHint)
        assert bool(flags & Qt.WindowType.Tool)
        assert bool(flags & Qt.WindowType.WindowStaysOnTopHint)
        assert win.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) is True

        screen = qapp.primaryScreen()
        assert screen is not None
        avail = screen.availableGeometry()

        # Negative out-of-bounds clamped inside availableGeometry
        clamped_neg = win.clamp_position(QPoint(-5000, -5000))
        assert clamped_neg.x() >= avail.left()
        assert clamped_neg.y() >= avail.top()

        # Far bottom-right out-of-bounds clamped inside availableGeometry
        clamped_far = win.clamp_position(QPoint(99999, 99999))
        assert clamped_far.x() <= avail.left() + avail.width() - win.width()
        assert clamped_far.y() <= avail.top() + avail.height() - win.height()

        # center_on_primary_screen centers within availableGeometry
        win.move(clamped_neg)
        win.center_on_primary_screen()
        expected_x = avail.left() + (avail.width() - win.width()) // 2
        expected_y = avail.top() + (avail.height() - win.height()) // 2
        assert win.pos() == QPoint(expected_x, expected_y)

        # always_on_top=False omits WindowStaysOnTopHint
        cfg_no_top = make_config(pet={"always_on_top": False})
        win_no_top = PetWindow(bus, renderer, cfg_no_top)
        try:
            assert not bool(win_no_top.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        finally:
            win_no_top.cleanup()
            win_no_top.close()
    finally:
        win.cleanup()
        win.close()
        qapp.processEvents()


def test_pet_window_event_bus_handlers_and_cleanup(
    qapp: QApplication,
    sprites_dir: Path,
    make_config,
) -> None:
    bus = EventBus()
    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.0)
    win = PetWindow(bus, renderer, make_config())

    try:
        # STATE_CHANGED updates renderer using effective_visual_state
        bus.emit_nowait(
            EventName.STATE_CHANGED,
            StateChangedPayload(
                previous_state="idle",
                current_state="idle",
                reason="tired_changed",
                effective_visual_state="tired",
                is_tired=True,
            ),
        )
        assert renderer.current_state == "tired"

        # ROAM_STEP updates facing_right and moves window (clamped)
        start_pos = win.pos()
        bus.emit_nowait(
            EventName.ROAM_STEP,
            RoamStepPayload(dx=12, dy=0, facing_right=False),
        )
        assert renderer.facing_right is False
        assert win.pos() == win.clamp_position(start_pos + QPoint(12, 0))

        # RESET_POSITION recenters
        bus.emit_nowait(EventName.RESET_POSITION, None)
        screen = qapp.primaryScreen()
        assert screen is not None
        avail = screen.availableGeometry()
        expected_center = QPoint(
            avail.left() + (avail.width() - win.width()) // 2,
            avail.top() + (avail.height() - win.height()) // 2,
        )
        assert win.pos() == expected_center

        # TOGGLE_VISIBILITY hides and shows
        bus.emit_nowait(EventName.TOGGLE_VISIBILITY, TogglePayload(enabled=True))
        assert win.isVisible() is True
        bus.emit_nowait(EventName.TOGGLE_VISIBILITY, TogglePayload(enabled=None))
        assert win.isVisible() is False

        # After cleanup(), timer stops and EventBus handlers are unsubscribed
        win.cleanup()
        assert win._anim_timer.isActive() is False
        bus.emit_nowait(
            EventName.STATE_CHANGED,
            StateChangedPayload(
                previous_state="tired",
                current_state="happy",
                effective_visual_state="happy",
            ),
        )
        assert renderer.current_state == "tired"
    finally:
        win.cleanup()
        win.close()
        qapp.processEvents()


def test_pet_window_mouse_interactions_and_context_menu(
    qapp: QApplication,
    sprites_dir: Path,
    make_config,
) -> None:
    bus = EventBus()
    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.0)
    win = PetWindow(bus, renderer, make_config())

    clicks: list[PetInteractionPayload] = []
    dbl_clicks: list[PetInteractionPayload] = []
    drag_starts: list[PositionPayload] = []
    drag_ends: list[PositionPayload] = []
    petted: list[PetPettedPayload] = []
    menu_events: list[tuple[EventName, object]] = []

    bus.subscribe(EventName.PET_CLICKED, clicks.append)
    bus.subscribe(EventName.PET_DOUBLE_CLICKED, dbl_clicks.append)
    bus.subscribe(EventName.DRAG_STARTED, drag_starts.append)
    bus.subscribe(EventName.DRAG_ENDED, drag_ends.append)
    bus.subscribe(EventName.PET_PETTED, petted.append)
    for ev in (
        EventName.OPEN_CHAT_INPUT,
        EventName.REQUEST_SCREENSHOT,
        EventName.USER_MESSAGE,
        EventName.CREATE_TODO,
        EventName.FEED_PET,
        EventName.NAP_REQUESTED,
        EventName.WAKE_REQUESTED,
        EventName.OPEN_STATUS_PANEL,
        EventName.TOGGLE_DND,
        EventName.RESET_POSITION,
        EventName.APP_QUIT_REQUESTED,
    ):
        bus.subscribe(ev, lambda payload, name=ev: menu_events.append((name, payload)))

    try:
        win.center_on_primary_screen()
        origin = win.pos()

        # 1. Single left click without drag -> PET_CLICKED
        win.mousePressEvent(
            _make_mouse_event(
                QEvent.Type.MouseButtonPress,
                QPoint(32, 32),
                origin + QPoint(32, 32),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
            )
        )
        win.mouseReleaseEvent(
            _make_mouse_event(
                QEvent.Type.MouseButtonRelease,
                QPoint(33, 32),
                origin + QPoint(33, 32),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
            )
        )
        assert len(clicks) == 1
        assert clicks[0].button == "left"

        # 2. Double click -> PET_DOUBLE_CLICKED (release does not double-emit PET_CLICKED)
        win.mouseDoubleClickEvent(
            _make_mouse_event(
                QEvent.Type.MouseButtonDblClick,
                QPoint(40, 40),
                origin + QPoint(40, 40),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
            )
        )
        win.mouseReleaseEvent(
            _make_mouse_event(
                QEvent.Type.MouseButtonRelease,
                QPoint(40, 40),
                origin + QPoint(40, 40),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
            )
        )
        assert len(dbl_clicks) == 1
        assert len(clicks) == 1

        # 3. Drag past threshold -> DRAG_STARTED, move clamped, DRAG_ENDED
        press_global = origin + QPoint(50, 50)
        win.mousePressEvent(
            _make_mouse_event(
                QEvent.Type.MouseButtonPress,
                QPoint(50, 50),
                press_global,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
            )
        )
        win.mouseMoveEvent(
            _make_mouse_event(
                QEvent.Type.MouseMove,
                QPoint(80, 70),
                press_global + QPoint(30, 20),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
            )
        )
        win.mouseReleaseEvent(
            _make_mouse_event(
                QEvent.Type.MouseButtonRelease,
                QPoint(80, 70),
                press_global + QPoint(30, 20),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
            )
        )
        assert len(drag_starts) == 1
        assert len(drag_ends) == 1
        assert win.pos() == win.clamp_position(origin + QPoint(30, 20))

        # 4. Horizontal cursor rub across pet -> PET_PETTED
        for hover_x in (20, 60, 20, 60):
            win.mouseMoveEvent(
                _make_mouse_event(
                    QEvent.Type.MouseMove,
                    QPoint(hover_x, 40),
                    win.pos() + QPoint(hover_x, 40),
                    Qt.MouseButton.NoButton,
                    Qt.MouseButton.NoButton,
                )
            )
        assert len(petted) == 1
        assert 0.5 <= petted[0].intensity <= 2.0

        # 5. Context menu actions emit expected events (all 10 Phase 1 + Phase 2/3 keys)
        menu = win.create_context_menu()
        actions_by_key = {
            act.data(): act for act in menu.actions() if not act.isSeparator() and act.data()
        }
        expected_keys = {
            "open_chat_input",
            "screenshot_qa",
            "translate_clipboard",
            "summarize_clipboard",
            "system_stats",
            "start_pomodoro",
            "feed_pet",
            "nap_requested",
            "wake_requested",
            "open_status_panel",
            "toggle_dnd",
            "reset_position",
            "quit",
        }
        assert set(actions_by_key.keys()) == expected_keys
        ordered_keys = (
            "open_chat_input",
            "screenshot_qa",
            "translate_clipboard",
            "summarize_clipboard",
            "system_stats",
            "start_pomodoro",
            "feed_pet",
            "nap_requested",
            "wake_requested",
            "open_status_panel",
            "toggle_dnd",
            "reset_position",
            "quit",
        )
        for key in ordered_keys:
            actions_by_key[key].trigger()

        emitted_names = [name for name, _payload in menu_events]
        assert emitted_names == [
            EventName.OPEN_CHAT_INPUT,
            EventName.REQUEST_SCREENSHOT,
            EventName.USER_MESSAGE,
            EventName.USER_MESSAGE,
            EventName.USER_MESSAGE,
            EventName.CREATE_TODO,
            EventName.FEED_PET,
            EventName.NAP_REQUESTED,
            EventName.WAKE_REQUESTED,
            EventName.OPEN_STATUS_PANEL,
            EventName.TOGGLE_DND,
            EventName.RESET_POSITION,
            EventName.APP_QUIT_REQUESTED,
        ]
        assert isinstance(menu_events[2][1], UserMessagePayload)
        assert menu_events[2][1].quick_action == "translate_clipboard"
        assert isinstance(menu_events[3][1], UserMessagePayload)
        assert menu_events[3][1].quick_action == "summarize_clipboard"
        assert isinstance(menu_events[4][1], UserMessagePayload)
        assert menu_events[4][1].quick_action == "system_stats"
        assert isinstance(menu_events[5][1], CreateTodoPayload)
        assert menu_events[5][1].kind == "pomodoro"
        assert menu_events[5][1].due_minutes == 25
        assert isinstance(menu_events[6][1], FeedPetPayload)
        assert menu_events[6][1].snack == "cookie"
        assert isinstance(menu_events[10][1], TogglePayload)
    finally:
        win.cleanup()
        win.close()
        qapp.processEvents()


# ---------------------------------------------------------------------------
# ShibaTray / Tray tests
# ---------------------------------------------------------------------------


def test_shiba_tray_actions_dnd_sync_and_cleanup(
    qapp: QApplication,
    make_config,
) -> None:
    assert Tray is ShibaTray
    bus = EventBus()
    tray = ShibaTray(bus, make_config())

    emitted: list[tuple[EventName, object]] = []
    for ev in (
        EventName.TOGGLE_VISIBILITY,
        EventName.RESET_POSITION,
        EventName.TOGGLE_DND,
        EventName.OPEN_STATUS_PANEL,
        EventName.OPEN_SETTINGS,
        EventName.APP_QUIT_REQUESTED,
    ):
        bus.subscribe(ev, lambda payload, name=ev: emitted.append((name, payload)))

    try:
        actions = tray.actions_map
        assert set(actions.keys()) == {
            "toggle_visibility",
            "reset_position",
            "toggle_dnd",
            "toggle_mute",
            "open_status_panel",
            "open_settings",
            "quit",
        }

        assert actions["toggle_dnd"].isChecked() is False
        assert actions["toggle_mute"].isChecked() is False

        actions["toggle_visibility"].trigger()
        actions["reset_position"].trigger()
        actions["toggle_dnd"].trigger()
        actions["open_status_panel"].trigger()
        actions["open_settings"].trigger()
        actions["quit"].trigger()

        assert [name for name, _ in emitted] == [
            EventName.TOGGLE_VISIBILITY,
            EventName.RESET_POSITION,
            EventName.TOGGLE_DND,
            EventName.OPEN_STATUS_PANEL,
            EventName.OPEN_SETTINGS,
            EventName.APP_QUIT_REQUESTED,
        ]
        # Checkable QAction toggled to True when triggered above
        assert actions["toggle_dnd"].isChecked() is True

        # Activation via Trigger / DoubleClick emits TOGGLE_VISIBILITY
        emitted.clear()
        tray._on_activated(QSystemTrayIcon.ActivationReason.Trigger)
        tray._on_activated(QSystemTrayIcon.ActivationReason.DoubleClick)
        assert [name for name, _ in emitted] == [
            EventName.TOGGLE_VISIBILITY,
            EventName.TOGGLE_VISIBILITY,
        ]

        # DND_CHANGED updates checked state without re-emitting TOGGLE_DND
        emitted.clear()
        bus.emit_nowait(EventName.DND_CHANGED, DndChangedPayload(enabled=False))
        assert actions["toggle_dnd"].isChecked() is False
        assert emitted == []

        bus.emit_nowait(EventName.DND_CHANGED, DndChangedPayload(enabled=True))
        assert actions["toggle_dnd"].isChecked() is True
        assert emitted == []

        # cleanup() unsubscribes and hides
        tray.cleanup()
        bus.emit_nowait(EventName.DND_CHANGED, DndChangedPayload(enabled=False))
        assert actions["toggle_dnd"].isChecked() is True
    finally:
        tray.cleanup()
        qapp.processEvents()


# ---------------------------------------------------------------------------
# Iteration 2 regression tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("canvas_literal", "anchor_literal", "fps_literal"),
    [
        ("[NaN, 128]", "[NaN, 128]", "NaN"),
        ("[Infinity, 128]", "[64, Infinity]", "Infinity"),
        ("[true, 128]", "[true, 128]", "true"),
    ],
)
def test_sprite_renderer_handles_nan_infinity_bool_in_manifest(
    qapp: QApplication,
    tmp_path: Path,
    canvas_literal: str,
    anchor_literal: str,
    fps_literal: str,
) -> None:
    del qapp
    bad_dir = tmp_path / "weird_manifest"
    bad_dir.mkdir()
    manifest_text = (
        "{\n"
        '  "version": 1,\n'
        f'  "canvas_size": {canvas_literal},\n'
        f'  "anchor": {anchor_literal},\n'
        '  "states": {\n'
        f'    "idle": {{"frames": [], "fps": {fps_literal}, "loop": true, "anchor": {anchor_literal}}},\n'
        f'    "walk": {{"frames": [], "fps": {fps_literal}, "loop": true}}\n'
        "  }\n"
        "}\n"
    )
    (bad_dir / "manifest.json").write_text(manifest_text, encoding="utf-8")

    renderer = SpriteRenderer(sprites_dir=bad_dir, scale=1.0)
    assert renderer.frame_size() == QSize(128, 128)
    assert renderer.current_state == "idle"
    assert renderer.current_fps() == 5
    assert renderer._states["idle"].anchor == (64, 128)
    assert not renderer.current_pixmap().isNull()

    renderer.set_state("walk")
    assert renderer.current_fps() == 12
    assert not renderer.current_pixmap().isNull()


def test_pet_window_first_rub_triggers_when_monotonic_under_two_seconds(
    qapp: QApplication,
    sprites_dir: Path,
    make_config,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now_box = [1.0]
    monkeypatch.setattr("ai_pet.ui.pet_window.time.monotonic", lambda: now_box[0])

    bus = EventBus()
    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.0)
    win = PetWindow(bus, renderer, make_config())
    petted: list[PetPettedPayload] = []
    bus.subscribe(EventName.PET_PETTED, petted.append)

    try:
        for hover_x in (20, 60, 20, 60):
            win.mouseMoveEvent(
                _make_mouse_event(
                    QEvent.Type.MouseMove,
                    QPoint(hover_x, 40),
                    win.pos() + QPoint(hover_x, 40),
                    Qt.MouseButton.NoButton,
                    Qt.MouseButton.NoButton,
                )
            )
        assert len(petted) == 1
        assert 0.5 <= petted[0].intensity <= 2.0

        # Immediate second rub within cooldown (< 2.0s later) must remain suppressed
        now_box[0] = 1.5
        for hover_x in (20, 60, 20, 60):
            win.mouseMoveEvent(
                _make_mouse_event(
                    QEvent.Type.MouseMove,
                    QPoint(hover_x, 40),
                    win.pos() + QPoint(hover_x, 40),
                    Qt.MouseButton.NoButton,
                    Qt.MouseButton.NoButton,
                )
            )
        assert len(petted) == 1
    finally:
        win.cleanup()
        win.close()
        qapp.processEvents()


def test_pet_window_multiscreen_negative_coordinate_clamp_position(
    qapp: QApplication,
    sprites_dir: Path,
    make_config,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeScreen:
        def __init__(self, geom: QRect) -> None:
            self._geom = geom

        def availableGeometry(self) -> QRect:
            return QRect(self._geom)

        def geometry(self) -> QRect:
            return QRect(self._geom)

    left_screen = _FakeScreen(QRect(-1920, 0, 1920, 1040))
    primary_screen = _FakeScreen(QRect(0, 40, 1920, 1040))

    bus = EventBus()
    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.0)
    win = PetWindow(bus, renderer, make_config())

    try:
        monkeypatch.setattr(QGuiApplication, "screens", lambda: [left_screen, primary_screen])
        monkeypatch.setattr(QGuiApplication, "primaryScreen", lambda: primary_screen)

        # Position inside left secondary screen preserves negative X coordinates
        inside_left = QPoint(-960, 400)
        assert win.clamp_position(inside_left) == inside_left

        # Out-of-bounds to the left of left_screen clamps to left_screen.left() (-1920)
        far_left = QPoint(-2500, 400)
        assert win.clamp_position(far_left) == QPoint(-1920, 400)

        # Above primary_screen's top availableGeometry (y=40) clamps to y=40
        above_primary = QPoint(500, 10)
        assert win.clamp_position(above_primary) == QPoint(500, 40)

        # Far bottom-right clamps within primary_screen bounds
        far_right = QPoint(5000, 5000)
        assert win.clamp_position(far_right) == QPoint(
            1920 - win.width(),
            40 + 1040 - win.height(),
        )
    finally:
        win.cleanup()
        win.close()
        qapp.processEvents()


def test_pet_window_create_context_menu_sets_delete_on_close(
    qapp: QApplication,
    sprites_dir: Path,
    make_config,
) -> None:
    bus = EventBus()
    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.0)
    win = PetWindow(bus, renderer, make_config())

    try:
        menu = win.create_context_menu()
        assert menu.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose) is True
    finally:
        win.cleanup()
        win.close()
        qapp.processEvents()



# ---------------------------------------------------------------------------
# Phase 2/3 Headless UI tests: ChatBubble & StatusPanel
# ---------------------------------------------------------------------------


def test_chat_bubble_input_reply_xp_copy_alert_reposition_and_cleanup(
    qapp: QApplication,
    make_config,
) -> None:
    bus = EventBus()
    bubble = ChatBubble(bus, make_config(pet={"name": "柴柴", "always_on_top": True}))

    user_messages: list[UserMessagePayload] = []
    alert_dismissed: list[object] = []
    bus.subscribe(EventName.USER_MESSAGE, user_messages.append)
    bus.subscribe(EventName.ALERT_DISMISSED, alert_dismissed.append)

    try:
        # Window flags
        flags = bubble.windowFlags()
        assert bool(flags & Qt.WindowType.FramelessWindowHint)
        assert bool(flags & Qt.WindowType.Tool)
        assert bool(flags & Qt.WindowType.WindowStaysOnTopHint)
        assert bubble.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) is True

        # OPEN_CHAT_INPUT opens bubble with default greeting
        bus.emit_nowait(EventName.OPEN_CHAT_INPUT, None)
        assert bubble.isVisible() is True
        assert "柴柴" in bubble.reply_text

        # Empty input is rejected and emits nothing
        assert bubble.submit_text("   ") is False
        assert user_messages == []

        # Submitting via input_edit + send_button emits USER_MESSAGE and enters thinking state
        bubble.input_edit.setText("幫我看電腦狀態")
        bubble.send_button.click()
        assert bubble.input_edit.text() == ""
        assert bubble.is_thinking is True
        assert len(user_messages) == 1
        assert user_messages[0] == UserMessagePayload(text="幫我看電腦狀態", quick_action=None)

        # Quick translate button emits USER_MESSAGE with quick_action="translate_clipboard"
        bubble.translate_button.click()
        assert len(user_messages) == 2
        assert user_messages[1].quick_action == "translate_clipboard"

        # SHOW_REPLY renders reply, emotion badge, +XP badge, and enables copy button
        bus.emit_nowait(
            EventName.SHOW_REPLY,
            ShowReplyPayload(
                reply="翻譯完成：你好世界",
                emotion="proud",
                action="cheer",
                xp_delta=15,
                clipboard_text="你好世界",
            ),
        )
        assert bubble.is_thinking is False
        assert bubble.reply_text == "翻譯完成：你好世界"
        assert bubble.emotion_text == "得意"
        assert bubble.xp_badge_text == "+15 XP"
        assert bubble._xp_label.isHidden() is False
        assert bubble.copy_button.isEnabled() is True

        # 1-click copy prefers clipboard_text and writes to QApplication.clipboard()
        copied = bubble.copy_last_reply()
        assert copied == "你好世界"
        assert bubble.copy_button.text() == "已複製"
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            assert clipboard.text() == "你好世界"

        # SHOW_REPLY without clipboard_text falls back to reply text and hides +XP when xp_delta=0
        bus.emit_nowait(
            EventName.SHOW_REPLY,
            ShowReplyPayload(reply="純文字回覆內容", emotion="happy", xp_delta=0),
        )
        assert bubble.xp_badge_text == ""
        assert bubble._xp_label.isHidden() is True
        assert bubble.copy_last_reply() == "純文字回覆內容"

        # ALERT enters alert mode; closing emits ALERT_DISMISSED
        bus.emit_nowait(
            EventName.ALERT,
            AlertPayload(title="番茄鐘完成", message="起來伸懶腰！", duration_s=5.0),
        )
        assert "番茄鐘完成" in bubble.reply_text
        assert bubble.emotion_text == "提醒"
        bubble._close_button.click()
        assert bubble.isVisible() is False
        assert len(alert_dismissed) == 1

        # reposition_near clamps strictly inside primary screen availableGeometry
        screen = qapp.primaryScreen()
        assert screen is not None
        avail = screen.availableGeometry()
        avail_right = avail.left() + avail.width()
        avail_bottom = avail.top() + avail.height()

        for anchor in (
            QRect(-5000, -5000, 128, 128),
            QRect(avail.left(), avail.top(), 128, 128),
            QRect(99999, 99999, 128, 128),
        ):
            bubble.reposition_near(anchor)
            pos = bubble.pos()
            assert pos.x() >= avail.left()
            assert pos.y() >= avail.top()
            assert pos.x() + bubble.width() <= avail_right
            assert pos.y() + bubble.height() <= avail_bottom

        # cleanup stops timers, hides bubble, and unsubscribes EventBus handlers
        bubble.cleanup()
        assert bubble.isVisible() is False
        assert bubble._auto_hide_timer.isActive() is False
        assert bubble._xp_hide_timer.isActive() is False
        assert bubble._copy_feedback_timer.isActive() is False

        bus.emit_nowait(
            EventName.SHOW_REPLY,
            ShowReplyPayload(reply="cleanup 後不應顯示", emotion="neutral"),
        )
        assert bubble.reply_text != "cleanup 後不應顯示"
    finally:
        bubble.cleanup()
        bubble.close()
        qapp.processEvents()


def test_status_panel_stats_todos_level_up_actions_and_cleanup(
    qapp: QApplication,
    make_config,
) -> None:
    bus = EventBus()
    panel = StatusPanel(bus, make_config(pet={"name": "柴柴"}))

    petted: list[PetPettedPayload] = []
    fed: list[FeedPetPayload] = []
    created_todos: list[CreateTodoPayload] = []
    completed_todos: list[TodoActionPayload] = []
    requested_todos: list[object] = []

    bus.subscribe(EventName.PET_PETTED, petted.append)
    bus.subscribe(EventName.FEED_PET, fed.append)
    bus.subscribe(EventName.CREATE_TODO, created_todos.append)
    bus.subscribe(EventName.COMPLETE_TODO, completed_todos.append)
    bus.subscribe(EventName.REQUEST_TODOS, requested_todos.append)

    try:
        # OPEN_STATUS_PANEL shows panel and emits REQUEST_TODOS
        bus.emit_nowait(EventName.OPEN_STATUS_PANEL, None)
        assert panel.isVisible() is True
        assert len(requested_todos) == 1

        # STATS_UPDATED updates level, bars, affinity, and 3 trait badges
        stats = StatsUpdatedPayload(
            level=3,
            xp=120,
            xp_next=417,
            energy=64,
            mood=88,
            affinity=42,
            trait_coder=5,
            trait_scholar=3,
            trait_organizer=7,
            leveled_up=False,
        )
        bus.emit_nowait(EventName.STATS_UPDATED, stats)
        assert panel.last_stats == stats
        assert panel.level_text == "Lv. 3"
        assert panel.xp_bar.maximum() == 417
        assert panel.xp_bar.value() == 120
        assert panel.energy_bar.value() == 64
        assert panel.mood_bar.value() == 88
        assert panel.affinity_text == "42"
        assert "5" in panel.trait_coder_text
        assert "3" in panel.trait_scholar_text
        assert "7" in panel.trait_organizer_text

        # LEVEL_UP updates level badge and shows celebration banner
        bus.emit_nowait(EventName.LEVEL_UP, LevelUpPayload(new_level=4, total_xp=770))
        assert panel.level_text == "Lv. 4"
        assert panel._level_up_banner.isHidden() is False
        assert "Lv. 4" in panel._level_up_banner.text()

        # Quick interaction buttons emit PET_PETTED, FEED_PET, CREATE_TODO(pomodoro)
        panel.pet_button.click()
        panel.feed_button.click()
        panel.pomodoro_button.click()
        assert len(petted) == 1
        assert len(fed) == 1 and fed[0].snack == "cookie"
        assert len(created_todos) == 1
        assert created_todos[0].kind == "pomodoro"
        assert created_todos[0].due_minutes == 25

        # Adding a todo via input box + button (empty ignored)
        assert panel.add_todo("   ") is False
        assert len(created_todos) == 1

        panel.todo_input.setText("寫完 Phase 3 整合測試")
        panel.add_todo_button.click()
        assert panel.todo_input.text() == ""
        assert len(created_todos) == 2
        assert created_todos[1] == CreateTodoPayload(title="寫完 Phase 3 整合測試", kind="todo")

        # TODOS_UPDATED populates list without spuriously emitting COMPLETE_TODO
        todos_payload = TodosUpdatedPayload(
            items=(
                TodoItemView(id=10, title="寫完 Phase 3 整合測試", kind="todo", status="pending"),
                TodoItemView(id=11, title="已完成的舊任務", kind="reminder", status="done", due_at="2026-12-04T12:00"),
            )
        )
        bus.emit_nowait(EventName.TODOS_UPDATED, todos_payload)
        assert panel.todo_list.count() == 2
        assert completed_todos == []

        first_item = panel.todo_list.item(0)
        second_item = panel.todo_list.item(1)
        assert first_item is not None and first_item.checkState() == Qt.CheckState.Unchecked
        assert second_item is not None and second_item.checkState() == Qt.CheckState.Checked

        # Checking pending item emits COMPLETE_TODO once
        first_item.setCheckState(Qt.CheckState.Checked)
        assert completed_todos == [TodoActionPayload(todo_id=10)]

        # Double-clicking already-done item does NOT re-emit COMPLETE_TODO
        panel._on_todo_item_double_clicked(second_item)
        assert completed_todos == [TodoActionPayload(todo_id=10)]

        # cleanup stops timer, hides panel, and unsubscribes EventBus handlers
        panel.cleanup()
        assert panel.isVisible() is False
        assert panel._level_up_timer.isActive() is False

        bus.emit_nowait(EventName.LEVEL_UP, LevelUpPayload(new_level=99, total_xp=99999))
        assert panel.level_text == "Lv. 4"
    finally:
        panel.cleanup()
        panel.close()
        qapp.processEvents()
