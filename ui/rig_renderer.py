"""High-DPI PyQt6 2D Skeletal Puppet Renderer for King Cat."""
from __future__ import annotations

import math
import os
from typing import Dict, Optional, Tuple

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap

from core.rig import DEFAULT_RIG_SPEC, RIG_CANVAS_SIZE, RigPose
from ui.renderer import new_hidpi_buffer


REQUIRED_PARTS: Tuple[str, ...] = (
    "torso",
    "cape",
    "tail",
    "crown",
    "head_alert",
    "head_purr",
    "head_curious",
    "head_eat",
    "front_leg",
    "far_front_leg",
    "hind_leg",
    "far_hind_leg",
    "paw_swat",
)

_SPRITE_SLOT_DIM: Dict[str, Tuple[float, float]] = {
    "torso": (DEFAULT_RIG_SPEC["torso"].width, DEFAULT_RIG_SPEC["torso"].height),
    "cape": (DEFAULT_RIG_SPEC["cape"].width, DEFAULT_RIG_SPEC["cape"].height),
    "tail": (DEFAULT_RIG_SPEC["tail"].width, DEFAULT_RIG_SPEC["tail"].height),
    "crown": (DEFAULT_RIG_SPEC["crown"].width, DEFAULT_RIG_SPEC["crown"].height),
    "head_alert": (DEFAULT_RIG_SPEC["head"].width, DEFAULT_RIG_SPEC["head"].height),
    "head_purr": (DEFAULT_RIG_SPEC["head"].width, DEFAULT_RIG_SPEC["head"].height),
    "head_curious": (DEFAULT_RIG_SPEC["head"].width, DEFAULT_RIG_SPEC["head"].height),
    "head_eat": (DEFAULT_RIG_SPEC["head"].width, DEFAULT_RIG_SPEC["head"].height),
    "front_leg": (DEFAULT_RIG_SPEC["front_leg"].width, DEFAULT_RIG_SPEC["front_leg"].height),
    "far_front_leg": (DEFAULT_RIG_SPEC["far_front_leg"].width, DEFAULT_RIG_SPEC["far_front_leg"].height),
    "hind_leg": (DEFAULT_RIG_SPEC["hind_leg"].width, DEFAULT_RIG_SPEC["hind_leg"].height),
    "far_hind_leg": (DEFAULT_RIG_SPEC["far_hind_leg"].width, DEFAULT_RIG_SPEC["far_hind_leg"].height),
    "paw_swat": (DEFAULT_RIG_SPEC["paw_swat"].width, DEFAULT_RIG_SPEC["paw_swat"].height),
}


