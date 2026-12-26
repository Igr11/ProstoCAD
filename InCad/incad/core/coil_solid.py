"""Coil from a drawn section of its wire: the profile carried round the axis and along it, `pitch` a turn, `height` in
all; right or left hand; its ends open, closed (their turns rest on the next) or closed and ground flat. The profile
keeps standing in a plane through the axis (a screw motion). Coil from the spring's circle is incad.core.spring_solid.

No Qt here."""
import math

import FreeCAD as App
import Part

from incad.core import spring_solid

V = App.Vector
THROUGH_ITSELF = ("The coil runs through itself (its turns touch or overlap, or its profile crosses the axis): make the "
                  "pitch larger than the profile is high, or move the profile off the axis")
ON_AXIS = ("The profile is the wire's own section, not the size of the coil: draw it beside the axis, on a plane the "
           "axis lies in (for Z: XZ or YZ), or choose Make by Circle")
ENDS = ("open", "closed", "ground")
GAP = 0.02  # mm between a closed end's turns (nearer, joining it to a part failed)


def _spine(origin, z, x, radius, steps, left):
    """A helix about the axis, one edge a turn; steps: (turns, their pitch)."""
    sign = -1.0 if left else 1.0
    y = z.cross(x)
    base = App.Matrix(x.x, y.x, z.x, origin.x, x.y, y.y, z.y, origin.y, x.z, y.z, z.z, origin.z, 0, 0, 0, 1)
    edges, turn, up = [], 0.0, 0.0
    for part, pitch in steps:
        piece = Part.makeHelix(pitch, part * pitch, radius, 0.0, bool(left))
        place = App.Matrix()
        place.rotateZ(sign * 2 * math.pi * turn)
        place.move(V(0, 0, up))
        piece.transformShape(base.multiply(place), True)
        edges += piece.Edges
        turn += part
        up += part * pitch
    return Part.Wire(edges)


def _turns(turns, pitch):
    out = []
    while turns > 1e-9:
        out.append((min(1.0, turns), pitch))
        turns -= 1.0
    return out


def tool(faces, point, direction, pitch, height, left=False, ends="open", end_turns=1.0):
    """The Coil's own solid. point, direction: the axis; the coil grows along `direction`. The height stays with
    closed ends: `end_turns` turns at each end of the profile's own height."""
    if not faces:
        raise ValueError("The profile sketch has no closed outline to coil")
    if pitch <= 1e-9:
        raise ValueError("Pitch must be above zero")
    if height <= 1e-9:
        raise ValueError("Height must be above zero")
    z = V(direction).normalize()
    area = sum(f.Area for f in faces)
    c = V()
    for f in faces:
        c += f.CenterOfMass * (f.Area / area)
    origin = point + z * (c - point).dot(z)
    out = c - origin
    radius = out.Length
    if radius < 1e-6:
        raise ValueError(ON_AXIS)
    x = out * (1.0 / radius)
    seen = []
    for f in faces:  # how far the profile reaches along the axis, and whether it crosses the axis
        for e in f.OuterWire.Edges:
            for p in e.discretize(24):
                q = p - origin
                if q.dot(x) <= 1e-9:
                    raise ValueError(THROUGH_ITSELF)
                seen.append(q.dot(z))
    reach = max(seen) - min(seen)
    if height > pitch and reach >= pitch - 1e-9:
        raise ValueError(THROUGH_ITSELF)
    if height / pitch > spring_solid.MAX_TURNS:
        raise ValueError("%d turns are too many (at most %d): make the pitch larger"
                         % (round(height / pitch), spring_solid.MAX_TURNS))
    if ends not in ("closed", "ground"):
        steps = _turns(height / pitch, pitch)
    else:
        close = max(float(end_turns or 0.0), 0.0)
        tight = max(reach, 1e-3) + GAP
        middle = height - 2 * close * tight
        if close <= 0 or middle <= pitch * 0.25:
            raise ValueError("The closed ends take more than the height: make the height larger or the closed turns "
                             "fewer")
        end = _turns(close, tight)
        steps = end + _turns(middle / pitch, pitch) + end[::-1]
    spine = _spine(origin, z, x, radius, steps, left)
    failed = ValueError("The coil could not be made of this profile, pitch and height")
    made = None
    for f in faces:
        one = spring_solid.sweep(f.OuterWire, spine, z)
        for w in f.Wires:
            if one is not None and not w.isSame(f.OuterWire):
                hole = spring_solid.sweep(w, spine, z)
                one = one.cut(hole) if hole is not None else None
        if one is None:
            raise failed
        made = one if made is None else made.fuse(one)
    want = 2 * math.pi * radius * area * sum(p for p, _q in steps)  # the area carried round its centre
    if abs(made.Volume - want) > 0.02 * want or not made.isValid():
        raise failed
    if ends == "ground":
        made = spring_solid.flat_ends(made, origin, z, height, 2 * (radius + reach + 1.0), reach + 2.0)
    return made
