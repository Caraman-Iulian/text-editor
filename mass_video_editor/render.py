"""Shared text-overlay rendering.

A single drawing routine (``draw_overlay``) is used both by the live preview
widget and by the file exporter. The exporter renders the overlay onto a
full-resolution transparent image which FFmpeg then composites over the video
with its built-in ``overlay`` filter. This means we do **not** rely on FFmpeg
being built with text support (libfreetype/``drawtext``) — which some builds,
notably certain Homebrew FFmpeg bottles, omit entirely.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)

from .video import TextOverlay


def qcolor(hex_color: str, opacity: float = 1.0) -> QColor:
    c = QColor(hex_color)
    c.setAlphaF(max(0.0, min(1.0, opacity)))
    return c


def build_font(font_family: str, overlay: TextOverlay, video_h: int, scale: float) -> QFont:
    px = max(4.0, overlay.font_size_px(video_h) * scale)
    font = QFont(font_family)
    font.setPixelSize(round(px))
    return font


def draw_overlay(
    painter: QPainter,
    overlay: TextOverlay,
    rect: QRectF,
    font_family: str,
    video_h: int,
    scale: float,
) -> QRectF:
    """Draw ``overlay``'s text inside ``rect`` and return the text block rect.

    ``video_h`` is the *source* video height (used for proportional sizing);
    ``scale`` maps source pixels to the drawing surface (1.0 for a full-res
    export, < 1 for the shrunk preview).
    """
    if not overlay.text.strip():
        return QRectF(rect.left(), rect.top(), 0, 0)

    font = build_font(font_family, overlay, video_h, scale)
    metrics = QFontMetricsF(font)
    lines = overlay.text.split("\n")
    line_h = metrics.height()
    block_w = max((metrics.horizontalAdvance(ln) for ln in lines), default=0.0)
    block_h = line_h * len(lines)

    center = QPointF(
        rect.left() + rect.width() * overlay.pos_x,
        rect.top() + rect.height() * overlay.pos_y,
    )
    # Clamp so the block stays fully inside the frame.
    left = min(max(center.x() - block_w / 2, rect.left()), rect.right() - block_w)
    top = min(max(center.y() - block_h / 2, rect.top()), rect.bottom() - block_h)
    left = max(left, rect.left())
    top = max(top, rect.top())

    pad = overlay.box_padding * scale
    if overlay.box:
        box_rect = QRectF(left - pad, top - pad, block_w + 2 * pad, block_h + 2 * pad)
        painter.setPen(Qt.NoPen)
        painter.setBrush(qcolor(overlay.box_color, overlay.box_opacity))
        painter.drawRoundedRect(box_rect, 6 * scale, 6 * scale)

    painter.setFont(font)
    outline_w = overlay.outline_width * scale if overlay.outline else 0.0
    baseline_y = top + metrics.ascent()
    for line in lines:
        path = QPainterPath()
        path.addText(QPointF(left, baseline_y), font, line)
        if outline_w > 0:
            pen = QPen(qcolor(overlay.outline_color, 1.0))
            pen.setWidthF(outline_w * 2)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(path)
        painter.setPen(Qt.NoPen)
        painter.setBrush(qcolor(overlay.color, overlay.opacity))
        painter.drawPath(path)
        baseline_y += line_h

    return QRectF(left, top, block_w, block_h)


def render_overlay_image(
    overlay: TextOverlay, width: int, height: int, font_family: str
) -> QImage:
    """Render the overlay to a transparent RGBA image of the given size."""
    image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    draw_overlay(
        painter,
        overlay,
        QRectF(0, 0, width, height),
        font_family,
        video_h=height,
        scale=1.0,
    )
    painter.end()
    return image


def save_overlay_png(
    overlay: TextOverlay, width: int, height: int, font_family: str, dest: str
) -> bool:
    image = render_overlay_image(overlay, width, height, font_family)
    return image.save(dest, "PNG")
