"""Calibrated 3/4-perspective QPainter accessory overlay for Storybook and 3D Flocked skins."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen

SUPPORTED_ACCESSORIES: tuple[str, ...] = (
    "scarf",
    "headphones",
    "glasses",
    "clover",
    "crown",
)

# Deterministic layering order from neck -> ears -> eyes -> head crown
_DRAW_ORDER: tuple[str, ...] = ("scarf", "headphones", "glasses", "clover", "crown")


@dataclass(frozen=True, slots=True)
class _PoseAnchor:
    """Measured 128x128 facial & body landmarks for a specific `(skin, visual_state)`."""

    left_eye: tuple[float, float]
    right_eye: tuple[float, float]
    crown: tuple[float, float]
    ear_clip: tuple[float, float]
    head_left: tuple[float, float]
    head_right: tuple[float, float]
    neck: tuple[float, float, float] | None  # (cx, cy, half_width)
    tilt_deg: float = 0.0
    three_quarter: bool = True
    has_builtin_glasses: bool = False
    eye_scale: float = 1.0


# Measured pixel-accurately against assets/sprites/<state>/frame_01.png (128x128)
_STORYBOOK_ANCHORS: dict[str, _PoseAnchor] = {
    "idle": _PoseAnchor(
        left_eye=(76.8, 54.2),
        right_eye=(95.6, 51.6),
        crown=(81.5, 29.0),
        ear_clip=(97.0, 29.0),
        head_left=(52.5, 53.0),
        head_right=(106.5, 50.0),
        neck=(81.0, 74.5, 22.0),
        tilt_deg=-6.0,
    ),
    "walk": _PoseAnchor(
        left_eye=(93.8, 53.6),
        right_eye=(109.6, 52.0),
        crown=(94.5, 29.0),
        ear_clip=(106.5, 29.5),
        head_left=(69.5, 52.5),
        head_right=(116.5, 50.5),
        neck=(90.0, 73.0, 19.5),
        tilt_deg=-4.5,
        eye_scale=0.90,
    ),
    "happy": _PoseAnchor(
        left_eye=(71.5, 55.8),
        right_eye=(90.5, 51.2),
        crown=(76.0, 30.0),
        ear_clip=(91.5, 28.0),
        head_left=(49.0, 54.0),
        head_right=(102.0, 49.0),
        neck=(78.0, 74.0, 21.0),
        tilt_deg=-11.0,
    ),
    "eating": _PoseAnchor(
        left_eye=(75.2, 54.0),
        right_eye=(94.8, 51.8),
        crown=(80.5, 29.5),
        ear_clip=(96.0, 29.0),
        head_left=(52.0, 53.0),
        head_right=(106.0, 50.5),
        neck=(79.5, 74.0, 20.5),
        tilt_deg=-5.0,
    ),
    "thinking": _PoseAnchor(
        left_eye=(54.2, 59.5),
        right_eye=(72.0, 50.2),
        crown=(56.0, 31.5),
        ear_clip=(72.5, 26.5),
        head_left=(34.5, 62.5),
        head_right=(85.5, 45.0),
        neck=(66.0, 76.0, 19.5),
        tilt_deg=-24.0,
        eye_scale=0.94,
    ),
    "working": _PoseAnchor(
        left_eye=(67.8, 58.1),
        right_eye=(85.1, 57.9),
        crown=(72.0, 31.0),
        ear_clip=(87.5, 31.5),
        head_left=(46.5, 56.5),
        head_right=(98.5, 56.0),
        neck=(73.5, 75.0, 18.5),
        tilt_deg=-1.0,
        has_builtin_glasses=True,
    ),
    "studying": _PoseAnchor(
        left_eye=(62.6, 55.1),
        right_eye=(80.8, 54.3),
        crown=(69.0, 29.5),
        ear_clip=(84.5, 30.0),
        head_left=(43.0, 54.0),
        head_right=(93.0, 53.5),
        neck=(71.5, 74.5, 19.0),
        tilt_deg=-2.0,
        has_builtin_glasses=True,
    ),
    "sleeping": _PoseAnchor(
        left_eye=(33.0, 99.5),
        right_eye=(52.0, 93.0),
        crown=(39.0, 74.5),
        ear_clip=(54.0, 75.5),
        head_left=(18.5, 98.0),
        head_right=(66.0, 90.0),
        neck=None,
        tilt_deg=-16.0,
        eye_scale=0.90,
    ),
    "tired": _PoseAnchor(
        left_eye=(74.8, 55.2),
        right_eye=(95.2, 52.6),
        crown=(79.0, 31.5),
        ear_clip=(95.0, 31.5),
        head_left=(51.0, 55.0),
        head_right=(106.0, 52.0),
        neck=(80.0, 75.5, 21.5),
        tilt_deg=-6.0,
    ),
    "alert": _PoseAnchor(
        left_eye=(33.8, 57.2),
        right_eye=(56.0, 57.3),
        crown=(45.0, 31.5),
        ear_clip=(62.0, 32.0),
        head_left=(18.0, 56.5),
        head_right=(72.0, 56.5),
        neck=(45.0, 76.5, 20.5),
        tilt_deg=0.0,
        three_quarter=False,
    ),
}

# Measured pixel-accurately against assets/sprites_flocked/<state>/frame_01.png (128x128)
_FLOCKED_ANCHORS: dict[str, _PoseAnchor] = {
    "idle": _PoseAnchor(
        left_eye=(82.6, 42.7),
        right_eye=(101.2, 41.7),
        crown=(81.5, 22.0),
        ear_clip=(97.0, 22.5),
        head_left=(56.0, 44.5),
        head_right=(108.5, 42.5),
        neck=(82.0, 66.5, 22.0),
        tilt_deg=-2.5,
    ),
    "walk": _PoseAnchor(
        left_eye=(85.3, 44.8),
        right_eye=(102.2, 44.3),
        crown=(84.5, 24.0),
        ear_clip=(99.5, 24.5),
        head_left=(59.5, 45.5),
        head_right=(110.5, 44.5),
        neck=(85.5, 67.0, 20.5),
        tilt_deg=-1.5,
        eye_scale=0.92,
    ),
    "happy": _PoseAnchor(
        left_eye=(75.5, 41.3),
        right_eye=(90.5, 42.5),
        crown=(76.5, 22.0),
        ear_clip=(91.5, 22.5),
        head_left=(54.5, 43.0),
        head_right=(102.0, 43.0),
        neck=(77.5, 65.5, 20.0),
        tilt_deg=3.0,
        eye_scale=0.92,
    ),
    "eating": _PoseAnchor(
        left_eye=(80.2, 44.2),
        right_eye=(98.1, 43.2),
        crown=(80.5, 23.0),
        ear_clip=(96.5, 23.5),
        head_left=(55.5, 45.5),
        head_right=(106.5, 44.0),
        neck=(80.0, 68.5, 20.5),
        tilt_deg=-2.5,
    ),
    "thinking": _PoseAnchor(
        left_eye=(71.6, 44.7),
        right_eye=(88.4, 38.4),
        crown=(71.0, 23.0),
        ear_clip=(87.0, 20.0),
        head_left=(50.5, 49.0),
        head_right=(98.5, 36.5),
        neck=(76.0, 67.5, 20.5),
        tilt_deg=-18.0,
        eye_scale=0.94,
    ),
    "working": _PoseAnchor(
        left_eye=(77.1, 63.6),
        right_eye=(93.5, 63.7),
        crown=(78.5, 41.5),
        ear_clip=(93.5, 42.5),
        head_left=(55.0, 63.5),
        head_right=(103.0, 63.0),
        neck=(79.0, 82.0, 18.5),
        tilt_deg=0.0,
        eye_scale=0.92,
    ),
    "studying": _PoseAnchor(
        left_eye=(64.0, 43.4),
        right_eye=(80.7, 43.2),
        crown=(68.5, 22.0),
        ear_clip=(84.0, 22.5),
        head_left=(45.5, 44.5),
        head_right=(92.5, 44.0),
        neck=(69.5, 67.5, 19.0),
        tilt_deg=-1.0,
        has_builtin_glasses=True,
    ),
    "sleeping": _PoseAnchor(
        left_eye=(79.0, 99.0),
        right_eye=(96.0, 104.0),
        crown=(94.0, 75.5),
        ear_clip=(106.5, 80.0),
        head_left=(68.0, 95.0),
        head_right=(111.0, 102.0),
        neck=None,
        tilt_deg=14.0,
        eye_scale=0.90,
    ),
    "tired": _PoseAnchor(
        left_eye=(83.2, 42.2),
        right_eye=(102.3, 40.6),
        crown=(81.5, 23.0),
        ear_clip=(97.5, 23.5),
        head_left=(55.5, 45.0),
        head_right=(109.5, 43.0),
        neck=(82.0, 67.0, 22.0),
        tilt_deg=-4.0,
    ),
    "alert": _PoseAnchor(
        left_eye=(85.1, 45.8),
        right_eye=(102.6, 45.2),
        crown=(83.5, 22.5),
        ear_clip=(99.0, 23.0),
        head_left=(58.5, 46.5),
        head_right=(109.0, 46.0),
        neck=(84.5, 68.5, 21.0),
        tilt_deg=-1.5,
    ),
}


def _resolve_anchor(skin: str, visual_state: str) -> _PoseAnchor:
    table = _FLOCKED_ANCHORS if skin == "flocked_3d" else _STORYBOOK_ANCHORS
    key = str(visual_state or "idle").strip().lower()
    return table.get(key, table["idle"])


def _draw_scarf(painter: QPainter, anchor: _PoseAnchor, *, is_flocked: bool) -> None:
    """Draw a softly draped cozy knit scarf hugging Marshmallow's curved neck."""
    if anchor.neck is None:
        return

    cx, cy, hw = anchor.neck
    # Soft warm contact shadow nestled into chest fur
    shadow_color = QColor(92, 62, 48, 42 if is_flocked else 32)
    outline_color = QColor(140, 76, 60, 145 if is_flocked else 195)
    outline = QPen(outline_color, 1.15 if is_flocked else 1.45)
    outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    outline.setCapStyle(Qt.PenCapStyle.RoundCap)

    # Slightly softer terracotta-coral knit palette that complements both blue bow & yellow bandana
    grad = QLinearGradient(cx - hw, cy - 3.0, cx + hw, cy + 12.0)
    grad.setColorAt(0.0, QColor("#EE8472"))
    grad.setColorAt(0.45, QColor("#F8A592"))
    grad.setColorAt(1.0, QColor("#E0705C"))

    def _build_tail(dx: float = 0.0, dy: float = 0.0) -> QPainterPath:
        tx = cx + hw * 0.22 + dx
        ty = cy + 3.0 + dy
        p = QPainterPath()
        p.moveTo(tx + 2.5, ty)
        p.quadTo(tx + 8.5, ty + 7.5, tx + 6.5, ty + 16.5)
        p.quadTo(tx + 1.5, ty + 17.8, tx - 2.0, ty + 15.2)
        p.quadTo(tx - 1.5, ty + 7.5, tx - 4.0, ty + 1.5)
        p.closeSubpath()
        return p

    def _build_collar(dx: float = 0.0, dy: float = 0.0) -> QPainterPath:
        x0 = cx + dx
        y0 = cy + dy
        p = QPainterPath()
        p.moveTo(x0 - hw, y0 - 4.0)
        p.quadTo(x0, y0 + 7.8, x0 + hw * 0.96, y0 - 3.5)
        p.quadTo(x0 + hw * 1.04, y0 + 1.2, x0 + hw * 0.86, y0 + 4.2)
        p.quadTo(x0, y0 + 13.5, x0 - hw * 0.88, y0 + 3.8)
        p.quadTo(x0 - hw * 1.04, y0 + 0.8, x0 - hw, y0 - 4.0)
        p.closeSubpath()
        return p

    painter.save()
    # 1. Soft fur drop shadow underneath scarf
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(shadow_color)
    painter.drawPath(_build_tail(0.8, 2.0))
    painter.drawPath(_build_collar(0.0, 2.2))

    # 2. Hanging scarf tail + gentle cream knit stripes
    painter.setPen(outline)
    painter.setBrush(grad)
    painter.drawPath(_build_tail())

    tx = cx + hw * 0.22
    ty = cy + 3.0
    stripe_pen = QPen(QColor(255, 245, 232, 225), 1.6)
    stripe_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(stripe_pen)
    painter.drawLine(QPointF(tx - 0.6, ty + 11.2), QPointF(tx + 5.6, ty + 12.2))
    painter.drawLine(QPointF(tx - 1.1, ty + 13.8), QPointF(tx + 5.4, ty + 14.8))

    # 3. Draped curved collar band
    painter.setPen(outline)
    painter.setBrush(grad)
    painter.drawPath(_build_collar())

    # 4. Subtle top edge light & warm knit stitch line
    painter.setPen(QPen(QColor(255, 246, 235, 185), 1.2, Qt.PenStyle.DashLine))
    stitch = QPainterPath()
    stitch.moveTo(cx - hw * 0.72, cy + 1.5)
    stitch.quadTo(cx, cy + 9.2, cx + hw * 0.72, cy + 1.5)
    painter.drawPath(stitch)
    painter.restore()


