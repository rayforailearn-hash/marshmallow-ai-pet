"""Tests for Style 2 Floating Orbit Bubble RadialMenu, Option B outer-arc submenus, and Settings customizer."""

from __future__ import annotations

import asyncio
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication
import pytest

from ai_pet.config import (
    ALL_RADIAL_MENU_ACTIONS,
    AppConfig,
    DEFAULT_RADIAL_MENU_ACTIONS,
    PetSettings,
    load_config,
)
from ai_pet.core.event_bus import (
    CreateTodoPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    SkinChangedPayload,
    TogglePayload,
    UserMessagePayload,
)
from ai_pet.main import create_app_components, shutdown_components
from ai_pet.ui.chat_bubble import ChatBubble
from ai_pet.ui.pet_window import PetWindow
from ai_pet.ui.radial_menu import RadialMenu, SUBMENU_GROUPS
from ai_pet.ui.sprite_renderer import SpriteRenderer
from ai_pet.ui.style_helpers import build_input_controls_qss


def test_radial_menu_config_validation_and_defaults() -> None:
    cfg = AppConfig()
    assert tuple(cfg.pet.radial_menu_actions) == DEFAULT_RADIAL_MENU_ACTIONS
    assert len(cfg.pet.radial_menu_actions) == 8

    # Deduplicates & ignores unknown keys
    p1 = PetSettings(
        radial_menu_actions=[
            "open_chat_input",
            "open_chat_input",
            "unknown_key",
            "feed_pet",
            "toggle_skin",
            "quit",
        ]
    )
    assert p1.radial_menu_actions == ["open_chat_input", "feed_pet", "toggle_skin", "quit"]

    # Fewer than 3 valid items falls back to defaults
    p2 = PetSettings(radial_menu_actions=["open_chat_input", "feed_pet"])
    assert tuple(p2.radial_menu_actions) == DEFAULT_RADIAL_MENU_ACTIONS

    # More than 8 valid items caps at 8
    p3 = PetSettings(radial_menu_actions=list(ALL_RADIAL_MENU_ACTIONS))
    assert len(p3.radial_menu_actions) == 8


