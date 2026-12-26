"""The slanted corner edges of a tapered Extrude are straight, though the kernel keeps them as free-form curves: they
are an axis for Revolve and a direction for a pattern."""
import unittest

import FreeCAD as App
import Part
from incad.core import document, revolve_solid
from incad.features import common, extrude, revolve
from headless import util
from headless.test_revolve_axes import profile


class SlantedAxisTest(unittest.TestCase):
    def setUp(self):
        self.doc = util.new_doc("Slant")
        self.body = document.make_part(self.doc)
        sk = util.add_rect_sketch(self.body)  # 20 x 10
        self.doc.recompute()
        self.pad = extrude.create(self.doc, self.body, sk, dict(extrude.defaults(self.doc, self.body, sk),
                                                                distance="10 mm", taper="-8 °"))
        self.doc.recompute()
        self.edge = next("Edge%d" % i for i, e in enumerate(self.pad.Shape.Edges, 1)
                         if abs(e.Vertexes[0].Z - e.Vertexes[-1].Z) > 1)
        self.curve = self.pad.Shape.getElement(self.edge)

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def test_the_line_of_a_slanted_edge(self):
        self.assertEqual(self.curve.Curve.TypeId, "Part::GeomBSplineCurve")
        point, d = revolve_solid.axis_of_edge(self.curve)
        for v in self.curve.Vertexes:
            r = v.Point - point
            self.assertLess((r - d * r.dot(d)).Length, 1e-7)
        self.assertTrue(common.accepts("axis", self.pad, self.edge))
        self.assertTrue(common.accepts("rot_axis", self.pad, self.edge))

    def test_a_bent_curve_is_no_axis(self):
        bent = Part.BSplineCurve()
        bent.interpolate([App.Vector(0, 0, 0), App.Vector(5, 0.01, 0), App.Vector(10, 0, 0)])
        self.assertIsNone(revolve_solid.straight_line(bent.toShape()))
        with self.assertRaises(ValueError):
            revolve_solid.axis_of_edge(bent.toShape())

    def test_revolve_about_it(self):
        xz = [o for o in self.body.Origin.OriginFeatures if o.Role == "XZ_Plane"][0]
        sk = profile(self.body, xz, pts=((40, 0), (45, 0), (45, 5), (40, 5)))
        f = revolve.create(self.doc, self.body, sk, dict(revolve.defaults(self.doc, self.body, sk),
                                                         axis_mode="reference", angle="30 °",
                                                         axis_ref="%s:%s" % (self.pad.Name, self.edge)))
        self.doc.recompute()
        self.assertTrue(f.isValid(), f.getStatusString())
        self.assertGreater(f.Shape.Volume, self.pad.Shape.Volume + 100)

    def test_a_pattern_along_it(self):
        from incad.features import pattern_exclude
        p, d = pattern_exclude._line_of((self.pad, [self.edge]))
        self.assertAlmostEqual(abs(d.dot(revolve_solid.axis_of_edge(self.curve)[1])), 1.0, places=9)


if __name__ == "__main__":
    unittest.main()
