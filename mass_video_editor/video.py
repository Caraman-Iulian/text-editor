"""FFmpeg-backed video probing and text-overlay rendering.

The public surface is:
  * ``ffmpeg_available`` / ``find_ffmpeg`` / ``find_ffprobe`` — locate binaries.
  * ``probe_video`` — read resolution, duration, codecs, etc.
  * ``extract_frame`` — grab a single still for the live preview.
  * ``TextOverlay`` — the user's text configuration (font, size, color, place).
  * ``build_drawtext_filter`` — turn a ``TextOverlay`` into an FFmpeg filter.
  * ``process_video`` — burn the overlay onto one video, preserving quality.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .fonts import FontFace, resolve_font_file

VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".flv", ".wmv", ".mpg",
    ".mpeg", ".ts", ".3gp",
}

# Source codec -> preferred libx encoder. Anything unlisted falls back to H.264,
# which is universally playable (incl. QuickTime on macOS).
_ENCODER_FOR_CODEC = {
    "h264": "libx264",
    "hevc": "libx265",
    "vp9": "libvpx-vp9",
    "vp8": "libvpx",
}


def _creation_flags() -> int:
    # Prevent a console window from flashing when frozen on Windows.
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def find_ffmpeg() -> str | None:
    return _find_binary("ffmpeg")


def find_ffprobe() -> str | None:
    return _find_binary("ffprobe")


def _find_binary(name: str) -> str | None:
    exe = name + (".exe" if os.name == "nt" else "")
    found = shutil.which(exe)
    if found:
        return found
    # Common install locations not always on PATH (esp. on macOS GUI launches).
    candidates = [
        Path("/opt/homebrew/bin") / exe,   # Apple-silicon Homebrew
        Path("/usr/local/bin") / exe,      # Intel Homebrew / manual installs
        Path("/usr/bin") / exe,
    ]
    # Also look next to a bundled binary (PyInstaller one-folder builds).
    if getattr(sys, "frozen", False):
        candidates.insert(0, Path(sys.executable).parent / exe)
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def ffmpeg_available() -> bool:
    return find_ffmpeg() is not None and find_ffprobe() is not None


@dataclass
class VideoInfo:
    path: str
    width: int
    height: int
    duration: float
    fps: float
    video_codec: str
    pixel_format: str
    has_audio: bool

    @property
    def name(self) -> str:
        return Path(self.path).name


def probe_video(path: str) -> VideoInfo:
    """Read basic stream info via ffprobe."""
    ffprobe = find_ffprobe()
    if not ffprobe:
        raise RuntimeError("ffprobe not found")
    cmd = [
        ffprobe, "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", path,
    ]
    out = subprocess.run(
        cmd, capture_output=True, text=True, creationflags=_creation_flags()
    )
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {out.stderr.strip()}")
    data = json.loads(out.stdout or "{}")
    streams = data.get("streams", [])
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    if video_stream is None:
        raise RuntimeError(f"No video stream found in {path}")

    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    duration = _parse_duration(data, video_stream)
    fps = _parse_fps(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate"))
    return VideoInfo(
        path=path,
        width=width,
        height=height,
        duration=duration,
        fps=fps,
        video_codec=str(video_stream.get("codec_name") or ""),
        pixel_format=str(video_stream.get("pix_fmt") or ""),
        has_audio=has_audio,
    )


def _parse_duration(data: dict, video_stream: dict) -> float:
    for source in (video_stream.get("duration"), data.get("format", {}).get("duration")):
        try:
            value = float(source)
            if value > 0:
                return value
        except (TypeError, ValueError):
            continue
    return 0.0


def _parse_fps(rate: str | None) -> float:
    if not rate:
        return 0.0
    try:
        if "/" in rate:
            num, den = rate.split("/")
            den_f = float(den)
            return float(num) / den_f if den_f else 0.0
        return float(rate)
    except (ValueError, ZeroDivisionError):
        return 0.0


def extract_frame(path: str, timestamp: float, dest: str) -> bool:
    """Write a single still frame (PNG) from ``path`` at ``timestamp`` seconds."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return False
    cmd = [
        ffmpeg, "-y", "-ss", f"{max(timestamp, 0):.3f}", "-i", path,
        "-frames:v", "1", "-q:v", "2", dest,
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, creationflags=_creation_flags()
    )
    return result.returncode == 0 and os.path.exists(dest)


# --- Text overlay model -------------------------------------------------------

