"""A calm, eye-friendly dark theme (Qt style sheet)."""

# Palette — soft slate blues, nothing pure-black or harsh-white.
BG = "#1b1f2e"
PANEL = "#232838"
CARD = "#2a3046"
CARD_HOVER = "#313853"
BORDER = "#39405e"
TEXT = "#e7eaf6"
MUTED = "#9aa3c7"
ACCENT = "#6c8cff"
ACCENT_HOVER = "#809bff"
ACCENT_PRESSED = "#5a78e6"
SUCCESS = "#46c08a"
DANGER = "#e2607a"
TRACK = "#1f2436"

STYLESHEET = f"""
* {{
    font-family: -apple-system, "SF Pro Text", "Segoe UI", "Inter", "DejaVu Sans", sans-serif;
    font-size: 13px;
    color: {TEXT};
    outline: none;
}}

QWidget#root {{
    background: {BG};
}}

QLabel#title {{
    font-size: 18px;
    font-weight: 600;
    color: {TEXT};
}}
QLabel#subtitle {{
    color: {MUTED};
    font-size: 12px;
}}
QLabel#sectionHeader {{
    color: {MUTED};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
    text-transform: uppercase;
}}
QLabel#fieldLabel {{
    color: {MUTED};
    font-size: 12px;
}}

QFrame#card {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}

QFrame#previewFrame {{
    background: #14171f;
    border: 1px solid {BORDER};
    border-radius: 14px;
}}

/* Buttons */
QPushButton {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 8px 14px;
    color: {TEXT};
}}
QPushButton:hover {{ background: {CARD_HOVER}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {MUTED}; background: {PANEL}; }}

QPushButton#primary {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
    color: white;
    font-weight: 600;
    padding: 11px 18px;
    font-size: 14px;
}}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#primary:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#primary:disabled {{ background: {CARD}; border-color: {BORDER}; color: {MUTED}; }}

QPushButton#danger {{ color: {DANGER}; }}
QPushButton#danger:hover {{ background: #3a2733; }}

/* Anchor grid buttons */
QPushButton#anchor {{
    min-width: 30px; max-width: 46px;
    min-height: 26px; max-height: 30px;
    padding: 0;
    border-radius: 7px;
    font-size: 11px;
    color: {MUTED};
}}
QPushButton#anchor:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
    color: white;
}}

/* Text inputs */
QPlainTextEdit, QLineEdit, QComboBox, QSpinBox {{
    background: {TRACK};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 7px 9px;
    selection-background-color: {ACCENT};
}}
QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border: 1px solid {ACCENT};
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {CARD};
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT};
    outline: none;
}}

/* Lists */
QListWidget {{
    background: {TRACK};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 4px;
}}
QListWidget::item {{
    padding: 8px 10px;
    border-radius: 7px;
    margin: 2px 1px;
}}
QListWidget::item:selected {{ background: {ACCENT}; color: white; }}
QListWidget::item:hover {{ background: {CARD_HOVER}; }}

/* Sliders */
QSlider::groove:horizontal {{
    height: 6px; border-radius: 3px; background: {TRACK};
}}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::handle:horizontal {{
    background: white; width: 16px; height: 16px;
    margin: -6px 0; border-radius: 8px;
}}

/* Progress */
QProgressBar {{
    background: {TRACK};
    border: 1px solid {BORDER};
    border-radius: 9px;
    height: 18px;
    text-align: center;
    color: {TEXT};
}}
QProgressBar::chunk {{
    background: {ACCENT};
    border-radius: 8px;
}}

/* Checkboxes */
QCheckBox {{ spacing: 8px; color: {TEXT}; }}
QCheckBox::indicator {{
    width: 18px; height: 18px;
    border-radius: 5px;
    border: 1px solid {BORDER};
    background: {TRACK};
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

/* Scrollbars */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {MUTED}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollArea {{ border: none; background: transparent; }}
"""
