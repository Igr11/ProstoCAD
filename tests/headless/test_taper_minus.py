"""Extrude's Taper goes below zero in the window (the outline narrows): typed, by the arrows and by the dot. The
geometry made it all along; the window's box stopped at 0."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class TaperMinusTest(unittest.TestCase):
    def setUp(self):
        from PySide6 import QtWidgets
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from incad.features import extrude
        from incad.ui import new_feature_window as nfw
        self.fw = nfw._fw()
        groups = nfw._eight("Extrude", extrude.FIELDS)
        self.field = next(f for g in groups for f in g if f.key == "taper")

    def test_the_field_is_signed(self):
        self.assertTrue(self.field.signed)

    def test_typed_arrows_and_dot_go_below_zero(self):
        box = self.fw.Value(self.field)
        box.edit.setText("-8")
        box.apply()
        self.assertAlmostEqual(box.number, -8.0)
        box._step(-1.0)
        self.assertAlmostEqual(box.number, -9.0)
        box._take(0.0, None)
        box._pulled(-15)
        self.assertLess(box.number, 0.0)


if __name__ == "__main__":
    unittest.main()
