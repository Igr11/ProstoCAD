"""The cutter of a Boolean's Cut with a clearance: what the tool really has inside the base, grown by the clearance.

Only the overlap is given the clearance: a part that merely rests on the base, or stands apart from it, cuts nothing
(a lid's flat rim on a plate cut its whole footprint a clearance deep). It is grown by OCC's offset with arc joins
(every point within the clearance, none farther); where OCC gives up (a dozen small fillets, a countersink, a dome),
by pieces: each face pushed out along its normals, tubes along the convex edges, balls at their ends. The faces that
only close the overlap where the base ends (its top plane, a pocket's wall) are no wall of the tool's and are not grown.
A cutter is taken only when the cut with it is sound, lies inside the base, and removes no less than the overlap and
no more than its grown volume."""
import FreeCAD as App
import Part

from incad.core import shell_solid

FUZZY = 1e-3                      # mm: the Boolean's own tolerance (features.combine.FUZZY)
RETRY_FUZZY = (1e-2, 5e-2)        # mm: after it, when a face lies on the other's
GROWN_FUZZY = (FUZZY, 1e-5, 1e-2, 5e-2)
OVERLAP_LEAST = 1e-3              # mm3: less common volume is a touch, not an overlap
TUBE_OVER = 1.002                 # a ring's torus a little fuller: tangent to the offset all round, the fuse took long
NOISY_POLES = 400                 # an edge of more poles and a tolerance over NOISY_FROM (786 poles at 7e-3 seen), or of a
NOISY_FROM, NOISY_TOL = 1e-3, 5e-2  # tolerance over NOISY_TOL, is noise: its face came out undrawn. 415 at 5e-6 is clean


def _compound(solids):
    return solids[0] if len(solids) == 1 else Part.makeCompound(solids)


def _sound(shape, a, b, op):
    """The result as its solids when it is valid and its volume fits the operation, else None."""
    if shape is None or shape.isNull():
        return None
    ss = [s for s in shape.Solids if s.Volume > 1e-9]
    if not ss or not shape.isValid():
        return None
    v, va, vb = sum(s.Volume for s in ss), a.Volume, b.Volume
    slack = 1e-6 * max(va, vb, 1.0)
    if op == "cut" and (v > va + slack or (len(ss) > 1 and v > va - 1e-5 * max(va, 1.0))):
        return None  # (several pieces and nothing removed: the tool's own lump was left beside the base)
    if op == "common" and v > min(va, vb) + slack:
        return None
    return _compound(ss)


def _op(a, b, op, fuzzies=(FUZZY,) + RETRY_FUZZY):
    """The first sound Boolean over the fuzzy values: (shape, fuzzy); ValueError when there is none."""
    for fz in fuzzies:
        shell_solid._stop()
        try:
            got = _sound(a.cut(b, fz) if op == "cut" else a.common(b, fz), a, b, op)
        except Exception as e:
            if shell_solid._stopped(e):
                raise
            got = None
        if got is not None:
            return got, fz
    raise ValueError("the Boolean leaves no sound solid here")


# ----- what of the tool lies in the base -----
def _points(face):
    """A few points inside the face."""
    out = []
    u0, u1, v0, v1 = face.ParameterRange
    for a, b in ((0.5, 0.5), (0.31, 0.37), (0.69, 0.37), (0.31, 0.66), (0.69, 0.66), (0.12, 0.13), (0.88, 0.86),
                 (0.13, 0.88), (0.87, 0.12), (0.5, 0.06), (0.5, 0.94), (0.05, 0.5), (0.95, 0.5)):
        u, v = u0 + (u1 - u0) * a, v0 + (v1 - v0) * b
        if face.isPartOfDomain(u, v):
            out.append(face.valueAt(u, v))
            if len(out) == 3:
                break
    if not out:  # a thin ring or sliver: the middles of its triangles
        pts, tris = face.tessellate(0.05)
        out = [(pts[i] + pts[j] + pts[k]) / 3.0 for i, j, k in tris[:3]]
    return out


def _on(points, faces, tol=2 * FUZZY):
    """Every point lies on one of the faces."""
    def near(p):
        v = None
        for f, box in faces:
            if box.isInside(p):
                v = v or Part.Vertex(p)
                if v.distToShape(f)[0] < tol:
                    return True
        return False
    return bool(points) and all(near(p) for p in points)


def _boxed(shape):
    out = []
    for f in shape.Faces:
        bb = f.BoundBox
        bb.enlarge(0.01)
        out.append((f, bb))
    return out


