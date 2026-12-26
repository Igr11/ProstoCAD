import unittest

import FreeCAD as App
from incad.core import model
from incad.features import common, dressup, kind_for
from headless import util


class DressUpTest(unittest.TestCase):
    def setUp(self):
        self.doc = util.new_doc("Du")
        self.body, self.pad = util.padded_part(self.doc, 10, incad=True)
        self.top_edges = ["Edge%d" % (i + 1) for i, e in enumerate(self.pad.Shape.Edges)
                          if abs(e.BoundBox.ZMin - 10) < 1e-6 and abs(e.BoundBox.ZMax - 10) < 1e-6]
        self.top_face = [i + 1 for i, f in enumerate(self.pad.Shape.Faces) if abs(f.CenterOfMass.z - 10) < 1e-6][0]

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def edges(self):
        return common.format_picks([(self.pad, e) for e in self.top_edges])

    def test_fillet(self):
        k = dressup.FILLET
        f = k.create(self.doc, self.body, None, dict(k.defaults(self.doc, self.body, None), edges=self.edges(),
                                                     radius="2 mm"))
        self.doc.recompute()
        self.assertAlmostEqual(f.Shape.Volume, 1951.56, places=1)
        self.assertIs(kind_for(f), k)
        self.assertEqual(k.read(self.doc, f)["radius"], "2 mm")
        model.set_model_parameter(self.doc, model.bound_parameter(f, "Radius"), "1 mm")
        self.assertGreater(f.Shape.Volume, 1951.56)

    def test_a_fillet_keeps_its_edges_when_the_part_gets_taller(self):
        """FreeCAD lost the vertical edges when the Pad was made higher ('?Edge1'), and the change was refused."""
        from incad.core import safe
        k = dressup.FILLET
        vertical = ["Edge%d" % (i + 1) for i, e in enumerate(self.pad.Shape.Edges)
                    if abs(e.BoundBox.ZLength - 10) < 1e-6]
        f = k.create(self.doc, self.body, None, dict(k.defaults(self.doc, self.body, None),
                                                     edges=common.format_picks([(self.pad, e) for e in vertical]),
                                                     radius="1 mm"))
        self.doc.recompute()
        r = safe.run_safely("Extrude", lambda: setattr(self.pad, "Length", 15), self.doc)
        self.assertTrue(r.ok, r.error)
        self.assertNotIn("Invalid", f.State)
        self.assertFalse([s for s in f.Base[1] if s.startswith("?")])
        self.assertAlmostEqual(f.Shape.BoundBox.ZLength, 15, places=6)

    def test_a_fillet_stays_on_its_edge_when_the_part_gets_wider(self):
        """The first repair took the nearest edge: the right-hand fillet jumped to the left-hand edge."""
        import Part
        from incad.core import safe
        k = dressup.FILLET
        right = ["Edge%d" % (i + 1) for i, e in enumerate(self.pad.Shape.Edges)
                 if abs(e.BoundBox.ZLength - 10) < 1e-6 and abs(e.BoundBox.XMin - 20) < 1e-6
                 and abs(e.BoundBox.YMin) < 1e-6]
        f = k.create(self.doc, self.body, None, dict(k.defaults(self.doc, self.body, None),
                                                     edges=common.format_picks([(self.pad, e) for e in right]),
                                                     radius="1 mm"))
        self.doc.recompute()
        sk = self.pad.Profile[0] if isinstance(self.pad.Profile, (tuple, list)) else self.pad.Profile

        def wider():
            sk.deleteAllGeometry()
            p = [App.Vector(0, 0, 0), App.Vector(30, 0, 0), App.Vector(30, 10, 0), App.Vector(0, 10, 0)]
            for i in range(4):
                sk.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
        r = safe.run_safely("Sketch", wider, self.doc)
        if r.ok:  # found again: on the right-hand edge, never another one
            e = f.Base[0].Shape.getElement(f.Base[1][0])
            self.assertAlmostEqual(e.BoundBox.XMin, 30, places=6)
        else:
            self.assertIn("pick the edges again", r.error)

    def test_a_fillet_on_a_pocket_rim_stays_when_the_pocket_gets_a_little_wider(self):
        """A 6 x 4 pocket with r1 on its rim, made 6.4 wide: its moved side shifted 0.02 of the part, past what a
        size change was let move an edge, and the change was refused. The edge on the same two faces is found."""
        import Part
        from incad.core import safe
        sk = self.body.newObject("Sketcher::SketchObject", "PS")
        sk.AttachmentSupport = [(self.pad, "Face%d" % self.top_face)]
        sk.MapMode = "FlatFace"

        def rect(w):
            p = [App.Vector(3, 3, 0), App.Vector(3 + w, 3, 0), App.Vector(3 + w, 7, 0), App.Vector(3, 7, 0)]
            sk.Geometry = [Part.LineSegment(p[i], p[(i + 1) % 4]) for i in range(4)]
        rect(6)
        pocket = self.body.newObject("PartDesign::Pocket", "Pocket")
        pocket.Profile, pocket.Length = sk, 5
        self.body.Tip = pocket
        self.doc.recompute()
        rim = ["Edge%d" % (i + 1) for i, e in enumerate(pocket.Shape.Edges)
               if abs(e.CenterOfMass.z - 10) < 1e-6 and 3 - 1e-6 <= e.CenterOfMass.x <= 9 + 1e-6
               and 3 - 1e-6 <= e.CenterOfMass.y <= 7 + 1e-6]
        self.assertEqual(len(rim), 4)
        k = dressup.FILLET
        f = k.create(self.doc, self.body, None, dict(k.defaults(self.doc, self.body, None), radius="1 mm",
                                                     edges=common.format_picks([(pocket, e) for e in rim])))
        self.doc.recompute()
        r = safe.run_safely("Sketch", lambda: rect(6.4), self.doc)
        self.assertTrue(r.ok, r.error)
        found = sorted((round(c.x, 3), round(c.y, 3)) for c in
                       (pocket.Shape.getElement(e).CenterOfMass for e in f.Base[1]))
        self.assertEqual(found, [(3.0, 5.0), (6.2, 3.0), (6.2, 7.0), (9.4, 5.0)])  # the new rim, all four

    def test_chamfer_types(self):
        k = dressup.CHAMFER
        for kind, volume in (("equal", 1971.33), ("two", 1945.33), ("angle", 1983.12)):
            f = k.create(self.doc, self.body, None, dict(k.defaults(self.doc, self.body, None), edges=self.edges(),
                                                         type=kind, size="1 mm", size2="2 mm", angle="30"))
            self.doc.recompute()
            self.assertAlmostEqual(f.Shape.Volume, volume, places=1, msg=kind)
            self.assertEqual(k.read(self.doc, f)["type"], kind)
            self.body.removeObject(f)
            self.doc.removeObject(f.Name)
            self.body.Tip = self.pad
            self.doc.recompute()

    def test_shell_inside_and_outside(self):
        k = dressup.SHELL
        face = "%s:Face%d" % (self.pad.Name, self.top_face)
        f = k.create(self.doc, self.body, None, dict(k.defaults(self.doc, self.body, None), faces=face,
                                                     thickness="1 mm", direction="inside"))
        self.doc.recompute()
        self.assertAlmostEqual(f.Shape.BoundBox.XLength, 20, places=3)
        f = k.update(self.doc, f, dict(k.read(self.doc, f), direction="outside"))
        self.doc.recompute()
        self.assertAlmostEqual(f.Shape.BoundBox.XLength, 22, places=3)

    def test_needs_edges(self):
        k = dressup.FILLET
        with self.assertRaises(ValueError):
            k.create(self.doc, self.body, None, k.defaults(self.doc, self.body, None))

    def test_edges_must_be_on_the_current_shape(self):
        import Part
        sk = self.body.newObject("Sketcher::SketchObject", "Cut")
        sk.AttachmentSupport = [(self.pad, "Face%d" % self.top_face)]
        sk.MapMode = "FlatFace"
        sk.addGeometry(Part.Circle(App.Vector(10, 5, 0), App.Vector(0, 0, 1), 2))
        pocket = self.body.newObject("PartDesign::Pocket", "Pocket")
        pocket.Profile = sk
        pocket.Length = 3
        self.body.Tip = pocket
        self.doc.recompute()
        k = dressup.FILLET
        with self.assertRaises(ValueError) as ctx:
            k.create(self.doc, self.body, None, dict(k.defaults(self.doc, self.body, None), edges=self.edges()))
        self.assertIn("current shape", str(ctx.exception))


