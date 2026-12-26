"""Move Face with the fillets and chamfers round the face (incad.core.move_face): they come off, the sharp face is
moved with its walls going on along their own surfaces (a slanted flat wall, a cone, a cylinder), and they are made
again at the new place, their sizes kept. A fillet pushed straight with its face hung over a wall with draft, or stood
inside it. Pure Part code, headless."""
import FreeCAD as App
import Part

from incad.core import move_face as mf
from incad.core.move_face import _ANG, _TOL, TOO_LARGE_MSG

NO_ROOM_MSG = "The fillet / chamfer round the face does not fit at its new place: try a smaller move"


class NoRoom(Exception):
    """The blends can't be made at the face's new place."""


# ----- small helpers -----
def _has(shapes, s):
    return any(s.isSame(x) for x in shapes)


def _touch(a, b):
    return any(_has(b.Edges, e) for e in a.Edges)


def _mid(edge):
    return edge.valueAt(0.5 * sum(edge.ParameterRange))


def _dist(shape, p):
    return shape.distToShape(Part.Vertex(p))[0]


def _normal_at(face, p):
    u, v = face.Surface.parameter(p)
    return face.normalAt(u, v)


def _height(face, n):
    return face.CenterOfMass.dot(n)


def _across(face, n):
    """A flat face square to the move (a floor, the top itself)."""
    return mf._is_plane(face) and abs(abs(mf._normal(face).dot(n)) - 1) < _ANG


def _off_surface(face, p):
    """How far the point is from the surface the face lies on."""
    if mf._is_plane(face):
        return abs((p - face.CenterOfMass).dot(mf._normal(face)))
    return face.Surface.projectPoint(p, "LowerDistance")


def _one_solid(shape):
    got = shape.Solids
    if len(got) != 1 or not got[0].isValid():
        raise ValueError(TOO_LARGE_MSG)
    return got[0]


def _rebuilt(faces, volume):
    """The solid of these faces, None unless it is sound and of the volume given."""
    try:
        shell = Part.Shell(faces)
        if not shell.isClosed():
            shell.sewShape(1e-4)
        solid = Part.Solid(shell)
        if solid.Volume < 0:
            solid.reverse()
        if solid.isValid() and solid.Shells[0].isClosed() and abs(solid.Volume - volume) <= 1e-6 * volume:
            return solid
    except Exception:
        pass
    return None


def _inner(face):
    """A point in the middle of the face's surface patch."""
    u0, u1, v0, v1 = face.ParameterRange
    return face.valueAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))


def _is_flat(face):
    """A free-form face that is flat: its poles lie in one plane (its trimmed edges may stray a hair off it)."""
    if mf._is_plane(face):
        return True
    if face.Surface.TypeId not in ("Part::GeomBSplineSurface", "Part::GeomBezierSurface"):
        return False
    c, n = face.CenterOfMass, _normal_at(face, face.CenterOfMass)
    return all(abs((p - c).dot(n)) < _TOL for row in face.Surface.getPoles() for p in row)


def _cylinder_of(face):
    """The cylinder a free-form face lies on (a rounded corner between two slanted walls), or None."""
    if face.Surface.TypeId != "Part::GeomBSplineSurface":
        return None
    r = _radius(face)
    if not r:
        return None
    u0, u1, v0, v1 = face.ParameterRange
    pts = [(face.valueAt(u, v), face.normalAt(u, v)) for u, v in (
        (u0 + (u1 - u0) * i / 4.0, v0 + (v1 - v0) * j / 4.0) for i in range(5) for j in range(5))]
    axis = max((pts[0][1].cross(n) for _p, n in pts[1:]), key=lambda w: w.Length)
    if axis.Length < 1e-3:
        return None
    axis.normalize()
    r = round(r, 3) if abs(round(r, 3) - r) < 2e-4 else r
    for way in (r, -r):
        c = pts[0][0] + pts[0][1] * way
        if all(abs((p - c - axis * (p - c).dot(axis)).Length - r) < 2e-4 for p, _n in pts):
            s = Part.Cylinder()
            s.Radius = r
            away = c - _inner(face)  # its seam on the far side of the face
            away = (away - axis * away.dot(axis)).normalize()
            s.transform(App.Placement(c, App.Rotation(away, axis.cross(away), axis)).toMatrix())
            return s
    return None