def clip_faces(part, base, tool):
    """The faces of the overlap that lie on the base's surface and not on the tool's: the base's own walls."""
    bf, tf = _boxed(base), _boxed(tool)
    out = []
    for f in part.Faces:
        pts = _points(f)
        if _on(pts, bf) and not _on(pts, tf):
            out.append(f)
    return out


def _tight(shape):
    return shape.optimalBoundingBox(False, False)


def _apart(a, b, gap=FUZZY):
    return a.XMin > b.XMax + gap or b.XMin > a.XMax + gap or a.YMin > b.YMax + gap or b.YMin > a.YMax + gap or \
        a.ZMin > b.ZMax + gap or b.ZMin > a.ZMax + gap


def overlap(base, tool):
    """What of the tool lies inside the base; None when nothing does (it rests on the base, or stands apart)."""
    if _apart(base.BoundBox, tool.BoundBox):
        return None
    try:
        want = base.Volume - _op(base, tool, "cut")[0].Volume  # (what the plain cut removes)
    except ValueError:
        want = None
    if want is not None and want < OVERLAP_LEAST:
        return None
    for fz in (FUZZY,) + RETRY_FUZZY:
        shell_solid._stop()
        try:
            ss = [s for s in base.common(tool, fz).Solids if s.Volume > OVERLAP_LEAST]
        except Exception as e:
            if shell_solid._stopped(e):
                raise
            continue
        if not ss:
            continue
        got = _compound(ss)
        if got.isValid() and (want is None or abs(sum(s.Volume for s in ss) - want) <= 0.005 * want + 0.01):
            return _compound(ss + _lost_places(base, tool, ss))
    raise ValueError("couldn't find what of the tool lies in the base")


def _lost_places(base, tool, found):
    """The slivers the fuzzy common left out (a fillet's foot 0.1 mm thick), looked for with no fuzzy value."""
    try:
        boxes = [_tight(s) for s in found]
        return [s for s in base.common(tool).Solids if s.Volume > OVERLAP_LEAST and s.isValid()
                and all(_apart(_tight(s), b) for b in boxes)]
    except Exception:
        return []


# ----- growing it -----
def _slab_out(face, d):
    """The solid between a face and itself pushed d along its outward normals."""
    if face.Surface.TypeId == "Part::GeomPlane":
        return face.extrude(shell_solid._normal(face) * d)
    off = face.makeOffsetShape(d, 1e-4, False, False, 0, 0, True)
    if off.isNull():
        raise ValueError("no slab")
    s = off.Solids[0] if off.Solids else Part.Solid(Part.Shell(off.Faces))
    if s.Volume < 0:
        s.reverse()
    return s


def _tube(edge, d):
    """The tube of radius d along an edge, None for an edge without length."""
    u0, u1 = edge.ParameterRange
    a, b = edge.valueAt(u0), edge.valueAt(u1)
    kind = edge.Curve.TypeId
    if kind == "Part::GeomLine":
        return Part.makeCylinder(d, (b - a).Length, a, b - a) if (b - a).Length > 1e-9 else None
    if kind == "Part::GeomCircle" and (b - a).Length < 1e-9 and edge.Curve.Radius > d * 1.0001:
        return Part.makeTorus(edge.Curve.Radius, d * TUBE_OVER, edge.Curve.Center, edge.Curve.Axis)
    tangent = edge.tangentAt(u0)
    if tangent.Length < 1e-12:
        return None
    disc = Part.Face(Part.Wire([Part.Circle(a, tangent, d).toShape()]))
    return Part.Wire([edge]).makePipe(disc)


def pieces(part, d, skip=()):
    """What together with `part` is it grown by d (arc joins): the slab of each face, the tubes along the convex
    edges, the balls at their ends; ValueError when one can't be made. `skip`: faces that are no wall of the tool's."""
    out = []
    owners = {}  # an edge's hash -> [(edge, [(face, is a wall of the tool's)])]
    for f in part.Faces:
        mine = not any(f.isSame(g) for g in skip)
        if mine:
            shell_solid._stop()
            out.append(_slab_out(f, d))
        for e in f.Edges:
            row = owners.setdefault(e.hashCode(), [])
            for entry in row:
                if entry[0].isSame(e):
                    entry[1].append((f, mine))
                    break
            else:
                row.append((e, [(f, mine)]))
    eps = 1e-3 * d
    balls = {}
    for e, pair in (entry for row in owners.values() for entry in row):
        if len(pair) != 2 or not (pair[0][1] or pair[1][1]) or e.Degenerated:
            continue
        u0, u1 = e.ParameterRange
        if abs(u1 - u0) < 1e-12:
            continue
        p = e.valueAt(0.5 * (u0 + u1))
        na, nb = (shell_solid._normal_at(f, p) for f, _mine in pair)
        # (two faces meeting at a knife's edge, a dome starting flat on a plane: the probes say nothing there)
        if (na + nb).Length >= 0.1 and (part.isInside(p + (nb - na) * eps, 1e-7, False) or
                                        part.isInside(p + (na - nb) * eps, 1e-7, False)):
            continue  # inward-turning: the slabs overlap there
        tube = _tube(e, d)
        if tube is not None:
            out.append(tube)
        for q in (e.valueAt(u0), e.valueAt(u1)):
            balls[(round(q.x, 6), round(q.y, 6), round(q.z, 6))] = q
    for q in balls.values():  # (their poles and seams off the part's planes)
        out.append(Part.makeSphere(d, q, App.Vector(0.36, 0.53, 0.77)))
    return out