class ShellSlantedInnerCornerTest(unittest.TestCase):
    """A flag-shaped plate (the user's sketch_bugs, 2026-11-28): a slanted side meets a straight one at an inner corner
    that is not square. Open on top, 2 mm walls: the hollow's corner is sharp and 2 mm from both sides; the walls
    bulged 1.2 mm into the hollow there."""

    def test_the_inner_corner_is_sharp_and_two_mm_from_both_sides(self):
        import Part
        from incad.core import shell_solid
        V = App.Vector
        outline = [V(17.51, 8.14, 0), V(-8.76, 8.14, 0), V(5, -1.59, 0), V(5, -8.17, 0), V(17.51, -8.17, 0)]
        plate = Part.Face(Part.makePolygon(outline + [outline[0]])).extrude(V(0, 0, 3))
        top = [f for f in plate.Faces if abs(f.CenterOfMass.z - 3) < 1e-9]
        shell, _how = shell_solid.make(plate, top, 2.0)
        self.assertTrue(shell.isValid())
        hollow = plate.cut(shell)
        sides = [f for f in plate.Faces if abs(f.normalAt(0, 0).z) < 1e-9]
        for f in sides:
            self.assertGreater(hollow.distToShape(f)[0], 2 - 1e-6)
        self.assertFalse(shell.isInside(V(7.3, -0.3, 2.5), 1e-7, True), "the wall bulges into the hollow at the corner")
        self.assertTrue(shell.isInside(V(6.9, -0.6, 2.5), 1e-7, True), "the wall at the corner is too thin")


