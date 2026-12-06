"""Option D layered accessory & companion renderer for Storybook and 3D Flocked skins.

Renders skin-matched transparent PNGs and soft radial-glow auras in three Z-order layers:
- ``behind``: Warm Stardust Halo (``stardust_halo``) & Fluffy Cloud Cushion (``cloud_cushion``)
- ``head``: Per-frame tracked Mini Crown (``crown``) & Clover Clip (``clover``) PNGs
- ``companion``: Floating Music Notes (``music_notes``) hovering cleanly beside Marshmallow
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

SUPPORTED_ACCESSORIES: tuple[str, ...] = (
    "stardust_halo",
    "cloud_cushion",
    "clover",
    "crown",
    "music_notes",
)

BEHIND_ACCESSORIES: frozenset[str] = frozenset({"stardust_halo", "cloud_cushion"})
HEAD_ACCESSORIES: frozenset[str] = frozenset({"clover", "crown"})
COMPANION_ACCESSORIES: frozenset[str] = frozenset({"music_notes"})

_LEGACY_ALIASES: dict[str, str] = {
    "glasses": "stardust_halo",
    "headphones": "music_notes",
    "scarf": "cloud_cushion",
}

_BEHIND_ORDER: tuple[str, ...] = ("stardust_halo", "cloud_cushion")
_HEAD_ORDER: tuple[str, ...] = ("clover", "crown")
_COMPANION_ORDER: tuple[str, ...] = ("music_notes",)

# Cached QPixmaps keyed by (skin, accessory_id)
_PIXMAP_CACHE: dict[tuple[str, str], QPixmap | None] = {}


@dataclass(frozen=True, slots=True)
class _HeadPoseAnchor:
    """Measured 128x128 head/ear base coordinates for `(skin, visual_state)` frame 0."""

    crown: tuple[float, float]
    ear_clip: tuple[float, float]
    tilt_deg: float = 0.0
    hide_crown: bool = False


# Measured against assets/sprites/<state>/frame_01.png (128x128)
_STORYBOOK_ANCHORS: dict[str, _HeadPoseAnchor] = {
    "idle": _HeadPoseAnchor(crown=(80.5, 27.5), ear_clip=(97.0, 29.0), tilt_deg=-6.0),
    "walk": _HeadPoseAnchor(crown=(94.0, 27.5), ear_clip=(106.5, 29.5), tilt_deg=-4.5),
    "happy": _HeadPoseAnchor(crown=(75.5, 28.5), ear_clip=(91.5, 28.0), tilt_deg=-11.0),
    "eating": _HeadPoseAnchor(crown=(80.0, 28.0), ear_clip=(96.0, 29.0), tilt_deg=-5.0),
    "thinking": _HeadPoseAnchor(crown=(55.5, 30.0), ear_clip=(72.5, 26.5), tilt_deg=-22.0),
    "working": _HeadPoseAnchor(crown=(71.5, 29.5), ear_clip=(87.5, 31.5), tilt_deg=-1.0),
    "studying": _HeadPoseAnchor(crown=(68.5, 28.0), ear_clip=(84.5, 30.0), tilt_deg=-2.0),
    "sleeping": _HeadPoseAnchor(
        crown=(39.0, 74.0),
        ear_clip=(53.5, 75.5),
        tilt_deg=-16.0,
        hide_crown=True,
    ),
    "tired": _HeadPoseAnchor(crown=(78.5, 30.0), ear_clip=(95.0, 31.5), tilt_deg=-6.0),
    "alert": _HeadPoseAnchor(crown=(45.0, 30.0), ear_clip=(62.0, 32.0), tilt_deg=0.0),
}

# Measured against assets/sprites_flocked/<state>/frame_01.png (128x128)
_FLOCKED_ANCHORS: dict[str, _HeadPoseAnchor] = {
    "idle": _HeadPoseAnchor(crown=(81.5, 19.5), ear_clip=(97.5, 21.5), tilt_deg=-2.5),
    "walk": _HeadPoseAnchor(crown=(84.5, 21.5), ear_clip=(99.5, 23.5), tilt_deg=-1.5),
    "happy": _HeadPoseAnchor(crown=(76.5, 19.5), ear_clip=(91.5, 21.5), tilt_deg=3.0),
    "eating": _HeadPoseAnchor(crown=(80.5, 20.5), ear_clip=(96.5, 22.5), tilt_deg=-2.5),
    "thinking": _HeadPoseAnchor(crown=(71.0, 20.5), ear_clip=(87.0, 19.5), tilt_deg=-16.0),
    "working": _HeadPoseAnchor(crown=(78.5, 39.5), ear_clip=(93.5, 41.5), tilt_deg=0.0),
    "studying": _HeadPoseAnchor(crown=(68.5, 19.5), ear_clip=(84.0, 21.5), tilt_deg=-1.0),
    "sleeping": _HeadPoseAnchor(
        crown=(94.0, 74.5),
        ear_clip=(106.5, 79.0),
        tilt_deg=14.0,
        hide_crown=True,
    ),
    "tired": _HeadPoseAnchor(crown=(81.5, 20.5), ear_clip=(97.5, 22.5), tilt_deg=-4.0),
    "alert": _HeadPoseAnchor(crown=(83.5, 20.0), ear_clip=(99.0, 22.0), tilt_deg=-1.5),
}

# Pixel-measured per-frame (dx, dy) head offsets relative to frame_01 of each state
_STORYBOOK_FRAME_OFFSETS: dict[str, tuple[tuple[float, float], ...]] = {
    "idle": ((0.0, 0.0), (1.1, -2.0), (0.0, 1.0)),
    "walk": (
        (0.0, 0.0),
        (0.0, 0.0),
        (-1.6, -5.0),
        (-1.6, -5.0),
        (-2.2, 2.0),
        (-2.2, 2.0),
        (2.4, -6.0),
        (2.4, -6.0),
    ),
    "happy": ((0.0, 0.0), (2.4, -7.0), (1.9, -4.0)),
    "thinking": ((0.0, 0.0), (2.6, -2.0), (3.8, 2.0)),
    "working": ((0.0, 0.0), (0.2, 1.0), (0.5, -1.0)),
    "sleeping": ((0.0, 0.0), (1.3, -4.0), (3.1, -3.0)),
    "tired": ((0.0, 0.0), (-1.7, 5.0), (-0.3, 2.0)),
    "alert": ((0.0, 0.0), (5.4, -8.0), (2.9, -5.0)),
    "eating": ((0.0, 0.0), (0.1, 2.0), (0.6, 0.0), (1.2, -2.0)),
    "studying": ((0.0, 0.0), (1.9, -5.0), (0.2, -4.0), (2.5, -3.0)),
}

_FLOCKED_FRAME_OFFSETS: dict[str, tuple[tuple[float, float], ...]] = {
    "idle": ((0.0, 0.0), (0.7, 3.0), (0.4, -2.0)),
    "happy": ((0.0, 0.0), (-0.6, -9.0), (0.2, 2.0)),
    "thinking": ((0.0, 0.0), (-0.6, -4.0), (0.4, -2.0)),
    "sleeping": ((0.0, 0.0), (0.1, 1.0), (-0.8, -2.0)),
    "walk": (
        (0.0, 0.0),
        (0.0, 0.0),
        (-0.2, -3.0),
        (-0.2, -3.0),
        (-0.1, -3.0),
        (-0.1, -3.0),
        (-0.2, -1.0),
        (-0.2, -1.0),
    ),
    "working": ((0.0, 0.0), (-0.6, 2.0), (-0.3, -2.0)),
    "alert": ((0.0, 0.0), (0.7, -9.0), (-0.4, -2.0)),
    "tired": ((0.0, 0.0), (0.3, 4.0), (0.3, -1.0)),
    "eating": ((0.0, 0.0), (-0.5, -5.0), (1.1, 0.0), (1.4, 3.0)),
    "studying": ((0.0, 0.0), (-0.6, 2.0), (0.6, 1.0), (0.1, -1.0)),
}


def _resolve_accessories_dir() -> Path:
    cwd_dir = Path("assets/accessories")
    if cwd_dir.is_dir():
        return cwd_dir
    repo_dir = Path(__file__).resolve().parents[3] / "assets" / "accessories"
    if repo_dir.is_dir():
        return repo_dir
    return cwd_dir


def _load_accessory_pixmap(skin: str, acc_id: str) -> QPixmap | None:
    norm_skin = "flocked_3d" if skin == "flocked_3d" else "storybook"
    cache_key = (norm_skin, acc_id)
    if cache_key in _PIXMAP_CACHE:
        return _PIXMAP_CACHE[cache_key]

    base_dir = _resolve_accessories_dir()
    candidate = base_dir / norm_skin / f"{acc_id}.png"
    if not candidate.is_file():
        fallback_skin = "storybook" if norm_skin == "flocked_3d" else "flocked_3d"
        candidate = base_dir / fallback_skin / f"{acc_id}.png"

    pixmap: QPixmap | None = None
    if candidate.is_file():
        loaded = QPixmap(str(candidate))
        if not loaded.isNull():
            pixmap = loaded
    _PIXMAP_CACHE[cache_key] = pixmap
    return pixmap


def _resolve_anchor(skin: str, visual_state: str) -> _HeadPoseAnchor:
    table = _FLOCKED_ANCHORS if skin == "flocked_3d" else _STORYBOOK_ANCHORS
    key = str(visual_state or "idle").strip().lower()
    return table.get(key, table["idle"])


def _resolve_frame_offset(skin: str, visual_state: str, frame_index: int) -> tuple[float, float]:
    table = _FLOCKED_FRAME_OFFSETS if skin == "flocked_3d" else _STORYBOOK_FRAME_OFFSETS
    key = str(visual_state or "idle").strip().lower()
    seq = table.get(key)
    if not seq:
        return (0.0, 0.0)
    return seq[max(0, int(frame_index)) % len(seq)]


def _draw_four_point_star(
    painter: QPainter,
    cx: float,
    cy: float,
    radius: float,
    color: QColor,
) -> None:
    inner = radius * 0.28
    path = QPainterPath()
    path.moveTo(cx, cy - radius)
    path.quadTo(cx + inner, cy - inner, cx + radius, cy)
    path.quadTo(cx + inner, cy + inner, cx, cy + radius)
    path.quadTo(cx - inner, cy + inner, cx - radius, cy)
    path.quadTo(cx - inner, cy - inner, cx, cy - radius)
    path.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawPath(path)


def _draw_stardust_halo(
    painter: QPainter,
    *,
    visual_state: str,
    frame_index: int,
    is_flocked: bool,
) -> None:
    """Draw a soft warm champagne-gold stardust aura & twinkling sparkles behind Marshmallow."""
    is_sleeping = visual_state == "sleeping"
    cx = 64.0
    cy = 92.0 if is_sleeping else 68.0
    radius = 74.0 if is_sleeping else 76.0

    painter.save()
    grad = QRadialGradient(cx, cy, radius)
    if is_flocked:
        grad.setColorAt(0.0, QColor(255, 238, 186, 105))
        grad.setColorAt(0.45, QColor(255, 224, 158, 62))
        grad.setColorAt(0.76, QColor(255, 240, 206, 24))
        grad.setColorAt(1.0, QColor(255, 244, 218, 0))
    else:
        grad.setColorAt(0.0, QColor(255, 236, 178, 92))
        grad.setColorAt(0.48, QColor(255, 222, 165, 52))
        grad.setColorAt(0.78, QColor(246, 210, 218, 22))
        grad.setColorAt(1.0, QColor(255, 242, 210, 0))

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(grad)
    painter.drawEllipse(QPointF(cx, cy), radius, radius * (0.74 if is_sleeping else 0.94))

    # Gentle twinkling 4-point pastel stars around outer ring (avoiding top-right !/?/Zzz zone)
    phase = int(frame_index) % 4
    star_specs: tuple[tuple[float, float, float, QColor], ...] = (
        (6.0, 48.0 if not is_sleeping else 76.0, 5.2, QColor(255, 216, 114, 225)),
        (16.0, 96.0 if not is_sleeping else 108.0, 3.6, QColor(255, 242, 186, 210)),
        (122.0, 82.0 if not is_sleeping else 104.0, 4.8, QColor(255, 214, 120, 220)),
        (114.0, 44.0 if not is_sleeping else 68.0, 3.3, QColor(178, 222, 248, 205)),
        (30.0, 10.0 if not is_sleeping else 52.0, 4.0, QColor(255, 228, 146, 215)),
        (98.0, 12.0 if not is_sleeping else 54.0, 3.4, QColor(248, 198, 210, 200)),
    )
    for idx, (sx, sy, sr, color) in enumerate(star_specs):
        twinkle = 1.0 + 0.16 * math.sin((phase + idx) * (math.pi * 0.5))
        _draw_four_point_star(painter, sx, sy, sr * twinkle, color)

    # Tiny warm stardust dots
    dot_positions = (
        (12.0, 70.0),
        (118.0, 62.0),
        (22.0, 26.0),
        (106.0, 102.0),
    )
    painter.setBrush(QColor(255, 232, 162, 185))
    for idx, (dx, dy) in enumerate(dot_positions):
        dot_r = 1.5 if (idx + phase) % 2 == 0 else 1.1
        painter.drawEllipse(QPointF(dx, dy + (14.0 if is_sleeping else 0.0)), dot_r, dot_r)
    painter.restore()


def _draw_cloud_cushion(
    painter: QPainter,
    *,
    skin: str,
    visual_state: str,
    is_flocked: bool,
) -> None:
    """Draw a plush cloud cushion right beneath Marshmallow's paws (auto-hidden on walk)."""
    if visual_state == "walk":
        return

    is_sleeping = visual_state == "sleeping"
    if is_flocked:
        target_w = 142.0 if is_sleeping else 134.0
        target_h = 76.0 if is_sleeping else 74.0
        cy = 108.0
    else:
        target_w = 138.0 if is_sleeping else 130.0
        target_h = 74.0 if is_sleeping else 72.0
        cy = 109.0
    cx = 64.0
    dest = QRectF(cx - target_w * 0.5, cy - target_h * 0.5, target_w, target_h)

    painter.save()
    # Soft ambient ground contact shadow beneath the cushion (kept strictly inside 176x176 canvas)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(110, 88, 70, 32 if is_flocked else 24))
    painter.drawEllipse(QRectF(cx - target_w * 0.40, dest.bottom() - 10.0, target_w * 0.80, 12.0))

    pixmap = _load_accessory_pixmap(skin, "cloud_cushion")
    if pixmap is not None:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(dest, pixmap, QRectF(0.0, 0.0, float(pixmap.width()), float(pixmap.height())))
    else:
        # Clean fallback if PNG asset is unavailable in isolated unit tests
        outline = (
            Qt.PenStyle.NoPen
            if is_flocked
            else QPen(QColor("#6E5544"), 1.6)
        )
        painter.setPen(outline)
        painter.setBrush(QColor("#FFFBF2"))
        painter.drawEllipse(QRectF(cx - 56.0, cy - 16.0, 112.0, 44.0))
        painter.drawEllipse(QRectF(cx - 64.0, cy - 8.0, 42.0, 32.0))
        painter.drawEllipse(QRectF(cx + 22.0, cy - 8.0, 42.0, 32.0))
    painter.restore()