# Nine quick-anchor presets expressed as normalized (cx, cy) centers.
ANCHOR_PRESETS: dict[str, tuple[float, float]] = {
    "Top left": (0.18, 0.10),
    "Top center": (0.50, 0.10),
    "Top right": (0.82, 0.10),
    "Middle left": (0.18, 0.50),
    "Center": (0.50, 0.50),
    "Middle right": (0.82, 0.50),
    "Bottom left": (0.18, 0.90),
    "Bottom center": (0.50, 0.90),
    "Bottom right": (0.82, 0.90),
}


@dataclass
class TextOverlay:
    text: str = "Sample text"
    font: FontFace | None = None
    # Size as a fraction of video height so it looks proportional on every clip.
    size_frac: float = 0.07
    color: str = "#FFFFFF"          # hex RRGGBB
    opacity: float = 1.0            # 0..1
    # Normalized center of the text box within the frame.
    pos_x: float = 0.50
    pos_y: float = 0.90
    outline: bool = True
    outline_color: str = "#000000"
    outline_width: int = 2
    box: bool = False
    box_color: str = "#000000"
    box_opacity: float = 0.5
    box_padding: int = 14

    def font_size_px(self, video_height: int) -> int:
        return max(8, round(self.size_frac * video_height))


def _quote(value: str) -> str:
    """Quote a value for use inside an FFmpeg filtergraph option.

    Wrapping in single quotes lets colons/spaces pass through untouched; a
    literal single quote is emitted as the standard ``'\\''`` sequence.
    """
    escaped = value.replace("\\", "\\\\").replace("'", "'\\''")
    return f"'{escaped}'"


def _hex_to_ffmpeg_color(hex_color: str, opacity: float) -> str:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    opacity = min(max(opacity, 0.0), 1.0)
    return f"0x{h.upper()}@{opacity:.3f}"


def build_drawtext_filter(overlay: TextOverlay, video_height: int, textfile_path: str) -> str:
    """Build the ``drawtext=...`` filter string for one video."""
    if overlay.font is None:
        raise ValueError("A font must be selected before rendering.")

    font_size = overlay.font_size_px(video_height)
    # FFmpeg can only load face 0 of a given font file and has no `fontindex`
    # option, so resolve to a standalone file for the exact selected face
    # (important for .ttc collections on macOS/Windows).
    font_file = resolve_font_file(overlay.font)
    options: list[str] = [
        f"fontfile={_quote(font_file)}",
        f"textfile={_quote(textfile_path)}",
        "expansion=none",          # treat text literally (no %{...} / strftime)
        f"fontsize={font_size}",
        f"fontcolor={_hex_to_ffmpeg_color(overlay.color, overlay.opacity)}",
    ]

    if overlay.outline and overlay.outline_width > 0:
        options.append(f"borderw={overlay.outline_width}")
        options.append(f"bordercolor={_hex_to_ffmpeg_color(overlay.outline_color, 1.0)}")

    if overlay.box:
        options.append("box=1")
        options.append(f"boxcolor={_hex_to_ffmpeg_color(overlay.box_color, overlay.box_opacity)}")
        options.append(f"boxborderw={overlay.box_padding}")

    # Center the text box at (pos_x, pos_y), clamped so it never leaves frame.
    x_expr = f"max(0\\,min(w-text_w\\,w*{overlay.pos_x:.4f}-text_w/2))"
    y_expr = f"max(0\\,min(h-text_h\\,h*{overlay.pos_y:.4f}-text_h/2))"
    options.append(f"x={x_expr}")
    options.append(f"y={y_expr}")

    return "drawtext=" + ":".join(options)


def choose_encoder(video_codec: str) -> str:
    return _ENCODER_FOR_CODEC.get(video_codec.lower(), "libx264")


@dataclass
class EncodeSettings:
    crf: int = 18           # visually lossless-ish for x264/x265
    preset: str = "medium"
    # When True, keep the source pixel format (best fidelity); otherwise force
    # yuv420p for maximum compatibility.
    preserve_pixel_format: bool = True


@dataclass
class ProcessResult:
    input_path: str
    output_path: str
    ok: bool
    error: str = ""


