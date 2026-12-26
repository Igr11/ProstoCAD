"""A faulty solid made sound where it can be, without changing its shape: a STEP's arcs and lines written as
splines that stray off their faces (the user's air.step: "STEP is for exchange between CAD programs... it has to
work"). Each spline edge that is a line or an arc within TOL is made exact; a round face whose edges were such
splines is cut again from its own surface by its parameter range (exact when it is a rectangle there); faces of no
area go; the faces are sewn again. The solid back unchanged when that doesn't give one sound solid of the same
volume."""
import Part

TOL = 1e-3  # mm: how far a spline may be from the line or arc it is taken for
MANY_FACES = 3000  # more (an STL's triangles): not looked at
_slow = []  # solids whose full check ran out of time: taken as they are, not checked again


def faulty(shape):
    from incad.core import full_check  # (in a process of its own, with a time limit: it never ended on some files)
    return full_check.faulty(shape)


def _exact(e):
    if type(e.Curve).__name__ != "BSplineCurve":
        return e.copy()
    a, b = e.FirstParameter, e.LastParameter
    pts = [e.valueAt(a + (b - a) * k / 16.0) for k in range(17)]
    if (pts[-1] - pts[0]).Length > 1e-9:
        line = Part.LineSegment(pts[0], pts[-1]).toShape()
        if max(line.distToShape(Part.Vertex(q))[0] for q in pts) < TOL:
            return line
    try:
        arc = Part.Arc(pts[0], pts[8], pts[16]).toShape()
        if max(arc.distToShape(Part.Vertex(q))[0] for q in pts) < TOL:
            return arc
    except Exception:
        pass
    return e.copy()


def _face(f):
    spline = any(type(e.Curve).__name__ == "BSplineCurve" for e in f.Edges)
    if not spline:
        return f.copy()
    if f.Surface.TypeId == "Part::GeomPlane":
        wires = [Part.Wire(Part.__sortEdges__([_exact(e) for e in w.Edges])) for w in f.Wires]
        return Part.Face(wires[0]) if len(wires) == 1 else Part.makeFace(wires, "Part::FaceMakerBullseye")
    u0, u1, v0, v1 = f.ParameterRange
    patch = f.Surface.toShape(u0, u1, v0, v1)
    if abs(patch.Area - f.Area) > 1e-3 * f.Area:
        raise ValueError("not a rectangle on its surface")
    return patch


_ROUND = ("Part::GeomCylinder", "Part::GeomCone", "Part::GeomSphere", "Part::GeomTorus",
          "Part::GeomSurfaceOfRevolution")


def _wraps(solid):
    """A round face that goes more than once round its axis (air.step, written by another CAD program: a dome of
    434 degrees beside a strip 1 mm wide). The kernel can't tell inside from outside there: a Boolean through it
    found no overlap, or said the solids only touch."""
    import math
    for f in solid.Faces:
        if f.Surface.TypeId in _ROUND:
            u0, u1 = f.ParameterRange[:2]
            if u1 - u0 > 2 * math.pi + 1e-6:
                return True
    return False


def unwrapped(solid):
    """`solid` with such faces joined with their neighbours on the same surface into whole ones (the same shape),
    or `solid` itself. Quick: looked at only when a face wraps."""
    if len(solid.Faces) > MANY_FACES or not _wraps(solid):
        return solid
    try:
        out = solid.removeSplitter()
        out = out.Solids[0] if out.ShapeType != "Solid" and len(out.Solids) == 1 else out
    except Exception:
        return solid
    a, b = out.BoundBox, solid.BoundBox  # (not the volume: the wrapped face's own was wrong, 2.07 for 2.75 litres)
    if out.ShapeType != "Solid" or not out.isValid() or _wraps(out) or out.Volume <= 0 or \
            max(abs(a.XMin - b.XMin), abs(a.YMin - b.YMin), abs(a.ZMin - b.ZMin), abs(a.XMax - b.XMax),
                abs(a.YMax - b.YMax), abs(a.ZMax - b.ZMax)) > TOL:
        return solid
    return out


def _tolerance_raised(solid):
    """`solid` with its edges' tolerance 1e-6 when that alone makes it pass the full check (an arc 1.02e-7 off its face
    at a tolerance of 1e-7 read as faulty, and every offset of the part then ran in a process of its own); else None."""
    try:
        copy = solid.copy()
        copy.limitTolerance(1e-6, 0, Part.Edge)  # (at least: a larger one stays)
        if copy.isValid() and faulty(copy) is False and abs(copy.Volume - solid.Volume) <= 1e-6 * abs(solid.Volume):
            return copy
    except Exception:
        pass
    return None


def healed(solid):
    """`solid` made sound (see the module), or `solid` itself."""
    return checked(solid)[0]


def checked(solid):
    """(healed(solid), is it still faulty): the full check, 15 s on an imported gear, made once for both (Shell
    checked the part again right after; the user: "why so many checks"). Not looked at (more than MANY_FACES): False."""
    if len(solid.Faces) > MANY_FACES or any(s.isSame(solid) for s in _slow):
        return solid, False
    whole = unwrapped(solid)
    if whole is not solid:  # its Booleans right again, though the full check may still find its splines off
        return whole, False
    bad = faulty(solid)
    if bad is None:  # out of time (full_check): taken as it is, and not asked again (5 s on every failed step)
        _slow.append(solid)
        del _slow[:-12]
    if not bad:
        return solid, False
    tight = _tolerance_raised(solid)
    if tight is not None:
        return tight, False
    try:
        faces = [_face(f) for f in solid.Faces if f.Area > 1e-6]
        sewn = Part.Compound(faces)
        sewn.sewShape(TOL)
        if len(sewn.Shells) != 1 or not sewn.Shells[0].isClosed():
            return solid, True
        out = Part.Solid(sewn.Shells[0])
        if out.Volume < 0:
            out.reverse()
    except Exception:
        return solid, True
    if not out.isValid() or faulty(out) or abs(out.Volume - solid.Volume) > 1e-4 * abs(solid.Volume):
        return solid, True
    return out, False
