"""Headless smoke test for the core processing pipeline (no GUI).

Runs font discovery, probes each sample video, renders the text overlay to an
image (the same way the app does), composites it with FFmpeg's ``overlay``
filter, and verifies the output exists, plays back, and preserves resolution +
audio. Uses an offscreen Qt app so it runs headless.
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from mass_video_editor import fonts, video
from mass_video_editor.render import save_overlay_png

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_videos"
OUT_DIR = Path(__file__).resolve().parent.parent / "test_output"


def _qt_family(face: fonts.FontFace) -> str:
    font_id = QFontDatabase.addApplicationFont(fonts.resolve_font_file(face))
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id != -1 else []
    return families[0] if families else face.family


def main() -> int:
    assert video.ffmpeg_available(), "ffmpeg/ffprobe not available"
    if QApplication.instance() is None:
        QApplication([])

    faces = fonts.discover_fonts()
    print(f"Discovered {len(faces)} font faces")
    default_face = fonts.pick_default_face(faces)
    assert default_face is not None, "no fonts found"
    print(f"Default font: {default_face.label} -> {default_face.path}")
    family = _qt_family(default_face)

    overlay = video.TextOverlay(
        text="Hello World 🌍\nLine two: prices 50% off",
        font=default_face,
        size_frac=0.08,
        color="#FFD400",
        pos_x=0.5,
        pos_y=0.85,
        outline=True,
        box=True,
        box_opacity=0.4,
    )

    failures = 0
    for src in sorted(SAMPLE_DIR.glob("*.mp4")):
        info = video.probe_video(str(src))
        out = video.output_path_for(str(src), str(OUT_DIR))
        print(f"\n-> {info.name}: {info.width}x{info.height} {info.duration:.1f}s "
              f"codec={info.video_codec} pix={info.pixel_format} audio={info.has_audio}")

        png = str(OUT_DIR / f"overlay_{info.width}x{info.height}.png")
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        assert save_overlay_png(overlay, info.width, info.height, family, png), \
            "failed to render overlay image"

        progress_vals = []
        result = video.process_video(
            info, overlay, out,
            progress=lambda f: progress_vals.append(f),
            overlay_png=png,
        )
        if not result.ok:
            print(f"   FAILED: {result.error}")
            failures += 1
            continue

        out_info = video.probe_video(out)
        same_dims = (out_info.width, out_info.height) == (info.width, info.height)
        audio_ok = out_info.has_audio == info.has_audio
        print(f"   OK -> {Path(out).name}: {out_info.width}x{out_info.height} "
              f"audio={out_info.has_audio} progress_ticks={len(progress_vals)} "
              f"last={progress_vals[-1] if progress_vals else 'n/a'}")
        if not same_dims:
            print(f"   MISMATCH dims: {out_info.width}x{out_info.height} != {info.width}x{info.height}")
            failures += 1
        if not audio_ok:
            print(f"   MISMATCH audio: out={out_info.has_audio} src={info.has_audio}")
            failures += 1

    print(f"\n{'ALL PASSED' if failures == 0 else f'{failures} FAILURE(S)'}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
