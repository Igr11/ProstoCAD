"""Assembly constraints at their edges (the user, 2026-11-30: go on with the rest): a face mated with itself, two
faces of one part, an angle of 0, 180, 360 and more, an Insert on flat faces, an offset below zero, a constraint
with a pick left out. Each is met, or refused with words and every part left where it was."""
import os
import shutil
import tempfile
import unittest

import FreeCAD as App
from incad.core import assembly, safe
from incad.features import constraints as C
from headless.test_assembly import save_part
from headless.test_constraints import edge, face, x_is, z_is

OUT = os.environ.get("INNCAD_TRACE")


def note(*a):
    if OUT:
        with open(OUT, "a", encoding="utf-8") as f:
            f.write(" ".join(str(x) for x in a) + "\n")


class BoundsAsm(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="incad_bnd_")
        _, plate = save_part(self.dir, "Plate", 40, 30, 10)
        _, block = save_part(self.dir, "Block", 10, 10, 10)
        self.doc = App.newDocument("BAsm")
        self.doc.UndoMode = 1
        assembly.make_assembly(self.doc, "mm")
        self.doc.saveAs(os.path.join(self.dir, "BAsm.FCStd"))
        self.plate = assembly.place(self.doc, plate)
        self.block = assembly.place(self.doc, block)
        self.block.Placement = App.Placement(App.Vector(50, 40, 25), App.Rotation(10, 20, 30))
        self.doc.recompute()

    def tearDown(self):
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        shutil.rmtree(self.dir, ignore_errors=True)

    def go(self, what, kind, **values):
        places = {o.Name: App.Placement(o.Placement) for o in assembly.components(self.doc)}
        n = len([j for j in assembly.joints(self.doc) if C.claims(j)])
        v = dict(kind.defaults(self.doc, None, None), **values)
        made = []
        r = safe.run_safely(what, lambda: made.append(kind.create(self.doc, None, None, v)), doc=self.doc)
        self.doc.recompute()
        moved = [o.Label for o in assembly.components(self.doc) if not o.Placement.isSame(places[o.Name], 1e-6)]
        unmet = [j.Label for j in C._unmet(self.doc)] if hasattr(C, "_unmet") else []
        note(what, "| ok" if r.ok else "| REFUSED: " + (r.error or "")[:220], "| moved", moved, "| unmet", unmet,
             "| block", self.block.Shape.BoundBox)
        with self.subTest(what):
            if r.ok:
                self.assertFalse(unmet, "%s: constraints left unmet %s" % (what, unmet))
            else:
                self.assertTrue(r.error, "%s: refused without words" % what)
                self.assertFalse(moved, "%s: refused, yet %s moved" % (what, moved))
                self.assertEqual(len([j for j in assembly.joints(self.doc) if C.claims(j)]), n,
                                 "%s: refused, yet a constraint stays" % what)
        if r.ok and made:
            self.doc.removeObject(made[0].Name)
            self.doc.recompute()
        return r

    def test_mates(self):
        top, bottom = face(self.plate, z_is(10)), face(self.block, z_is(0))
        self.go("mate the plate's top with itself", C.MATE, first=top, second=top)
        self.go("mate the plate's top with its own bottom", C.MATE, first=top, second=face(self.plate, z_is(0)))
        self.go("mate the block's bottom with its own top", C.MATE, first=bottom, second=face(self.block, z_is(10)))
        self.go("mate with the second pick left out", C.MATE, first=top, second="")
        self.go("mate with both picks left out", C.MATE, first="", second="")
        self.go("mate with offset -5 (the block half into the plate)", C.MATE, first=top, second=bottom,
                offset="-5 mm")
        self.go("mate with offset -1000", C.MATE, first=top, second=bottom, offset="-1000 mm")
        self.go("flush of the plate's top and the block's side (at right angles)", C.FLUSH, first=top,
                second=face(self.block, x_is(10)))
        self.go("mate of a face and an edge", C.MATE, first=top, second=edge(self.block, x=5, y=0, z=0))

    def test_angles(self):
        top, bottom = face(self.plate, z_is(10)), face(self.block, z_is(0))
        for a in ("0 °", "90 °", "180 °", "360 °", "-90 °", "1000 °"):
            self.go("angle %s between the plate's side and the block's side" % a, C.ANGLE,
                    first=face(self.plate, x_is(40)), second=face(self.block, x_is(10)), angle=a)
        self.go("parallel of a face with itself", C.PARALLEL, first=top, second=top)
        self.go("perpendicular of the plate's top and the block's bottom", C.PERPENDICULAR, first=top, second=bottom)

    def test_other_kinds(self):
        top, bottom = face(self.plate, z_is(10)), face(self.block, z_is(0))
        self.go("insert on two flat faces", C.INSERT, first=top, second=bottom)
        self.go("tangent of two flat faces", C.TANGENT, first=top, second=bottom)
        self.go("rigid of one element with itself", C.RIGID, first=top, second=top)
        for kind in (C.ROTATIONAL, C.SLIDER, C.CYLINDRICAL, C.BALL):
            self.go("%s of the plate's top and the block's bottom" % kind.TITLE, kind, first=top, second=bottom)

    def test_conflicts(self):
        top, bottom = face(self.plate, z_is(10)), face(self.block, z_is(0))
        j = C.MATE.create(self.doc, None, None, dict(C.MATE.defaults(self.doc, None, None), first=top,
                                                     second=bottom))
        self.doc.recompute()
        self.go("a second mate of the same faces with another offset", C.MATE, first=top, second=bottom,
                offset="3 mm")
        r = self.go("the same mate again", C.MATE, first=top, second=bottom)
        self.assertIn("already there", r.error or "", "a second copy of a Mate was made")
        r = self.go("the same mate again, its picks the other way round", C.MATE, first=bottom, second=top)
        self.assertIn("already there", r.error or "")
        self.go("flush of the same two faces", C.FLUSH, first=top, second=bottom)
        self.assertIsNotNone(self.doc.getObject(j.Name))


if __name__ == "__main__":
    unittest.main()
