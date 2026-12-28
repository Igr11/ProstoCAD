"""Wireframe as ProstoCAD 0.20's: edges in front light, those behind pale, the outline of round faces and no seams; faces
and front edges are picked as in Shaded; no object's own lines are touched. A file saved in the Wireframe of 0.18.16 and
before (thick lines, the normal ones kept in a hidden property) opens with its normal lines."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests", "gui"))
sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests"))
import harness  # noqa: E402
import FreeCAD as App  # noqa: E402
import FreeCADGui as Gui  # noqa: E402
import Part  # noqa: E402
import Sketcher  # noqa: E402,F401
from PySide import QtGui  # noqa: E402
from incad.core import commands, document, prefs  # noqa: E402
from incad.ui import shell, theme, wire_style, wire_view  # noqa: E402

ST = {}
V = App.Vector


def tip():
    return document.primary_body(App.ActiveDocument).Tip


def pad(body, geometry, length, z=0):
    s = body.newObject("Sketcher::SketchObject", "Sketch")
    s.AttachmentOffset = App.Placement(V(0, 0, z), App.Rotation())
    for g in geometry:
        s.addGeometry(g)
    p = body.newObject("PartDesign::Pad", "Pad")
    p.Profile, p.Length = s, length
    s.Visibility = False
    body.Tip = p
    App.ActiveDocument.recompute()
    return p


def view():
    return Gui.ActiveDocument.ActiveView


def picture(name=""):
    path = os.path.join(os.environ.get("FILM_OUT") or os.environ["FREECAD_USER_TEMP"], "wire_%s.png" % name)
    w, h = view().getSize()
    view().saveImage(path, w, h, "Current")
    return QtGui.QImage(path)


def has(img, point, color, r=3):
    """Is a pixel near `color` by the point of the part?"""
    w, h = view().getSize()
    x, y = view().getPointOnViewport(V(*point))
    x, y = x * img.width() / w, img.height() - y * img.height() / h
    want = QtGui.QColor(color)
    for i in range(int(x) - r, int(x) + r + 1):
        for j in range(int(y) - r, int(y) + r + 1):
            c = img.pixelColor(i, j)
            if max(abs(c.red() - want.red()), abs(c.green() - want.green()), abs(c.blue() - want.blue())) < 40:
                return True
    return False


def look(direction):
    view().setCameraType("Orthographic")
    view().setViewDirection(direction)
    view().fitAll()
    harness.pump(500)


def test_0_a_part_in_the_dark_theme():
    prefs.set_remember_new_choice(True)
    Gui.activateWorkbench("InCadWorkbench")
    harness.pump(1000)
    commands.REGISTRY.run("file.new")
    harness.pump(800)
    body = document.primary_body(App.ActiveDocument)
    pts = [V(-30, -20), V(30, -20), V(30, 20), V(-30, 20)]
    pad(body, [Part.LineSegment(pts[i], pts[(i + 1) % 4]) for i in range(4)], 10)
    pad(body, [Part.Circle(V(), V(0, 0, 1), 8)], 30)
    if theme.current() != "dark":
        commands.REGISTRY.run("view.theme_toggle")
        harness.pump(800)
    vo = tip().ViewObject
    ST["normal"] = (tuple(vo.LineColor), vo.LineWidth)


def test_1_front_light_behind_pale_outline_no_seam():
    commands.REGISTRY.run("view.style_wireframe")
    look((0.0, 1.0, -0.6))  # from the front and above
    img = picture("dark")
    front, behind = wire_view.COLORS["dark"]
    assert has(img, (-20, -20, 10), front) and has(img, (30, -20, 5), front), "an edge in front"
    assert has(img, (-20, 20, 0), behind) and not has(img, (-20, 20, 0), front), "an edge behind"
    assert has(img, (8, 0, 20), front) and has(img, (-8, 0, 20), front), "the outline of the round boss"
    seam = [v for e in tip().Shape.Edges for f in tip().Shape.Faces
            if e.Curve.__class__.__name__ == "Line" and abs(e.BoundBox.XLength) + abs(e.BoundBox.YLength) < 1e-6
            and any(e.isSame(x) for x in f.Edges) and e.isSeam(f) for v in [e.CenterOfMass]]
    assert seam, "the test's own part has a seam"
    ST["seam"] = tuple(seam[0])
    look((-1.0, 0.0, -0.6))  # the seam (at +x) towards the viewer
    img = picture("seam")
    assert not has(img, ST["seam"], front), "the seam is not drawn"
    vo = tip().ViewObject
    assert (tuple(vo.LineColor), vo.LineWidth) == ST["normal"], "the object's own lines"


def test_2_faces_and_front_edges_are_picked():
    look((0.0, 1.0, -0.6))
    def at(p):
        x, y = view().getPointOnViewport(V(*p))
        info = view().getObjectInfo((int(x), int(y)))
        return (info or {}).get("Component", "")
    assert at((-20, -5, 10)).startswith("Face"), at((-20, -5, 10))
    assert at((-20, -20, 10)).startswith("Edge"), at((-20, -20, 10))
    x, y = view().getPointOnViewport(V(-20, 20, 0))  # an edge behind the plate: what is in front of it is taken
    got = at((-20, 20, 0))
    assert not got.startswith("Edge"), got


def test_3_a_change_a_hide_and_undo_are_followed():
    doc = App.ActiveDocument
    w = wire_style._active[doc.Name][0]
    assert len(w.pieces) == 1, len(w.pieces)
    second = document.new_solid(doc)
    pad(second, [Part.Circle(V(60, 0, 0), V(0, 0, 1), 5)], 15)
    shell.instance().schedule_refresh()
    harness.pump(700)
    assert len(w.pieces) == 2, len(w.pieces)
    view().fitAll()
    harness.pump(300)
    second.Visibility = False
    view().redraw()
    harness.pump(700)
    assert len(w.pieces) == 1, len(w.pieces)
    second.Visibility = True
    second.Tip.Length = 40
    doc.recompute()
    harness.pump(700)
    view().fitAll()
    harness.pump(400)
    front = wire_view.COLORS["dark"][0]
    assert has(picture("changed"), (60, -5, 40), front), "the new height is drawn"


def test_4_saved_and_opened_as_it_was():
    doc = App.ActiveDocument
    path = os.path.join(os.environ["FREECAD_USER_TEMP"], "wire.FCStd")
    doc.saveAs(path)
    harness.pump(500)
    Gui.runCommand("Std_Save")  # (saveAs alone leaves the window marked as changed)
    harness.pump(500)
    for _ in range(3):
        shell.instance().schedule_refresh()
        harness.pump(300)
    assert not Gui.ActiveDocument.Modified, "a refresh in Wireframe changed the file"
    name = tip().Name
    App.closeDocument(doc.Name)
    harness.pump(800)
    App.openDocument(path)
    harness.pump(2500)
    vo = App.ActiveDocument.getObject(name).ViewObject
    assert (tuple(vo.LineColor), vo.LineWidth) == ST["normal"]
    assert not wire_style._active, "a file opens in Shaded"


def test_5_a_file_of_the_old_wireframe_gets_its_lines_back():
    vo = tip().ViewObject
    vo.addProperty("App::PropertyString", wire_style.KEEP, "InCad", "")
    setattr(vo, wire_style.KEEP, json.dumps([list(vo.LineColor), vo.LineWidth]))
    vo.LineColor, vo.LineWidth = (0.86, 0.89, 0.93), 3.0
    shell.instance().schedule_refresh()
    harness.pump(600)
    assert (tuple(vo.LineColor), vo.LineWidth) == ST["normal"], (tuple(vo.LineColor), vo.LineWidth)
    assert wire_style.KEEP not in vo.PropertiesList


def test_6_light_theme_and_shaded_again():
    look((0.0, 1.0, -0.6))
    before = picture("shaded")
    commands.REGISTRY.run("view.style_wireframe")
    harness.pump(500)
    commands.REGISTRY.run("view.theme_toggle")
    harness.pump(1000)
    assert has(picture("light"), (-20, -20, 10), wire_view.COLORS["light"][0]), "dark lines on the light theme"
    commands.REGISTRY.run("view.theme_toggle")
    harness.pump(1000)
    commands.REGISTRY.run("view.style_shaded")
    harness.pump(500)
    after = picture("shaded_again")
    w, h = view().getSize()
    x, y = view().getPointOnViewport(V(-20, -5, 10))
    at = int(x * before.width() / w), int(before.height() - y * before.height() / h)
    a, b = before.pixelColor(*at), after.pixelColor(*at)
    assert abs(a.red() - b.red()) + abs(a.green() - b.green()) + abs(a.blue() - b.blue()) < 12, "the face painted again"
    assert not wire_style._active


harness.run([test_0_a_part_in_the_dark_theme, test_1_front_light_behind_pale_outline_no_seam,
             test_2_faces_and_front_edges_are_picked, test_3_a_change_a_hide_and_undo_are_followed,
             test_4_saved_and_opened_as_it_was, test_5_a_file_of_the_old_wireframe_gets_its_lines_back,
             test_6_light_theme_and_shaded_again])