def _flat(shape, faces):
    """The solid with its flat free-form walls (a tapered Extrude's) as true planes, a rounded corner between them as
    a true cylinder, and the faces in it: the kernel runs those on exactly, a free-form wall a hair off or not at all.
    The solid itself when that can't be done."""
    old = shape.Faces
    new = []
    for f in old:
        if f.Surface.TypeId == "Part::GeomPlane" or not _is_flat(f):
            round_wall = _cylinder_of(f) if len(f.Wires) == 1 and not any(_touch(f, g) for g in faces) else None
            try:
                g = f
                if round_wall is not None:
                    rim = [Part.Edge(e.Curve, *e.ParameterRange) for e in f.OuterWire.Edges]  # (free of the old surface)
                    g = Part.Face(round_wall, Part.Wire(Part.sortEdges(rim)[0]))
                    g.validate()  # (the edges drawn on the new surface)
                if g is not f and _normal_at(g, _inner(f)).dot(_normal_at(f, _inner(f))) < 0:
                    g.reverse()
                new.append(g if g.isValid() and abs(g.Area - f.Area) < 1e-3 * f.Area else f)
            except Exception:
                new.append(f)
            continue
        try:
            n = _normal_at(f, f.CenterOfMass)
            g = Part.Face(Part.Plane(f.CenterOfMass, n), f.OuterWire)
            inner = [w for w in f.Wires if not w.isSame(f.OuterWire)]
            if inner:
                g = Part.makeFace([f.OuterWire] + inner, "Part::FaceMakerBullseye")
            if mf._normal(g).dot(n) < 0:
                g.reverse()
            new.append(g)
        except Exception:
            return shape, faces
    if len(shape.Solids) != 1 or all(a is b for a, b in zip(old, new)):
        return shape, faces
    solid = _rebuilt(new, shape.Volume)
    if solid is None or len(solid.Faces) != len(old):
        return shape, faces
    out = []
    for f in faces:
        got = [g for g in solid.Faces if mf._is_plane(g) and (g.CenterOfMass - f.CenterOfMass).Length < 1e-5
               and mf._normal(g).dot(mf._normal(f)) > 1 - _ANG and abs(g.Area - f.Area) < 1e-4 * f.Area]
        if len(got) != 1:
            return shape, faces
        out.append(got[0])
    return solid, out


def _cones_joined(solid):
    """Neighbouring pieces of one cone made one face again (the kernel's refine leaves them apart)."""
    for _ in range(50):
        faces = solid.Faces
        cones = [f for f in faces if f.Surface.TypeId == "Part::GeomCone"]
        joined = None
        for i, a in enumerate(cones):
            for b in cones[i + 1:]:
                s, t = a.Surface, b.Surface
                if (s.Apex - t.Apex).Length > 1e-5 or abs(abs(s.Axis.dot(t.Axis)) - 1) > 1e-9 or not _touch(a, b):
                    continue
                pts = [p for f in (a, b) for e in f.Edges for p in e.discretize(5)]
                mid = s.parameter(a.CenterOfMass)[0] if a.ParameterRange[1] - a.ParameterRange[0] < 6.28 else None
                uv = [s.parameter(p) for p in pts]
                if mid is None:
                    lo, hi = a.ParameterRange[:2]
                else:
                    us = [u + 6.283185307179586 * round((mid - u) / 6.283185307179586) for u, _v in uv]
                    lo, hi = min(us), max(us)
                patch = s.toShape(lo, hi, min(v for _u, v in uv), max(v for _u, v in uv))
                if abs(patch.Area - a.Area - b.Area) > 1e-6 * patch.Area:
                    continue  # together no plain piece of the cone
                p = patch.valueAt(0.5 * (lo + hi), 0.5 * sum(patch.ParameterRange[2:]))
                if _normal_at(patch, p).dot(_normal_at(a, p)) < 0:
                    patch.reverse()
                joined = _rebuilt([f for f in faces if not f.isSame(a) and not f.isSame(b)] + [patch], solid.Volume)
                if joined is not None:
                    break
            if joined is not None:
                break
        if joined is None:
            return solid
        solid = joined
    return solid


