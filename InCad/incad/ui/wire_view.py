"""Wireframe as ProstoCAD 0.20 draws it: the edges in front light and wider, those behind barely seen, and the outline
of the round faces (where a face turns from the viewer) with no seam lines. Drawn by a node of its own put before the
objects in the view: all the lines pale, then the faces into the depth alone, then what is in front of them over it.
FreeCAD's own picture of the Solids is not painted meanwhile, but stays in the scene: faces and edges are picked and
light up as in Shaded. No property of any object is touched."""
import ctypes
import ctypes.util
import sys

import FreeCAD as App

from incad.core import log

COLORS = {"dark": ("#c3c7cc", "#484d54"), "light": ("#23262c", "#b4b9c2")}  # (in front, behind)
WIDE, THIN = (1.1, 1.6), (0.8, 1.0)  # their widths: points, and at least this many of the screen's pixels

# the outline: each triangle finds its piece of it by its corners' normals, so it is right at every turn of the view
_VERT = """varying vec3 turn;
varying vec3 eye;
varying float faces;  // above 0: towards the viewer
void main() {
    vec4 e = gl_ModelViewMatrix * gl_Vertex;
    eye = e.xyz;
    turn = normalize(gl_NormalMatrix * gl_Normal);
    faces = gl_ProjectionMatrix[3][3] > 0.5 ? turn.z : dot(turn, -normalize(e.xyz));  // parallel view, else the eye
    gl_Position = gl_ProjectionMatrix * e;
    gl_FrontColor = gl_Color;
}"""
_GEOM = """#version 120
#extension GL_EXT_geometry_shader4 : enable
varying in vec3 turn[3];
varying in vec3 eye[3];
varying in float faces[3];
void main() {
    if ((faces[0] >= 0.0) == (faces[1] >= 0.0) && (faces[1] >= 0.0) == (faces[2] >= 0.0)) return;
    if (distance(turn[0], turn[1]) < 1e-3 && distance(turn[0], turn[2]) < 1e-3) return;  // flat, seen edge on
    vec3 at[2];
    vec3 along[2];
    int n = 0;
    for (int i = 0; i < 3; i++) {
        int j = i == 2 ? 0 : i + 1;
        if (n < 2 && (faces[i] >= 0.0) != (faces[j] >= 0.0)) {
            at[n] = mix(eye[i], eye[j], faces[i] / (faces[i] - faces[j]));
            along[n] = eye[j] - eye[i];
            n++;
        }
    }
    if (n < 2 || distance(at[0], at[1]) < 1e-9) return;
    // the triangles beside it may stand before it by as much as this one goes back: drawn that much nearer
    vec3 line = normalize(at[1] - at[0]);
    float back = 0.0;
    for (int i = 0; i < 2; i++) {
        vec3 to = gl_ProjectionMatrix[3][3] > 0.5 ? vec3(0.0, 0.0, 1.0) : -normalize(at[i]);
        back = max(back, abs(dot(along[i] - dot(along[i], line) * line, to)));
    }
    for (int i = 0; i < 2; i++) {
        vec3 to = gl_ProjectionMatrix[3][3] > 0.5 ? vec3(0.0, 0.0, 1.0) : -normalize(at[i]);
        vec4 e = vec4(at[i] + to * back, 1.0);
        gl_FrontColor = gl_FrontColorIn[0];
        gl_ClipVertex = e;  // Section View cuts it too
        gl_Position = gl_ProjectionMatrix * e;
        EmitVertex();
    }
    EndPrimitive();
}"""
_FRAG = "void main() { gl_FragColor = gl_Color; }"

_COLOR_MASK_ALL = (1, 1, 1, 1)
_POLYGON_OFFSET_FILL, _DEPTH_BUFFER_BIT = 0x8037, 0x0100
_gl_lib = None