def _draw_headphones(painter: QPainter, anchor: _PoseAnchor, *, is_flocked: bool) -> None:
    """Draw 3/4-perspective cushioned sky-blue headphones hugging the head contour."""
    lx, ly = anchor.head_left
    rx, ry = anchor.head_right
    cx, cy = anchor.crown

    # Soft shadow for arch & cups
    shadow_color = QColor(65, 86, 108, 46 if is_flocked else 34)
    cup_outline = QPen(QColor(78, 108, 132, 170 if is_flocked else 210), 1.25 if is_flocked else 1.45)

    # Arch rises gently above crown so it curves naturally OVER the skull between the ears
    arch_ctrl_y = cy - 6.5

    def _build_arch(dy: float = 0.0) -> QPainterPath:
        p = QPainterPath()
        p.moveTo(lx + 2.0, ly - 1.0 + dy)
        p.cubicTo(
            lx - 1.0,
            arch_ctrl_y + dy,
            rx + 1.0,
            arch_ctrl_y + dy,
            rx - 1.5,
            ry - 1.0 + dy,
        )
        return p

    painter.save()
    # Soft band shadow
    shadow_pen = QPen(shadow_color, 4.4)
    shadow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(shadow_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(_build_arch(1.8))

    # Main smooth pastel-sky arch band
    band_grad = QLinearGradient(lx, arch_ctrl_y, rx, ly)
    band_grad.setColorAt(0.0, QColor("#6EB2DA"))
    band_grad.setColorAt(0.5, QColor("#8BC8EA"))
    band_grad.setColorAt(1.0, QColor("#5B9FC9"))
    band_pen = QPen(band_grad, 3.6)
    band_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(band_pen)
    painter.drawPath(_build_arch())

    # Soft specular sheen along top of headband
    hi_pen = QPen(QColor(240, 250, 255, 200), 1.2)
    hi_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(hi_pen)
    hi = QPainterPath()
    hi.moveTo(cx - 14.0, cy + 0.5)
    hi.quadTo(cx, arch_ctrl_y + 4.8, cx + 14.0, cy + 0.5)
    painter.drawPath(hi)

    # Near (left) earcup: fuller 3/4 oval hugging cheek fur
    # Far (right) earcup: subtly foreshortened in 3/4 view so it tucks cleanly against far cheek
    far_scale_x = 0.74 if anchor.three_quarter else 1.0
    cups = (
        (lx, ly, True, 1.0),
        (rx, ry, False, far_scale_x),
    )
    for cup_x, cup_y, is_left, sx in cups:
        painter.save()
        painter.translate(cup_x, cup_y)
        painter.rotate(anchor.tilt_deg * 0.5)
        painter.scale(sx, 1.0)

        # Fur contact shadow behind cup
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shadow_color)
        painter.drawRoundedRect(QRectF(-5.5, -7.0, 11.5, 16.5), 4.8, 4.8)

        # Cream plush ear pad facing inward toward cheek
        painter.setPen(cup_outline)
        painter.setBrush(QColor("#FFF6EB"))
        pad_x = -1.5 if is_left else -5.5
        painter.drawRoundedRect(QRectF(pad_x, -8.0, 7.0, 16.0), 3.5, 3.5)

        # Rounded sky-blue outer shell with 3D shading
        shell_x = -6.0 if is_left else -1.0
        shell_grad = QLinearGradient(shell_x, -7.0, shell_x + 7.2, 7.0)
        shell_grad.setColorAt(0.0, QColor("#92CEF0"))
        shell_grad.setColorAt(1.0, QColor("#589BC5"))
        painter.setBrush(shell_grad)
        painter.drawRoundedRect(QRectF(shell_x, -7.0, 7.2, 14.0), 3.6, 3.6)

        # Tiny pearl specular accent
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 253, 248, 225))
        dot_x = shell_x + 2.2 if is_left else shell_x + 3.0
        painter.drawEllipse(QRectF(dot_x, -3.2, 2.0, 3.2))
        painter.restore()

    painter.restore()


