"""Coil by the spring's circle (its diameter outside or inside, a cone, a flat spiral, flat ends, a start, To, Cut into
the part) and by the wire's section (closed and ground ends); saved, opened, undone, edited, repeated; the plain words
when it cannot be made; a Coil of an older file (FreeCAD's Helix) stays as it is."""
import math
import os
import tempfile
import unittest

import FreeCAD as App
import Part

from incad.core import document, model, safe, spring_solid
from incad.features import coil, common, kind_for, kinds, patterns, shapes
from headless import util

V = App.Vector
Z = V(0, 0, 1)
WIRE = math.pi * 2.25 * math.hypot(2 * math.pi * 10.5, 8)  # a turn of Ø24 outside, wire 3, pitch 8


def ring(r, x=0, y=0):
    return Part.Circle(V(x, y, 0), Z, r)


class CoilTest(unittest.TestCase):
    def setUp(self):
        self.doc = util.new_doc("Co")
        self.body = document.make_part(self.doc)

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def sketch(self, *geos, role="XY_Plane", z=0.0, construction=()):
        sk = self.body.newObject("Sketcher::SketchObject", "S")
        sk.AttachmentSupport = [(next(o for o in self.body.Origin.OriginFeatures if o.Role == role), "")]
        sk.MapMode = "FlatFace"
        sk.AttachmentOffset = App.Placement(V(0, 0, z), App.Rotation())
        for i, g in enumerate(geos):
            sk.addGeometry(g, i in construction)
        self.doc.recompute()
        return sk

    def make(self, ok=True, **values):
        v = dict(coil.defaults(self.doc, self.body), **values)
        r = safe.run_safely("Coil", lambda: coil.create(self.doc, self.body, None, v), self.doc)
        if ok:
            self.assertTrue(r.ok, r.error)
            return r.value
        self.assertFalse(r.ok, "it was made")
        return r.error

    def edit(self, f, **values):
        v = dict(coil.read(self.doc, f), **values)
        r = safe.run_safely("Coil", lambda: coil.update(self.doc, f, v), self.doc)
        self.assertTrue(r.ok, r.error)
        self.sound(r.value)
        return r.value

    def sound(self, f):
        self.assertNotIn("Invalid", f.State, f.getStatusString())
        self.assertTrue(f.Shape.isValid())
        self.assertEqual(len(f.Shape.Solids), 1)

    def box(self, f):
        b = f.Shape.copy()
        b.tessellate(0.05)
        return b.BoundBox

    def block(self, size=40, high=30):
        sk = self.sketch(*[Part.LineSegment(V(*p, 0), V(*q, 0)) for p, q in zip(
            ((-20, -20), (20, -20), (20, 20), (-20, 20)), ((20, -20), (20, 20), (-20, 20), (-20, -20)))])
        pad = util.add_pad(self.body, sk, high)
        self.doc.recompute()
        return pad

    # ----- by the circle -----
    def test_outside_diameter_five_turns(self):
        f = self.make(circle=self.sketch(ring(12)).Name, wire="3 mm", pitch="8 mm", height="40 mm")
        self.sound(f)
        self.assertAlmostEqual(f.Shape.Volume / (5 * WIRE), 1, places=3)
        self.assertAlmostEqual(float(coil.read(self.doc, f)["turns"]), 5, places=9)
        self.assertEqual(coil.made_info(f), "Outside Ø 24, inside Ø 18")
        self.assertIs(kind_for(f), coil)
        self.assertEqual([k for k in kinds() if k.__name__.endswith(".coil")], [coil])
        self.assertIs(self.body.Tip, f)

    def test_edited_every_way(self):
        f = self.make(circle=self.sketch(ring(12)).Name, wire="3 mm", pitch="8 mm", height="40 mm")
        f = self.edit(f, dia="inside")
        self.assertEqual(coil.made_info(f), "Outside Ø 30, inside Ø 24")
        f = self.edit(f, calc="pitch", turns="8")
        self.assertEqual(coil.read(self.doc, f)["pitch"], "5 mm")
        f = self.edit(f, calc="height", pitch="6 mm")
        self.assertEqual(coil.read(self.doc, f)["height"], "48 mm")
        f = self.edit(f, cone=True, end_d="50 mm")
        self.assertEqual(coil.made_info(f), "Outside Ø 30 to 56, inside Ø 24")
        f = self.edit(f, end_d="12 mm", coil_ends="flat")
        b = self.box(f)
        self.assertAlmostEqual(b.ZMin, 0, places=3)
        self.assertAlmostEqual(b.ZMax, float(coil.read(self.doc, f)["height"].split()[0]), places=3)
        f = self.edit(f, coil_ends="normal", cone=False, hand="left", direction="flip")
        self.assertLess(self.box(f).ZMin, -40)
        self.assertEqual((coil.read(self.doc, f)["hand"], coil.read(self.doc, f)["direction"]), ("left", "flip"))

    def test_a_named_value_drives_it(self):
        f = self.make(circle=self.sketch(ring(12)).Name, wire="3 mm", pitch="8 mm", height="40 mm")
        model.set_model_parameter(self.doc, model.bound_parameter(f, "Height"), "24 mm")
        self.assertAlmostEqual(float(coil.read(self.doc, f)["turns"]), 3, places=9)
        self.assertAlmostEqual(f.Shape.Volume / (3 * WIRE), 1, places=3)

    def test_flat_spiral(self):
        for way, r, role, size in (("out", 6, "XZ_Plane", 26), ("in", 30, "YZ_Plane", 30)):
            f = self.make(circle=self.sketch(ring(r), role=role).Name, height="0 mm", turns="4", spiral=way)
            self.sound(f)
            b = self.box(f)
            flat, wide = (b.YLength, b.ZMax) if role == "XZ_Plane" else (b.XLength, b.YMax)
            self.assertAlmostEqual(flat, 2, delta=0.01)
            self.assertLess(wide, size + 0.01)
            self.assertGreater(max(b.XMax, b.YMax, -b.XMin, -b.YMin), size - 0.1)
            values = coil.read(self.doc, f)
            shown = {x.key for x in coil.FIELDS if common.shown(x, values)}
            self.assertIn("spiral", shown)
            self.assertFalse(shown & {"calc", "cone", "coil_ends", "direction"})
            util_drop(self.doc, self.body, f)

    def first(self, f):
        x = coil.spring_of(f)[3]
        return tuple(round(c, 4) + 0.0 for c in x)

    def test_start(self):
        sk = self.sketch(ring(12), Part.Point(V(0, 12, 0)))
        f = self.make(circle=sk.Name)
        self.assertEqual(self.first(f), (0, 1, 0))  # the point drawn on the circle
        f = self.edit(f, angle="90 °")
        self.assertEqual(self.first(f), (-1, 0, 0))
        x = next(o for o in self.body.Origin.OriginFeatures if o.Role == "X_Axis")
        f = self.edit(f, start=x.Name, angle="30 °")
        self.assertEqual(self.first(f), (.866, .5, 0))
        self.assertEqual(coil.read(self.doc, f)["start"], x.Name)
        z = next(o for o in self.body.Origin.OriginFeatures if o.Role == "Z_Axis")
        v = dict(coil.read(self.doc, f), start=z.Name)
        r = safe.run_safely("Coil", lambda: coil.update(self.doc, f, v), self.doc)
        self.assertIn("off the axis", r.error)

    def test_cut_goes_into_the_block_and_to_its_bottom(self):
        pad = self.block()
        whole = pad.Shape.Volume
        sk = self.sketch(ring(9), z=30)
        turn = math.pi * 4 * math.hypot(2 * math.pi * 7, 8)
        f = self.make(circle=sk.Name, wire="4 mm", pitch="8 mm", height="16 mm", operation="cut")
        self.sound(f)
        self.assertEqual(f.TypeId, coil.CUT)
        self.assertAlmostEqual((whole - spring_solid._mesh_volume(f.Shape, 0.05)) / turn, 2, delta=0.1)
        self.assertEqual(len(f.Shape.Faces) > 6, True)
        bottom = "%s:Face%d" % (pad.Name, next(i for i, x in enumerate(pad.Shape.Faces, 1)
                                               if x.CenterOfMass.z < 1e-6))
        f = self.edit(f, extent="to", to_face=bottom)
        self.assertAlmostEqual(float(coil.read(self.doc, f)["turns"]), 3.75, places=6)
        self.assertEqual(coil.read(self.doc, f)["to_face"], bottom)
        self.assertAlmostEqual((whole - spring_solid._mesh_volume(f.Shape, 0.05)) / turn, 3.75, delta=0.1)
        rim = [v for v in f.Shape.Vertexes if abs(v.Z) < 1e-6 and math.hypot(v.X, v.Y) < 12]
        self.assertTrue(rim, "it is not open at the bottom")

    def test_join_and_cut_switched(self):
        self.block()
        f = self.make(circle=self.sketch(ring(9), z=30).Name, wire="4 mm", pitch="8 mm", height="16 mm")
        self.sound(f)
        self.assertGreater(f.Shape.BoundBox.ZMax, 40)
        name = f.Label
        f = self.edit(f, operation="cut")
        self.assertEqual((f.TypeId, f.Label), (coil.CUT, name))
        self.assertAlmostEqual(self.box(f).ZMax, 30, places=3)
        f = self.edit(f, operation="join")
        self.assertEqual(f.TypeId, coil.JOIN)

    def test_flat_ends_join_a_block(self):
        self.block()
        f = self.make(circle=self.sketch(ring(9), z=30).Name, wire="3 mm", pitch="6 mm", height="30 mm",
                      coil_ends="flat")
        self.sound(f)
        self.assertAlmostEqual(self.box(f).ZMax, 60, places=3)

    def test_apart_from_the_part_is_its_own_solid(self):
        self.block()
        f = self.make(circle=self.sketch(ring(9, 60)).Name)
        self.sound(f)
        self.assertIsNot(f.getParentGeoFeatureGroup(), self.body)
        self.assertEqual(len(self.body.Shape.Solids), 1)
        self.assertEqual(coil.read(self.doc, f)["operation"], "new_solid")

    def test_new_solid_touching_the_block(self):
        """New Solid: through the block, on it, its sketch on the block's face, by the circle and by the section."""
        pad = self.block()
        whole = pad.Shape.Volume
        top = next(i for i, x in enumerate(pad.Shape.Faces, 1) if abs(x.CenterOfMass.z - 30) < 1e-6)
        sk = self.sketch(ring(9))
        sk.AttachmentOffset = App.Placement()
        sk.AttachmentSupport = [(pad, "Face%d" % top)]
        self.doc.recompute()
        bottom = "%s:Face%d" % (pad.Name, next(i for i, x in enumerate(pad.Shape.Faces, 1)
                                               if x.CenterOfMass.z < 1e-6))
        corner = "%s:Vertex%d" % (pad.Name, next(i for i, x in enumerate(pad.Shape.Vertexes, 1)
                                                 if x.X > 0 and x.Y > 0 and x.Z > 29))
        f = self.make(circle=sk.Name, wire="3 mm", pitch="8 mm", height="16 mm", operation="new_solid", start=corner)
        self.sound(f)
        own = f.getParentGeoFeatureGroup()
        self.assertIsNot(own, self.body)
        self.assertIs(sk.getParentGeoFeatureGroup(), own)
        self.assertIs(self.body.Tip, pad)
        self.assertAlmostEqual(self.body.Shape.Volume, whole, places=6)
        turn = math.pi * 2.25 * math.hypot(2 * math.pi * 7.5, 8)
        self.assertAlmostEqual(f.Shape.Volume / (2 * turn), 1, places=3)
        self.assertEqual(self.first(f), (.7071, .7071, 0))
        got = coil.read(self.doc, f)
        self.assertEqual((got["operation"], got["start"]), ("new_solid", corner))
        f = self.edit(f, extent="to", to_face=bottom)  # through the block to its far side
        self.assertAlmostEqual(self.box(f).ZMin, 0, delta=1.6)
        self.assertEqual(coil.read(self.doc, f)["to_face"], bottom)
        self.assertAlmostEqual(self.body.Shape.Volume, whole, places=6)
        for operation, word in (("join", "Boolean"), ("cut", "Boolean")):
            v = dict(coil.read(self.doc, f), operation=operation)
            r = safe.run_safely("Coil", lambda: coil.update(self.doc, f, v), self.doc)
            self.assertIn(word, r.error)
        pad.Length = 40  # the part changes: the sketch of a New Solid stays where it is (as Extrude's), the picks hold
        self.doc.recompute()
        self.sound(f)
        self.assertAlmostEqual(self.box(f).ZMax, 30, delta=1.6)
        side = self.sketch(ring(1, 28), role="XZ_Plane", z=20)  # round an edge of the block, 8 mm off it
        edge = "%s:Edge%d" % (pad.Name, next(i for i, x in enumerate(pad.Shape.Edges, 1) if all(
            abs(v.X - 20) + abs(v.Y + 20) < 1e-6 for v in x.Vertexes)))
        g = self.make(make="section", profile=side.Name, axis=edge, operation="new_solid")
        self.assertIsNot(g.getParentGeoFeatureGroup(), self.body)
        for length in (40, 50):
            pad.Length = length
            self.doc.recompute()
            self.sound(g)
            self.assertAlmostEqual(self.box(g).Center.x, 20, delta=0.5)
            self.assertEqual(coil.read(self.doc, g)["axis"], edge)

    def test_new_solid_undo_and_open(self):
        self.block()
        sk = self.sketch(ring(9), z=30)
        self.doc.UndoMode = 1
        f = self.make(circle=sk.Name, operation="new_solid")
        name, own, volume = f.Name, f.getParentGeoFeatureGroup().Name, f.Shape.Volume
        self.doc.undo()
        self.assertIsNone(self.doc.getObject(name))
        self.assertIsNone(self.doc.getObject(own))
        self.assertIs(sk.getParentGeoFeatureGroup(), self.body)
        self.doc.redo()
        path = os.path.join(tempfile.mkdtemp(), "own.FCStd")
        self.doc.saveCopy(path)
        d = App.openDocument(path)
        try:
            g = d.getObject(name)
            self.assertEqual(coil.read(d, g)["operation"], "new_solid")
            g.touch()
            d.recompute()
            self.assertNotIn("Invalid", g.State)
            self.assertAlmostEqual(g.Shape.Volume, volume, places=3)
        finally:
            App.closeDocument(d.Name)

    def test_to_a_point_and_a_face_of_another_solid(self):
        other = document.new_solid(self.doc)
        box = other.newObject("PartDesign::AdditiveBox", "Box")
        box.Length = box.Width = 60
        box.Placement = App.Placement(V(-30, -30, 24), App.Rotation())
        self.doc.recompute()
        face = "%s:Face%d" % (box.Name, next(i for i, x in enumerate(box.Shape.Faces, 1)
                                             if abs(x.CenterOfMass.z - 24) < 1e-6))
        f = self.make(circle=self.sketch(ring(12)).Name, wire="3 mm", pitch="8 mm", extent="to", to_face=face)
        self.assertAlmostEqual(float(coil.read(self.doc, f)["turns"]), 3, places=6)
        self.assertEqual(coil.read(self.doc, f)["to_face"], face)
        corner = "%s:Vertex%d" % (box.Name, next(i for i, x in enumerate(box.Shape.Vertexes, 1)
                                                 if abs(x.Z - 34) < 1e-6))
        f = self.edit(f, to_face=corner, start=corner)
        self.assertAlmostEqual(coil.spring_of(f)[0].height, 34, places=6)
        self.assertEqual(coil.read(self.doc, f)["start"], corner)

    def test_undo_save_and_open(self):
        sk = self.sketch(ring(12))
        self.doc.UndoMode = 1
        f = self.make(circle=sk.Name, wire="3 mm", pitch="8 mm", height="40 mm", cone=True, end_d="40 mm")
        name, volume, values = f.Name, f.Shape.Volume, coil.read(self.doc, f)
        self.doc.undo()
        self.assertIsNone(self.doc.getObject(name))
        self.doc.redo()
        path = os.path.join(tempfile.mkdtemp(), "coil.FCStd")
        self.doc.saveCopy(path)
        d = App.openDocument(path)
        try:
            g = d.getObject(name)
            self.assertAlmostEqual(g.Shape.Volume, volume, places=3)
            self.assertIs(kind_for(g), coil)
            self.assertEqual(coil.read(d, g), values)
            g.touch()
            d.recompute()
            self.assertNotIn("Invalid", g.State)
            self.assertAlmostEqual(g.Shape.Volume, volume, places=3)
        finally:
            App.closeDocument(d.Name)

    def test_a_pattern_repeats_it(self):
        self.block()
        f = self.make(circle=self.sketch(ring(4, -12, -12), z=30).Name, wire="2 mm", pitch="4 mm", height="8 mm")
        one = f.Shape.Volume - 40 * 40 * 30
        k = patterns.RECT
        v = dict(k.defaults(self.doc, self.body, None), features=f.Name, count1="2", spacing1="24 mm", count2="1")
        keys = {x.key for x in k.FIELDS}
        v = {a: b for a, b in v.items() if a in keys}
        r = safe.run_safely("Pattern", lambda: k.create(self.doc, self.body, None, v), self.doc)
        self.assertTrue(r.ok, r.error)
        self.assertGreater(self.body.Shape.Volume - 40 * 40 * 30, 1.8 * one)

    def test_words(self):
        sk = self.sketch(ring(12)).Name
        self.assertIn("touch", self.make(False, circle=sk, wire="6 mm"))
        self.assertIn("too thick", self.make(False, circle=sk, wire="30 mm", pitch="50 mm"))
        self.assertIn("2 circles", self.make(False, circle=self.sketch(ring(5), ring(5, 30)).Name))
        self.assertIn("no circle", self.make(False, circle=self.sketch(Part.LineSegment(V(), V(9, 0, 0))).Name))
        self.assertIn("Pick the sketch", self.make(False))
        self.assertIn("Height", self.make(False, circle=sk, height="-5 mm"))
        self.assertIn("own section", self.make(False, make="section", profile=sk))
        self.assertEqual([o.Name for o in self.body.Group if coil.claims(o)], [])

    # ----- by the section -----
    def test_section(self):
        sk = self.sketch(ring(1, 20), role="XZ_Plane")
        turn = 2 * math.pi * 20 * math.pi
        f = self.make(profile=sk.Name)  # (a section given alone means Section)
        self.sound(f)
        self.assertEqual(f.MakeBy, "Section")
        self.assertAlmostEqual(f.Shape.Volume / (4 * turn), 1, places=3)
        self.assertEqual(coil.read(self.doc, f)["axis"], "")
        f = self.edit(f, height="33 mm", ends="closed")
        self.assertAlmostEqual(self.box(f).ZMin, -1, places=2)
        f = self.edit(f, ends="ground", end_turns="1.5")
        self.assertAlmostEqual(self.box(f).ZMin, 0, places=3)
        self.assertAlmostEqual(self.box(f).ZMax, 33, places=3)
        self.assertIn("runs through itself", self.make(False, make="section", profile=sk.Name, pitch="1.9 mm"))

    def test_a_coil_of_an_older_file_stays_as_it_is(self):
        sk = self.sketch(ring(1, 20), role="XZ_Plane")
        k = shapes.COIL
        f = k.create(self.doc, self.body, None, dict(k.defaults(self.doc, self.body, None), profile=sk.Name))
        self.doc.recompute()
        self.assertEqual(f.TypeId, "PartDesign::AdditiveHelix")
        self.assertIs(kind_for(f), k)
        g = k.update(self.doc, f, dict(k.read(self.doc, f), height="10 mm"))
        self.doc.recompute()
        self.assertIs(g, f)
        self.assertAlmostEqual(f.Height.Value, 10, places=6)


def util_drop(doc, body, f):
    body.removeObject(f)
    doc.removeObject(f.Name)
    doc.recompute()


if __name__ == "__main__":
    unittest.main()
