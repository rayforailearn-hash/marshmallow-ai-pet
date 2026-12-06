"""Sprite animation preloader and renderer for Desktop AI Pet (Marshmallow Pomeranian)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import math
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QTransform

logger = logging.getLogger(__name__)

FSM_TO_SPRITE_STATE: dict[str, str] = {
    "idle": "idle",        # overridden to "tired" when is_tired=True
    "walk": "walk",        # overridden to "tired" when is_tired=True
    "sleeping": "sleeping",
    "studying": "studying",  # falls back smoothly to "working" if manifest lacks "studying"
    "happy": "happy",
    "eating": "eating",    # falls back smoothly to "happy" if manifest lacks "eating"
    "thinking": "thinking",
    "working": "working",
    "speaking": "happy",
    "alert": "alert",
    "dragging": "alert",
}

DEFAULT_SPRITE_STATES: tuple[str, ...] = (
    "idle",
    "walk",
    "happy",
    "thinking",
    "working",
    "sleeping",
    "tired",
    "alert",
)

_DEFAULT_FPS_BY_STATE: dict[str, int] = {
    "idle": 5,
    "walk": 12,
    "happy": 12,
    "eating": 12,
    "studying": 4,
    "thinking": 12,
    "working": 12,
    "sleeping": 4,
    "tired": 5,
    "alert": 14,
}

_DEFAULT_CANVAS_SIZE = (128, 128)


@dataclass(slots=True)
class _StateFrames:
    frames: list[QPixmap]
    flipped_frames: list[QPixmap]
    fps: int
    loop: bool
    frame_size: QSize
    anchor: tuple[int, int] = (64, 128)


def _is_finite_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, TypeError, ValueError):
        return False


def _parse_anchor(raw_anchor: Any, default_anchor: tuple[int, int]) -> tuple[int, int]:
    if (
        isinstance(raw_anchor, list)
        and len(raw_anchor) == 2
        and all(_is_finite_number(v) and float(v) >= 0 for v in raw_anchor)
    ):
        return (int(raw_anchor[0]), int(raw_anchor[1]))
    return default_anchor


def _scale_pixmap(pixmap: QPixmap, scale: float) -> QPixmap:
    if abs(scale - 1.0) < 1e-6:
        return pixmap
    target_w = max(1, round(pixmap.width() * scale))
    target_h = max(1, round(pixmap.height() * scale))
    return pixmap.scaled(
        target_w,
        target_h,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )


def _mirror_pixmap(pixmap: QPixmap) -> QPixmap:
    return pixmap.transformed(QTransform().scale(-1.0, 1.0), Qt.TransformationMode.FastTransformation)


def _draw_pastel_bow(
    painter: QPainter,
    cx: float,
    cy: float,
    outline: QPen,
    bow_fill: QColor,
    bow_shade: QColor,
) -> None:
    """Draw a cute pastel-blue ribbon bow perched on the Pomeranian's head."""
    bow_pen = QPen(outline.color(), 2.0)
    bow_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    bow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(bow_pen)
    painter.setBrush(bow_fill)

    # Left and right ribbon loops
    left_loop = QPainterPath()
    left_loop.moveTo(cx, cy)
    left_loop.cubicTo(cx - 8.0, cy - 8.0, cx - 15.0, cy - 2.0, cx - 11.0, cy + 5.0)
    left_loop.cubicTo(cx - 7.0, cy + 7.0, cx - 2.0, cy + 3.0, cx, cy)
    painter.drawPath(left_loop)

    right_loop = QPainterPath()
    right_loop.moveTo(cx, cy)
    right_loop.cubicTo(cx + 8.0, cy - 8.0, cx + 15.0, cy - 2.0, cx + 11.0, cy + 5.0)
    right_loop.cubicTo(cx + 7.0, cy + 7.0, cx + 2.0, cy + 3.0, cx, cy)
    painter.drawPath(right_loop)

    # Center knot
    painter.setBrush(bow_shade)
    painter.drawEllipse(QRectF(cx - 3.5, cy - 3.0, 7.0, 6.0))


