"""Revolve Cut about a straight edge of the part that is not in the profile's plane (the user's part, 2026-11-29:
a pentagon on a pocket's floor turned about the rim's edge 1.5 mm above it). OpenCASCADE's cut was right, the volume
check refused it for 0.0006 mm³ in 593 (fixtures/revolve_edge_off_plane.FCStd)."""
import os
import unittest

import FreeCAD as App
from incad.features import revolve

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "..", "fixtures", "revolve_edge_off_plane.FCStd")


class RevolveEdgeOffPlaneTest(unittest.TestCase):
    def setUp(self):
        self.doc = App.openDocument(FIXTURE)

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def test_cut_about_the_rim_edge(self):
        doc = self.doc
        body = doc.getObject("Body")
        shell = doc.getObject("Shell")
        sk = doc.getObject("Sketch003")
        before = shell.Shape.Volume
        values = revolve.defaults(doc, body, sk)
        values.update(axis_mode="reference", axis_ref="Shell:Edge1", operation="cut", extent="full")
        f = revolve.create(doc, body, sk, values)
        doc.recompute()
        self.assertNotIn("Invalid", f.State, f.getStatusString())
        self.assertTrue(f.Shape.isValid())
        self.assertEqual(len(f.Shape.Solids), 1)
        self.assertAlmostEqual(before - f.Shape.Volume, 27.0495, places=2)


if __name__ == "__main__":
    unittest.main()