# ----- which faces are blends -----
def _tangent_to(face, other):
    """`other` runs smoothly out of the flat `face` (a fillet)."""
    for e in face.Edges:
        if _has(other.Edges, e):
            try:
                if mf._normal(face).dot(_normal_at(other, _mid(e))) > 1 - 1e-4:
                    return True
            except Exception:
                continue
    return False


def fillets(shape, face, n):
    """The fillets tangent to the face, with the corner patches between two of them."""
    out = []
    for e in face.Edges:
        g = mf._neighbour(shape, face, e)
        if g is not None and not _has(out, g) and not mf._is_plane(g) and not mf._along(g, n) and _tangent_to(face, g):
            out.append(g)
    if out:
        out += [p for p, nbs in mf._corner_patches(shape, face)
                if not _has(out, p) and not mf._is_plane(p) and all(_has(out, g) for g in nbs)]
    return out


def chamfers(shape, face, n):
    """The chamfers round the face (its leaning neighbours whose far side meets a wall, not a floor), with the corner
    patches between them."""
    out = []
    for e in face.Edges:
        g = mf._neighbour(shape, face, e)
        if g is None or _has(out, g) or mf._along(g, n) or _tangent_to(face, g):
            continue
        ends = [v for x in g.Edges if _has(face.Edges, x) for v in x.Vertexes]
        far = [mf._neighbour(shape, g, x) for x in g.Edges
               if not _has(face.Edges, x) and not any(_has(ends, v) for v in x.Vertexes)]
        if far and all(h is not None and not _across(h, n) for h in far):
            out.append(g)
    if out:
        out += [p for p, nbs in mf._corner_patches(shape, face) if not _has(out, p) and all(_has(out, g) for g in nbs)]
    return out


def all_lean(shape, face, n):
    """Every wall round the face's outline leans, its fillets and chamfers looked through (a hole in the face may go
    straight down)."""
    blends = fillets(shape, face, n) + chamfers(shape, face, n)
    outer = face.OuterWire.Edges
    rim = outer + [e for b in blends if any(_has(b.Edges, x) for x in outer) for e in b.Edges]
    walls = [g for e in rim for g in shape.ancestorsOfType(e, Part.Face)
             if not g.isSame(face) and not _has(blends, g) and not _across(g, n)]
    return bool(walls) and not any(mf._along(g, n) for g in walls)


def upright(shape, face, n):
    """The face has fillets, nothing else leans round it, and every wall beyond them runs along the move: the group
    goes straight, as one piece."""
    own = fillets(shape, face, n)
    if not own:
        return False
    group = [face] + own
    for f in group:
        for e in f.Edges:
            for g in shape.ancestorsOfType(e, Part.Face):
                if not _has(group, g) and not mf._along(g, n):
                    return False
    return True


def _radius(face):
    """A fillet's radius: one of the surface's two main curvatures is the same everywhere; None when neither is."""
    s = face.Surface
    kind = s.TypeId
    if kind in ("Part::GeomCylinder", "Part::GeomSphere"):
        return s.Radius
    if kind == "Part::GeomToroid":
        return s.MinorRadius
    u0, u1, v0, v1 = face.ParameterRange
    a, b = [], []
    for i in (0.1, 0.3, 0.5, 0.7, 0.9):
        for j in (0.1, 0.5, 0.9):
            try:
                low, high = face.curvatureAt(u0 + (u1 - u0) * i, v0 + (v1 - v0) * j)
            except Exception:
                return None
            a.append(abs(low))
            b.append(abs(high))
    for ks in (a, b):
        if min(ks) > 1e-6 and max(ks) - min(ks) < 1e-3 * max(ks):
            return round(len(ks) / sum(ks), 4)
    return None


