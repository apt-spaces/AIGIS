"""Living Topography animated Welcome/Empty State canvas using pure QPainter + QTimer."""

import math
from typing import Optional

from qgis.PyQt.QtCore import QPointF, QRectF, QTimer, Qt
from qgis.PyQt.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from qgis.PyQt.QtWidgets import QApplication, QWidget

from .theme import is_dark


class WelcomeCanvas(QWidget):
    """Subtle Living Topography contour canvas rendered only on the Welcome/Empty State."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._mode: str = "subtle"  # "subtle" | "reduced" | "off"
        self._phase: float = 0.0
        self._anchor_widget: Optional[QWidget] = None
        self._timer = QTimer(self)
        self._timer.setInterval(33)  # <= 30 fps
        self._timer.timeout.connect(self._on_tick)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def set_reticle_anchor(self, widget: Optional[QWidget]) -> None:
        """Bind reticle center coordinates to *widget* geometry."""
        self._anchor_widget = widget
        self.update()

    def animation_mode(self) -> str:
        return self._mode

    def is_animating(self) -> bool:
        return self._timer.isActive()

    def set_animation_mode(self, mode: str) -> None:
        norm = (mode or "subtle").strip().lower()
        if norm not in ("subtle", "reduced", "off"):
            norm = "subtle"
        self._mode = norm
        if self._mode == "off":
            self._timer.stop()
        elif self._mode == "reduced":
            self._timer.setInterval(80)  # ~12 fps, gentler motion
            if self.isVisible() and not self._is_headless():
                self._timer.start()
        else:
            self._timer.setInterval(33)  # ~30 fps
            if self.isVisible() and not self._is_headless():
                self._timer.start()
        self.update()

    def pause(self) -> None:
        """Pause contour timer immediately when hidden, minimized, or in Chat mode."""
        if self._timer.isActive():
            self._timer.stop()

    def resume(self) -> None:
        """Resume contour timer when Welcome is visible and animation is enabled."""
        if self._mode != "off" and self.isVisible() and not self._is_headless():
            if not self._timer.isActive():
                self._timer.start()

    @staticmethod
    def _is_headless() -> bool:
        app = QApplication.instance()
        if app is None:
            return True
        try:
            return (app.platformName() or "").strip().lower() in ("offscreen", "minimal")
        except Exception:
            return False

    def _on_tick(self) -> None:
        win = self.window()
        if not self.isVisible() or (win is not None and win.isMinimized()):
            self.pause()
            return
        step = 0.012 if self._mode == "reduced" else 0.025
        self._phase = (self._phase + step) % (math.tau * 4.0)
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.resume()

    def hideEvent(self, event) -> None:
        self.pause()
        super().hideEvent(event)

    def paintEvent(self, _event) -> None:
        w = float(self.width())
        h = float(self.height())
        if w <= 2.0 or h <= 2.0:
            return

        dark = is_dark(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 1. Base directional Living Topography canvas gradient
        bg_grad = QLinearGradient(0.0, 0.0, w, h)
        if dark:
            bg_grad.setColorAt(0.0, QColor("#08111F"))
            bg_grad.setColorAt(0.55, QColor("#0B1729"))
            bg_grad.setColorAt(1.0, QColor("#091425"))
        else:
            bg_grad.setColorAt(0.0, QColor("#F0F5FA"))
            bg_grad.setColorAt(0.55, QColor("#EDF4FB"))
            bg_grad.setColorAt(1.0, QColor("#E6F0F9"))
        p.fillRect(QRectF(0.0, 0.0, w, h), bg_grad)

        # 2. Subtle emerald-cyan-blue top-left sweep & restrained warm ridge glow bottom-right
        sweep_shift = math.sin(self._phase * 0.25) * (0.04 * w) if self._mode != "off" else 0.0
        top_glow = QRadialGradient(QPointF(w * 0.16 + sweep_shift, h * 0.14), max(w, h) * 0.65)
        if dark:
            top_glow.setColorAt(0.0, QColor(56, 189, 248, 36))
            top_glow.setColorAt(0.45, QColor(46, 212, 167, 18))
            top_glow.setColorAt(1.0, QColor(8, 17, 31, 0))
        else:
            top_glow.setColorAt(0.0, QColor(3, 105, 161, 34))
            top_glow.setColorAt(0.45, QColor(4, 120, 87, 18))
            top_glow.setColorAt(1.0, QColor(240, 245, 250, 0))
        p.fillRect(QRectF(0.0, 0.0, w, h), top_glow)

        ridge_glow = QRadialGradient(QPointF(w * 0.88, h * 0.84), max(w, h) * 0.52)
        if dark:
            ridge_glow.setColorAt(0.0, QColor(251, 146, 60, 24))
            ridge_glow.setColorAt(0.5, QColor(29, 78, 216, 14))
            ridge_glow.setColorAt(1.0, QColor(8, 17, 31, 0))
        else:
            ridge_glow.setColorAt(0.0, QColor(194, 65, 12, 20))
            ridge_glow.setColorAt(0.5, QColor(29, 78, 216, 12))
            ridge_glow.setColorAt(1.0, QColor(240, 245, 250, 0))
        p.fillRect(QRectF(0.0, 0.0, w, h), ridge_glow)

        # 3. 16 organic topographic contour lines drifting <= 0.4 px/frame
        drift_amp = 0.0 if self._mode == "off" else (4.0 if self._mode == "reduced" else 9.0)
        for idx in range(16):
            frac = idx / 15.0
            base_y = h * (0.06 + frac * 0.90)
            phase_i = self._phase + idx * 0.42
            dy1 = math.sin(phase_i) * drift_amp
            dy2 = math.cos(phase_i * 0.85) * drift_amp
            path = QPainterPath()
            path.moveTo(-24.0, base_y + dy1 * 0.5)
            path.cubicTo(
                w * 0.28,
                base_y - 26.0 + dy1,
                w * 0.68,
                base_y + 24.0 + dy2,
                w + 24.0,
                base_y - 8.0 - dy1 * 0.4,
            )
            alpha = 32 if idx % 4 == 0 else 17
            line_col = QColor(142, 166, 194, alpha) if dark else QColor(74, 96, 122, alpha)
            pen = QPen(line_col)
            pen.setWidthF(1.25 if idx % 4 == 0 else 0.85)
            p.setPen(pen)
            p.drawPath(path)

        # 4. Subtle cartographic reticle & top-right hash ticks
        cx, cy = w * 0.5, h * 0.42
        anchor = self._anchor_widget
        if anchor is not None and anchor.isVisible() and anchor.width() > 0 and anchor.height() > 0:
            center_pt = anchor.mapTo(self, anchor.rect().center())
            cx = float(center_pt.x())
            cy = float(center_pt.y())
        reticle_r = max(44.0, min(60.0, min(w, h) * 0.17))
        halo = QRadialGradient(QPointF(cx, cy), reticle_r * 1.45)
        if dark:
            halo.setColorAt(0.0, QColor(46, 212, 167, 28))
            halo.setColorAt(0.6, QColor(56, 189, 248, 12))
            halo.setColorAt(1.0, QColor(8, 17, 31, 0))
        else:
            halo.setColorAt(0.0, QColor(255, 255, 255, 190))
            halo.setColorAt(0.65, QColor(226, 240, 250, 90))
            halo.setColorAt(1.0, QColor(240, 245, 250, 0))
        p.fillRect(QRectF(cx - reticle_r * 1.5, cy - reticle_r * 1.5, reticle_r * 3.0, reticle_r * 3.0), halo)

        ret_col = QColor(142, 166, 194, 42) if dark else QColor(74, 96, 122, 42)
        ret_pen = QPen(ret_col)
        ret_pen.setWidthF(1.0)
        p.setPen(ret_pen)
        p.drawEllipse(QPointF(cx, cy), reticle_r, reticle_r)
        tick = 7.0
        p.drawLine(QPointF(cx - reticle_r - tick, cy), QPointF(cx - reticle_r + 2.0, cy))
        p.drawLine(QPointF(cx + reticle_r - 2.0, cy), QPointF(cx + reticle_r + tick, cy))
        p.drawLine(QPointF(cx, cy - reticle_r - tick), QPointF(cx, cy - reticle_r + 2.0))
        p.drawLine(QPointF(cx, cy + reticle_r - 2.0), QPointF(cx, cy + reticle_r + tick))

        hash_col = QColor(56, 189, 248, 95) if dark else QColor(3, 105, 161, 95)
        hash_pen = QPen(hash_col)
        hash_pen.setWidthF(1.4)
        p.setPen(hash_pen)
        for k in range(3):
            hx = w - 28.0 + k * 6.0
            p.drawLine(QPointF(hx, 20.0), QPointF(hx - 4.0, 28.0))

        # 5. Subtle bottom feather fade into dock surface
        if h > 36.0:
            surf_col = QColor("#08111F") if dark else QColor("#F0F5FA")
            fade_top = h - 28.0
            feather = QLinearGradient(0.0, fade_top, 0.0, h)
            c0 = QColor(surf_col)
            c0.setAlpha(0)
            feather.setColorAt(0.0, c0)
            feather.setColorAt(1.0, surf_col)
            p.fillRect(QRectF(0.0, fade_top, w, 28.0), feather)

        p.end()
