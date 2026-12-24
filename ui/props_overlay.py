from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import QPointF, QRect, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PyQt6.QtWidgets import QWidget


def _configure_clickthrough_overlay(widget: QWidget, width: int, height: int) -> None:
    flags = (
        Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.WindowStaysOnTopHint
        | Qt.WindowType.Tool
        | Qt.WindowType.WindowDoesNotAcceptFocus
        | Qt.WindowType.WindowTransparentForInput
    )
    widget.setWindowFlags(flags)
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    widget.setFixedSize(width, height)


class FishTreatOverlay(QWidget):
    """Click-through desktop overlay for dried fish treats, warm petting hearts, and sleepy z z."""

    BOX_W = 72
    BOX_H = 72

    def __init__(self) -> None:
        super().__init__()
        _configure_clickthrough_overlay(self, self.BOX_W, self.BOX_H)
        self._fish_pm: Optional[QPixmap] = None
        self._drop_age: float = 0.0
        self._eat_progress: float = 0.0
        self._heart_age: float = -1.0
        self._zzz_active: bool = False
        self._zzz_phase: float = 0.0

    def spawn_fish(self, fish_x: float, foot_y: float, pixmap: Optional[QPixmap]) -> None:
        self._fish_pm = pixmap
        self._drop_age = 0.0
        self._eat_progress = 0.0
        self._heart_age = -1.0
        self._zzz_active = False
        self.update_position(fish_x, foot_y)
        if not self.isVisible():
            self.show()
        self.update()

    def trigger_finish_heart(self, cat_cx: float, cat_head_y: float) -> None:
        self._eat_progress = 1.0
        self._zzz_active = False
        self._heart_age = 0.0
        self.move(int(round(cat_cx - self.BOX_W * 0.5)), int(round(cat_head_y - self.BOX_H * 0.5)))
        if not self.isVisible():
            self.show()
        self.update()

    def trigger_pet_heart(self, cat_cx: float, cat_head_y: float) -> None:
        if self._heart_age >= 0.0:
            return
        self._zzz_active = False
        self._heart_age = 0.0
        self.move(int(round(cat_cx - self.BOX_W * 0.5)), int(round(cat_head_y - self.BOX_H * 0.5)))
        if not self.isVisible():
            self.show()
        self.update()

    def update_position(self, fish_x: float, foot_y: float) -> None:
        ix = int(round(fish_x - self.BOX_W * 0.5))
        iy = int(round(foot_y - self.BOX_H + 10))
        if ix != self.x() or iy != self.y():
            self.move(ix, iy)

    def tick_sleep_zzz(self, dt: float, sleeping: bool, cat_cx: float, cat_head_y: float) -> None:
        if not sleeping:
            if self._zzz_active:
                self._zzz_active = False
                if self._heart_age < 0.0 and self.isVisible():
                    self.hide()
            return
        if self._heart_age >= 0.0:
            return
        self._zzz_active = True
        self._zzz_phase = (self._zzz_phase + dt * 0.55) % 1.0
        ix = int(round(cat_cx - self.BOX_W * 0.5 + 14.0))
        iy = int(round(cat_head_y - self.BOX_H * 0.65))
        if ix != self.x() or iy != self.y():
            self.move(ix, iy)
        if not self.isVisible():
            self.show()
        self.update()

    def tick(self, dt: float, has_fish: bool, eat_progress: float) -> None:
        if self._heart_age >= 0.0:
            self._heart_age += dt
            if self._heart_age >= 0.95:
                self._heart_age = -1.0
                if not has_fish and not self._zzz_active:
                    self.hide()
                    return
            self.update()
            return

        if not has_fish:
            if not self._zzz_active and self.isVisible():
                self.hide()
            return

        self._zzz_active = False
        self._drop_age = min(10.0, self._drop_age + dt)
        if abs(eat_progress - self._eat_progress) > 0.02 or self._drop_age < 0.35:
            self._eat_progress = eat_progress
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        if self._heart_age >= 0.0:
            t = min(1.0, self._heart_age / 0.95)
            alpha = int(round(230 * (1.0 - t * t)))
            cy = self.BOX_H * 0.64 - 24.0 * t
            cx = self.BOX_W * 0.5 + 4.5 * math.sin(t * 7.0)
            self._draw_warm_heart(p, cx, cy, size=10.5 * (0.85 + 0.25 * math.sin(t * 3.14)), alpha=alpha)
            p.end()
            return

        if self._zzz_active:
            for offset, glyph, pt_size in ((0.0, "z", 10), (0.45, "Z", 12)):
                u = (self._zzz_phase + offset) % 1.0
                alpha = int(round(165 * (math.sin(math.pi * u) ** 1.2)))
                if alpha <= 4:
                    continue
                x = self.BOX_W * 0.42 + 10.0 * u + 3.0 * math.sin(u * math.tau)
                y = self.BOX_H * 0.80 - 38.0 * u
                font = QFont("Segoe UI", pt_size)
                font.setBold(True)
                p.setFont(font)
                p.setPen(QColor(48, 36, 30, int(alpha * 0.55)))
                p.drawText(QPointF(x + 1.0, y + 1.0), glyph)
                p.setPen(QColor(255, 244, 224, alpha))
                p.drawText(QPointF(x, y), glyph)
            p.end()
            return

        if self._drop_age < 0.28:
            u = self._drop_age / 0.28
            bounce_y = -18.0 * (1.0 - u) * math.cos(u * math.pi * 1.5)
        else:
            bounce_y = 0.0
        scale = max(0.25, 1.0 - 0.65 * self._eat_progress)
        cx = self.BOX_W * 0.5
        floor_y = self.BOX_H - 12.0

        grad = QRadialGradient(QPointF(cx, floor_y + 2.0), 18.0 * scale)
        grad.setColorAt(0.0, QColor(0, 0, 0, int(85 * scale)))
        grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.save()
        p.translate(cx, floor_y + 2.0)
        p.scale(1.0, 0.30)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawEllipse(QPointF(0.0, 0.0), 18.0 * scale, 18.0 * scale)
        p.restore()

        p.save()
        p.translate(cx, floor_y - 10.0 + bounce_y)
        p.scale(scale, scale)
        if self._fish_pm is not None and not self._fish_pm.isNull():
            lw = self._fish_pm.width() / max(1.0, self._fish_pm.devicePixelRatio())
            lh = self._fish_pm.height() / max(1.0, self._fish_pm.devicePixelRatio())
            p.drawPixmap(int(round(-lw * 0.5)), int(round(-lh * 0.5)), self._fish_pm)
        else:
            p.setPen(QPen(QColor(115, 68, 36), 1.6))
            p.setBrush(QColor(238, 172, 86))
            p.drawEllipse(QPointF(-2.0, 0.0), 13.0, 6.5)
        p.restore()
        p.end()

    @staticmethod
    def _draw_warm_heart(p: QPainter, cx: float, cy: float, size: float, alpha: int) -> None:
        path = QPainterPath()
        path.moveTo(cx, cy + size * 0.55)
        path.cubicTo(cx - size * 1.1, cy - size * 0.15, cx - size * 0.55, cy - size * 0.95, cx, cy - size * 0.35)
        path.cubicTo(cx + size * 0.55, cy - size * 0.95, cx + size * 1.1, cy - size * 0.15, cx, cy + size * 0.55)
        p.setPen(QPen(QColor(165, 48, 58, alpha), 1.4))
        p.setBrush(QColor(238, 96, 108, alpha))
        p.drawPath(path)


