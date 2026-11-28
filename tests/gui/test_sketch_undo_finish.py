"""Undo right after Finish Sketch (the user, 2026-11-28: Undo emptied the sketch, then took its dimensions off one by
one in the closed sketch): the Finish is taken back and the sketch opens again as it was, its own steps with it; the
next Undo takes back its last line; Cancel puts the Finish back; Finish writes what is left."""
import os
import sys

sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests", "gui"))
sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests"))
import harness  # noqa: E402
import FreeCAD as App  # noqa: E402
import FreeCADGui as Gui  # noqa: E402
from incad.qt import QtCore  # noqa: E402
from incad.core import commands, document, prefs  # noqa: E402
from incad.ui import shell  # noqa: E402
import headless.util as util  # noqa: E402

ST = {}


def doc():
    return App.ActiveDocument


def ses():
    from incad.sketch_next import session
    return session.current()


def run(cmd, ms=1200):
    r = commands.REGISTRY.run(cmd)
    harness.pump(ms)
    return r


def draw(lay, a, b, construction=False):
    """One line, one step of the editor's own, as the Line tool leaves it."""
    i = len(lay.pts)
    lay.pts += [QtCore.QPointF(*a), QtCore.QPointF(*b)]
    lay.lines.append((i, i + 1))
    lay.constr.append(construction)
    lay.steps.append((1, 0))
    lay.changed.emit()
    harness.pump(200)


def test_0_part():
    prefs.set_remember_new_choice(True)
    prefs.set_default_units("mm")
    Gui.activateWorkbench("InCadWorkbench")
    harness.pump(1000)
    commands.REGISTRY.run("file.new")
    harness.pump(800)
    body = document.primary_body(doc())
    sk = util.add_rect_sketch(body, 20, 10, "Base")
    pad = util.add_pad(body, sk, 5)
    doc().recompute()
    harness.pump(500)
    top = [i + 1 for i, f in enumerate(pad.Shape.Faces) if abs(f.CenterOfMass.z - 5) < 1e-6][0]
    new = shell.instance().sketches._create(pad, "Face%d" % top)
    harness.pump(1500)
    assert ses() is not None and ses().sk is new and ses().fresh
    draw(ses().layer, (2, 2), (8, 2))
    draw(ses().layer, (2, 6), (8, 6))
    r = run("sketch.finish", 1500)
    assert r.ok and ses() is None
    ST["sk"] = new.Name
    assert doc().UndoNames[:1] == ["Edit Sketch"], doc().UndoNames[:3]
    assert doc().getObject(ST["sk"]).GeometryCount == 2


def test_1_undo_opens_the_sketch_as_finished():
    run("edit.undo", 1500)
    assert ses() is not None and ses().sk.Name == ST["sk"], "Undo did not open the sketch"
    assert len(ses().layer.lines) == 2, ses().layer.lines
    assert doc().getObject(ST["sk"]).GeometryCount == 0, "the Finish is not taken back"


def test_2_the_next_undo_takes_back_one_line():
    run("edit.undo")
    assert ses() is not None and len(ses().layer.lines) == 1, ses().layer.lines


def test_2b_redo_inside_then_redo_puts_the_finish_back():
    run("edit.redo")
    assert ses() is not None and len(ses().layer.lines) == 2, "Redo inside the sketch did not bring the line back"
    run("edit.redo", 1500)
    assert ses() is None, "Redo did not close the sketch"
    sk = doc().getObject(ST["sk"])
    assert sk.GeometryCount == 2 and doc().UndoNames[:1] == ["Edit Sketch"], doc().UndoNames[:3]
    run("edit.undo", 1500)
    assert ses() is not None and len(ses().layer.lines) == 2
    run("edit.undo")
    assert len(ses().layer.lines) == 1


def test_3_cancel_puts_the_finish_back():
    run("sketch.cancel", 1500)
    assert ses() is None
    sk = doc().getObject(ST["sk"])
    assert sk is not None and sk.GeometryCount == 2, "Cancel did not put the Finish back"
    assert doc().UndoNames[:1] == ["Edit Sketch"], doc().UndoNames[:3]


def test_4_finish_after_an_undo_writes_what_is_left():
    run("edit.undo", 1500)
    assert ses() is not None and len(ses().layer.lines) == 2
    run("edit.undo")
    run("sketch.finish", 1500)
    assert ses() is None and doc().getObject(ST["sk"]).GeometryCount == 1