def _width(blend):
    """How far a blend reaches: a fillet's radius, a chamfer's area over its longest edge."""
    r = None if mf._is_plane(blend) else _radius(blend)
    return r or blend.Area / max(e.Length for e in blend.Edges)


# ----- the part without them -----
def _tops(shape, n, at):
    return [g for g in shape.Faces if mf._is_plane(g) and mf._normal(g).dot(n) > 1 - _ANG
            and abs(_height(g, n) - at) < 1e-5]


def _top_of(sharp, face, n):
    """The one flat face of `sharp` at the face's height and over it, or None."""
    got = [g for g in _tops(sharp, n, _height(face, n)) if g.common(face).Area > _TOL]
    return got[0] if len(got) == 1 else None


def _taken_off(shape, faces, blends, n):
    """The part without these blends, its walls and faces run on to sharp edges."""
    sharp = _one_solid(shape.defeaturing(blends))
    if any(_top_of(sharp, f, n) is None for f in faces):
        # walls that lean in run on till they meet, a roof over the face: what was added above the face goes
        added = sharp.cut(shape)
        size = 2 * sharp.BoundBox.DiagonalLength + 1
        roofs = [s for f in faces for s in added.common(mf._side_of(f, size, 1)).Solids]
        if roofs:
            sharp = sharp.cut(roofs)
    sharp = _one_solid(sharp.removeSplitter())  # (the walls' edges came in two pieces, cut where the blend began)
    room = sum(b.Area ** 1.5 if b.Surface.TypeId == "Part::GeomSphere" else b.Area * _width(b) for b in blends)
    if abs(sharp.Volume - shape.Volume) > 2 * room:  # only the blends' own corners were filled (cut)
        raise ValueError(TOO_LARGE_MSG)
    return sharp


def _cut_down(shape, face, blends, n, d):
    """(the part cut off square under the blends of its top `face`, or at the face's new place when that is lower, the
    flat face there, how far that one still has to go)."""
    top = _height(face, n)
    lows = [p.dot(n) for b in blends for e in b.Edges if not e.Degenerated for p in e.discretize(9)]
    if lows and max(lows) > top + 1e-6:
        raise ValueError(TOO_LARGE_MSG)  # a blend that rises from the face (a pocket's floor)
    at = min(min(lows) - 0.02 * (top - min(lows)) - 1e-3, top + d) if lows else top + d
    size = 2 * shape.BoundBox.DiagonalLength + 1
    sheet = Part.Plane(face.CenterOfMass + n * (at - top), n).toShape(-size, size, -size, size)
    caps = [s for s in shape.common(sheet.extrude(n * size)).Solids
            if any(g.common(face).Area > _TOL for g in _tops(s, n, top))]
    if len(caps) != 1:
        raise ValueError(TOO_LARGE_MSG)
    level = [g for g in caps[0].Faces if _across(g, n)]
    if len(level) != 2:  # something else of the part stands there or begins there
        raise ValueError(TOO_LARGE_MSG)
    foot = next((g for g in level if abs(_height(g, n) - at) < 1e-5), None)
    got = _one_solid(shape.cut(caps[0]).removeSplitter())
    flat = [g for g in _tops(got, n, at) if foot is not None and g.common(foot).Area > _TOL]
    if len(flat) != 1:
        raise ValueError(TOO_LARGE_MSG)
    return got, flat[0], top + d - at


