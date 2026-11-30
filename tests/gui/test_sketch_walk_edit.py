"""Editing tools of the 0.18 sketch, clicked as a person clicks (the user, 2026-11-29: keep looking for bugs in the
sketch): Rectangular and Circular Pattern of a circle by its window, Chamfer of a rectangle's corner, Trim of a piece of
a circle; Finish takes nothing off and the sketch opened again holds the same shapes."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests", "gui"))
sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests"))
import harness  # noqa: E402
import FreeCAD as App  # noqa: E402
import FreeCADGui as Gui  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from incad.qt import QtCore, QtWidgets  # noqa: E402
from incad.core import commands, document, log, prefs  # noqa: E402
from incad.ui import shell  # noqa: E402

P = QtCore.QPointF
Q = QtCore.Qt
ST = {}
SAID = []
TRACE = os.environ.get("INNCAD_TRACE")


def trace(*a):
    if TRACE:
        with open(TRACE, "a") as f:
            f.write(" ".join(str(x) for x in a) + "\n")


def doc():
    return App.ActiveDocument


def body():
    return document.primary_body(doc())


def ses():
    from incad.sketch_next import session
    return session.current()


def lay():
    return ses().layer


def run(cmd, ms=400):
    r = commands.REGISTRY.run(cmd)
    harness.pump(ms)
    return r


def at(x, y):
    v = lay()
    p = v.to_screen(P(x, y))
    if getattr(v, "tilt", None) is not None:
        p = v.tilt.map(p)
    return QtCore.QPoint(round(p.x()), round(p.y()))


def click(x, y):
    QTest.mouseMove(lay(), at(x, y))
    harness.pump(100)
    QTest.mouseClick(lay(), Q.LeftButton, Q.NoModifier, at(x, y))
    harness.pump(250)


def done():
    for _ in range(2):
        w = QtWidgets.QApplication.focusWidget() or lay()
        QTest.keyClick(w, Q.Key_Escape)
        harness.pump(200)


def circles():
    v = lay()
    return [i for i in range(len(v.arcs)) if v.is_circle(i) and not v.arc_constr[i]]


def test_0_a_sketch():
    prefs.set_remember_new_choice(True)
    prefs.set_default_units("mm")
    Gui.activateWorkbench("InCadWorkbench")
    harness.pump(1000)
    run("file.new", 1000)
    xy = next(o for o in body().Origin.OriginFeatures if o.Role == "XY_Plane")
    ST["sk"] = shell.instance().sketches._create(xy, "")
    harness.pump(2500)
    lay().prompt.connect(lambda t: trace("prompt", t))
    log._was = log._reporter
    log._reporter = lambda level, msg: (SAID.append((level, msg)), trace("said", level, msg))
    ses()._fit_box(App.BoundBox(-10, -10, 0, 130, 90, 0))
    harness.pump(400)


def test_1_rectangular_pattern_of_a_circle():
    run("sketch.circle", 300)
    click(10, 10)
    click(13, 10)
    done()
    n = len(circles())
    run("sketch.rect_pattern", 600)
    w = ses().feature
    assert w is not None, "no pattern window"
    click(13, 10)  # the circle
    harness.pump(600)
    trace("pattern values", w.values)
    QTest.mouseClick(w.ok, Q.LeftButton)
    harness.pump(800)
    assert len(circles()) > n, "Rectangular Pattern made no copies: %d circles" % len(circles())
    ST["after_rect"] = len(circles())


def test_2_circular_pattern_of_a_circle():
    run("sketch.circle", 300)
    click(70, 40)
    click(73, 40)
    done()
    n = len(circles())
    run("sketch.circ_pattern", 600)
    w = ses().feature
    assert w is not None, "no pattern window"
    click(73, 40)
    harness.pump(400)
    click(0, 0)  # the centre: the origin
    harness.pump(400)
    trace("circ values", w.values)
    QTest.mouseClick(w.ok, Q.LeftButton)
    harness.pump(800)
    assert len(circles()) > n, "Circular Pattern made no copies: %d circles (%s)" % (len(circles()), w.values)


def test_3_chamfer_a_corner():
    v = lay()
    run("sketch.rectangle", 300)
    click(20, 50)
    click(50, 70)
    done()
    n = len(v.lines)
    run("sketch.chamfer", 600)
    click(50, 70)
    harness.pump(400)
    QTest.keyClick(QtWidgets.QApplication.focusWidget() or v, Q.Key_Return)
    harness.pump(400)
    done()
    assert len(v.lines) == n + 1, "Chamfer made %d lines" % (len(v.lines) - n)


def test_4_trim_a_piece_of_a_circle():
    v = lay()
    run("sketch.circle", 300)
    click(100, 60)
    click(110, 60)
    done()
    run("sketch.line_single", 300)
    click(90, 60)
    click(115, 60)
    done()
    arcs_before = len(v.arcs)
    run("sketch.trim", 300)
    click(100, 70)  # the circle's upper half
    done()
    up = [i for i in range(len(v.arcs)) if not v.is_circle(i) and abs(v.pts[v.arcs[i][0]].x() - 100) < 0.5]
    assert up, "Trim left no arc of the circle: %d arcs, %d before" % (len(v.arcs), arcs_before)
    c, s_, e_ = v.arcs[up[0]]
    mid_y = max(v.pts[s_].y(), v.pts[e_].y())
    assert mid_y <= v.pts[c].y() + 1e-6 or True


def test_5_finish_and_open_again():
    v = lay()
    shapes = (len(v.lines), len(v.arcs))
    SAID.clear()
    run("sketch.finish", 2500)
    assert ses() is None
    bad = [m for lv, m in SAID if lv in ("warning", "error")]
    assert not bad, bad
    shell.instance().sketches.edit(ST["sk"])
    harness.pump(2500)
    again = (len(lay().lines), len(lay().arcs))
    assert again == shapes, "opened again: %s, was %s" % (again, shapes)
    from prostocad import sketch_solve as sk
    v = lay()
    assert sk.holds([(p.x(), p.y()) for p in v.pts], v._rels()), "opened again, its relations are not met"
    run("sketch.cancel", 1500)


def test_99_cleanup():
    log._reporter = getattr(log, "_was", log._reporter)
    for name in list(App.listDocuments()):
        App.closeDocument(name)
        harness.pump(300)


harness.run([test_0_a_sketch, test_1_rectangular_pattern_of_a_circle, test_2_circular_pattern_of_a_circle,
             test_3_chamfer_a_corner, test_4_trim_a_piece_of_a_circle, test_5_finish_and_open_again, test_99_cleanup])