def _draw_head_png(
    painter: QPainter,
    *,
    skin: str,
    acc_id: str,
    anchor: _HeadPoseAnchor,
    frame_offset: tuple[float, float],
    is_flocked: bool,
) -> None:
    """Draw a skin-matched transparent PNG head accessory locked to per-frame head offsets."""
    if acc_id == "crown" and anchor.hide_crown:
        return

    fdx, fdy = frame_offset
    if acc_id == "crown":
        cx = anchor.crown[0] + fdx
        cy = anchor.crown[1] + fdy - 3.5
        rot_deg = anchor.tilt_deg * 0.72
        target_w = 27.0 if is_flocked else 28.0
        target_h = 24.0 if is_flocked else 23.5
        shadow_rect = QRectF(-10.5, 5.5, 21.0, 5.0)
    else:
        cx = anchor.ear_clip[0] + fdx
        cy = anchor.ear_clip[1] + fdy
        rot_deg = anchor.tilt_deg + 14.0
        target_w = 20.5 if is_flocked else 21.0
        target_h = 20.5 if is_flocked else 21.5
        shadow_rect = QRectF(-7.5, 3.0, 15.0, 5.5)

    painter.save()
    painter.translate(cx, cy)
    painter.rotate(rot_deg)

    # Soft fur contact shadow nesting the accessory into Marshmallow's head fur
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(96, 72, 46, 46 if is_flocked else 32))
    painter.drawEllipse(shadow_rect)

    pixmap = _load_accessory_pixmap(skin, acc_id)
    dest = QRectF(-target_w * 0.5, -target_h * 0.5, target_w, target_h)
    if pixmap is not None:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(dest, pixmap, QRectF(0.0, 0.0, float(pixmap.width()), float(pixmap.height())))
    else:
        # Minimal clean vector fallback when PNG asset isn't present
        if acc_id == "crown":
            painter.setPen(QPen(QColor("#8C5C1A"), 1.3))
            painter.setBrush(QColor("#F5C34B"))
            crown = QPainterPath()
            crown.moveTo(-9.0, 6.0)
            crown.lineTo(-10.5, -3.0)
            crown.lineTo(-4.0, 1.0)
            crown.lineTo(0.0, -6.5)
            crown.lineTo(4.0, 1.0)
            crown.lineTo(10.5, -3.0)
            crown.lineTo(9.0, 6.0)
            crown.closeSubpath()
            painter.drawPath(crown)
        else:
            painter.setPen(QPen(QColor("#3A7D44"), 1.1))
            painter.setBrush(QColor("#6CD076"))
            for angle in (0.0, 90.0, 180.0, 270.0):
                rad = math.radians(angle)
                painter.drawEllipse(QPointF(math.cos(rad) * 3.6, math.sin(rad) * 3.6), 3.4, 3.4)
    painter.restore()


