"""New file dialog: Part / Assembly and Millimeters / Inches, with 'Remember my choice'.
ProstoCAD 0.18: in the new windows' style — each pair as the feature windows' word bar (the words and a grey line
under them), Remember my choice; Create and Cancel."""
from incad.qt import QtCore, QtWidgets
from incad.ui import kit


class NewDialog(kit.fw().Dialog):
    def __init__(self, units="mm", remember=False, theme="light", parent=None):
        super().__init__("New", parent, 420, kit.palette(theme))
        lay = self.card()
        self.part = self._tile("Part", "One part file")
        self.assembly = self._tile("Assembly", "Place and constrain part files")
        self.part.setChecked(True)
        self.mm = self._tile("Millimeters", "mm · deg · ISO threads first")
        self.inch = self._tile("Inches", "in · deg · UNC/UNF threads first")
        (self.inch if units == "in" else self.mm).setChecked(True)
        for first, second in ((self.part, self.assembly), (self.mm, self.inch)):
            track = QtWidgets.QFrame()
            track.setObjectName("FwTrack")
            row = QtWidgets.QHBoxLayout(track)
            row.setContentsMargins(2, 2, 2, 2)
            row.setSpacing(2)
            group = QtWidgets.QButtonGroup(self)
            group.setExclusive(True)
            group.addButton(first)
            group.addButton(second)
            row.addWidget(first, 1)
            row.addWidget(second, 1)
            lay.addWidget(track)
        self.remember = self.check("Remember my choice", remember)
        lay.addWidget(self.remember)
        self.create_button = self.button("Create", self.accept, main=True)
        self.cancel_button = self.button("Cancel", self.reject)

    @staticmethod
    def _tile(title, subtitle):
        b = QtWidgets.QPushButton("%s\n%s" % (title, subtitle))
        b.setObjectName("FwTile")
        b.setCheckable(True)
        b.setAutoDefault(False)
        b.setFocusPolicy(QtCore.Qt.NoFocus)
        b.setMinimumSize(180, 52)
        return b

    def choice(self):
        return ("assembly" if self.assembly.isChecked() else "part", "in" if self.inch.isChecked() else "mm",
                self.remember.isChecked())
