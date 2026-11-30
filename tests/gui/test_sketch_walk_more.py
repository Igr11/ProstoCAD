"""More of the 0.18 sketch, clicked as a person clicks (the user, 2026-11-29: keep looking for bugs in the sketch).
Sizes of every kind typed in their box (a length, two points, an angle, a radius, a point from an axis); a size opened
again by a double click and changed; a formula; a line pulled; Undo and Redo; a line chosen and deleted; Offset,
Mirror, Tangent, Symmetric; Finish, Extrude, the sketch opened again and a size changed: the part follows."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests", "gui"))
sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests"))
import harness  # noqa: E402
import FreeCAD as App  # noqa: E402
import FreeCADGui as Gui  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from incad.qt import QtCore, viewport_of  # noqa: E402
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


def dialog():
    fs = shell.instance().feature_session
    return fs.dialog if fs is not None else None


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


def click(x, y, double=False):
    QTest.mouseMove(lay(), at(x, y))
    harness.pump(100)
    if double:
        QTest.mouseDClick(lay(), Q.LeftButton, Q.NoModifier, at(x, y))
    else:
        QTest.mouseClick(lay(), Q.LeftButton, Q.NoModifier, at(x, y))
    harness.pump(200)


def pull(x0, y0, x1, y1, way=6):
    v = lay()
    QTest.mouseMove(v, at(x0, y0))
    harness.pump(80)
    QTest.mousePress(v, Q.LeftButton, Q.NoModifier, at(x0, y0))
    harness.pump(50)
    for k in range(1, way + 1):
        QTest.mouseMove(v, at(x0 + (x1 - x0) * k / way, y0 + (y1 - y0) * k / way))
        harness.pump(30)
    QTest.mouseRelease(v, Q.LeftButton, Q.NoModifier, at(x1, y1))
    harness.pump(300)


def key(k, mod=Q.NoModifier):
    QTest.keyClick(lay(), k, mod)
    harness.pump(200)


def done():
    """Esc twice, where the keyboard is (a size box open takes it, as it takes a person's Esc)."""
    from incad.qt import QtWidgets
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


def measured(t):
    """What a size of a line or two points measures now."""
    v = lay()
    a, b = (v.pts[k] for k in t["pts"][:2])
    return abs(a.x() - b.x()) if t["kind"] == "dim_dx" else abs(a.y() - b.y()) if t["kind"] == "dim_dy" else dist(a, b)


def dims():
    return [t for t in lay().ties if t["kind"].startswith("dim_")]


def test_0_a_sketch():
    prefs.set_remember_new_choice(True)
    prefs.set_default_units("mm")
    Gui.activateWorkbench("InCadWorkbench")
    harness.pump(1000)
    run("file.new", 1000)
    xy = next(o for o in body().Origin.OriginFeatures if o.Role == "XY_Plane")
    ST["sk"] = shell.instance().sketches._create(xy, "")
    harness.pump(2500)
    assert ses() is not None
    lay().prompt.connect(lambda t: trace("prompt", t))
    log._was = log._reporter
    log._reporter = lambda level, msg: (SAID.append((level, msg)), trace("said", level, msg))
    ses()._fit_box(App.BoundBox(-10, -10, 0, 130, 90, 0))
    harness.pump(400)


def test_1_length_of_a_line():
    i = new_line((10, 10), (40, 13))
    run("sketch.dimension", 300)
    click(25, 11.5)
    click(27, 3)  # under a slanted line: its width, as Sketcher and the new program place it
    typed("25")
    done()
    a, b = line_pts(i)
    t = dims()[-1]
    if t["kind"] == "dim_dx":
        a, b = P(a.x(), 0), P(b.x(), 0)
    assert abs(dist(a, b) - 25) < 1e-6, "length typed 25: %.4f (%s)" % (dist(a, b), dims()[-1:] )
    ST["len_line"] = i


def test_2_two_points():
    v = lay()
    run("sketch.point", 300)
    click(60, 10)
    click(75, 18)
    done()
    p, q = len(v.pts) - 2, len(v.pts) - 1
    run("sketch.dimension", 300)
    click(60, 10)
    click(75, 18)
    harness.pump(200)
    click(70, 5)
    typed("20")
    done()
    t = dims()[-1]
    d = dist(v.pts[p], v.pts[q]) if t["kind"] == "dim_len" or t["kind"] == "dim_pp" else None
    trace("two points dim", t)
    if t["kind"] in ("dim_dx", "dim_x"):
        d = abs(v.pts[p].x() - v.pts[q].x())
    elif t["kind"] in ("dim_dy", "dim_y"):
        d = abs(v.pts[p].y() - v.pts[q].y())
    elif d is None:
        d = dist(v.pts[p], v.pts[q])
    assert abs(d - 20) < 1e-6, "two points typed 20 (%s): %.4f" % (t["kind"], d)


def test_3_angle():
    a = new_line((10, 40), (40, 40))
    b = new_line((10, 40), (35, 55))
    v = lay()
    run("sketch.dimension", 300)
    click(30, 40)
    click(25, 49)
    harness.pump(200)
    click(45, 47)
    typed("30")
    done()
    t = dims()[-1]
    p0, p1 = line_pts(a)
    q0, q1 = line_pts(b)
    ang = abs(math.degrees(math.atan2(q1.y() - q0.y(), q1.x() - q0.x()) - math.atan2(p1.y() - p0.y(), p1.x() - p0.x())))
    ang = min(ang % 180, 180 - ang % 180)
    assert t["kind"].startswith("dim_ang") and abs(ang - 30) < 1e-6, "angle typed 30 (%s): %.4f" % (t["kind"], ang)


def test_4_radius_of_an_arc():
    v = lay()
    run("sketch.arc_center", 300)
    click(80, 50)
    click(90, 50)
    click(80, 60)
    done()
    i = len(v.arcs) - 1
    c, s_ = v.arcs[i][0], v.arcs[i][1]
    r0 = dist(v.pts[c], v.pts[s_])
    mid = v.pts[c] + P(math.cos(math.pi / 4), math.sin(math.pi / 4)) * r0
    run("sketch.dimension", 300)
    click(mid.x(), mid.y())
    click(mid.x() + 6, mid.y() + 6)
    typed("7")
    done()
    r = dist(v.pts[v.arcs[i][0]], v.pts[v.arcs[i][1]])
    assert abs(r - 7) < 1e-6 or abs(2 * r - 7) < 1e-6, "radius typed 7: %.4f (%s)" % (r, dims()[-1])


def test_5_point_from_an_axis():
    v = lay()
    run("sketch.point", 300)
    click(100, 30)
    done()
    p = len(v.pts) - 1
    run("sketch.dimension", 300)
    click(100, 30)
    click(100, 0)  # the X axis
    harness.pump(200)
    click(106, 15)
    typed("35")
    done()
    t = dims()[-1]
    trace("axis dim", t)
    assert abs(abs(v.pts[p].y()) - 35) < 1e-6, "from the X axis typed 35 (%s): y %.4f" % (t["kind"], v.pts[p].y())


def test_6_a_size_opened_again_by_a_double_click():
    v = lay()
    i = ST["len_line"]
    k = next(n for n, t in enumerate(v.ties) if t["kind"].startswith("dim_") and set(t["pts"]) == set(v.lines[i]))
    ST["len_dim"] = k
    s = v._dim_text_rect(v.ties[k]).center() if hasattr(v, "_dim_text_rect") else None
    if s is None:
        a, b = line_pts(i)
        s = v.to_screen((a + b) * 0.5)
        s = QtCore.QPointF(s.x(), s.y() + 20)
    hit = v._dim_hit(s)
    trace("dim at", s, "hit", hit, "want", k)
    QTest.mouseMove(v, s.toPoint())
    harness.pump(100)
    QTest.mouseDClick(v, Q.LeftButton, Q.NoModifier, s.toPoint())
    harness.pump(400)
    typed("30")
    done()
    got = measured(v.ties[ST["len_dim"]])
    assert abs(got - 30) < 1e-6, "the size opened again and set 30: %.4f" % got


def test_7_a_line_pulled_keeps_its_size():
    v = lay()
    i = ST["len_line"]
    a, b = line_pts(i)
    m = (a + b) * 0.5
    pull(m.x(), m.y(), m.x() + 5, m.y() + 8)
    a2, b2 = line_pts(i)
    got = measured(v.ties[ST["len_dim"]])
    assert abs(got - 30) < 1e-6, "pulled, its size went to %.4f" % got
    assert dist((a2 + b2) * 0.5, m) > 1, "the line did not move"


def test_8_undo_and_redo():
    v = lay()
    i = ST["len_line"]
    before = [(p.x(), p.y()) for p in v.pts]
    a, b = line_pts(i)
    m = (a + b) * 0.5
    pull(m.x(), m.y(), m.x() - 4, m.y() - 4)
    moved = [(p.x(), p.y()) for p in v.pts]
    run("edit.undo", 300)
    back = [(p.x(), p.y()) for p in v.pts]
    assert back == before, "Undo did not take the pull back"
    run("edit.redo", 300)
    again = [(p.x(), p.y()) for p in v.pts]
    assert again == moved, "Redo did not bring the pull again"


def test_9_a_line_chosen_and_deleted():
    v = lay()
    i = new_line((10, 70), (40, 75))
    n_lines, n_ties = len(v.lines), len(v.ties)
    a, b = line_pts(i)
    m = (a + b) * 0.5
    click(m.x(), m.y())
    assert i in v.sel_lines, "the click did not choose the line: %s" % v.sel_lines
    run("edit.delete", 300)
    assert len(v.lines) == n_lines - 1, "Delete left %d lines (was %d)" % (len(v.lines), n_lines)
    for t in v.ties:
        assert all(0 <= k < len(v.pts) for k in t["pts"]), "a tie points past the points: %s" % t


def test_10_offset():
    v = lay()
    run("sketch.rectangle", 300)
    click(60, 65)
    click(80, 80)
    done()
    n = len(v.lines)
    run("sketch.offset", 400)
    click(70, 65)
    harness.pump(300)
    click(70, 62)
    harness.pump(300)
    key(Q.Key_Return)
    done()
    assert len(v.lines) >= n + 4, "Offset made %d lines" % (len(v.lines) - n)


def test_11_mirror():
    v = lay()
    i = new_line((95, 60), (105, 70))
    ax = new_line((110, 55), (110, 85))
    n = len(v.lines)
    click(100, 65)  # choose the line
    run("sketch.mirror", 400)
    click(110, 75)  # the mirror line
    harness.pump(300)
    key(Q.Key_Return)
    done()
    assert len(v.lines) == n + 1, "Mirror made %d lines" % (len(v.lines) - n)
    a, b = line_pts(len(v.lines) - 1)
    xs = sorted([round(a.x(), 3), round(b.x(), 3)])
    p, q = line_pts(i)
    mx = line_pts(ax)[0].x() * 2  # the mirror line stands where the click put it
    want = sorted([round(mx - p.x(), 3), round(mx - q.x(), 3)])
    assert max(abs(x - w) for x, w in zip(xs, want)) < 0.01, "mirrored at %s, wanted %s" % (xs, want)


def test_12_tangent_line_and_circle():
    v = lay()
    run("sketch.circle", 300)
    click(30, 90)
    click(36, 90)
    done()
    c = len(v.arcs) - 1
    i = new_line((10, 100), (50, 99))
    run("sketch.tangent", 300)
    click(30, 99.7)
    click(36, 90)
    done()
    a, b = line_pts(i)
    ctr, rim = v.pts[v.arcs[c][0]], v.pts[v.arcs[c][1]]
    r = dist(ctr, rim)
    ux, uy = b.x() - a.x(), b.y() - a.y()
    d = abs(ux * (ctr.y() - a.y()) - uy * (ctr.x() - a.x())) / math.hypot(ux, uy)
    assert abs(d - r) < 1e-6, "Tangent: the line is %.4f from the centre, radius %.4f" % (d, r)


def test_13_symmetric():
    v = lay()
    run("sketch.point", 300)
    click(60, 95)
    click(66, 101)
    done()
    p, q = len(v.pts) - 2, len(v.pts) - 1
    ax = new_line((70, 88), (70, 106))
    run("sketch.symmetric", 300)
    click(60, 95)
    click(66, 101)
    click(70, 97)
    done()
    a, b = line_pts(ax)
    mid = (v.pts[p] + v.pts[q]) * 0.5
    assert abs(mid.x() - a.x()) < 1e-6 and abs(v.pts[p].y() - v.pts[q].y()) < 1e-6, \
        "Symmetric: %s %s about x %.4f" % ((v.pts[p].x(), v.pts[p].y()), (v.pts[q].x(), v.pts[q].y()), a.x())


def test_14_finish_says_nothing():
    SAID.clear()
    run("sketch.finish", 2500)
    assert ses() is None
    bad = [m for lv, m in SAID if lv in ("warning", "error")]
    assert not bad, bad
    sk = ST["sk"]
    assert "Invalid" not in sk.State, sk.State


def test_15_the_part_follows_a_size_changed():
    """A sketch of its own: a rectangle 40 x 20, sized, extruded; opened again, its width set to 60: the part follows."""
    xy = next(o for o in body().Origin.OriginFeatures if o.Role == "XY_Plane")
    sk = shell.instance().sketches._create(xy, "")
    harness.pump(2500)
    ses()._fit_box(App.BoundBox(-10, -10, 0, 80, 40, 0))
    harness.pump(300)
    v = lay()
    run("sketch.rectangle", 300)
    click(0, 0)
    click(40, 20)
    done()
    run("sketch.dimension", 300)
    click(20, 20)
    click(20, 28)
    typed("40")
    done()
    run("sketch.finish", 2500)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc().Name, sk.Name)
    run("feature.extrude", 1500)
    d = dialog()
    harness.pump(800)
    QTest.mouseClick(d.ok_button, Q.LeftButton)
    harness.pump(1500)
    assert shell.instance().feature_session is None, d.error_text()
    pad = body().Tip
    v0 = pad.Shape.Volume
    trace("pad", pad.Name, v0, pad.Shape.BoundBox)
    shell.instance().sketches.edit(sk)
    harness.pump(2500)
    assert ses() is not None, "the sketch did not open again"
    v = lay()
    k = next(n for n, t in enumerate(v.ties) if t["kind"] in ("dim_len", "dim_dx", "dim_x") and abs(float(t["ref"]) - 40) < 1e-6)
    v._dim_open(v.ties[k])
    harness.pump(300)
    typed("60")
    done()
    run("sketch.finish", 2500)
    harness.pump(1000)
    pad = doc().getObject(pad.Name)
    trace("pad after", pad.Shape.Volume, pad.Shape.BoundBox, pad.State)
    assert "Invalid" not in pad.State, pad.State
    assert abs(pad.Shape.BoundBox.XLength - 60) < 1e-6, "the part is %.4f long, the size says 60" % pad.Shape.BoundBox.XLength


def test_99_cleanup():
    log._reporter = getattr(log, "_was", log._reporter)
    for name in list(App.listDocuments()):
        App.closeDocument(name)
        harness.pump(300)


harness.run([test_0_a_sketch, test_1_length_of_a_line, test_2_two_points, test_3_angle, test_4_radius_of_an_arc,
             test_5_point_from_an_axis, test_6_a_size_opened_again_by_a_double_click,
             test_7_a_line_pulled_keeps_its_size, test_8_undo_and_redo, test_9_a_line_chosen_and_deleted,
             test_10_offset, test_11_mirror, test_12_tangent_line_and_circle, test_13_symmetric,
             test_14_finish_says_nothing, test_15_the_part_follows_a_size_changed, test_99_cleanup])
