"""Shell by cells: the wall of a part the kernel's own offset can't hollow (faces that meet all but along each other,
a guided loft on a block). Inside walls, sharp corners. No Qt here.
1. Every face that stays gives a sheet: its surface moved t into the part, reaching past the face's outline.
   Flat, round (cylinder, sphere, torus): the exact surface, whole. Any other: a spline through points of the moved
   surface; where two such sheets meet, each is cut at their meeting line (the mitre) and they are sewn into one.
2. A kept face that comes to a removed one: its sheet is carried on to the removed face, or the wall ends square.
3. The sheets cut the part into cells.
4. A cell no nearer than t to the kept skin is the hollow.
5. The wall: the part less the hollow.
`shell(part, removed, t)` -> the wall, sound and even by the checks here; ValueError in plain words."""
import math
from collections import deque

import numpy as np

import FreeCAD as App
import Part

from incad.core import shell_solid as sh

SMOOTH = math.radians(1.0)  # two faces meeting under this angle all along an edge run on smoothly
GRID = 25  # points along a side to start with
MISS = 5e-4  # mm: more points where a cubic through the neighbours misses the moved surface by more
THIN = 0.05  # mm: rows of points nearer than this to the row before are left out
STALL = 0.2  # a cell of the moved surface shrunk under this part of its skin's: it all but stands still, on its way to a fold
REACH = 0.05  # mm: a sheet goes this far past where its neighbour's stands
CARRY = 0.5  # of t: a meeting line carried on past a fold's edge at most this far
OPEN_FAR = 3.0  # of t: a sheet is carried on to the removed face when that is nearer than this
SIGN_OUT, SIGN_IN = 1e-4, 1e-3
SKIRT = 0.5  # of t: how far a skirt goes into the neighbour's wall
LOG = []  # what the last run did, for a look at a wall that failed
_SKIN = [None]  # the kept faces
_ENDS = []  # the square ends of the wall at the opening (strips)
_PLAIN = ("Part::GeomPlane", "Part::GeomCylinder", "Part::GeomCone", "Part::GeomSphere", "Part::GeomToroid")


def say(*a):
    LOG.append(" ".join(str(x) for x in a))


def _v(p):
    return App.Vector(float(p[0]), float(p[1]), float(p[2]))


def _a(p):
    return np.array([p.x, p.y, p.z])


def _length(a):
    return float(np.linalg.norm(a))


class _Patch:
    """A face with its surface at hand (Face.Surface makes a new one every time it is asked)."""

    def __init__(self, face):
        self.face, self.surf = face, face.Surface
        self.sign = -1.0 if face.Orientation == "Reversed" else 1.0
        self.range = face.ParameterRange

    def outward(self, u, v):
        """(point, unit outward normal) at u, v; None where the surface has no normal (a pole)."""
        p = _a(self.surf.value(u, v))
        n = self.surf.getDN(u, v, 1, 0).cross(self.surf.getDN(u, v, 0, 1))
        ln = n.Length
        if ln < 1e-12:
            return p, None
        return p, _a(n) * (self.sign / ln)

    def foot(self, p):
        """(u, v) of the point's nearest place on the surface, None when there is none."""
        try:
            return self.surf.projectPoint(_v(p), "LowerDistanceParameters")
        except Exception:
            return None

    def far(self, p, uv):
        """How far the point is from the surface; uv: its foot there."""
        return _length(p - _a(self.surf.value(*uv)))


def apart(p, shape):
    """How far the point is from the shape."""
    return shape.distToShape(Part.Vertex(_v(p)))[0]


def _side_of(edge, face):
    """Which side of the face (0 umin, 1 umax, 2 vmin, 3 vmax) the edge runs on, None when on none."""
    u0, u1, v0, v1 = face.ParameterRange
    try:
        c2, a, b = face.curveOnSurface(edge)[:3]
        m = c2.value((a + b) / 2)
    except Exception:
        return None
    d = [abs(m.x - u0) / max(u1 - u0, 1e-12), abs(m.x - u1) / max(u1 - u0, 1e-12),
         abs(m.y - v0) / max(v1 - v0, 1e-12), abs(m.y - v1) / max(v1 - v0, 1e-12)]
    k = int(np.argmin(d))
    return k if d[k] < 1e-3 else None


def edge_angle(e, f, g):
    """The largest angle between two faces' normals along their edge."""
    worst = 0.0
    a, b = e.FirstParameter, e.LastParameter
    sides = []  # (each face, the edge's curve in its u, v: no search for the point on the surface)
    for face in (f, g):
        try:
            sides.append((_Patch(face), face.curveOnSurface(e)[0]))
        except Exception:
            return 9.0

    def normal(patch, c2, w, p):
        uv = c2.value(w)
        q, n = patch.outward(uv.x, uv.y)
        if n is None or _length(q - _a(p)) > 1e-2:
            n = _a(sh._normal_at(patch.face, p))
        return n
    for q in range(25):
        w = a + (b - a) * q / 24
        p = e.valueAt(w)
        try:
            n1, n2 = (normal(patch, c2, w, p) for patch, c2 in sides)
            ang = math.atan2(_length(np.cross(n1, n2)), float(n1 @ n2))
        except Exception:
            if 0 < q < 24:
                return 9.0
            continue
        if 0 < q < 24:
            worst = max(worst, ang)
    return worst


def neighbours(keep):
    """[(i, j, edge, largest angle)] of the kept faces that share an edge."""
    out = []
    edges = [f.Edges for f in keep]
    for i in range(len(keep)):
        for j in range(i + 1, len(keep)):
            for e in edges[i]:
                if not e.Degenerated and any(e.isSame(x) for x in edges[j]):
                    out.append((i, j, e, edge_angle(e, keep[i], keep[j])))
    return out


def smooth_sides(face, k, near):
    """(umin, umax, vmin, vmax): True where the face's side runs on smoothly into a neighbour."""
    out = [False] * 4
    for i, j, e, ang in near:
        if k in (i, j) and ang < SMOOTH:
            s = _side_of(e, face)
            if s is not None:
                out[s] = True
    return out


def refined(ps, rows):
    """The places with more of them where a cubic through the neighbours misses."""
    ps = list(ps)
    for _pass in range(7):
        add = []
        for k in range(1, len(ps) - 2):
            xs = (ps[k - 1], ps[k], ps[k + 1], ps[k + 2])
            m = (xs[1] + xs[2]) / 2
            if xs[2] - xs[1] < 1e-5 * (ps[-1] - ps[0]):
                continue
            w = [np.prod([(m - xs[j]) / (xs[i] - xs[j]) for j in range(4) if j != i]) for i in range(4)]
            for row in rows:
                if _length(row(m) - sum(wi * row(x) for wi, x in zip(w, xs))) > MISS:
                    add.append(m)
                    break
        if not add:
            break
        ps = sorted(ps + add)
    return np.array(ps)


# ----- a surface through a grid of points -----
def _basis(params, deg):
    """(the matrix of a clamped spline's functions at the points' places, its knots): one function for each point,
    the knots the mean of the places (so the matrix is never singular)."""
    n = len(params)
    knots = np.concatenate([np.zeros(deg + 1), [params[j:j + deg].mean() for j in range(1, n - deg)], np.ones(deg + 1)])
    A = np.zeros((n, n))
    for r, x in enumerate(params):
        if x >= 1.0:
            A[r, n - 1] = 1.0
            continue
        k = int(np.searchsorted(knots, x, side="right")) - 1
        k = min(max(k, deg), n - 1)
        N = np.zeros(deg + 1)
        N[0] = 1.0
        left, right = np.zeros(deg + 1), np.zeros(deg + 1)
        for j in range(1, deg + 1):
            left[j], right[j] = x - knots[k + 1 - j], knots[k + j] - x
            saved = 0.0
            for q in range(j):
                tmp = N[q] / (right[q + 1] + left[j - q])
                N[q] = saved + right[q + 1] * tmp
                saved = left[j - q] * tmp
            N[j] = saved
        A[r, k - deg:k + 1] = N
    return A, knots


