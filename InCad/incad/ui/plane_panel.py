"""Small panel shown while a sketch plane is being picked: the origin planes as buttons (and Cancel).
ProstoCAD 0.18: in the new windows' style (a card, the hint grey, Cancel at the bottom), moved by its head."""
from incad.qt import QtWidgets, Signal
from incad.ui import kit

PLANES = (("XY_Plane", "XY · Top"), ("XZ_Plane", "XZ · Front"), ("YZ_Plane", "YZ · Right"))


class PlanePanel(kit.fw().Panel):
    picked = Signal(str)
    cancelled = Signal()

    def __init__(self, theme="light", parent=None):
        super().__init__("New sketch on", parent, None, kit.palette(theme))
        lay = self.card()
        lay.addWidget(self.words("a plane below, or click a plane or a flat face", dim=True))
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(4)
        self._buttons = {}
        for role, label in PLANES:
            b = QtWidgets.QPushButton(label)
            b.setObjectName("FwButton")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, r=role: self.picked.emit(r))
            row.addWidget(b, 1)
            self._buttons[role] = b
        lay.addLayout(row)
        self.cancel_button = self.button("Cancel", self.cancelled.emit)

    def button(self, role, *more, **kw):
        """A plane's button (XY_Plane …); other words: a button at the bottom, as every hand-made window."""
        if role in getattr(self, "_buttons", {}) and not more and not kw:
            return self._buttons[role]
        return kit.fw().Panel.button(self, role, *more, **kw)

    def set_theme(self, theme):
        self.restyle(kit.palette(theme))
