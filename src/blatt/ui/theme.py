"""Farbtokens und Stylesheet für das dunkle und das helle Theme von Blatt."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

ACCENT = "#E0823D"  # Kupfer – die Blatt-Akzentfarbe


@dataclass(frozen=True)
class Theme:
    name: str
    bg: str  # Fensterhintergrund
    surface: str  # Panels, Werkzeugleiste
    raised: str  # Hover, Eingabefelder
    border: str
    text: str
    muted: str
    accent: str
    accent_hover: str
    accent_text: str  # Text auf Akzentfläche
    canvas: str  # Hintergrund hinter den Seiten


DARK = Theme(
    name="dark",
    bg="#141518",
    surface="#1C1D21",
    raised="#272830",
    border="#2F3038",
    text="#ECE8E1",
    muted="#8F8B84",
    accent=ACCENT,
    accent_hover="#F0965A",
    accent_text="#1A1208",
    canvas="#0F1012",
)

LIGHT = Theme(
    name="light",
    bg="#F3EFE8",
    surface="#FBF9F5",
    raised="#ECE6DC",
    border="#DDD5C8",
    text="#1F1D1A",
    muted="#7A746A",
    accent="#C8682A",
    accent_hover="#B35A20",
    accent_text="#FFFFFF",
    canvas="#E4DED3",
)

THEMES = {DARK.name: DARK, LIGHT.name: LIGHT}


def get_theme(name: str) -> Theme:
    return THEMES.get(name, DARK)


def stylesheet(t: Theme) -> str:
    return f"""
* {{
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 10pt;
    color: {t.text};
}}
QMainWindow, QDialog {{ background: {t.bg}; }}
QToolTip {{
    background: {t.raised}; color: {t.text};
    border: 1px solid {t.border}; padding: 4px 6px;
}}

QMenuBar {{ background: {t.bg}; border: none; padding: 2px 6px; }}
QMenuBar::item {{ background: transparent; padding: 4px 10px; border-radius: 6px; }}
QMenuBar::item:selected {{ background: {t.raised}; }}
QMenu {{
    background: {t.surface}; border: 1px solid {t.border};
    border-radius: 8px; padding: 6px;
}}
QMenu::item {{ padding: 6px 28px 6px 12px; border-radius: 5px; }}
QMenu::item:selected {{ background: {t.accent}; color: {t.accent_text}; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 5px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 6px; }}

QToolBar#mainToolbar {{
    background: {t.surface}; border: none;
    border-bottom: 1px solid {t.border};
    padding: 4px 8px; spacing: 2px;
}}
QToolBar#mainToolbar QToolButton {{
    background: transparent; border: none; border-radius: 7px;
    padding: 6px; margin: 0 1px;
}}
QToolBar#mainToolbar QToolButton:hover {{ background: {t.raised}; }}
QToolBar#mainToolbar QToolButton:pressed,
QToolBar#mainToolbar QToolButton:checked {{ background: {t.accent}; }}

QTabWidget::pane {{ border: none; background: {t.canvas}; }}
QTabBar {{ background: {t.bg}; }}
QTabBar::tab {{
    background: transparent; color: {t.muted};
    padding: 7px 16px; margin: 4px 2px 0 2px;
    border-top-left-radius: 8px; border-top-right-radius: 8px;
}}
QTabBar::tab:selected {{
    background: {t.canvas}; color: {t.text};
    border-bottom: 2px solid {t.accent};
}}
QTabBar::tab:hover:!selected {{ background: {t.raised}; color: {t.text}; }}

QWidget#startPage {{ background: {t.canvas}; }}
QLabel#wordmark {{ font-size: 30pt; font-weight: 600; letter-spacing: 1px; }}
QLabel#tagline {{ color: {t.muted}; font-size: 11pt; }}
QLabel#version {{ color: {t.muted}; font-size: 9pt; }}

QPushButton {{
    background: {t.raised}; border: 1px solid {t.border};
    border-radius: 7px; padding: 6px 16px;
}}
QPushButton:hover {{ border-color: {t.accent}; }}
QPushButton:default {{
    background: {t.accent}; color: {t.accent_text}; border-color: {t.accent};
}}
QPushButton:default:hover {{ background: {t.accent_hover}; }}