def _draw_glasses(painter: QPainter, anchor: _PoseAnchor, *, is_flocked: bool) -> None:
    """Draw delicate thin-rimmed 3/4 round glasses centered accurately over both eyes."""
    if anchor.has_builtin_glasses:
        return

    lx, ly = anchor.left_eye
    rx, ry = anchor.right_eye
    mid_x = (lx + rx) * 0.5
    mid_y = (ly + ry) * 0.5
    eye_dist = math.hypot(rx - lx, ry - ly)
    angle_deg = math.degrees(math.atan2(ry - ly, rx - lx))

    # Proportional lens radii so frames frame the eyes cleanly without covering the nose
    base_r = max(4.8, min(6.6, eye_dist * 0.315)) * anchor.eye_scale
    near_rx = base_r * 1.04
    near_ry = base_r * 0.96
    far_rx = base_r * (0.86 if anchor.three_quarter else 1.04)
    far_ry = base_r * (0.94 if anchor.three_quarter else 0.96)

    half_span = eye_dist * 0.5
    left_local_x = -half_span
    right_local_x = half_span

    painter.save()
    painter.translate(mid_x, mid_y)
    painter.rotate(angle_deg)

    # Subtle fur contact shadow just beneath lower rims
    shadow_pen = QPen(QColor(86, 62, 46, 44 if is_flocked else 32), 1.8)
    painter.setPen(shadow_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(left_local_x, 1.3), near_rx, near_ry)
    painter.drawEllipse(QPointF(right_local_x, 1.3), far_rx, far_ry)

    # Very light translucent sky lens wash (keeps Marshmallow's sparkling eyes crystal clear!)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(225, 244, 255, 38))
    painter.drawEllipse(QPointF(left_local_x, 0.0), near_rx, near_ry)
    painter.drawEllipse(QPointF(right_local_x, 0.0), far_rx, far_ry)

    # Tiny crisp lens glare ticks
    glare_pen = QPen(QColor(255, 255, 255, 175), 1.15)
    glare_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(glare_pen)
    painter.drawLine(
        QPointF(left_local_x - near_rx * 0.48, -near_ry * 0.28),
        QPointF(left_local_x - near_rx * 0.16, -near_ry * 0.56),
    )
    painter.drawLine(
        QPointF(right_local_x - far_rx * 0.45, -far_ry * 0.28),
        QPointF(right_local_x - far_rx * 0.15, -far_ry * 0.54),
    )

    # Refined slim warm bronze / espresso frames
    frame_color = QColor("#7A5638") if is_flocked else QColor("#6B4C38")
    frame_pen = QPen(frame_color, 1.45 if is_flocked else 1.55)
    frame_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(frame_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(left_local_x, 0.0), near_rx, near_ry)
    painter.drawEllipse(QPointF(right_local_x, 0.0), far_rx, far_ry)

    # Delicate arched nose bridge connecting inner edges of lenses
    bridge_left = left_local_x + near_rx
    bridge_right = right_local_x - far_rx
    if bridge_right > bridge_left + 0.5:
        bridge = QPainterPath()
        bridge.moveTo(bridge_left, -0.4)
        bridge.quadTo((bridge_left + bridge_right) * 0.5, -2.2, bridge_right, -0.4)
        painter.drawPath(bridge)

    # Short tucked side temple arm on the near side (and subtle stub on far side)
    painter.drawLine(
        QPointF(left_local_x - near_rx, -0.6),
        QPointF(left_local_x - near_rx - 4.2, -1.8),
    )
    far_arm_len = 1.8 if anchor.three_quarter else 3.8
    painter.drawLine(
        QPointF(right_local_x + far_rx, -0.6),
        QPointF(right_local_x + far_rx + far_arm_len, -1.4),
    )
    painter.restore()


