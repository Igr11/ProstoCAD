"""Thread ▸ Saved thread (the user: custom threads kept by name, not looked up from nothing): saved on a shaft, chosen
in a hole of the next part (Cut into there, and why), Rename, Replace, Delete, Save for the next part, Apply +, Undo."""
import os
import sys

sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests", "gui"))
sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests"))
import harness  # noqa: E402
import FreeCAD as App  # noqa: E402
import FreeCADGui as Gui  # noqa: E402
import Part  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from incad.qt import QtCore  # noqa: E402
from incad.core import commands, document, prefs  # noqa: E402
from incad.features import thread  # noqa: E402
from incad.ui import kit, shell, thread_saved  # noqa: E402
import headless.util as util  # noqa: E402

NAMES, YES = [], []
kit.get_text = lambda parent, title, label, text="": (NAMES.pop(0), True) if NAMES else ("", False)
kit.yes_no = lambda parent, title, text, info="", yes="Yes", no="No", default_yes=True: YES.pop(0)


def doc():
    return App.ActiveDocument


def body():
    return document.primary_body(doc())


def dialog():
    fs = shell.instance().feature_session
    return fs.dialog if fs is not None else None


def shot(name):
    if os.environ.get("FILM_OUT"):
        dialog().grab().save(os.path.join(os.environ["FILM_OUT"], name + ".png"))


def combo(key, value):  # as chosen in the list
    b = dialog().boxes[key]
    i = b.findData(value)
    assert i >= 0, (key, value, [b.itemText(k) for k in range(b.count())])
    b.setCurrentIndex(i)
    harness.pump(400)


def items():
    b = dialog().boxes["saved"]
    return [b.itemText(i) for i in range(b.count())], b.currentText()


def click(key, value):
    dialog().tiles[key][value].click()
    harness.pump(200)


def typed(key, text):
    b = dialog().boxes[key]
    b.edit.setFocus()
    b.edit.setText(text)
    b.apply()
    harness.pump(200)


def face(radius):
    tip = body().Tip
    return next("%s:Face%d" % (tip.Name, i + 1) for i, f in enumerate(tip.Shape.Faces)
                if f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - radius) < 1e-6)


def values(*keys):
    v = dialog().values()
    return tuple(v[k] for k in keys)


def new_shaft():
    commands.REGISTRY.run("file.new")
    harness.pump(800)
    c = body().newObject("PartDesign::AdditiveCylinder", "Shaft")
    c.Radius, c.Height = 10, 12
    doc().recompute()


def new_hole():
    commands.REGISTRY.run("file.new")
    harness.pump(800)
    c = body().newObject("PartDesign::AdditiveCylinder", "Lid")
    c.Radius, c.Height = 20, 12
    sk = body().newObject("Sketcher::SketchObject", "BoreSk")
    sk.AttachmentSupport = [(util.xy_plane(body()), "")]
    sk.MapMode = "FlatFace"
    sk.addGeometry(Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 10.2))
    bore = body().newObject("PartDesign::Pocket", "Bore")
    bore.Profile, bore.Type, bore.Reversed = sk, "ThroughAll", True
    body().Tip = bore
    doc().recompute()


def window(radius):
    Gui.Selection.clearSelection()
    commands.REGISTRY.run("feature.thread")
    harness.pump(1000)
    if radius:
        dialog().set_pick("face", face(radius))
        harness.pump(3000)


def ok(button="ok_button"):
    QTest.mouseClick(getattr(dialog(), button), QtCore.Qt.LeftButton)
    harness.pump(4000)


def test_0_setup():
    prefs.set_remember_new_choice(True)
    prefs.set_default_units("mm")
    prefs.set_saved_threads({})
    Gui.activateWorkbench("InCadWorkbench")
    harness.pump(1000)


def test_1_saved_on_a_shaft():
    new_shaft()
    window(10)
    assert items() == (["—", "Save as…"], "—"), items()
    combo("standard", "custom")
    click("custom_profile", "semicircle")
    typed("custom_pitch", "3")
    typed("custom_depth", "0.5")
    typed("clearance", "0")
    click("hand", "left")
    click("build", "grow")
    harness.pump(3000)
    NAMES.append(" Jar  lid ")
    combo("saved", thread.SAVE_AS)
    assert items() == (["—", "Jar lid", "Save as…", "Rename…", "Delete…"], "Jar lid"), items()
    shot("saved_shaft")
    typed("custom_pitch", "2.5")
    assert items()[1] == "—", "a changed value: no longer the saved one"
    combo("saved", "t:Jar lid")
    assert values("custom_pitch", "build", "hand", "clearance") == ("3 mm", "grow", "left", "0 mm"), dialog().values()
    dialog().undo_change()
    harness.pump(300)
    assert values("custom_pitch", "saved") == ("2.5 mm", ""), "Undo: %s" % (values("custom_pitch", "saved"),)
    dialog().redo_change()
    harness.pump(3000)
    assert values("custom_pitch", "saved") == ("3 mm", "t:Jar lid"), "Redo: %s" % (values("custom_pitch", "saved"),)
    assert dialog().warn.text() != thread_saved.HOLE_NOTE
    ok()
    f = next(o for o in doc().Objects if thread.claims(o))
    assert "Invalid" not in f.State and "saved" not in thread._load(f), thread._load(f)
    assert thread.read(doc(), f)["build"] == "grow"


