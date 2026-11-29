"""0.18.5: the new program's sketch fixes that the 0.18 sketch had lost, and Zoom Selection.
Polygon's window changes the polygon just drawn (Sides, Circle, Diameter, Angle; one Undo); Rotate turns what was
chosen, no copy left behind; a slot's end centre pulled keeps the other end near; Horizontal with Snap to Grid puts the
free coordinate on the grid; a dimension set by a formula reads "fx"; Esc in Rectangle says the Rectangle's own first
step; Zoom Selection takes in a hidden sketch and says so when nothing is chosen; the cube's menu carries it."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests", "gui"))
sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests"))
import harness  # noqa: E402
import FreeCAD as App  # noqa: E402
import FreeCADGui as Gui  # noqa: E402
from incad.qt import QtCore, QtWidgets  # noqa: E402
from incad.core import commands, document, log, prefs  # noqa: E402
from incad.ui import shell  # noqa: E402
import headless.util as util  # noqa: E402

P = QtCore.QPointF
Q = QtCore.Qt
ST = {}
_TRACE = os.environ.get("INNCAD_TRACE")


def trace(*a):
    if _TRACE:
        with open(_TRACE, "a") as f:
            f.write(" ".join(str(x) for x in a) + "\n")


def doc():
    return App.ActiveDocument


def ses():
    from incad.sketch_next import session
    return session.current()


def lay():
    return ses().layer


def run(cmd, ms=600):
    r = commands.REGISTRY.run(cmd)
    harness.pump(ms)
    return r


def at(x, y):
    s = lay().to_screen(P(x, y))
    return QtCore.QPoint(round(s.x()), round(s.y()))


def move(x, y):
    from PySide6.QtTest import QTest
    QTest.mouseMove(lay(), at(x, y))
    harness.pump(20)


def click(x, y):
    trace("click", x, y)
    from PySide6.QtTest import QTest
    move(x, y)
    QTest.mouseClick(lay(), Q.LeftButton, Q.NoModifier, at(x, y))
    harness.pump(30)


def pull(x0, y0, x1, y1, way=4):
    from PySide6.QtTest import QTest
    move(x0, y0)
    QTest.mousePress(lay(), Q.LeftButton, Q.NoModifier, at(x0, y0))
    harness.pump(20)
    for k in range(1, way + 1):
        move(x0 + (x1 - x0) * k / way, y0 + (y1 - y0) * k / way)
    QTest.mouseRelease(lay(), Q.LeftButton, Q.NoModifier, at(x1, y1))
    harness.pump(30)


def clear():
    v = lay()
    v.stop_tool()
    for name in ("pts", "lines", "arcs", "ells", "ell_constr", "steps", "ties", "relations", "constr", "arc_constr",
                 "spls", "spl_constr", "spl_comb"):
        getattr(v, name)[:] = []
    v._clear_choice()
    v.just_done = False
    v.snap_grid = "Off"
    v._refresh()
    harness.pump(50)


def test_0_part_and_sketch():
    trace("test_0_part_and_sketch")
    prefs.set_remember_new_choice(True)
    prefs.set_default_units("mm")
    Gui.activateWorkbench("InCadWorkbench")
    harness.pump(1000)
    commands.REGISTRY.run("file.new")
    harness.pump(800)
    body = document.primary_body(doc())
    sk = util.add_rect_sketch(body, 80, 60, "Base")
    pad = util.add_pad(body, sk, 5)
    doc().recompute()
    harness.pump(500)
    top = [i + 1 for i, f in enumerate(pad.Shape.Faces) if abs(f.CenterOfMass.z - 5) < 1e-6][0]
    shell.instance().sketches._create(pad, "Face%d" % top)
    harness.pump(1500)
    assert ses() is not None
    ST["base"] = sk.Name


def test_1_polygon_window_changes_the_one_drawn():
    trace("test_1_polygon_window_changes_the_one_drawn")
    clear()
    v = lay()
    v.poly_sides, v.poly_in = 6, True
    run("sketch.polygon", 300)
    w = ses().feature
    assert w is not None and w.name == "Polygon", "no Polygon window"
    click(40, 30)
    click(46, 30)
    assert len(v.lines) == 6, "a hexagon first: %d" % len(v.lines)
    n_steps = len(v.steps)
    c0 = (v.pts[v.arcs[0][0]].x(), v.pts[v.arcs[0][0]].y())
    w.field("sides").setValue(8)
    harness.pump(50)
    assert len(v.lines) == 8, "Sides 8: the drawn one has %d sides" % len(v.lines)
    w.field("diameter").setValue(10)
    harness.pump(50)
    ic, rim = v.arcs[0][:2]
    r = math.dist((v.pts[ic].x(), v.pts[ic].y()), (v.pts[rim].x(), v.pts[rim].y()))
    assert abs(r - 5) < 1e-6, "Diameter 10: radius %.4f" % r
    w.field("turn").setValue(30)
    harness.pump(50)
    d = v.pts[rim] - v.pts[ic]
    assert abs(math.degrees(math.atan2(d.y(), d.x())) - 30) < 1e-6, "Angle 30"
    assert math.dist((v.pts[ic].x(), v.pts[ic].y()), c0) < 1e-6, "the centre stays"
    assert len(v.lines) == 8 and len(v.steps) == n_steps + 1, "one step for the window's changes: %d" % (len(v.steps) - n_steps)
    v.undo()
    harness.pump(50)
    assert len(v.lines) == 6, "Undo: the polygon as drawn, %d sides" % len(v.lines)
    v.stop_tool()
    harness.pump(100)


def test_2_rotate_turns_what_was_chosen():
    trace("test_2_rotate_turns_what_was_chosen")
    clear()
    v = lay()
    v.pts += [P(10, 10), P(20, 10)]
    v.lines.append((0, 1))
    v.constr.append(False)
    v._refresh()
    v.sel_lines = {0}
    v.start_rotate()
    r = v.rotating
    if r["clip"] is None:
        v._rot_take()
    r["pivot"] = P(10, 10)
    r["angle"] = math.pi / 2
    v._rot_finish()
    harness.pump(50)
    assert len(v.lines) == 1, "Rotate left %d lines (a copy and the original?)" % len(v.lines)
    a, b = (v.pts[k] for k in v.lines[0])
    ends = sorted([(round(a.x(), 6), round(a.y(), 6)), (round(b.x(), 6), round(b.y(), 6))])
    assert ends == [(10.0, 10.0), (10.0, 20.0)], ends


def test_3_slot_end_pulled():
    trace("test_3_slot_end_pulled")
    clear()
    v = lay()
    v.start_rect("slot_c2c")
    click(30, 30)
    click(60, 30)
    click(45, 35)
    v.stop_tool()
    v.just_done = False
    harness.pump(50)
    assert len(v.arcs) == 2, "no slot: %d arcs" % len(v.arcs)
    pull(30, 30, 20, 40)
    c = [(v.pts[v.arcs[k][0]].x(), v.pts[v.arcs[k][0]].y()) for k in (0, 1)]
    far = max(c, key=lambda q: math.dist(q, (20, 40)))
    assert math.dist(far, (60, 40)) < 1.0, "the other centre went to %s" % (far,)


def test_4_horizontal_and_grid():
    trace("test_4_horizontal_and_grid")
    clear()
    v = lay()
    v.snap_grid = "Magnet"
    step = v._grid_step()
    n = len(v.pts)
    v.start_line(single=True)
    y = 3 * step
    click(-4 * step + 0.012 * step, y + 0.02 * step)
    click(4 * step - 0.027 * step, y - 0.03 * step)
    v.stop_tool()
    v.just_done = False
    got = [(round(p.x() / step, 4), round(p.y() / step, 4)) for p in v.pts[n:]]
    v.snap_grid = "Off"
    assert got == [(-4.0, 3.0), (4.0, 3.0)], "the line on the grid: %s (grid %g)" % (got, step)


def test_5_formula_dimension_says_fx():
    trace("test_5_formula_dimension_says_fx")
    v = lay()
    t = dict(kind="dim_len", pts=[0, 1], ref=10.0, off=2.0, name="d1", expr="w*2")
    try:
        text = v._dim_text(t)
    except Exception:
        clear()
        v.pts += [P(0, 0), P(10, 0)]
        v.lines.append((0, 1))
        v.constr.append(False)
        text = v._dim_text(t)
    assert text.startswith("fx"), text


def test_6_esc_in_rectangle_says_its_first_step():
    trace("test_6_esc_in_rectangle_says_its_first_step")
    clear()
    v = lay()
    said = []
    v.prompt.connect(said.append)
    run("sketch.rectangle", 200) if commands.REGISTRY.has("sketch.rectangle") else v.start_rect("rect")
    click(10, 10)
    said.clear()
    from PySide6.QtTest import QTest
    QTest.keyClick(v, Q.Key_Escape)
    harness.pump(50)
    v.prompt.disconnect(said.append)
    assert said and "line starts" not in said[-1] and said[-1].startswith(v._tool_name()), said
    v.stop_tool()


def test_7_cube_menu_and_zoom_selection():
    trace("test_7_cube_menu_and_zoom_selection")
    run("sketch.cancel", 1200) if commands.REGISTRY.has("sketch.cancel") else ses().cancel()
    harness.pump(800)
    inst = shell.instance()
    inst._hook_cube_menu()
    menus = Gui.getMainWindow().findChildren(QtWidgets.QMenu, "NaviCube_Menu")
    assert menus, "no cube menu"
    names = [a.objectName() for a in menus[0].actions()]
    assert "InCadFitSelection" in names and "Std_ViewFitSelection" not in names, names
    said = []
    was = log._reporter
    log._reporter = lambda level, msg: said.append(msg)
    try:
        Gui.Selection.clearSelection()
        inst.zoom_selection()
    finally:
        log._reporter = was
    assert any("Select" in m for m in said), said
    view = Gui.ActiveDocument.ActiveView
    sk = doc().getObject(ST["base"])
    sk.ViewObject.Visibility = False  # a hidden sketch, as a row of the tree picks it
    harness.pump(100)
    Gui.SendMsgToActiveView("ViewFit")
    harness.pump(200)
    before = view.getCamera()
    Gui.Selection.addSelection(doc().Name, sk.Name)
    inst.zoom_selection()
    harness.pump(200)
    assert view.getCamera() != before, "Zoom Selection on the hidden sketch did nothing"
    Gui.Selection.clearSelection()


def test_9_cleanup():
    for name in list(App.listDocuments()):
        App.closeDocument(name)
        harness.pump(300)


harness.run([test_0_part_and_sketch, test_1_polygon_window_changes_the_one_drawn, test_2_rotate_turns_what_was_chosen,
             test_3_slot_end_pulled, test_4_horizontal_and_grid, test_5_formula_dimension_says_fx,
             test_6_esc_in_rectangle_says_its_first_step, test_7_cube_menu_and_zoom_selection, test_9_cleanup])
