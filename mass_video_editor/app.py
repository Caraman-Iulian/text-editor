"""Main application window for Mass Video Text Editor."""

from __future__ import annotations

import copy
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QFontDatabase, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import __version__, fonts, theme
from .preview import PreviewWidget
from .render import save_overlay_png
from .video import (
    ANCHOR_PRESETS,
    VIDEO_EXTENSIONS,
    EncodeSettings,
    TextOverlay,
    VideoInfo,
    extract_frame,
    ffmpeg_available,
    output_path_for,
    probe_video,
    process_video,
)

QUALITY_PRESETS = {
    "Best — visually lossless (larger files)": 16,
    "High (recommended)": 18,
    "Balanced": 21,
    "Smaller files": 24,
}


class ProcessWorker(QThread):
    file_started = Signal(int)
    file_progress = Signal(int, float)
    file_done = Signal(int, bool, str)
    finished_all = Signal(int, int)

    def __init__(self, infos, overlay, out_dir, settings, overlay_pngs=None):
        super().__init__()
        self._infos: list[VideoInfo] = infos
        self._overlay: TextOverlay = overlay
        self._out_dir = out_dir
        self._settings = settings
        self._overlay_pngs: dict[tuple[int, int], str] = overlay_pngs or {}
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        success = 0
        for index, info in enumerate(self._infos):
            if self._cancel:
                break
            self.file_started.emit(index)
            out = output_path_for(info.path, self._out_dir)
            png = self._overlay_pngs.get((info.width, info.height))
            result = process_video(
                info, self._overlay, out, self._settings,
                progress=lambda f, i=index: self.file_progress.emit(i, f),
                should_cancel=lambda: self._cancel,
                overlay_png=png,
            )
            if result.ok:
                success += 1
            self.file_done.emit(index, result.ok, result.error or result.output_path)
        self.finished_all.emit(success, len(self._infos))


