"""Move Face on slanted walls (a tapered Extrude): the fillets / chamfers round the face come along at their own size,
both ways, and a move there and back gives the part it was."""
import unittest

import FreeCAD as App
import Part
from incad.core import extrude_solid, move_blends
from incad.core import move_face as mf

V = App.Vector


def profile(kind):
    if kind == "circle":
        return Part.Face(Part.Wire(Part.makeCircle(20)))
    rect = Part.Face(Part.makePolygon([V(0, 0), V(80, 0), V(80, 40), V(0, 40), V(0, 0)]))
    if kind == "rect":
        return rect
    box = rect.extrude(V(0, 0, 1))
    box = box.makeFillet(10, [e for e in box.Edges if abs(e.Vertexes[0].Z - e.Vertexes[-1].Z) > 0.5])
    return Part.Face(next(f for f in box.Faces if f.CenterOfMass.z < 1e-6).OuterWire)


def top(shape):
    return max((f for f in shape.Faces if mf._is_plane(f) and mf._normal(f).z > 0.999), key=lambda f: f.CenterOfMass.z)


def tapered(kind, taper, height=36.0, fillet=0, chamfer=0, corners=0):
    s = extrude_solid.prism([profile(kind)], V(0, 0, 1), height, taper).Solids[0]
    if corners:
        s = s.makeFillet(corners, [e for e in s.Edges if abs(e.Vertexes[0].Z - e.Vertexes[-1].Z) > 1])
    if fillet:
        s = s.makeFillet(fillet, top(s).Edges)
    if chamfer:
        s = s.makeChamfer(chamfer, top(s).Edges)
    return s.Solids[0]


class SlantedWallsTest(unittest.TestCase):
    def check(self, made, before, height, case, delta=1e-5, **blend):
        """There, compared with the same part extruded to the new height; then back."""
        for mode in ("inventor", "together"):
            if mode == "inventor" and "chamfer" in blend:
                continue  # Smart runs a chamfer on along its own slope
            for d in (7, -7):
                want = tapered(*made, height=height + d, **blend)
                r = mf.apply(before, [top(before)], d, mode)
                name = case + (mode, d)
                self.assertTrue(r.isValid(), name)
                self.assertEqual(len(r.Solids), 1, name)
                self.assertEqual(len(r.Faces), len(before.Faces), name)
                self.assertAlmostEqual(r.Volume, want.Volume, delta=delta * want.Volume, msg=str(name))
                self.assertAlmostEqual(top(r).CenterOfMass.z, height + d, 6, name)
                back = mf.apply(r, [top(r)], -d, mode)
                self.assertTrue(back.isValid(), name)
                self.assertEqual(len(back.Faces), len(before.Faces), name)
                self.assertAlmostEqual(back.Volume, before.Volume, delta=delta * before.Volume, msg=str(name))

    def test_fillet(self):
        for kind in ("rect", "rrect", "circle"):
            for taper in (-12, -8, 8):
                self.check((kind, taper), tapered(kind, taper, fillet=5), 36, (kind, taper, "fillet"), fillet=5)

    def test_chamfer(self):
        for kind in ("rect", "rrect", "circle"):
            for taper in (-8, 8):
                self.check((kind, taper), tapered(kind, taper, chamfer=3), 36, (kind, taper, "chamfer"), chamfer=3)

    def test_leaning_round_corners(self):
        for taper in (-8, 8):
            self.check(("rect", taper), tapered("rect", taper, corners=4, fillet=2), 36, (taper, "corners"), 2e-5,
                       corners=4, fillet=2)

    def test_too_far_is_said(self):
        s = tapered("rect", -12, fillet=5)
        for mode in ("inventor", "together"):
            with self.assertRaises(ValueError) as e:
                mf.apply(s, [top(s)], 60, mode)
            self.assertEqual(str(e.exception), move_blends.NO_ROOM_MSG, mode)

    def test_step_leaves_the_fillet(self):
        s = tapered("rect", -8, fillet=5)
        r = mf.apply(s, [top(s)], 5, "step")
        self.assertAlmostEqual(r.Volume, s.Volume + top(s).Area * 5, delta=1e-6 * r.Volume)


if __name__ == "__main__":
    unittest.main()