def test_radial_menu_style2_bubbles_outer_arc_submenus_and_corner_clamping(
    qapp: QApplication,
    make_config,
) -> None:
    bus = EventBus()
    emitted: list[tuple[EventName, object]] = []
    for ev in (
        EventName.OPEN_CHAT_INPUT,
        EventName.OPEN_TODO_BUBBLE,
        EventName.REQUEST_SCREENSHOT,
        EventName.CREATE_TODO,
        EventName.FEED_PET,
        EventName.NAP_REQUESTED,
        EventName.WAKE_REQUESTED,
        EventName.OPEN_STATUS_PANEL,
        EventName.USER_MESSAGE,
        EventName.SET_SKIN,
        EventName.TOGGLE_DND,
        EventName.OPEN_SETTINGS,
        EventName.RESET_POSITION,
        EventName.APP_QUIT_REQUESTED,
    ):
        bus.subscribe(ev, lambda payload, name=ev: emitted.append((name, payload)))

    menu = RadialMenu(bus, make_config())
    try:
        screen = qapp.primaryScreen()
        assert screen is not None
        avail = screen.availableGeometry()

        # 1. Park pet in extreme bottom-right corner -> menu + outer submenu MUST stay inside avail
        corner_pet = QRect(avail.right() - 128, avail.bottom() - 128, 128, 128)
        menu.open_around(corner_pet, current_state="idle", current_skin="storybook")
        assert menu.isVisible() is True
        assert len(menu.main_bubbles) == 8
        assert len(menu.sub_bubbles) == 0

        vis_main = menu.visible_screen_rect()
        assert vis_main.left() >= avail.left()
        assert vis_main.top() >= avail.top()
        assert vis_main.right() <= avail.right()
        assert vis_main.bottom() <= avail.bottom()

        # 2. Click "more_group" -> Option B outer arc opens with all 6 sub-bubbles & stays in bounds!
        more_node = next(n for n in menu.main_bubbles if n.key == "more_group")
        menu.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                more_node.center,
                QPointF(menu.pos()) + more_node.center,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        assert menu.active_group == "more_group"
        assert len(menu.sub_bubbles) == len(SUBMENU_GROUPS["more_group"])
        vis_sub = menu.visible_screen_rect()
        assert vis_sub.left() >= avail.left()
        assert vis_sub.top() >= avail.top()
        assert vis_sub.right() <= avail.right()
        assert vis_sub.bottom() <= avail.bottom()

        # 3. Esc collapses submenu first, second Esc closes entire menu
        menu.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        assert menu.isVisible() is True
        assert menu.active_group is None
        menu.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        assert menu.isVisible() is False

        # 4. Triggering outer sub-bubble ("toggle_skin") emits SET_SKIN and closes menu
        menu.open_around(corner_pet, current_state="idle", current_skin="storybook")
        menu.toggle_group("more_group")
        skin_node = next(n for n in menu.sub_bubbles if n.key == "toggle_skin")
        menu.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                skin_node.center,
                QPointF(menu.pos()) + skin_node.center,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        assert menu.isVisible() is False
        assert emitted[-1][0] == EventName.SET_SKIN
        assert isinstance(emitted[-1][1], SkinChangedPayload)
        assert emitted[-1][1].skin == "flocked_3d"

        # 5. Main ring default includes open_todo_bubble; more_group includes dynamic nap_or_wake
        menu.open_around(corner_pet, current_state="idle")
        todo_node = next(n for n in menu.main_bubbles if n.key == "open_todo_bubble")
        assert todo_node.label == "待辦"
        menu.trigger_action_key("open_todo_bubble")
        assert emitted[-1][0] == EventName.OPEN_TODO_BUBBLE

        menu.open_around(corner_pet, current_state="idle")
        menu.toggle_group("more_group")
        nap_node = next(n for n in menu.sub_bubbles if n.key == "nap_or_wake")
        assert nap_node.label == "小睡"
        menu.trigger_action_key("nap_or_wake")
        assert emitted[-1][0] == EventName.NAP_REQUESTED

        menu.set_language("en")
        menu.open_around(corner_pet, current_state="sleeping")
        menu.toggle_group("more_group")
        wake_node = next(n for n in menu.sub_bubbles if n.key == "nap_or_wake")
        assert wake_node.label == "Wake"
        menu.trigger_action_key("nap_or_wake")
        assert emitted[-1][0] == EventName.WAKE_REQUESTED

        # 6. Clipboard submenu triggers translate_clipboard & Pomodoro triggers CREATE_TODO
        menu.open_around(corner_pet)
        menu.toggle_group("clipboard_group")
        assert len(menu.sub_bubbles) == 2
        menu.trigger_action_key("translate_clipboard")
        assert emitted[-1][0] == EventName.USER_MESSAGE
        assert isinstance(emitted[-1][1], UserMessagePayload)
        assert emitted[-1][1].quick_action == "translate_clipboard"

        menu.open_around(corner_pet)
        menu.trigger_action_key("start_pomodoro")
        assert emitted[-1][0] == EventName.CREATE_TODO
        assert isinstance(emitted[-1][1], CreateTodoPayload)
        assert emitted[-1][1].kind == "pomodoro"

        # 7. Clicking empty center closes cleanly
        menu.open_around(corner_pet)
        center_pt = QPointF(menu.width() * 0.5, menu.height() * 0.5)
        menu.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                center_pt,
                QPointF(menu.pos()) + center_pt,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        assert menu.isVisible() is False
    finally:
        menu.cleanup()
        menu.close()
        qapp.processEvents()


def test_pet_window_right_click_toggles_radial_menu(
    qapp: QApplication,
    sprites_dir: Path,
    make_config,
) -> None:
    bus = EventBus()
    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.0)
    win = PetWindow(bus, renderer, make_config())
    try:
        assert win.radial_menu.isVisible() is False
        origin = win.pos()
        win.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                QPointF(64, 64),
                QPointF(origin + QPoint(64, 64)),
                Qt.MouseButton.RightButton,
                Qt.MouseButton.RightButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        assert win.radial_menu.isVisible() is True

        # Second right-click toggles it closed
        win.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                QPointF(64, 64),
                QPointF(origin + QPoint(64, 64)),
                Qt.MouseButton.RightButton,
                Qt.MouseButton.RightButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        assert win.radial_menu.isVisible() is False
    finally:
        win.cleanup()
        win.close()
        qapp.processEvents()