@dataclass
class _TempText:
    """Owns the temp file that holds the overlay text for drawtext."""

    text: str
    _path: str = field(default="", init=False)

    def __enter__(self) -> str:
        fd, path = tempfile.mkstemp(prefix="mvte_text_", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(self.text)
        self._path = path
        return path

    def __exit__(self, *exc) -> None:
        if self._path and os.path.exists(self._path):
            try:
                os.remove(self._path)
            except OSError:
                pass


def output_path_for(input_path: str, output_dir: str, suffix: str = "_text") -> str:
    src = Path(input_path)
    return str(Path(output_dir) / f"{src.stem}{suffix}{src.suffix}")


def process_video(
    info: VideoInfo,
    overlay: TextOverlay,
    output_path: str,
    settings: EncodeSettings | None = None,
    progress: Callable[[float], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    overlay_png: str | None = None,
) -> ProcessResult:
    """Burn ``overlay`` onto a single video and write it to ``output_path``.

    When ``overlay_png`` (a full-frame transparent image) is given, the text is
    composited with FFmpeg's built-in ``overlay`` filter — this needs no font
    support compiled into FFmpeg. Otherwise we fall back to the ``drawtext``
    filter (requires libfreetype).

    Audio is stream-copied (untouched). Video is re-encoded at a high-quality
    CRF using an encoder matched to the source codec.
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return ProcessResult(info.path, output_path, False, "ffmpeg not found")

    settings = settings or EncodeSettings()
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    with _TempText(overlay.text) as textfile_path:
        encoder = choose_encoder(info.video_codec)

        if overlay_png:
            # Lay the rendered text image over the video frame-for-frame.
            filtergraph = "[0:v][1:v]overlay=x=0:y=0:format=auto[v]"
            base = [
                ffmpeg, "-y", "-i", info.path, "-i", overlay_png,
                "-filter_complex", filtergraph, "-map", "[v]",
            ]
            audio_prefix = ["-map", "0:a?"]
        else:
            vf = build_drawtext_filter(overlay, info.height, textfile_path)
            base = [ffmpeg, "-y", "-i", info.path, "-vf", vf]
            audio_prefix = []

        cmd = list(base)
        if encoder in ("libx264", "libx265"):
            cmd += ["-c:v", encoder, "-preset", settings.preset, "-crf", str(settings.crf)]
        elif encoder == "libvpx-vp9":
            cmd += ["-c:v", encoder, "-crf", str(settings.crf), "-b:v", "0"]
        else:
            cmd += ["-c:v", encoder, "-crf", str(settings.crf)]

        pix_fmt = info.pixel_format if (settings.preserve_pixel_format and info.pixel_format) else "yuv420p"
        cmd += ["-pix_fmt", pix_fmt]

        if encoder == "libx265":
            # Tag so Apple players recognise the HEVC stream.
            cmd += ["-tag:v", "hvc1"]

        is_mp4ish = Path(output_path).suffix.lower() in (".mp4", ".mov", ".m4v")
        tail = (["-movflags", "+faststart"] if is_mp4ish else []) + [output_path]

        # Prefer copying audio untouched; if that combination is rejected (some
        # sources have audio that can't be muxed as-is), retry re-encoding to AAC
        # rather than failing the whole file.
        audio_variants = [audio_prefix + ["-c:a", "copy"]]
        if info.has_audio:
            audio_variants.append(audio_prefix + ["-c:a", "aac", "-b:a", "192k"])

        result = ProcessResult(info.path, output_path, False, "no audio variant ran")
        for audio_args in audio_variants:
            result = _run_ffmpeg(
                cmd + audio_args + tail, info, output_path, progress, should_cancel
            )
            if result.ok or (should_cancel and should_cancel()):
                break
        return result


_TIME_RE = re.compile(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)")


def _run_ffmpeg(cmd, info, output_path, progress, should_cancel) -> ProcessResult:
    proc = subprocess.Popen(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        text=True, bufsize=1, creationflags=_creation_flags(),
    )
    stderr_tail: list[str] = []
    assert proc.stderr is not None
    for line in proc.stderr:
        stderr_tail.append(line)
        if len(stderr_tail) > 40:
            stderr_tail.pop(0)
        if should_cancel and should_cancel():
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            _safe_remove(output_path)
            return ProcessResult(info.path, output_path, False, "Cancelled")
        if progress and info.duration > 0:
            match = _TIME_RE.search(line)
            if match:
                h, m, s = match.groups()
                seconds = int(h) * 3600 + int(m) * 60 + float(s)
                progress(min(seconds / info.duration, 1.0))
    proc.wait()
    if proc.returncode != 0:
        _safe_remove(output_path)
        return ProcessResult(info.path, output_path, False, "".join(stderr_tail).strip())
    if progress:
        progress(1.0)
    return ProcessResult(info.path, output_path, True)


def _safe_remove(path: str) -> None:
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass
