"""Click-through transparent vector particle overlay following PetWindow."""

from __future__ import annotations

from dataclasses import dataclass
import math
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QWidget


@dataclass(slots=True)
class _Particle:
    kind: str  # "sparkle" | "heart" | "star" | "z_bubble" | "sweat_drop" | "crumb"
    x: float
    y: float
    vx: float
    vy: float
    gravity: float
    size: float
    color: QColor
    rotation: float
    v_rot: float
    age: float
    lifetime: float
    wobble_phase: float = 0.0
    wobble_amp: float = 0.0


def _draw_heart(painter: QPainter, size: float, color: QColor) -> None:
    s = size * 0.5
    path = QPainterPath()
    path.moveTo(0.0, s * 0.85)
    path.cubicTo(-s * 1.15, s * 0.15, -s * 1.15, -s * 0.85, 0.0, -s * 0.25)
    path.cubicTo(s * 1.15, -s * 0.85, s * 1.15, s * 0.15, 0.0, s * 0.85)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawPath(path)


def _draw_four_point_star(painter: QPainter, size: float, color: QColor) -> None:
    outer = size * 0.55
    inner = size * 0.2
    points: list[QPointF] = []
    for idx in range(8):
        angle = idx * (math.pi / 4.0)
        radius = outer if idx % 2 == 0 else inner
        points.append(QPointF(math.cos(angle) * radius, math.sin(angle) * radius))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawPolygon(QPolygonF(points))


def _draw_sparkle(painter: QPainter, size: float, color: QColor) -> None:
    glow = QColor(color)
    glow.setAlpha(max(0, min(255, int(color.alpha() * 0.45))))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(QRectF(-size * 0.55, -size * 0.55, size * 1.1, size * 1.1))
    painter.setBrush(color)
    painter.drawEllipse(QRectF(-size * 0.28, -size * 0.28, size * 0.56, size * 0.56))

    pen = QPen(color, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    arm = size * 0.52
    painter.drawLine(QPointF(-arm, 0.0), QPointF(arm, 0.0))
    painter.drawLine(QPointF(0.0, -arm), QPointF(0.0, arm))


def _draw_z_bubble(painter: QPainter, size: float, color: QColor) -> None:
    fill = QColor(color)
    fill.setAlpha(max(0, min(255, int(color.alpha() * 0.28))))
    border = QColor(color)
    border.setAlpha(max(0, min(255, int(color.alpha() * 0.85))))
    painter.setPen(QPen(border, 1.3))
    painter.setBrush(fill)
    painter.drawEllipse(QRectF(-size * 0.55, -size * 0.55, size * 1.1, size * 1.1))

    font = QFont("Segoe UI", max(7, int(size * 0.55)))
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QPen(color, 1.4))
    painter.drawText(
        QRectF(-size * 0.55, -size * 0.55, size * 1.1, size * 1.1),
        Qt.AlignmentFlag.AlignCenter,
        "Z",
    )


def _draw_sweat_drop(painter: QPainter, size: float, color: QColor) -> None:
    r = size * 0.45
    path = QPainterPath()
    path.moveTo(0.0, -r * 1.25)
    path.cubicTo(r * 0.95, -r * 0.1, r * 0.95, r * 0.95, 0.0, r * 1.0)
    path.cubicTo(-r * 0.95, r * 0.95, -r * 0.95, -r * 0.1, 0.0, -r * 1.25)
    edge = QColor("#4C9EC2")
    edge.setAlpha(color.alpha())
    painter.setPen(QPen(edge, 1.2))
    painter.setBrush(color)
    painter.drawPath(path)

    highlight = QColor(255, 255, 255, max(0, min(255, int(color.alpha() * 0.7))))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(highlight)
    painter.drawEllipse(QRectF(-r * 0.35, -r * 0.15, r * 0.35, r * 0.5))


def _draw_cookie_crumb(painter: QPainter, size: float, color: QColor) -> None:
    s = size * 0.5
    poly = QPolygonF(
        [
            QPointF(-s * 0.9, -s * 0.35),
            QPointF(-s * 0.2, -s * 0.95),
            QPointF(s * 0.85, -s * 0.45),
            QPointF(s * 0.65, s * 0.75),
            QPointF(-s * 0.55, s * 0.85),
        ]
    )
    edge = QColor("#9C6422")
    edge.setAlpha(max(0, min(255, int(color.alpha() * 0.85))))
    painter.setPen(QPen(edge, 1.0))
    painter.setBrush(color)
    painter.drawPolygon(poly)