def _draw_clover(painter: QPainter, anchor: _PoseAnchor, *, is_flocked: bool) -> None:
    """Draw a softly shaded four-leaf clover hairpin clipped onto the upper-right ear."""
    cx, cy = anchor.ear_clip

    painter.save()
    painter.translate(cx, cy)
    painter.rotate(anchor.tilt_deg + 16.0)

    # Soft shadow tucked into ear fur
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(52, 82, 46, 48 if is_flocked else 34))
    painter.drawEllipse(QPointF(0.8, 1.8), 7.4, 6.8)

    # Delicate gold hairpin bar
    pin_pen = QPen(QColor("#D99B38"), 1.6)
    pin_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pin_pen)
    painter.drawLine(QPointF(-6.2, 3.2), QPointF(5.5, 4.2))

    # Four softly shaded emerald clover leaves
    leaf_pen = QPen(QColor(48, 108, 60, 175 if is_flocked else 210), 1.1)
    painter.setPen(leaf_pen)
    leaf_grad = QLinearGradient(-5.0, -5.0, 5.0, 5.0)
    leaf_grad.setColorAt(0.0, QColor("#8AE08E"))
    leaf_grad.setColorAt(1.0, QColor("#4EB05E"))
    painter.setBrush(leaf_grad)
    for angle_deg in (0.0, 90.0, 180.0, 270.0):
        rad = math.radians(angle_deg)
        lx = math.cos(rad) * 3.8
        ly = math.sin(rad) * 3.8
        painter.drawEllipse(QPointF(lx, ly), 3.4, 3.4)

    # Bright pastel bud center
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#D4F8C4"))
    painter.drawEllipse(QPointF(0.0, 0.0), 1.7, 1.7)
    painter.restore()


