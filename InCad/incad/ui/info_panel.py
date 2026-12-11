"""Small floating panel with label/value rows (Inspect results).
ProstoCAD 0.18: in the new windows' style — a head with ✕, the rows in a card (names grey, values selectable),
the buttons for what can be made from what was measured under them; moved by its head."""
from incad.qt import QtCore, QtWidgets
from incad.ui import kit


class InfoPanel(kit.fw().Panel):
    def __init__(self, title, rows, theme="light", parent=None, actions=()):
        super().__init__(title, parent, None, kit.palette(theme), close=lambda: self.close())
        self._rows = list(rows)
        lay = self.card()
        grid = QtWidgets.QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(3)
        for r, (label, value) in enumerate(self._rows):
            n = QtWidgets.QLabel(label)
            n.setObjectName("FwLabel")
            grid.addWidget(n, r, 0)
            v = QtWidgets.QLabel(value)
            v.setObjectName("FwValueText")
            v.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            grid.addWidget(v, r, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        self.action_buttons = []
        if actions:  # [(label, callable)]: what can be made from what was measured
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(4)
            for label, run in actions:
                b = QtWidgets.QPushButton(label)
                b.setObjectName("FwButton")
                b.setAutoDefault(False)
                b.clicked.connect(lambda _=False, run=run: run())
                row.addWidget(b)
                self.action_buttons.append(b)
            row.addStretch(1)
            lay.addLayout(row)
        self.foot.setContentsMargins(0, 0, 0, 0)  # no buttons at the bottom: the ✕ in its head closes it
        self.col.setContentsMargins(0, 0, 0, 7)

    def rows(self):
        return list(self._rows)
