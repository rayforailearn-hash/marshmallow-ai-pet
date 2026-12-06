"""Pure-QPainter vector accessory overlay compatible with both Storybook and 3D Flocked skins."""

from __future__ import annotations

from collections.abc import Sequence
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

# Deterministic layering order from back/neck to crown
_DRAW_ORDER: tuple[str, ...] = ("scarf", "headphones", "glasses", "clover", "crown")


def _draw_scarf(painter: QPainter, *, is_sleeping: bool, head_dx: float, head_dy: float) -> None:
    """Draw a cozy coral-and-cream knit scarf wrapped softly around the neck."""
    if is_sleeping:
        return
    outline = QPen(QColor("#6E4438"), 2.0)
    outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    outline.setCapStyle(Qt.PenCapStyle.RoundCap)

    cx = 78.0 + head_dx
    cy = 77.5 + head_dy

    grad = QLinearGradient(cx - 24.0, cy, cx + 24.0, cy + 12.0)
    grad.setColorAt(0.0, QColor("#F2846E"))
    grad.setColorAt(0.5, QColor("#F7A089"))
    grad.setColorAt(1.0, QColor("#E76F5A"))

    painter.setPen(outline)
    painter.setBrush(grad)

    # Hanging scarf tail tucked slightly right of chest center
    tail = QPainterPath()
    tail.moveTo(cx + 8.0, cy + 4.0)
    tail.quadTo(cx + 16.0, cy + 12.0, cx + 14.0, cy + 23.0)
    tail.lineTo(cx + 4.0, cy + 21.0)
    tail.quadTo(cx + 5.0, cy + 12.0, cx + 0.0, cy + 5.0)
    tail.closeSubpath()
    painter.drawPath(tail)

    # Cream stripe accents on hanging tail
    stripe_pen = QPen(QColor("#FFF4E4"), 2.0)
    stripe_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(stripe_pen)
    painter.drawLine(QPointF(cx + 5.5, cy + 16.0), QPointF(cx + 12.8, cy + 17.3))
    painter.drawLine(QPointF(cx + 5.0, cy + 19.2), QPointF(cx + 12.5, cy + 20.5))

    # Main curved collar wrap
    collar = QPainterPath()
    collar.moveTo(cx - 21.0, cy - 1.5)
    collar.quadTo(cx, cy + 9.5, cx + 21.0, cy - 1.5)
    collar.quadTo(cx + 23.0, cy + 3.0, cx + 19.0, cy + 6.8)
    collar.quadTo(cx, cy + 15.8, cx - 19.0, cy + 6.8)
    collar.quadTo(cx - 23.0, cy + 3.0, cx - 21.0, cy - 1.5)
    collar.closeSubpath()
    painter.setPen(outline)
    painter.setBrush(grad)
    painter.drawPath(collar)

    # Soft cream stitch highlights along collar
    painter.setPen(QPen(QColor("#FFF6EB"), 1.5, Qt.PenStyle.DashLine))
    stitch = QPainterPath()
    stitch.moveTo(cx - 16.5, cy + 3.5)
    stitch.quadTo(cx, cy + 11.0, cx + 16.5, cy + 3.5)
    painter.drawPath(stitch)