def _gl():
    global _gl_lib
    if _gl_lib is None:
        if sys.platform == "darwin":
            lib = ctypes.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")
        elif sys.platform == "win32":
            lib = ctypes.windll.opengl32
        else:
            lib = ctypes.CDLL(ctypes.util.find_library("GL") or "libGL.so.1")
        lib.glPolygonOffset.argtypes = (ctypes.c_float, ctypes.c_float)
        _gl_lib = lib
    return _gl_lib


def _gl_new(name):
    """A function newer than OpenGL 1.1: Windows gives those only through the driver."""
    if sys.platform != "win32":
        return getattr(_gl(), name)
    find = _gl().wglGetProcAddress
    find.restype, find.argtypes = ctypes.c_void_p, (ctypes.c_char_p,)
    at = find(name.encode())
    if not at:
        raise AttributeError(name)
    kinds = {"glCreateShader": (ctypes.c_uint, ctypes.c_uint), "glCreateProgram": (ctypes.c_uint,),
             "glShaderSource": (None, ctypes.c_uint, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p),
             "glIsProgram": (ctypes.c_ubyte, ctypes.c_uint),
             "glAttachShader": (None, ctypes.c_uint, ctypes.c_uint),
             "glProgramParameteriEXT": (None, ctypes.c_uint, ctypes.c_uint, ctypes.c_int),
             "glGetProgramiv": (None, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p),
             "glGetProgramInfoLog": (None, ctypes.c_uint, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)}
    return ctypes.WINFUNCTYPE(*kinds.get(name, (None, ctypes.c_uint)))(at)


def _context():
    """The drawing context painted into now (the window's, a saved picture's): a program belongs to one."""
    f = {"darwin": "CGLGetCurrentContext", "win32": "wglGetCurrentContext"}.get(sys.platform, "glXGetCurrentContext")
    f = getattr(_gl(), f)
    f.restype = ctypes.c_void_p
    return f()


def _outline_program():
    """The outline's program, made in the context painted into. By hand: Coin 4.0.10's own shader nodes link a
    geometry shader without its kinds and its number of points, which always fails."""
    program = _gl_new("glCreateProgram")()
    for kind, source in ((0x8B31, _VERT), (0x8DD9, _GEOM), (0x8B30, _FRAG)):
        shader = _gl_new("glCreateShader")(kind)
        text = ctypes.c_char_p(source.encode())
        _gl_new("glShaderSource")(shader, 1, ctypes.byref(text), None)
        _gl_new("glCompileShader")(shader)
        _gl_new("glAttachShader")(program, shader)
    for name, value in ((0x8DDB, 4), (0x8DDC, 3), (0x8DDA, 2)):  # triangles in, line strips out, two points
        _gl_new("glProgramParameteriEXT")(program, name, value)
    _gl_new("glLinkProgram")(program)
    done = ctypes.c_int(0)
    _gl_new("glGetProgramiv")(program, 0x8B82, ctypes.byref(done))
    if not done.value:
        why = ctypes.create_string_buffer(2000)
        _gl_new("glGetProgramInfoLog")(program, 2000, None, why)
        raise RuntimeError(why.value.decode("utf-8", "replace").strip() or "not linked")
    return program


def _node(name, **fields):
    from pivy import coin
    n = coin.SoType.fromName(name).createInstance()
    if fields:
        n.set(" ".join("%s %s" % kv for kv in fields.items()))
    return n


def _group(*children):
    from pivy import coin
    g = coin.SoSeparator()
    for c in children:
        g.addChild(c)
    return g


def _hold(node):
    """Kept while this view uses it: a closed file or a deleted Solid takes its nodes away, and Python's name for a
    node does not keep it."""
    if node is not None:
        node.ref()
    return node


def _key(node):
    return int(node.this)


# ----- the edges that only divide one round face -----
_ROUND = ("Cylinder", "Cone", "Sphere", "Toroid")
_PLAIN = ("Plane", "BezierSurface", "OffsetSurface")


