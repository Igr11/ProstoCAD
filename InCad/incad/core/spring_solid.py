"""Coil from a circle: a circle of a sketch on any plane is the spring's diameter, outside or inside; the axis stands
on the sketch through its centre. The wire is round, its turns a pitch apart; it may widen or narrow to another diameter
(a cone), lie flat in the sketch (height 0: a spiral) and have its ends flat.

The wire's centre line is one smooth curve cut a turn a piece, the wire's round section carried along it square to it.
Coil from a drawn section of the wire is incad.core.coil_solid. The feature: incad.features.coil.

No Qt here."""
import math

import FreeCAD as App
import Part
import numpy as np

V = App.Vector
PER_TURN = 48      # points of the centre line to a turn
MAX_TURNS = 500
GAP = 0.02         # mm between a flat end's turns (nearer, joining it to a part failed)
EASE = 0.5         # turns a flat end takes to open to the pitch
NOTHING_CUT = "The coil cuts nothing: it does not reach the part"


class Spring:
    """The numbers of a spring, each worked out from the others; ValueError says what does not go together.
    calc: which of turns, pitch, height is worked out from the other two; height 0 (and not calc) lies flat, the pitch
    then the way from turn to turn in the plane, `outwards` or in. end_d: the other end's diameter (a cone) or None."""

    def __init__(self, diameter, wire, pitch=None, turns=None, height=None, calc="turns", inside=False, end_d=None,
                 outwards=True, flat_ends=False, end_turns=1.0):
        self.wire = w = float(wire)
        if diameter <= 1e-6:
            raise ValueError("The circle has no size")
        if w <= 1e-6:
            raise ValueError("Wire Ø must be above zero")
        side = 0.5 * w if inside else -0.5 * w
        self.inside, self.r0 = bool(inside), 0.5 * diameter + side
        self.flat = calc != "height" and abs(height or 0.0) <= 1e-9
        self.close = max(float(end_turns or 0.0), 0.0) if flat_ends and not self.flat else 0.0
        self.ground = bool(flat_ends) and not self.flat
        if (calc != "pitch" or self.flat) and (pitch or 0) <= 1e-6:
            raise ValueError("Pitch must be above zero")
        if (calc != "turns" or self.flat) and (turns or 0) <= 1e-3:
            raise ValueError("Turns must be above zero")
        least = max(min(self.r0, self.r0 if end_d is None else 0.5 * float(end_d) + side), 0.5 * w)
        tight = w / math.sqrt(max(1.0 - (w / (2 * math.pi * least)) ** 2, 0.1)) + GAP  # (a leaning wire is higher)
        ease = EASE if self.close > 0 else 0.0
        spent = 2 * self.close + 2 * ease          # turns the two ends take
        base = 2 * self.close * tight + ease * tight  # and their height, but for the pitch's share of it
        if self.flat:
            self.pitch, self.turns, self.height = float(pitch), float(turns), 0.0
            self.r1 = self.r0 + self.pitch * self.turns * (1 if outwards else -1)
        else:
            if calc == "turns":
                self.height, self.pitch = float(height), float(pitch)
                self.turns = (self.height - base - ease * self.pitch) / self.pitch + spent
            elif calc == "pitch":
                self.height, self.turns = float(height), float(turns)
                if self.turns - spent + ease <= 1e-6:
                    raise ValueError("The flat ends take all the turns: more Turns, or fewer Closed turns")
                self.pitch = (self.height - base) / (self.turns - spent + ease)
            else:
                self.pitch, self.turns = float(pitch), float(turns)
                self.height = base + (self.turns - spent + ease) * self.pitch
            if self.turns - spent < -1e-9 or self.turns <= 1e-3 or self.pitch <= 1e-6:
                raise ValueError("The flat ends take more than the height: make the Height larger or Closed turns fewer")
            self.r1 = self.r0 if end_d is None else 0.5 * float(end_d) + side
        if self.turns > MAX_TURNS:
            raise ValueError("%d turns are too many (at most %d): make the pitch larger" % (round(self.turns), MAX_TURNS))
        if self.flat and self.r1 <= 0.5 * w:
            raise ValueError("The spiral reaches its centre before its %g turns end: fewer Turns or a smaller Pitch" % self.turns)
        if min(self.r0, self.r1) <= 0.5 * w:
            raise ValueError("The wire is too thick for this diameter: it would reach the axis")
        self.tight, self.ease = tight, ease
        t = np.linspace(0.0, self.turns, max(int(self.turns * 24), 24) + 1)
        r, z = self.at(t)
        if self.turns > 1.0:  # turn beside turn: never nearer than the wire is thick
            a = t[t <= self.turns - 1.0]
            r2, z2 = self.at(a + 1.0)
            r1, z1 = self.at(a)
            gap = np.hypot(r2 - r1, z2 - z1)
            k = int(np.argmin(gap * np.cos(np.arctan2(z2 - z1, 2 * math.pi * np.minimum(r1, r2)))))
            near = float(gap[k])
            if near * math.cos(math.atan2(z2[k] - z1[k], 2 * math.pi * min(r1[k], r2[k]))) < w + 1e-3:
                raise ValueError("The turns touch: the wire is %g mm thick, turn from turn %.4g mm. Make the pitch larger "
                                 "or the wire thinner" % (w, near))

    def at(self, t):
        """(radius of the centre line, height) after t turns; before the start and past the end it runs straight on."""
        t = np.asarray(t, float)
        if self.flat:
            return self.r0 + (self.r1 - self.r0) * t / self.turns, np.zeros_like(t)
        p, q, c, e, n = self.pitch, self.tight, self.close, self.ease, self.turns

        def low(x):  # the height after x turns from a flat end
            if c <= 0:
                return p * x
            y = np.clip(x - c, 0.0, e)
            return q * np.minimum(x, c + e) + (p - q) * y * y / (2 * e) + p * np.maximum(x - c - e, 0.0)
        half = 0.5 * n
        z = np.where(t <= half, low(t), self.height - low(n - t))
        return self.r0 + (self.r1 - self.r0) * z / self.height, z

    def ends(self):
        """What the window says of it: outside Ø at each end."""
        return 2 * self.r0 + self.wire, 2 * self.r1 + self.wire


