"""The rest of the 3D features at their edges (the user, 2026-11-30: go on with Emboss, Gears, Boolean and the rest):
Emboss off the face or deeper than the part, gears of too few teeth or a bore past the root, Boolean with itself or
apart, Full Round between edges that are not a face's sides, Snap Fit thicker than its wall, work planes and axes of
no size, Mirror onto itself, a hollow Sweep with a wall as thick as the profile. Each builds a sound part or is
refused with words and leaves the part as it was."""
import os
import unittest

import FreeCAD as App
import Part
from headless import util
from incad.core import document, safe
from incad.features import combine, common, emboss, full_round, gear, patterns, plastic, shapes, work

V = App.Vector
OUT = os.environ.get("INNCAD_TRACE")


def note(*a):
    if OUT:
        with open(OUT, "a", encoding="utf-8") as f:
            f.write(" ".join(str(x) for x in a) + "\n")


EXPECT = {
    "boolean cut a pin through, clearance 3 (hole past the part's side)": ("warn", "2 separate pieces"),
    "boolean cut a pin splitting the part in two": ("warn", "2 separate pieces"),
    "boolean cut a pin far away": ("warn", "cuts nothing"),
    "boolean cut a pin touching the side along a line": ("warn", "cuts nothing"),
    "boolean join a pin far away": ("warn", "lies apart from the part"),
    "emboss a 4 mm disc raised 0": ("refused", "depth above zero"),
    "emboss a 4 mm disc raised -1": ("refused", "depth above zero"),
    "spur gears 0 teeth": ("refused", "6 or more"),
    "spur gears ratio 0.1 (second of 2 teeth)": ("refused", "Gear 2:"),
    "worm gear ratio 1": ("refused", "Wheel:"),
    "work axis through the same point twice": ("refused", "Pick two different points"),
    "hollow sweep of a 4 mm circle, wall 0.5 mm, ends both_open": ("warn", "lies apart from the part"),
}


def vol(shape):
    try:
        return 0.0 if shape.isNull() else shape.Volume
    except Exception:  # noqa: BLE001 (an empty part)
        return 0.0