class ShellBeforeThreadTest(unittest.TestCase):
    """The user's real part: the kernel can't shell it once the thread is in. shell_before_thread puts End of
    Part above the thread, shells there (the picked top face mapped onto the earlier feature), and moves End of
    Part back, as one undo step; the chain after it recomputes."""

    def setUp(self):
        import os
        path = os.path.join(os.path.dirname(__file__), "..", "gui", "data", "p2_test_reordered.FCStd")
        self.doc = App.openDocument(os.path.abspath(path))
        self.doc.UndoMode = 1
        self.doc.recompute()

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def _values(self, body, thickness):
        tip = body.Tip
        top = max((i for i, f in enumerate(tip.Shape.Faces) if abs(f.normalAt(0, 0).z - 1) < 1e-6),
                  key=lambda i: tip.Shape.Faces[i].Area) + 1
        return {"faces": "%s:Face%d" % (tip.Name, top), "thickness": thickness, "direction": "inside"}

    def test_the_real_part_is_shelled_before_its_thread(self):
        """A 1.5 mm wall used to end in invalid solids further down; made as the part less its hollow it goes through."""
        from incad.core import document, safe
        body = document.primary_body(self.doc)
        whole = body.Tip.Shape.copy()
        r = safe.run_safely("Shell", lambda: dressup.shell_before_thread(self.doc, body, self._values(body, "1.5 mm"),
                                                                         search=False), self.doc)
        self.assertTrue(r.ok, r.error)
        made = body.Tip.Shape
        self.assertTrue(made.isValid())
        self.assertEqual(len(made.Solids), 1)
        self.assertAlmostEqual(made.Volume, 2631.4, 0)
        self.assertLess(made.cut(whole).Volume, 1e-3)
        self.assertTrue(any(o.TypeId in dressup.SHELL.TYPES and dressup.SHELL.claims(o) for o in body.Group))

    def test_the_real_part_rolls_back_when_a_step_fails_on_the_hollowed_part(self):
        """With a 1 mm wall the Shell computes, but a step after it can't be made on it: without the search the step
        rolls back and says which feature fails."""
        from incad.core import document, safe
        body = document.primary_body(self.doc)
        tip = body.Tip
        n0 = self.doc.UndoCount
        r = safe.run_safely("Shell", lambda: dressup.shell_before_thread(self.doc, body, self._values(body, "1 mm"),
                                                                         search=False), self.doc)
        self.assertFalse(r.ok)
        self.assertIn("then fails on the hollowed part", r.error)  # (the Fillet)
        self.assertEqual(self.doc.UndoCount, n0, "rolled back: no step")
        self.assertFalse(any(o.TypeId in dressup.SHELL.TYPES and dressup.SHELL.claims(o) for o in body.Group))
        self.assertIs(body.Tip, tip)
        self.assertTrue(tip.Shape.isValid())

    def test_the_search_reports_that_no_wall_works_here(self):
        """This part refuses a wall of 1 mm and every thinner one: the search tries half and a quarter,
        then says so and rolls back."""
        from incad.core import document, safe
        body = document.primary_body(self.doc)
        tip = body.Tip
        n0 = self.doc.UndoCount
        r = safe.run_safely("Shell", lambda: dressup.shell_before_thread(self.doc, body, self._values(body, "1 mm")),
                            self.doc)
        self.assertFalse(r.ok)
        self.assertIn("and so do walls of 0.5 mm and 0.25 mm", r.error)
        self.assertEqual(self.doc.UndoCount, n0)
        self.assertFalse(any(o.TypeId in dressup.SHELL.TYPES and dressup.SHELL.claims(o) for o in body.Group))
        self.assertIs(body.Tip, tip)