QStatusBar {{
    background: {t.surface}; color: {t.muted};
    border-top: 1px solid {t.border};
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {t.raised}; border: 1px solid {t.border};
    border-radius: 6px; padding: 4px 8px;
    selection-background-color: {t.accent}; selection-color: {t.accent_text};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {t.accent};
}}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{
    background: {t.surface}; border: 1px solid {t.border};
    selection-background-color: {t.accent}; selection-color: {t.accent_text};
}}
QLineEdit#pageField {{ padding: 3px 4px; }}
QLabel#pageTotal {{ color: {t.muted}; padding-right: 6px; }}
QPushButton#primaryButton {{
    background: {t.accent}; color: {t.accent_text}; border: none;
    font-size: 11pt; font-weight: 600; padding: 9px 28px; border-radius: 9px;
}}
QPushButton#primaryButton:hover {{ background: {t.accent_hover}; }}
QLabel#sectionTitle {{ color: {t.muted}; font-weight: 600; }}
QListWidget#recentList {{
    background: transparent; border: none; outline: none;
}}
QListWidget#recentList::item {{ padding: 6px 10px; border-radius: 6px; color: {t.text}; }}
QListWidget#recentList::item:hover {{ background: {t.raised}; }}
QListWidget#recentList::item:selected {{ background: {t.raised}; color: {t.text}; }}

QSplitter::handle {{ background: {t.border}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QTabWidget#sidebar::pane {{ background: {t.surface}; border: none; }}
QTabWidget#sidebar QTabBar::tab {{ padding: 6px 8px; margin: 4px 1px 0 1px; }}
QTabWidget#sidebar QTabBar::tab:selected {{ background: {t.surface}; }}
QListView#thumbnails, QTreeWidget#outline {{
    background: {t.surface}; border: none; outline: none;
}}
QTreeWidget#outline::item {{ padding: 4px 2px; border-radius: 4px; }}
QTreeWidget#outline::item:hover {{ background: {t.raised}; }}
QTreeWidget#outline::item:selected {{ background: {t.accent}; color: {t.accent_text}; }}
QLabel#emptyHint, QLabel#hint {{ color: {t.muted}; padding: 6px; }}
QLabel#panelHint {{ color: {t.muted}; }}
QLabel#errorText {{ color: #E5484D; }}
QWidget#properties {{ background: {t.surface}; }}
QLabel#panelTitle {{ font-weight: 600; font-size: 11pt; }}
QLabel#propName {{ color: {t.muted}; }}
QWidget#searchBar {{ background: {t.surface}; border-bottom: 1px solid {t.border}; }}
QWidget#searchBar QToolButton {{ border: none; border-radius: 6px; padding: 4px; }}
QWidget#searchBar QToolButton:hover {{ background: {t.raised}; }}
QLabel#searchCount {{ color: {t.muted}; padding-left: 6px; }}
QDialog#commandPalette {{
    background: {t.surface}; border: 1px solid {t.accent}; border-radius: 10px;
}}
QLineEdit#paletteField {{ font-size: 12pt; padding: 8px 10px; }}
QListWidget#paletteList {{ background: transparent; border: none; outline: none; }}
QListWidget#paletteList::item {{ padding: 7px 10px; border-radius: 6px; }}
QListWidget#paletteList::item:selected {{ background: {t.accent}; color: {t.accent_text}; }}
QListWidget {{ background: {t.raised}; border: 1px solid {t.border}; border-radius: 6px; }}
QRadioButton::indicator:checked {{ background: {t.accent}; border-radius: 6px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {t.border}; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t.muted}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {t.border}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; background: {t.border}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
    background: {t.accent}; border: 2px solid {t.bg};
}}
QToolButton#toolMenuButton {{ padding-right: 12px; }}
QToolButton#toolMenuButton::menu-button {{ width: 12px; border: none; }}
"""


def apply_theme(app: QApplication, t: Theme) -> None:
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(t.bg))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(t.text))
    pal.setColor(QPalette.ColorRole.Base, QColor(t.surface))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(t.raised))
    pal.setColor(QPalette.ColorRole.Text, QColor(t.text))
    pal.setColor(QPalette.ColorRole.Button, QColor(t.raised))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(t.text))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(t.accent))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(t.accent_text))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(t.muted))
    pal.setColor(QPalette.ColorRole.Link, QColor(t.accent))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(t))
