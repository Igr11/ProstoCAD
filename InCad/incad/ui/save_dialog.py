"""Inventor-style Save dialog for closing or quitting: every changed file with a Save tick, then Save / Don't Save /
Cancel. Themed like the rest of InCad (FreeCAD's plain per-document question looked out of place)."""
from incad.qt import QtCore, QtWidgets
from incad.ui import kit


class SaveDialog(kit.fw().Dialog):
    """ProstoCAD 0.18: in the new windows' style — the question in a card over the list of files (a Save tick each),
    Save, Cancel, and Don't Save apart on the right."""

    def __init__(self, files, theme="light", parent=None, action="closing"):
        """files: [(name, path or '')] — a file without a path is saved with Save As."""
        super().__init__("Save", parent, 440, kit.palette(theme))
        self.setModal(True)
        self._choice = ("cancel", [])
        lay = self.card()
        title = self.words("Save changes before %s?" % action)
        title.setObjectName("FwTitle")
        lay.addWidget(title)
        self.table = self.table_widget(len(files))
        self._names = []
        for r, (name, path) in enumerate(files):
            tick = QtWidgets.QTableWidgetItem()
            tick.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled)
            tick.setCheckState(QtCore.Qt.Checked)
            self.table.setItem(r, 0, tick)
            item = QtWidgets.QTableWidgetItem(name + ("" if path else "  (new — Save As)"))
            item.setToolTip(path or "Not saved yet")
            self.table.setItem(r, 1, item)
            self._names.append(name)
        self.table.resizeColumnToContents(0)
        self.table.setMinimumWidth(400)
        lay.addWidget(self.table)
        kit.fw().fit_rows(self, self.table, len(files))
        self.save_button = self.button("Save", self._save, main=True)
        self.cancel_button = self.button("Cancel", lambda: self._done(("cancel", [])))
        self.dont_save_button = self.button("Don't Save", lambda: self._done(("discard", [])), aside=True)

    def table_widget(self, n):
        t = self.table(("Save", "File"))
        t.setRowCount(n)
        t.horizontalHeader().setStretchLastSection(True)
        t.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        t.setFocusPolicy(QtCore.Qt.NoFocus)
        return t

    def rows(self):
        return [(n, self.table.item(r, 0).checkState() == QtCore.Qt.Checked) for r, n in enumerate(self._names)]

    def set_checked(self, name, on):
        r = self._names.index(name)
        self.table.item(r, 0).setCheckState(QtCore.Qt.Checked if on else QtCore.Qt.Unchecked)

    def _save(self):
        self._done(("save", [n for n, on in self.rows() if on]))

    def _done(self, choice):
        self._choice = choice
        (self.reject if choice[0] == "cancel" else self.accept)()

    def result_choice(self):
        return self._choice
