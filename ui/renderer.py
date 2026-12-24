from __future__ import annotations

from typing import Optional, Tuple

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap, QRadialGradient

from core.animation import AnimationManifest, FrameBlend
from ui.sprite_repo import SpriteRepository


def new_hidpi_buffer(width: int, height: int, dpr: float) -> QImage:
    safe_dpr = max(1.0, float(dpr or 1.0))
    buf = QImage(
        max(1, int(round(width * safe_dpr))),
        max(1, int(round(height * safe_dpr))),
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    buf.setDevicePixelRatio(safe_dpr)
    buf.fill(Qt.GlobalColor.transparent)
    return buf


def pixmap_draw_coords(
    state: str,
    pm: QPixmap,
    widget_w: int,
    widget_h: int,
    shadow_pad_bottom: int,
    foot_anchor_y: float,
    manifest: AnimationManifest,
) -> Tuple[int, int]:
    spec = manifest.get_clip(state)
    dpr = max(1.0, pm.devicePixelRatio())
    lw, lh = pm.width() / dpr, pm.height() / dpr
    dx = int(round((widget_w - lw) * 0.5))
    dy = (
        int(round((widget_h - shadow_pad_bottom - lh) * 0.5))
        if spec.align == "center"
        else int(round(foot_anchor_y - lh * spec.foot_y_ratio))
    )
    return dx, dy


def blend_two_layers(layer1: QImage, layer2: QImage, weight2: float) -> QImage:
    """Flicker-free premultiplied RGBA linear blend using two pre-scaled buffers."""
    w2 = max(0.0, min(1.0, float(weight2)))
    out = QImage(layer1.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.setDevicePixelRatio(layer1.devicePixelRatio())
    out.fill(Qt.GlobalColor.transparent)
    p1 = QPainter(out)
    p1.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    p1.setOpacity(1.0 - w2)
    p1.drawImage(0, 0, layer1)
    p1.end()

    tmp = QImage(layer2.size(), QImage.Format.Format_ARGB32_Premultiplied)
    tmp.setDevicePixelRatio(layer2.devicePixelRatio())
    tmp.fill(Qt.GlobalColor.transparent)
    p2 = QPainter(tmp)
    p2.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    p2.setOpacity(w2)
    p2.drawImage(0, 0, layer2)
    p2.end()

    p_add = QPainter(out)
    p_add.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    p_add.setOpacity(1.0)
    p_add.drawImage(0, 0, tmp)
    p_add.end()
    return out


def render_single_frame_layer(
    state: str,
    index: int,
    facing_right: bool,
    *,
    sprites: SpriteRepository,
    manifest: AnimationManifest,
    widget_w: int,
    widget_h: int,
    shadow_pad_bottom: int,
    foot_anchor_y: float,
    dpr: float,
) -> QImage:
    canvas = new_hidpi_buffer(widget_w, widget_h, dpr)
    pm = sprites.get_frame(state, index, facing_right=facing_right)
    dx, dy = pixmap_draw_coords(state, pm, widget_w, widget_h, shadow_pad_bottom, foot_anchor_y, manifest)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    p.drawPixmap(dx, dy, pm)
    p.end()
    return canvas


def render_state_layer(
    state: str,
    blend: FrameBlend,
    facing_right: bool,
    *,
    sprites: SpriteRepository,
    manifest: AnimationManifest,
    widget_w: int,
    widget_h: int,
    shadow_pad_bottom: int,
    foot_anchor_y: float,
    dpr: float,
) -> QImage:
    l1 = render_single_frame_layer(
        state, blend.primary_index, facing_right,
        sprites=sprites, manifest=manifest,
        widget_w=widget_w, widget_h=widget_h,
        shadow_pad_bottom=shadow_pad_bottom, foot_anchor_y=foot_anchor_y, dpr=dpr,
    )
    if blend.secondary_index is not None and blend.secondary_weight > 0.001:
        l2 = render_single_frame_layer(
            state, blend.secondary_index, facing_right,
            sprites=sprites, manifest=manifest,
            widget_w=widget_w, widget_h=widget_h,
            shadow_pad_bottom=shadow_pad_bottom, foot_anchor_y=foot_anchor_y, dpr=dpr,
        )
        return blend_two_layers(l1, l2, blend.secondary_weight)
    return l1


def draw_contact_shadow(
    painter: QPainter,
    *,
    state: str,
    altitude: float,
    display_size: int,
    widget_w: int,
    foot_anchor_y: float,
) -> None:
    sf = max(0.0, 1.0 - altitude / 260.0)
    if sf <= 0.04 or state == "drag":
        return
    cx = widget_w * 0.5
    base_rx = display_size * (0.42 if state == "sleep" else (0.36 if state in ("walk", "eat") else 0.27))
    rx = base_rx + display_size * (1.0 - sf) * 0.07
    ry = max(4.0, display_size * 0.048 * (0.85 + (1.0 - sf) * 0.35))
    grad = QRadialGradient(QPointF(cx, foot_anchor_y + 1.0), rx)
    grad.setColorAt(0.0, QColor(0, 0, 0, int(round(88 * sf))))
    grad.setColorAt(0.58, QColor(0, 0, 0, int(round(38 * sf))))
    grad.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.save()
    painter.translate(cx, foot_anchor_y + 1.0)
    painter.scale(1.0, ry / max(rx, 1.0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(grad)
    painter.drawEllipse(QPointF(0.0, 0.0), rx, rx)
    painter.restore()


def paint_sprite_frame(
    painter: QPainter,
    *,
    state: str,
    blend: FrameBlend,
    facing_right: bool,
    sprites: SpriteRepository,
    manifest: AnimationManifest,
    widget_w: int,
    widget_h: int,
    shadow_pad_bottom: int,
    foot_anchor_y: float,
    dpr: float,
    prev_snapshot: Optional[QImage],
    transition_progress: float,
) -> None:
    """Paint a frame-sequence state (curled-up sleep) with optional rig->sleep crossfade."""
    is_blending = (prev_snapshot is not None) or (
        blend.secondary_index is not None and blend.secondary_weight > 0.001
    )
    if not is_blending:
        pm = sprites.get_frame(state, blend.primary_index, facing_right=facing_right)
        dx, dy = pixmap_draw_coords(state, pm, widget_w, widget_h, shadow_pad_bottom, foot_anchor_y, manifest)
        painter.drawPixmap(dx, dy, pm)
        return

    curr = render_state_layer(
        state, blend, facing_right,
        sprites=sprites, manifest=manifest,
        widget_w=widget_w, widget_h=widget_h,
        shadow_pad_bottom=shadow_pad_bottom, foot_anchor_y=foot_anchor_y, dpr=dpr,
    )
    if prev_snapshot is not None and prev_snapshot.size() == curr.size():
        t = max(0.0, min(1.0, transition_progress))
        final_img = blend_two_layers(prev_snapshot, curr, t * t * (3.0 - 2.0 * t))
    else:
        final_img = curr
    painter.drawImage(0, 0, final_img)
