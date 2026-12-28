"""The old tests' ways into a feature window, on the feature window of 0.18 (incad.ui.new_feature_window).
The old tests reached the old window's widgets (a QComboBox, a QLineEdit, the points' count label, a slider); these do
the same on the new window's own: its combo, its size box (typed and applied as on Enter), its points line."""


def combo(d, key):
    """The field's combo (setCurrentIndex, findData, count, itemData as before)."""
    return d.boxes[key]


def choose(d, key, value):
    """A combo set to value, or a choice's word clicked (the old tests used either)."""
    if key in d.boxes and hasattr(d.boxes[key], "findData"):
        b = d.boxes[key]
        i = b.findData(value)
        assert i >= 0, (key, value, [b.itemData(j) for j in range(b.count())])
        b.setCurrentIndex(i)
    else:
        d.field(key).button(value).click()


def type_value(d, key, text):
    """Text typed into a size and taken (the new window takes it on Enter / leaving the box)."""
    import harness
    box = d.boxes[key]
    box.edit.setFocus()
    harness.pump(50)  # the box's own start on focus (it writes the size as it stands) before the typing, as by hand
    box.edit.setText(text)
    box.apply()


def shown(d, key):
    return d.row_visible(key)


def points_said(d):
    """What the points line says ("4 points")."""
    return d.point_count.text()


def error(d):
    return d.error_text()


def info(d):
    """The info line's whole words (it folds long ones with more)."""
    return d._info_full


def slider(d, key):
    """The field's QSlider."""
    from incad.qt import QtWidgets
    return d.boxes[key].findChild(QtWidgets.QSlider) if not isinstance(d.boxes[key], QtWidgets.QSlider) else d.boxes[key]
