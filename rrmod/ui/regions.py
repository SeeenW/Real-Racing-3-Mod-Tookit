"""Names for the parts of the window, and an overlay that shows them.

Talking about a layout is hard when neither side has a word for the thing being
talked about.  "The bar above the table" could be the search row, the drop-down
row, or the row of buttons under the detail pane.  So every part worth naming is
given a name here, and :class:`RegionOverlay` draws those names on the window
when asked.  With the overlay on, a screenshot is enough to say what to change:

    车辆筛选栏（搜索行）  <- the row with the search box
    车辆列表              <- the table
    详情操作栏            <- the buttons under the detail pane

A region is just a widget with an ``objectName`` from :data:`REGIONS`.  Naming
it costs one call, does nothing visible, and survives a restyle - so the names
keep working however the interface is later arranged.

The overlay is a drawing aid, never a mode the program is stuck in: it is off
by default, it does not take the mouse, and it repaints on a timer rather than
hooking every widget's events, so leaving it on costs a little and breaks
nothing.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

#: region id -> the name shown on the overlay.
#:
#: Ids are dotted and stable: a page's own regions start with the page key, so
#: "cars.table" cannot be confused with a table on another page, and adding a
#: region to a page never means renaming somebody else's.
REGIONS = {
    # ---- the window ------------------------------------------------
    "win.menubar": "菜单栏",
    "win.tabs": "标签栏",
    "win.statusbar": "状态栏",
    "win.history": "历史面板",
    "win.page": "页面区域",
    # ---- cars ------------------------------------------------------
    "cars.filter": "车辆筛选栏（搜索行）",
    "cars.filter2": "车辆筛选栏（下拉行）",
    "cars.table": "车辆列表",
    "cars.detail": "车辆详情",
    "cars.detail.head": "详情头部（图片+标题）",
    "cars.detail.tabs": "详情标签页",
    "cars.actions": "详情操作栏",
    "cars.summary": "页面摘要",
}

#: Outline colours, cycled through so neighbouring regions stay distinct.
_PALETTE = ("#e5484d", "#0090ff", "#30a46c", "#f76b15",
            "#8e4ec6", "#d6409f", "#0f9aa8", "#b0791f")


def tag(widget, region_id: str):
    """Give a widget its region name.  Returns the widget, so it can be inlined."""
    widget.setObjectName(region_id)
    return widget


def name_of(region_id: str) -> str:
    """The name shown for a region, or the id itself if it has none."""
    return REGIONS.get(region_id, region_id)


def panel(region_id: str, layout, *, margins=(10, 8, 10, 8), spacing=6):
    """A named panel holding ``layout``.

    A layout on its own cannot be styled or named - there is no widget to hang
    a background, a border or a shadow on.  Putting one in a widget is what
    turns "a row of controls" into "a bar", which is both a region that can be
    pointed at and a surface the theme can paint.
    """
    box = QWidget()
    box.setObjectName(region_id)
    box.setLayout(layout)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return box


class RegionOverlay(QWidget):
    """Draws a labelled frame round every named part of the window."""

    def __init__(self, window):
        super().__init__(window)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.hide()

        # Widgets move when a splitter is dragged or a pane is resized, and
        # there is no single event that says so.  A slow timer is simpler than
        # filtering every widget's events, and the overlay is off most of the
        # time anyway.
        self._timer = QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.update)

    # ------------------------------------------------------------ lifecycle
    def set_on(self, on: bool) -> None:
        if on:
            self.show()
            self.raise_()
            self._timer.start()
            self.update()
        else:
            self._timer.stop()
            self.hide()

    def is_on(self) -> bool:
        return self.isVisible()

    # -------------------------------------------------------------- drawing
    def _regions(self):
        """Every visible named widget, with its rectangle in overlay space."""
        window = self.window()
        out = []
        for widget in window.findChildren(QWidget):
            region_id = widget.objectName()
            if not region_id or region_id not in REGIONS:
                continue
            if not widget.isVisible():
                continue
            # A widget inside a hidden tab, or inside a collapsed pane, reports
            # itself visible but is not on screen; skip anything whose top-left
            # corner is not inside the window.
            top_left = widget.mapTo(window, QPoint(0, 0))
            rect = QRect(top_left, widget.size())
            if not rect.intersects(window.rect()):
                continue
            out.append((region_id, rect))
        return out

    def paintEvent(self, event):                   # noqa: N802 - Qt's name
        window = self.window()
        if not window:
            return
        self.setGeometry(window.rect())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        label_font = QFont("Segoe UI", 8)
        label_font.setWeight(QFont.DemiBold)
        painter.setFont(label_font)

        for at, (region_id, rect) in enumerate(self._regions()):
            colour = QColor(_PALETTE[at % len(_PALETTE)])
            pen = QPen(colour)
            pen.setWidth(2)
            pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)

            text = name_of(region_id)
            width = painter.fontMetrics().horizontalAdvance(text) + 14
            chip = QRect(rect.left(), rect.top(), width, 18)
            # A label that would fall off the right edge is moved inside.
            if chip.right() > self.width():
                chip.moveLeft(max(0, self.width() - width - 2))
            painter.setPen(Qt.NoPen)
            painter.setBrush(colour)
            painter.drawRoundedRect(chip, 4, 4)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(chip.adjusted(7, 0, 0, 0), Qt.AlignVCenter, text)

        painter.end()