def line(sp, centre, axis, start, left=False, more=(0.0, 0.0)):
    """([edges] of the wire's centre line, a turn a piece; its length; its points). axis: the way it grows; start: the
    way from the centre to its first point; more: turns it runs on before the start and past the end."""
    z = V(axis).normalize()
    x = V(start) - z * V(start).dot(z)
    x.normalize()
    y = z.cross(x) * (-1.0 if left else 1.0)
    a, b = -float(more[0]), sp.turns + float(more[1])
    n = max(int(math.ceil((b - a) * PER_TURN)), 8)
    t = np.linspace(a, b, n + 1)
    r, h = sp.at(t)
    w = 2 * math.pi * t
    points = [centre + x * float(p) + y * float(q) + z * float(s) for p, q, s in zip(r * np.cos(w), r * np.sin(w), h)]
    whole = Part.BSplineCurve()
    try:
        whole.interpolate(Points=points, PeriodicFlag=False, Tolerance=1e-7)
    except Exception:
        raise ValueError("The coil's line could not be made of these numbers")
    knots = whole.getKnots()
    cuts = list(range(0, n, PER_TURN)) + [n]
    if len(cuts) > 2 and cuts[-1] - cuts[-2] < PER_TURN // 6:  # (no sliver of a turn at the end)
        del cuts[-2]
    edges = []
    for i, j in zip(cuts, cuts[1:]):
        piece = whole.copy()
        piece.segment(knots[i], knots[j])
        edges.append(piece.toShape())
    length = sum((q - p).Length for p, q in zip(points, points[1:])) * (1 + (2 * math.pi / PER_TURN) ** 2 / 24)
    return edges, length, points


