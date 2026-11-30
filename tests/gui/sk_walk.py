"""Shared clicks and checks for the 0.18 sketch walks: a sketch on XY, clicks as a person clicks, and the checks every
step must pass (relations held, nothing of no size, Undo takes the step back whole, a point pulled keeps them)."""
import math
import os

import harness
import FreeCAD as App
import FreeCADGui as Gui
from PySide6.QtTest import QTest
from incad.qt import QtCore, QtWidgets
from incad.core import commands, document, log, prefs
from incad.ui import shell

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


def click(x, y, mods=Q.NoModifier):
    QTest.mouseMove(lay(), at(x, y))
    harness.pump(100)
    QTest.mouseClick(lay(), Q.LeftButton, mods, at(x, y))
    harness.pump(200)


def dclick(x, y):
    QTest.mouseMove(lay(), at(x, y))
    harness.pump(100)
    QTest.mouseDClick(lay(), Q.LeftButton, Q.NoModifier, at(x, y))
    harness.pump(300)


def key(k, w=None):
    QTest.keyClick(w or QtWidgets.QApplication.focusWidget() or lay(), k)
    harness.pump(200)


def done():
    for _ in range(2):
        key(Q.Key_Escape)


def typed(text):
    box = lay().box_dim
    box.selectAll()
    QTest.keyClicks(box, text)
    QTest.keyClick(box, Q.Key_Return)
    harness.pump(500)


def drag(a, b, steps=6):
    v = lay()
    QTest.mouseMove(v, at(*a))
    harness.pump(80)
    QTest.mousePress(v, Q.LeftButton, Q.NoModifier, at(*a))
    for s in range(1, steps + 1):
        QTest.mouseMove(v, at(a[0] + (b[0] - a[0]) * s / steps, a[1] + (b[1] - a[1]) * s / steps))
        harness.pump(30)
    QTest.mouseRelease(v, Q.LeftButton, Q.NoModifier, at(*b))
    harness.pump(300)


def answer(button_text, ms=400):
    """The next window that asks (a QMessageBox run with exec) is answered with this button."""
    def go():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is None:
            QtCore.QTimer.singleShot(200, go)
            return
        ST["asked"] = w.findChild(QtWidgets.QLabel).text() if w.findChild(QtWidgets.QLabel) else w.windowTitle()
        trace("asked:", w.windowTitle(), ST["asked"])
        for b in w.findChildren(QtWidgets.QAbstractButton):
            if b.text().replace("&", "") == button_text:
                b.click()
                return
        w.reject()
    QtCore.QTimer.singleShot(ms, go)


def dist(a, b):
    return math.hypot(a.x() - b.x(), a.y() - b.y())


def own(kind):
    v = lay()
    shapes = v.lines if kind == "line" else v.arcs
    return [i for i in range(len(shapes)) if not v.is_projected((kind, i))]


def state():
    v = lay()
    return dict(lines=len(v.lines), arcs=len(v.arcs), ells=len(v.ells), spls=len(v.spls), pts=len(v.pts),
                ties=len(v.ties), rels=sum(1 for r in v.relations if r[1] is not None))


def coords():
    return [(p.x(), p.y()) for p in lay().pts]


def problems():
    """What is wrong with the sketch as it stands: relations not met, a line or circle of no size, a line twice."""
    from prostocad import sketch_solve as sk
    v = lay()
    bad = []
    if not sk.holds(coords(), v._rels(), 1e-6):
        bad.append("relations not met")
    seen = set()
    for i, (a, b) in enumerate(v.lines):
        if a >= len(v.pts) or b >= len(v.pts):
            bad.append("line %d: no point" % i)
            continue
        if dist(v.pts[a], v.pts[b]) < 1e-6:
            bad.append("line %d of no length" % i)
        k = frozenset((a, b))
        if k in seen:
            bad.append("line %d twice" % i)
        seen.add(k)
    for i, (c, a, b) in enumerate(v.arcs):
        if dist(v.pts[c], v.pts[a]) < 1e-6:
            bad.append("arc %d of no radius" % i)
        if a != b and dist(v.pts[a], v.pts[b]) < 1e-9:
            bad.append("arc %d of no sweep" % i)
    return bad


def ok(what):
    bad = problems()
    trace(what, "->", state(), bad or "fine")
    trace("   pts", [(round(x, 3), round(y, 3)) for x, y in coords()][:12], "lines", lay().lines[:6], "rels", lay().relations[:8])
    assert not bad, "%s: %s" % (what, bad)


def undo_redo_whole(before, what, undos=1):
    """Undo takes the last step back whole (a chain: one Undo a line), Redo puts it again."""
    after = state()
    for _ in range(undos):
        run("edit.undo", 300)
    back = state()
    assert back == before, "%s: Undo left %s, was %s" % (what, back, before)
    for _ in range(undos):
        run("edit.redo", 300)
    again = state()
    assert again == after, "%s: Redo gave %s, was %s" % (what, again, after)
    ok(what + " after Undo/Redo")


def pull_each(points, what, by=(3, 2)):
    """Each point pulled a little: the relations still met (or nothing moved: a fixed one)."""
    for x, y in points:
        was = coords()
        drag((x, y), (x + by[0], y + by[1]))
        moved = coords() != was
        trace("pulled", (x, y), "moved" if moved else "NOT MOVED")
        ok("%s, pulled at (%.1f, %.1f)" % (what, x, y))
        if moved:
            run("edit.undo", 250)
            assert coords() == was, "%s: Undo after a pull did not put the points back" % what


def start(box=(-10, -10, 210, 130)):
    prefs.set_remember_new_choice(True)
    prefs.set_default_units("mm")
    Gui.activateWorkbench("InCadWorkbench")
    harness.pump(1000)
    run("file.new", 1000)
    xy = next(o for o in body().Origin.OriginFeatures if o.Role == "XY_Plane")
    ST["sk"] = shell.instance().sketches._create(xy, "")
    harness.pump(2500)
    lay().prompt.connect(lambda t: (ST.__setitem__("last_prompt", t), trace("prompt", t)))
    log._was = log._reporter
    log._reporter = lambda level, msg: (SAID.append((level, msg)), trace("said", level, msg))
    ses()._fit_box(App.BoundBox(box[0], box[1], 0, box[2], box[3], 0))
    harness.pump(400)


def finish_and_reopen(what="the sketch"):
    v = lay()
    shapes = (len(v.lines), len(v.arcs), len(v.ells), len(v.spls))
    SAID.clear()
    run("sketch.finish", 2500)
    assert ses() is None, "the sketch stays open"
    bad = [m for lv, m in SAID if lv in ("warning", "error")]
    assert not bad, bad
    shell.instance().sketches.edit(ST["sk"])
    harness.pump(2500)
    v = lay()
    again = (len(v.lines), len(v.arcs), len(v.ells), len(v.spls))
    assert again == shapes, "%s opened again: %s, was %s" % (what, again, shapes)
    ok(what + " opened again")


def cleanup():
    log._reporter = getattr(log, "_was", log._reporter)
    for name in list(App.listDocuments()):
        App.closeDocument(name)
        harness.pump(300)
