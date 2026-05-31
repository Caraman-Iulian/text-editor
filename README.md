# Mass Video Text Editor

A small, friendly desktop app that adds **the same text overlay to many videos at once** — keeping each video at near-original quality. Pick a batch of clips, type your text, choose the font, size, color, and where it sits on screen, hit **Process**, and the edited videos are saved to a folder you choose.

Built with **Python + PySide6** (the GUI) and **FFmpeg** (the video engine). Runs on macOS (incl. Apple Silicon / M1), Windows, and Linux.

![Preview of the app](docs/screenshot.png)

## What it does

- Add **multiple videos** and process them in one batch.
- One shared **text** is burned onto every video.
- Full control over the overlay:
  - **Font** (any font installed on your computer) and **style** (Regular / Bold / …)
  - **Size** (scales proportionally so it looks the same on every clip, regardless of resolution)
  - **Color** and **opacity**
  - **Position** — nine one-click anchors, or just **drag the text** in the live preview
  - Optional **outline** and **background box** for readability
- A **live preview** that shows exactly where the text will land — the preview uses the same font file that FFmpeg uses, so what you see is what you get.
- **Quality preserved:** audio is copied untouched, and the video is re-encoded at a high quality setting (default visually-lossless). Resolution and frame rate are kept; the encoder is matched to the source (H.264 → H.264, HEVC → HEVC).

> **A note on "exact same quality":** because visible text has to be drawn onto the picture, the video frames must be re-encoded — no tool can do that with *zero* change. This app uses very high-quality settings so the result is visually indistinguishable from the original. Use the **Best — visually lossless** quality option if you want the largest, highest-fidelity files.

## Requirements

- **Python 3.10+**
- **FFmpeg** (provides `ffmpeg` and `ffprobe` on your PATH)

### Install FFmpeg

- **macOS:** `brew install ffmpeg` (install [Homebrew](https://brew.sh) first if needed)
- **Windows:** download from [ffmpeg.org](https://ffmpeg.org/download.html) and add it to your PATH
- **Linux:** `sudo apt install ffmpeg`

## Run it

### macOS (your case — M1)

1. Install FFmpeg: open **Terminal** and run `brew install ffmpeg`.
2. Download/clone this project.
3. In Finder, **double-click `run.command`**.
   - The first launch sets up a private Python environment and installs the GUI library automatically (one-time, ~30s).
   - If macOS blocks it ("unidentified developer"), right-click `run.command` → **Open** → **Open**, or run `chmod +x run.command` in Terminal once.

### Linux

```bash
./run.sh
```

### Any platform (manual)

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m mass_video_editor
```

## How to use

1. **Add videos** — click *Add videos* and select one or more clips.
2. **Type your text** in the Text box (multiple lines are supported).
3. **Style it** — choose font, size, color; optionally turn on an outline or background box.
4. **Place it** — click an anchor (e.g. *Bottom center*) or **drag the text** in the preview.
5. **Choose output folder** — where the finished videos are saved.
6. **Process videos** — each clip is exported as `originalname_text.ext`.

## Optional: build a standalone macOS `.app`

If you'd rather have a clickable app with no Terminal step, you can bundle one **on your Mac** with [PyInstaller](https://pyinstaller.org):

```bash
source .venv/bin/activate
pip install pyinstaller
pyinstaller --windowed --name "Mass Video Text Editor" --collect-all PySide6 -m mass_video_editor
# Result: dist/Mass Video Text Editor.app
```

The bundled app still relies on FFmpeg being installed on the machine (e.g. via Homebrew).

## Project layout

```
mass_video_editor/
  app.py        # main window, controls, batch worker
  preview.py    # live WYSIWYG preview with draggable text
  video.py      # ffprobe/ffmpeg: probing, drawtext filter, quality-preserving encode
  fonts.py      # cross-platform font discovery (exact file paths)
  theme.py      # dark, eye-friendly Qt stylesheet
scripts/
  smoke_test.py # headless end-to-end check of the processing pipeline
run.command     # macOS launcher
run.sh          # Linux launcher
```

## Troubleshooting

- **"FFmpeg not found"** — install FFmpeg (see above) and reopen the app.
- **A font looks different in the output** — the app renders the preview with the exact font file it passes to FFmpeg, so this shouldn't happen; if it does, pick the font again from the dropdown.
- **Color emoji don't show** — burned-in color emoji aren't supported by the text renderer; regular text, symbols, and accented characters work fine.
