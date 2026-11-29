"""Every drawing tool of the 0.18 sketch, clicked as a person clicks, each in a place of its own; constraints and sizes on
what was drawn; Finish says nothing was taken off; the sketch opened again holds the same (the user, 2026-11-29: every
sketch ran into a bug at once)."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests", "gui"))
sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests"))
import harness  # noqa: E402
import FreeCAD as App  # noqa: E402
import FreeCADGui as Gui  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from incad.qt import QtCore  # noqa: E402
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


def key(k):
    QTest.keyClick(lay(), k)
    harness.pump(200)


def done():
    key(Q.Key_Escape)
    key(Q.Key_Escape)


def counts():
    v = lay()
    own = lambda kind, shapes: sum(1 for i in range(len(shapes)) if not v.is_projected((kind, i)))
    return dict(lines=own("line", v.lines), arcs=own("arc", v.arcs), ells=len(v.ells), spls=len(v.spls),
                pts=len(v.pts), ties=len(v.ties))


def grew(before, **want):
    now = counts()
    for k, n in want.items():
        assert now[k] - before[k] >= n, "%s: %d more, wanted %d (%s)" % (k, now[k] - before[k], n, ST.get("last_prompt"))
    return now


def tool(cmd, clicks, **want):
    run(cmd, 300)
    before = counts()
    for x, y in clicks:
        click(x, y)
    done()
    return grew(before, **want)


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
    lay().prompt.connect(lambda t: (ST.__setitem__("last_prompt", t), trace("prompt", t)))
    log._was = log._reporter
    log._reporter = lambda level, msg: (SAID.append((level, msg)), trace("said", level, msg))
    v = lay()
    v.scale = v.scale  # as it opened; the tools below sit in a 200 x 120 field
    run("view.zoom_all", 300)
    ses()._fit_box(App.BoundBox(-10, -10, 0, 210, 130, 0))
    harness.pump(400)


def test_1_line_chain():
    tool("sketch.line", [(0, 0), (30, 0), (30, 20)], lines=2)


def test_2_arc_three_points():
    tool("sketch.arc", [(50, 0), (80, 0), (65, 10)], arcs=1)


def test_3_arc_centre():
    tool("sketch.arc_center", [(110, 10), (120, 10), (110, 20)], arcs=1)


def test_4_circle_three_points():
    tool("sketch.circle_3pt", [(150, 0), (170, 0), (160, 10)], arcs=1)


def test_5_rectangle_centre():
    tool("sketch.rectangle_center", [(15, 50), (25, 58)], lines=4)


def test_6_rectangle_three_points():
    tool("sketch.rectangle_3pt", [(50, 40), (75, 45), (73, 55)], lines=4)


def test_7_rounded_rectangle():
    tool("sketch.rectangle_rounded", [(100, 40), (130, 60), (103, 43)], lines=4, arcs=4)


def test_8_slot():
    tool("sketch.slot", [(150, 50), (180, 50), (165, 55)], lines=2, arcs=2)


def test_9_polygon():
    v = lay()
    run("sketch.polygon", 300)
    before = counts()
    click(20, 95)
    click(28, 95)
    done()
    grew(before, lines=3)


def test_10_ellipse():
    tool("sketch.ellipse_3pt", [(60, 90), (80, 100)], ells=1)


def test_11_spline():
    run("sketch.spline", 300)
    before = counts()
    for x, y in ((100, 85), (110, 100), (120, 88), (130, 100)):
        click(x, y)
    key(Q.Key_Return)
    done()
    grew(before, spls=1)


def test_12_point():
    tool("sketch.point", [(160, 95)], pts=1)


def test_13_fillet_a_corner():
    """The line chain's corner (30, 0) rounded."""
    run("sketch.fillet", 600)
    before = counts()
    click(30, 0)
    harness.pump(400)
    key(Q.Key_Return)
    done()
    grew(before, arcs=1)


def test_14_trim():
    """A line across the 3-point rectangle's lower side; Trim takes the piece of it below."""
    tool("sketch.line_single", [(62, 30), (62, 60)], lines=1)
    run("sketch.trim", 300)
    v = lay()
    n = len(v.lines)
    click(62, 33)
    done()
    ys = sorted(min(v.pts[a].y(), v.pts[b].y()) for a, b in v.lines if abs(v.pts[a].x() - 62) < 0.5 and abs(v.pts[b].x() - 62) < 0.5)
    assert ys and ys[0] > 33, "Trim left the piece below: %s" % ys


