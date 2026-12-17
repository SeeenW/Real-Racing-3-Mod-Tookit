"""Themes for the window: a JSON file in, a stylesheet out.

A theme is a small JSON document holding the handful of values that decide how
the interface looks - the accent colour, the backdrop, how opaque a panel is,
how round a corner is, how deep a shadow falls.  Nothing in the stylesheet below
names a colour directly; every one is filled in from a theme at run time, which
is what lets a theme be a file the user can edit rather than a second
stylesheet somebody has to maintain.

**What a stylesheet can and cannot do.**  Qt's stylesheets are a subset of CSS:
they have ``border-radius``, ``rgba()``, gradients and pseudo-states, but they
have no ``box-shadow`` and no ``backdrop-filter``.  The two things a frosted
look needs most are therefore done outside the stylesheet:

* the blur is the window manager's, asked for by :func:`enable_acrylic`, so it
  is the real desktop showing through the window rather than a painted
  imitation of it;
* the shadows are ``QGraphicsDropShadowEffect``, attached by :func:`add_shadow`.

A theme that asks for glass gets both.  On a machine where the blur is
unavailable the window falls back to the backdrop gradient and looks like a
flat themed window rather than a broken one.

**Switching themes is cheap.**  Unlike a browser, Qt re-resolves a stylesheet
when it is set, so a theme change is one ``setStyleSheet`` call and no reload.
"""

from __future__ import annotations

import json
import os
import tempfile

from PySide6.QtCore import QObject

#: Every value a theme may set, and what it falls back to.
DEFAULTS = {
    # --- colour -------------------------------------------------------
    "accent": "#5aa9ff",
    "accent2": "#a78bfa",
    "text": "#1d2b3a",
    "muted": "#5b6b7c",
    "ok": "#1f9d6b",
    "warn": "#b7791f",
    "bad": "#d6455b",
    # --- backdrop -----------------------------------------------------
    # Either a comma separated list of gradient stops, or a path to a picture.
    "backdrop": "#d6ecff,#e4e0ff,#ffe0ec",
    # --- surfaces -----------------------------------------------------
    "glass": "0.46",          # opacity of a panel
    "glass2": "0.68",         # opacity of an input
    "stroke": "0.62",         # opacity of a panel's light edge
    # --- shape --------------------------------------------------------
    "radius": "12px",
    "radius2": "8px",
    # --- depth --------------------------------------------------------
    "shadow": "0.20",         # strength of a resting shadow
    "glow": "0.50",           # strength of the accent glow
    # --- type ---------------------------------------------------------
    "font": "Segoe UI Light",
    "size": "13px",
    "dark": False,
}

#: Keys the customiser offers as a colour picker.
COLOUR_KEYS = ("accent", "accent2", "text", "muted", "ok", "warn", "bad")

#: Keys the customiser offers as a slider.
NUMBER_KEYS = ("glass", "glass2", "stroke", "shadow", "glow")


def _here() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def builtin_dir() -> str:
    """Where the themes that ship with the program live."""
    return os.path.join(os.path.dirname(_here()), "data", "themes")


def user_dir() -> str:
    """Where themes the user makes are kept."""
    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(appdata, "RR3ModManager", "themes")
    try:
        os.makedirs(folder, exist_ok=True)
        return folder
    except OSError:
        return builtin_dir()


# ------------------------------------------------------------------ colours
def _rgb(value: str, fallback=(90, 169, 255)):
    text = str(value).strip().lstrip("#")
    try:
        if len(text) == 3:
            return tuple(int(ch * 2, 16) for ch in text)
        if len(text) == 6:
            return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        pass
    return fallback


def rgba(value: str, alpha) -> str:
    """``("#5aa9ff", 0.2)`` -> ``rgba(90,169,255,0.200)``."""
    r, g, b = _rgb(value)
    try:
        a = float(alpha)
    except (TypeError, ValueError):
        a = 1.0
    a = min(1.0, max(0.0, a))
    return f"rgba({r},{g},{b},{a:.3f})"


def _float(value, fallback: float) -> float:
    try:
        return float(str(value).strip().rstrip("%"))
    except (TypeError, ValueError):
        return fallback


def _mix(first, second, amount: float):
    """Blend two RGB triples; ``amount`` 0 is ``first``, 1 is ``second``."""
    return tuple(int(round(a + (b - a) * amount)) for a, b in zip(first, second))


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in rgb)


