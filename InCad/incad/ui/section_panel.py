"""Section view controls (Inventor's slice): offset along the plane's normal, flip, done / off.
ProstoCAD 0.18 (the user, 2026-12-11): in the new windows' style — a card, the offset as the feature windows' size
(typed or a formula, its dot pulled, the wheel, ↑ ↓ a millimetre) with the slider over the whole part, Flip, and
Done / Off at the bottom; moved by its head."""
from incad.qt import QtCore, Signal
from incad.ui import kit


class SectionPanel(kit.fw().Panel):
    changed = Signal(float, bool)  # offset (mm), flipped
    done = Signal()
    off = Signal()
    spot = None  # where the user last left it

    def __init__(self, theme="light", parent=None, reach=50.0, span=None):
        """span: (lowest, highest) offset in mm — the part's own extent along the normal; else ± reach."""
        super().__init__("Section", parent, None, kit.palette(theme))
        lay = self.card()
        self.offset = self.value_box("offset", 0.0, "mm", 1.0, signed=True)
        lay.addWidget(self.row("Offset", self.offset))
        lo, hi = span if span is not None else (-reach, reach)
        self.slider = self.slider_(lo, hi)
        lay.addWidget(self.slider)
        self.flip = self.check("Flip")
        lay.addWidget(self.flip)
        self.done_button = self.button("Done", main=True)
        self.off_button = self.button("Off")
        self._syncing = False
        self._timer = QtCore.QTimer(self)  # the view follows the slider a moment after it stops moving
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._emit_now)
        self.slider.sliderReleased.connect(self._emit_now)
        self.slider.valueChanged.connect(self._from_slider)
        self.offset.valueChanged.connect(self._from_spin)
        self.flip.toggled.connect(lambda _on: self._emit())
        self.done_button.clicked.connect(self.done.emit)
        self.off_button.clicked.connect(self.off.emit)

    def slider_(self, lo, hi):
        s = self.slider(int(round(lo * 10)), int(round(hi * 10)), 0)  # tenths of a mm
        s.setMinimumWidth(180)
        return s

    def set_theme(self, theme):
        self.restyle(kit.palette(theme))

    def moved(self, done=False):
        if done:
            SectionPanel.spot = self.pos()

    def _from_slider(self, tenths):
        if self._syncing:
            return
        self._syncing = True
        self.offset.setValue(tenths / 10.0)
        self._syncing = False
        self._emit()

    def _from_spin(self, value):
        if self._syncing:
            return
        self._syncing = True
        self.slider.setValue(int(round(max(min(value, self.slider.maximum() / 10.0), self.slider.minimum() / 10.0) * 10)))
        self._syncing = False
        self._emit()

    def _emit(self):
        self._timer.start()

    def _emit_now(self):
        self._timer.stop()
        self.changed.emit(float(self.offset.value()), bool(self.flip.isChecked()))

    def values(self):
        return float(self.offset.value()), bool(self.flip.isChecked())