def tool(sp, centre, axis, start, left=False, more=(0.0, 0.0)):
    """The spring as a solid."""
    z = V(axis).normalize()
    edges, length, points = line(sp, centre, z, start, left, more)
    way = edges[0].tangentAt(edges[0].FirstParameter)
    ring = Part.Wire([Part.Circle(points[0], way, 0.5 * sp.wire).toShape()])
    made = sweep(ring, Part.Wire(edges), z)
    want = math.pi * 0.25 * sp.wire ** 2 * length
    if made is None or not made.isValid() or abs(made.Volume - want) > 0.01 * want:
        raise ValueError("The coil could not be made of these numbers")
    if sp.ground:  # what stands past the sketch's plane and past the height taken off
        made = flat_ends(made, centre, z, sp.height, 2 * max(sp.r0, sp.r1) + 2 * sp.wire + 1.0, 2 * sp.wire + 2.0)
    return made


def sweep(wire, spine, z):
    """`wire` carried along `spine`, always turned the same way about z: one Solid, or None."""
    ps = Part.BRepOffsetAPI.MakePipeShell(spine)
    ps.setBiNormalMode(z)
    ps.add(wire, False, False)
    try:
        ps.build()
        ps.makeSolid()
        solids = ps.shape().Solids
    except Exception:
        return None
    if len(solids) != 1:
        return None
    return solids[0].reversed() if solids[0].Volume < 0 else solids[0]


def flat_ends(made, at, z, height, radius, reach):
    """The coil with what lies before `at` and past `height` along z taken off."""
    for p, way in ((at, -z), (at + z * height, z)):
        made = made.cut(Part.makeCylinder(radius, reach, p, way))
    left = [s for s in made.Solids if s.Volume > 1e-9]
    if len(left) != 1 or not left[0].isValid():
        raise ValueError("The ends could not be made flat")
    return left[0]


# ----- joined to the part, or cut out of it -----
def _mesh_volume(shape, fine):
    """The volume by triangles: the exact one is off by 2-4 % on a coil's faces once they are trimmed."""
    points, triangles = shape.copy().tessellate(fine)
    a = np.array([(p.x, p.y, p.z) for p in points])
    if not len(triangles):
        return 0.0
    t = np.array(triangles)
    return float(np.einsum("ij,ij->i", a[t[:, 0]], np.cross(a[t[:, 1]], a[t[:, 2]])).sum() / 6)


def combine(base, made, cut, fine):
    """(shape, how): the coil joined to the part or cut from it, as incad.core.extrude_solid.combine does, its result
    judged by a volume measured on triangles no further than `fine` from the shape."""
    from incad.core import extrude_solid
    word = "cut" if cut else "join"
    if base is None or not base.BoundBox.intersect(made.BoundBox):
        if cut and base is not None:
            raise ValueError(NOTHING_CUT)
        return extrude_solid.combine(base, made, word)
    vt, vb, vc = _mesh_volume(made, fine), _mesh_volume(base, fine), _mesh_volume(base.common(made), fine)
    if cut and vc < 1e-6 * vt:
        raise ValueError(NOTHING_CUT)
    want = vb - vc if cut else vb + vt - vc
    first = None
    for how, fuzzy in (("Boolean", 0.0), ("Boolean, fuzzy 1e-05 mm", 1e-5), ("Boolean, fuzzy 0.001 mm", 1e-3)):
        try:
            shape = base.cut(made, fuzzy) if cut else base.fuse(made, fuzzy)
        except Exception:
            continue
        if not shape.Solids or not shape.isValid() or \
                abs(_mesh_volume(shape, fine) - want) > 0.02 * vt + 1e-4 * vb:
            continue
        if not extrude_solid._faulty(shape, base):
            return extrude_solid.named(shape, base, made, word), how
        first = first or (shape, how)
    try:
        return extrude_solid.combine(base, made, word)
    except ValueError:
        if first is None:
            raise ValueError("The coil could not be %s the part soundly: change its height, pitch or wire a little"
                             % ("cut from" if cut else "joined to"))
        return extrude_solid.named(first[0], base, made, word), first[1]
