"""Dimensions to the model (the user: the Dimension tool takes any edge or corner of the part, no Project Geometry
first). FreeCAD's tool can't take a model element once it has a first pick (changing the sketch under it crashed
the Sketcher), so InCad stops it, reads the first pick from the tool's preview dimension, projects the model element
as construction and makes the dimension itself at the size it has now. One that would over-constrain the sketch is
a reference (Inventor's driven dimension)."""
LINE, POINT = "line", "point"
NONE = -2000  # Sketcher's GeoUndef in a Constraint
DIMENSIONS = ("Distance", "DistanceX", "DistanceY", "Radius", "Diameter", "Angle")


def preview_of(sk, name=None):
    """The tool's preview dimension while it has a first pick: the dimension `name` (InCad names it at once), else
    the last constraint when it is a dimension with no name yet; None."""
    cons = list(sk.Constraints)
    if name:
        c = next((c for c in cons if c.Name == name), None)
    else:
        c = cons[-1] if cons and not cons[-1].Name else None
    return c if c is not None and c.Type in DIMENSIONS else None


def first_pick(sk, c):
    """What the tool's preview dimension `c` measures: (LINE, geo) for a line's length, (POINT, geo, pos) for a
    point (a circle or arc: its centre), None for anything else."""
    geos = sk.Geometry
    def is_line(g):
        return 0 <= g < len(geos) and geos[g].TypeId == "Part::GeomLineSegment"
    if c.Type in ("Radius", "Diameter"):
        return (POINT, c.First, 3)
    if c.Type not in ("Distance", "DistanceX", "DistanceY"):
        return None
    if c.First == c.Second and {c.FirstPos, c.SecondPos} == {1, 2} and is_line(c.First):
        return (LINE, c.First)
    if c.Second in (NONE, -1) and c.FirstPos == 0 and is_line(c.First):
        return (LINE, c.First)
    if c.FirstPos in (1, 2, 3) and c.Second in (NONE, -1, -2):
        return (POINT, c.First, c.FirstPos)
    return None


def external_of(sk, obj, sub):
    """The geo id of the sketch's projection of `obj`'s `sub` (an edge or corner), found by where it lies; None."""
    import FreeCAD as App
    import Part
    try:
        elem = Part.getShape(obj, sub, needSubElement=True)
    except Exception:
        return None
    pts = [v.Point for v in elem.Vertexes]
    if elem.ShapeType == "Edge":
        pts.append(elem.valueAt(0.5 * (elem.FirstParameter + elem.LastParameter)))
    inv = sk.getGlobalPlacement().inverse()
    flat = [Part.Vertex(App.Vector(p.x, p.y, 0)) for p in (inv.multVec(q) for q in pts)]
    geos = list(sk.ExternalGeo)
    for i in range(2, len(geos)):
        try:
            shape = geos[i].toShape()
        except Exception:
            continue
        if flat and all(shape.distToShape(f)[0] < 1e-6 for f in flat) and \
                (geos[i].TypeId == "Part::GeomPoint") == (elem.ShapeType == "Vertex"):
            return -i - 1
    return None


def _target(sk, g):
    """A projected element as (LINE, g) or (POINT, g, pos)."""
    geo = sk.ExternalGeo[-g - 1]
    if geo.TypeId == "Part::GeomLineSegment":
        return (LINE, g)
    if geo.TypeId == "Part::GeomPoint":
        return (POINT, g, 1)
    return (POINT, g, 3)  # a circle or arc: its centre


def _parallel(sk, a, b):
    def direction(g):
        geo = sk.Geometry[g] if g >= 0 else sk.ExternalGeo[-g - 1]
        d = geo.EndPoint - geo.StartPoint
        return d.normalize() if d.Length > 1e-12 else d
    return abs(direction(a).cross(direction(b)).Length) < 1e-9


def _point(sk, g, pos):
    return sk.getPoint(g, pos)


def _line(sk, g):
    return _point(sk, g, 1), _point(sk, g, 2)


def _to_line(p, a, b):
    d = b - a
    return abs(d.cross(p - a).Length / d.Length) if d.Length > 1e-12 else (p - a).Length


def constraint(sk, first, target_geo):
    """The Sketcher constraint from `first` (first_pick) to the projected element `target_geo`, at the size the
    sketch has now."""
    import math
    import Sketcher
    t = _target(sk, target_geo)
    if first[0] == LINE and t[0] == LINE:
        a, b = _line(sk, first[1])
        c, d = _line(sk, t[1])
        if _parallel(sk, first[1], t[1]):
            return Sketcher.Constraint("Distance", first[1], 1, t[1], _to_line(a, c, d))
        u, v = b - a, d - c
        return Sketcher.Constraint("Angle", first[1], t[1], math.atan2(u.cross(v).z, u.dot(v)))
    if first[0] == LINE:
        a, b = _line(sk, first[1])
        return Sketcher.Constraint("Distance", t[1], t[2], first[1], _to_line(_point(sk, t[1], t[2]), a, b))
    p = _point(sk, first[1], first[2])
    if t[0] == LINE:
        c, d = _line(sk, t[1])
        return Sketcher.Constraint("Distance", first[1], first[2], t[1], _to_line(p, c, d))
    return Sketcher.Constraint("Distance", first[1], first[2], t[1], t[2], (p - _point(sk, t[1], t[2])).Length)


def add(sk, first, target_geo):
    """Add the dimension at the size the sketch has now; (index, driving). It is a reference when it would
    over-constrain the sketch (Inventor's driven dimension). The caller recomputes."""
    c = constraint(sk, first, target_geo)
    if abs(c.Value) < 1e-9:
        raise ValueError("They touch: nothing to dimension")
    i = sk.addConstraint(c)
    if sk.solve() != 0:
        sk.setDriving(i, False)
        sk.solve()
        return i, False
    return i, True