@pytest.mark.asyncio
async def test_settings_dialog_radial_customizer_reorder_guard_and_live_apply(
    qapp: QApplication,
    tmp_path: Path,
    make_config,
) -> None:
    cfg_file = tmp_path / "radial_config.yaml"
    loop = asyncio.get_running_loop()
    components = create_app_components(
        config=make_config(),
        app=qapp,
        loop=loop,
        start_tick=False,
        start_scheduler=False,
        db_path=":memory:",
        config_path=cfg_file,
    )
    try:
        dlg = components.settings_dialog
        assert dlg.tabs.count() == 5
        assert dlg.tabs.tabText(4) == "轉盤選單"

        # Switching language updates tab title and radial descriptions live
        dlg.set_language("en")
        assert dlg.tabs.tabText(4) == "Radial Menu"
        dlg.set_language("zh_TW")

        # Unchecking down to 2 items triggers validation error on save
        for idx in range(dlg.radial_list.count()):
            item = dlg.radial_list.item(idx)
            assert item is not None
            item.setCheckState(Qt.CheckState.Checked if idx < 2 else Qt.CheckState.Unchecked)
        assert dlg.save_settings() is False
        assert dlg.error_banner.isHidden() is False

        # Reset defaults -> 8 items; move item 1 ("screenshot_qa") up to slot 0 & pin "toggle_skin"
        dlg.radial_reset_button.click()
        assert tuple(dlg.selected_radial_actions()) == DEFAULT_RADIAL_MENU_ACTIONS

        # Uncheck "more_group" and check "toggle_skin" so user customizes their own 8-slot wheel
        for idx in range(dlg.radial_list.count()):
            item = dlg.radial_list.item(idx)
            assert item is not None
            key = item.data(Qt.ItemDataRole.UserRole)
            if key == "more_group":
                item.setCheckState(Qt.CheckState.Unchecked)
            elif key == "toggle_skin":
                item.setCheckState(Qt.CheckState.Checked)

        # Move row 1 ("screenshot_qa") up to row 0
        dlg.radial_list.setCurrentRow(1)
        dlg.radial_move_up_button.click()
        custom_order = dlg.selected_radial_actions()
        assert custom_order[0] == "screenshot_qa"
        assert "toggle_skin" in custom_order
        assert "more_group" not in custom_order
        assert len(custom_order) == 8

        assert dlg.save_settings() is True
        await asyncio.sleep(0.05)

        # Live-applied to PetWindow.radial_menu & persisted to config.yaml!
        assert list(components.window.radial_menu.actions) == custom_order
        reloaded = load_config(cfg_file, env_path=None)
        assert reloaded.pet.radial_menu_actions == custom_order
    finally:
        shutdown_components(components, stop_loop=False)
        qapp.processEvents()


def test_radial_menu_wider_radius_auto_closes_chat_bubble_and_spinbox_icons_exist(
    qapp: QApplication,
    sprites_dir: Path,
    repo_root: Path,
    make_config,
) -> None:
    # 1. Wider comfortable orbit radius clear of 128x128 pet sprite
    assert RadialMenu._MAIN_RADIUS >= 110.0
    assert RadialMenu._SUB_RADIUS >= 170.0

    # 2. SpinBox / ComboBox custom arrow icons exist & QSS references them cleanly
    icons_dir = repo_root / "assets" / "icons"
    for fname in ("arrow_up.png", "arrow_down.png", "chevron_down.png"):
        assert (icons_dir / fname).is_file(), f"Missing UI control icon: {fname}"
    qss = build_input_controls_qss()
    assert "arrow_up.png" in qss
    assert "arrow_down.png" in qss
    assert "chevron_down.png" in qss

    # 3. Opening RadialMenu auto-hides ChatBubble, and opening ChatBubble closes RadialMenu
    bus = EventBus()
    cfg = make_config()
    renderer = SpriteRenderer(sprites_dir=sprites_dir, scale=1.0)
    win = PetWindow(bus, renderer, cfg)
    bubble = ChatBubble(bus, cfg)
    try:
        bubble.open_input()
        assert bubble.isVisible() is True

        origin = win.pos()
        win.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                QPointF(64, 64),
                QPointF(origin + QPoint(64, 64)),
                Qt.MouseButton.RightButton,
                Qt.MouseButton.RightButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        assert win.radial_menu.isVisible() is True
        assert bubble.isVisible() is False

        # Re-opening chat input closes radial menu so they never overlap
        bus.emit_nowait(EventName.OPEN_CHAT_INPUT, None)
        assert bubble.isVisible() is True
        assert win.radial_menu.isVisible() is False
    finally:
        bubble.cleanup()
        bubble.close()
        win.cleanup()
        win.close()
        qapp.processEvents()