def test_5_undo_to_the_start_takes_a_new_sketch_away():
    run("edit.undo", 1500)
    assert ses() is not None and len(ses().layer.lines) == 1
    run("edit.undo")
    assert ses() is not None and len(ses().layer.lines) == 0
    run("edit.undo", 1500)
    assert ses() is None and doc().getObject(ST["sk"]) is None, "the empty new sketch stayed"


def test_6_a_sketch_a_part_is_built_on():
    """The sketch under a pad (the user's: a Revolve on it): Undo after Finish opens it again too."""
    base = doc().getObject("Base")
    shell.instance().sketches.edit(base)
    harness.pump(1500)
    assert ses() is not None and ses().sk is base
    n = len(ses().layer.lines)
    draw(ses().layer, (3, 3), (6, 3), construction=True)  # (the pad stays whole)
    run("sketch.finish", 1500)
    assert ses() is None and doc().UndoNames[:1] == ["Edit Sketch"], doc().UndoNames[:3]
    ST["after_base"] = list(doc().UndoNames)
    run("edit.undo", 1500)
    assert ses() is not None and ses().sk is base, ("Undo did not open the sketch under the pad", doc().UndoNames[:3])
    assert len(ses().layer.lines) == n + 1
    run("edit.redo", 1500)
    assert ses() is None and doc().UndoNames[:1] == ["Edit Sketch"]


def test_7_after_a_feature_window_opened_and_cancelled():
    """Finish, then a feature window opened and cancelled (nothing made): Undo still opens the sketch."""
    from PySide6.QtTest import QTest
    steps = list(doc().UndoNames)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc().Name, "Base")
    commands.REGISTRY.run("feature.extrude")
    harness.pump(1200)
    fs = shell.instance().feature_session
    if fs is not None and fs.dialog is not None:
        QTest.mouseClick(fs.dialog.cancel_button, QtCore.Qt.LeftButton)
        harness.pump(1000)
    assert shell.instance().feature_session is None
    assert list(doc().UndoNames) == steps, ("the window left a step", steps[:3], doc().UndoNames[:3])
    run("edit.undo", 1500)
    assert ses() is not None and ses().sk.Name == "Base", ("Undo did not open the sketch", doc().UndoNames[:3])
    run("sketch.cancel", 1500)


def test_8_a_finish_that_breaks_the_pad_keeps_the_sketch():
    """A loose line in the pad's sketch (the user's Revolve: "the profile has no closed outline"): Finish keeps the
    sketch as drawn, the pad says it failed, nothing is rolled back; Undo opens the sketch again."""
    base = doc().getObject("Base")
    shell.instance().sketches.edit(base)
    harness.pump(1500)
    n = len(ses().layer.lines)
    draw(ses().layer, (3, 4), (6, 4))  # loose: the pad fails
    run("sketch.finish", 1500)
    assert ses() is None
    assert doc().UndoNames[:1] == ["Edit Sketch"], ("Finish rolled back", doc().UndoNames[:3])
    assert len([g for g in base.Geometry]) >= n + 1, "the line drawn is lost"
    assert not doc().getObject("Pad").isValid(), "the pad should fail with a loose line"
    run("edit.undo", 1500)
    assert ses() is not None and ses().sk is base and len(ses().layer.lines) == n + 1
    run("edit.undo")
    assert len(ses().layer.lines) == n
    run("sketch.finish", 1500)
    assert ses() is None and doc().getObject("Pad").isValid(), "the pad whole again"


def test_9_cleanup():
    for name in list(App.listDocuments()):
        App.closeDocument(name)
        harness.pump(300)


harness.run([test_0_part, test_1_undo_opens_the_sketch_as_finished, test_2_the_next_undo_takes_back_one_line,
             test_2b_redo_inside_then_redo_puts_the_finish_back,
             test_3_cancel_puts_the_finish_back, test_4_finish_after_an_undo_writes_what_is_left,
             test_5_undo_to_the_start_takes_a_new_sketch_away,
             test_6_a_sketch_a_part_is_built_on, test_7_after_a_feature_window_opened_and_cancelled,
             test_8_a_finish_that_breaks_the_pad_keeps_the_sketch, test_9_cleanup])
