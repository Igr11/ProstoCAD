"""Appearance (incad.core.appearance): a compact window for the picked Solids or faces — a colour from the palette
or any colour (More…), a finish, Hide Edges — shown on the part as it is chosen; OK keeps it as one undo step,
Cancel (Esc) puts the part back as it was."""
from incad.qt import QtCore, QtGui, QtWidgets, Signal
from incad.ui import kit


def _hex(color):
    return QtGui.QColor.fromRgbF(*color[:3]).name()


class AppearanceDialog(kit.fw().Dialog):
    """ProstoCAD 0.18: in the new windows' style — what it colours, the colours as tiles with the one now on beside
    More…, the finish and the texture as the feature windows' word bars, Hide Edges; OK, Cancel, Reset."""
    changed = Signal()  # a choice changed: the owner previews it

    def __init__(self, title, color, finish, edges, edges_mixed=False, theme="light", parent=None, texture="None"):
        super().__init__("Appearance", parent, 420, kit.palette(theme))
        self.color, self.finish = tuple(color[:3]), finish
        self.reset_asked = False
        self.color_chosen = self.finish_chosen = False  # untouched: each target keeps its own
        from incad.core import appearance, textures
        lay = self.card(title)
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(4)
        self.swatches = []
        for i, c in enumerate(appearance.PALETTE):
            b = self.swatch(_hex(c), 26, checkable=False)
            b.clicked.connect(lambda _=False, c=c: self.set_color(c))
            grid.addWidget(b, i // 8, i % 8)
            self.swatches.append((c, b))
        lay.addLayout(grid)
        self.current = QtWidgets.QFrame()
        self.current.setObjectName("FwChip")
        self.current.setFixedSize(44, 22)
        more = QtWidgets.QPushButton("More…")
        more.setObjectName("FwButton")
        more.setAutoDefault(False)
        more.clicked.connect(self._more)
        lay.addWidget(self.row("Colour", self.current, more, QtWidgets.QWidget()))

        bar = self.tile_bar([(n, n) for n in appearance.FINISHES], finish, self.set_finish)
        self.finish_buttons = bar.tiles
        lay.addWidget(self.row("Finish", bar))
        self.texture, self.texture_chosen = texture, False
        bar = self.tile_bar([(n, n) for n in textures.NAMES], texture, self.set_texture)
        self.texture_buttons = bar.tiles
        for name, b in self.texture_buttons.items():
            b.setToolTip("No texture" if name == "None" else "%s over the colour (the whole Solid)" % name)
        lay.addWidget(self.row("Texture", bar))

        self.edges = self.check("Hide Edges")
        self.edges.setToolTip("Draw the Solid without its edge lines (the whole Solid)")
        self.edges.setTristate(edges_mixed)
        self.edges.setCheckState(QtCore.Qt.PartiallyChecked if edges_mixed else
                                 QtCore.Qt.Unchecked if edges else QtCore.Qt.Checked)
        self.edges.stateChanged.connect(lambda *_: (self.edges.setTristate(False), self.changed.emit()))
        lay.addWidget(self.edges)

        self.ok_button = self.button("OK", self.accept, main=True)
        self.cancel_button = self.button("Cancel", self.reject)
        self.reset_button = self.button("Reset", self._reset, aside=True)
        self.reset_button.setToolTip("Back to the material's colour (picked faces: back to the Solid's)")
        self._show_color()

    def hide_edges(self):
        """True / False, or None while left mixed (each Solid keeps its own)."""
        s = self.edges.checkState()
        return None if s == QtCore.Qt.PartiallyChecked else s == QtCore.Qt.Checked

    def set_color(self, color):
        self.color = tuple(color[:3])
        self.color_chosen, self.reset_asked = True, False
        self._show_color()
        self.changed.emit()

    def set_finish(self, name):
        self.finish = name
        self.finish_chosen, self.reset_asked = True, False
        for n, b in self.finish_buttons.items():
            b.setChecked(n == name)
        self.changed.emit()

    def set_texture(self, name):
        self.texture = name
        self.texture_chosen, self.reset_asked = True, False
        for n, b in self.texture_buttons.items():
            b.setChecked(n == name)
        self.changed.emit()

    def _show_color(self):
        self.current.setStyleSheet("QFrame#FwChip { background: %s; }" % _hex(self.color))

    def _more(self):
        c = QtWidgets.QColorDialog.getColor(QtGui.QColor.fromRgbF(*self.color), self, "Colour")
        if c.isValid():
            self.set_color((c.redF(), c.greenF(), c.blueF()))

    def _reset(self):
        self.reset_asked = True
        self.color_chosen = self.finish_chosen = self.texture_chosen = False
        for n, b in self.texture_buttons.items():
            b.setChecked(n == "None")
        self.edges.blockSignals(True)  # the edges come back too
        self.edges.setTristate(False)
        self.edges.setCheckState(QtCore.Qt.Unchecked)
        self.edges.blockSignals(False)
        self.changed.emit()