def by_pieces(part, d, skip=()):
    """`part` grown by d as one solid fused of its pieces; None when no fuse is sound."""
    ps = pieces(part, d, skip)
    for batch in (True, False):  # one fuse of all is quick; where it comes back faulty, one piece at a time
        shell_solid._stop()
        try:
            if batch:
                cur = part.fuse(ps)
            else:
                cur = part
                for x in ps:
                    shell_solid._stop()
                    nxt = cur.fuse(x)
                    if not nxt.isValid() or nxt.Volume < cur.Volume - 1e-6:
                        nxt = cur.fuse(x, 1e-3)
                    cur = nxt
            cur = shell_solid._without_crumbs(cur)
            if len(cur.Solids) == 1 and cur.isValid():
                out = cur.removeSplitter()
                if out.isValid() and len(out.Solids) == 1:
                    return out.Solids[0]
        except Exception as e:
            if shell_solid._stopped(e):
                raise
    return None


def rounded(part, d):
    """OCC's offset of the part with arc joins, None when it gives no larger valid solid."""
    for inter in (False, True):
        shell_solid._stop()
        try:
            off = part.makeOffsetShape(d, 1e-3, inter, False, 0, 0)
            s = off.Solids[0] if off.Solids else Part.Solid(off.Shells[0])
            if s.isValid() and s.Volume > part.Volume:
                return s
        except Exception as e:
            if shell_solid._stopped(e):
                raise
    return None


# ----- the cut looked at -----
def _undrawn(shape):
    """Faces that get no triangles at the fineness a part is drawn with."""
    c = shape.copy()
    bb = c.BoundBox
    lin = max(0.01, (bb.XLength + bb.YLength + bb.ZLength) / 300.0 * 0.5)
    c.tessellate(lin)
    return sum(1 for f in c.Faces if not f.tessellate(lin)[1])


def _noisy(shape):
    for e in shape.Edges:
        try:
            c = e.Curve
        except Exception:
            continue
        if c.TypeId == "Part::GeomBSplineCurve" and (
                e.Tolerance > NOISY_TOL or (c.NbPoles > NOISY_POLES and e.Tolerance > NOISY_FROM)):
            return True
    return False


def _inside(result, base, tol=1e-3):
    if result.Volume > base.Volume + 1e-6 * max(1.0, base.Volume):
        return False
    r, b = _tight(result), _tight(base)
    return r.XMin >= b.XMin - tol and r.YMin >= b.YMin - tol and r.ZMin >= b.ZMin - tol and \
        r.XMax <= b.XMax + tol and r.YMax <= b.YMax + tol and r.ZMax <= b.ZMax + tol


def _fits(out, base, least, most):
    """The cut `out` is one to keep: inside the base, drawn whole, no less removed than the overlap, no more than it
    grown."""
    gone = base.Volume - out.Volume
    return least - 0.005 * least - 0.01 <= gone <= most + 0.01 and _inside(out, base) and not _noisy(out) and \
        _undrawn(out) == 0


def _fuller_ring(piece, more=1.02):
    """The whole torus of a tube along an arc, a little fuller, None for a piece that is no such tube."""
    if len(piece.Faces) > 3:
        return None
    for f in piece.Faces:
        s = f.Surface
        if s.TypeId == "Part::GeomToroid":
            return Part.makeTorus(s.MajorRadius, s.MinorRadius * more, s.Center, s.Axis)
    return None


def _cut_in_pieces(base, part, d, skip):
    """(the base cut by the part and then by each piece of its growth on its own, the volume cut with): where the
    fuse of the pieces came back faulty, each single cut is sound."""
    cur, vol, late = base, part.Volume, []
    for n, q in enumerate([part] + pieces(part, d, skip)):
        vol += q.Volume if n else 0.0
        ring = _fuller_ring(q) if n else None
        for cutting, fuzzies in ((q, (FUZZY,)), (ring, (FUZZY,)), (q, RETRY_FUZZY)):
            if cutting is None:
                continue
            try:
                cur = _op(cur, cutting, "cut", fuzzies)[0]
                break
            except ValueError:
                pass
        else:
            late.append(q)
    for q in late:
        cur = _op(cur, q, "cut")[0]
    return cur, vol