def _generate_fallback_frames(
    state: str,
    width: int,
    height: int,
    count: int = 2,
) -> list[QPixmap]:
    """Render fluffy white Marshmallow Pomeranian QPainter frames for fallback mode."""
    frames: list[QPixmap] = []
    outline = QPen(QColor("#6E5544"), 2.8)
    outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    outline.setCapStyle(Qt.PenCapStyle.RoundCap)

    fur_white = QColor("#FFFDF8")
    fur_cream = QColor("#FFF4E6")
    ear_pink = QColor("#F6C8C8")
    blush_pink = QColor("#F49CA4")
    bow_blue = QColor("#A9D6EE")
    bow_shade = QColor("#7FBCE0")
    cocoa_dark = QColor("#4A3428")
    accent_blue = QColor("#7CBCE3")
    alert_coral = QColor("#E86A58")
    cookie_gold = QColor("#E2A44D")
    cookie_light = QColor("#F2C97D")
    cookie_chip = QColor("#7A4928")

    for idx in range(max(1, count)):
        pixmap = QPixmap(width, height)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.scale(width / 128.0, height / 128.0)

        bob_y = -2.5 if (idx % 2 == 1 and state in ("walk", "happy", "eating", "alert")) else 0.0
        if state == "idle" and idx % 2 == 1:
            bob_y = 1.2
        elif state == "sleeping":
            bob_y = 7.0

        painter.save()
        painter.translate(0.0, bob_y)

        # Fluffy curled Pomeranian tail
        tail_wag = (idx % 2) * 5.0 - 2.5 if state in ("happy", "walk", "eating") else 0.0
        painter.setPen(outline)
        painter.setBrush(fur_white)
        painter.drawEllipse(QRectF(17.0, 66.0 + tail_wag, 26.0, 26.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fur_cream)
        painter.drawEllipse(QRectF(23.0, 72.0 + tail_wag, 14.0, 14.0))

        # Fluffy cloud-like body
        painter.setPen(outline)
        painter.setBrush(fur_white)
        if state == "sleeping":
            painter.drawEllipse(QRectF(26.0, 82.0, 74.0, 34.0))
            painter.setBrush(fur_cream)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QRectF(38.0, 92.0, 48.0, 18.0))
        else:
            painter.drawEllipse(QRectF(35.0, 68.0, 58.0, 48.0))
            # Soft warm belly/chest ruff shading
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fur_cream)
            painter.drawEllipse(QRectF(45.0, 74.0, 38.0, 26.0))
            # Fluffy cloud puffs around chest
            painter.setBrush(fur_white)
            painter.drawEllipse(QRectF(42.0, 76.0, 22.0, 18.0))
            painter.drawEllipse(QRectF(64.0, 76.0, 22.0, 18.0))

        # Paws aligned near bottom baseline (y ~ 110..122)
        painter.setPen(outline)
        painter.setBrush(fur_white)
        if state == "walk":
            left_dx = -4.0 if idx % 2 == 0 else 4.0
            right_dx = -left_dx
            painter.drawEllipse(QRectF(42.0 + left_dx, 108.0, 16.0, 12.0))
            painter.drawEllipse(QRectF(70.0 + right_dx, 108.0, 16.0, 12.0))
        elif state == "eating":
            # Back/resting paws at bottom while front paws hold the cookie up
            painter.drawEllipse(QRectF(40.0, 109.0, 15.0, 11.0))
            painter.drawEllipse(QRectF(73.0, 109.0, 15.0, 11.0))
        elif state != "sleeping":
            painter.drawEllipse(QRectF(42.0, 109.0, 16.0, 12.0))
            painter.drawEllipse(QRectF(70.0, 109.0, 16.0, 12.0))

        # Head + small rounded Pomeranian ears
        head_x = 32.0 if state != "sleeping" else 46.0
        head_y = 28.0 if state != "sleeping" else 66.0

        painter.setPen(outline)
        painter.setBrush(fur_white)
        # Left & right rounded small ears
        painter.drawEllipse(QRectF(head_x + 4.0, head_y - 6.0, 18.0, 20.0))
        painter.drawEllipse(QRectF(head_x + 42.0, head_y - 6.0, 18.0, 20.0))
        # Soft pink inner ears
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ear_pink)
        painter.drawEllipse(QRectF(head_x + 8.5, head_y - 1.5, 9.0, 11.0))
        painter.drawEllipse(QRectF(head_x + 46.5, head_y - 1.5, 9.0, 11.0))

        # Fluffy cloud-like round head with puffy cheeks
        painter.setPen(outline)
        painter.setBrush(fur_white)
        painter.drawEllipse(QRectF(head_x, head_y + 2.0, 64.0, 50.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(head_x - 3.0, head_y + 18.0, 22.0, 24.0))
        painter.drawEllipse(QRectF(head_x + 45.0, head_y + 18.0, 22.0, 24.0))
        # Subtle warm cream muzzle puff
        painter.setBrush(fur_cream)
        painter.drawEllipse(QRectF(head_x + 17.0, head_y + 26.0, 30.0, 19.0))

        # Pastel-blue ribbon bow on crown
        _draw_pastel_bow(
            painter,
            head_x + 46.0,
            head_y + 4.0,
            outline,
            bow_blue,
            bow_shade,
        )

        # Pink rosy blush cheeks
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(blush_pink)
        painter.drawEllipse(QRectF(head_x + 8.0, head_y + 28.0, 11.0, 7.0))
        painter.drawEllipse(QRectF(head_x + 45.0, head_y + 28.0, 11.0, 7.0))

        # Eyes & expression
        eye_pen = QPen(cocoa_dark, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(eye_pen)
        painter.setBrush(cocoa_dark)
        if state in ("happy", "eating"):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(int(head_x + 15), int(head_y + 20), 10, 8, 0, 180 * 16)
            painter.drawArc(int(head_x + 39), int(head_y + 20), 10, 8, 0, 180 * 16)
        elif state in ("sleeping", "tired"):
            painter.drawLine(int(head_x + 15), int(head_y + 25), int(head_x + 25), int(head_y + 25))
            painter.drawLine(int(head_x + 39), int(head_y + 25), int(head_x + 49), int(head_y + 25))
        else:
            painter.drawEllipse(QRectF(head_x + 17.0, head_y + 19.0, 6.5, 7.0))
            painter.drawEllipse(QRectF(head_x + 40.5, head_y + 19.0, 6.5, 7.0))
            # Tiny glossy eye highlights
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#FFFFFF"))
            painter.drawEllipse(QRectF(head_x + 18.5, head_y + 20.5, 2.2, 2.2))
            painter.drawEllipse(QRectF(head_x + 42.0, head_y + 20.5, 2.2, 2.2))

        # Tiny button nose & soft smile
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(cocoa_dark)
        painter.drawEllipse(QRectF(head_x + 29.0, head_y + 29.0, 6.0, 4.5))

        painter.setPen(QPen(cocoa_dark, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if state == "eating" and idx % 2 == 1:
            painter.setBrush(blush_pink)
            painter.drawEllipse(QRectF(head_x + 29.0, head_y + 34.5, 6.5, 5.5))
        elif state not in ("sleeping", "tired"):
            painter.drawArc(int(head_x + 25), int(head_y + 32), 7, 5, 190 * 16, 160 * 16)
            painter.drawArc(int(head_x + 32), int(head_y + 32), 7, 5, 190 * 16, 160 * 16)

        # Special "eating" pose: holding a golden crispy cookie with both front paws
        if state == "eating":
            munch_dy = -2.0 if idx % 2 == 1 else 0.5
            cookie_rect = QRectF(52.0, 74.0 + munch_dy, 24.0, 20.0)
            painter.setPen(QPen(QColor("#9E6828"), 2.0))
            painter.setBrush(cookie_light)
            painter.drawEllipse(cookie_rect)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(cookie_gold)
            painter.drawEllipse(cookie_rect.adjusted(2.5, 2.5, -2.5, -2.5))
            # Chocolate / baked chips on cookie
            painter.setBrush(cookie_chip)
            for cx_off, cy_off in ((6.0, 6.0), (14.5, 5.5), (10.5, 12.0), (16.5, 12.5)):
                painter.drawEllipse(QRectF(cookie_rect.left() + cx_off, cookie_rect.top() + cy_off, 3.0, 3.0))
            # Little white front paws hugging the sides of the cookie
            painter.setPen(outline)
            painter.setBrush(fur_white)
            painter.drawEllipse(QRectF(44.0, 78.0 + munch_dy, 12.0, 11.0))
            painter.drawEllipse(QRectF(72.0, 78.0 + munch_dy, 12.0, 11.0))
            # Tiny floating crumbs
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(cookie_gold)
            painter.drawEllipse(QRectF(47.0 - (idx % 2) * 3.0, 68.0 - (idx % 2) * 2.0, 3.5, 3.5))
            painter.drawEllipse(QRectF(79.0 + (idx % 2) * 3.0, 69.0 - (idx % 2) * 2.0, 3.0, 3.0))

        # State indicator accents
        if state == "tired":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(blush_pink)
            painter.drawEllipse(QRectF(head_x + 29.0, head_y + 35.0, 6.0, 7.5))
            painter.setBrush(accent_blue)
            painter.drawEllipse(QRectF(head_x + 56.0, head_y + 12.0 + (idx % 2) * 3.0, 5.0, 7.0))
        elif state == "alert":
            painter.setPen(QPen(alert_coral, 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(64, 8, 64, 19)
            painter.drawPoint(QPointF(64.0, 24.0))
        elif state == "thinking":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent_blue)
            painter.drawEllipse(QRectF(95.0, 22.0 - (idx % 2) * 3.0, 5.0, 5.0))
            painter.drawEllipse(QRectF(103.0, 14.0 - (idx % 2) * 3.0, 7.0, 7.0))
        elif state == "sleeping":
            painter.setPen(QPen(accent_blue, 2.0))
            painter.drawText(QRectF(94.0, 34.0 - (idx % 2) * 5.0, 24.0, 20.0), "Zzz")
        elif state == "working":
            painter.setPen(outline)
            painter.setBrush(bow_blue)
            painter.drawRoundedRect(QRectF(86.0, 84.0, 22.0, 15.0), 3.0, 3.0)
        elif state == "studying":
            # Round glasses + wooden study desk + open book fallback
            glasses_pen = QPen(outline.color(), 2.2)
            painter.setPen(glasses_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(45.0, 44.0, 16.0, 15.0))
            painter.drawEllipse(QRectF(67.0, 44.0, 16.0, 15.0))
            painter.drawLine(QPointF(61.0, 51.0), QPointF(67.0, 51.0))
            painter.setPen(outline)
            painter.setBrush(QColor("#DFB889"))
            painter.drawRoundedRect(QRectF(18.0, 96.0, 92.0, 22.0), 4.0, 4.0)
            painter.setBrush(QColor("#FFFBF0"))
            painter.drawRoundedRect(QRectF(36.0, 86.0, 56.0, 16.0), 3.0, 3.0)
            painter.drawLine(QPointF(64.0, 86.0), QPointF(64.0, 102.0))

        painter.restore()
        painter.end()
        frames.append(pixmap)

    return frames


class SpriteRenderer:
    """Preloads pixel-art sprite sequences from manifest.json with QPainter fallback."""

    def __init__(
        self,
        sprites_dir: str | Path = "assets/sprites",
        scale: float = 1.0,
    ) -> None:
        self._sprites_dir = Path(sprites_dir)
        scale_val = float(scale) if _is_finite_number(scale) else 1.0
        self._scale = max(0.25, scale_val)
        self._states: dict[str, _StateFrames] = {}
        self._fallback_states: set[str] = set()
        self._global_fallback: bool = False

        self._current_state: str = "idle"
        self._facing_right: bool = True
        self._frame_index: int = 0

        self._load_all_sprites()

    def _load_all_sprites(self) -> None:
        manifest_path = self._sprites_dir / "manifest.json"
        manifest: dict[str, Any] | None = None

        if manifest_path.is_file():
            try:
                parsed = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(parsed, dict) and isinstance(parsed.get("states"), dict):
                    manifest = parsed
            except Exception as exc:
                logger.warning("Failed to parse sprite manifest %s: %s", manifest_path, exc)

        if manifest is None:
            self._global_fallback = True
            base_w, base_h = _DEFAULT_CANVAS_SIZE
            scaled_w = max(1, round(base_w * self._scale))
            scaled_h = max(1, round(base_h * self._scale))
            for state_name in (*DEFAULT_SPRITE_STATES, "eating", "studying"):
                self._register_fallback_state(
                    state_name=state_name,
                    width=scaled_w,
                    height=scaled_h,
                    fps=_DEFAULT_FPS_BY_STATE.get(state_name, 5),
                    loop=True,
                )
            return

        canvas_raw = manifest.get("canvas_size", list(_DEFAULT_CANVAS_SIZE))
        if (
            isinstance(canvas_raw, list)
            and len(canvas_raw) == 2
            and all(_is_finite_number(v) and int(v) > 0 for v in canvas_raw)
        ):
            base_w, base_h = int(canvas_raw[0]), int(canvas_raw[1])
        else:
            base_w, base_h = _DEFAULT_CANVAS_SIZE

        scaled_w = max(1, round(base_w * self._scale))
        scaled_h = max(1, round(base_h * self._scale))
        default_anchor = _parse_anchor(manifest.get("anchor"), (base_w // 2, base_h))

        states_dict: dict[str, Any] = manifest["states"]
        ordered_states: list[str] = list(DEFAULT_SPRITE_STATES)
        for extra_state in states_dict:
            if extra_state not in ordered_states:
                ordered_states.append(extra_state)

        sprites_root_resolved = self._sprites_dir.resolve()
        for state_name in ordered_states:
            raw_entry = states_dict.get(state_name)
            default_fps = _DEFAULT_FPS_BY_STATE.get(state_name, 5)
            if not isinstance(raw_entry, dict):
                self._register_fallback_state(
                    state_name,
                    scaled_w,
                    scaled_h,
                    default_fps,
                    True,
                    anchor=default_anchor,
                )
                continue

            fps_val = raw_entry.get("fps", default_fps)
            if _is_finite_number(fps_val) and float(fps_val) > 0:
                fps = max(1, int(fps_val))
            else:
                fps = default_fps
            loop = bool(raw_entry.get("loop", True))
            anchor = _parse_anchor(raw_entry.get("anchor"), default_anchor)
            raw_frames = raw_entry.get("frames", [])

            loaded_frames: list[QPixmap] = []
            if isinstance(raw_frames, list):
                for rel_item in raw_frames:
                    if not isinstance(rel_item, str) or not rel_item.strip():
                        continue
                    candidate = (self._sprites_dir / rel_item).resolve()
                    try:
                        candidate.relative_to(sprites_root_resolved)
                    except ValueError:
                        logger.warning("Skipping out-of-bounds sprite path: %r", rel_item)
                        continue
                    if not candidate.is_file():
                        continue
                    pixmap = QPixmap(str(candidate))
                    if pixmap.isNull():
                        continue
                    loaded_frames.append(_scale_pixmap(pixmap, self._scale))

            if not loaded_frames:
                self._register_fallback_state(
                    state_name,
                    scaled_w,
                    scaled_h,
                    fps,
                    loop,
                    anchor=anchor,
                )
                continue

            flipped = [_mirror_pixmap(frame) for frame in loaded_frames]
            first_size = loaded_frames[0].size()
            self._states[state_name] = _StateFrames(
                frames=loaded_frames,
                flipped_frames=flipped,
                fps=fps,
                loop=loop,
                frame_size=first_size,
                anchor=anchor,
            )

    def _register_fallback_state(
        self,
        state_name: str,
        width: int,
        height: int,
        fps: int,
        loop: bool,
        *,
        anchor: tuple[int, int] = (64, 128),
    ) -> None:
        self._fallback_states.add(state_name)
        generated = _generate_fallback_frames(state_name, width, height, count=2)
        flipped = [_mirror_pixmap(frame) for frame in generated]
        self._states[state_name] = _StateFrames(
            frames=generated,
            flipped_frames=flipped,
            fps=max(1, fps),
            loop=loop,
            frame_size=QSize(width, height),
            anchor=anchor,
        )

    def reload_sprites(self, sprites_dir: str | Path) -> None:
        """Hot-swap the sprite pack directory (e.g., skin switching) while preserving state."""
        prev_state = self._current_state
        prev_facing = self._facing_right
        self._sprites_dir = Path(sprites_dir)
        self._states.clear()
        self._fallback_states.clear()
        self._global_fallback = False
        self._load_all_sprites()
        self._current_state = self._resolve_sprite_state(prev_state)
        self._facing_right = prev_facing
        self._frame_index = 0

    @property
    def sprites_dir(self) -> Path:
        return self._sprites_dir

    @property
    def available_states(self) -> list[str]:
        return list(self._states.keys())

    @property
    def current_state(self) -> str:
        return self._current_state

    @property
    def facing_right(self) -> bool:
        return self._facing_right

    @property
    def frame_index(self) -> int:
        """Current 0-based animation frame index within the active state's frame list."""
        state_data = self._states.get(self._current_state)
        if state_data is None or not state_data.frames:
            return 0
        return self._frame_index % len(state_data.frames)

    def _resolve_sprite_state(self, state: str) -> str:
        normalized = str(state).strip().lower()
        mapped = FSM_TO_SPRITE_STATE.get(normalized, normalized)
        if mapped in self._states:
            return mapped
        if mapped == "eating" and "happy" in self._states:
            return "happy"
        if mapped == "studying" and "working" in self._states:
            return "working"
        if "idle" in self._states:
            return "idle"
        return next(iter(self._states))

    def set_state(self, state: str, *, facing_right: bool | None = None) -> None:
        """Map FSM/visual state via FSM_TO_SPRITE_STATE, resetting frame index on change."""
        resolved = self._resolve_sprite_state(state)
        if resolved != self._current_state:
            self._current_state = resolved
            self._frame_index = 0
        if facing_right is not None:
            self._facing_right = bool(facing_right)

    def set_facing_right(self, facing_right: bool) -> None:
        self._facing_right = bool(facing_right)

    def advance_frame(self) -> bool:
        state_data = self._states[self._current_state]
        total = len(state_data.frames)
        if total <= 1:
            return False
        if state_data.loop:
            self._frame_index = (self._frame_index + 1) % total
            return True
        if self._frame_index + 1 < total:
            self._frame_index += 1
            return True
        return False

    def current_pixmap(self) -> QPixmap:
        state_data = self._states[self._current_state]
        idx = self._frame_index % len(state_data.frames)
        if self._facing_right:
            return state_data.frames[idx]
        return state_data.flipped_frames[idx]

    def current_fps(self) -> int:
        return self._states[self._current_state].fps

    def frame_size(self) -> QSize:
        return QSize(self._states[self._current_state].frame_size)

    def is_using_fallback(self, state: str | None = None) -> bool:
        if state is None:
            return self._global_fallback or bool(self._fallback_states)
        resolved = self._resolve_sprite_state(state)
        return resolved in self._fallback_states


__all__ = [
    "DEFAULT_SPRITE_STATES",
    "FSM_TO_SPRITE_STATE",
    "SpriteRenderer",
]