def _one_line(a, p, b, q):
    d = q - p
    return a.cross(b).Length < 1e-5 and (d - a * d.dot(a)).Length < 1e-4


def _one_surface(x, y):
    """Two faces' surfaces are one cylinder, cone, sphere or torus."""
    kind = x.__class__.__name__
    if kind != y.__class__.__name__ or kind not in _ROUND:
        return False
    if kind == "Cylinder":
        return abs(x.Radius - y.Radius) < 1e-4 and _one_line(x.Axis, x.Center, y.Axis, y.Center)
    if kind == "Cone":
        return x.Apex.distanceToPoint(y.Apex) < 1e-4 and abs(abs(x.SemiAngle) - abs(y.SemiAngle)) < 1e-5 and \
            _one_line(x.Axis, x.Apex, y.Axis, y.Apex)
    if x.Center.distanceToPoint(y.Center) > 1e-4:
        return False
    if kind == "Sphere":
        return abs(x.Radius - y.Radius) < 1e-4
    return abs(x.MajorRadius - y.MajorRadius) < 1e-4 and abs(x.MinorRadius - y.MinorRadius) < 1e-4 and \
        _one_line(x.Axis, x.Center, y.Axis, y.Center)


def _on_face(face, edge, count):
    """`count` points along the edge as the face's own (u, v)."""
    curve, a, b = face.curveOnSurface(edge)
    return [curve.value(a + (b - a) * k / (count - 1.0)) for k in range(count)]


def _smooth_seam(edge, face, kind):
    """A closed face meets itself smoothly along this edge (a drop's point stays an edge)."""
    if kind in _ROUND:
        return True
    for p, q in list(zip(_on_face(face, edge, 9), _on_face(face, edge.reversed(), 9)))[1:-1]:
        if face.normalAt(p.x, p.y).dot(face.normalAt(q.x, q.y)) < 0.999:
            return False
    return True


def seams(shape):
    """The places (from 0) among the shape's edges of those that only divide one round face: where a closed face meets
    itself smoothly, and where two faces of one surface meet along its length (a STEP's round faces come in halves)."""
    here = {}  # an edge's hash -> [(edge, its face, the face's surface)]
    for f in shape.Faces:
        try:
            surface = f.Surface
        except Exception:
            continue
        if surface.__class__.__name__ in _PLAIN:
            continue
        for e in f.Edges:
            here.setdefault(e.hashCode(), []).append((e, f, surface))
    out = set()
    if not here:
        return out
    for i, e in enumerate(shape.Edges):
        at = []
        for x, f, s in here.get(e.hashCode(), ()):
            if x.isSame(e) and not any(f.isSame(g) for g, _s in at):
                at.append((f, s))
        try:
            if not at or e.Degenerated:
                continue
            face, surface = at[0]
            kind = surface.__class__.__name__
            if len(at) == 1:
                if e.isSeam(face) and _smooth_seam(e, face, kind):
                    out.add(i)
            elif len(at) == 2 and _one_surface(surface, at[1][1]):
                uv = _on_face(face, e, 5)
                us, vs = [p.x for p in uv], [p.y for p in uv]
                if max(us) - min(us) < 1e-4 or (kind == "Toroid" and max(vs) - min(vs) < 1e-4):
                    out.add(i)
        except Exception:
            continue  # (an edge with no curve on its face: drawn as any other)
    return out


def _bare(index, shape):
    """The edge set's indices without the seams. FreeCAD keeps one run for each edge of the shape, in their order."""
    runs, run = [], []
    for v in index:
        if v < 0:
            runs.append(run)
            run = []
        else:
            run.append(v)
    skip = seams(shape) if shape is not None and len(runs) == len(shape.Edges) else ()
    out = []
    for i, r in enumerate(runs):
        if i not in skip and len(r) > 1:
            out += r
            out.append(-1)
    return out