class YarnBallOverlay(QWidget):
    """Click-through bouncy hand-painted-look yarn ball overlay with spinning thread strands."""

    BOX_SIZE = 52

    def __init__(self) -> None:
        super().__init__()
        _configure_clickthrough_overlay(self, self.BOX_SIZE, self.BOX_SIZE)
        self._spin_deg: float = 0.0
        self._altitude: float = 0.0

    def sync(self, active: bool, x: float, y: float, spin_deg: float, floor_y: float, radius: float = 15.0) -> None:
        if not active:
            if self.isVisible():
                self.hide()
            return
        self._spin_deg = float(spin_deg)
        self._altitude = max(0.0, (float(floor_y) - radius) - float(y))
        ix = int(round(x - self.BOX_SIZE * 0.5))
        iy = int(round(y - self.BOX_SIZE * 0.5))
        if ix != self.x() or iy != self.y():
            self.move(ix, iy)
        if not self.isVisible():
            self.show()
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = self.BOX_SIZE * 0.5
        r = 14.5

        sf = max(0.0, 1.0 - self._altitude / 140.0)
        if sf > 0.05:
            grad_s = QRadialGradient(QPointF(c, c + r + 1.0), r * 1.15)
            grad_s.setColorAt(0.0, QColor(0, 0, 0, int(80 * sf)))
            grad_s.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.save()
            p.translate(c, c + r + 1.0)
            p.scale(1.0, 0.30)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad_s)
            p.drawEllipse(QPointF(0.0, 0.0), r * 1.15, r * 1.15)
            p.restore()

        p.save()
        p.translate(c, c)
        p.rotate(self._spin_deg)

        ball_grad = QRadialGradient(QPointF(-4.0, -4.5), r * 1.3)
        ball_grad.setColorAt(0.0, QColor(232, 96, 102))
        ball_grad.setColorAt(0.65, QColor(178, 42, 56))
        ball_grad.setColorAt(1.0, QColor(112, 22, 34))
        p.setPen(QPen(QColor(84, 18, 28, 225), 1.4))
        p.setBrush(ball_grad)
        p.drawEllipse(QPointF(0.0, 0.0), r, r)

        clip = QPainterPath()
        clip.addEllipse(QPointF(0.0, 0.0), r - 0.6, r - 0.6)
        p.setClipPath(clip)
        p.setBrush(Qt.BrushStyle.NoBrush)

        for col, width, angle, offset in (
            (QColor(246, 136, 134, 195), 1.6, 18.0, -6.0),
            (QColor(126, 24, 38, 175), 1.5, 18.0, -1.5),
            (QColor(244, 196, 102, 200), 1.4, 18.0, 3.0),
            (QColor(242, 128, 128, 180), 1.5, -38.0, -5.0),
            (QColor(120, 22, 34, 175), 1.5, -38.0, 0.5),
            (QColor(244, 196, 102, 185), 1.3, -38.0, 5.5),
            (QColor(250, 168, 152, 165), 1.4, 72.0, -3.5),
            (QColor(116, 20, 32, 160), 1.4, 72.0, 2.5),
        ):
            p.save()
            p.rotate(angle)
            p.setPen(QPen(col, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(QRect(int(-r * 1.1), int(offset - r * 0.55), int(r * 2.2), int(r * 1.1)), 15 * 16, 150 * 16)
            p.restore()

        p.restore()
        p.end()