def test_15_constraints_by_clicks():
    v = lay()
    # a slanted line made level
    run("sketch.line_single", 300)
    click(0, 110)
    click(30, 118)
    done()
    k = len(v.lines) - 1
    run("sketch.horizontal", 300)
    click(15, 114)
    done()
    a, b = (v.pts[q] for q in v.lines[k])
    assert abs(a.y() - b.y()) < 1e-6, "Horizontal: %.4f %.4f" % (a.y(), b.y())
    # perpendicular to the chain's first line... the level one made upright to the line (0,0)-(30,0)? use a new pair
    run("sketch.line_single", 300)
    click(40, 105)
    click(55, 120)
    done()
    m = len(v.lines) - 1
    run("sketch.perpendicular", 300)
    click(47.5, 112.5)
    click(15, a.y())
    done()
    p, q = (v.pts[i] for i in v.lines[m])
    a, b = (v.pts[i] for i in v.lines[k])
    dot = (p.x() - q.x()) * (a.x() - b.x()) + (p.y() - q.y()) * (a.y() - b.y())
    assert abs(dot) < 1e-6, "Perpendicular: %.6f" % dot
    # equal circles: the 3-point circle and a new one
    run("sketch.circle", 300)
    click(190, 110)
    click(193, 110)
    done()
    c_new = len(v.arcs) - 1
    run("sketch.equal", 300)
    click(193, 110)
    click(170, 0)  # the 3-point circle's rim
    done()
    r = lambda i: math.hypot(v.pts[v.arcs[i][1]].x() - v.pts[v.arcs[i][0]].x(), v.pts[v.arcs[i][1]].y() - v.pts[v.arcs[i][0]].y())
    radii = sorted(round(r(i), 6) for i in range(len(v.arcs)) if v.is_circle(i) and not v.is_projected(("arc", i)))
    assert len(set(radii)) < len(radii), "Equal: no two circles the same: %s" % radii


def test_16_size_on_a_circle():
    v = lay()
    rad = lambda i: math.hypot(v.pts[v.arcs[i][1]].x() - v.pts[v.arcs[i][0]].x(), v.pts[v.arcs[i][1]].y() - v.pts[v.arcs[i][0]].y())
    run("sketch.circle", 300)  # a circle of its own, big enough to click
    click(125, 118)
    click(133, 118)
    done()
    run("sketch.dimension", 300)
    c = len(v.arcs) - 1
    cc = v.pts[v.arcs[c][0]]
    trace("circles", [(i, round(v.pts[v.arcs[i][0]].x(), 2), round(v.pts[v.arcs[i][0]].y(), 2), round(rad(i), 3)) for i in range(len(v.arcs)) if v.is_circle(i)], "chosen", c)
    nt = len(v.ties)
    rr = math.hypot(v.pts[v.arcs[c][1]].x() - cc.x(), v.pts[v.arcs[c][1]].y() - cc.y())
    click(cc.x() + rr * 0.7071, cc.y() + rr * 0.7071)  # on the circle, away from its rim point
    click(cc.x() + rr + 6, cc.y() + 6)
    harness.pump(300)
    box = v.box_dim
    box.selectAll()
    QTest.keyClicks(box, "12")
    QTest.keyClick(box, Q.Key_Return)
    harness.pump(500)
    done()
    trace("new ties", v.ties[nt:])
    trace("circles after", [(i, round(rad(i), 3)) for i in range(len(v.arcs)) if v.is_circle(i)])
    rr = math.hypot(v.pts[v.arcs[c][1]].x() - v.pts[v.arcs[c][0]].x(), v.pts[v.arcs[c][1]].y() - v.pts[v.arcs[c][0]].y())
    assert abs(rr * 2 - 12) < 1e-6 or abs(rr - 12) < 1e-6, "the size typed 12: radius %.4f" % rr


def test_17_finish_takes_nothing_off_and_it_opens_the_same():
    ST["counts"] = counts()
    SAID.clear()
    run("sketch.finish", 2500)
    assert ses() is None, "the sketch stays open"
    assert not [m for lv, m in SAID if lv in ("warning", "error")], SAID
    sk = ST["sk"]
    assert "Invalid" not in sk.State, sk.State
    Gui.Selection.clearSelection()
    shell.instance().sketches.edit(sk) if hasattr(shell.instance().sketches, "edit") else shell.edit_feature(sk)
    harness.pump(2500)
    assert ses() is not None, "the sketch did not open again"
    again = counts()
    for k in ("lines", "arcs", "ells", "spls"):
        assert again[k] == ST["counts"][k], "opened again: %s %d, was %d" % (k, again[k], ST["counts"][k])
    run("sketch.cancel", 1500)


def test_99_cleanup():
    log._reporter = getattr(log, "_was", log._reporter)
    for name in list(App.listDocuments()):
        App.closeDocument(name)
        harness.pump(300)


harness.run([test_0_a_sketch, test_1_line_chain, test_2_arc_three_points, test_3_arc_centre, test_4_circle_three_points,
             test_5_rectangle_centre, test_6_rectangle_three_points, test_7_rounded_rectangle, test_8_slot,
             test_9_polygon, test_10_ellipse, test_11_spline, test_12_point, test_13_fillet_a_corner, test_14_trim,
             test_15_constraints_by_clicks, test_16_size_on_a_circle,
             test_17_finish_takes_nothing_off_and_it_opens_the_same, test_99_cleanup])