def _draw_crown(painter: QPainter, anchor: _PoseAnchor, *, is_flocked: bool) -> None:
    """Draw a cozy gleaming golden mini crown nestled snugly between Marshmallow's ears."""
    cx, cy = anchor.crown

    painter.save()
    painter.translate(cx, cy)
    painter.rotate(anchor.tilt_deg * 0.75)

    # Soft feathered fur shadow beneath crown base
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(112, 82, 44, 52 if is_flocked else 38))
    painter.drawEllipse(QRectF(-10.5, -1.0, 21.0, 4.2))

    crown = QPainterPath()
    crown.moveTo(-9.6, 0.4)
    crown.lineTo(-11.4, -7.8)
    crown.lineTo(-4.8, -3.6)
    crown.lineTo(0.0, -10.8)
    crown.lineTo(4.8, -3.6)
    crown.lineTo(11.4, -7.8)
    crown.lineTo(9.6, 0.4)
    crown.closeSubpath()

    gold_grad = QLinearGradient(0.0, -11.0, 0.0, 1.0)
    gold_grad.setColorAt(0.0, QColor("#FFEA96"))
    gold_grad.setColorAt(0.55, QColor("#F5C34B"))
    gold_grad.setColorAt(1.0, QColor("#D29224"))

    outline = QPen(QColor(140, 92, 26, 175 if is_flocked else 210), 1.35)
    outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(outline)
    painter.setBrush(gold_grad)
    painter.drawPath(crown)

    # Rounded base trim hugging head curve
    painter.setBrush(QColor("#F7CA5E"))
    painter.drawRoundedRect(QRectF(-9.8, -2.6, 19.6, 3.2), 1.6, 1.6)

    # Pastel sky & rose gem dots
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#5FA8D3"))
    painter.drawEllipse(QPointF(0.0, -1.0), 1.45, 1.45)
    painter.setBrush(QColor("#F48BA0"))
    painter.drawEllipse(QPointF(-5.4, -1.0), 1.1, 1.1)
    painter.drawEllipse(QPointF(5.4, -1.0), 1.1, 1.1)

    # Warm pearl tips
    painter.setBrush(QColor("#FFF6C4"))
    painter.drawEllipse(QPointF(0.0, -11.3), 1.5, 1.5)
    painter.drawEllipse(QPointF(-11.5, -8.3), 1.25, 1.25)
    painter.drawEllipse(QPointF(11.5, -8.3), 1.25, 1.25)
    painter.restore()