def _section_header(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("sectionHeader")
    return label


def _field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("fieldLabel")
    return label


class MainWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle(f"Mass Video Text Editor v{__version__}")
        self.resize(1180, 780)

        self.overlay = TextOverlay()
        self.infos: list[VideoInfo] = []
        self.output_dir: str = str(Path.home() / "Desktop")
        if not os.path.isdir(self.output_dir):
            self.output_dir = str(Path.home())
        self._frame_cache: dict[str, QPixmap] = {}
        self._font_id_cache: dict[str, str] = {}
        self._failures: dict[str, str] = {}
        self.worker: ProcessWorker | None = None

        self.all_faces = fonts.discover_fonts()
        self.faces_by_family = fonts.faces_by_family(self.all_faces)
        default_face = fonts.pick_default_face(self.all_faces)
        self.overlay.font = default_face

        self._build_ui()
        if default_face:
            self._select_font_in_ui(default_face)
        self._sync_preview()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(14)

        header = QVBoxLayout()
        header.setSpacing(2)
        title = QLabel("Mass Video Text Editor")
        title.setObjectName("title")
        subtitle = QLabel("Add the same text to many videos at once — same quality, batch export.")
        subtitle.setObjectName("subtitle")
        header.addWidget(title)
        header.addWidget(subtitle)
        root.addLayout(header)

        columns = QHBoxLayout()
        columns.setSpacing(14)
        columns.addWidget(self._build_left_panel(), 0)
        columns.addWidget(self._build_center_panel(), 1)
        columns.addWidget(self._build_right_panel(), 0)
        root.addLayout(columns, 1)

        root.addWidget(self._build_bottom_bar())

    def _build_left_panel(self) -> QWidget:
        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(300)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        layout.addWidget(_section_header("Videos"))
        self.video_list = QListWidget()
        self.video_list.currentRowChanged.connect(self._on_video_selected)
        layout.addWidget(self.video_list, 1)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("Add videos")
        add_btn.clicked.connect(self._add_videos)
        remove_btn = QPushButton("Remove")
        remove_btn.setObjectName("danger")
        remove_btn.clicked.connect(self._remove_selected)
        btn_row.addWidget(add_btn)
        btn_row.addWidget(remove_btn)
        layout.addLayout(btn_row)

        clear_btn = QPushButton("Clear all")
        clear_btn.clicked.connect(self._clear_videos)
        layout.addWidget(clear_btn)

        layout.addSpacing(6)
        layout.addWidget(_section_header("Output folder"))
        self.output_label = QLabel(self.output_dir)
        self.output_label.setObjectName("fieldLabel")
        self.output_label.setWordWrap(True)
        layout.addWidget(self.output_label)
        out_btn = QPushButton("Choose output folder")
        out_btn.clicked.connect(self._choose_output)
        layout.addWidget(out_btn)

        return card

    def _build_center_panel(self) -> QWidget:
        card = QFrame()
        card.setObjectName("previewFrame")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)

        self.preview = PreviewWidget()
        layout.addWidget(self.preview, 1)

        self.preview_hint = QLabel("Tip: drag the text in the preview to position it.")
        self.preview_hint.setObjectName("subtitle")
        self.preview_hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.preview_hint)
        return card

    def _build_right_panel(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(320)
        card = QFrame()
        card.setObjectName("card")
        scroll.setWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Text content
        layout.addWidget(_section_header("Text"))
        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlaceholderText("Type the text to add to every video…")
        self.text_edit.setFixedHeight(74)
        self.text_edit.setPlainText(self.overlay.text)
        self.text_edit.textChanged.connect(self._on_text_changed)
        layout.addWidget(self.text_edit)

        # Font
        layout.addWidget(_field_label("Font"))
        self.font_combo = QComboBox()
        self.font_combo.setEditable(True)
        self.font_combo.addItems(sorted(self.faces_by_family.keys(), key=str.lower))
        self.font_combo.currentTextChanged.connect(self._on_family_changed)
        layout.addWidget(self.font_combo)

        self.style_combo = QComboBox()
        self.style_combo.currentTextChanged.connect(self._on_style_changed)
        layout.addWidget(self.style_combo)

        # Size
        layout.addWidget(_field_label("Size"))
        self.size_slider = QSlider(Qt.Horizontal)
        self.size_slider.setRange(2, 25)  # percent of video height
        self.size_slider.setValue(round(self.overlay.size_frac * 100))
        self.size_slider.valueChanged.connect(self._on_size_changed)
        layout.addWidget(self.size_slider)

        # Text color + opacity
        color_row = QHBoxLayout()
        color_row.addWidget(_field_label("Text color"))
        self.text_color_btn = self._make_color_button(self.overlay.color, self._pick_text_color)
        color_row.addStretch(1)
        color_row.addWidget(self.text_color_btn)
        layout.addLayout(color_row)

        layout.addWidget(_field_label("Text opacity"))
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(10, 100)
        self.opacity_slider.setValue(round(self.overlay.opacity * 100))
        self.opacity_slider.valueChanged.connect(self._on_opacity_changed)
        layout.addWidget(self.opacity_slider)

        # Position
        layout.addWidget(_section_header("Position"))
        self.anchor_buttons: dict[str, QPushButton] = {}
        grid = QGridLayout()
        grid.setSpacing(6)
        positions = list(ANCHOR_PRESETS.keys())
        for idx, name in enumerate(positions):
            btn = QPushButton(name.split()[0][0] + name.split()[-1][0] if " " in name else name[:2])
            btn.setObjectName("anchor")
            btn.setCheckable(True)
            btn.setToolTip(name)
            btn.clicked.connect(lambda _checked, n=name: self._apply_anchor(n))
            self.anchor_buttons[name] = btn
            grid.addWidget(btn, idx // 3, idx % 3)
        layout.addLayout(grid)

        # Outline
        layout.addWidget(_section_header("Style"))
        self.outline_check = QCheckBox("Outline")
        self.outline_check.setChecked(self.overlay.outline)
        self.outline_check.toggled.connect(self._on_outline_toggled)
        outline_row = QHBoxLayout()
        outline_row.addWidget(self.outline_check)
        outline_row.addStretch(1)
        self.outline_color_btn = self._make_color_button(self.overlay.outline_color, self._pick_outline_color)
        outline_row.addWidget(self.outline_color_btn)
        layout.addLayout(outline_row)

        self.outline_width = QSpinBox()
        self.outline_width.setRange(1, 20)
        self.outline_width.setValue(self.overlay.outline_width)
        self.outline_width.setPrefix("Width  ")
        self.outline_width.valueChanged.connect(self._on_outline_width_changed)
        layout.addWidget(self.outline_width)

        # Background box
        self.box_check = QCheckBox("Background box")
        self.box_check.setChecked(self.overlay.box)
        self.box_check.toggled.connect(self._on_box_toggled)
        box_row = QHBoxLayout()
        box_row.addWidget(self.box_check)
        box_row.addStretch(1)
        self.box_color_btn = self._make_color_button(self.overlay.box_color, self._pick_box_color)
        box_row.addWidget(self.box_color_btn)
        layout.addLayout(box_row)

        layout.addWidget(_field_label("Box opacity"))
        self.box_opacity_slider = QSlider(Qt.Horizontal)
        self.box_opacity_slider.setRange(0, 100)
        self.box_opacity_slider.setValue(round(self.overlay.box_opacity * 100))
        self.box_opacity_slider.valueChanged.connect(self._on_box_opacity_changed)
        layout.addWidget(self.box_opacity_slider)

        # Quality
        layout.addWidget(_section_header("Export quality"))
        self.quality_combo = QComboBox()
        self.quality_combo.addItems(list(QUALITY_PRESETS.keys()))
        self.quality_combo.setCurrentIndex(1)
        layout.addWidget(self.quality_combo)

        layout.addStretch(1)
        return scroll

    def _build_bottom_bar(self) -> QWidget:
        card = QFrame()
        card.setObjectName("card")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(14)

        self.status_label = QLabel("Add videos to get started.")
        self.status_label.setObjectName("fieldLabel")
        layout.addWidget(self.status_label, 0)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        layout.addWidget(self.progress, 1)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_processing)
        layout.addWidget(self.cancel_btn)

        self.process_btn = QPushButton("Process videos")
        self.process_btn.setObjectName("primary")
        self.process_btn.clicked.connect(self._start_processing)
        layout.addWidget(self.process_btn)
        return card

    def _make_color_button(self, hex_color: str, slot) -> QPushButton:
        btn = QPushButton()
        btn.setFixedSize(46, 26)
        btn.clicked.connect(slot)
        self._set_swatch(btn, hex_color)
        return btn

    def _set_swatch(self, btn: QPushButton, hex_color: str) -> None:
        btn.setStyleSheet(
            f"background:{hex_color}; border:1px solid {theme.BORDER}; border-radius:7px;"
        )

    # -------------------------------------------------------------- actions
    def _add_videos(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in sorted(VIDEO_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select videos", str(Path.home()), f"Videos ({patterns});;All files (*)"
        )
        added = 0
        for path in files:
            if any(info.path == path for info in self.infos):
                continue
            try:
                info = probe_video(path)
            except Exception as exc:  # noqa: BLE001 - show the user a clear message
                QMessageBox.warning(self, "Could not read video", f"{Path(path).name}\n\n{exc}")
                continue
            self.infos.append(info)
            item = QListWidgetItem(f"{info.name}   ·   {info.width}×{info.height}")
            self.video_list.addItem(item)
            added += 1
        if added and self.video_list.currentRow() < 0:
            self.video_list.setCurrentRow(0)
        self._update_status()

    def _remove_selected(self) -> None:
        row = self.video_list.currentRow()
        if row < 0:
            return
        self.video_list.takeItem(row)
        del self.infos[row]
        self._update_status()
        if not self.infos:
            self.preview.set_frame(None, 0, 0)

    def _clear_videos(self) -> None:
        self.video_list.clear()
        self.infos.clear()
        self.preview.set_frame(None, 0, 0)
        self._update_status()

    def _choose_output(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose output folder", self.output_dir)
        if folder:
            self.output_dir = folder
            self.output_label.setText(folder)
            self._update_status()

    def _on_video_selected(self, row: int) -> None:
        if row < 0 or row >= len(self.infos):
            return
        info = self.infos[row]
        pixmap = self._frame_cache.get(info.path)
        if pixmap is None:
            pixmap = self._load_frame(info)
            if pixmap is not None:
                self._frame_cache[info.path] = pixmap
        self.preview.set_frame(pixmap, info.width, info.height)
        self._sync_preview()

    def _load_frame(self, info: VideoInfo) -> QPixmap | None:
        timestamp = min(1.0, info.duration / 2) if info.duration else 0.0
        fd, tmp = tempfile.mkstemp(prefix="mvte_frame_", suffix=".png")
        os.close(fd)
        try:
            if extract_frame(info.path, timestamp, tmp):
                pixmap = QPixmap(tmp)
                return pixmap if not pixmap.isNull() else None
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return None

    # ---------------------------------------------------------- font wiring
    def _select_font_in_ui(self, face: fonts.FontFace) -> None:
        idx = self.font_combo.findText(face.family)
        if idx >= 0:
            self.font_combo.setCurrentIndex(idx)
        self._populate_styles(face.family, prefer_style=face.style)

    def _populate_styles(self, family: str, prefer_style: str | None = None) -> None:
        self.style_combo.blockSignals(True)
        self.style_combo.clear()
        faces = self.faces_by_family.get(family, [])
        for face in faces:
            self.style_combo.addItem(face.style or "Regular")
        if prefer_style:
            i = self.style_combo.findText(prefer_style)
            if i >= 0:
                self.style_combo.setCurrentIndex(i)
        self.style_combo.blockSignals(False)
        self._update_overlay_font()

    def _current_face(self) -> fonts.FontFace | None:
        family = self.font_combo.currentText()
        faces = self.faces_by_family.get(family, [])
        if not faces:
            return None
        style = self.style_combo.currentText()
        for face in faces:
            if (face.style or "Regular") == style:
                return face
        return faces[0]

    def _update_overlay_font(self) -> None:
        face = self._current_face()
        if face is None:
            return
        self.overlay.font = face
        family = self._qt_family_for_face(face)
        self.preview.set_overlay(self.overlay, family)

    def _qt_family_for_face(self, face: fonts.FontFace) -> str:
        """Load the exact font face into Qt so the preview matches the output.

        We load the *resolved* single-face file (faces inside a .ttc are
        extracted to a standalone file) so the chosen style — Bold, etc. — maps
        to its own Qt family and renders identically in preview and export.
        """
        font_path = fonts.resolve_font_file(face)
        cached = self._font_id_cache.get(font_path)
        if cached:
            return cached
        font_id = QFontDatabase.addApplicationFont(font_path)
        families = QFontDatabase.applicationFontFamilies(font_id) if font_id != -1 else []
        family = families[0] if families else face.family
        self._font_id_cache[font_path] = family
        return family

    def _render_overlay_pngs(self, overlay: TextOverlay, family: str) -> dict:
        """Render the overlay to a PNG for each distinct (width, height)."""
        out_dir = Path(tempfile.gettempdir()) / "mvte_overlays"
        out_dir.mkdir(parents=True, exist_ok=True)
        pngs: dict[tuple[int, int], str] = {}
        for info in self.infos:
            key = (info.width, info.height)
            if key in pngs or info.width <= 0 or info.height <= 0:
                continue
            dest = str(out_dir / f"overlay_{info.width}x{info.height}.png")
            if save_overlay_png(overlay, info.width, info.height, family, dest):
                pngs[key] = dest
        self._overlay_pngs = pngs
        return pngs

    def _on_family_changed(self, family: str) -> None:
        if family in self.faces_by_family:
            self._populate_styles(family)

    def _on_style_changed(self, _style: str) -> None:
        self._update_overlay_font()

    # --------------------------------------------------------- control slots
    def _on_text_changed(self) -> None:
        self.overlay.text = self.text_edit.toPlainText()
        self.preview.update()

    def _on_size_changed(self, value: int) -> None:
        self.overlay.size_frac = value / 100.0
        self.preview.update()

    def _on_opacity_changed(self, value: int) -> None:
        self.overlay.opacity = value / 100.0
        self.preview.update()

    def _on_outline_toggled(self, checked: bool) -> None:
        self.overlay.outline = checked
        self.preview.update()

    def _on_outline_width_changed(self, value: int) -> None:
        self.overlay.outline_width = value
        self.preview.update()

    def _on_box_toggled(self, checked: bool) -> None:
        self.overlay.box = checked
        self.preview.update()

    def _on_box_opacity_changed(self, value: int) -> None:
        self.overlay.box_opacity = value / 100.0
        self.preview.update()

    def _apply_anchor(self, name: str) -> None:
        cx, cy = ANCHOR_PRESETS[name]
        self.overlay.pos_x = cx
        self.overlay.pos_y = cy
        self._update_anchor_checks(name)
        self.preview.update()

    def _update_anchor_checks(self, active: str | None) -> None:
        for name, btn in self.anchor_buttons.items():
            btn.setChecked(name == active)

    def _pick_text_color(self) -> None:
        self._pick_color(self.overlay.color, "color", self.text_color_btn)

    def _pick_outline_color(self) -> None:
        self._pick_color(self.overlay.outline_color, "outline_color", self.outline_color_btn)

    def _pick_box_color(self) -> None:
        self._pick_color(self.overlay.box_color, "box_color", self.box_color_btn)

    def _pick_color(self, current: str, attr: str, btn: QPushButton) -> None:
        from PySide6.QtWidgets import QColorDialog

        color = QColorDialog.getColor(QColor(current), self, "Pick a color")
        if color.isValid():
            hex_color = color.name().upper()
            setattr(self.overlay, attr, hex_color)
            self._set_swatch(btn, hex_color)
            self.preview.update()

    def _sync_preview(self) -> None:
        face = self.overlay.font
        family = self._qt_family_for_face(face) if face else "DejaVu Sans"
        self.preview.set_overlay(self.overlay, family)
        self.preview.positionChanged.connect(self._on_preview_drag)

    def _on_preview_drag(self, _nx: float, _ny: float) -> None:
        self._update_anchor_checks(None)

    # ------------------------------------------------------------ processing
    def _start_processing(self) -> None:
        if not self.infos:
            QMessageBox.information(self, "No videos", "Add at least one video first.")
            return
        if not self.overlay.text.strip():
            QMessageBox.information(self, "No text", "Type the text you want to add.")
            return
        if self.overlay.font is None:
            QMessageBox.warning(self, "No font", "No usable font was found on this system.")
            return
        if not os.path.isdir(self.output_dir):
            QMessageBox.warning(self, "Invalid output", "Choose a valid output folder.")
            return

        crf = QUALITY_PRESETS[self.quality_combo.currentText()]
        settings = EncodeSettings(crf=crf)
        overlay_copy = copy.deepcopy(self.overlay)

        # Render the text overlay once per distinct video resolution (on this,
        # the GUI thread) so FFmpeg only has to composite it — no font support
        # required in FFmpeg itself.
        family = self._qt_family_for_face(self.overlay.font)
        overlay_pngs = self._render_overlay_pngs(overlay_copy, family)

        self._set_processing(True)
        self.worker = ProcessWorker(
            list(self.infos), overlay_copy, self.output_dir, settings, overlay_pngs
        )
        self.worker.file_started.connect(self._on_file_started)
        self.worker.file_progress.connect(self._on_file_progress)
        self.worker.file_done.connect(self._on_file_done)
        self.worker.finished_all.connect(self._on_all_done)
        self._total = len(self.infos)
        self._current_index = 0
        self._failures = {}
        self.worker.start()

    def _set_processing(self, busy: bool) -> None:
        self.process_btn.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        if busy:
            self.progress.setRange(0, 100)
            self.progress.setValue(0)

    def _on_file_started(self, index: int) -> None:
        self._current_index = index
        info = self.infos[index]
        self.status_label.setText(f"Processing {index + 1}/{self._total}: {info.name}")

    def _on_file_progress(self, index: int, fraction: float) -> None:
        overall = (index + fraction) / self._total
        self.progress.setValue(round(overall * 100))

    def _on_file_done(self, index: int, ok: bool, message: str) -> None:
        item = self.video_list.item(index)
        if item:
            mark = "✓" if ok else "✕"
            info = self.infos[index]
            item.setText(f"{mark}  {info.name}   ·   {info.width}×{info.height}")
            item.setForeground(QColor(theme.SUCCESS if ok else theme.DANGER))
        if not ok:
            self._failures[self.infos[index].name] = message

    def _on_all_done(self, success: int, total: int) -> None:
        self._set_processing(False)
        self.progress.setValue(100 if success == total and total else self.progress.value())
        if self.worker and self.worker._cancel:
            self.status_label.setText(f"Cancelled. {success}/{total} saved.")
        elif self._failures:
            self.status_label.setText(
                f"Done with errors: {success}/{total} saved to your output folder."
            )
            log_path = self._write_error_log()
            first_name = next(iter(self._failures))
            first_err = (self._failures[first_name] or "Unknown error").strip()
            snippet = first_err[-700:]
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("Some videos failed")
            box.setText(
                f"{success} of {total} videos were saved to:\n{self.output_dir}\n\n"
                f"{len(self._failures)} failed. First error ({first_name}):"
            )
            box.setInformativeText(snippet)
            if log_path:
                box.setDetailedText(f"Full log saved to:\n{log_path}\n\n" + self._all_errors_text())
            box.exec()
        else:
            self.status_label.setText(
                f"Done! {success}/{total} videos saved to your output folder."
            )
            QMessageBox.information(
                self, "Finished",
                f"{success} of {total} videos were processed and saved to:\n{self.output_dir}",
            )
        self.worker = None

    def _all_errors_text(self) -> str:
        parts = []
        for name, err in self._failures.items():
            parts.append(f"=== {name} ===\n{(err or '').strip()}\n")
        return "\n".join(parts)

    def _write_error_log(self) -> str:
        try:
            log_path = str(Path(self.output_dir) / "mass-video-text-editor-errors.log")
            with open(log_path, "w", encoding="utf-8") as handle:
                handle.write(self._all_errors_text())
            return log_path
        except OSError:
            return ""

    def _cancel_processing(self) -> None:
        if self.worker:
            self.worker.cancel()
            self.status_label.setText("Cancelling…")

    def _update_status(self) -> None:
        count = len(self.infos)
        if count == 0:
            self.status_label.setText("Add videos to get started.")
        else:
            self.status_label.setText(
                f"{count} video{'s' if count != 1 else ''} ready · output → {self.output_dir}"
            )


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Mass Video Text Editor")
    app.setStyleSheet(theme.STYLESHEET)

    if not ffmpeg_available():
        QMessageBox.critical(
            None,
            "FFmpeg not found",
            "This app needs FFmpeg to process videos, but it could not be found.\n\n"
            "macOS:  brew install ffmpeg\n"
            "Windows:  download from https://ffmpeg.org and add it to PATH\n"
            "Linux:  sudo apt install ffmpeg\n\n"
            "Install FFmpeg, then reopen the app.",
        )
        return 1

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run())