class ParticleOverlay(QWidget):
    """Click-through 192x192 vector particle layer centered over PetWindow.

    Uses a single on-demand 30 FPS QTimer that stops and hides the widget
    automatically when no active particles remain (zero idle CPU).
    """

    OVERLAY_SIZE: int = 192
    _TIMER_INTERVAL_MS: int = 33
    _MAX_PARTICLES: int = 36

    def __init__(
        self,
        *,
        always_on_top: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._cleaned_up = False
        self._particles: list[_Particle] = []
        self._last_tick_at: float = 0.0

        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        if always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(self.OVERLAY_SIZE, self.OVERLAY_SIZE)

        self._timer = QTimer(self)
        self._timer.setInterval(self._TIMER_INTERVAL_MS)
        self._timer.timeout.connect(self._on_tick)

    @property
    def active_particle_count(self) -> int:
        return len(self._particles)

    @property
    def is_animating(self) -> bool:
        return self._timer.isActive()

    def follow_rect(self, pet_rect: QRect) -> None:
        """Keep the 192x192 overlay centered on the PetWindow frame geometry."""
        if self._cleaned_up:
            return
        center = pet_rect.center()
        x = center.x() - self.width() // 2
        y = center.y() - self.height() // 2
        self.move(x, y)

    def spawn(self, action: str) -> int:
        """Spawn vector particles for a reply/care action and start the on-demand timer."""
        if self._cleaned_up:
            return 0
        key = (action or "").strip().lower()
        cx = self.width() * 0.5
        cy = self.height() * 0.5
        new_particles: list[_Particle] = []

        if key == "nod":
            for offset_x, offset_y, vx, vy, size, hex_color in (
                (-16.0, -46.0, -8.0, -24.0, 9.5, "#FFE08A"),
                (18.0, -42.0, 10.0, -28.0, 8.5, "#FFD166"),
            ):
                new_particles.append(
                    _Particle(
                        kind="sparkle",
                        x=cx + offset_x,
                        y=cy + offset_y,
                        vx=vx,
                        vy=vy,
                        gravity=0.0,
                        size=size,
                        color=QColor(hex_color),
                        rotation=0.0,
                        v_rot=40.0,
                        age=0.0,
                        lifetime=0.65,
                    )
                )
        elif key == "bounce":
            for offset_x, offset_y, vx, vy, size, phase in (
                (16.0, -40.0, 14.0, -42.0, 13.0, 0.0),
                (30.0, -26.0, 22.0, -36.0, 10.5, 1.4),
                (-14.0, -44.0, -10.0, -38.0, 11.0, 2.6),
            ):
                new_particles.append(
                    _Particle(
                        kind="heart",
                        x=cx + offset_x,
                        y=cy + offset_y,
                        vx=vx,
                        vy=vy,
                        gravity=0.0,
                        size=size,
                        color=QColor("#FF7E9D"),
                        rotation=0.0,
                        v_rot=0.0,
                        age=0.0,
                        lifetime=0.92,
                        wobble_phase=phase,
                        wobble_amp=12.0,
                    )
                )
        elif key == "cheer":
            star_specs = (
                (-38.0, -32.0, -34.0, -42.0, 12.0, "#89C4E8", -120.0),
                (38.0, -34.0, 36.0, -44.0, 13.0, "#FFD166", 140.0),
                (-22.0, -52.0, -18.0, -52.0, 11.0, "#FFD166", 110.0),
                (22.0, -50.0, 20.0, -50.0, 11.5, "#89C4E8", -130.0),
                (0.0, -58.0, 4.0, -56.0, 13.5, "#FFD166", 95.0),
                (44.0, -10.0, 38.0, -24.0, 10.0, "#89C4E8", 150.0),
            )
            for ox, oy, vx, vy, size, hex_color, v_rot in star_specs:
                new_particles.append(
                    _Particle(
                        kind="star",
                        x=cx + ox,
                        y=cy + oy,
                        vx=vx,
                        vy=vy,
                        gravity=28.0,
                        size=size,
                        color=QColor(hex_color),
                        rotation=0.0,
                        v_rot=v_rot,
                        age=0.0,
                        lifetime=1.08,
                    )
                )
        elif key == "yawn":
            for ox, oy, vx, vy, size, life, phase in (
                (24.0, -32.0, 12.0, -22.0, 12.0, 1.15, 0.0),
                (36.0, -44.0, 14.0, -26.0, 14.5, 1.30, 1.5),
                (16.0, -20.0, 10.0, -18.0, 10.5, 1.00, 3.0),
            ):
                new_particles.append(
                    _Particle(
                        kind="z_bubble",
                        x=cx + ox,
                        y=cy + oy,
                        vx=vx,
                        vy=vy,
                        gravity=0.0,
                        size=size,
                        color=QColor("#B8C8F0"),
                        rotation=0.0,
                        v_rot=0.0,
                        age=0.0,
                        lifetime=life,
                        wobble_phase=phase,
                        wobble_amp=9.0,
                    )
                )
        elif key == "sweat":
            new_particles.append(
                _Particle(
                    kind="sweat_drop",
                    x=cx + 28.0,
                    y=cy - 34.0,
                    vx=3.0,
                    vy=18.0,
                    gravity=22.0,
                    size=12.5,
                    color=QColor("#7EC8E3"),
                    rotation=0.0,
                    v_rot=0.0,
                    age=0.0,
                    lifetime=0.68,
                )
            )
        elif key == "eat":
            # Crispy golden cookie crumbs scattering outward with gentle gravity
            crumb_specs = (
                (-16.0, 2.0, -48.0, -34.0, 7.5, "#E2A44D", -180.0),
                (16.0, 2.0, 50.0, -36.0, 7.0, "#F2C97D", 190.0),
                (-22.0, 10.0, -56.0, -16.0, 6.2, "#F2C97D", -150.0),
                (22.0, 10.0, 54.0, -18.0, 6.5, "#E2A44D", 160.0),
                (-8.0, -4.0, -28.0, -46.0, 5.8, "#E2A44D", -210.0),
                (10.0, -4.0, 30.0, -44.0, 6.0, "#F2C97D", 200.0),
            )
            for ox, oy, vx, vy, size, hex_color, v_rot in crumb_specs:
                new_particles.append(
                    _Particle(
                        kind="crumb",
                        x=cx + ox,
                        y=cy + oy,
                        vx=vx,
                        vy=vy,
                        gravity=125.0,
                        size=size,
                        color=QColor(hex_color),
                        rotation=ox * 4.0,
                        v_rot=v_rot,
                        age=0.0,
                        lifetime=0.92,
                    )
                )
            # 2 pink mini hearts floating upward happily
            for ox, oy, vx, vy, size, phase in (
                (-18.0, -40.0, -12.0, -38.0, 11.0, 0.4),
                (22.0, -44.0, 14.0, -42.0, 12.0, 1.9),
            ):
                new_particles.append(
                    _Particle(
                        kind="heart",
                        x=cx + ox,
                        y=cy + oy,
                        vx=vx,
                        vy=vy,
                        gravity=0.0,
                        size=size,
                        color=QColor("#FF7E9D"),
                        rotation=0.0,
                        v_rot=0.0,
                        age=0.0,
                        lifetime=1.05,
                        wobble_phase=phase,
                        wobble_amp=10.0,
                    )
                )
        else:
            return 0

        self._particles.extend(new_particles)
        if len(self._particles) > self._MAX_PARTICLES:
            self._particles = self._particles[-self._MAX_PARTICLES :]

        self._last_tick_at = time.monotonic()
        if not self.isVisible():
            self.show()
        self.raise_()
        if not self._timer.isActive():
            self._timer.start()
        self.update()
        return len(new_particles)

    def step(self, dt: float = 1.0 / 30.0) -> None:
        """Advance active particles by `dt` seconds, stopping and hiding when empty."""
        if self._cleaned_up:
            return
        safe_dt = max(0.001, min(0.1, float(dt)))
        alive: list[_Particle] = []
        for p in self._particles:
            p.age += safe_dt
            if p.age >= p.lifetime:
                continue
            p.vy += p.gravity * safe_dt
            wobble_vx = (
                math.cos(p.age * 5.0 + p.wobble_phase) * p.wobble_amp
                if p.wobble_amp > 0.0
                else 0.0
            )
            p.x += (p.vx + wobble_vx) * safe_dt
            p.y += p.vy * safe_dt
            p.rotation += p.v_rot * safe_dt
            alive.append(p)

        self._particles = alive
        if not self._particles:
            self._timer.stop()
            self.hide()
            return
        self.update()

    def _on_tick(self) -> None:
        now = time.monotonic()
        dt = now - self._last_tick_at if self._last_tick_at > 0.0 else (1.0 / 30.0)
        self._last_tick_at = now
        self.step(dt)

    def clear(self) -> None:
        """Remove all active particles, stop timer, and hide overlay."""
        self._particles.clear()
        self._timer.stop()
        self.hide()

    def cleanup(self) -> None:
        """Idempotently stop animation timer, clear particles, and hide overlay."""
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._particles.clear()
        self._timer.stop()
        self.hide()

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        for p in self._particles:
            progress = min(1.0, max(0.0, p.age / max(0.01, p.lifetime)))
            # Smooth quick fade-in (first 12%) and smooth fade-out (last 45%)
            if progress < 0.12:
                alpha_factor = progress / 0.12
            elif progress > 0.55:
                alpha_factor = max(0.0, 1.0 - (progress - 0.55) / 0.45)
            else:
                alpha_factor = 1.0

            draw_color = QColor(p.color)
            draw_color.setAlpha(max(0, min(255, int(round(alpha_factor * 255)))))

            painter.save()
            painter.translate(p.x, p.y)
            if abs(p.rotation) > 1e-3:
                painter.rotate(p.rotation)

            if p.kind == "heart":
                _draw_heart(painter, p.size, draw_color)
            elif p.kind == "star":
                _draw_four_point_star(painter, p.size, draw_color)
            elif p.kind == "sparkle":
                _draw_sparkle(painter, p.size, draw_color)
            elif p.kind == "z_bubble":
                _draw_z_bubble(painter, p.size, draw_color)
            elif p.kind == "sweat_drop":
                _draw_sweat_drop(painter, p.size, draw_color)
            elif p.kind == "crumb":
                _draw_cookie_crumb(painter, p.size, draw_color)
            painter.restore()

        painter.end()


__all__ = ["ParticleOverlay"]