# ----- what stands in the view -----
class _Paths(list):
    """The paths found, with the action they belong to: they are gone with it."""
    action = None


def _search(node, kind, everything=False):
    from pivy import coin
    a = coin.SoSearchAction()
    a.setType(coin.SoType.fromName(kind))
    a.setInterest(coin.SoSearchAction.ALL)
    a.setSearchingAll(everything)
    a.apply(node)
    paths = a.getPaths()
    found = _Paths(paths[i] for i in range(paths.getLength()))
    found.action = a
    return found


def _owners():
    """{a view provider's root node: its object}, of every open file (an assembly's parts are in files of their own)."""
    out = {}
    for doc in App.listDocuments().values():
        for o in doc.Objects:
            root = getattr(getattr(o, "ViewObject", None), "RootNode", None)
            if root is not None:
                out[_key(root)] = o
    return out


def _solid_shape(obj):
    try:
        if obj.isDerivedFrom("App::Link"):
            obj = obj.getLinkedObject(True)
        shape = getattr(obj, "Shape", None)
        return shape if shape is not None and not shape.isNull() and shape.Solids else None
    except Exception:
        return None


class _Piece:
    """One Solid's faces and edges as this view draws them: its points, normals and triangles are FreeCAD's own nodes,
    so they follow the shape by themselves."""

    def __init__(self, coords, normals, binding, faceset, edgeset):
        from pivy import coin
        self.faceset, self.edgeset = _hold(faceset), _hold(edgeset)
        self.turn_f, self.turn_e = coin.SoMatrixTransform(), coin.SoMatrixTransform()
        self.tris = coin.SoIndexedFaceSet()
        self.tris.coordIndex.connectFrom(faceset.getField("coordIndex"))
        self.lines = coin.SoIndexedLineSet()
        self.faces = _group(self.turn_f, coords, *([normals] if normals else []), *([binding] if binding else []),
                            self.tris)
        self.edges = _group(self.turn_e, coords, self.lines)
        for g in (self.faces, self.edges):
            _hold(g)
        self.made_of = None

    def drop(self):
        self.tris.coordIndex.disconnect()
        for n in (self.faces, self.edges, self.faceset, self.edgeset):
            if n is not None:
                n.unref()

    def follow(self, matrix, shape):
        for t in (self.turn_f, self.turn_e):
            if not t.matrix.getValue().equals(matrix, 1e-7):
                t.matrix.setValue(matrix)
        now = (self.edgeset.getNodeId() if self.edgeset is not None else 0, shape.hashCode() if shape else 0)
        if now != self.made_of:
            self.made_of = now
            index = list(self.edgeset.getField("coordIndex").getValues()) if self.edgeset is not None else []
            index = _bare(index, shape)
            self.lines.coordIndex.setNum(0)
            if index:
                self.lines.coordIndex.setValues(0, len(index), index)