def _places(g, axis):
    """Where the rows stand, 0..1: by the length between them, the mean over all lines."""
    d = np.linalg.norm(np.diff(g, axis=axis), axis=2)
    tot = d.sum(axis=axis, keepdims=True)
    ok = (tot > 1e-9).ravel()
    d = d / np.where(tot > 1e-9, tot, 1.0)
    d = d[:, ok] if axis == 0 else d[ok]
    out = np.concatenate([[0.0], np.cumsum(d.mean(axis=1 - axis))])
    return out / out[-1]


def own_surface(g):
    """The cubic spline surface exactly through the grid of points, worked out here (the kernel's own flies off)."""
    n, m = g.shape[:2]
    du, dv = min(3, n - 1), min(3, m - 1)
    Au, ku = _basis(_places(g, 0), du)
    Av, kv = _basis(_places(g, 1), dv)
    P = np.linalg.solve(Au, g.reshape(n, -1)).reshape(n, m, 3)
    P = np.linalg.solve(Av, P.transpose(1, 0, 2).reshape(m, -1)).reshape(m, n, 3).transpose(1, 0, 2)

    def packed(knots):
        vals, mults = [], []
        for x in knots:
            if vals and abs(x - vals[-1]) < 1e-14:
                mults[-1] += 1
            else:
                vals.append(float(x))
                mults.append(1)
        return vals, mults
    uk, um = packed(ku)
    vk, vm = packed(kv)
    s = Part.BSplineSurface()
    s.buildFromPolesMultsKnots([[_v(P[i, j]) for j in range(m)] for i in range(n)], um, vm, uk, vk, False, False, du, dv)
    return s