class ShellOnOccTest(unittest.TestCase):
    """InCad's own Shell (incad.core.shell_solid): several walls open at once where FreeCAD's Thickness failed, and
    the closed hollow it can't make at all."""

    def setUp(self):
        import Part
        from incad.core import document
        self.doc = util.new_doc("Sh")
        self.body = document.make_part(self.doc)
        block = Part.makeBox(40, 30, 20)
        self.src = self.doc.addObject("Part::Feature", "Src")
        self.src.Shape = block.makeFillet(3, [e for e in block.Edges if abs(e.Vertexes[0].Point.z
                                                                             - e.Vertexes[-1].Point.z) > 1])
        self.body.BaseFeature = self.src
        self.doc.recompute()
        self.base = self.body.Tip  # the Solid's own base step: the faces are picked on it

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def faces(self, *where):
        """'top', 'x0' (the side at x = 0), 'x40' faces of the rounded block, as picks."""
        out = []
        for i, f in enumerate(self.src.Shape.Faces):
            b = f.BoundBox
            if f.Surface.TypeId != "Part::GeomPlane":
                continue
            if ("top" in where and abs(b.ZMin - 20) < 1e-6) or ("x0" in where and b.XMax < 1e-6) or \
                    ("x40" in where and b.XMin > 40 - 1e-6):
                out.append("%s:Face%d" % (self.base.Name, i + 1))
        return ",".join(out)

    def shell(self, faces, thickness="2 mm", direction="inside"):
        k = dressup.SHELL
        f = k.create(self.doc, self.body, None, dict(k.defaults(self.doc, self.body, None), faces=faces,
                                                     thickness=thickness, direction=direction, closed=not faces))
        self.doc.recompute()
        self.assertNotIn("Invalid", f.State, f.getStatusString())
        self.assertIs(kind_for(f), k)
        return f

    def test_top_and_a_side_open_on_a_rounded_block(self):
        """FreeCAD's Thickness failed here in every mode."""
        f = self.shell(self.faces("top", "x0"))
        s = f.Shape
        s.check(True)
        self.assertEqual(len(s.Solids), 1)
        self.assertLess(s.Volume, self.src.Shape.Volume * 0.5)
        self.assertEqual(dressup.SHELL.read(self.doc, f)["faces"], self.faces("top", "x0"))

    def test_two_opposite_walls_open(self):
        f = self.shell(self.faces("x0", "x40"))
        self.assertEqual(len(f.Shape.Solids), 1)
        self.assertAlmostEqual(f.Shape.BoundBox.XLength, 40, places=3)

    def test_no_opening_is_a_closed_hollow(self):
        f = self.shell("")
        self.assertEqual(len(f.Shape.Solids), 1)
        self.assertEqual(len(f.Shape.Shells), 2, "the outer skin and the cavity's")
        self.assertLess(f.Shape.Volume, self.src.Shape.Volume * 0.5)

    def test_a_block_rounded_all_round_is_hollowed_not_handed_back(self):
        """OCC's ThickSolid (intersection joins) returned the part itself; it was taken for the shell."""
        import Part
        from incad.core import shell_solid
        block = Part.makeBox(40, 30, 10)
        round_all = block.makeFillet(2, block.Edges)
        top = [f for f in round_all.Faces if f.Surface.TypeId == "Part::GeomPlane" and f.CenterOfMass.z > 9.9]
        shape, how = shell_solid.make(round_all, top, 1.0, True)
        self.assertLess(shape.Volume, round_all.Volume * 0.5, how)

    def test_outside_with_the_top_open(self):
        f = self.shell(self.faces("top"), thickness="1 mm", direction="outside")
        b = f.Shape.optimalBoundingBox()  # (BoundBox is loose on round faces)
        self.assertAlmostEqual(b.XLength, 42, places=2)
        self.assertAlmostEqual(b.ZMax, 20, places=3)  # open at the top: the wall ends level with the part
        self.assertAlmostEqual(b.ZMin, -1, places=3)


