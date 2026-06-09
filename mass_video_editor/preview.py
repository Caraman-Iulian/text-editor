"""Live WYSIWYG preview widget with draggable text positioning."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPixmap,
)
from PySide6.QtWidgets import QWidget

from .render import draw_overlay
from .video import TextOverlay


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
            scale = rect.height() / self._video_h if self._video_h else 1.0
            self._text_block = draw_overlay(
                painter, self.overlay, rect, self._font_family, self._video_h, scale
            )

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
