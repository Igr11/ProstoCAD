"""More 3D features at their edges, through the same guard as the windows' OK (the user, 2026-11-29: every button, every
case): Shell as thick as half the part and more, Move Face down by the part's height, a pattern of one copy or of
copies with no spacing, Mirror Solid about a plane on the part's face, Thread longer than its cylinder. Each builds a
sound part or is refused with words and leaves the part as it was."""
import os
import unittest

import FreeCAD as App
import Part
from headless import util
from incad.core import safe
from incad.features import common, combine, dressup, hole, move_face, patterns, plastic, shapes, solid_mirror, split, thread, kind_for

OUT = os.environ.get("INNCAD_TRACE")


def note(*a):
    if OUT:
        with open(OUT, "a", encoding="utf-8") as f:
            f.write(" ".join(str(x) for x in a) + "\n")


class More3D(unittest.TestCase):
    def setUp(self):
        self.doc = util.new_doc("M3")
        self.body, self.pad = util.padded_part(self.doc, 10, incad=True)  # 20 x 10 x 10

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def face(self, test):
        s = self.body.Tip.Shape
        i = next(i for i, f in enumerate(s.Faces) if test(f))
        return common.format_picks([(self.body.Tip, "Face%d" % (i + 1))])

    def top(self):
        return self.face(lambda f: f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.z - 10) < 1e-6)

    def go(self, what, kind, want=None, **values):
        before = self.body.Shape.copy()
        tip = self.body.Tip
        v = dict(kind.defaults(self.doc, self.body, None), **values)
        r = safe.run_safely(what, lambda: kind.create(self.doc, self.body, None, v), doc=self.doc)
        self.doc.recompute()
        s = self.body.Shape
        moved_on = self.body.Tip is not tip
        bad = [o.Label for o in self.body.Group if "Invalid" in o.State]
        note(what, "| ok" if r.ok else "| REFUSED: " + (r.error or "")[:200], "| valid", s.isValid(),
             "solids", len(s.Solids), "vol %.3f" % s.Volume, "(want %.3f)" % want if want is not None else "",
             "| invalid:", bad)
        if not r.ok:
            self.assertTrue(r.error, "%s: refused without words" % what)
            self.assertFalse(moved_on, "%s: refused, yet a feature stays" % what)
            self.assertAlmostEqual(s.Volume, before.Volume, 6, "%s: refused, yet the part changed" % what)
        else:
            self.assertTrue(s.isValid(), "%s: the part is broken" % what)
            self.assertFalse(bad, "%s: features left invalid %s" % (what, bad))
            if want is not None:
                self.assertAlmostEqual(s.Volume, want, delta=1e-3 * want, msg=what)
        return r

    # ----- Shell -----
    def test_shell_thicknesses(self):
        for t, want in ((4.9, None), (5, None), (6, None)):
            r = self.go("shell %g inside, top open, on a 20 x 10 x 10 block" % t, dressup.SHELL, want,
                        faces=self.top(), thickness="%g mm" % t, direction="inside")
            if r.ok:
                self.drop_tip()

    def test_shell_outside_and_closed(self):
        self.go("shell 3 outside, top open", dressup.SHELL, 26 * 16 * 13 - 2000, faces=self.top(),
                thickness="3 mm", direction="outside")
        self.drop_tip()
        self.go("shell 5 closed inside (walls meet)", dressup.SHELL, None, closed=True, thickness="5 mm")
        self.drop_tip()
        self.go("shell 0 mm", dressup.SHELL, None, faces=self.top(), thickness="0 mm")

    def drop_tip(self):
        tip = self.body.Tip
        if tip is not self.pad:
            self.body.removeObject(tip)
            self.doc.removeObject(tip.Name)
            self.body.Tip = self.pad
            self.doc.recompute()

    # ----- Move Face -----
    def test_move_face_by_the_whole_height(self):
        for d in (-9.999, -10, -12, 0):
            r = self.go("move the top face %g" % d, move_face, None if d < -9.9999 or d == 0 else 2000 + 200 * d,
                        faces=self.top(), distance="%g mm" % d)
            if r.ok:
                self.drop_tip()

    # ----- Patterns -----
    def pad_on_top(self):
        sk = self.body.newObject("Sketcher::SketchObject", "Peg")
        sk.AttachmentSupport = [(util.xy_plane(self.body), "")]
        sk.MapMode = "FlatFace"
        sk.AttachmentOffset = App.Placement(App.Vector(0, 0, 10), App.Rotation())
        sk.addGeometry(Part.Circle(App.Vector(3, 5, 0), App.Vector(0, 0, 1), 1.5))
        peg = self.body.newObject("PartDesign::Pad", "PegPad")
        peg.Profile = sk
        peg.Length = 3
        self.body.Tip = peg
        self.doc.recompute()
        return peg

    def test_rectangular_pattern_edges(self):
        peg = self.pad_on_top()
        x_edge = self.face(lambda f: False) if False else None
        s = self.pad.Shape
        e = next(i for i, ed in enumerate(s.Edges) if abs(ed.Length - 20) < 1e-6)
        dir1 = common.format_picks([(self.pad, "Edge%d" % (e + 1))])
        base = self.body.Shape.Volume
        peg_v = 3.141592653589793 * 1.5 ** 2 * 3
        for count, spacing, want in (("1", "5 mm", base), ("0", "5 mm", None), ("3", "0 mm", None),
                                     ("3", "2 mm", None), ("3", "5 mm", base + 2 * peg_v), ("4", "6 mm", None)):
            r = self.go("rectangular pattern of a peg, %s copies %s apart" % (count, spacing), patterns.RECT, want,
                        features=common.format_picks([(peg, "")]), dir1=dir1, count1=count, spacing1=spacing)
            if r.ok and self.body.Tip is not peg:
                tip = self.body.Tip
                self.body.removeObject(tip)
                self.doc.removeObject(tip.Name)
                self.body.Tip = peg
                self.doc.recompute()

    # ----- Mirror Solid -----
    def test_mirror_solid_about_its_own_face(self):
        side = self.face(lambda f: f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.x - 20) < 1e-6)
        self.go("mirror solid about its x = 20 face, joined", solid_mirror, 4000,
                solid=common.format_picks([(self.body, "")]), plane=side, result="join")

    # ----- Thread -----
    def test_thread_lengths(self):
        sk = self.body.newObject("Sketcher::SketchObject", "Shaft")
        sk.AttachmentSupport = [(util.xy_plane(self.body), "")]
        sk.MapMode = "FlatFace"
        sk.AttachmentOffset = App.Placement(App.Vector(0, 0, 10), App.Rotation())
        sk.addGeometry(Part.Circle(App.Vector(10, 5, 0), App.Vector(0, 0, 1), 3))
        shaft = self.body.newObject("PartDesign::Pad", "ShaftPad")
        shaft.Profile = sk
        shaft.Length = 8
        self.body.Tip = shaft
        self.doc.recompute()
        i = next(i for i, f in enumerate(shaft.Shape.Faces) if f.Surface.TypeId == "Part::GeomCylinder")
        cyl = common.format_picks([(shaft, "Face%d" % (i + 1))])
        for mode, length in (("full", "8 mm"), ("distance", "8 mm"), ("distance", "20 mm"), ("distance", "0 mm"),
                             ("distance", "0.5 mm")):
            r = self.go("thread M6 %s %s on an 8 long shaft" % (mode, length), thread, None, face=cyl,
                        length_mode=mode, length=length)
            if length in ("20 mm", "0.5 mm"):  # past the shoulder: the shaft was all but cut away; short of the face
                self.assertFalse(r.ok, "thread %s on an 8 long shaft was built" % length)
            if r.ok and self.body.Tip is not shaft:
                tip = self.body.Tip
                self.body.removeObject(tip)
                self.doc.removeObject(tip.Name)
                self.body.Tip = shaft
                self.doc.recompute()

    # ----- Hole -----
    def sketch_on_top(self, name, geo):
        sk = self.body.newObject("Sketcher::SketchObject", name)
        sk.AttachmentSupport = [(util.xy_plane(self.body), "")]
        sk.MapMode = "FlatFace"
        sk.AttachmentOffset = App.Placement(App.Vector(0, 0, 10), App.Rotation())
        for g in geo:
            sk.addGeometry(g)
        self.doc.recompute()
        return sk

    def test_hole_places(self):
        V = App.Vector
        for where, at, d, depth, want in (("half off the edge", V(0, 5, 0), "4 mm", "through_all", None),
                                          ("wholly off the part", V(-10, 5, 0), "4 mm", "through_all", None),
                                          ("as wide as the part", V(10, 5, 0), "10 mm", "through_all", None),
                                          ("wider than the part", V(10, 5, 0), "12 mm", "through_all", None),
                                          ("in the middle, 0 deep", V(10, 5, 0), "4 mm", "distance0", None),
                                          ("in the middle, 30 deep", V(10, 5, 0), "4 mm", "distance30", None)):
            sk = self.sketch_on_top("At", [Part.Circle(at, V(0, 0, 1), 1)])
            extra = dict(depth=depth[8:] + " mm") if depth.startswith("distance") else {}
            depth = "distance" if depth.startswith("distance") else depth
            r = self.go("hole %s %s" % (d, where), hole, want, sketch=sk.Name, depth_type=depth, diameter=d, **extra)
            if r.ok:
                self.drop_tip()

    # ----- Split -----
    def test_split_by_lines(self):
        V = App.Vector
        for what, a, b in (("a line missing the part", V(-5, 20, 0), V(25, 20, 0)),
                           ("a line along the part's edge", V(-5, 0, 0), V(25, 0, 0)),
                           ("a line stopping inside the part", V(-5, 5, 0), V(10, 5, 0)),
                           ("a line across the part", V(-5, 5, 0), V(25, 5, 0))):
            sk = self.sketch_on_top("Cut", [Part.LineSegment(a, b)])
            r = self.go("split by %s" % what, split, 1000 if "across" in what else None, sketch=sk.Name)
            note("   solids now", len(self.body.Shape.Solids), [o.Label for o in self.doc.Objects if o.TypeId == "PartDesign::Body"])

    # ----- Draft -----
    def test_draft_angles(self):
        pad = self.pad
        sides = ",".join("%s:Face%d" % (pad.Name, i + 1) for i, fc in enumerate(pad.Shape.Faces)
                         if abs(fc.normalAt(0, 0).z) < 1e-6)
        top = "%s:Face%d" % (pad.Name, [i + 1 for i, fc in enumerate(pad.Shape.Faces)
                                        if abs(fc.CenterOfMass.z - 10) < 1e-6][0])
        for a in ("0 °", "26.5 °", "30 °", "60 °", "89 °", "-10 °"):
            r = self.go("draft %s of the four sides, top neutral, 20 x 10 x 10" % a, shapes.DRAFT, None,
                        faces=sides, neutral=top, angle=a)
            if r.ok:
                self.drop_tip()

    # ----- Coil, Loft, Sweep -----
    def plane_sketch(self, role, name, geos, z=0.0):
        sk = self.body.newObject("Sketcher::SketchObject", name)
        sk.AttachmentSupport = [(next(o for o in self.body.Origin.OriginFeatures if o.Role == role), "")]
        sk.MapMode = "FlatFace"
        sk.AttachmentOffset = App.Placement(App.Vector(0, 0, z), App.Rotation())
        for g in geos:
            sk.addGeometry(g)
        self.doc.recompute()
        return sk

    def test_coil_pitches(self):
        V = App.Vector
        for pitch, height in (("5 mm", "20 mm"), ("2 mm", "20 mm"), ("1.9 mm", "20 mm"), ("0 mm", "20 mm"),
                              ("5 mm", "0 mm")):
            prof = self.plane_sketch("XZ_Plane", "CoilP", [Part.Circle(V(30, 5, 0), V(0, 0, 1), 1)])
            r = self.go("coil of a 2 mm circle, pitch %s, height %s" % (pitch, height), shapes.COIL, None,
                        profile=prof.Name, pitch=pitch, height=height)
            if pitch in ("2 mm", "1.9 mm"):  # the turns touch or lie through each other
                self.assertFalse(r.ok, "a coil of pitch %s was built" % pitch)
            if r.ok:
                self.drop_tip()

    def test_loft_edges(self):
        V = App.Vector
        a = self.plane_sketch("XY_Plane", "La", [Part.Circle(V(40, 5, 0), V(0, 0, 1), 3)], 0)
        b = self.plane_sketch("XY_Plane", "Lb", [Part.Circle(V(40, 5, 0), V(0, 0, 1), 3)], 0)
        self.go("loft of two sections in one place", shapes.LOFT, None, sections="%s,%s" % (a.Name, b.Name))
        c = self.plane_sketch("XY_Plane", "Lc", [Part.LineSegment(V(37, 2, 0), V(43, 2, 0)),
                                                  Part.LineSegment(V(43, 2, 0), V(43, 8, 0)),
                                                  Part.LineSegment(V(43, 8, 0), V(37, 8, 0)),
                                                  Part.LineSegment(V(37, 8, 0), V(37, 2, 0))], 10)
        r = self.go("loft circle to square 10 up", shapes.LOFT, None, sections="%s,%s" % (a.Name, c.Name))

    def test_sweep_edges(self):
        V = App.Vector
        prof = self.plane_sketch("XY_Plane", "SwP", [Part.Circle(V(40, 0, 0), V(0, 0, 1), 2)])
        tight = self.plane_sketch("XZ_Plane", "SwPath", [Part.LineSegment(V(40, 0, 0), V(40, 10, 0)),
                                                         Part.LineSegment(V(40, 10, 0), V(50, 10, 0))])
        self.go("sweep a 4 mm circle round a sharp corner", shapes.SWEEP, None, profile=prof.Name, path=tight.Name)
        self.drop_tip() if self.body.Tip is not self.pad else None
        arc = self.plane_sketch("XZ_Plane", "SwArc", [Part.ArcOfCircle(Part.Circle(V(41, 0, 0), V(0, 0, 1), 1), 0,
                                                                        3.14159)])
        self.go("sweep a 4 mm circle round a 1 mm bend", shapes.SWEEP, None, profile=prof.Name, path=arc.Name)

    # ----- Boss, Snap Fit, Lip -----
    def test_boss_sizes(self):
        V = App.Vector
        for d, h, hole_d in (("9 mm", "0 mm", "2.5 mm"), ("2 mm", "5 mm", "2.5 mm"), ("9 mm", "5 mm", "9 mm"),
                             ("30 mm", "5 mm", "2.5 mm")):
            sk = self.sketch_on_top("BossAt", [Part.Point(V(10, 5, 0))])
            r = self.go("boss %s wide %s high, hole %s, on the 20 x 10 top" % (d, h, hole_d), plastic.BOSS, None,
                        sketch=sk.Name, diameter=d, height=h, hole="plain", hole_d=hole_d)
            if r.ok:
                self.drop_tip()

    # ----- Lip / Groove on a 2 mm wall -----
    def test_lip_widths(self):
        from headless.test_plastic import box, rim_face
        App.closeDocument(self.doc.Name)
        self.doc = util.new_doc("Lip")
        self.body, self.pad = box(self.doc)  # 40 x 30 x 20, walls 2
        face = "%s:Face%d" % (self.pad.Name, rim_face(self.pad, 20))
        for kind, width in (("lip", "1.9 mm"), ("lip", "2 mm"), ("lip", "3 mm"), ("groove", "2 mm"), ("groove", "1.9 mm"),
                            ("lip", "0 mm")):
            r = self.go("%s %s wide on a 2 mm rim" % (kind, width), plastic.LIP, None, face=face, type=kind, width=width,
                        height="2 mm")
            if (kind, width) in (("lip", "2 mm"), ("lip", "3 mm"), ("groove", "2 mm"), ("groove", "1.9 mm")):
                self.assertFalse(r.ok, "%s %s wide on a 2 mm rim was built" % (kind, width))
            if r.ok:
                self.drop_tip()

    def test_circular_pattern_of_400_copies_into_each_other(self):
        import time
        peg = self.pad_on_top()
        z = next(o for o in self.body.Origin.OriginFeatures if o.Role == "Z_Axis")
        t = time.time()
        r = self.go("circular pattern of a peg, 400 copies lying into each other", patterns.CIRC, None,
                    features=common.format_picks([(peg, "")]), axis=common.format_picks([(z, "")]), count="400",
                    angle="360 °")
        took = time.time() - t
        note("   took %.1f s" % took)
        self.assertTrue(r.ok)
        self.assertLess(took, 60, "400 copies took %.0f s (over 10 minutes before)" % took)

    # ----- Circular pattern -----
    def test_circular_pattern_edges(self):
        peg = self.pad_on_top()
        z = next(o for o in self.body.Origin.OriginFeatures if o.Role == "Z_Axis")
        for count, angle in (("1", "360 °"), ("4", "0 °"), ("4", "360 °"), ("40", "360 °")):
            r = self.go("circular pattern of a peg %s copies over %s" % (count, angle), patterns.CIRC, None,
                        features=common.format_picks([(peg, "")]), axis=common.format_picks([(z, "")]), count=count,
                        angle=angle)
            if r.ok and self.body.Tip is not peg:
                tip = self.body.Tip
                self.body.removeObject(tip)
                self.doc.removeObject(tip.Name)
                self.body.Tip = peg
                self.doc.recompute()


if __name__ == "__main__":
    unittest.main()