class ShellOnImportedTest(unittest.TestCase):
    """A part built on an imported one (the user's Loft on an imported gear: its Shell hollowed all 270 faces of the
    gear and took 20 minutes): only the built part is hollowed, the import stays solid, the wall stands on it and
    grows into one with it; the full check made once; Esc stops it. A Shell saved before (no mark) is made as it
    was."""

    def setUp(self):
        import Part
        from incad.core import document
        self.doc = util.new_doc("ShI")
        self.body = document.make_part(self.doc)
        self.src = self.doc.addObject("Part::Feature", "Imported")
        self.src.Shape = Part.makeBox(40, 30, 20)
        self.src.addProperty("App::PropertyString", "InCadImported")
        setattr(self.src, "InCadImported", "/somewhere/gear.step")
        self.body.BaseFeature = self.src
        self.box = self.body.newObject("PartDesign::AdditiveBox", "Box")  # built on top: 20 x 10 x 15
        self.box.Length, self.box.Width, self.box.Height = 20, 10, 15
        self.box.Placement = App.Placement(App.Vector(10, 10, 20), App.Rotation())
        self.doc.recompute()
        self.assertAlmostEqual(self.box.Shape.Volume, 24000 + 3000, places=3)

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def face(self, z):
        return "%s:Face%d" % (self.box.Name, [i + 1 for i, f in enumerate(self.box.Shape.Faces)
                                              if f.Surface.TypeId == "Part::GeomPlane"
                                              and abs(f.CenterOfMass.z - z) < 1e-6][0])

    def shell(self, faces, direction="inside"):
        k = dressup.SHELL
        f = k.create(self.doc, self.body, None, dict(k.defaults(self.doc, self.body, None), faces=faces,
                                                     thickness="1 mm", direction=direction, closed=not faces))
        self.doc.recompute()
        return f

    def test_inside_the_built_part_only(self):
        import time
        t = time.time()
        f = self.shell(self.face(35))
        self.assertNotIn("Invalid", f.State, f.getStatusString())
        self.assertLess(time.time() - t, 30)
        s = f.Shape
        self.assertEqual(len(s.Solids), 1)
        # the import whole (24000) + the box's walls, open at the top, its floor 1 mm on the import: 3000 - 18 x 8 x 14
        self.assertAlmostEqual(s.Volume, 24000 + 3000 - 18 * 8 * 14, places=2)
        self.assertTrue(getattr(f, dressup.BUILT_MARK))
        self.assertTrue(getattr(f, dressup.SHELL_MARK).startswith("built part"))

    def test_outside_stops_at_the_import(self):
        f = self.shell(self.face(35), direction="outside")
        self.assertNotIn("Invalid", f.State, f.getStatusString())
        s = f.Shape
        self.assertEqual(len(s.Solids), 1)
        # the import whole + a 1 mm wall round the box (22 x 12 - 20 x 10) x 15, none of it inside the import
        self.assertAlmostEqual(s.Volume, 24000 + (22 * 12 - 20 * 10) * 15, places=2)
        self.assertAlmostEqual(s.optimalBoundingBox().ZMin, 0, places=3)

    def test_a_new_wall_does_not_take_the_import_away_again(self):
        from incad.core import shell_solid
        calls, real = [], shell_solid._built_pieces
        shell_solid._built_pieces = lambda *a: calls.append(1) or real(*a)
        try:
            f = self.shell(self.face(35))
            k = dressup.SHELL
            k.update(self.doc, f, dict(k.read(self.doc, f), thickness="2 mm"))
            self.doc.recompute()
        finally:
            shell_solid._built_pieces = real
        self.assertNotIn("Invalid", f.State, f.getStatusString())
        self.assertEqual(len(calls), 1)
        self.assertAlmostEqual(f.Shape.Volume, 24000 + 3000 - 16 * 6 * 13, places=2)

    def _job(self, t, faces=None):
        """make_built() as the Shell window runs it: Pending while the job runs, then the answer."""
        import time
        from incad.core import shell_solid
        top = faces if faces is not None else \
            [g for g in self.box.Shape.Faces if abs(g.CenterOfMass.z - 35) < 1e-6]
        shell_solid.BACKGROUND["on"] = True
        try:
            with self.assertRaises(shell_solid.Pending):
                shell_solid.make_built(self.box.Shape, self.src.Shape, top, t, True)
            end = time.time() + 120
            while not shell_solid.poll():
                self.assertLess(time.time(), end, "the job never ended")
                time.sleep(0.05)
            return shell_solid.make_built(self.box.Shape, self.src.Shape, top, t, True)
        finally:
            shell_solid.BACKGROUND["on"] = False
            shell_solid.stop()

    def test_the_background_job_makes_the_same_wall(self):
        from incad.core import shell_solid
        shape, how = self._job(1.0)
        self.assertEqual(len(shape.Solids), 1)
        self.assertAlmostEqual(shape.Volume, 24000 + 3000 - 18 * 8 * 14, places=2)
        top = [g for g in self.box.Shape.Faces if abs(g.CenterOfMass.z - 35) < 1e-6]
        here, _ = shell_solid.make_built(self.box.Shape, self.src.Shape, top, 1.0, True)
        self.assertAlmostEqual(shape.Volume, here.Volume, places=4)
        self.assertTrue(how.startswith("built part"))

    def test_a_new_value_stops_the_job_running(self):
        from incad.core import shell_solid
        top = [g for g in self.box.Shape.Faces if abs(g.CenterOfMass.z - 35) < 1e-6]
        shell_solid.BACKGROUND["on"] = True
        try:
            with self.assertRaises(shell_solid.Pending):
                shell_solid.make_built(self.box.Shape, self.src.Shape, top, 1.0, True)
            first = shell_solid._JOB["job"]
            with self.assertRaises(shell_solid.Pending):
                shell_solid.make_built(self.box.Shape, self.src.Shape, top, 2.0, True)
            self.assertIsNotNone(first.proc.poll(), "the job for 1 mm was stopped")
            self.assertIsNot(shell_solid._JOB["job"], first)
            self.assertEqual(shell_solid._JOB["job"].key[-2], 2.0)
            shell_solid.stop()
            self.assertFalse(shell_solid.running())
        finally:
            shell_solid.BACKGROUND["on"] = False
            shell_solid.stop()

    def test_an_error_comes_back_in_words(self):
        with self.assertRaises(ValueError) as e:
            self._job(50.0)  # (a wall far thicker than the box)
        self.assertIn("couldn't hollow", str(e.exception))

    def test_a_face_of_the_import_is_refused(self):
        from incad.core import shell_solid
        bottom = [g for g in self.box.Shape.Faces if abs(g.CenterOfMass.z) < 1e-6]
        with self.assertRaises(ValueError) as e:
            shell_solid.make_built(self.box.Shape, self.src.Shape, bottom, 1.0, True)
        self.assertIn("Pick a face of the part built in ProstoCAD", str(e.exception))

    def test_the_full_check_once(self):
        from incad.core import heal, shell_solid
        calls, real = [], heal.faulty
        heal.faulty = lambda s: calls.append(1) or real(s)
        try:
            top = [g for g in self.box.Shape.Faces if abs(g.CenterOfMass.z - 35) < 1e-6]
            shell_solid.make_built(self.box.Shape, self.src.Shape, top, 1.0, True)
        finally:
            heal.faulty = real
        self.assertEqual(len(calls), 1)

    def test_esc_stops_it(self):
        from incad.core import safe, shell_solid
        real = safe.stop_if_esc

        def esc(what="the computation"):
            raise safe.Stopped("Stopped %s (Esc)" % what)
        safe.stop_if_esc = esc
        try:
            top = [g for g in self.box.Shape.Faces if abs(g.CenterOfMass.z - 35) < 1e-6]
            with self.assertRaises(safe.Stopped):
                shell_solid.make_built(self.box.Shape, self.src.Shape, top, 1.0, True)
            with self.assertRaises(safe.Stopped):
                shell_solid.make(self.box.Shape, top, 1.0, True)
        finally:
            safe.stop_if_esc = real

    def test_a_shell_saved_before_is_made_as_it_was(self):
        f = self.shell(self.face(35))
        new = f.Shape.Volume
        setattr(f, dressup.BUILT_MARK, False)  # (a Shell saved before has no mark: getattr gives False the same)
        f.touch()
        self.doc.recompute()
        self.assertNotIn("Invalid", f.State, f.getStatusString())
        self.assertLess(f.Shape.Volume, new - 1000, "the whole part hollowed, the import too")