class Extra3D(unittest.TestCase):
    def setUp(self):
        self.doc = util.new_doc("X3")
        self.body, self.pad = util.padded_part(self.doc, 10, incad=True)  # 20 x 10 x 10

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    # ----- helpers -----
    def sketch(self, name, geos, z=10.0, role="XY_Plane"):
        sk = self.body.newObject("Sketcher::SketchObject", name)
        sk.AttachmentSupport = [(next(o for o in self.body.Origin.OriginFeatures if o.Role == role), "")]
        sk.MapMode = "FlatFace"
        sk.AttachmentOffset = App.Placement(V(0, 0, z), App.Rotation())
        for g in geos:
            sk.addGeometry(g)
        self.doc.recompute()
        return sk

    def face(self, obj, test):
        s = obj.Shape
        i = next(i for i, f in enumerate(s.Faces) if test(f))
        return common.format_picks([(obj, "Face%d" % (i + 1))])

    def edge(self, obj, test):
        s = obj.Shape
        i = next(i for i, e in enumerate(s.Edges) if test(e))
        return "%s:Edge%d" % (obj.Name, i + 1)

    def go(self, what, kind, prof=None, **values):
        """Through the windows' guard; the outcome noted. Refused: with words, the part as it was. Built: every
        Solid valid, no feature left invalid; a warning at OK noted."""
        bodies = [b for b in document.bodies(self.doc)]
        before = {b.Name: vol(b.Shape) for b in bodies}
        tips = {b.Name: b.Tip for b in bodies}
        v = dict(kind.defaults(self.doc, self.body, prof), **values)
        made = []

        def run():
            made.append(kind.create(self.doc, self.body, prof, v))
        r = safe.run_safely(what, run, doc=self.doc)
        self.doc.recompute()
        bad = [o.Label for o in self.doc.Objects if "Invalid" in o.State]
        f = made[0] if made and r.ok else None
        try:
            warn = safe.unsound(f) if f is not None and f.isValid() else ""
        except Exception as e:  # noqa: BLE001
            warn = "unsound() raised %s" % e
        shapes_now = [(b.Label, b.Shape) for b in document.bodies(self.doc) if not b.Shape.isNull() and b.Shape.Solids]
        note(what, "| ok" if r.ok else "| REFUSED: " + (r.error or "")[:220],
             "|", ["%s v%.2f s%d %s" % (n, s.Volume, len(s.Solids), "valid" if s.isValid() else "BROKEN")
                   for n, s in shapes_now], "| invalid:", bad, "| warn:", warn[:200])
        with self.subTest(what):
            want = EXPECT.get(what)
            if want is not None:  # what this case must say (fixed 2026-11-30)
                said = warn if want[0] == "warn" else (r.error or "") if not r.ok else ""
                self.assertIn(want[1], said, "%s: should %s %r" % (what, want[0], want[1]))
            if not r.ok:
                self.assertTrue(r.error, "%s: refused without words" % what)
                for b in document.bodies(self.doc):
                    if b.Name in before:
                        self.assertIs(b.Tip, tips[b.Name], "%s: refused, yet a feature stays" % what)
                        self.assertAlmostEqual(vol(b.Shape), before[b.Name], 6, "%s: refused, part changed" % what)
            else:
                for n, s in shapes_now:
                    self.assertTrue(s.isValid(), "%s: %s is broken" % (what, n))
                self.assertFalse(bad, "%s: features left invalid %s" % (what, bad))
        return r, f, warn

    def undo_feature(self, f):
        if f is None or self.doc.getObject(f.Name) is None:
            return
        try:
            body = f.getParentGeoFeatureGroup()
            if body is not None and body.Tip is f:
                body.Tip = f.BaseFeature
            if body is not None:
                body.removeObject(f)
            self.doc.removeObject(f.Name)
        except Exception:  # noqa: BLE001
            pass
        self.doc.recompute()

    def top(self):
        return self.face(self.pad, lambda f: f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.z - 10) < 1e-6)

    # ----- Emboss -----
    def test_emboss(self):
        cases = (("a 4 mm disc raised 1", Part.Circle(V(10, 5, 0), V(0, 0, 1), 2), "raise", "1 mm"),
                 ("a 4 mm disc raised 0", Part.Circle(V(10, 5, 0), V(0, 0, 1), 2), "raise", "0 mm"),
                 ("a 4 mm disc raised -1", Part.Circle(V(10, 5, 0), V(0, 0, 1), 2), "raise", "-1 mm"),
                 ("a 4 mm disc engraved 10 (the part's height)", Part.Circle(V(10, 5, 0), V(0, 0, 1), 2), "engrave",
                  "10 mm"),
                 ("a 4 mm disc engraved 12 (past the part)", Part.Circle(V(10, 5, 0), V(0, 0, 1), 2), "engrave",
                  "12 mm"),
                 ("a 16 mm disc (wider than the 10 face) raised 1", Part.Circle(V(10, 5, 0), V(0, 0, 1), 8), "raise",
                  "1 mm"),
                 ("a 4 mm disc wholly off the face raised 1", Part.Circle(V(40, 5, 0), V(0, 0, 1), 2), "raise",
                  "1 mm"),
                 ("a 4 mm disc half off the face raised 1", Part.Circle(V(20, 5, 0), V(0, 0, 1), 2), "raise",
                  "1 mm"),
                 ("a 4 mm disc half off the face engraved 1", Part.Circle(V(20, 5, 0), V(0, 0, 1), 2), "engrave",
                  "1 mm"))
        for k, (what, geo, op, depth) in enumerate(cases):
            sk = self.sketch("Em%d" % k, [geo])
            r, f, _w = self.go("emboss " + what, emboss, sk, face=self.top(), operation=op, depth=depth)
            self.undo_feature(f)
        sk = self.sketch("EmSide", [Part.Circle(V(10, 5, 0), V(0, 0, 1), 2)])
        side = self.face(self.pad, lambda f: f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.x - 20) < 1e-6)
        r, f, _w = self.go("emboss a disc drawn on the top onto the side face", emboss, sk, face=side)
        self.undo_feature(f)

    # ----- Gears -----
    def test_spur_gears(self):
        for what, over in (("defaults", {}),
                           ("3 teeth", dict(teeth="3")),
                           ("1 tooth", dict(teeth="1")),
                           ("0 teeth", dict(teeth="0")),
                           ("module 0", dict(module="0 mm")),
                           ("width 0", dict(width="0 mm")),
                           ("bore 0", dict(bore="0 mm")),
                           ("bore past the root (20 teeth m2, bore 40)", dict(bore="40 mm")),
                           ("bore as the pitch circle (40)", dict(bore="36 mm")),
                           ("ratio 0", dict(size2="ratio", ratio="0")),
                           ("ratio 0.1 (second of 2 teeth)", dict(size2="ratio", ratio="0.1")),
                           ("centre distance 0", dict(size2="distance", distance="0 mm")),
                           ("centre distance below the first's radius", dict(size2="distance", distance="15 mm")),
                           ("pressure angle 0", dict(pressure="0 °")),
                           ("pressure angle 45", dict(pressure="45 °")),
                           ("helix 89", dict(helix="89 °")),
                           ("helix -30", dict(helix="-30 °"))):
            App.closeDocument(self.doc.Name)
            self.doc = util.new_doc("Gr")
            self.body = document.make_part(self.doc)
            self.doc.recompute()
            self.go("spur gears " + what, gear.SPUR_GEARS, None, **over)

    def test_worm_gear(self):
        for what, over in (("defaults", {}),
                           ("pitch diameter 0", dict(diameter="0 mm")),
                           ("pitch diameter under the bore", dict(diameter="6 mm")),
                           ("starts 0", dict(starts="0")),
                           ("length 0", dict(length="0 mm")),
                           ("ratio 1", dict(ratio="1")),
                           ("ratio 0", dict(ratio="0"))):
            App.closeDocument(self.doc.Name)
            self.doc = util.new_doc("Wm")
            self.body = document.make_part(self.doc)
            self.doc.recompute()
            self.go("worm gear " + what, gear.WORM_GEAR, None, **over)

    # ----- Boolean -----
    def pin(self, x=10, y=5, r=2, h=20, z=-5, name="Pin"):
        b = self.doc.addObject("PartDesign::Body", name)
        sk = b.newObject("Sketcher::SketchObject", name + "Sk")
        sk.AttachmentSupport = [(util.xy_plane(b), "")]
        sk.MapMode = "FlatFace"
        sk.AttachmentOffset = App.Placement(V(0, 0, z), App.Rotation())
        sk.addGeometry(Part.Circle(V(x, y, 0), V(0, 0, 1), r))
        p = util.add_pad(b, sk, h, name + "Pad")
        b.Tip = p
        self.doc.recompute()
        return b

    def test_boolean(self):
        def fresh():
            App.closeDocument(self.doc.Name)
            self.doc = util.new_doc("Bo")
            self.body, self.pad = util.padded_part(self.doc, 10, incad=True)

        for what, pin, values in (
                ("cut a pin through, clearance 0", {}, dict(operation="cut", clearance="0 mm")),
                ("cut a pin through, clearance -0.5", {}, dict(operation="cut", clearance="-0.5 mm")),
                ("cut a pin through, clearance 3 (hole past the part's side)", {}, dict(operation="cut",
                                                                                         clearance="3 mm")),
                ("cut a pin through, clearance 20", {}, dict(operation="cut", clearance="20 mm")),
                ("cut a pin through, clearance on the tool", {}, dict(operation="cut", clearance="0.2 mm",
                                                                      apply_to="tool")),
                ("cut a pin through, clearance split", {}, dict(operation="cut", clearance="0.2 mm",
                                                                apply_to="split")),
                ("cut a pin far away", dict(x=100), dict(operation="cut", clearance="0.2 mm")),
                ("join a pin far away", dict(x=100), dict(operation="join")),
                ("intersect a pin far away", dict(x=100), dict(operation="intersect")),
                ("intersect a pin through", {}, dict(operation="intersect")),
                ("cut a pin enclosing the whole part", dict(r=30, h=40, z=-15), dict(operation="cut",
                                                                                      clearance="0 mm")),
                ("cut a pin touching the side along a line", dict(x=22, r=2), dict(operation="cut",
                                                                                     clearance="0 mm")),
                ("join a pin touching the side along a line", dict(x=22, r=2), dict(operation="join")),
                ("join a pin resting on the top", dict(z=10, h=5), dict(operation="join")),
                ("cut a pin splitting the part in two", dict(x=10, y=5, r=5.5), dict(operation="cut",
                                                                                     clearance="0 mm")),
                ("join, keep tool", {}, dict(operation="join", keep_tool=True))):
            fresh()
            tool = self.pin(**pin)
            self.go("boolean " + what, combine, None, base=self.body.Name, tools=tool.Name, **values)
        fresh()
        self.go("boolean with the part as its own tool", combine, None, base=self.body.Name, tools=self.body.Name,
                operation="cut")
        fresh()
        self.go("boolean with no tool", combine, None, base=self.body.Name, tools="", operation="cut")

    # ----- Full Round -----
    def test_full_round(self):
        top_front = self.edge(self.pad, lambda e: abs(e.Length - 20) < 1e-6 and abs(e.CenterOfMass.z - 10) < 1e-6
                              and abs(e.CenterOfMass.y) < 1e-6)
        top_back = self.edge(self.pad, lambda e: abs(e.Length - 20) < 1e-6 and abs(e.CenterOfMass.z - 10) < 1e-6
                             and abs(e.CenterOfMass.y - 10) < 1e-6)
        bottom_back = self.edge(self.pad, lambda e: abs(e.Length - 20) < 1e-6 and abs(e.CenterOfMass.z) < 1e-6
                                and abs(e.CenterOfMass.y - 10) < 1e-6)
        top_right = self.edge(self.pad, lambda e: abs(e.Length - 10) < 1e-6 and abs(e.CenterOfMass.z - 10) < 1e-6
                              and abs(e.CenterOfMass.x - 20) < 1e-6)
        for what, edges in (("the top's two long edges", [top_front, top_back]),
                            ("the same edge twice", [top_front, top_front]),
                            ("two edges at a corner", [top_front, top_right]),
                            ("two parallel edges across the part (no face between)", [top_front, bottom_back]),
                            ("one edge", [top_front])):
            r, f, _w = self.go("full round of " + what, full_round, None, edges=",".join(edges))
            self.undo_feature(f)

    # ----- Snap Fit -----
    def test_snap_fit(self):
        from headless.test_plastic import box
        App.closeDocument(self.doc.Name)
        self.doc = util.new_doc("Sn")
        self.body, self.pad = box(self.doc)  # 40 x 30 x 20, walls 2

        def line(a, b):
            return self.sketch("Hook", [Part.LineSegment(V(*a), V(*b))], z=20)
        on_rim = ((15, 2, 0), (25, 2, 0))
        for what, ends, over in (("defaults", on_rim, {}),
                                 ("thickness 0", on_rim, dict(thick="0 mm")),
                                 ("thickness 5 (past the wall)", on_rim, dict(thick="5 mm")),
                                 ("catch depth 0", on_rim, dict(catch_depth="0 mm")),
                                 ("catch depth 5", on_rim, dict(catch_depth="5 mm")),
                                 ("catch length 0", on_rim, dict(catch_length="0 mm")),
                                 ("catch length past the arm (12)", on_rim, dict(catch_length="12 mm")),
                                 ("above the rim 0", on_rim, dict(length="0 mm")),
                                 ("down the wall 0", on_rim, dict(overlap="0 mm")),
                                 ("down the wall 25 (past the floor)", on_rim, dict(overlap="25 mm")),
                                 ("fillet 3 (past the thickness)", on_rim, dict(fillet="3 mm")),
                                 ("a line off the box", ((60, 50, 0), (70, 50, 0)), {}),
                                 ("a line across the box", ((20, -5, 0), (20, 35, 0)), {})):
            r, f, _w = self.go("snap fit " + what, plastic.SNAP_FIT, None, sketch=line(*ends).Name, **over)
            self.undo_feature(f)

    # ----- Work features -----
    def test_work_plane_and_axis(self):
        xy = next(o for o in self.body.Origin.OriginFeatures if o.Role == "XY_Plane").Name
        for what, over in (("offset 0", dict(offset="0 mm")),
                           ("offset -1000", dict(offset="-1000 mm")),
                           ("count 0", dict(count="0")),
                           ("count -2", dict(count="-2")),
                           ("count 1.5", dict(count="1.5")),
                           ("turned 90 about X", dict(turn_x="90 °"))):
            r, f, _w = self.go("work plane " + what, work.PLANE, None, mode="offset", base=xy, **over)
        corner = "%s:Vertex1" % self.pad.Name
        self.go("work axis through the same point twice", work.AXIS, None, mode="two_points",
                points="%s,%s" % (corner, corner))
        self.go("work axis of two parallel planes", work.AXIS, None, mode="intersection", base=xy,
                base2=self.top())
        self.go("work plane midway between a plane and itself", work.PLANE, None, mode="midplane", base=xy, base2=xy)
        self.go("work plane through three points on a line", work.PLANE, None, mode="three_points",
                points=",".join("%s:Vertex%d" % (self.pad.Name, i) for i in (1, 1, 2)))
        self.go("work point where two parallel edges meet", work.POINT, None, mode="two_edges",
                edge=self.edge(self.pad, lambda e: abs(e.Length - 20) < 1e-6 and abs(e.CenterOfMass.z) < 1e-6
                               and abs(e.CenterOfMass.y) < 1e-6),
                edge2=self.edge(self.pad, lambda e: abs(e.Length - 20) < 1e-6 and abs(e.CenterOfMass.z - 10) < 1e-6
                                and abs(e.CenterOfMass.y) < 1e-6))

    # ----- Mirror of features -----
    def test_mirror_features(self):
        sk = self.sketch("Peg", [Part.Circle(V(3, 5, 0), V(0, 0, 1), 1.5)])
        peg = self.body.newObject("PartDesign::Pad", "PegPad")
        peg.Profile = sk
        peg.Length = 3
        self.body.Tip = peg
        self.doc.recompute()
        planes = {o.Role: o for o in self.body.Origin.OriginFeatures}
        through = self.body.newObject("PartDesign::Plane", "AtPeg")
        through.AttachmentSupport = [(planes["YZ_Plane"], "")]
        through.MapMode = "FlatFace"
        through.AttachmentOffset = App.Placement(V(0, 0, 3), App.Rotation())
        self.doc.recompute()
        mid = self.face(self.pad, lambda f: f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.x - 20) < 1e-6)
        for what, plane in (("about YZ (the copy lands off the part)", planes["YZ_Plane"].Name),
                            ("about a plane through the peg's middle (onto itself)", through.Name),
                            ("about the part's x = 20 face", mid),
                            ("about XY (the copy lands under the part)", planes["XY_Plane"].Name)):
            r, f, _w = self.go("mirror a peg " + what, patterns.MIRROR, None,
                               features=common.format_picks([(peg, "")]), plane=plane)
            if f is not None and f is not peg:
                self.undo_feature(f)

    # ----- Sweep with a wall -----
    def test_sweep_hollow(self):
        prof = self.sketch("SwP", [Part.Circle(V(40, 0, 0), V(0, 0, 1), 2)], z=0)
        path = self.sketch("SwPath", [Part.LineSegment(V(40, 0, 0), V(40, 20, 0))], z=0, role="XZ_Plane")
        for wall, ends in (("0.5 mm", "both_open"), ("0 mm", "both_open"), ("1.99 mm", "both_open"),
                           ("2 mm", "both_open"), ("3 mm", "both_open"), ("-1 mm", "both_open"),
                           ("0.5 mm", "end_closed"), ("0.5 mm", "start_closed")):
            r, f, _w = self.go("hollow sweep of a 4 mm circle, wall %s, ends %s" % (wall, ends), shapes.SWEEP, None,
                               profile=prof.Name, path=path.Name, hollow=True, wall=wall, ends=ends)
            self.undo_feature(f)


if __name__ == "__main__":
    unittest.main()