def _cutter_of(base, out):
    """What was removed from the base, as a cutter: the Boolean with it gives `out` again. None when it doesn't."""
    try:
        gone = _op(base, out, "cut")[0]
        again = _op(base, gone, "cut", (FUZZY,))[0]
    except ValueError:
        return None
    return gone if abs(again.Volume - out.Volume) <= 0.01 + 1e-6 * base.Volume and _undrawn(again) == 0 else None


def _ways(base, part, d, clip):
    """Each way gives (the grown part, None, None) or (None, the cut itself, the volume cut with)."""
    def fused(skip):
        return lambda: (by_pieces(part, d, skip), None, None)

    def each():
        return (None,) + _cut_in_pieces(base, part, d, clip)
    yield lambda: (rounded(part, d), None, None)
    if clip:  # (cut one by one first: the fuse of a dome's slab with its ring took 15 s, the cuts 2 s)
        yield each
    if all(f.Surface.TypeId == "Part::GeomPlane" for f in clip):
        yield fused(clip)
    if clip:
        yield fused(())


def _grown_place(base, part, d, clip):
    """The cutter for one place where the tool is in the base."""
    for way in _ways(base, part, d, clip):
        shell_solid._stop()
        try:
            grown, out, most = way()
            if out is None:
                if grown is None:
                    continue
                out, fz = _op(base, grown, "cut", GROWN_FUZZY)
                if not _fits(out, base, part.Volume, grown.Volume):
                    continue
                if fz == FUZZY:
                    return grown
            elif not _fits(out, base, part.Volume, most):
                continue
            made = _cutter_of(base, out)  # (sound only at another tolerance, or cut in pieces)
            if made is not None:
                return made
        except Exception as e:
            if shell_solid._stopped(e):
                raise
    raise ValueError("couldn't grow the part of the tool inside the base by %g mm" % d)


def _rim(part, clip):
    """The length of the rim where the tool leaves the base getting wider (a thread's flank, a cone standing on its
    point), 0 when it leaves straight or getting narrower."""
    length = 0.0
    for c in clip:
        for e in c.Edges:
            p = e.valueAt(0.5 * sum(e.ParameterRange))
            for f in part.Faces:
                if any(f.isSame(g) for g in clip) or not any(e.isSame(x) for x in f.Edges):
                    continue
                try:
                    if shell_solid._normal_at(f, p).dot(shell_solid._normal_at(c, p)) < -1e-3:
                        length += e.Length
                except Exception:
                    pass
    return length


def _whole_grown(base, tool, d, made, rim):
    """Where the tool gets wider on its way out of the base, the grown overlap leaves less than the clearance at the
    rim: the tool just past it was not grown (a threaded pin had 0.1 mm of 0.2 there). The tool itself grown then,
    when that takes no more than the rim's own bit extra: a foot resting on the base, or a hair over it, stays uncut."""
    try:
        grown = rounded(tool, d)
        if grown is None:
            return made
        out = _op(base, grown, "cut", (FUZZY,))[0]
        extra = base.cut(made, FUZZY).Volume - out.Volume
        if -1e-3 <= extra <= rim * d * d and _fits(out, base, 0.0, grown.Volume):
            return grown
    except Exception as e:
        if shell_solid._stopped(e):
            raise
    return made


def cutter(base, tool, d):
    """(what to cut the base with, the overlap's volume): None and 0 when the tool has nothing inside the base;
    ValueError when no way of growing it gives a sound cut."""
    part = overlap(base, tool)
    if part is None:
        return None, 0.0
    clip = clip_faces(part, base, tool)
    made = _all_places(base, part, d, clip)
    rim = _rim(part, clip)
    if rim > 0:
        made = _whole_grown(base, tool, d, made, rim)
    return made, part.Volume


def _all_places(base, part, d, clip):
    """The cutter for every place the tool is in the base: each on its own; places nearer each other than the
    clearance all together."""
    places = part.Solids
    if len(places) > 1:
        try:
            got = [_grown_place(base, s, d, [f for f in s.Faces if any(f.isSame(g) for g in clip)]) for s in places]
            one = got[0].fuse(got[1:], FUZZY)
            out = _op(base, one, "cut", (FUZZY,))[0]
            if one.isValid() and _fits(out, base, part.Volume, sum(g.Volume for g in got)):
                return one
        except ValueError:
            pass
    return _grown_place(base, part, d, clip)