def spline_face(g):
    """A face through the grid of points: the first of a few fits that stays on the points and inside their box (rows
    close together beside wide ones make one fly off, far or by a wave)."""
    pts = [[_v(g[i, j]) for j in range(g.shape[1])] for i in range(g.shape[0])]
    size = _length(g.max(axis=(0, 1)) - g.min(axis=(0, 1)))
    step = max(1, min(g.shape[0], g.shape[1]) // 8)

    def fitted(**k):
        s = Part.BSplineSurface()
        s.approximate(Points=pts, Tolerance=1e-4, **k)
        return s

    def through():
        s = Part.BSplineSurface()
        s.interpolate(pts)
        return s
    for name, way in (("own", lambda: own_surface(g)),
                      ("fit", lambda: fitted(DegMin=3, DegMax=5, Continuity=2, ParamType="ChordLength")),
                      ("plain fit", lambda: fitted(DegMin=3, DegMax=3, Continuity=1, ParamType="ChordLength")),
                      ("through", through),
                      ("straight", lambda: fitted(DegMin=1, DegMax=1, Continuity=0, ParamType="ChordLength"))):
        try:
            surf = way()
            face = surf.toShape()
        except Exception as e:
            say("sheet, %s: %s" % (name, e))
            continue
        if face.BoundBox.DiagonalLength > 1.03 * size + 0.1:
            say("sheet, %s: flies off" % name)
            continue
        off = 0.0
        for i in range(0, g.shape[0], step):
            for j in range(0, g.shape[1], step):
                try:
                    off = max(off, surf.projectPoint(pts[i][j], "LowerDistance"))
                except Exception:
                    off = 1.0
        if off <= 5e-4:
            return face
        say("sheet, %s: %.2g mm off its points" % (name, off))
    raise ValueError("no sheet through %dx%d points" % g.shape[:2])


# ----- the line where two moved surfaces meet -----
class _Mitre:
    """The grid's u, v moved at the sides shared with other faces at an angle, so that the moved side lies on the line
    where the two moved surfaces meet: each grid line slides along itself till it is on the neighbour's moved surface
    (past a band where this face's own moved surface is turned inside out); the sides in turn, a few times, so that a
    corner ends on both its neighbours. run() -> (U, V, which sides, the ways the lines run on, the skirts, the points
    of their own) or None."""

    def __init__(self, patch, us, vs, t, others, size, exact_ones):
        self.patch, self.us, self.vs, self.t, self.exact_ones = patch, us, vs, t, exact_ones
        self.curves = [(e, g, _Patch(g)) for e, g in others]
        self.n, self.m = len(us), len(vs)
        self.span_u, self.span_v = us[-1] - us[0], vs[-1] - vs[0]
        self.hu, self.hv = self.span_u * 1e-6, self.span_v * 1e-6
        self.tol = 1e-5 * size + 1e-6
        self.normals, self.fix = {}, {}
        self.last = self.again = False
        self.lost = 0

    def moved(self, u, v, patch=None):
        p, n = (patch or self.patch).outward(u, v)
        return p - self.t * n if n is not None else p

    def regular(self, u, v):
        """This face's moved surface the right way round at u, v (not inside out, not standing still)."""
        out = self.patch.outward
        if out(u, v)[1] is None:
            return True
        hu, hv, moved = self.hu, self.hv, self.moved
        du = (moved(u + hu, v) - moved(u - hu, v)) / (2 * hu)
        dv = (moved(u, v + hv) - moved(u, v - hv)) / (2 * hv)
        pu = (out(u + hu, v)[0] - out(u - hu, v)[0]) / (2 * hu)
        pv = (out(u, v + hv)[0] - out(u, v - hv)[0]) / (2 * hv)
        b = np.cross(pu, pv)
        return float(np.cross(du, dv) @ b) > STALL * float(b @ b)

    def sides(self):
        """Which neighbour each side's points lie by: [[number of the edge, ...] or None] of the four."""
        us, vs = self.us, self.vs
        nodes = [[(us[0], v) for v in vs], [(us[-1], v) for v in vs], [(u, vs[0]) for u in us], [(u, vs[-1]) for u in us]]
        mine = [None] * 4
        for sd in range(4):
            found = []
            for u, v in nodes[sd]:
                p = self.patch.outward(u, v)[0]
                found.append([(apart(p, e), k) for k, (e, _g, _q) in enumerate(self.curves)])
            inner = found[1:-1] if len(found) > 2 else found
            if inner and all(min(r)[0] <= self.tol for r in inner):
                mine[sd] = [min(r)[1] for r in found]
                ok = {min(r)[1] for r in inner}
                for k in (0, len(found) - 1):  # (a corner is on two edges: the one this side runs on)
                    mine[sd][k] = min(r for r in found[k] if r[1] in ok)[1]
        return mine

    def on_other(self, other, P):
        """(the point's height over the neighbour's moved surface, the neighbour's normal there, its u, v), or None."""
        uv = other.foot(P)
        if uv is None:
            return None
        pb, nb = other.outward(*uv)
        if nb is None:
            return None
        return float((P - pb) @ nb) + self.t, nb, uv

    def solve(self, sd, k, u, v, start):
        """The place on the grid line through u, v (u moving for sides 0, 1; v for 2, 3) where this face's moved surface
        is on the neighbour's; None when nothing is found."""
        t, us, vs, regular = self.t, self.us, self.vs, self.regular
        other = self.curves[self.mine[sd][k]][2]
        in_u = sd < 2
        lo, hi = (us[0], us[-1]) if in_u else (vs[0], vs[-1])
        inward = 1.0 if sd in (0, 2) else -1.0
        line = us if in_u else vs

        def pt(w):
            return (w, v) if in_u else (u, w)
        w0 = w = start
        steps = [x for x in (line if inward > 0 else line[::-1]) if (x - w0) * inward > 0][: len(line) // 2]
        skipped = False
        if not regular(*pt(w)):  # past a band turned inside out: the crossing on its far side is looked for
            for x in steps:
                if regular(*pt(x)):
                    w, skipped = x, True
                    break
            else:
                self.lost += 1
                return None
        pA, nA = self.patch.outward(*pt(w))
        if nA is None:
            return None
        oa = pA - t * nA
        uv = other.foot(oa)
        if uv is None:
            self.lost += 1
            return None
        away = other.far(oa, uv)
        pB, nB = other.outward(*uv)
        if nB is None:
            return None
        if not skipped and float(np.clip(nA @ nB, -1, 1)) > math.cos(math.radians(0.2)):
            self.normals[(sd, k)] = (nA, nB)
            return w0  # the two all but touch: the side stays
        ub0, ub1, vb0, vb1 = other.range
        hs = np.array([(self.hu if in_u else self.hv), (ub1 - ub0) * 1e-6, (vb1 - vb0) * 1e-6])

        def miss(x):
            return self.moved(*pt(x[0])) - self.moved(x[1], x[2], other)

        def newton(x):
            try:
                for _it in range(40):
                    fx = miss(x)
                    if float(np.abs(fx).max()) < 1e-11:
                        break
                    J = np.array([(miss(x + np.eye(3)[q] * hs[q]) - miss(x - np.eye(3)[q] * hs[q])) / (2 * hs[q])
                                  for q in range(3)]).T
                    step = np.linalg.lstsq(J, fx, rcond=None)[0]
                    lim = 0.25 * (self.span_u if in_u else self.span_v)
                    if abs(step[0]) > lim:
                        step *= lim / abs(step[0])
                    x = x - step
                return x, float(np.abs(miss(x)).max()) < 1e-8 and abs(x[0] - w0) < 0.45 * (hi - lo) and regular(*pt(x[0]))
            except Exception:
                return x, False
        x, good = newton(np.array([w, uv[0], uv[1]]))
        if (not good or (x[0] - w0) * inward < -SIGN_OUT * (hi - lo)) and away - t < -SIGN_IN * t:
            # the side stands inside the neighbour's wall: the crossing is further into this face, never out past its
            # edge (out there is a crossing with the folded part of this face's own sheet)
            good = False
            for q in [q for q in steps if (q - w) * inward > 0]:
                if not regular(*pt(q)):
                    continue
                P = self.moved(*pt(q))
                uvq = other.foot(P)
                if uvq is None or other.far(P, uvq) - t < 0:
                    continue
                x2, ok2 = newton(np.array([q, uvq[0], uvq[1]]))
                if ok2 and (x2[0] - w0) * inward >= 0:
                    x, good = x2, True
                break
        if not good:
            got = self.scanned(sd, k, w, pt, lo, hi, len(line), other)
            if got is None:
                self.lost += 1
                return w if skipped else None
            if got[0] == "edge":
                return got[1]
            if got[0] == "lost":
                self.lost += 1
                return None
            x = got[1]
        if self.last and not self.again and _SKIN[0] is not None:
            # on the neighbour's sheet, yet nearer than t to the skin: inside a fold of this face's own sheet. The
            # crossing past the fold's band taken instead, when it is farther from the skin
            d0 = apart(self.moved(*pt(x[0])), _SKIN[0])
            if d0 < t - max(1e-3, 0.003 * t):
                band = False
                for q in [q for q in (line if inward > 0 else line[::-1]) if (q - x[0]) * inward > 0][: len(line) // 2]:
                    if not regular(*pt(q)):
                        band = True
                    elif band:
                        self.again = True
                        far = self.solve(sd, k, u, v, q)
                        self.again = False
                        if far is not None and apart(self.moved(*pt(far)), _SKIN[0]) > d0 + 1e-4:
                            return far
                        break
        nA2, nB2 = self.patch.outward(*pt(x[0]))[1], other.outward(x[1], x[2])[1]
        if nA2 is not None and nB2 is not None:
            self.normals[(sd, k)] = (nA2, nB2)
        return float(x[0])

    def scanned(self, sd, k, w, pt, lo, hi, count, other):
        """Newton lost its way (a thick wall: the line meets the neighbour's moved surface steeply near a fold): the
        crossing found by its sign along the grid line, the nearest to where the search started: ("at", x). With no
        crossing on the regular part the moved surface folds just before it gets to the neighbour's: the line carried on
        straight from the fold's edge to it, a point of its own for this node: ("edge", w); ("lost",) when that is too far."""
        t = self.t

        def height(q):
            if not self.regular(*pt(q)):
                return None
            got = self.on_other(other, self.moved(*pt(q)))
            return None if got is None else got[0]
        ws = [float(q) for q in np.linspace(lo, hi, 4 * count + 1)]
        fs = [height(q) for q in ws]
        best = None
        for i in range(len(ws) - 1):
            f0, f1 = fs[i], fs[i + 1]
            if f0 is None or f1 is None or f0 * f1 > 0:
                continue
            a0, a1 = ws[i], ws[i + 1]
            for _b in range(50):
                mid = 0.5 * (a0 + a1)
                fm = height(mid)
                if fm is None:
                    break
                if f0 * fm <= 0:
                    a1 = mid
                else:
                    a0, f0 = mid, fm
            root = 0.5 * (a0 + a1)
            if best is None or abs(root - w) < abs(best - w):
                best = root
        if best is not None and abs(height(best) or 1.0) < 1e-6:
            uv = other.foot(self.moved(*pt(best)))
            return "at", np.array([best, uv[0], uv[1]])
        cand = []
        for i in range(len(ws)):
            if fs[i] is None:
                continue
            for j, k2 in ((i + 1, i - 1), (i - 1, i + 1)):
                if 0 <= j < len(ws) and fs[j] is None and 0 <= k2 < len(ws) and fs[k2] is not None:
                    cand.append((abs(fs[i]), i, k2))
        if not cand:
            return None
        f, i, k2 = min(cand)
        f1, f0 = fs[i], fs[k2]
        if f >= 0.3 * t or abs(f1 - f0) <= 1e-12 or abs(f1) >= abs(f0):
            return None
        P1, P0 = self.moved(*pt(ws[i])), self.moved(*pt(ws[k2]))
        P = P1 + (P1 - P0) * (-f1 / (f1 - f0))
        got = self.on_other(other, P)
        if got is None:
            return None
        nB = got[1]
        P = P - got[0] * nB
        nA = self.patch.outward(*pt(ws[i]))[1]
        if nA is not None:
            # past the fold's edge the face is nearer than t: the point slid along the neighbour's moved surface, away
            # from the face, till it is t from it
            d = -nA - float(-nA @ nB) * nB
            if _length(d) > 1e-6:
                d = d / _length(d)

                def short(s):
                    return apart(P + s * d, self.patch.face) - t
                if short(0.0) < 0 and short(t) > 0:
                    s0, s1 = 0.0, t
                    for _b in range(40):
                        sm = 0.5 * (s0 + s1)
                        if short(sm) < 0:
                            s0 = sm
                        else:
                            s1 = sm
                    P = P + 0.5 * (s0 + s1) * d
                    got = self.on_other(other, P)
                    if got is not None:
                        P = P - got[0] * got[1]
        if _length(P - P1) > CARRY * t:
            return ("lost",)  # (farther than that it is no fold's edge: the line is lost there)
        self.fix[(sd, k)] = P
        if nA is not None:
            self.normals[(sd, k)] = (nA, nB)
        return "edge", ws[i]

    def run(self):
        us, vs, n, m = self.us, self.vs, self.n, self.m
        if not self.curves:
            return None
        self.mine = mine = self.sides()
        if not any(x is not None for x in mine):
            return None
        Ub = [np.full(m, us[0]), np.full(m, us[-1])]  # where each v line starts and ends
        Vb = [np.full(n, vs[0]), np.full(n, vs[-1])]
        fu, fv = (us - us[0]) / self.span_u, (vs - vs[0]) / self.span_v

        def grid():
            return (Ub[0][None, :] + (Ub[1] - Ub[0])[None, :] * fu[:, None],
                    Vb[0][:, None] + (Vb[1] - Vb[0])[:, None] * fv[None, :])

        def node(sd, k):
            return ((0 if sd == 0 else n - 1), k) if sd < 2 else (k, 0 if sd == 2 else m - 1)
        for step in range(3):
            self.last, self.fix, self.lost = step == 2, {}, 0
            for sd in range(4):
                if mine[sd] is None:
                    continue
                sh._stop()
                U, V = grid()
                row = Ub[sd] if sd < 2 else Vb[sd - 2]
                holes = []
                for k in range(m if sd < 2 else n):
                    got = self.solve(sd, k, U[node(sd, k)], V[node(sd, k)], row[k])
                    if got is not None:
                        row[k] = got
                    else:
                        holes.append(k)
                okk = [k for k in range(len(row)) if k not in holes]
                if holes and len(okk) >= 2:  # a point not found: between its neighbours that were
                    row[holes] = np.interp(holes, okk, row[okk])
        U, V = grid()
        self.unwound(U, V, node)
        dirs, skirts = [None] * 4, [None] * 4
        for sd in range(4):
            if mine[sd] is None:
                continue
            count = m if sd < 2 else n
            ds = []
            for k in range(count):
                nn = self.normals.get((sd, k))
                d = np.cross(nn[0], nn[1]) if nn else np.zeros(3)
                ds.append(d / _length(d) if _length(d) > math.sin(math.radians(3.0)) else np.zeros(3))
            dirs[sd] = np.array(ds)
            if not all(any(self.curves[mine[sd][k]][1].isSame(x) for x in self.exact_ones) for k in range(count)):
                continue
            have = [k for k in range(count) if (sd, k) in self.normals]
            if have:
                skirts[sd] = np.array([self.normals[(sd, min(have, key=lambda q: abs(q - k)))][1] for k in range(count)])
        say("mitre: sides %s, not found %d, carried on %d" % ([k for k in range(4) if mine[k] is not None], self.lost,
                                                              len(self.fix)))
        return U, V, [x is not None for x in mine], dirs, skirts, dict(self.fix)

    def unwound(self, U, V, node):
        """A meeting line that doubles back on itself (a thick wall where the face folds by a corner: its edge would
        cross itself): a point where it turns back put halfway between its neighbours, on the neighbour's moved surface."""
        for sd in range(4):
            if self.mine[sd] is None:
                continue
            count = self.m if sd < 2 else self.n
            P = [self.fix[(sd, k)] if (sd, k) in self.fix else self.moved(float(U[node(sd, k)]), float(V[node(sd, k)]))
                 for k in range(count)]
            for _it in range(20):
                worst = None
                for k in range(1, count - 1):
                    s0, s1 = P[k] - P[k - 1], P[k + 1] - P[k]
                    l0, l1 = _length(s0), _length(s1)
                    if l0 < 1e-9 or l1 < 1e-9:
                        continue
                    c = float(s0 @ s1) / (l0 * l1)
                    if c < 0 and (worst is None or c < worst[0]):
                        worst = (c, k)
                if worst is None:
                    break
                k = worst[1]
                Q = 0.5 * (P[k - 1] + P[k + 1])
                got = self.on_other(self.curves[self.mine[sd][k]][2], Q)
                if got is not None:
                    Q = Q - got[0] * got[1]
                P[k] = self.fix[(sd, k)] = Q


# ----- the sheets -----
def _row(g, sd):
    return (g[0], g[-1], g[:, 0], g[:, -1])[sd]


def _thinned(g, axis):
    """The rows left when those crowded at a fold go: a fit through rows 0.002 mm apart beside ones 3 mm apart flies off."""
    steps = np.linalg.norm(np.diff(g, axis=axis), axis=2).max(axis=1 - axis)
    keep, run = [0], 0.0
    for j, d in enumerate(steps, 1):
        run += d
        if run >= THIN or j == len(steps):
            keep.append(j)
            run = 0.0
    return sorted(set(keep))


def _without_wrinkles(turned, mdirs):
    """A small turned patch within two cells of a mitred side (a thick wall at a corner where the face curves tightly by
    its neighbour) is a wrinkle the meeting line all but passes: left in the sheet, not cut out of it."""
    nu, nv = turned.shape
    seen = np.zeros_like(turned)

    def near(i, j):
        return ((mdirs[0] is not None and i <= 2) or (mdirs[1] is not None and i >= nu - 3) or
                (mdirs[2] is not None and j <= 2) or (mdirs[3] is not None and j >= nv - 3))
    for i0 in range(nu):
        for j0 in range(nv):
            if not turned[i0, j0] or seen[i0, j0]:
                continue
            comp, todo = [], deque([(i0, j0)])
            seen[i0, j0] = True
            while todo:
                i, j = todo.popleft()
                comp.append((i, j))
                for a, b in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                    if 0 <= a < nu and 0 <= b < nv and turned[a, b] and not seen[a, b]:
                        seen[a, b] = True
                        todo.append((a, b))
            if len(comp) <= max(8, nu * nv // 100) and all(near(i, j) for i, j in comp):
                for i, j in comp:
                    turned[i, j] = False


def sampled_sheets(face, t, grow, smooth, others, size, exact_ones, removed):
    """The face's surface moved t inward as spline sheets (several where it folds over)."""
    patch = _Patch(face)
    u0, u1, v0, v1 = patch.range
    eu, ev = (u1 - u0) * 1e-6, (v1 - v0) * 1e-6

    def at(u, v):
        p, n = patch.outward(u, v)
        if n is None:  # a pole: the normal a step inside
            n = patch.outward(min(max(u, u0 + eu), u1 - eu), min(max(v, v0 + ev), v1 - ev))[1]
        return p if n is None else p - t * n

    def along(u, v, in_u):
        w = patch.surf.getDN(u, v, 1, 0) if in_u else patch.surf.getDN(u, v, 0, 1)
        return np.zeros(3) if w.Length < 1e-12 else _a(w) / w.Length

    probe = np.linspace(0.0, 1.0, 13)
    vs = refined(np.linspace(v0, v1, GRID), [(lambda v, u=u0 + (u1 - u0) * f: at(u, v)) for f in probe])
    us = refined(np.linspace(u0, u1, GRID), [(lambda u, v=v0 + (v1 - v0) * f: at(u, v)) for f in probe])
    U, V = np.meshgrid(us, vs, indexing="ij")
    smooth, mdirs, skirts, fixes = list(smooth), [None] * 4, [None] * 4, {}
    got = _Mitre(patch, us, vs, t, others, size, exact_ones).run() if others else None
    if got is not None:
        U, V, mitred, mdirs, skirts, fixes = got
        smooth = [x or y for x, y in zip(smooth, mitred)]
    g = np.array([[at(U[i, j], V[i, j]) for j in range(len(vs))] for i in range(len(us))])
    for (sd, k), P in fixes.items():  # (the nodes carried on past a fold's edge)
        _row(g, sd)[k] = P
    ku, kv = _thinned(g, 0), _thinned(g, 1)
    if len(kv) < len(vs) or len(ku) < len(us):
        us, vs, g = us[ku], vs[kv], g[ku][:, kv]
        U, V = U[ku][:, kv], V[ku][:, kv]
        mdirs = [None if d is None else d[kv if sd < 2 else ku] for sd, d in enumerate(mdirs)]
        skirts = [None if d is None else d[kv if sd < 2 else ku] for sd, d in enumerate(skirts)]
    base = np.array([[patch.outward(U[i, j], V[i, j])[0] for j in range(len(vs))] for i in range(len(us))])
    # a side shrunk to a point (a pole, a cone's tip), or closing on the other side (a full turn): not extended
    span = max(_length(g.max(axis=(0, 1)) - g.min(axis=(0, 1))), 1e-9)

    def shrunk(row):
        return _length(row.max(axis=0) - row.min(axis=0)) < 1e-6 * span
    closed_u = float(np.abs(base[0] - base[-1]).max()) < 1e-7 * span
    closed_v = float(np.abs(base[:, 0] - base[:, -1]).max()) < 1e-7 * span
    ext = [not smooth[sd] and not (closed_u if sd < 2 else closed_v) and not shrunk(_row(base, sd)) for sd in range(4)]
    grows = [np.full(len(_row(base, sd)), grow) for sd in range(4)]
    ends = _to_opening(patch, face, removed, t, g, U, V, ext, grows, along) if removed else [None] * 4
    # where the moved surface folds over: its cells turned inside out
    nrm = np.cross(g[1:, :-1] - g[:-1, :-1], g[:-1, 1:] - g[:-1, :-1])
    bn = np.cross(base[1:, :-1] - base[:-1, :-1], base[:-1, 1:] - base[:-1, :-1])
    turned = (nrm * bn).sum(axis=2) <= STALL * (bn * bn).sum(axis=2)
    turned &= ~(np.linalg.norm(bn, axis=2) < 1e-14)
    for sd, cells in enumerate((np.s_[0, :], np.s_[-1, :], np.s_[:, 0], np.s_[:, -1])):
        if mdirs[sd] is not None:  # a band that reaches a side on a meeting line is the meeting line's to pass
            turned[cells] = False
    if turned.any() and any(d is not None for d in mdirs):
        _without_wrinkles(turned, mdirs)
    # the skin's own directions at the points; a side on a meeting line runs on along that line, the same for both faces
    Du = np.array([[along(U[i, j], V[i, j], True) for j in range(len(vs))] for i in range(len(us))])
    Dv = np.array([[along(U[i, j], V[i, j], False) for j in range(len(vs))] for i in range(len(us))])
    for sd, d in enumerate(mdirs):
        if d is None:
            continue
        fd = np.gradient(_row(g, sd), axis=0)
        d = np.where(((d * fd).sum(axis=1) < 0)[:, None], -d, d)
        d = np.where((np.linalg.norm(d, axis=1) < 0.5)[:, None], fd / np.maximum(np.linalg.norm(fd, axis=1), 1e-12)[:, None], d)
        _row(Dv if sd < 2 else Du, sd)[:] = d
    if turned.any():
        say("fold: %d of %d cells turned over" % (int(turned.sum()), turned.size))
    if turned.any() and turned.any(axis=0).sum() > turned.any(axis=1).sum():  # the bands run along u: the same, turned
        g, Du, Dv, turned = g.transpose(1, 0, 2), Dv.transpose(1, 0, 2), Du.transpose(1, 0, 2), turned.T
        base = base.transpose(1, 0, 2)
        closed_u, closed_v = closed_v, closed_u
        ext, grows, skirts, ends = ([x[2], x[3], x[0], x[1]] for x in (ext, grows, skirts, ends))
    grids = fold_grids(g, Du, Dv, turned, ext, grow, base, grows)
    out = []
    for sub, whole_u, whole_v in grids:
        try:
            full_u, full_v = closed_u and whole_u, closed_v and whole_v
            if full_u or full_v:  # a full turn: two halves sewn, so that the seam is one edge
                m = (sub.shape[0] if full_u else sub.shape[1]) // 2
                halves = (sub[:m + 1], sub[m:]) if full_u else (sub[:, :m + 1], sub[:, m:])
                out.append(_sewn([spline_face(h) for h in halves]))
            else:
                out.append(spline_face(sub))
        except Exception as e:
            say("a sheet could not be fitted:", e)
            continue
        if len(grids) != 1:
            continue
        # a side that ends on a neighbour's exact sheet: a short strip from it square into that neighbour's wall, so that
        # the sheet is crossed there, not only touched (a sheet all but lying on another cuts badly); and the square ends
        for sd, nb, reach in [(sd, x, SKIRT * t) for sd, x in enumerate(skirts)] + [(sd, x, 1.2 * t) for sd, x in enumerate(ends)]:
            if nb is None:
                continue
            try:
                line = _row(sub, sd)
                front, back = (ext[2], ext[3]) if sd < 2 else (ext[0], ext[1])
                nb = np.concatenate(([nb[:1]] if front else []) + [nb] + ([nb[-1:]] if back else []))
                if len(nb) != len(line):
                    continue
                out.append(own_surface(np.stack([line, line + reach * nb])).toShape())
                if reach > t:
                    _ENDS.append(out[-1])
            except Exception as e:
                say("a skirt could not be made:", e)
    say("sheet %dx%d points, %d piece(s)" % (len(us), len(vs), len(out)))
    return out


def _to_opening(patch, face, removed, t, g, U, V, ext, grows, along):
    """A side at the opening (it borders a removed face): the sheet is carried on as far as that face, and a bit past
    (grows); where it would never get there (the skin all but lies along the removed face) the wall ends square instead:
    a strip from the sheet's side out through the skin's edge, along the skin's normals given back (one row a side)."""
    ends = [None] * 4
    opens = [[], [], [], []]
    for e in face.Edges:
        for rf in removed:
            if not e.Degenerated and any(e.isSame(x) for x in rf.Edges):
                sd = _side_of(e, face)
                if sd is not None:
                    opens[sd].append(rf.Surface)
    for sd in range(4):
        if not opens[sd] or not ext[sd]:
            continue
        uu, vv = _row(U, sd), _row(V, sd)
        sign = -1.0 if sd in (0, 2) else 1.0
        far = []
        for q, u, v in zip(_row(g, sd), uu, vv):
            d = sign * along(u, v, sd < 2)
            best = None
            if _length(d) > 0.5:
                line = Part.Line(_v(q), _v(q + d))
                for surf in opens[sd]:
                    try:
                        hits = line.intersectCS(surf)[0]
                    except Exception:
                        continue
                    for h in hits:
                        w = float((np.array([h.X, h.Y, h.Z]) - q) @ d)
                        if w > -1e-7 and (best is None or w < best):
                            best = max(w, 0.0)
                        elif -2.0 * t < w <= -1e-7 and best is None:
                            best = 0.0  # (the side is already past the removed face)
            far.append(best)
        if all(x is not None for x in far) and max(far) <= OPEN_FAR * t:
            grows[sd] = np.maximum(grows[sd], np.array(far) + 0.5 * t)
        else:
            ext[sd] = False
            ns = [patch.outward(u, v)[1] for u, v in zip(uu, vv)]
            ends[sd] = np.array([np.zeros(3) if x is None else x for x in ns])
            say("opening side %d: the wall ends square" % sd)
    return ends


def _runs(flags):
    """[(first cell, one past the last, flag)] of the stretches of equal flags."""
    out, k = [], 0
    while k < len(flags):
        j = k
        while j < len(flags) and flags[j] == flags[k]:
            j += 1
        out.append((k, j, bool(flags[k])))
        k = j
    return out


def _grown(sub, dU, dV, sides, grows):
    """The grid with one more row past each side asked for (umin, umax, vmin, vmax), along the directions given;
    grows: how far, for each point of each side."""
    def step(edge, inner, own, sign, far):
        ln = np.linalg.norm(own, axis=1)[:, None]
        e = edge - inner
        el = np.linalg.norm(e, axis=1)[:, None]
        straight = e / np.where(el < 1e-12, 1.0, el)  # where the skin gives no direction (a pole): the sheet straight on
        return edge + np.asarray(far)[:, None] * np.where(ln < 1e-9, straight, sign * own / np.where(ln < 1e-9, 1.0, ln))
    gu0, gu1, gv0, gv1 = [np.asarray(x, dtype=float) for x in grows]
    if sides[0]:
        sub = np.concatenate([step(sub[0], sub[1], dU[0], -1.0, gu0)[None], sub])
        dU, dV = np.concatenate([dU[:1], dU]), np.concatenate([dV[:1], dV])
        gv0, gv1 = np.concatenate([gv0[:1], gv0]), np.concatenate([gv1[:1], gv1])
    if sides[1]:
        sub = np.concatenate([sub, step(sub[-1], sub[-2], dU[-1], 1.0, gu1)[None]])
        dU, dV = np.concatenate([dU, dU[-1:]]), np.concatenate([dV, dV[-1:]])
        gv0, gv1 = np.concatenate([gv0, gv0[-1:]]), np.concatenate([gv1, gv1[-1:]])
    if sides[2]:
        sub = np.concatenate([step(sub[:, 0], sub[:, 1], dV[:, 0], -1.0, gv0)[:, None], sub], axis=1)
    if sides[3]:
        sub = np.concatenate([sub, step(sub[:, -1], sub[:, -2], dV[:, -1], 1.0, gv1)[:, None]], axis=1)
    return sub


def _on(gs, ts, dVs, a, b, b2, grow, bs):
    """A plain stretch (points a..b along v) of a folded strip, with the band after it (points b+1..b2): each line of
    points goes on as it is up to its fold, then straight on, by the skin's steps. (rows a..b2, dV at b2)."""
    rows = gs[:, a:b2 + 1].copy()
    dv_end = dVs[:, b2].copy()
    n = gs.shape[0]
    for i in range(n):
        m = b
        while m < b2 and not ((i > 0 and ts[i - 1, m]) or (i < n - 1 and ts[i, m])):
            m += 1
        if m == b2:
            continue
        q = m
        while q > a and _length(gs[i, m] - gs[i, q]) < 0.1 * grow:
            q -= 1
        d = gs[i, m] - gs[i, q]
        if _length(d) < 1e-9:
            continue
        d = d / _length(d)
        for j in range(m + 1, b2 + 1):
            rows[i, j - a] = rows[i, j - 1 - a] + d * _length(bs[i, j] - bs[i, j - 1])  # (its own bunch up at the fold)
        dv_end[i] = d
    return rows, dv_end


def fold_grids(g, Du, Dv, turned, ext, grow, base, grows):
    """[(grid of points, whole along u, whole along v)]: the sheets the moved surface gives. No fold: one, a row past
    each side asked for. Folds (their bands run along v): each plain stretch along v is a sheet as wide as the surface,
    no seam in it; in the band after it (and before it) every line of points goes on as it is up to its fold, then
    straight on, so the fold is spread flat where it stands."""
    nv = g.shape[1]
    if not turned.any():
        return [(_grown(g, Du, Dv, ext, grows), True, True)]
    out = []
    vr = _runs(turned.any(axis=0))
    for k, (a, b, bad) in enumerate(vr):
        if bad:
            continue
        lo, hi = a, b
        rows, dU, dV = g[:, a:b + 1].copy(), Du[:, a:b + 1].copy(), Dv[:, a:b + 1].copy()
        if k + 1 < len(vr):  # a band after it
            hi = vr[k + 1][1]
            rows, end = _on(g, turned, Dv, a, b, hi, grow, base)
            dU, dV = Du[:, a:hi + 1].copy(), Dv[:, a:hi + 1].copy()
            dV[:, -1] = end
        if k > 0:  # a band before it: the same, read backwards
            lo = vr[k - 1][0]
            back, end = _on(g[:, ::-1], turned[:, ::-1], -Dv[:, ::-1], nv - 1 - b, nv - 1 - a, nv - 1 - lo, grow, base[:, ::-1])
            rows = np.concatenate([back[:, ::-1][:, :a - lo], rows], axis=1)
            dU = np.concatenate([Du[:, lo:a], dU], axis=1)
            dV = np.concatenate([Dv[:, lo:a], dV], axis=1)
            dV[:, 0] = -end
        sides = [ext[0], ext[1], ext[2] and lo == 0, ext[3] and hi == nv - 1]
        out.append((_grown(rows, dU, dV, sides, [grows[0][lo:hi + 1], grows[1][lo:hi + 1], grows[2], grows[3]]),
                    True, lo == 0 and hi == nv - 1))
    return out


def exact_sheet(face, t, size):
    """The exact moved surface of a flat or round face, whole; [] when the wall swallows it; None: not that kind."""
    patch = _Patch(face)
    s = patch.surf.copy()
    u0, u1, v0, v1 = patch.range
    p, n = patch.outward((u0 + u1) / 2, (v0 + v1) / 2)
    if n is None:
        return None
    if s.TypeId == "Part::GeomPlane":
        flat = Part.Plane(_v(p - t * n), _v(n))
        return [flat.toShape(-2 * size, 2 * size, -2 * size, 2 * size)]
    if s.TypeId == "Part::GeomSphere":
        r = s.Radius - t if float((p - _a(s.Center)) @ n) > 0 else s.Radius + t
        if r <= 1e-6:
            return []
        s.Radius = r
        return [s.toShape()]
    if s.TypeId not in ("Part::GeomCylinder", "Part::GeomToroid"):
        return None
    c, axis = _a(s.Center), _a(s.Axis)
    axis = axis / _length(axis)
    radial = (p - c) - axis * float((p - c) @ axis)
    if s.TypeId == "Part::GeomCylinder":
        r = s.Radius - t if float(radial @ n) > 0 else s.Radius + t
        if r <= 1e-6:
            return []
        s.Radius = r
        return [s.toShape(0.0, 2 * math.pi, v0 - size, v1 + size)]
    ring = c + radial / max(_length(radial), 1e-12) * s.MajorRadius
    r = s.MinorRadius - t if float((p - ring) @ n) > 0 else s.MinorRadius + t
    if r <= 1e-6:
        return []
    if r >= s.MajorRadius - 1e-6:
        return None
    s.MinorRadius = r
    return [s.toShape()]


def touch_line(edge, face, t, n=33):
    """The edge moved t into the part along the face's normal, as an edge (a spline through its points)."""
    a, b = edge.FirstParameter, edge.LastParameter
    pts = []
    for q in range(n):
        p = edge.valueAt(a + (b - a) * q / (n - 1))
        pts.append(p - sh._normal_at(face, p) * t)
    if max((pts[0] - q).Length for q in pts) < 1e-6:
        return None  # shrunk to a point
    closed = (pts[0] - pts[-1]).Length < 1e-7
    c = Part.BSplineCurve()
    c.interpolate(pts[:-1] if closed else pts, PeriodicFlag=closed)
    return c.toShape()


def exact_ends(face, removed, t, n=17):
    """A flat or round face that comes to a removed face all but along it: its whole sheet never reaches that face, so
    the wall ends square there: a strip from the skin's edge along the face's own normal, a little past the sheet."""
    out = []
    patch = _Patch(face)
    lim = math.cos(math.atan(1.0 / OPEN_FAR))  # (the sheet, carried on straight, reaches the removed face within OPEN_FAR * t)
    for e in face.Edges:
        for rf in removed:
            if e.Degenerated or not any(e.isSame(x) for x in rf.Edges):
                continue
            other = _Patch(rf)
            ps, ns = [], []
            for w in np.linspace(e.FirstParameter, e.LastParameter, n):
                q = e.valueAt(float(w))
                p, n1 = patch.outward(*patch.surf.parameter(q))
                n2 = other.outward(*other.surf.parameter(q))[1]
                if n1 is None or n2 is None or float(n1 @ n2) < lim:
                    break
                ps.append(p)
                ns.append(n1)
            else:
                ps, ns = np.array(ps), np.array(ns)
                out.append(own_surface(np.stack([ps, ps - 1.2 * t * ns])).toShape())
    return out


def _sewn(shapes):
    """The faces joined where their edges lie within 1e-3 of each other. (Fused with that tolerance: FreeCAD's sewShape
    takes a tolerance and keeps to its own 1e-6, and two sheets' meeting lines are 3e-4 apart.)"""
    faces = [f for x in shapes for f in x.Faces]
    got = faces[0].multiFuse(faces[1:], 1e-3)
    return got if got.Faces else Part.makeCompound(faces)


def lid_on(shell_, sheet, t):
    """The sheet's surface cut to the shell's free rim that lies on it; None when no closed rim lies on it, or the piece
    inside the rim is not where the hollow's wall is."""
    count = {}
    for f in shell_.Faces:
        for e in f.Edges:
            count.setdefault(e.hashCode(), [e, 0])[1] += 1
    on = []
    for e, k in count.values():
        if k == 1 and not e.Degenerated:
            a, b = e.FirstParameter, e.LastParameter
            if max(sheet.distToShape(Part.Vertex(e.valueAt(a + (b - a) * q / 8.0)))[0] for q in range(9)) < 1e-4:
                on.append(e)
    if not on:
        return None
    wires = [Part.Wire(x) for x in Part.sortEdges(on)]
    if not all(w.isClosed() for w in wires):
        say("lid: the rim on the sheet is not closed")
        return None
    face = None
    if len(wires) == 1:
        try:
            face = Part.Face(sheet.Surface, wires[0])
            face.validate()
            face.check(True)  # (a rim that crosses itself: a thick wall at a corner, a small loop past the crossing)
        except Exception:
            face = None
    if face is None:  # the sheet split by the rim, the biggest piece away from the sheet's own border
        border = Part.makeCompound(sheet.Edges)
        pieces = [f for x in sheet.generalFuse(on)[1][0] for f in x.Faces if f.distToShape(border)[0] >= 1e-6]
        if not pieces:
            say("lid: no piece inside its rim")
            return None
        face = max(pieces, key=lambda f: f.Area)
    if face.Area < 1e-9:
        return None
    d = apart(_a(face.CenterOfMass), _SKIN[0])
    if d < t - max(1e-3, 0.02 * t):
        say("lid: its middle is %.3f from the skin, not %.3f: the whole sheet kept" % (d, t))
        return None
    return face


# ----- the wall -----
def _tools(keep, removed, t, size):
    """What cuts the part into cells: the sheets (sewn where they meet), the square ends, the lines of touch."""
    grow = max(1.5 * t, 0.5)
    near = neighbours(keep)
    first = [exact_sheet(f, t, size) for f in keep]
    exact = {k for k, got in enumerate(first) if got is not None}
    lidded = set()  # flat or round faces ringed by free-form ones
    for k in exact:
        mates = [(j if i == k else i) for i, j, _e, _a_ in near if k in (i, j)]
        if len(first[k]) == 1 and mates and not any(x in exact for x in mates) and \
                len(mates) == sum(1 for e in keep[k].Edges if not e.Degenerated):
            lidded.add(k)
    sheets = []  # (face's number, sheet)
    for k, f in enumerate(keep):
        sh._stop()
        got = first[k]
        if got is None:
            others = [(e, keep[j if i == k else i]) for i, j, e, ang in near if k in (i, j) and ang >= SMOOTH]
            got = sampled_sheets(f, t, grow, smooth_sides(f, k, near), others, size,
                                 [keep[x] for x in exact if x not in lidded], removed)
        sheets += [(k, x) for x in got]
    group = list(range(len(keep)))  # sampled faces that share an edge: their sheets sewn into one
    for i, j, _e, _ang in near:
        if i not in exact and j not in exact:
            a, b = group[i], group[j]
            group = [a if x == b else x for x in group]
    tools, singles = [], []
    for name in sorted(set(group)):
        mine = [x for k, x in sheets if group[k] == name]
        if len(mine) <= 1:
            singles.append(name)
            continue
        sewn = _sewn(mine)
        # a flat or round face ringed by this shell's faces: its sheet cut to the shell's rim that lies on it and sewn on
        # (a lid), in place of the whole sheet: nothing is left for the cut to work out where the two all but touch
        lids = []
        for k in sorted(lidded):
            if not any(group[x] == name for i, j, _e, _ang in near if k in (i, j) for x in (i, j) if x != k):
                continue
            try:
                lid = lid_on(sewn, first[k][0], t)
            except Exception as e:
                lid = None
                say("no lid for face %d: %s" % (k, e))
            if lid is not None:
                lids.append(lid)
                sheets = [(q, x) for q, x in sheets if q != k]
        tools.append(_sewn([sewn] + lids) if lids else sewn)
    for name in singles:  # (after the lids: a lidded face's whole sheet is no longer among them)
        tools += [x for k, x in sheets if group[k] == name]
    for k in sorted(exact):
        try:
            got = exact_ends(keep[k], removed, t)
        except Exception as e:
            got = []
            say("no square end for face %d: %s" % (k, e))
        _ENDS.extend(got)
        tools += got
    for i, j, e, ang in near:  # an exact sheet only touches its smooth neighbour's: the line of touch, given to the cut
        if ang >= SMOOTH or (i not in exact and j not in exact):
            continue
        for f in (keep[i], keep[j]):
            try:
                line = touch_line(e, f, t)
                if line is not None:
                    tools.append(line)
                break
            except Exception as ex:
                say("no line of touch:", ex)
    say("sheets %d, tools %d" % (len(sheets), len(tools)))
    return tools


def _cell_distance(cell, skin, t, tol, removed, fuzzy):
    """How far the cell is from the kept skin, by its faces (a cell turned inside out reads 0 as a solid); None when it
    has no wall of its own."""
    mine = cell.Faces
    if not _ENDS:
        for f in mine:  # a corner of it nearer the skin than the wall: a cell of the wall, as its faces would say too
            for x in f.Vertexes:
                d = skin.distToShape(x)[0]
                if d < t - tol:
                    return d
        return Part.makeCompound(mine).distToShape(skin)[0]
    aside, ends = Part.makeCompound(list(removed) + _ENDS), Part.makeCompound(_ENDS)

    def on_aside(e):
        return e.Degenerated or aside.distToShape(Part.Vertex(e.valueAt((e.FirstParameter + e.LastParameter) / 2)))[0] < 1e-5
    mine = [f for f in mine if not all(on_aside(e) for e in f.Edges)]  # (those on a removed face or on a square end of the
    if not mine:                                                       # wall are not the hollow's wall)
        return None
    d, places = Part.makeCompound(mine).distToShape(skin)[:2]
    if d >= t - tol or not places or any(ends.distToShape(Part.Vertex(q[1]))[0] >= max(1e-5, 2 * fuzzy) for q in places):
        return d
    # it comes to the skin only at the rim where the wall ends square: there the hollow does reach the rim. Away from the
    # rim it must keep the wall: its faces' points, those whose nearest skin point is not on that rim
    best = float("inf")
    for f in mine:
        for p in f.tessellate(max(t / 4.0, 1e-3))[0]:
            dp, at = skin.distToShape(Part.Vertex(p))[:2]
            if dp < best and at and ends.distToShape(Part.Vertex(at[0][0]))[0] >= max(1e-4, 2 * fuzzy):
                best = dp
    return best


def _cut(part, tools, keep, removed, t, fuzzy):
    cells = [s for x in part.generalFuse(tools, fuzzy)[1][0] for s in x.Solids]
    whole = part.Volume
    vols = [abs(c.Volume) for c in cells]
    if not cells or abs(sum(vols) - whole) > 1e-3 * whole:
        raise ValueError("the part could not be cut into cells (%d, %.1f of %.1f mm3)" % (len(cells), sum(vols), whole))
    skin, tol = Part.makeCompound(keep), max(1e-3, 0.01 * t, 2 * fuzzy)
    hollow, seen = [], []
    for c, v in zip(cells, vols):
        if v < 1e-9:
            continue
        sh._stop()
        d = _cell_distance(c, skin, t, tol, removed, fuzzy)
        if d is None:
            continue
        seen.append((v, d))
        if d >= t - tol:
            hollow.append((v, c))
    say("cells %d, hollow %d; the biggest: %s" % (len(cells), len(hollow), sorted(seen, reverse=True)[:3]))
    if not hollow or sum(v for v, _c in hollow) < 1e-6 * whole:
        raise ValueError("no hollow: the wall takes the whole part, or the cells did not close")
    r = part
    for _v_, c in hollow:
        r = r.cut(c)
    return sh._without_crumbs(r)


def shell(part, removed, t):
    """The wall of the solid `part` with its faces `removed` opened, t thick inside; ValueError in plain words."""
    del LOG[:], _ENDS[:]
    keep = [f for f in part.Faces if not any(f.isSame(g) for g in removed)]
    _SKIN[0] = Part.makeCompound(keep)
    tools = _tools(keep, removed, t, part.BoundBox.DiagonalLength)
    if not tools:
        raise ValueError("the wall takes the whole part")
    why = None
    for fuzzy in (1e-5, 1e-4, 1e-3, 3e-3):  # the cut's tolerance: the finest that gives a sound, even wall
        try:
            got = _cut(part, tools, keep, removed, t, fuzzy)
            bad = None if sh._sound(got, part, True) else "not sound"
            bad = bad or uneven(got, part, removed, t)
        except Exception as e:
            if sh._stopped(e):
                raise
            bad = str(e)
        if not bad:
            return got.Solids[0]
        say("tolerance %g: %s" % (fuzzy, bad))
        why = why or bad
    raise ValueError(why)


# ----- is the wall even -----
def _samples(face, n=5):
    """Points inside the face: an n x n grid over its (u, v) range, those that fall on the face."""
    u0, u1, v0, v1 = face.ParameterRange
    out = []
    for i in range(n):
        for j in range(n):
            u, v = u0 + (u1 - u0) * (i + 0.5) / n, v0 + (v1 - v0) * (j + 0.5) / n
            if face.isPartOfDomain(u, v):
                out.append(face.valueAt(u, v))
    if not out:  # a face too narrow for the grid: its point nearest its centre
        try:
            out = [face.distToShape(Part.Vertex(face.CenterOfMass))[1][0][0]]
        except Exception:
            out = [face.CenterOfMass]
    return out


def _narrow_round(face, t):
    """A fillet no wider than the wall: the hollow's corner under it is sharp, further than t by nature."""
    s = face.Surface
    r = {"Part::GeomCylinder": "Radius", "Part::GeomSphere": "Radius", "Part::GeomToroid": "MinorRadius"}.get(s.TypeId)
    return r is not None and getattr(s, r) <= t + 1e-9


def uneven(result, base, opened, t):
    """Why the wall of `result` (the part `base` hollowed, `opened` its opened faces) is not `t` thick everywhere, or None
    when it is: no wall thinner than t, and every face that stays has the wall t under it somewhere. Corners are not held
    against it: near an edge the wall is thicker on any part."""
    tol = max(0.02 * t, 2e-3)
    skin = Part.makeCompound(base.Faces)
    kept = [f for f in base.Faces if not any(f.isSame(x) for x in opened)]
    new = [f for f in result.Faces if skin.distToShape(Part.Vertex(_samples(f, 3)[0]))[0] >= 1e-3]
    if opened and kept:  # the opening's rim meets both the removed faces' outline and the part's outer faces; the hollow's
        rim, outer = Part.makeCompound([e for f in opened for e in f.Edges]), Part.makeCompound(kept)  # wall never does
        new = [f for f in new if f.distToShape(rim)[0] > 1e-4 or f.distToShape(outer)[0] > 1e-4]
    if not new or not kept:
        return "no wall"
    inner = Part.makeCompound(new)
    # a free-form face is moved only nearly: held to 5 %, the plain ones to 2 %
    for group, allowed in (([f for f in kept if f.Surface.TypeId in _PLAIN], tol),
                           ([f for f in kept if f.Surface.TypeId not in _PLAIN], max(0.05 * t, tol))):
        if not group:
            continue
        thin, places = Part.makeCompound(group).distToShape(inner)[:2]
        if thin < t - allowed and opened and places:
            opening = Part.makeCompound(opened)
            if all(opening.distToShape(Part.Vertex(q))[0] < 1e-3 for q in places[0]):
                # measured across the opening's rim, from the end of a fillet along the opening to the hollow's edge: not a
                # thin wall; the round faces along the rim are left out
                rest = [f for f in group if f.Surface.TypeId == "Part::GeomPlane" or f.distToShape(rim)[0] > 1e-6]
                thin = Part.makeCompound(rest).distToShape(inner)[0] if rest else t
        if thin < t - allowed:
            return "the wall is %g mm in places" % round(thin, 2)
    for f in kept:
        if not _narrow_round(f, t) and not any(inner.distToShape(Part.Vertex(p))[0] <= t + tol for p in [f.CenterOfMass] + _samples(f)):
            return "a place too narrow for two walls stays solid"
    return None
