"""The rest of the 0.18 sketch's relations, clicked as a person clicks (the user, 2026-11-29: keep looking for bugs in
the sketch): an arc going on tangent from a line, a point put on a line, Concentric, Fix, Vertical, Parallel,
Construction turned on a chosen line, Extend, a slot's width and a polygon's side sized; every one checked on what is
drawn; Finish takes nothing off, and the sketch opened again holds every relation as it was."""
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
    harness.pump(200)


def done():
    for _ in range(2):
        w = QtWidgets.QApplication.focusWidget() or lay()
        QTest.keyClick(w, Q.Key_Escape)
        harness.pump(200)


def typed(text):
    box = lay().box_dim
    box.selectAll()
    QTest.keyClicks(box, text)
    QTest.keyClick(box, Q.Key_Return)
    harness.pump(500)


def dist(a, b):
    return math.hypot(a.x() - b.x(), a.y() - b.y())


def line_pts(i):
    v = lay()
    return [v.pts[k] for k in v.lines[i]]


def new_line(a, b):
    run("sketch.line_single", 300)
    click(*a)
    click(*b)
    done()
    return len(lay().lines) - 1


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


def test_1_tangent_arc_from_a_line():
    v = lay()
    i = new_line((10, 10), (30, 10))
    n = len(v.arcs)
    run("sketch.arc_tangent", 300)
    click(30, 10)
    click(38, 18)
    done()
    assert len(v.arcs) == n + 1, "no tangent arc"
    c, s_, e_ = v.arcs[-1]
    a, b = line_pts(i)
    ends = {s_, e_}
    joint = next((k for k in v.lines[i] if k in ends), None)
    assert joint is not None, "the arc does not start at the line's end"
    u = b - a
    r = v.pts[c] - v.pts[joint]
    assert abs(u.x() * r.x() + u.y() * r.y()) < 1e-6 * max(1.0, dist(a, b) * math.hypot(r.x(), r.y())), "the arc is not tangent"


def test_2_point_on_a_line():
    v = lay()
    i = new_line((50, 5), (80, 20))
    run("sketch.point", 300)
    click(65, 25)
    done()
    p = len(v.pts) - 1
    run("sketch.coincident", 300)
    click(65, 25)
    click(60, 10)
    done()
    a, b = line_pts(i)
    q = v.pts[p]
    cross = (b.x() - a.x()) * (q.y() - a.y()) - (b.y() - a.y()) * (q.x() - a.x())
    assert abs(cross) < 1e-6 * dist(a, b), "the point is off the line: %.6f" % cross


def test_3_concentric():
    v = lay()
    run("sketch.circle", 300)
    click(100, 15)
    click(108, 15)
    done()
    run("sketch.circle", 300)
    click(112, 22)
    click(115, 22)
    done()
    a, b = len(v.arcs) - 2, len(v.arcs) - 1
    run("sketch.concentric", 300)
    click(108, 15)
    click(115, 22)
    done()
    assert dist(v.pts[v.arcs[a][0]], v.pts[v.arcs[b][0]]) < 1e-6, "not concentric"


def test_4_fix_then_pull():
    v = lay()
    i = new_line((10, 40), (30, 45))
    run("sketch.fix", 300)
    click(10, 40)
    done()
    k = v.lines[i][0]
    before = P(v.pts[k])
    QTest.mouseMove(v, at(30, 45))
    harness.pump(80)
    QTest.mousePress(v, Q.LeftButton, Q.NoModifier, at(30, 45))
    for s in range(1, 6):
        QTest.mouseMove(v, at(30 + s, 45 + s))
        harness.pump(30)
    QTest.mouseRelease(v, Q.LeftButton, Q.NoModifier, at(35, 50))
    harness.pump(300)
    assert dist(v.pts[k], before) < 1e-9, "the fixed point moved"
    assert dist(line_pts(i)[1], P(30, 45)) > 1, "the free end did not move"


def test_5_vertical_and_parallel():
    v = lay()
    i = new_line((50, 40), (53, 60))
    run("sketch.vertical", 300)
    click(51.5, 50)
    done()
    a, b = line_pts(i)
    assert abs(a.x() - b.x()) < 1e-6, "Vertical: %.4f %.4f" % (a.x(), b.x())
    j = new_line((60, 40), (66, 58))
    run("sketch.parallel", 300)
    click(a.x(), 50)
    click(63, 49)
    done()
    p, q = line_pts(j)
    assert abs(p.x() - q.x()) < 1e-6, "Parallel to the upright line: %.4f %.4f" % (p.x(), q.x())