def _draw_headphones(painter: QPainter, *, head_dx: float, head_dy: float) -> None:
    """Draw pastel sky-blue and cream over-ear headphones arching across the head."""
    cx = 79.0 + head_dx
    # Arch band hugging the rounded fluffy head
    band_pen = QPen(QColor("#5FA8D3"), 4.4)
    band_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(band_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    arch = QPainterPath()
    arch.moveTo(cx - 31.0, 52.0 + head_dy)
    arch.cubicTo(
        cx - 33.0,
        20.0 + head_dy,
        cx + 33.0,
        20.0 + head_dy,
        cx + 31.0,
        52.0 + head_dy,
    )
    painter.drawPath(arch)

    # Soft inner cushion highlight along arch top
    highlight_pen = QPen(QColor("#E3F3FC"), 1.7)
    highlight_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(highlight_pen)
    arch_hi = QPainterPath()
    arch_hi.moveTo(cx - 18.0, 29.0 + head_dy)
    arch_hi.quadTo(cx, 22.0 + head_dy, cx + 18.0, 29.0 + head_dy)
    painter.drawPath(arch_hi)

    # Left and right cushioned earcups
    cup_outline = QPen(QColor("#4C6B82"), 1.8)
    for cup_x, is_left in ((cx - 31.0, True), (cx + 31.0, False)):
        cy = 54.0 + head_dy
        painter.setPen(cup_outline)
        painter.setBrush(QColor("#FFF7EC"))
        pad_x = cup_x - 2.0 if is_left else cup_x - 6.5
        painter.drawRoundedRect(QRectF(pad_x, cy - 9.5, 8.5, 19.0), 4.2, 4.2)

        painter.setBrush(QColor("#78BBE2"))
        shell_x = cup_x - 7.0 if is_left else cup_x - 1.5
        painter.drawRoundedRect(QRectF(shell_x, cy - 8.2, 8.5, 16.4), 4.0, 4.0)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFDF9"))
        dot_x = shell_x + 2.8 if is_left else shell_x + 3.6
        painter.drawEllipse(QRectF(dot_x, cy - 3.0, 2.2, 2.2))


def _draw_glasses(painter: QPainter, *, head_dx: float, head_dy: float) -> None:
    """Draw warm espresso-gold round glasses aligned over Marshmallow's eyes."""
    cy = 55.0 + head_dy
    left_cx = 71.5 + head_dx
    right_cx = 92.5 + head_dx
    radius = 7.8

    # Soft semi-transparent sky tint inside lenses
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(220, 242, 255, 68))
    painter.drawEllipse(QPointF(left_cx, cy), radius, radius)
    painter.drawEllipse(QPointF(right_cx, cy), radius, radius)

    # Crisp diagonal lens specular gleam
    gleam_pen = QPen(QColor(255, 255, 255, 195), 1.6)
    gleam_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(gleam_pen)
    for lx in (left_cx, right_cx):
        painter.drawLine(QPointF(lx - 3.6, cy - 2.6), QPointF(lx - 1.0, cy - 4.4))

    # Warm tortoiseshell / espresso frames + bridge + side temples
    frame_pen = QPen(QColor("#5C4033"), 2.1)
    frame_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(frame_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(left_cx, cy), radius, radius)
    painter.drawEllipse(QPointF(right_cx, cy), radius, radius)

    # Nose bridge arc
    bridge = QPainterPath()
    bridge.moveTo(left_cx + radius, cy - 0.5)
    bridge.quadTo((left_cx + right_cx) * 0.5, cy - 2.8, right_cx - radius, cy - 0.5)
    painter.drawPath(bridge)

    # Short side temples
    painter.drawLine(
        QPointF(left_cx - radius, cy - 0.8),
        QPointF(left_cx - radius - 4.5, cy - 2.2),
    )
    painter.drawLine(
        QPointF(right_cx + radius, cy - 0.8),
        QPointF(right_cx + radius + 3.5, cy - 2.0),
    )


def _draw_clover(painter: QPainter, *, head_dx: float, head_dy: float) -> None:
    """Draw a cheerful four-leaf clover hairpin clipped near the upper-right ear."""
    cx = 93.5 + head_dx
    cy = 31.5 + head_dy

    painter.save()
    painter.translate(cx, cy)
    painter.rotate(16.0)

    # Tiny golden hairpin bar
    pin_pen = QPen(QColor("#D99B38"), 2.0)
    pin_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pin_pen)
    painter.drawLine(QPointF(-7.5, 4.0), QPointF(6.5, 5.2))

    # Four heart-like emerald clover leaves
    leaf_pen = QPen(QColor("#2F6D3C"), 1.4)
    painter.setPen(leaf_pen)
    painter.setBrush(QColor("#62C370"))
    for angle_deg in (0.0, 90.0, 180.0, 270.0):
        rad = math.radians(angle_deg)
        lx = math.cos(rad) * 4.6
        ly = math.sin(rad) * 4.6
        painter.drawEllipse(QPointF(lx, ly), 4.1, 4.1)

    # Center bright highlight bud
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#B7F0AD"))
    painter.drawEllipse(QPointF(0.0, 0.0), 2.1, 2.1)
    painter.restore()