class SkeletalPartRepository:
    """Loads transparent gouache parts and pre-scales them cleanly for current display_size x DPR."""

    def __init__(self, parts_dir: str, display_size: int = 180, dpr: float = 1.0) -> None:
        self.parts_dir = parts_dir
        self._raw_images: Dict[str, QImage] = {}
        self._scaled_pixmaps: Dict[str, QPixmap] = {}
        self._display_size: int = display_size
        self._dpr: float = max(1.0, float(dpr or 1.0))
        self.is_available: bool = False
        self._load_raw_images()
        if self.is_available:
            self._rebuild_scaled_cache()

    def _load_raw_images(self) -> None:
        self._raw_images.clear()
        if not os.path.isdir(self.parts_dir):
            self.is_available = False
            return

        for name in REQUIRED_PARTS:
            for ext in (".webp", ".png"):
                p = os.path.join(self.parts_dir, f"{name}{ext}")
                if os.path.exists(p):
                    img = QImage(p)
                    if not img.isNull():
                        self._raw_images[name] = img
                        break
        self.is_available = all(name in self._raw_images for name in REQUIRED_PARTS)

    def set_metrics(self, display_size: int, dpr: float = 1.0) -> None:
        new_size = max(96, min(320, int(display_size)))
        new_dpr = round(max(1.0, min(3.0, float(dpr or 1.0))), 2)
        if new_size != self._display_size or abs(new_dpr - self._dpr) > 0.02:
            self._display_size = new_size
            self._dpr = new_dpr
            if self.is_available:
                self._rebuild_scaled_cache()

    def _rebuild_scaled_cache(self) -> None:
        self._scaled_pixmaps.clear()
        rig_scale = float(self._display_size) / RIG_CANVAS_SIZE
        oversample = 1.15 * self._dpr

        for name, raw_img in self._raw_images.items():
            sw, sh = _SPRITE_SLOT_DIM.get(name, (120.0, 120.0))
            target_w = min(raw_img.width(), max(16, int(math.ceil(sw * rig_scale * oversample))))
            target_h = min(raw_img.height(), max(16, int(math.ceil(sh * rig_scale * oversample))))
            if target_w < raw_img.width() or target_h < raw_img.height():
                scaled = raw_img.scaled(
                    target_w,
                    target_h,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            else:
                scaled = raw_img
            self._scaled_pixmaps[name] = QPixmap.fromImage(scaled)

    def get_part(self, name: str) -> Optional[QPixmap]:
        return self._scaled_pixmaps.get(name)


def draw_rig_pose(
    painter: QPainter,
    pose: RigPose,
    parts_repo: SkeletalPartRepository,
    *,
    origin_x: float,
    origin_y: float,
    display_size: int,
) -> None:
    """Draw a complete RigPose with smooth horizontal turnaround around rig center."""
    scale = float(display_size) / RIG_CANVAS_SIZE
    half = display_size * 0.5
    sx_turn = float(getattr(pose, "facing_scale_x", 1.0 if pose.facing_right else -1.0))

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    # Scale horizontally around rig center (origin_x + display_size/2) for silky 2.5D turns
    painter.translate(origin_x + half, origin_y)
    if abs(sx_turn - 1.0) > 0.001:
        painter.scale(sx_turn, 1.0)
    painter.translate(-half, 0.0)

    for slot in pose.draw_order:
        bone = pose.parts.get(slot)
        if bone is None:
            continue
        pm = parts_repo.get_part(bone.sprite_name)
        if pm is None or pm.isNull():
            continue

        bw = bone.width * scale
        bh = bone.height * scale
        px = bone.pivot_x * bw
        py = bone.pivot_y * bh

        painter.save()
        painter.translate(bone.x * scale, bone.y * scale)
        if abs(bone.angle_deg) > 0.01:
            painter.rotate(bone.angle_deg)
        if abs(bone.scale_x - 1.0) > 0.001 or abs(bone.scale_y - 1.0) > 0.001:
            painter.scale(bone.scale_x, bone.scale_y)
        painter.drawPixmap(QRectF(-px, -py, bw, bh), pm, QRectF(0.0, 0.0, pm.width(), pm.height()))
        # Subtle real-time eye-gaze glint on open-eyed heads (measured iris centers: L=(0.457,0.574), R=(0.803,0.562))
        if slot == "head" and bone.sprite_name in ("head_alert", "head_curious"):
            gx = float(getattr(pose, "gaze_x", 0.0))
            gy = float(getattr(pose, "gaze_y", 0.0))
            if abs(gx) + abs(gy) > 0.06:
                painter.setPen(Qt.PenStyle.NoPen)
                dx_g = gx * 2.5 * scale
                dy_g = gy * 1.9 * scale
                for ex_norm, ey_norm, r_scale in ((0.457, 0.574, 1.0), (0.803, 0.562, 0.90)):
                    ex = -px + ex_norm * bw + dx_g
                    ey = -py + ey_norm * bh + dy_g
                    # Soft dark pupil depth cue + tiny warm-white specular catchlight
                    painter.setBrush(QColor(24, 18, 14, 105))
                    pr = 2.3 * scale * r_scale
                    painter.drawEllipse(QRectF(ex - pr, ey - pr, pr * 2.0, pr * 2.0))
                    painter.setBrush(QColor(255, 250, 238, 205))
                    gr = 1.25 * scale * r_scale
                    painter.drawEllipse(QRectF(ex - gr * 1.4, ey - gr * 1.6, gr * 2.0, gr * 2.0))
        painter.restore()

    painter.restore()


def render_rig_snapshot(
    pose: RigPose,
    parts_repo: SkeletalPartRepository,
    *,
    origin_x: float,
    origin_y: float,
    display_size: int,
    widget_w: int,
    widget_h: int,
    dpr: float,
) -> QImage:
    """Render the current skeletal pose into a HiDPI QImage for seamless cross-dissolve into/out of sleep."""
    buf = new_hidpi_buffer(widget_w, widget_h, dpr)
    bp = QPainter(buf)
    draw_rig_pose(bp, pose, parts_repo, origin_x=origin_x, origin_y=origin_y, display_size=display_size)
    bp.end()
    return buf


def paint_skeletal_frame(
    painter: QPainter,
    pose: RigPose,
    parts_repo: SkeletalPartRepository,
    *,
    origin_x: float,
    origin_y: float,
    display_size: int,
    widget_w: int,
    widget_h: int,
    dpr: float,
    prev_snapshot: Optional[QImage],
    transition_progress: float,
) -> None:
    """Paint the skeletal rig directly, or smoothly cross-dissolve when waking from curled sleep."""
    from ui.renderer import blend_two_layers

    if prev_snapshot is not None:
        curr = render_rig_snapshot(
            pose, parts_repo, origin_x=origin_x, origin_y=origin_y,
            display_size=display_size, widget_w=widget_w, widget_h=widget_h, dpr=dpr,
        )
        t = max(0.0, min(1.0, transition_progress))
        painter.drawImage(0, 0, blend_two_layers(prev_snapshot, curr, t * t * (3.0 - 2.0 * t)))
        return

    draw_rig_pose(painter, pose, parts_repo, origin_x=origin_x, origin_y=origin_y, display_size=display_size)
