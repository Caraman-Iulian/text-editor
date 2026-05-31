"""Live WYSIWYG preview widget with draggable text positioning."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QWidget

from .video import TextOverlay


def _qcolor(hex_color: str, opacity: float = 1.0) -> QColor:
    c = QColor(hex_color)
    c.setAlphaF(max(0.0, min(1.0, opacity)))
    return c


class PreviewWidget(QWidget):
    """Shows a still frame from the active video with the text overlay drawn on
    top exactly as it will be burned in. The text can be dragged to reposition.
    """

    positionChanged = Signal(float, float)  # normalized (x, y)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(360, 280)
        self._pixmap: QPixmap | None = None
        self._video_w = 0
        self._video_h = 0
        self.overlay: TextOverlay | None = None
        self._font_family: str = "DejaVu Sans"
        self._dragging = False
        self.setCursor(Qt.OpenHandCursor)
        self.setMouseTracking(True)

    # -- public API ----------------------------------------------------------
    def set_frame(self, pixmap: QPixmap | None, video_w: int, video_h: int) -> None:
        self._pixmap = pixmap
        self._video_w = video_w
        self._video_h = video_h
        self.update()

    def set_overlay(self, overlay: TextOverlay, font_family: str) -> None:
        self.overlay = overlay
        self._font_family = font_family or "DejaVu Sans"
        self.update()

    # -- geometry helpers ----------------------------------------------------
    def _frame_rect(self) -> QRectF:
        """Rectangle (within the widget) where the video frame is drawn,
        letterboxed to preserve aspect ratio."""
        w, h = self.width(), self.height()
        if self._video_w <= 0 or self._video_h <= 0:
            return QRectF(0, 0, w, h)
        video_ar = self._video_w / self._video_h
        widget_ar = w / h if h else 1.0
        if widget_ar > video_ar:
            draw_h = h
            draw_w = h * video_ar
        else:
            draw_w = w
            draw_h = w / video_ar
        x = (w - draw_w) / 2
        y = (h - draw_h) / 2
        return QRectF(x, y, draw_w, draw_h)

    # -- painting ------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing
        )
        rect = self._frame_rect()

        if self._pixmap and not self._pixmap.isNull():
            painter.drawPixmap(rect, self._pixmap, QRectF(self._pixmap.rect()))
        else:
            painter.fillRect(self.rect(), QColor("#14171f"))
            painter.setPen(QColor("#9aa3c7"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Add and select a video to preview")
            return

        if self.overlay and self.overlay.text.strip():
            self._draw_text(painter, rect)

    def _build_font(self, scale: float) -> QFont:
        assert self.overlay is not None
        px = max(4.0, self.overlay.font_size_px(self._video_h) * scale)
        font = QFont(self._font_family)
        font.setPixelSize(round(px))
        return font

    def _draw_text(self, painter: QPainter, rect: QRectF) -> None:
        assert self.overlay is not None
        scale = rect.height() / self._video_h if self._video_h else 1.0
        font = self._build_font(scale)
        metrics = QFontMetricsF(font)
        lines = self.overlay.text.split("\n")
        line_h = metrics.height()
        block_w = max((metrics.horizontalAdvance(ln) for ln in lines), default=0.0)
        block_h = line_h * len(lines)

        center = QPointF(
            rect.left() + rect.width() * self.overlay.pos_x,
            rect.top() + rect.height() * self.overlay.pos_y,
        )
        # Clamp so the block stays fully inside the frame.
        left = min(max(center.x() - block_w / 2, rect.left()), rect.right() - block_w)
        top = min(max(center.y() - block_h / 2, rect.top()), rect.bottom() - block_h)
        left = max(left, rect.left())
        top = max(top, rect.top())

        pad = self.overlay.box_padding * scale
        if self.overlay.box:
            box_rect = QRectF(left - pad, top - pad, block_w + 2 * pad, block_h + 2 * pad)
            painter.setPen(Qt.NoPen)
            painter.setBrush(_qcolor(self.overlay.box_color, self.overlay.box_opacity))
            painter.drawRoundedRect(box_rect, 6 * scale, 6 * scale)

        painter.setFont(font)
        outline_w = self.overlay.outline_width * scale if self.overlay.outline else 0.0
        baseline_y = top + metrics.ascent()
        for line in lines:
            path = QPainterPath()
            path.addText(QPointF(left, baseline_y), font, line)
            if outline_w > 0:
                pen = QPen(_qcolor(self.overlay.outline_color, 1.0))
                pen.setWidthF(outline_w * 2)
                pen.setJoinStyle(Qt.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.NoBrush)
                painter.drawPath(path)
            painter.setPen(Qt.NoPen)
            painter.setBrush(_qcolor(self.overlay.color, self.overlay.opacity))
            painter.drawPath(path)
            baseline_y += line_h

        self._text_block = QRectF(left, top, block_w, block_h)

    # -- dragging ------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.overlay and event.button() == Qt.LeftButton:
            self._dragging = True
            self.setCursor(Qt.ClosedHandCursor)
            self._apply_drag(event.position())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            self._apply_drag(event.position())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            self._dragging = False
            self.setCursor(Qt.OpenHandCursor)

    def _apply_drag(self, pos: QPointF) -> None:
        rect = self._frame_rect()
        if rect.width() <= 0 or rect.height() <= 0 or self.overlay is None:
            return
        nx = (pos.x() - rect.left()) / rect.width()
        ny = (pos.y() - rect.top()) / rect.height()
        nx = min(max(nx, 0.0), 1.0)
        ny = min(max(ny, 0.0), 1.0)
        self.overlay.pos_x = nx
        self.overlay.pos_y = ny
        self.positionChanged.emit(nx, ny)
        self.update()