def _draw_crown(painter: QPainter, *, head_dx: float, head_dy: float) -> None:
    """Draw a gleaming golden 3-peak mini crown perched between Marshmallow's ears."""
    cx = 79.0 + head_dx
    base_y = 31.0 + head_dy

    crown = QPainterPath()
    crown.moveTo(cx - 12.0, base_y)
    crown.lineTo(cx - 14.5, base_y - 10.0)
    crown.lineTo(cx - 6.0, base_y - 4.8)
    crown.lineTo(cx, base_y - 13.5)
    crown.lineTo(cx + 6.0, base_y - 4.8)
    crown.lineTo(cx + 14.5, base_y - 10.0)
    crown.lineTo(cx + 12.0, base_y)
    crown.closeSubpath()

    gold_grad = QLinearGradient(cx, base_y - 14.0, cx, base_y)
    gold_grad.setColorAt(0.0, QColor("#FFE484"))
    gold_grad.setColorAt(0.55, QColor("#F5C249"))
    gold_grad.setColorAt(1.0, QColor("#D99622"))

    outline = QPen(QColor("#8C5A14"), 1.8)
    outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(outline)
    painter.setBrush(gold_grad)
    painter.drawPath(crown)

    # Base trim band
    painter.setBrush(QColor("#F7C95C"))
    painter.drawRoundedRect(QRectF(cx - 12.2, base_y - 3.2, 24.4, 3.8), 1.8, 1.8)

    # Cute pastel gems on crown band
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#5FA8D3"))
    painter.drawEllipse(QPointF(cx, base_y - 1.3), 1.8, 1.8)
    painter.setBrush(QColor("#F48BA0"))
    painter.drawEllipse(QPointF(cx - 6.8, base_y - 1.3), 1.4, 1.4)
    painter.drawEllipse(QPointF(cx + 6.8, base_y - 1.3), 1.4, 1.4)

    # Little golden pearl tips
    painter.setBrush(QColor("#FFF3B8"))
    painter.drawEllipse(QPointF(cx, base_y - 14.1), 1.9, 1.9)
    painter.drawEllipse(QPointF(cx - 14.6, base_y - 10.5), 1.5, 1.5)
    painter.drawEllipse(QPointF(cx + 14.6, base_y - 10.5), 1.5, 1.5)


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

    norm_state = str(visual_state or "idle").strip().lower()
    is_sleeping = norm_state == "sleeping"
    is_flocked = skin == "flocked_3d"
    head_dx = 3.0 if is_flocked else 0.0
    head_dy = 22.0 if is_sleeping else (-5.5 if is_flocked else 0.0)

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(rect.left(), rect.top())
    painter.scale(rect.width() / 128.0, rect.height() / 128.0)

    if not facing_right:
        painter.translate(128.0, 0.0)
        painter.scale(-1.0, 1.0)

    for acc_id in ordered:
        if acc_id == "scarf":
            _draw_scarf(painter, is_sleeping=is_sleeping, head_dx=head_dx, head_dy=head_dy)
        elif acc_id == "headphones":
            _draw_headphones(painter, head_dx=head_dx, head_dy=head_dy)
        elif acc_id == "glasses":
            _draw_glasses(painter, head_dx=head_dx, head_dy=head_dy)
        elif acc_id == "clover":
            _draw_clover(painter, head_dx=head_dx, head_dy=head_dy)
        elif acc_id == "crown":
            _draw_crown(painter, head_dx=head_dx, head_dy=head_dy)

    painter.restore()


__all__ = ["SUPPORTED_ACCESSORIES", "draw_accessories"]