class WireView:
    """Wireframe in one 3D view."""

    def __init__(self, view, theme):
        from pivy import coin
        self.view, self.root = view, _hold(view.getSceneGraph())
        self.key = _key(self.root)
        self.pieces = {}
        self.hidden = {}  # a view provider's root -> (it, the node that keeps its own picture off)
        self._seen, self._closed = None, False
        self._calls = []
        self.programs = {}  # a drawing context -> its outline program, 0 where there can be none
        self.faces, self.edges = coin.SoGroup(), coin.SoGroup()
        self.front, self.behind = coin.SoBaseColor(), coin.SoBaseColor()
        self.wide, self.thin = coin.SoDrawStyle(), coin.SoDrawStyle()
        self.outline = coin.SoSwitch()  # off on a graphics card without geometry shaders
        self.outline.whichChild = coin.SO_SWITCH_ALL
        self.outline.addChild(_node("LightModel", model="PHONG"))  # (the normals are sent only with it)
        self.outline.addChild(self._call(self._outline_on))
        self.outline.addChild(self.faces)
        self.outline.addChild(self._call(self._outline_off))
        outline = _group(self.outline)
        self.node = _group(
            _node("PickStyle", style="UNPICKABLE"), _node("LightModel", model="BASE_COLOR"), self._call(self._begin),
            _group(_node("DepthBuffer", test="FALSE", write="FALSE"), self.behind, self.thin, self.edges, outline),
            _group(self._call(self._depth_only), self.faces, self._call(self._paint)),
            _group(self.front, self.wide, self.edges, outline),
            _group(self._call(self._edges_only), self.edges, self._call(self._paint)))
        _hold(self.node).renderCaching = coin.SoSeparator.OFF
        self.set_theme(theme)
        at, self.objects = self._objects()
        _hold(self.objects)
        self.root.insertChild(self.node, at)  # after the camera, the lights and Section View's cut, before the objects
        self.sync()

    def _objects(self):
        """(the place in the scene, the group) of what FreeCAD draws for the objects."""
        for i in range(self.root.getNumChildren()):
            n = self.root.getChild(i)
            if n.getName().getString() == "ObjectGroup":
                return i, n
        return self.root.getNumChildren(), self.root

    # ----- called while the view is painted -----
    def _call(self, fn):
        from pivy import coin
        gl_action = coin.SoGLRenderAction.getClassTypeId()

        def run(_data, action):
            if action.isOfType(gl_action):
                try:
                    fn()
                except Exception:
                    log.logger().exception("Wireframe")
        self._calls.append(run)
        c = coin.SoCallback()
        c.setCallback(run, None)
        return c

    def _begin(self):
        now = self.objects.getNodeId()  # (a change under a node gives it a new id)
        if now != self._seen:
            self._seen = now
            self._later(self.sync)

    def _outline_on(self):
        here = _context()
        if self.programs.get(here) and not _gl_new("glIsProgram")(self.programs[here]):
            del self.programs[here]  # a new context in the place of a closed one
        if here not in self.programs:
            try:
                self.programs[here] = _outline_program()
            except Exception as e:
                self.programs[here] = 0
                log.logger().info("Wireframe: round faces have no outline here: %s", e)
                self._later(self._no_outline)
        if self.programs[here]:
            _gl_new("glUseProgram")(self.programs[here])
        else:  # (the faces come next all the same: nothing of them is painted)
            _gl().glColorMask(0, 0, 0, 0)

    def _outline_off(self):
        _gl().glColorMask(*_COLOR_MASK_ALL)
        if self.programs.get(_context()):
            _gl_new("glUseProgram")(0)

    def _depth_only(self):
        gl = _gl()
        gl.glColorMask(0, 0, 0, 0)
        gl.glEnable(_POLYGON_OFFSET_FILL)
        gl.glPolygonOffset(2.0, 8.0)

    def _edges_only(self):
        """What comes after finds only the edges in the depth: a sketch or a lit face behind is seen."""
        gl = _gl()
        gl.glClear(_DEPTH_BUFFER_BIT)
        gl.glColorMask(0, 0, 0, 0)

    @staticmethod
    def _paint():
        gl = _gl()
        gl.glPolygonOffset(0.0, 0.0)
        gl.glDisable(_POLYGON_OFFSET_FILL)
        gl.glColorMask(*_COLOR_MASK_ALL)

    # ----- following the part -----
    def _later(self, fn):
        from incad.qt import QtCore

        def go():
            if not self._closed:
                try:
                    fn()
                except Exception:
                    log.logger().exception("Wireframe")
        QtCore.QTimer.singleShot(0, go)

    def _no_outline(self):
        from pivy import coin
        self.outline.whichChild = coin.SO_SWITCH_NONE

    def set_theme(self, theme):
        front, behind = COLORS.get(theme, COLORS["light"])
        for node, c in ((self.front, front), (self.behind, behind)):
            node.rgb.setValue(*[int(c[i:i + 2], 16) / 255.0 for i in (1, 3, 5)])
        try:
            from incad.qt import viewport_of
            k = viewport_of(self.view).devicePixelRatioF()
        except Exception:
            k = 1.0
        for node, (points, least) in ((self.wide, WIDE), (self.thin, THIN)):
            node.lineWidth.setValue(max(points * k, least))

    def sync(self):
        """The Solids shown now, where they stand, and FreeCAD's own picture of them off."""
        from pivy import coin
        owners, found, hide = _owners(), {}, {}
        region = coin.SbViewportRegion()
        paths = _search(self.root, "SoBrepFaceSet")
        for path in paths:
            nodes = [path.getNode(i) for i in range(path.getLength())]
            on_way = [(n, owners[_key(n)]) for n in nodes if _key(n) in owners]
            if not on_way:
                continue
            shape = _solid_shape(on_way[-1][1])
            if shape is None:
                continue  # an area of a sketch, a surface, a plane: as in Shaded
            keep = next(((n, o) for n, o in on_way if o.isDerivedFrom("App::Link")), on_way[-1])[0]
            hide[_key(keep)] = (keep, nodes[[_key(n) for n in nodes].index(_key(keep)) + 1])
            key = tuple(_key(n) for n in nodes)
            piece = self.pieces.get(key) or self._piece(path, nodes)
            if piece is None:
                continue
            a = coin.SoGetMatrixAction(region)
            a.apply(path)
            piece.follow(a.getMatrix(), shape)
            found[key] = piece
        if list(found) != list(self.pieces):
            for g in (self.faces, self.edges):
                g.removeAllChildren()
            for p in found.values():
                self.faces.addChild(p.faces)
                self.edges.addChild(p.edges)
            gone = [p for k, p in self.pieces.items() if found.get(k) is not p]
            self.pieces = found
            for p in gone:
                p.drop()
        for k in [k for k in self.hidden if k not in hide]:
            self._show_again(k)
        for k, (root, shown) in hide.items():
            if k not in self.hidden:
                off = _hold(_node("DrawStyle", style="INVISIBLE"))
                off.setOverride(True)
                root.insertChild(off, max(root.findChild(shown), 0))  # before what it shows (a preview may follow that)
                self.hidden[k] = (_hold(root), off)

    @staticmethod
    def _piece(path, nodes):
        faceset = path.getTail()
        got = {}
        for i in range(len(nodes) - 1, 0, -1):  # what holds for the face set: the last ones before it on its way
            parent = nodes[i - 1]
            for j in range(path.getIndex(i) - 1, -1, -1):
                n = parent.getChild(j)
                got.setdefault(n.getTypeId().getName().getString(), n)
        coords = got.get("Coordinate3")
        if coords is None:
            return None
        edgeset = None
        for n in reversed(nodes[:-1]):  # the edges of the same view provider
            sets = _search(n, "SoBrepEdgeSet", everything=True)
            if sets:
                edgeset = sets[0].getTail()
                break
        return _Piece(coords, got.get("Normal"), got.get("NormalBinding"), faceset, edgeset)

    def _show_again(self, key):
        root, off = self.hidden.pop(key)
        i = root.findChild(off)
        if i >= 0:
            root.removeChild(i)
        off.unref()
        root.unref()

    def set_awake(self, on):
        """A part's own picture is shared with an assembly it stands in: kept off only while this file is in front."""
        for _root, off in self.hidden.values():
            if off.isOverride() != on:
                off.setOverride(on)
                off.style.setIgnored(not on)

    def close(self):
        self._closed = True
        for k in list(self.hidden):
            self._show_again(k)
        i = self.root.findChild(self.node)
        if i >= 0:
            self.root.removeChild(i)
        for p in self.pieces.values():
            p.drop()
        self.pieces = {}
        for n in (self.node, self.objects, self.root):
            n.unref()
