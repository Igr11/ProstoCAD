"""The sketch's Constraints window: the list (type, what it ties, value), a filter header, Select all / Delete
selected / close. Rows come in as plain tuples (index, type, text, value, locked); no FreeCAD here."""
from incad.qt import QtCore, QtWidgets, Signal
from incad.ui import kit


class ConstraintsPanel(kit.fw().Panel):
    """ProstoCAD 0.18: in the new windows' style — its head (the sketch's name, ✕), the filter line grey over the
    list in a card, the line for what went wrong, Select all and Delete selected at the bottom; moved by its head."""
    delete_requested = Signal(list)
    highlight = Signal(int)  # -1: nothing
    show_all = Signal()
    closed = Signal()

    def __init__(self, theme="light", parent=None):
        super().__init__("", parent, 380, kit.palette(theme), close=lambda: self.closed.emit())
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.title = self.title_label
        lay = self.card(stretch=1)
        self.header = self.words("", dim=True)
        lay.addWidget(self.header)
        self.table = QtWidgets.QTreeWidget(self)
        self.table.setColumnCount(3)
        self.table.setHeaderHidden(True)
        self.table.setRootIsDecorated(False)
        self.table.setMinimumSize(360, 240)
        self.table.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.table.currentItemChanged.connect(self._current_changed)
        self.table.itemChanged.connect(self._item_changed)
        self._rows = None      # what is listed now (a refresh with the same rows changes nothing)
        self._checked = set()  # checked constraint indices, kept while a filter hides them
        lay.addWidget(self.table, 1)
        self.message = self.warn
        self.select_all_button = self.button("Select all", self._select_all)
        self.delete_button = self.button("Delete selected", self._delete, main=True, aside=True)
        self._theme = theme
        self.set_theme(theme)

    # ----- moving: by its head inside the view, as a feature window; the spot kept for the next sketch -----
    spot = None  # QPoint where the user last left it

    def moved(self, done=False):
        if done:
            ConstraintsPanel.spot = self.pos()

    def kept_inside(self, point):
        """point moved so the title row stays in the view (never dragged out of reach)."""
        parent = self.parentWidget()
        if parent is None:
            return point
        x = min(max(point.x(), 40 - self.width()), parent.width() - 40)
        y = min(max(point.y(), 0), parent.height() - 30)
        return QtCore.QPoint(x, y)

    def place(self, pos=None):
        """Where the user last left it (kept inside this view), else the view's top left corner."""
        self.adjustSize()
        self.move(self.kept_inside(ConstraintsPanel.spot) if ConstraintsPanel.spot is not None else QtCore.QPoint(16, 16))

    def set_theme(self, theme):
        self._theme = theme
        p = kit.palette(theme)
        self.restyle(p)
        self.table.setStyleSheet(kit.fw().list_style(p))

    # ----- content -----
    def set_rows(self, title, header, rows, reset=False):
        """reset: the sketch's constraints changed (a delete, an undo): indices now mean other constraints, so
        the checks and the current row go. Otherwise (a new pick, a row's highlight) they stay, and the same
        rows again leave the list untouched (a click in progress on it survives)."""
        rows = [tuple(r) for r in rows]
        self.title.setText(title)
        self.header.setText(header)
        if reset:
            self._checked.clear()
            had = self.selected() is not None
            self.table.blockSignals(True)
            self.table.setCurrentItem(None)
            self.table.blockSignals(False)
            if had:
                self.highlight.emit(-1)
        elif rows == self._rows:
            return
        self._rows = rows
        keep = self.selected()
        self.table.blockSignals(True)
        self.table.clear()
        current = None
        for index, kind, text, value, locked in rows:
            item = QtWidgets.QTreeWidgetItem([("🔒 " if locked else "") + kind, text, value])
            item.setData(0, QtCore.Qt.UserRole, index)
            item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
            item.setCheckState(0, QtCore.Qt.Checked if index in self._checked else QtCore.Qt.Unchecked)
            self.table.addTopLevelItem(item)
            if index == keep:
                current = item
        for c in range(3):
            self.table.resizeColumnToContents(c)
        self.table.setCurrentItem(current)
        self.table.blockSignals(False)
        if keep is not None and current is None:
            self.highlight.emit(-1)

    def set_message(self, text, ok=False):
        self.note(text) if ok else self.say(text)

    # ----- reading -----
    def _items(self):
        return [self.table.topLevelItem(i) for i in range(self.table.topLevelItemCount())]

    def _item(self, index):
        return next((it for it in self._items() if it.data(0, QtCore.Qt.UserRole) == index), None)

    def selected(self):
        it = self.table.currentItem()
        return it.data(0, QtCore.Qt.UserRole) if it is not None else None

    def checked(self):
        return [it.data(0, QtCore.Qt.UserRole) for it in self._items() if it.checkState(0) == QtCore.Qt.Checked]

    def select_index(self, index):
        self.table.setCurrentItem(self._item(index) if index is not None else None)

    def set_checked(self, index, on):
        it = self._item(index)
        if it is not None:
            it.setCheckState(0, QtCore.Qt.Checked if on else QtCore.Qt.Unchecked)

    def title_text(self):
        return self.title.text()

    def header_text(self):
        return self.header.text()

    def message_text(self):
        return self.message.text()

    def row_texts(self):
        return [(it.text(0).replace("🔒 ", ""), it.text(1), it.text(2)) for it in self._items()]

    # ----- actions -----
    def _item_changed(self, item, _column):
        index = item.data(0, QtCore.Qt.UserRole)
        if item.checkState(0) == QtCore.Qt.Checked:
            self._checked.add(index)
        else:
            self._checked.discard(index)

    def _current_changed(self, item, _previous):
        self.highlight.emit(item.data(0, QtCore.Qt.UserRole) if item is not None else -1)

    def _select_all(self):
        for it in self._items():
            it.setCheckState(0, QtCore.Qt.Checked)

    def _delete(self):
        ids = self.checked() or ([self.selected()] if self.selected() is not None else [])
        if not ids:
            self.set_message("Check rows or select one first")
            return
        self.set_message("")
        self.delete_requested.emit(ids)

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key_Escape:
            self.show_all.emit()
            return
        super().keyPressEvent(event)