# ----- the sharp part with its face moved -----
def _strip(wall, edge, n, d):
    """The piece of a cylinder's or a cone's own surface between an edge of it (square to the move) and the same edge
    at the new place."""
    s = wall.Surface
    u0, u1 = edge.ParameterRange
    pts = [edge.valueAt(u0 + (u1 - u0) * k / 8.0) for k in range(9)]
    at = [s.parameter(p) for p in pts]
    us = [at[0][0]]
    for u, _v in at[1:]:  # unrolled past the seam
        while u - us[-1] > 3.141592653589793:
            u -= 2 * 3.141592653589793
        while u - us[-1] < -3.141592653589793:
            u += 2 * 3.141592653589793
        us.append(u)
    lo, hi = min(us), max(us)
    vs = []
    for u, v in zip(us, (v for _u, v in at)):
        way = s.value(u, v + 1.0) - s.value(u, v)
        slope = way.dot(n)
        if abs(slope) < 0.05:
            raise ValueError(TOO_LARGE_MSG)
        vs += [v, v + d / slope]
    if s.TypeId == "Part::GeomCone":  # not past the cone's tip
        rs = [(s.value(us[0], v) - s.Apex).Length for v in vs]
        side = [(s.value(us[0], v) - s.Apex).dot(s.Axis) for v in vs]
        if min(rs) < 1e-3 or min(side) * max(side) <= 0:
            raise ValueError(TOO_LARGE_MSG)
    more = 0.0 if max(vs[0::2]) - min(vs[0::2]) < 1e-7 else 0.1 * (max(vs) - min(vs))  # aslant: trimmed after
    patch = s.toShape(lo, hi, min(vs) - more, max(vs) + more)
    if more:
        size = 2 * wall.BoundBox.DiagonalLength + 2 * abs(d) + patch.BoundBox.DiagonalLength
        patch = patch.common(Part.Plane(pts[0], n).toShape(-size, size, -size, size).extrude(n * d))
        if len(patch.Faces) != 1:
            raise ValueError(TOO_LARGE_MSG)
    return patch.Faces[0]


def _grown(shape, face, n, d):
    """The part with its flat face d further out, every wall round it going on along its own surface: the piece
    between is built from those surfaces themselves, so it merges with them."""
    rim = face.Edges

    def on_way(v):  # where the walls' own edge at this corner comes to the new place
        down = [e for e in shape.ancestorsOfType(v, Part.Edge) if not _has(rim, e)]
        if len(down) != 1 or not mf._straight(down[0]):
            raise ValueError(TOO_LARGE_MSG)
        a, b = down[0].Vertexes[0].Point, down[0].Vertexes[-1].Point
        w = (b - a).normalize()
        if abs(w.dot(n)) < 0.05:
            raise ValueError(TOO_LARGE_MSG)
        return v.Point + w * (d / w.dot(n))

    sides, far = [], []
    for e in rim:
        wall = mf._neighbour(shape, face, e)
        if wall is None:
            raise ValueError(TOO_LARGE_MSG)
        if mf._is_plane(wall) and mf._straight(e):
            a, b = e.Vertexes[0], e.Vertexes[-1]
            a2, b2 = on_way(a), on_way(b)
            if (b2 - a2).dot(b.Point - a.Point) <= _TOL:
                raise ValueError(TOO_LARGE_MSG)  # the walls met before the new place
            sides.append(Part.Face(Part.makePolygon([a.Point, b.Point, b2, a2, a.Point])))
        elif wall.Surface.TypeId in ("Part::GeomCylinder", "Part::GeomCone"):
            sides.append(_strip(wall, e, n, d))
        else:
            raise ValueError(mf.ROUND_MSG)
        at = _height(face, n) + d
        new = [x for x in sides[-1].Edges if all(abs(p.dot(n) - at) < 1e-6 for p in x.discretize(5))]
        if len(new) != 1:
            raise ValueError(TOO_LARGE_MSG)
        far.append(new[0])
    wires = [Part.Wire(g) for g in Part.sortEdges(far)]
    if not all(w.isClosed() for w in wires) or len(wires) != len(face.Wires):
        raise ValueError(TOO_LARGE_MSG)
    shell = Part.Shell([face.copy(), Part.makeFace(wires, "Part::FaceMakerBullseye")] + sides)
    shell.sewShape()
    piece = Part.Solid(shell)
    if piece.Volume < 0:
        piece.reverse()
    if not piece.isValid() or not piece.Shells[0].isClosed():
        raise ValueError(TOO_LARGE_MSG)
    got = _cones_joined(_one_solid(shape.fuse(piece).removeSplitter()))
    if abs(got.Volume - shape.Volume - piece.Volume) > 1e-6 * shape.Volume:
        raise ValueError(TOO_LARGE_MSG)
    return got


