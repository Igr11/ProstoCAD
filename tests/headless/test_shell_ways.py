"""Shell's walls face by face: a part cut through by a slanted hole gets an even wall in one try, a hollow that eats into
the wall is not taken. A part with free-form faces: its tries together, the wall by cells among them, nothing left running."""
import os
import subprocess
import time
import unittest
from unittest import mock

import FreeCAD as App
import Part
from incad.core import heal, safe, shell_cells, shell_solid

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


def lowest(shape):
    return min((f for f in shape.Faces if f.Surface.TypeId == "Part::GeomPlane"
                and shell_solid._normal(f).z < -0.999), key=lambda f: f.CenterOfMass.z)


def wavy():
    c = Part.BSplineCurve()
    c.interpolate([V(0, 0), V(15, -6), V(30, 4), V(45, 0)])
    return Part.Face(Part.Wire([c.toShape(), Part.makeLine(V(45, 0), V(45, 30)), Part.makeLine(V(45, 30), V(0, 30)),
                                Part.makeLine(V(0, 30), V(0, 0))])).extrude(V(0, 0, 20)).Solids[0]


def tries():
    out = subprocess.run(["ps", "-axo", "ppid=,command="], capture_output=True, text=True).stdout
    return [x for x in out.splitlines() if "incad-shell-" in x and x.split()[0] in (str(os.getpid()), "1")]


class FreeFormTest(unittest.TestCase):
    def check(self, part, t, volume=None, how=None):
        opened = [lowest(part)]
        wall, way = shell_solid.make(part, opened, t)
        self.assertTrue(wall.isValid())
        self.assertEqual(len(wall.Solids), 1)
        self.assertIsNone(shell_cells.uneven(wall, part, opened, t))
        self.assertLess(wall.cut(part).Volume, 1e-2)
        if volume is not None:
            self.assertAlmostEqual(wall.Volume, volume, delta=1e-3 * volume)
        if how is not None:
            self.assertEqual(way, how)
        self.assertEqual(tries(), [])
        return wall

    def test_a_wavy_wall(self):
        part = wavy()
        for t in (1.0, 2.5):
            self.check(part, t)

    def test_an_ellipse_with_a_thin_wall(self):
        part = Part.Face(Part.Wire(Part.Ellipse(V(0, 0, 0), 18, 10).toShape())).extrude(V(0, 0, 20)).Solids[0]
        self.check(part, 1.0)

    def test_a_loft_keeps_its_walls_face_by_face(self):
        rect = Part.makePolygon([V(0, 0), V(40, 0), V(40, 30), V(0, 30), V(0, 0)])
        self.check(Part.makeLoft([rect, Part.Wire(Part.makeCircle(10, V(20, 15, 30)))], True).Solids[0], 1.0, 3274.2)

    def test_plain_faces_start_no_tries(self):
        box = Part.makeBox(9, 9, 9)
        self.assertFalse(shell_solid._hard(box.makeFillet(2, box.Edges)))
        self.assertTrue(shell_solid._hard(wavy()))

    def test_a_thread_starts_no_tries(self):
        self.assertTrue(shell_solid._helix(Part.makeHelix(1, 1, 5).Edges[0]))
        self.assertFalse(shell_solid._helix(Part.makeCircle(5).Edges[0]))
        self.assertFalse(any(shell_solid._helix(e) for e in wavy().Edges))

    def test_a_wall_too_thin_somewhere_is_uneven(self):
        box = Part.makeBox(20, 20, 20)
        opened = [lowest(box)]
        self.assertIsNone(shell_cells.uneven(box.cut(Part.makeBox(16, 16, 18, V(2, 2, 0))), box, opened, 2.0))
        self.assertIn("1 mm", shell_cells.uneven(box.cut(Part.makeBox(17, 16, 18, V(1, 2, 0))), box, opened, 2.0))

    def test_esc_ends_every_try(self):
        part, start = wavy(), time.monotonic()

        def stop():
            if time.monotonic() - start > 0.4:
                raise safe.Stopped("Esc")
        with mock.patch.object(shell_solid, "_stop", stop):
            with self.assertRaises(safe.Stopped):
                shell_solid.make(part, [lowest(part)], 1.0)
        time.sleep(0.7)
        self.assertEqual(tries(), [])

    @unittest.skipUnless(os.path.exists(os.path.join(FIXTURES, "dome.brep")), "a part kept off the repository")
    def test_the_dome_on_a_block(self):
        part = Part.read(os.path.join(FIXTURES, "dome.brep")).Solids[0]
        for t, volume in ((2.0, 6229.7), (1.0, 3278.0)):
            self.check(part, t, volume, shell_solid.CELLS)


if __name__ == "__main__":
    unittest.main()