class ShellBeforeThreadShaftTest(unittest.TestCase):
    """A plain shaft with a thread: the Shell goes before the thread and the thread still cuts the tube."""

    def setUp(self):
        from headless import test_thread
        self.doc = util.new_doc("SbT")
        from incad.core import document
        self.body = document.make_part(self.doc)
        self.shaft = test_thread.shaft(self.doc, self.body)
        self.cyl_face = test_thread.cyl_face

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def test_shell_lands_before_the_thread(self):
        from incad.core import document, safe
        from incad.features import thread
        v = dict(thread.defaults(self.doc, self.body, None), face=self.cyl_face(self.shaft, 5),
                 standard="iso", size="M10", clearance="0 mm")
        thread.create(self.doc, self.body, None, v)
        self.doc.recompute()
        tip = self.body.Tip
        top = max((i for i, f in enumerate(tip.Shape.Faces) if abs(f.normalAt(0, 0).z - 1) < 1e-6),
                  key=lambda i: tip.Shape.Faces[i].Area) + 1
        values = {"faces": "%s:Face%d" % (tip.Name, top), "thickness": "1 mm", "direction": "inside"}
        r = safe.run_safely("Shell", lambda: dressup.shell_before_thread(self.doc, self.body, values), self.doc)
        self.assertTrue(r.ok, r.error)
        group = list(self.body.Group)
        f = r.value
        self.assertLess(group.index(f), group.index(next(o for o in group if o.TypeId.endswith("Helix"))))
        self.assertIs(self.body.Tip, tip)
        self.assertTrue(tip.Shape.isValid() and tip.Shape.Volume > 0)
