"""Boolean ▸ Cut with a clearance: only what of the tool really enters the base is grown; a tool resting on it cuts
nothing; the user's plates get their clearance; one that can't be made is said on the step."""
import os
import unittest

import FreeCAD as App
import Part
from incad.core import clearance_cut, document, tree
from incad.core.nodes import flatten
from incad.features import combine
from headless import util

FIXTURES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "private")  # parts kept off the repository
V = App.Vector


def solid_of(doc, shape, name, first=False):
    body = document.make_part(doc) if first else doc.addObject("PartDesign::Body", name)
    f = body.newObject("PartDesign::Feature", "Base")
    f.Shape = shape
    body.Tip = f
    doc.recompute()
    return body


class ClearanceCutTest(unittest.TestCase):
    def setUp(self):
        self.doc = util.new_doc("Cl")

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def cut(self, base, tool, clearance, apply_to="cavity"):
        self.a = solid_of(self.doc, base, "A", True)
        self.b = solid_of(self.doc, tool, "B")
        v = dict(combine.defaults(self.doc, self.a, None), base=self.a.Name, tools=self.b.Name, operation="cut",
                 clearance="%g mm" % clearance, apply_to=apply_to)
        f = combine.create(self.doc, self.a, None, v)
        self.doc.recompute()
        self.assertNotIn("Invalid", f.State)
        return f

    def row(self, f):
        return next(n for _d, n in flatten(tree.build(self.doc)) if n.name == f.Name)

    def test_a_tool_resting_on_the_base_cuts_nothing(self):
        for apply_to in ("cavity", "split"):
            f = self.cut(Part.makeBox(40, 40, 10), Part.makeBox(10, 10, 10, V(15, 15, 10)), 0.5, apply_to)
            self.assertAlmostEqual(f.Shape.Volume, 16000, places=6)
            self.assertEqual(len(f.Shape.Faces), 6)
            self.assertEqual(combine.warning(f), "")
            App.closeDocument(self.doc.Name)
            self.doc = util.new_doc("Cl")

    def test_a_foot_with_a_pin_cuts_only_the_pin(self):
        """The flat foot rests on the base, the pin under it goes in: only the pin's hole gets the clearance."""
        tool = Part.makeBox(30, 30, 5, V(5, 5, 10)).fuse(Part.makeCylinder(4, 6, V(20, 20, 4)))
        f = self.cut(Part.makeBox(40, 40, 10), tool, 0.5)
        gone = 16000 - f.Shape.Volume
        self.assertGreater(gone, 3.14159265 * 4.5 ** 2 * 6)
        self.assertLess(gone, 3.14159265 * 4.5 ** 2 * 6.5)
        inside = f.Shape.isInside
        self.assertTrue(inside(V(8, 8, 9.95), 1e-6, False))        # whole under the foot
        self.assertFalse(inside(V(24.4, 20, 7), 1e-6, False))      # the pin's side: 0.5 mm of room
        self.assertTrue(inside(V(24.6, 20, 7), 1e-6, False))
        self.assertFalse(inside(V(20, 20, 3.6), 1e-6, False))
        self.assertTrue(inside(V(20, 20, 3.4), 1e-6, False))

    def test_a_tool_wider_on_its_way_out_has_its_clearance_at_the_rim(self):
        block, d = Part.makeBox(40, 40, 10), 0.5
        cone = Part.makeCone(2, 10, 16, V(20, 20, 4))
        made, _v = clearance_cut.cutter(block, cone, d)
        self.assertAlmostEqual(cone.distToShape(block.cut(made))[0], d, places=3)
        # with a foot over the base, 0.1 mm above it, the foot still cuts nothing
        foot = cone.common(Part.makeBox(40, 40, 6.1, V(0, 0, 4))).fuse(Part.makeBox(36, 36, 5, V(2, 2, 10.1)))
        made, _v = clearance_cut.cutter(block, foot, d)
        self.assertTrue(block.cut(made).isInside(V(5, 5, 9.99), 1e-6, False))

    def test_two_pins_and_a_pin_in_a_pocket(self):
        block = Part.makeBox(40, 40, 10).cut(Part.makeBox(20, 20, 5, V(0, 0, 5)))
        pins = Part.makeCompound([Part.makeCylinder(2, 20, V(30, 30, 3)), Part.makeCylinder(2, 20, V(10, 10, 2))])
        made, _v = clearance_cut.cutter(block, pins, 0.5)
        got = block.cut(made)
        self.assertTrue(got.isValid())
        self.assertFalse(got.isInside(V(32.4, 30, 9), 1e-6, False))
        self.assertTrue(got.isInside(V(32.6, 30, 9), 1e-6, False))
        self.assertFalse(got.isInside(V(12.4, 10, 4), 1e-6, False))
        self.assertTrue(got.isInside(V(12.6, 10, 4), 1e-6, False))

    @unittest.skipUnless(os.path.exists(os.path.join(FIXTURES, "plate_a.brep")), "the private parts are not here")
    def test_the_users_plates(self):
        a = Part.read(os.path.join(FIXTURES, "plate_a.brep")).Solids[0]
        b = Part.read(os.path.join(FIXTURES, "plate_b.brep")).Solids[0]
        b.translate(V(-1, 0, 18))  # its flat base on the other's top (z = 18), its dome in it
        for d, least, most in ((0.2, 38.4, 39.0), (0.5, 56.5, 57.6)):
            made, inside = clearance_cut.cutter(a, b, d)
            self.assertAlmostEqual(inside, 28.54, places=1)
            got = a.cut(made, combine.FUZZY)
            self.assertTrue(got.isValid())
            self.assertEqual(len(got.Solids), 1)
            self.assertTrue(least < a.Volume - got.Volume < most, a.Volume - got.Volume)
            for p in ((55, 5, 17.95), (50, 25, 17.95), (16.5, 15, 17.95)):  # nothing under the flat base
                self.assertTrue(got.isInside(V(*p), 1e-6, False), p)
        f = self.cut(a, b, 0.5)
        self.assertTrue(56.5 < a.Volume - f.Shape.Volume < 57.6)
        self.assertEqual((combine.warning(f), self.row(f).state), ("", ""))

    def test_a_clearance_that_cant_be_made_is_said_on_the_step(self):
        real = clearance_cut.cutter

        def failing(base, tool, d):
            raise ValueError("couldn't grow the part of the tool inside the base by %g mm" % d)
        box, pin = Part.makeBox(40, 40, 10), Part.makeCylinder(4, 20, V(20, 20, 0))
        clearance_cut.cutter = failing
        try:
            f = self.cut(box, pin, 0.5)
        finally:
            clearance_cut.cutter = real
        self.assertAlmostEqual(16000 - f.Shape.Volume, 3.14159265 * 16 * 10, places=1)
        self.assertIn("0.5 mm not applied", combine.warning(f))
        self.assertEqual(self.row(f).state, "warning")
        self.assertIn("Clearance 0 mm", self.row(f).tooltip)
        combine.update(self.doc, f, dict(combine.read(self.doc, f), clearance="0.5 mm"))
        self.doc.recompute()
        self.assertEqual((combine.warning(f), self.row(f).state), ("", ""))
        clearance_cut.cutter = failing  # and on a later change of the tool, when it worked before
        try:
            self.b.Tip.Shape = Part.makeCylinder(5, 20, V(20, 20, 0))
            self.doc.recompute()
        finally:
            clearance_cut.cutter = real
        self.assertEqual(self.row(f).state, "warning")
        self.b.Tip.Shape = Part.makeCylinder(6, 20, V(20, 20, 0))
        self.doc.recompute()
        self.assertEqual(self.row(f).state, "")
        self.assertAlmostEqual(16000 - f.Shape.Volume, 3.14159265 * 6.5 ** 2 * 10, places=1)


if __name__ == "__main__":
    unittest.main()
