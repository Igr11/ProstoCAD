"""Shell's walls face by face: a part cut through by a slanted hole gets an even wall in one try, a hollow that eats into
the wall is not taken."""
import os
import unittest

import FreeCAD as App
import Part
from incad.core import heal, shell_solid

V = App.Vector
FIXTURES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "private")  # parts kept off the repository


def highest(shape):
    return max((f for f in shape.Faces if f.Surface.TypeId == "Part::GeomPlane"
                and shell_solid._normal(f).z > 0.999), key=lambda f: f.CenterOfMass.z)


class SlantedHoleTest(unittest.TestCase):
    def deepest(self, wall, base, opened):
        """How far the wall's material lies from the nearest face that stays, at the most (on a grid)."""
        keep = Part.makeCompound([f for f in base.Faces if not f.isSame(opened)])
        b, far = base.BoundBox, 0.0
        for i in range(12):
            for j in range(8):
                for k in range(10):
                    p = V(b.XMin + b.XLength * (i + 0.5) / 12, b.YMin + b.YLength * (j + 0.5) / 8,
                          b.ZMin + b.ZLength * (k + 0.5) / 10)
                    if wall.isInside(p, 1e-6, False):
                        far = max(far, keep.distToShape(Part.Vertex(p))[0])
        return far

    def test_a_hole_out_through_the_top_and_a_wall(self):
        axis = V(1, 0, 1).normalize()
        base = Part.makeBox(40, 20, 20).cut(Part.makeCylinder(6, 60, V(5, 10, -5) - axis * 10, axis)).Solids[0]
        top = highest(base)
        wall = shell_solid.by_slabs(base, [top], 1.0)
        self.assertTrue(wall.isValid())
        self.assertEqual(len(wall.Solids), 1)
        self.assertLess(wall.cut(base).Volume, 1e-6)
        self.assertLess(self.deepest(wall, base, top), 1.45)  # (a sharp corner of the wall: 1 mm times the root of two)

    def test_a_missing_wall_is_seen(self):
        box = Part.makeBox(20, 20, 20)
        keep = [f for f in box.Faces if not f.isSame(highest(box))]
        self.assertFalse(shell_solid._wall_missing(Part.makeBox(16, 16, 18, V(2, 2, 2)), keep, 2.0))
        self.assertTrue(shell_solid._wall_missing(Part.makeBox(17, 16, 18, V(1, 2, 2)), keep, 2.0))

    @unittest.skipUnless(os.path.exists(os.path.join(FIXTURES, "shmit.brep")), "a part kept off the repository")
    def test_the_plate_with_a_slanted_channel(self):
        base = Part.read(os.path.join(FIXTURES, "shmit.brep")).Solids[0]
        sound, faulty = heal.checked(base)  # (its arcs 1.02e-7 off their faces)
        self.assertFalse(faulty)
        self.assertEqual(len(sound.Faces), len(base.Faces))
        wall, how = shell_solid.make(base, [highest(base)], 1.0)
        self.assertEqual(how, "walls face by face")
        self.assertTrue(wall.isValid())
        self.assertEqual(len(wall.Solids), 1)
        self.assertAlmostEqual(wall.Volume, 2763.7, delta=1.0)


if __name__ == "__main__":
    unittest.main()