def test_2_in_a_hole_it_is_cut_into():
    new_hole()
    before = body().Shape.Volume
    window(10.2)
    assert values("standard", "build", "saved") == ("iso", "cut", ""), "a new thread starts as ever"
    combo("saved", "t:Jar lid")
    harness.pump(4000)
    assert values("standard", "custom_profile", "custom_pitch", "custom_depth", "hand", "build", "clearance") == \
        ("custom", "semicircle", "3 mm", "0.5 mm", "left", "cut", "0 mm"), dialog().values()
    assert dialog().tiles["build"]["cut"].isChecked() and items()[1] == "Jar lid", items()
    assert not dialog().error_text(), dialog().error_text()
    assert dialog().warn.text() == thread_saved.HOLE_NOTE and dialog().warn.isVisible(), dialog().warn.text()
    shot("saved_hole")
    click("build", "grow")
    harness.pump(4000)
    assert values("build") == ("grow",) and items()[1] == "Jar lid", "clicked by hand, it stays"
    combo("saved", "")
    combo("saved", "t:Jar lid")
    dialog().boxes["remember"].click()
    harness.pump(4000)
    ok()
    assert body().Shape.isValid() and body().Shape.Volume < before - 1, "the hole's thread is cut"
    assert prefs.thread_preset().get("build") == "grow", "Save for the next part keeps Grow onto: %s" % prefs.thread_preset()


def test_3_save_for_the_next_part_and_apply():
    new_hole()
    window(None)
    assert values("build", "custom_pitch") == ("grow", "3 mm"), dialog().values()
    dialog().set_pick("face", face(10.2))
    harness.pump(4000)
    assert values("build") == ("cut",) and dialog().warn.text() == thread_saved.HOLE_NOTE, values("build")
    dialog().set_values({"length_mode": "distance", "length": "6 mm"})
    dialog()._emit()
    harness.pump(3000)
    ok("apply_button")
    assert values("build", "face") == ("grow", ""), "Apply +: the next face decides again: %s" % (values("build", "face"),)
    dialog().cancel_button.click()
    harness.pump(800)
    prefs.set_thread_preset({})
    commands.REGISTRY.run("file.new")
    harness.pump(800)


def test_4_rename_replace_delete():
    new_shaft()
    window(10)
    combo("saved", "t:Jar lid")
    NAMES.append("Cap")
    combo("saved", thread.RENAME)
    assert items()[1] == "Cap" and [n for n, _v in prefs.saved_threads()] == ["Cap"], items()
    typed("custom_pitch", "4")
    NAMES.append("cap")
    YES.append(False)
    combo("saved", thread.SAVE_AS)
    assert dict(prefs.saved_threads())["Cap"]["custom_pitch"] == 3.0, "not replaced"
    NAMES.append("cap")
    YES.append(True)
    combo("saved", thread.SAVE_AS)
    assert [(n, v["custom_pitch"]) for n, v in prefs.saved_threads()] == [("cap", 4.0)], prefs.saved_threads()
    YES.append(True)
    combo("saved", thread.DELETE)
    assert prefs.saved_threads() == [] and items() == (["—", "Save as…"], "—"), items()
    assert values("custom_pitch") == ("4 mm",), "the window keeps its values"
    NAMES.append("A very long name for the thread of the big blue jar lid")
    combo("saved", thread.SAVE_AS)
    shot("saved_long")
    dialog().cancel_button.click()
    harness.pump(800)


def test_5_an_old_thread_edited():
    new_hole()
    prefs.set_saved_threads({"Grown": dict(prefs.saved_threads()[0][1], build="grow", custom_pitch=2.0)})
    window(10.2)
    ok()
    f = next(o for o in doc().Objects if thread.claims(o))
    shell.edit_feature(f)
    harness.pump(2000)
    assert values("standard", "saved") == ("iso", ""), dialog().values()
    combo("saved", "t:Grown")
    harness.pump(4000)
    assert values("standard", "build", "custom_pitch") == ("custom", "cut", "2 mm"), dialog().values()
    ok()
    f = next(o for o in doc().Objects if thread.claims(o))
    assert thread.read(doc(), f)["standard"] == "custom" and body().Shape.isValid()


def test_9_cleanup():
    prefs.set_saved_threads({})
    prefs.set_thread_preset({})
    for name in list(App.listDocuments()):
        App.closeDocument(name)
        harness.pump(300)


harness.run([test_0_setup, test_1_saved_on_a_shaft, test_2_in_a_hole_it_is_cut_into,
             test_3_save_for_the_next_part_and_apply, test_4_rename_replace_delete, test_5_an_old_thread_edited,
             test_9_cleanup])