def _stops(theme: dict) -> list:
    spec = str(theme["backdrop"]).strip()
    out = [s.strip() for s in spec.split(",") if s.strip()]
    return out or ["#d6ecff", "#e4e0ff", "#ffe0ec"]


def _middle_stop(theme: dict) -> str:
    stops = _stops(theme)
    return stops[len(stops) // 2]


def _px(value, fallback: float) -> float:
    try:
        return float(str(value).strip().rstrip("px").strip())
    except (TypeError, ValueError):
        return fallback


def _clean(value, fallback: str) -> str:
    """A stylesheet-safe scalar: no braces, no semicolons."""
    text = str(value).strip()
    if not text or any(ch in text for ch in "{};"):
        return fallback
    return text


# ------------------------------------------------------------------- themes
def normalise(raw: dict) -> dict:
    """A complete theme from whatever the file held."""
    out = dict(DEFAULTS)
    for key, fallback in DEFAULTS.items():
        if key in raw:
            if key == "dark":
                out[key] = bool(raw[key])
            else:
                out[key] = _clean(raw[key], fallback)
    out["name"] = str(raw.get("name") or "Untitled")
    out["id"] = theme_id(raw.get("id") or out["name"])
    return out


def theme_id(name: str) -> str:
    """A file-name-safe id."""
    out = []
    for ch in str(name).lower():
        out.append(ch if (ch.isalnum() or ch in "-_") else "-")
    return "".join(out).strip("-") or "theme"


def load_file(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise ValueError(f"{os.path.basename(path)} is not a theme object")
    theme = normalise(raw)
    # The file name wins, so two files cannot claim the same id.
    theme["id"] = theme_id(os.path.splitext(os.path.basename(path))[0])
    theme["path"] = path
    theme["builtin"] = os.path.dirname(os.path.abspath(path)) == builtin_dir()
    return theme


def _read_dir(folder: str) -> list:
    out = []
    if not os.path.isdir(folder):
        return out
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith(".json"):
            continue
        try:
            out.append(load_file(os.path.join(folder, name)))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"[theme] skipped {name}: {exc}")
    return out


def all_themes() -> list:
    """Built-ins plus the user's, the user's winning on a clash of id."""
    merged = {t["id"]: t for t in _read_dir(builtin_dir())}
    for theme in _read_dir(user_dir()):
        merged[theme["id"]] = theme
    return list(merged.values())


def find(theme_id_: str) -> dict:
    themes = all_themes()
    for theme in themes:
        if theme["id"] == theme_id_:
            return theme
    return themes[0] if themes else normalise({})


def save_user_theme(theme: dict) -> str:
    """Write a theme into the user's folder and return the path."""
    raw = {k: theme[k] for k in DEFAULTS if k in theme}
    raw["name"] = theme.get("name", "Untitled")
    raw["id"] = theme.get("id") or theme_id(raw["name"])
    path = os.path.join(user_dir(), raw["id"] + ".json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(raw, fh, indent=2, ensure_ascii=False)
    return path


def delete_user_theme(theme_id_: str) -> bool:
    path = os.path.join(user_dir(), theme_id(theme_id_) + ".json")
    if not os.path.isfile(path):
        return False
    os.remove(path)
    return True


# --------------------------------------------------------------- stylesheet
def _backdrop(theme: dict) -> str:
    """The window background, as a stylesheet ``background`` value."""
    spec = str(theme["backdrop"]).strip()
    if spec.lower().startswith("url("):
        return spec
    # A path to a picture rather than a gradient.
    if os.path.isfile(spec):
        return f"url({spec.replace(os.sep, '/')})"
    stops = [s.strip() for s in spec.split(",") if s.strip()]
    if not stops:
        stops = ["#d6ecff", "#e4e0ff", "#ffe0ec"]
    if len(stops) == 1:
        return stops[0]
    parts = []
    last = len(stops) - 1
    for at, colour in enumerate(stops):
        parts.append(f"stop:{at / last:.3f} {colour}")
    return "qlineargradient(x1:0, y1:0, x2:1, y2:1, " + ", ".join(parts) + ")"


def _arrow_files(theme: dict) -> dict:
    """Small triangle pictures for the arrows, written once and reused.

    A stylesheet arrow needs an image, and there is none to point at.  Borders
    would seem to be the answer - one coloured edge and two transparent ones
    make a triangle - but Qt draws a subcontrol's borders as a box, so that
    trick produces a small filled rectangle instead.  Drawing the triangles
    here and saving them as PNG is the way that actually works.

    The file name carries the colour, so a theme change writes new files
    rather than reusing the old ones, and a theme that comes back finds its
    own already there.
    """
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QColor, QPainter, QPixmap, QPolygon

    folder = os.path.join(tempfile.gettempdir(), "rrmod_theme")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        return {}

    out = {}
    for role, colour in (("muted", theme["muted"]), ("accent", theme["accent"])):
        for direction in ("up", "down"):
            path = os.path.join(folder,
                                f"arrow_{direction}_{role}_"
                                f"{str(colour).lstrip('#')}.png")
            if not os.path.isfile(path):
                pixmap = QPixmap(12, 8)
                pixmap.fill(Qt.transparent)
                painter = QPainter(pixmap)
                painter.setRenderHint(QPainter.Antialiasing, True)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(colour))
                if direction == "up":
                    points = [QPoint(6, 1), QPoint(11, 7), QPoint(1, 7)]
                else:
                    points = [QPoint(1, 1), QPoint(11, 1), QPoint(6, 7)]
                painter.drawPolygon(QPolygon(points))
                painter.end()
                pixmap.save(path, "PNG")
            out[f"{direction}_{role}"] = path.replace(os.sep, "/")
    return out


def qss(theme: dict) -> str:
    """The whole stylesheet for one theme."""
    dark = bool(theme["dark"])
    accent = theme["accent"]
    text = theme["text"]
    muted = theme["muted"]

    # A light theme puts white glass over a pale backdrop; a dark one puts a
    # dark panel over a dark one.  Everything else is the same arithmetic.
    panel_rgb = "30,36,48" if dark else "255,255,255"
    edge_rgb = "255,255,255" if dark else "255,255,255"
    edge_a = "0.12" if dark else theme["stroke"]
    edge_strong = "0.22" if dark else "0.85"
    shadow_rgb = "0,0,0" if dark else "20,40,70"
    hover = f"rgba({panel_rgb},0.10)" if dark else "rgba(255,255,255,0.60)"
    track = "rgba(255,255,255,0.14)" if dark else "rgba(20,40,70,0.12)"
    on_accent = "#0d1117" if dark else "#ffffff"

    panel = f"rgba({panel_rgb},{theme['glass']})"
    panel2 = f"rgba({panel_rgb},{theme['glass2']})"
    edge = f"rgba({edge_rgb},{edge_a})"
    r1 = theme["radius"]
    r2 = theme["radius2"]
    glow = rgba(accent, theme["glow"])
    accent_soft = rgba(accent, "0.16")
    accent_mid = rgba(accent, "0.30")
    # The scroll handle wants to be seen but not to shout: darker than the
    # track it sits on, and far lighter than the accent it turns into on hover.
    handle = "rgba(255,255,255,0.26)" if dark else "rgba(20,40,70,0.24)"
    # A dialog is a surface of its own, so it gets a flat colour rather than
    # the window's gradient - and a flat one on purpose: see the note where the
    # window background used to be.
    # Arrows are pictures rather than borders: Qt draws a subcontrol's
    # borders as a box, so a triangle made of borders comes out a rectangle.
    arrows = _arrow_files(theme)
    arrow_up_muted = arrows.get('up_muted', '')
    arrow_down_muted = arrows.get('down_muted', '')
    arrow_up_accent = arrows.get('up_accent', '')
    arrow_down_accent = arrows.get('down_accent', '')
    dialog = _hex(caption_color(theme))

    return f"""
/* ---- window ---------------------------------------------------- */
/* No gradient here.  A stylesheet ``background`` holding a gradient is
   resolved into the widget's palette as the colour black, which then leaks to
   every child that takes its colours from the palette - a dialog opened from
   the window comes out black.  The backdrop is painted instead, by
   :class:`Backdrop`, and the palette is left alone. */
QDialog {{
  background: {dialog};
}}
QWidget {{
  color: {text};
  font-family: "{theme['font']}", "Segoe UI", "Microsoft YaHei UI Light";
  font-size: {theme['size']};
}}
/* Only the tab widget's own parts are made transparent.
   A rule like "QMainWindow > QWidget" would look harmless and is not: a
   dialog built with the window as its parent is a direct QWidget child of the
   window too, so it would match, and a transparent background on a window
   that is not over anything is black. */
QTabWidget::pane, QTabWidget > QWidget {{
  background: transparent;
  border: none;
}}

/* ---- menu bar -------------------------------------------------- */
QMenuBar {{
  background: transparent;
  padding: 4px 8px;
  spacing: 4px;
}}
QMenuBar::item {{
  padding: 5px 12px;
  border-radius: {r2};
  background: transparent;
}}
QMenuBar::item:selected {{ background: {accent_soft}; }}
QMenu {{
  background: {panel2};
  border: 1px solid {edge};
  border-radius: {r1};
  padding: 6px;
}}
QMenu::item {{ padding: 6px 26px 6px 14px; border-radius: {r2}; }}
QMenu::item:selected {{ background: {accent_soft}; }}
QMenu::separator {{ height: 1px; background: {edge}; margin: 5px 8px; }}

/* ---- tabs ------------------------------------------------------ */
QTabBar::tab {{
  background: {panel};
  border: 1px solid {edge};
  border-radius: {r1};
  padding: 7px 16px;
  margin-right: 5px;
  color: {muted};
}}
QTabBar::tab:hover {{ color: {text}; background: {hover}; }}
QTabBar::tab:selected {{
  color: {on_accent};
  background: {accent};
  border-color: {accent};
}}

/* ---- buttons --------------------------------------------------- */
QPushButton {{
  background: {panel2};
  border: 1px solid {edge};
  border-radius: {r1};
  padding: 6px 16px;
  color: {text};
}}
QPushButton:hover {{ border-color: {accent}; background: {hover}; }}
QPushButton:pressed {{ background: {accent_soft}; }}
QPushButton:disabled {{ color: {muted}; background: {panel}; }}
QPushButton:default {{
  background: {accent};
  border-color: {accent};
  color: {on_accent};
  font-weight: 600;
}}
QPushButton:default:hover {{ background: {theme['accent2']}; }}
QToolButton {{
  background: transparent;
  border: 1px solid transparent;
  border-radius: {r2};
  padding: 4px;
}}
QToolButton:hover {{ background: {hover}; border-color: {edge}; }}

/* ---- inputs ---------------------------------------------------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit,
QPlainTextEdit, QTextEdit, QListWidget, QTreeWidget {{
  background: {panel2};
  border: 1px solid {edge};
  border-radius: {r2};
  padding: 5px 10px;
  selection-background-color: {accent};
  selection-color: {on_accent};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QPlainTextEdit:focus, QTextEdit:focus, QListWidget:focus, QTreeWidget:focus {{
  border-color: {accent};
}}
QComboBox QAbstractItemView {{
  background: {panel2};
  border: 1px solid {edge};
  border-radius: {r2};
  selection-background-color: {accent_soft};
  outline: none;
}}

/* ---- tables ---------------------------------------------------- */
QTableWidget, QTableView, QTreeView {{
  background: {panel};
  alternate-background-color: {hover};
  border: 1px solid {edge};
  border-radius: {r1};
  gridline-color: transparent;
  outline: none;
}}
QTableWidget::item, QTableView::item, QTreeView::item {{
  padding: 4px 8px;
  border: none;
}}
QTableWidget::item:selected, QTableView::item:selected, QTreeView::item:selected {{
  background: {accent_soft};
  color: {text};
}}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
  background: {panel2};
  border: none;
  border-bottom: 1px solid {edge};
  padding: 6px 10px;
  color: {muted};
}}
QHeaderView::section:hover {{ color: {text}; }}
QTableCornerButton::section {{ background: transparent; border: none; }}

/* ---- scroll bars ----------------------------------------------- */
/* Only the handle is drawn.  A scroll bar with a visible groove reads as a
   box sitting beside the content, and with a light theme over a pale backdrop
   that box is the loudest thing on the page.  Everything that is not the
   handle - the groove, the arrow buttons at each end, the page areas either
   side of the handle - is removed rather than merely made transparent, so
   nothing is left to catch the eye. */
QScrollBar:vertical {{
  background: transparent;
  border: none;
  margin: 0;
  width: 12px;
}}
QScrollBar::groove:vertical {{
  background: transparent;
  border: none;
}}
QScrollBar:horizontal {{
  background: transparent;
  border: none;
  margin: 0;
  height: 12px;
}}
QScrollBar::groove:horizontal {{
  background: transparent;
  border: none;
}}
QScrollBar::handle:vertical {{
  background: {handle};
  border: none;
  border-radius: 4px;
  min-height: 36px;
  margin: 2px;
}}
QScrollBar::handle:horizontal {{
  background: {handle};
  border: none;
  border-radius: 4px;
  min-width: 36px;
  margin: 2px;
}}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
  background: {accent};
}}
QScrollBar::handle:vertical:pressed, QScrollBar::handle:horizontal:pressed {{
  background: {theme['accent2']};
}}
QScrollBar::add-line, QScrollBar::sub-line {{
  width: 0; height: 0; border: none; background: transparent;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
  background: transparent; border: none;
}}

/* ---- tick boxes and sliders ------------------------------------ */
QCheckBox, QRadioButton {{ spacing: 7px; }}
QCheckBox::indicator, QRadioButton::indicator {{
  width: 16px; height: 16px;
  border: 1px solid {edge};
  border-radius: 4px;
  background: {panel2};
}}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
  background: {accent};
  border-color: {accent};
}}
QSlider::groove:horizontal {{
  height: 5px; border-radius: 3px; background: {track};
}}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 3px; }}
QSlider::handle:horizontal {{
  width: 15px; height: 15px; margin: -6px 0;
  border-radius: 8px; background: #ffffff;
  border: 1px solid {accent};
}}

/* ---- arrows ---------------------------------------------------- */
/* A subcontrol that is styled has to have its arrow styled too.  Giving a
   combo box a drop-down and saying nothing about ::down-arrow leaves a button
   that is there, clickable, and draws nothing at all.  An arrow that is not
   styled at all is worse: the spin box falls back to the platform's own
   drawing, which is a grey button with a bevel from another decade.

   There is no image to point at, so each arrow is drawn as a triangle made
   out of borders - one coloured edge and two transparent ones. */
QComboBox::drop-down {{
  subcontrol-origin: padding;
  subcontrol-position: center right;
  width: 24px;
  border: none;
  background: transparent;
}}
QComboBox::down-arrow {{
  image: url({arrow_down_muted});
  width: 12px;
  height: 8px;
  margin-right: 8px;
}}
QComboBox::down-arrow:on, QComboBox::down-arrow:hover {{
  image: url({arrow_down_accent});
}}

QSpinBox::up-button, QDoubleSpinBox::up-button,
QDateEdit::up-button, QTimeEdit::up-button {{
  subcontrol-origin: border;
  subcontrol-position: top right;
  width: 24px;
  border: none;
  background: transparent;
  margin: 1px 2px 0 0;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button,
QDateEdit::down-button, QTimeEdit::down-button {{
  subcontrol-origin: border;
  subcontrol-position: bottom right;
  width: 24px;
  border: none;
  background: transparent;
  margin: 0 2px 1px 0;
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
  background: {hover};
  border-radius: 4px;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow,
QDateEdit::up-arrow, QTimeEdit::up-arrow {{
  image: url({arrow_up_muted});
  width: 12px;
  height: 8px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow,
QDateEdit::down-arrow, QTimeEdit::down-arrow {{
  image: url({arrow_down_muted});
  width: 12px;
  height: 8px;
}}
QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover,
QDateEdit::up-arrow:hover, QTimeEdit::up-arrow:hover {{
  image: url({arrow_up_accent});
}}
QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover,
QDateEdit::down-arrow:hover, QTimeEdit::down-arrow:hover {{
  image: url({arrow_down_accent});
}}

/* ---- containers ------------------------------------------------ */
QLabel#picture {{
  background: {panel};
  border: 1px solid {edge};
  border-radius: {r2};
  color: {muted};
}}
QLabel#mutedTag {{ color: {muted}; }}

/* Dialogs bring their own kinds of widget that a page does not, and each of
   them falls back to the system palette when it is not named here.  On a
   machine set to dark mode that is a dark box in a light window. */
QDialogButtonBox {{
  background: transparent;
  border: none;
}}
QDialogButtonBox QPushButton {{ min-width: 86px; }}
QScrollArea {{
  background: transparent;
  border: none;
}}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QMessageBox {{ background: {panel2}; }}
QMessageBox QLabel {{ background: transparent; }}
QCalendarWidget QWidget {{ alternate-background-color: {hover}; }}
QGroupBox {{
  border: 1px solid {edge};
  border-radius: {r1};
  margin-top: 10px;
  padding-top: 12px;
  background: {panel};
}}
QGroupBox::title {{
  subcontrol-origin: margin;
  left: 12px;
  padding: 0 6px;
  color: {muted};
}}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: 6px; }}
QSplitter::handle:vertical {{ height: 6px; }}
QDockWidget {{ titlebar-close-icon: none; titlebar-normal-icon: none; }}
QDockWidget::title {{
  background: {panel};
  border: 1px solid {edge};
  border-radius: {r2};
  padding: 6px 10px;
}}
QStatusBar {{ background: transparent; }}
QStatusBar::item {{ border: none; }}
QProgressBar {{
  background: {track};
  border: none;
  border-radius: 5px;
  height: 8px;
  text-align: center;
}}
QProgressBar::chunk {{ background: {accent}; border-radius: 5px; }}

/* ---- tooltips and headers -------------------------------------- */
QToolTip {{
  background: {panel2};
  color: {text};
  border: 1px solid {edge};
  border-radius: {r2};
  padding: 5px 9px;
}}
"""


# ------------------------------------------------------------------ effects
def add_shadow(widget, theme: dict, *, glow: bool = False, blur: int = 28):
    """Give one widget a soft shadow, or an accent glow.

    A stylesheet cannot draw a shadow, so this is the only way to get one.
    It is used sparingly: the effect is re-rendered whenever the widget is
    repainted, and a shadow on a widget that changes every frame costs more
    than the shadow is worth.
    """
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QGraphicsDropShadowEffect

    effect = QGraphicsDropShadowEffect(widget)
    if glow:
        colour = QColor(*_rgb(theme["accent"]))
        colour.setAlphaF(min(1.0, max(0.0, _float(theme["glow"], 0.5))))
        effect.setOffset(0, 0)
    else:
        colour = QColor(0, 0, 0) if theme["dark"] else QColor(20, 40, 70)
        colour.setAlphaF(min(1.0, max(0.0, _float(theme["shadow"], 0.2))))
        effect.setOffset(0, 6)
    effect.setBlurRadius(blur)
    effect.setColor(colour)
    widget.setGraphicsEffect(effect)
    return effect


def enable_acrylic(window, theme: dict) -> bool:
    """Ask Windows to blur what is behind the window.

    This is the frosted glass: the window itself is not painted over, so the
    desktop shows through, blurred by the compositor.  It needs Windows 10
    1803 or later; on anything else - or on a machine where the call is
    refused - the function says so and the window keeps its gradient backdrop,
    which looks like a plain themed window rather than a broken one.
    """
    try:
        import ctypes

        user32 = ctypes.windll.user32

        class AccentPolicy(ctypes.Structure):
            _fields_ = [("AccentState", ctypes.c_int),
                        ("AccentFlags", ctypes.c_int),
                        ("GradientColor", ctypes.c_uint),
                        ("AnimationId", ctypes.c_int)]

        class WindowCompositionAttributeData(ctypes.Structure):
            _fields_ = [("Attribute", ctypes.c_int),
                        ("Data", ctypes.POINTER(AccentPolicy)),
                        ("SizeOfData", ctypes.c_size_t)]

        # The tint is AABBGGRR, which is the order Windows wants and the
        # opposite of the one every other colour in this file uses.
        r, g, b = _rgb(theme["accent"])
        tint_a = int(255 * min(1.0, max(0.0, _float(theme["glass"], 0.46))))
        tint = (tint_a << 24) | (b << 16) | (g << 8) | r

        policy = AccentPolicy()
        policy.AccentState = 4          # ACCENT_ENABLE_ACRYLIC_BLURBEHIND
        policy.AccentFlags = 2
        policy.GradientColor = tint
        policy.AnimationId = 0

        data = WindowCompositionAttributeData()
        data.Attribute = 19             # WCA_ACCENT_POLICY
        data.Data = ctypes.pointer(policy)
        data.SizeOfData = ctypes.sizeof(policy)

        hwnd = int(window.winId())
        ok = user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
        return bool(ok)
    except Exception:                    # noqa: BLE001 - purely cosmetic
        return False


def caption_color(theme: dict):
    """The flat colour a dialog and a caption share, as an RGB triple.

    A caption is a bar rather than a panel, so it takes the same colour as a
    dialog's background: the middle of the backdrop, pulled towards white in a
    light theme and towards black in a dark one.
    """
    middle = _rgb(_middle_stop(theme), (228, 224, 255))
    if theme["dark"]:
        return _mix(middle, (0, 0, 0), 0.30)
    return _mix(middle, (255, 255, 255), 0.55)


def set_title_bar(window, theme: dict) -> bool:
    """Put the window's caption in the theme's colours.

    The caption is drawn by the desktop, not by Qt, and three separate things
    decide how it looks.

    ``DWMWA_USE_IMMERSIVE_DARK_MODE`` says which colour scheme the caption
    should use.  On its own it is not enough: read back it says light while the
    text still comes out white over this window's pale backdrop.

    ``DWMWA_TEXT_COLOR`` names the text colour outright, which settles the
    title - but not the three buttons at the far end, which stay white on a
    light caption and disappear.

    ``DWMWA_CAPTION_COLOR`` names the caption's own background.  Setting it
    gives the buttons a light bar to sit on, so they are drawn dark and can be
    seen.  The cost is that the caption stops being part of the acrylic blur
    and becomes a flat bar in the theme's colour.

    Both colour attributes need Windows 11 22H2 or later; on anything older the
    calls fail and the caption keeps the system colours, which is what it did
    before this function existed.
    """
    try:
        import ctypes

        dwmapi = ctypes.windll.dwmapi
        hwnd = int(window.winId())
        dark = bool(theme["dark"])

        value = ctypes.c_int(1 if dark else 0)
        # 20 is DWMWA_USE_IMMERSIVE_DARK_MODE on Windows 10 20H1 and later;
        # 19 is the same attribute on the builds before it.
        for attribute in (20, 19):
            dwmapi.DwmSetWindowAttribute(hwnd, attribute,
                                         ctypes.byref(value), ctypes.sizeof(value))

        # The two colour attributes take a COLORREF - 0x00BBGGRR, which is the
        # reverse of every other colour in this file.
        for attribute, rgb in ((35, caption_color(theme)),
                               (36, _rgb(theme["text"], (29, 43, 58)))):
            r, g, b = rgb
            colour = ctypes.c_uint((b << 16) | (g << 8) | r)
            dwmapi.DwmSetWindowAttribute(hwnd, attribute,
                                         ctypes.byref(colour), 4)
        return True
    except Exception:                    # noqa: BLE001 - purely cosmetic
        return False


def apply_font(qapp, theme: dict) -> None:
    """The thin face, applied once to the whole application."""
    from PySide6.QtGui import QFont

    font = QFont(theme["font"])
    font.setWeight(QFont.Light)
    font.setPixelSize(int(_px(theme["size"], 13)))
    qapp.setFont(font)


def apply_palette(qapp, theme: dict) -> None:
    """Give the application a palette that belongs to the theme.

    A stylesheet only covers the widgets it names.  Everything else - a widget
    kind nobody thought of, a native-drawn part, a dialog built by a library -
    takes its colours from the palette, and the palette Qt starts with is the
    one the operating system hands it.  On a machine set to dark mode that
    means dark grey boxes sitting in a pale window, which looks exactly like a
    theme that did not finish.

    Setting the palette here means the fallback is the theme rather than the
    desktop, so a widget that is not styled is still the right colour.
    """
    from PySide6.QtGui import QColor, QPalette

    dark = bool(theme["dark"])
    stops = [s.strip() for s in str(theme["backdrop"]).split(",") if s.strip()]
    # A flat colour for the palette; the window itself is a gradient, so the
    # middle of it is the closest single colour to what is behind a dialog.
    middle = stops[len(stops) // 2] if stops else ("#262a45" if dark else "#e4e0ff")
    window = QColor(*_rgb(middle, (228, 224, 255)))
    base = QColor(30, 36, 48) if dark else QColor(255, 255, 255)
    text = QColor(*_rgb(theme["text"], (29, 43, 58)))
    muted = QColor(*_rgb(theme["muted"], (91, 107, 124)))
    accent = QColor(*_rgb(theme["accent"]))
    on_accent = QColor(13, 17, 23) if dark else QColor(255, 255, 255)
    button = QColor(40, 48, 64) if dark else QColor(255, 255, 255)

    palette = QPalette()
    palette.setColor(QPalette.Window, window)
    palette.setColor(QPalette.WindowText, text)
    palette.setColor(QPalette.Base, base)
    palette.setColor(QPalette.AlternateBase, window)
    palette.setColor(QPalette.Text, text)
    palette.setColor(QPalette.Button, button)
    palette.setColor(QPalette.ButtonText, text)
    palette.setColor(QPalette.BrightText, on_accent)
    palette.setColor(QPalette.ToolTipBase, base)
    palette.setColor(QPalette.ToolTipText, text)
    palette.setColor(QPalette.PlaceholderText, muted)
    palette.setColor(QPalette.Highlight, accent)
    palette.setColor(QPalette.HighlightedText, on_accent)
    palette.setColor(QPalette.Link, accent)
    palette.setColor(QPalette.LinkVisited, accent)
    # The disabled colours are the ones most often left behind: without them a
    # greyed-out button keeps the desktop's grey and reads as still clickable.
    palette.setColor(QPalette.Disabled, QPalette.Text, muted)
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, muted)
    palette.setColor(QPalette.Disabled, QPalette.WindowText, muted)
    qapp.setPalette(palette)


def apply(qapp, window, theme: dict) -> dict:
    """Theme the whole application.  Returns what was actually done.

    The stylesheet goes on the application rather than the window so that a
    dialog - the folder chooser, the build dialog, a message box - is themed
    too; a window stylesheet would leave every dialog in the old grey.
    """
    apply_font(qapp, theme)
    apply_palette(qapp, theme)
    qapp.setStyleSheet(qss(theme))
    backdrop = getattr(window, "_backdrop", None)
    if backdrop is None:
        backdrop = Backdrop(window)
        window._backdrop = backdrop
    backdrop.set_theme(theme)
    # The blur only makes sense once the window exists on screen.
    blurred = enable_acrylic(window, theme)
    set_title_bar(window, theme)
    return {"theme": theme["id"], "acrylic": blurred}


class Backdrop(QObject):
    """Paints the window's background: a gradient, or a picture.

    This is a paint event rather than a stylesheet rule because a stylesheet
    ``background`` holding a gradient is resolved into the widget's palette as
    the colour black.  The window itself still looks right - the gradient is
    painted over it - but every widget that takes its colours from the palette
    inherits that black, and the first dialog opened from the window comes out
    black with dark text on it.

    A picture backdrop is scaled to cover the window and cropped, the same way
    ``background-size: cover`` would.
    """

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.theme = None
        self._picture = None
        window.installEventFilter(self)

    def set_theme(self, theme: dict) -> None:
        self.theme = theme
        self._picture = None
        spec = str(theme["backdrop"]).strip()
        path = spec if os.path.isfile(spec) else ""
        if path:
            from PySide6.QtGui import QPixmap

            pixmap = QPixmap(path)
            if not pixmap.isNull():
                self._picture = pixmap
        self.window.update()

    def eventFilter(self, obj, event):            # noqa: N802 - Qt's name
        from PySide6.QtCore import QEvent, QTimer

        if obj is not self.window:
            return False

        # Qt re-applies the title bar's colour scheme from the *system*
        # setting whenever the window is activated, which undoes whatever was
        # asked for here: the caption goes white on a light window the moment
        # it takes focus and goes back when it loses it.  PySide does not
        # expose the call that would tell Qt which scheme this application
        # wants, so the attribute is simply set again - twice, because Qt may
        # write its own value either while the event is being handled or just
        # after it, and one of the two would otherwise win.
        if event.type() in (QEvent.ActivationChange, QEvent.WindowActivate,
                            QEvent.FocusIn):
            if self.theme is not None:
                theme = self.theme
                QTimer.singleShot(0, lambda: set_title_bar(self.window, theme))
                QTimer.singleShot(90, lambda: set_title_bar(self.window, theme))

        if event.type() != QEvent.Paint:
            return False
        if self.theme is None:
            return False

        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QLinearGradient, QPainter

        painter = QPainter(self.window)
        rect = self.window.rect()
        if self._picture is not None:
            scaled = self._picture.scaled(
                rect.size(), Qt.KeepAspectRatioByExpanding,
                Qt.SmoothTransformation)
            painter.drawPixmap(
                max(0, (scaled.width() - rect.width()) // 2),
                max(0, (scaled.height() - rect.height()) // 2), scaled)
        else:
            stops = _stops(self.theme)
            gradient = QLinearGradient(0, 0, rect.width(), rect.height())
            last = len(stops) - 1
            for at, colour in enumerate(stops):
                gradient.setColorAt(at / last, QColor(*_rgb(colour)))
            painter.fillRect(rect, gradient)
        painter.end()
        # We have drawn the background; the window's own painting of it would
        # only paint the black the palette was left holding.
        return True
