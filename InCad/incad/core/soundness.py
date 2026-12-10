"""OpenCASCADE's full check (faces that cross themselves, edges off their faces), asked for as little as can be: a shape
checked once is not checked again, and of a step's result only the faces it made or cut, with the faces near them: the
rest is the part before it, unchanged, and what was wrong in that is not this step's doing. (The whole check took 1.5
to 4 s on parts with letters, two or three times for one OK.)"""
import FreeCAD as App
import Part

_slow = []  # shapes whose full check ran out of time, and the steps built on them: not checked again
_known = []  # [(shape, faulty)], the last ones: the shape is kept, so its faces stay the ones looked at
KEEP = 12


def forget():
    """A fillet, chamfer, shell or draft was computed: OpenCASCADE may have changed a shape it was built on in place."""
    del _known[:]
    del _valids[:]


def _whole(shape):
    from incad.core import full_check  # (in a process of its own, with a time limit: it never ended on some files)
    return full_check.faulty(shape)


def faulty(shape, base=None):
    """True when the full check finds faults in `shape`; base: the shape it was made from (only what differs is looked
    at first, and a fault found there is confirmed on the whole shape)."""
    for s, f in _known:
        if s.isSame(shape):
            return f
    if base is not None and any(s.isSame(base) for s in _slow):  # its part ran out of time once: not checked again
        bad = None
    else:
        part = _changed(shape, base) if base is not None else None
        bad = _whole(part) if part is not None else True
        if bad:  # (a fault in what changed is confirmed on the whole shape)
            bad = _whole(shape)
    if bad is None:  # out of time (full_check): taken as sound, and so is every step built on it (the user, 2026-12-09:
        _slow.append(shape)  # 5 s more on each step of the gas fill valve)
        del _slow[:-KEEP]
        bad = False
    if App.GuiUp:  # (forget() is the shell's to call)
        _known.append((shape, bad))
        del _known[:-KEEP]
    return bad


_valids = []


def valid(shape):
    """shape.isValid(), once per shape."""
    for s in _valids:
        if s.isSame(shape):
            return True
    ok = shape.isValid()
    if ok and App.GuiUp:
        _valids.append(shape)
        del _valids[:-KEEP]
    return ok


def _print(face):
    """What tells a face of the part before from a new one: its kind, corners and the length of its edges. Not its
    box: a spline face's box is loose and came out other after a Boolean though the face was the same (a thread's 128
    faces all looked new, and every step checked the whole part: 7 s on the user's box with tapped holes)."""
    try:
        kind = face.Surface.TypeId
    except Exception:
        kind = ""
    try:
        length = round(sum(e.Length for e in face.Edges), 4)
    except Exception:
        length = None
    return (kind, len(face.Edges), tuple(sorted((round(v.X, 5), round(v.Y, 5), round(v.Z, 5)) for v in face.Vertexes)),
            length)


def _planes(faces):
    out = []
    for f in faces:
        try:
            srf = f.Surface
            if srf.TypeId == "Part::GeomPlane":
                out.append((srf.Axis, srf.Axis.dot(srf.Position), f.BoundBox))
        except Exception:
            pass
    return out


def _trimmed(face, planes):
    """A flat face that is a face of before cut smaller: it meets nothing it did not meet, but where it was cut (along
    the faces that cut it)."""
    try:
        srf = face.Surface
        if srf.TypeId != "Part::GeomPlane":
            return False
        bb, n, at = face.BoundBox, srf.Axis, srf.Axis.dot(srf.Position)
        for axis, d, box in planes:
            c = axis.dot(n)
            if abs(abs(c) - 1) < 1e-9 and abs(d - c * at) < 1e-6 and \
                    box.XMin - 1e-4 <= bb.XMin and box.XMax + 1e-4 >= bb.XMax and box.YMin - 1e-4 <= bb.YMin and \
                    box.YMax + 1e-4 >= bb.YMax and box.ZMin - 1e-4 <= bb.ZMin and box.ZMax + 1e-4 >= bb.ZMax:
                return True
    except Exception:
        pass
    return False


def _changed(shape, base):
    """The faces of `shape` that `base` has not, with those touching them, in one compound; None when that
    is most of it."""
    try:
        faces = shape.Faces
        if len(faces) < 30 or base is None or base.isNull() or not base.Solids:
            return None
        before = base.Faces
        had = {_print(f) for f in before}
        new = [f for f in faces if _print(f) not in had]
        if not new or 2 * len(new) > len(faces):
            return None
        planes = _planes(before)
        made = [f for f in new if not _trimmed(f, planes)]  # (a face of before only cut smaller brings no neighbours)
        if not made:
            return None
        # near: the faces that touch the new ones (an edge in common, or crossing them: a hole cut into a hole beside
        # it). Not every face in their grown boxes: a pocket through a box with tapped holes took in all the thread's
        # faces, and the whole part was checked (7 s a step)
        known = {f.hashCode() for f in new}
        boxes = []
        for f in made:
            bb = f.BoundBox
            bb.enlarge(0.05)
            boxes.append((f, bb))
        near = [f for f in faces if f.hashCode() not in known
                and any(bb.intersect(f.BoundBox) and m.distToShape(f)[0] < 0.05 for m, bb in boxes)]
        if 10 * (len(new) + len(near)) > 8 * len(faces):
            return None
        return Part.makeCompound(new + near)
    except Exception:
        return None