def draw_accessories(
    painter: QPainter,
    rect: QRectF,
    active_ids: Sequence[str],
    *,
    visual_state: str = "idle",
    facing_right: bool = True,
    skin: str = "storybook",
) -> None:
    """Render active vector accessories onto `painter` normalized to `rect`."""
    if not active_ids or rect.width() <= 0 or rect.height() <= 0:
        return

    active_set = {str(item).strip().lower() for item in active_ids}
    ordered = [acc_id for acc_id in _DRAW_ORDER if acc_id in active_set]
    if not ordered:
        return

    is_flocked = str(skin).strip().lower() == "flocked_3d"
    anchor = _resolve_anchor("flocked_3d" if is_flocked else "storybook", visual_state)

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(rect.left(), rect.top())
    painter.scale(rect.width() / 128.0, rect.height() / 128.0)

    if not facing_right:
        painter.translate(128.0, 0.0)
        painter.scale(-1.0, 1.0)

    for acc_id in ordered:
        if acc_id == "scarf":
            _draw_scarf(painter, anchor, is_flocked=is_flocked)
        elif acc_id == "headphones":
            _draw_headphones(painter, anchor, is_flocked=is_flocked)
        elif acc_id == "glasses":
            _draw_glasses(painter, anchor, is_flocked=is_flocked)
        elif acc_id == "clover":
            _draw_clover(painter, anchor, is_flocked=is_flocked)
        elif acc_id == "crown":
            _draw_crown(painter, anchor, is_flocked=is_flocked)

    painter.restore()


__all__ = ["SUPPORTED_ACCESSORIES", "draw_accessories"]