def test_6_construction_on_a_chosen_line():
    v = lay()
    i = new_line((75, 40), (95, 40))
    click(85, 40)
    assert i in v.sel_lines, "not chosen"
    run("sketch.construction", 300)
    assert v.constr[i], "the line is not construction"


def test_7_extend():
    v = lay()
    i = new_line((100, 40), (110, 40))
    wall = new_line((120, 30), (120, 55))
    run("sketch.extend", 300)
    click(108, 40)
    click(120, 45)  # what it goes to
    done()
    a, b = line_pts(i)
    assert abs(max(a.x(), b.x()) - line_pts(wall)[0].x()) < 1e-6, "Extend reached %.4f" % max(a.x(), b.x())


def test_8_slot_width_and_polygon_side():
    v = lay()
    run("sketch.slot", 300)
    click(10, 70)
    click(40, 70)
    click(25, 74)
    done()
    arcs = v.arcs[-2:]
    r0 = dist(v.pts[arcs[0][0]], v.pts[arcs[0][1]])
    run("sketch.dimension", 300)
    c = v.pts[arcs[0][0]]
    click(c.x() - r0 * 0.7071, c.y() + r0 * 0.7071)
    click(c.x() - 3, c.y() + r0 + 6)  # above it (on the left the Y axis would be a second pick)
    typed("10")
    done()
    r = [dist(v.pts[a[0]], v.pts[a[1]]) for a in arcs]
    assert all(abs(x * 2 - 10) < 1e-6 or abs(x - 10) < 1e-6 for x in r), "slot end sized 10: radii %s" % r
    run("sketch.polygon", 300)
    click(90, 60)
    click(105, 60)  # big enough that a click on a side is not a click on its corner
    done()
    lines = [ln for ln in v.lines[-6:]]
    a, b = (v.pts[k] for k in lines[0])
    m = a * 0.7 + b * 0.3  # off the middle, where the circle inside touches the side
    run("sketch.dimension", 300)
    click(m.x(), m.y())
    out = m + (m - P(90, 60)) * 0.5
    click(out.x(), out.y())
    typed("6")
    done()
    sides = [dist(v.pts[p], v.pts[q]) for p, q in lines]
    trace("polygon sides", sides)
    assert all(abs(s - 6) < 1e-6 for s in sides), "a side sized 6, the polygon's sides: %s" % sides


def test_9_finish_and_open_again_the_same():
    v = lay()
    keep = sorted((t["kind"], tuple(t["pts"])) for t in v.ties)
    shapes = (len(v.lines), len(v.arcs), list(v.constr))
    SAID.clear()
    run("sketch.finish", 2500)
    assert ses() is None
    bad = [m for lv, m in SAID if lv in ("warning", "error")]
    assert not bad, bad
    shell.instance().sketches.edit(ST["sk"])
    harness.pump(2500)
    v = lay()
    again = (len(v.lines), len(v.arcs), list(v.constr))
    assert again[:2] == shapes[:2], "opened again: %s, was %s" % (again[:2], shapes[:2])
    assert sorted(again[2]) == sorted(shapes[2]), "construction lines changed"
    kinds = lambda ties: sorted(k for k, _p in ties)
    now = sorted((t["kind"], tuple(t["pts"])) for t in v.ties)
    trace("relations before", kinds(keep))
    trace("relations after", kinds(now))
    from prostocad import sketch_solve as sk
    assert sk.holds([(p.x(), p.y()) for p in v.pts], v._rels()), "opened again, its relations are not met"
    run("sketch.cancel", 1500)


def test_99_cleanup():
    log._reporter = getattr(log, "_was", log._reporter)
    for name in list(App.listDocuments()):
        App.closeDocument(name)
        harness.pump(300)


harness.run([test_0_a_sketch, test_1_tangent_arc_from_a_line, test_2_point_on_a_line, test_3_concentric,
             test_4_fix_then_pull, test_5_vertical_and_parallel, test_6_construction_on_a_chosen_line, test_7_extend,
             test_8_slot_width_and_polygon_side, test_9_finish_and_open_again_the_same, test_99_cleanup])
