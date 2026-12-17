"""The theme editor.

Every value a theme holds is offered as the control that suits it: a colour
button for a colour, a slider for a strength, a box for a backdrop that might be
a gradient or a picture.  The window behind is re-themed on every change, which
is the only way to choose a backdrop or a blur by eye - and it is cheap, because
a stylesheet is re-resolved when it is set and nothing has to be rebuilt.

Saving writes a new file into the user's theme folder; the built-in themes are
never overwritten, so a mistake can always be undone by picking a built-in
again.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog,
                               QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QSlider, QSpinBox,
                               QVBoxLayout, QWidget)

from . import theme as themelib
from . import widgets as W


class ThemeDialog(QDialog):
    """Pick a theme, change one, or make a new one."""

    def __init__(self, parent=None, current: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Theme")
        self.resize(760, 560)
        self._parent = parent
        self.chosen = current or "frost"
        self._loading = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        body = QHBoxLayout()
        body.setSpacing(12)

        # ---- left: the themes that exist
        left = QVBoxLayout()
        left.addWidget(W.heading("Themes", 2))
        self.list = QListWidget()
        self.list.setMinimumWidth(170)
        self.list.currentItemChanged.connect(self._picked)
        left.addWidget(self.list, 1)
        body.addLayout(left)

        # ---- right: the editor
        right = QVBoxLayout()
        right.addWidget(W.heading("This theme", 2))
        form = QFormLayout()
        form.setSpacing(8)

        self.name = QLineEdit()
        form.addRow("Name", self.name)

        self.colours = {}
        for key, label in (("accent", "Accent"),
                           ("accent2", "Second accent"),
                           ("text", "Text"),
                           ("muted", "Muted text"),
                           ("ok", "OK"),
                           ("warn", "Warning"),
                           ("bad", "Error")):
            btn = QPushButton()
            btn.setFixedSize(64, 26)
            btn.clicked.connect(lambda _c=False, k=key: self._choose_colour(k))
            self.colours[key] = btn
            form.addRow(label, btn)

        self.numbers = {}
        for key, label, top in (("glass", "Panel opacity", 100),
                                ("glass2", "Input opacity", 100),
                                ("stroke", "Edge opacity", 100),
                                ("shadow", "Shadow strength", 100),
                                ("glow", "Glow strength", 100)):
            row = QHBoxLayout()
            slider = QSlider(Qt.Horizontal)
            slider.setRange(0, top)
            value = QLabel()
            value.setFixedWidth(38)
            slider.valueChanged.connect(
                lambda v, lab=value: lab.setText(f"{v / 100:.2f}"))
            slider.valueChanged.connect(self._changed)
            row.addWidget(slider, 1)
            row.addWidget(value)
            box = QWidget()
            box.setLayout(row)
            self.numbers[key] = (slider, value)
            form.addRow(label, box)

        self.radius = QSpinBox()
        self.radius.setRange(0, 28)
        self.radius.valueChanged.connect(self._changed)
        form.addRow("Corner radius", self.radius)

        self.font = QComboBox()
        self.font.setEditable(True)
        for name in ("Segoe UI Light", "Segoe UI", "Segoe UI Semilight",
                     "Microsoft YaHei UI Light", "Consolas"):
            self.font.addItem(name)
        self.font.currentTextChanged.connect(self._changed)
        form.addRow("Font", self.font)

        self.backdrop = QLineEdit()
        self.backdrop.textChanged.connect(self._changed)
        back_row = QHBoxLayout()
        back_row.addWidget(self.backdrop, 1)
        pick = QPushButton("Picture…")
        pick.clicked.connect(self._choose_picture)
        back_row.addWidget(pick)
        back_box = QWidget()
        back_box.setLayout(back_row)
        form.addRow("Backdrop", back_box)

        self.dark = QCheckBox("Dark theme")
        self.dark.toggled.connect(self._changed)
        form.addRow("", self.dark)

        right.addLayout(form)
        right.addStretch(1)
        body.addLayout(right, 1)
        lay.addLayout(body, 1)

        # ---- buttons
        row = QHBoxLayout()
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self._delete)
        row.addWidget(self.delete_btn)
        row.addStretch(1)
        revert = QPushButton("Revert")
        revert.setToolTip("Put back the values this theme was opened with")
        revert.clicked.connect(self._revert)
        row.addWidget(revert)
        save = QPushButton("Save as new…")
        save.clicked.connect(self._save)
        row.addWidget(save)
        ok = QPushButton("Use this theme")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(ok)
        lay.addLayout(row)

        self._fill_list(current)

    # ------------------------------------------------------------- the list
    def _fill_list(self, current: str) -> None:
        self._loading = True
        self.list.clear()
        for theme in themelib.all_themes():
            item = QListWidgetItem(theme["name"])
            item.setData(Qt.UserRole, theme["id"])
            self.list.addItem(item)
            if theme["id"] == (current or self.chosen):
                self.list.setCurrentItem(item)
        self._loading = False
        self._load(themelib.find(current or self.chosen))

    def _picked(self, item, _previous=None) -> None:
        if item is None or self._loading:
            return
        self._load(themelib.find(item.data(Qt.UserRole)))

    def _load(self, theme: dict) -> None:
        """Show one theme in the editor."""
        self._loading = True
        self.chosen = theme["id"]
        self._opened = dict(theme)
        self.name.setText(theme["name"])
        for key, btn in self.colours.items():
            btn.setStyleSheet(
                f"background:{theme[key]}; border:1px solid rgba(0,0,0,0.25);"
                "border-radius:6px;")
            btn.setToolTip(theme[key])
        for key, (slider, value) in self.numbers.items():
            try:
                number = float(theme[key])
            except (TypeError, ValueError):
                number = 0.0
            slider.setValue(int(round(number * 100)))
            value.setText(f"{number:.2f}")
        try:
            self.radius.setValue(int(float(str(theme["radius"]).rstrip("px"))))
        except (TypeError, ValueError):
            self.radius.setValue(12)
        self.font.setCurrentText(theme["font"])
        self.backdrop.setText(theme["backdrop"])
        self.dark.setChecked(bool(theme["dark"]))
        self.delete_btn.setEnabled(not theme.get("builtin", False))
        self._loading = False
        self._preview()

    # ------------------------------------------------------------- editing
    def _values(self) -> dict:
        out = {
            "name": self.name.text().strip() or "Untitled",
            "id": self.chosen,
            "backdrop": self.backdrop.text().strip(),
            "radius": f"{self.radius.value()}px",
            "font": self.font.currentText().strip(),
            "dark": self.dark.isChecked(),
        }
        for key, btn in self.colours.items():
            out[key] = btn.toolTip() or themelib.DEFAULTS[key]
        for key, (slider, _value) in self.numbers.items():
            out[key] = f"{slider.value() / 100:.2f}"
        return out

    def _changed(self, *_args) -> None:
        if not self._loading:
            self._preview()

    def _preview(self) -> None:
        """Re-theme the application with what the editor currently holds."""
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return
        theme = themelib.normalise(self._values())
        # The palette as well as the stylesheet: a preview that only restyles
        # leaves every unstyled widget in the old colours, so the dialog would
        # be showing a theme that is not the one it would actually apply.
        themelib.apply_palette(app, theme)
        app.setStyleSheet(themelib.qss(theme))

    def _choose_colour(self, key: str) -> None:
        start = QColor(self.colours[key].toolTip() or themelib.DEFAULTS[key])
        got = QColorDialog.getColor(start, self, f"Choose {key}")
        if not got.isValid():
            return
        self.colours[key].setStyleSheet(
            f"background:{got.name()}; border:1px solid rgba(0,0,0,0.25);"
            "border-radius:6px;")
        self.colours[key].setToolTip(got.name())
        self._preview()

    def _choose_picture(self) -> None:
        path, _flt = QFileDialog.getOpenFileName(
            self, "Choose a backdrop picture", os.path.expanduser("~"),
            "Pictures (*.png *.jpg *.jpeg *.bmp *.webp);;All files (*)")
        if path:
            self.backdrop.setText(path)

    def _revert(self) -> None:
        self._load(themelib.find(self.chosen))

    # ------------------------------------------------------------- saving
    def _save(self) -> None:
        values = self._values()
        name = values["name"]
        if not name:
            QMessageBox.warning(self, "Save theme", "Give the theme a name first.")
            return
        values["id"] = themelib.theme_id(name)
        path = themelib.save_user_theme(values)
        self.chosen = values["id"]
        self._fill_list(self.chosen)
        QMessageBox.information(self, "Saved", f"Written to\n{path}")

    def _delete(self) -> None:
        theme = themelib.find(self.chosen)
        if theme.get("builtin", False):
            QMessageBox.information(
                self, "Delete theme",
                "That theme ships with the program and cannot be removed.")
            return
        ok = QMessageBox.question(
            self, "Delete theme", f"Delete the theme {theme['name']!r}?")
        if ok != QMessageBox.Yes:
            return
        themelib.delete_user_theme(self.chosen)
        self.chosen = "frost"
        self._fill_list(self.chosen)