def _draw_music_notes(
    painter: QPainter,
    *,
    skin: str,
    visual_state: str,
    frame_index: int,
    facing_right: bool,
    is_flocked: bool,
) -> None:
    """Draw floating pastel musical notes hovering cleanly beside Marshmallow."""
    # Hover on upper-left outer margin when facing right (or upper-right when facing left),
    # safely avoiding storybook's top-right !/?/Zzz indicators.
    bob_y = math.sin(int(frame_index) * (math.pi * 0.5)) * 2.4
    is_sleeping = visual_state == "sleeping"
    # Storybook sleeping draws Zzz above the left side, so place notes on the open right side
    use_right_side = (not facing_right) or (is_sleeping and not is_flocked)
    cx = 116.0 if use_right_side else 10.0
    cy = (50.0 if is_sleeping else 22.0) + bob_y
    target_w = 34.0 if is_flocked else 34.0
    target_h = 33.0 if is_flocked else 28.5

    painter.save()
    painter.translate(cx, cy)

    # Subtle pastel halo behind the floating notes for dark/light wallpaper legibility
    glow = QRadialGradient(0.0, 0.0, max(target_w, target_h) * 0.62)
    glow.setColorAt(0.0, QColor(232, 246, 255, 86))
    glow.setColorAt(1.0, QColor(232, 246, 255, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(QPointF(0.0, 0.0), target_w * 0.58, target_h * 0.58)

    pixmap = _load_accessory_pixmap(skin, "music_notes")
    dest = QRectF(-target_w * 0.5, -target_h * 0.5, target_w, target_h)
    if pixmap is not None:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(dest, pixmap, QRectF(0.0, 0.0, float(pixmap.width()), float(pixmap.height())))
    else:
        painter.setPen(QPen(QColor("#5FA8D3"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(QColor("#7CC4EC"))
        painter.drawEllipse(QPointF(-6.0, 5.0), 3.6, 2.8)
        painter.drawEllipse(QPointF(4.0, 3.0), 3.6, 2.8)
        painter.drawLine(QPointF(-2.8, 4.5), QPointF(-2.8, -7.0))
        painter.drawLine(QPointF(7.2, 2.5), QPointF(7.2, -9.0))
        painter.drawLine(QPointF(-2.8, -7.0), QPointF(7.2, -9.0))
    painter.restore()


def _normalize_active_ids(active_ids: Sequence[str]) -> set[str]:
    result: set[str] = set()
    for raw in active_ids:
        key = str(raw).strip().lower()
        key = _LEGACY_ALIASES.get(key, key)
        if key in SUPPORTED_ACCESSORIES:
            result.add(key)
    return result


def draw_accessories(
    painter: QPainter,
    rect: QRectF,
    active_ids: Sequence[str],
    *,
    visual_state: str = "idle",
    facing_right: bool = True,
    skin: str = "storybook",
    frame_index: int = 0,
    layer: str = "all",
) -> None:
    """Render Option D accessories onto `painter` relative to the 128x128 sprite `rect`.

    ``layer`` selects which depth pass to render:
    - ``"behind"``: stardust halo & cloud cushion (draw before sprite & micro-transform)
    - ``"head"``: per-frame tracked crown & clover PNGs (draw after sprite inside micro-transform)
    - ``"companion"``: floating music notes in outer margin (draw after micro-transform)
    - ``"front"``: ``"head"`` + ``"companion"``
    - ``"all"``: full composite ``"behind"`` -> ``"head"`` -> ``"companion"``
    """
    if not active_ids or rect.width() <= 0 or rect.height() <= 0:
        return

    active_set = _normalize_active_ids(active_ids)
    if not active_set:
        return

    norm_skin = "flocked_3d" if str(skin).strip().lower() == "flocked_3d" else "storybook"
    is_flocked = norm_skin == "flocked_3d"
    norm_state = str(visual_state or "idle").strip().lower()
    norm_layer = str(layer or "all").strip().lower()

    draw_behind = norm_layer in ("all", "behind")
    draw_head = norm_layer in ("all", "front", "head")
    draw_companion = norm_layer in ("all", "front", "companion")

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(rect.left(), rect.top())
    painter.scale(rect.width() / 128.0, rect.height() / 128.0)

    if draw_behind:
        for acc_id in _BEHIND_ORDER:
            if acc_id not in active_set:
                continue
            if acc_id == "stardust_halo":
                _draw_stardust_halo(
                    painter,
                    visual_state=norm_state,
                    frame_index=frame_index,
                    is_flocked=is_flocked,
                )
            elif acc_id == "cloud_cushion":
                _draw_cloud_cushion(
                    painter,
                    skin=norm_skin,
                    visual_state=norm_state,
                    is_flocked=is_flocked,
                )

    if draw_head and any(acc_id in active_set for acc_id in _HEAD_ORDER):
        anchor = _resolve_anchor(norm_skin, norm_state)
        frame_offset = _resolve_frame_offset(norm_skin, norm_state, frame_index)
        painter.save()
        if not facing_right:
            painter.translate(128.0, 0.0)
            painter.scale(-1.0, 1.0)
        for acc_id in _HEAD_ORDER:
            if acc_id in active_set:
                _draw_head_png(
                    painter,
                    skin=norm_skin,
                    acc_id=acc_id,
                    anchor=anchor,
                    frame_offset=frame_offset,
                    is_flocked=is_flocked,
                )
        painter.restore()

    if draw_companion:
        for acc_id in _COMPANION_ORDER:
            if acc_id in active_set:
                _draw_music_notes(
                    painter,
                    skin=norm_skin,
                    visual_state=norm_state,
                    frame_index=frame_index,
                    facing_right=facing_right,
                    is_flocked=is_flocked,
                )

    painter.restore()


__all__ = [
    "BEHIND_ACCESSORIES",
    "COMPANION_ACCESSORIES",
    "HEAD_ACCESSORIES",
    "SUPPORTED_ACCESSORIES",
    "draw_accessories",
]
