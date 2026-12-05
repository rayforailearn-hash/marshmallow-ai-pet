"""User-triggered fullscreen region snipping overlay for multimodal Screenshot Q&A (#3).

Privacy contract:
- NEVER captures the screen in the background or on a timer.
- Captures a single frame ONLY when explicitly triggered by the user via
  `EventName.REQUEST_SCREENSHOT` (global hotkey, context menu, or ChatBubble button).
- Pressing `Esc` or right-clicking cancels immediately without emitting any data.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QRect, Qt
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QWidget

from ai_pet.core.event_bus import (
    EventBus,
    EventName,
    LanguageChangedPayload,
    ScreenshotCapturedPayload,
)

CaptureBackend = Callable[[], QPixmap]

_OVERLAY_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "hint": "拖曳框選要問棉花糖的畫面區域，放開即送出（Esc / 右鍵取消）",
    },
    "en": {
        "hint": "Drag to select an area to ask Marshmallow (Esc / Right-click to cancel)",
    },
}


def _normalize_language(lang: str | None) -> str:
    return "en" if str(lang or "").strip().lower().startswith("en") else "zh_TW"


def _default_screen_capture() -> tuple[QPixmap, QRect]:
    """Capture the screen currently under the mouse cursor (or primary screen)."""
    cursor_pos = QCursor.pos()
    screen = QGuiApplication.screenAt(cursor_pos) or QGuiApplication.primaryScreen()
    if screen is None:
        return QPixmap(), QRect(0, 0, 800, 600)
    geom = screen.geometry()
    pixmap = screen.grabWindow(0)
    return pixmap, geom


class ScreenshotOverlay(QWidget):
    """Frameless fullscreen overlay letting the user drag-select a screen region."""

    _MIN_SELECTION_PX = 8

    def __init__(
        self,
        event_bus: EventBus,
        *,
        language: str = "zh_TW",
        capture_fn: CaptureBackend | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._event_bus = event_bus
        self._language = _normalize_language(language)
        self._capture_fn = capture_fn
        self._cleaned_up = False

        self._backdrop: QPixmap = QPixmap()
        self._selecting = False
        self._origin = QPoint()
        self._current = QPoint()

        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setWindowFlags(flags)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._unsubscribers: list[Callable[[], None]] = [
            self._event_bus.subscribe(EventName.REQUEST_SCREENSHOT, self._on_request_screenshot),
            self._event_bus.subscribe(EventName.LANGUAGE_CHANGED, self._on_language_changed),
        ]

    @property
    def language(self) -> str:
        return self._language

    def set_language(self, language: str) -> str:
        self._language = _normalize_language(language)
        if self.isVisible():
            self.update()
        return self._language

    @property
    def is_capturing(self) -> bool:
        return self.isVisible() and not self._backdrop.isNull()

    def begin_capture(self) -> bool:
        """Grab one frame of the active screen and open the selection overlay."""
        if self._cleaned_up:
            return False

        if self._capture_fn is not None:
            pixmap = self._capture_fn()
            geom = QRect(0, 0, max(1, pixmap.width()), max(1, pixmap.height()))
        else:
            pixmap, geom = _default_screen_capture()

        if pixmap.isNull():
            return False

        self._backdrop = pixmap
        self._selecting = False
        self._origin = QPoint()
        self._current = QPoint()
        self.setGeometry(geom)
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self.update()
        return True

    def cancel_capture(self) -> None:
        """Abort selection and discard the captured screen frame immediately."""
        self._selecting = False
        self._origin = QPoint()
        self._current = QPoint()
        self._backdrop = QPixmap()
        self.hide()

    def _selection_rect(self) -> QRect:
        return QRect(self._origin, self._current).normalized().intersected(self.rect())

    def _finish_selection(self, rect: QRect) -> bool:
        """Crop `rect` from backdrop, encode as PNG bytes, and emit SCREENSHOT_CAPTURED."""
        if self._backdrop.isNull():
            self.cancel_capture()
            return False

        if rect.width() < self._MIN_SELECTION_PX or rect.height() < self._MIN_SELECTION_PX:
            self.cancel_capture()
            return False

        dpr = max(1.0, float(self._backdrop.devicePixelRatio()))
        scaled_rect = QRect(
            round(rect.x() * dpr),
            round(rect.y() * dpr),
            max(1, round(rect.width() * dpr)),
            max(1, round(rect.height() * dpr)),
        ).intersected(QRect(0, 0, self._backdrop.width(), self._backdrop.height()))

        if scaled_rect.width() < 2 or scaled_rect.height() < 2:
            self.cancel_capture()
            return False

        cropped = self._backdrop.copy(scaled_rect)
        cropped.setDevicePixelRatio(1.0)

        byte_array = QByteArray()
        buffer = QBuffer(byte_array)
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
            self.cancel_capture()
            return False
        saved = cropped.save(buffer, "PNG")
        buffer.close()

        width, height = cropped.width(), cropped.height()
        png_bytes = bytes(byte_array.data())
        self.cancel_capture()

        if not saved or not png_bytes:
            return False

        self._event_bus.emit_nowait(
            EventName.SCREENSHOT_CAPTURED,
            ScreenshotCapturedPayload(
                image_bytes=png_bytes,
                mime_type="image/png",
                width=width,
                height=height,
                prompt="",
            ),
        )
        return True

    # ------------------------------------------------------------------
    # EventBus handlers
    # ------------------------------------------------------------------

    def _on_request_screenshot(self, _payload: Any) -> None:
        if not self._cleaned_up:
            self.begin_capture()

    def _on_language_changed(self, payload: Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, LanguageChangedPayload):
            self.set_language(payload.language)
        elif isinstance(payload, str):
            self.set_language(payload)
        elif hasattr(payload, "language"):
            self.set_language(str(getattr(payload, "language", "zh_TW")))

    # ------------------------------------------------------------------
    # Qt event overrides
    # ------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        if not self._backdrop.isNull():
            painter.drawPixmap(self.rect(), self._backdrop)

        # Warm translucent dim veil over full screenshot
        painter.fillRect(self.rect(), QColor(24, 18, 12, 115))

        if self._selecting:
            sel = self._selection_rect()
            if sel.width() > 1 and sel.height() > 1:
                dpr = max(1.0, float(self._backdrop.devicePixelRatio()))
                src = QRect(
                    round(sel.x() * dpr),
                    round(sel.y() * dpr),
                    max(1, round(sel.width() * dpr)),
                    max(1, round(sel.height() * dpr)),
                )
                painter.drawPixmap(sel, self._backdrop, src)
                pen = QPen(QColor("#FFE082"), 2, Qt.PenStyle.SolidLine)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(sel)

                size_text = f"{sel.width()} × {sel.height()}"
                badge_rect = QRect(sel.left(), max(8, sel.top() - 26), 96, 22)
                painter.fillRect(badge_rect, QColor(59, 42, 26, 210))
                painter.setPen(QColor("#FFF8EE"))
                painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
                painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, size_text)

        # Top hint pill
        hint_text = _OVERLAY_I18N.get(self._language, _OVERLAY_I18N["zh_TW"])["hint"]
        pill_w = min(self.width() - 32, 520)
        pill_x = max(16, (self.width() - pill_w) // 2)
        pill_rect = QRect(pill_x, 18, pill_w, 34)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(59, 42, 26, 220))
        painter.drawRoundedRect(pill_rect, 12, 12)
        painter.setPen(QColor("#FFF8EE"))
        painter.setFont(QFont("Microsoft JhengHei UI", 10, QFont.Weight.DemiBold))
        painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, hint_text)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.cancel_capture()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            pt = event.position().toPoint()
            self._origin = pt
            self._current = pt
            self._selecting = True
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._selecting:
            self._current = event.position().toPoint()
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._selecting:
            self._current = event.position().toPoint()
            sel = self._selection_rect()
            self._finish_selection(sel)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.cancel_capture()
            event.accept()
            return
        super().keyPressEvent(event)

    def cleanup(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self.cancel_capture()
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()


__all__ = ["ScreenshotOverlay"]