def _along_walls(sharp, tops, ds, n):
    """The sharp part with its face(s) moved, the walls going on along their slope: one face by the walls' own surfaces
    (cut square when it goes in), anything else as Smart moves it."""
    if all(abs(x) < _TOL for x in ds):
        return sharp
    if len(tops) == 1:
        try:
            return _grown(sharp, tops[0], n, ds[0]) if ds[0] > 0 else _cut_down(sharp, tops[0], [], n, ds[0])[0]
        except Exception:
            pass
    return _one_solid(mf._moved(sharp, tops, ds, n, "inventor"))


# ----- and the blends again -----
def _jobs(shape, faces, sharp, tops, blends, lower):
    """For each edge of the sharp faces: (which face, the wall across it, its middle, the kind of its blend or None,
    the blend's size)."""
    jobs = []
    for k, (f, top) in enumerate(zip(faces, tops)):
        for e in top.Edges:
            p, wall = _mid(e), mf._neighbour(sharp, top, e)
            if wall is None:
                raise ValueError(TOO_LARGE_MSG)
            mine = blends
            if lower:  # the face is under the blends: the one standing on this wall
                was = [w for w in shape.Faces if not _has(blends, w) and not w.isSame(f) and _dist(w, p) < 1e-5]
                mine = [b for b in blends if _touch(b, f) and any(_touch(b, w) for w in was)]
            if (lower and not mine) or (not lower and _dist(f, p) < 1e-5):  # sharp before too
                jobs.append((k, wall, p, None, None))
                continue
            b = min(mine, key=lambda x: _dist(x, p))
            if _tangent_to(f, b) or not _touch(f, b):
                r = _radius(b)
                exact = [x for x in blends if x.Surface.TypeId in ("Part::GeomCylinder", "Part::GeomToroid")]
                known = sorted(x for x in (_radius(x) for x in exact or blends) if x)
                if known and known[-1] - known[0] < 0.01 * known[0]:  # they are of one size: a free-form piece of a
                    one = known[len(known) // 2]                       # round has only near the one it was made with
                    r = one if r is None or abs(r - one) < 0.01 * one else r
                if r and abs(round(r, 3) - r) < 2e-4:
                    r = round(r, 3)
                if not r:
                    raise ValueError(TOO_LARGE_MSG)
                jobs.append((k, wall, p, "fillet", r))
            else:
                near = [x for x in b.Edges if _has(f.Edges, x)]
                ends = [v for x in near for v in x.Vertexes]
                away = [x for x in b.Edges if not _has(f.Edges, x) and not any(_has(ends, v) for v in x.Vertexes)]
                if not near or not away:
                    raise ValueError(TOO_LARGE_MSG)
                size = tuple(round(min(_dist(x, p) for x in side), 6) for side in (near, away))
                jobs.append((k, wall, p, "chamfer", size))
    return jobs


def _edges_at(shape, points):
    """The edges whose middles these points are."""
    def off(e, p):
        return 1e9 if e.Degenerated else (_mid(e) - p).Length
    return [min(shape.Edges, key=lambda e: off(e, p)) for p in points]


def _filleted(shape, todo):
    """The fillets, one size after the other from the largest (each size's edges in one go). Where the kernel spoils a
    corner (the same fillets, a hair apart on slanted planes), once more with every surface free-form."""
    for r in sorted({j[4] for _p, j in todo}, reverse=True):
        points = [p for p, j in todo if j[4] == r]
        try:
            shape = _one_solid(shape.makeFillet(r, _edges_at(shape, points)))
        except Exception:
            free = shape.toNurbs()
            shape = _one_solid(free.makeFillet(r, _edges_at(free, points)))
    return shape


def _chamfered(shape, todo, tops):
    sizes = {j[4] for _p, j in todo}
    if len(sizes) != 1:
        raise NoRoom()
    # the first size is measured on the first face the kernel finds at an edge: the moved faces come first
    first = [f for f in shape.Faces if _has(tops, f)]
    solid = Part.Solid(Part.Shell(first + [f for f in shape.Faces if not _has(tops, f)]))
    if solid.Volume < 0:
        solid.reverse()
    edges = _edges_at(solid, [p for p, _j in todo])
    near, away = next(iter(sizes))
    if abs(near - away) < 1e-5:
        return _one_solid(solid.makeChamfer(near, edges))
    return _one_solid(solid.makeChamfer(near, away, edges))


def _landed(made, top, n, d):
    """The face stands at its new place: a flat face there over its own outline."""
    target = top.translated(n * d)
    return any(g.common(target).Area > _TOL for g in _tops(made, n, _height(target, n)))


def again(shape, faces, ds, n, mode):
    """The part with the faces moved, their fillets (Together: and chamfers) taken off before and made again after."""
    shape, faces = _flat(shape, faces)
    blends = []
    for f in faces:
        for b in fillets(shape, f, n) + (chamfers(shape, f, n) if mode == "together" else []):
            if not _has(blends, b):
                blends.append(b)
    if not blends:
        return mf._moved(shape, faces, ds, n, "inventor") if len(faces) > 1 else \
            _along_walls(shape, faces, ds, n)
    lower = False
    try:
        sharp = _taken_off(shape, faces, blends, n)
        tops = [_top_of(sharp, f, n) for f in faces]
        if any(t is None for t in tops):
            raise ValueError(TOO_LARGE_MSG)
        for t in tops:
            for e in t.Edges:
                g = mf._neighbour(sharp, t, e)
                if g is not None and _across(g, n) and abs(_height(g, n) - _height(t, n)) < 1e-3:
                    raise ValueError(TOO_LARGE_MSG)  # a rim of it left apart
    except Exception:  # walls the kernel can't run on (a leaning round corner): cut off under the blends instead
        if len(faces) != 1 or any(not _tangent_to(faces[0], b) for b in blends if _touch(b, faces[0])):
            raise
        sharp, top, left = _cut_down(shape, faces[0], blends, n, ds[0])
        tops, ds, lower = [top], [left], True
    jobs = _jobs(shape, faces, sharp, tops, blends, lower)
    made = _along_walls(sharp, tops, ds, n)
    todo, moved = [], []  # (the middle of an edge, its job)
    for k, (f, x) in enumerate(zip(tops, ds)):
        for g in _tops(made, n, _height(f, n) + x):
            moved.append(g)
            for e in g.Edges:
                p = _mid(e)
                mine = [j for j in jobs if j[0] == k and _off_surface(j[1], p) < 1e-3]
                if mine:
                    todo.append((p, min(mine, key=lambda j: (j[2] + n * x - p).Length)))
    want = [j for j in jobs if j[3]]
    if any(not any(j is w for _p, j in todo) for w in want):
        raise NoRoom()
    todo = [q for q in todo if q[1][3]]
    kinds = {j[3] for j in want}
    if len(kinds) != 1:
        raise ValueError(TOO_LARGE_MSG)
    try:
        out = _filleted(made, todo) if kinds == {"fillet"} else _chamfered(made, todo, moved)
    except Exception:
        raise NoRoom()
    if not all(_landed(out, f, n, x) for f, x in zip(tops, ds)):
        raise NoRoom()
    return out
