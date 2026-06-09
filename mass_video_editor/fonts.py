"""Cross-platform font discovery.

Scans the OS font directories and reads each font file's family/style names
straight from its `name` table using fontTools. This gives us, for every
selectable font, the *exact file path* (and collection index) that we hand to
both Qt (for the WYSIWYG preview) and FFmpeg's drawtext filter (for the final
render). Using the same file in both places guarantees the preview matches the
output.
"""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from fontTools.ttLib import TTFont, TTLibError
from fontTools.ttLib.ttCollection import TTCollection

# Name-table identifiers (see the OpenType spec).
_NAME_FAMILY = 1
_NAME_SUBFAMILY = 2
_NAME_TYPO_FAMILY = 16
_NAME_TYPO_SUBFAMILY = 17

_FONT_EXTENSIONS = {".ttf", ".otf", ".ttc"}


@dataclass(frozen=True)
class FontFace:
    """A single selectable font face."""

    family: str
    style: str
    path: str
    index: int  # face index within a .ttc collection (0 for plain ttf/otf)

    @property
    def label(self) -> str:
        if self.style and self.style.lower() != "regular":
            return f"{self.family} {self.style}"
        return self.family


def _font_dirs() -> list[Path]:
    """Return the standard font directories for the current platform."""
    home = Path.home()
    if sys.platform == "darwin":
        candidates = [
            home / "Library" / "Fonts",
            Path("/Library/Fonts"),
            Path("/System/Library/Fonts"),
            Path("/System/Library/Fonts/Supplemental"),
            Path("/Network/Library/Fonts"),
        ]
    elif os.name == "nt":  # Windows
        win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        local = os.environ.get("LOCALAPPDATA")
        candidates = [win_fonts]
        if local:
            candidates.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    else:  # Linux / other unix
        candidates = [
            home / ".fonts",
            home / ".local" / "share" / "fonts",
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
        ]
    return [c for c in candidates if c.exists()]


def _decode_name(record) -> str:
    try:
        return record.toUnicode().strip()
    except Exception:
        return ""


def _names_from_font(font: TTFont) -> tuple[str, str]:
    """Extract (family, style) from a font's name table, preferring the
    typographic family/subfamily (IDs 16/17) and falling back to 1/2."""
    if "name" not in font:
        return "", ""
    name = font["name"]
    family = name.getDebugName(_NAME_TYPO_FAMILY) or name.getDebugName(_NAME_FAMILY)
    style = name.getDebugName(_NAME_TYPO_SUBFAMILY) or name.getDebugName(_NAME_SUBFAMILY)
    return (family or "").strip(), (style or "").strip()


def _faces_from_file(path: Path) -> list[FontFace]:
    faces: list[FontFace] = []
    suffix = path.suffix.lower()
    try:
        if suffix == ".ttc":
            collection = TTCollection(str(path), fontNumber=0, lazy=True)
            for index, font in enumerate(collection.fonts):
                family, style = _names_from_font(font)
                if family:
                    faces.append(FontFace(family, style, str(path), index))
        else:
            font = TTFont(str(path), fontNumber=0, lazy=True)
            family, style = _names_from_font(font)
            if family:
                faces.append(FontFace(family, style, str(path), 0))
    except (TTLibError, OSError, Exception):
        # Skip unreadable / malformed font files rather than failing the scan.
        return []
    return faces


def discover_fonts() -> list[FontFace]:
    """Scan the system for usable fonts.

    Returns a de-duplicated, alphabetically sorted list of font faces. If the
    scan turns up nothing (unusual), the caller should fall back to a bundled
    or built-in font.
    """
    seen: set[tuple[str, str]] = set()
    faces: list[FontFace] = []
    for directory in _font_dirs():
        for root, _dirs, files in os.walk(directory):
            for fname in files:
                if Path(fname).suffix.lower() not in _FONT_EXTENSIONS:
                    continue
                for face in _faces_from_file(Path(root) / fname):
                    key = (face.family.lower(), face.style.lower())
                    if key in seen:
                        continue
                    seen.add(key)
                    faces.append(face)
    faces.sort(key=lambda f: (f.family.lower(), f.style.lower()))
    return faces


def faces_by_family(faces: list[FontFace]) -> dict[str, list[FontFace]]:
    """Group faces by family name, preserving sort order."""
    grouped: dict[str, list[FontFace]] = {}
    for face in faces:
        grouped.setdefault(face.family, []).append(face)
    return grouped


def pick_default_face(faces: list[FontFace]) -> FontFace | None:
    """Choose a sensible default font, preferring common sans-serif families."""
    if not faces:
        return None
    preferred = [
        "helvetica neue",
        "helvetica",
        "arial",
        "sf pro text",
        "segoe ui",
        "dejavu sans",
        "liberation sans",
        "roboto",
        "noto sans",
    ]
    by_family_lower = {f.family.lower(): f for f in faces}
    for name in preferred:
        if name in by_family_lower:
            return by_family_lower[name]
    return faces[0]


# --- Resolving a face to a file FFmpeg can load -------------------------------

# FFmpeg's drawtext filter has no way to select a face *inside* a TrueType
# collection (.ttc) — there is no `fontindex` option. Many system fonts on
# macOS/Windows are .ttc files where the wanted style lives at index > 0, so we
# extract that single face into a standalone font file and hand FFmpeg that.
_face_file_cache: dict[tuple[str, int, int], str] = {}


def _cache_dir() -> Path:
    d = Path(tempfile.gettempdir()) / "mvte_fonts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve_font_file(face: FontFace) -> str:
    """Return a path to a font file FFmpeg can load for ``face``.

    For a plain single-face ``.ttf``/``.otf`` this is just the original path.
    For a face inside a ``.ttc`` collection (or any index > 0) we materialise
    that single face to a standalone file and return that, because FFmpeg can
    only load face 0 of whatever file it is given. Results are cached.
    """
    suffix = Path(face.path).suffix.lower()
    if face.index == 0 and suffix != ".ttc":
        return face.path

    try:
        mtime = int(os.path.getmtime(face.path))
    except OSError:
        mtime = 0
    key = (face.path, face.index, mtime)
    cached = _face_file_cache.get(key)
    if cached and os.path.exists(cached):
        return cached

    try:
        font = TTFont(face.path, fontNumber=face.index, lazy=False)
        is_cff = "CFF " in font or "CFF2" in font
        out_suffix = ".otf" if is_cff else ".ttf"
        digest = hashlib.sha1(
            f"{face.path}|{face.index}|{mtime}".encode("utf-8")
        ).hexdigest()[:16]
        out_path = str(_cache_dir() / f"{digest}{out_suffix}")
        font.save(out_path)
        font.close()
        _face_file_cache[key] = out_path
        return out_path
    except Exception:
        # Fall back to the raw file; FFmpeg will load face 0. The chosen style
        # may differ, but rendering still succeeds rather than failing outright.
        return face.path
