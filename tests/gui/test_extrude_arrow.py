"""Extrude's arrow, as in ProstoCAD (the user, 2026-12-11): while the window is open an arrow stands at the end of the
extrusion, along it; moving it sets Distance (whole mm), the preview follows; To / Through All: no arrow."""
import os
import sys

sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests", "gui"))
sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests"))
import harness  # noqa: E402
import FreeCAD as App  # noqa: E402
import FreeCADGui as Gui  # noqa: E402
from incad.core import commands, document, prefs  # noqa: E402
from incad.ui import shell  # noqa: E402
import headless.util as util  # noqa: E402

ST = {}


def s():
    return shell.instance()


def doc():
    return App.ActiveDocument


def test_0_a_sketch():
    prefs.set_remember_new_choice(True)
    prefs.set_default_units("mm")
    Gui.activateWorkbench("InCadWorkbench")
    harness.pump(1000)
    commands.REGISTRY.run("file.new")
    harness.pump(800)
    body = document.primary_body(doc())
    ST["sk"] = util.add_rect_sketch(body, 20, 10, "Base")
    doc().recompute()
    harness.pump(300)


def test_1_the_arrow_stands_at_the_end():
    from incad.ui.feature_arrows import ExtrudeArrow
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc().Name, ST["sk"].Name)
    commands.REGISTRY.run("feature.extrude")
    harness.pump(1500)
    arrow = s()._overlay
    assert isinstance(arrow, ExtrudeArrow), arrow
    at = arrow._place()
    assert at is not None, "no place for the arrow"
    tip, d = at
    f = s().feature_session.feature
    from incad.features.extrude import _pad_of
    length = _pad_of(f).Length.Value
    assert abs(tip.z - length) < 1e-6 and abs(d.z - 1) < 1e-9, (tip, d, length)
    ST["arrow"] = arrow


def test_2_the_distance_follows_the_arrow():
    arrow = ST["arrow"]
    dialog = s().feature_session.dialog
    dialog.set_values({"distance": "17 mm"})  # what a drag does: the window's distance, then a preview
    s().feature_session._changed(dialog.values())
    harness.pump(1500)
    arrow.refresh()
    tip, _d = arrow._place()
    assert abs(tip.z - 17) < 1e-6, tip


def test_3_through_all_has_no_arrow():
    dialog = s().feature_session.dialog
    dialog.field("extent").button("through_all").click()
    harness.pump(1500)
    assert ST["arrow"]._place() is None
    s().feature_session.cancel()
    harness.pump(500)


harness.run([test_0_a_sketch, test_1_the_arrow_stands_at_the_end, test_2_the_distance_follows_the_arrow,
             test_3_through_all_has_no_arrow])
