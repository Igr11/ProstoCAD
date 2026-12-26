"""Coil: ProstoCAD's own feature on OpenCASCADE, a Join or a Cut, made one of two ways:
- Circle: a sketch's circle is the spring's diameter, outside or inside, on any plane; the wire is round; the height,
  pitch and turns (two are given, the third is worked out), a cone, a flat spiral (height 0), flat ends, a start
  point and an end on a picked face (incad.core.spring_solid);
- Section: the wire's own section is drawn beside the axis and carried round it (incad.core.coil_solid).
Files made before it hold FreeCAD's Helix: they open and edit with the window they had (incad.features.shapes.COIL)."""
import json
import math

import FreeCAD as App
import Part

from incad.features.common import Field, format_picks, is_line3d, parse_picks, profile_of, resolve, value_param, value_text
from incad.features.extrude import HELPER, ROLE, UP_TO, _bound, _drop_helpers, _link_shape, _solids, _to_target, _touches

TITLE = "Coil"
ICON = "coil"
JOIN, CUT = "PartDesign::FeatureAdditivePython", "PartDesign::FeatureSubtractivePython"
TYPES = (JOIN, CUT)
MARK = "InCadCoil"  # on it: the numbers its last result was made with, as JSON
NEEDS_PROFILE = False
STRUCTURAL = ("new_solid",)  # Join and Cut can be switched on edit; a Solid of its own cannot, as Extrude's
RECREATE_ON = ("circle", "profile")  # while creating: another sketch goes to the new Solid, the one before goes back
LOCKED_WHEN_EDITING = ()
PICKS_ELSEWHERE = ("start", "axis", "to_face")  # these never decide which Solid the Coil goes to: its sketch does
PROPS = {"wire": "WireDiameter", "angle": "Angle", "height": "Height", "pitch": "Pitch", "turns": "Turns",
         "end_d": "EndDiameter", "end_turns": "ClosedTurns"}
_KIND = {"angle": "angle", "turns": "count", "end_turns": "count"}


# ----- the window -----
def _number(values, key, default):
    """A value of the window as a number: it gives numbers to its rows and texts to the session."""
    v = values.get(key)
    try:
        return float(v)
    except (TypeError, ValueError):
        pass
    try:
        return App.Units.Quantity(v).Value
    except Exception:
        return default  # (a formula: not worked out here)


def by_circle(values):
    """Made by its circle; a section given alone (an AI's call) means Section."""
    return (values.get("make") or "circle") == "circle" and not (values.get("profile") and not values.get("circle"))


def _worked_out(values):
    """The one of turns, pitch and height worked out from the other two; To gives the height itself."""
    calc = values.get("calc") or "turns"
    return "turns" if calc == "height" and values.get("extent") == "to" else calc


def is_flat(values):
    """A flat spiral: by its circle, the height typed as 0."""
    return by_circle(values) and values.get("extent", "distance") == "distance" and _worked_out(values) != "height" \
        and abs(_number(values, "height", 1.0)) < 1e-9


def _tall(values):
    return by_circle(values) and not is_flat(values)


def _closed(values):
    return values.get("coil_ends") == "flat" and _tall(values) if by_circle(values) else \
        values.get("ends") in ("closed", "ground")


def _section(values):
    return not by_circle(values)


FIELDS = (
    Field("make", "Make by", "choice", (("circle", "Circle"), ("section", "Section")), "circle"),
    Field("circle", "Circle", "pick", show_if=by_circle, pick="sketch", hint="Click the spring's circle…"),
    Field("dia", "Circle is", "choice", (("outside", "Outside Ø"), ("inside", "Inside Ø")), "outside",
          show_if=by_circle),
    Field("wire", "Wire Ø", "value_length", default="2 mm", show_if=by_circle),
    Field("start", "Start", "pick", show_if=by_circle, pick="coil_start", optional=True,
          hint="Click a point or a line…"),
    Field("angle", "Angle", "value_angle", default="0 °", show_if=by_circle, signed=True),
    Field("profile", "Profile", "pick", show_if=_section, pick="sketch", hint="Click the wire's section…"),
    Field("axis", "Axis", "pick", show_if=_section, pick="axis", optional=True, hint="Z axis"),
    Field("extent", "Extents", "choice", (("distance", "Distance"), ("to", "To")), "distance", show_if=by_circle),
    Field("to_face", "To", "pick", show_if=lambda v: by_circle(v) and v.get("extent") == "to", pick="to_face",
          hint="Click a face, a plane or a point…"),
    Field("height", "Height", "value_length", default="20 mm",
          show_if=lambda v: not by_circle(v) or v.get("extent", "distance") == "distance"),
    Field("pitch", "Pitch", "value_length", default="5 mm"),
    Field("turns", "Turns", "value_length", default="5", show_if=by_circle, step=lambda values: 0.25),
    Field("calc", "Calculate", "choice", (("turns", "Turns"), ("pitch", "Pitch"), ("height", "Height")), "turns",
          show_if=_tall),
    Field("direction", "Direction", "choice", (("default", "Forward"), ("flip", "Flipped")), "default",
          show_if=lambda v: _tall(v) and v.get("extent", "distance") == "distance"),
    Field("hand", "Rotation", "choice", (("right", "Right hand"), ("left", "Left hand")), "right"),
    Field("cone", "Cone", "bool", default=False, show_if=_tall),
    Field("end_d", "End Ø", "value_length", default="30 mm", show_if=lambda v: _tall(v) and bool(v.get("cone"))),
    Field("spiral", "Spiral", "choice", (("out", "Outwards"), ("in", "Inwards")), "out", show_if=is_flat),
    Field("coil_ends", "Ends", "choice", (("normal", "Normal"), ("flat", "Flat")), "normal", show_if=_tall),
    Field("ends", "Ends", "choice", (("open", "Open"), ("closed", "Closed"), ("ground", "Closed and ground")), "open",
          show_if=_section),
    Field("end_turns", "Closed turns", "value_length", default="1", show_if=_closed, step=lambda values: 0.25),
    Field("operation", "Operation", "choice", (("join", "Join"), ("cut", "Cut"), ("new_solid", "New Solid")), "join"),
)


def unavailable(values):
    return {"calc": ("height",) if values.get("extent") == "to" else ()}


def computed(values):
    """The values the window shows grey: worked out from the others."""
    return (_worked_out(values),) if _tall(values) else ()


def preselect(pairs):
    sk = next((o for o, _sub in pairs if o.TypeId == "Sketcher::SketchObject"), None)
    return {"circle": sk.Name} if sk is not None else {}


def defaults(doc, body, profile=None):
    return dict({f.key: f.default for f in FIELDS}, circle="", start="", profile="", axis="", to_face="")


# ----- the feature -----
_CHOICES = {"MakeBy": ("make", ("circle", "section"), ["Circle", "Section"]),
            "CircleIs": ("dia", ("outside", "inside"), ["Outside", "Inside"]),
            "Extent": ("extent", ("distance", "to"), ["Distance", "To"]),
            "Calculate": ("calc", ("turns", "pitch", "height"), ["Turns", "Pitch", "Height"]),
            "Spiral": ("spiral", ("out", "in"), ["Outwards", "Inwards"]),
            "FlatEnds": ("coil_ends", ("normal", "flat"), ["Normal", "Flat"]),
            "SectionEnds": ("ends", ("open", "closed", "ground"), ["Open", "Closed", "Closed and ground"])}


def claims(f):
    return MARK in getattr(f, "PropertiesList", ())


def is_cut(f):
    return f.TypeId == CUT


class CoilFeature:
    """The proxy; FreeCAD saves its module path and class name in the file. A Join is a PartDesign additive feature,
    a Cut a subtractive one (patterns repeat them)."""

    def __init__(self, obj):
        for name, kind, doc in (("Profile", "App::PropertyLinkSub", "The sketch with the spring's circle, or the wire's section"),
                                ("MakeBy", "App::PropertyEnumeration", "From the spring's circle, or from the wire's section"),
                                ("CircleIs", "App::PropertyEnumeration", "The circle is the spring's outside or inside diameter"),
                                ("WireDiameter", "App::PropertyLength", "The round wire's diameter"),
                                ("Start", "App::PropertyLinkSub", "The point or line the coil starts at"),
                                ("Angle", "App::PropertyAngle", "Its start turned round the axis"),
                                ("ReferenceAxis", "App::PropertyLinkSub", "The axis (made from a section)"),
                                ("Extent", "App::PropertyEnumeration", "By its height, or up to a face"),
                                ("UpToFace", "App::PropertyLinkSub", "The face it goes to (To)"),
                                ("Height", "App::PropertyDistance", "Its height; 0: a flat spiral"),
                                ("Pitch", "App::PropertyDistance", "From one turn to the next"),
                                ("Turns", "App::PropertyFloat", "How many turns"),
                                ("Calculate", "App::PropertyEnumeration", "Which one is worked out from the other two"),
                                ("Reversed", "App::PropertyBool", "Against the sketch's normal"),
                                ("LeftHanded", "App::PropertyBool", "Winds the left hand's way"),
                                ("Cone", "App::PropertyBool", "The other end has a diameter of its own"),
                                ("EndDiameter", "App::PropertyLength", "The other end's diameter (Cone)"),
                                ("Spiral", "App::PropertyEnumeration", "A flat spiral grows outwards or inwards"),
                                ("FlatEnds", "App::PropertyEnumeration", "The spring's ends"),
                                ("SectionEnds", "App::PropertyEnumeration", "The ends of a coil made from a section"),
                                ("ClosedTurns", "App::PropertyFloat", "Turns lying on the next at each end"),
                                ("OwnSolid", "App::PropertyBool", "Made as a Solid of its own"),
                                (MARK, "App::PropertyString", "The numbers it was made with")):
            if name not in obj.PropertiesList:
                obj.addProperty(kind, name, "Coil", doc)
        for name, (_key, _values, words) in _CHOICES.items():
            setattr(obj, name, words)
            setattr(obj, name, words[0])
        obj.WireDiameter, obj.Height, obj.Pitch, obj.Turns = 2.0, 20.0, 5.0, 5.0
        obj.EndDiameter, obj.ClosedTurns = 30.0, 1.0
        obj.setPropertyStatus(MARK, "Hidden")
        obj.setPropertyStatus("OwnSolid", "Hidden")
        obj.Proxy = self

    def execute(self, obj):
        from incad.core import coil_solid, extrude_solid, spring_solid, thread_order
        sk = profile_of(obj)
        if sk is None:
            raise ValueError("Its sketch is gone: pick the sketch again")
        base = obj.BaseFeature.Shape if obj.BaseFeature is not None else None
        base = base if base is not None and not base.isNull() and base.Solids else None
        if is_cut(obj) and base is None:
            raise ValueError("there is no part here to cut")
        left = bool(obj.LeftHanded)
        if obj.MakeBy == "Circle":
            sp, c, grow, x = spring_of(obj)
            more = (0.0, 0.0)
            if is_cut(obj):
                grow, more = _into_the_part(obj, base, sp, c, grow, x, left)
            tool = spring_solid.tool(sp, c, grow, x, left, more)
            made = {"turns": sp.turns, "pitch": sp.pitch, "height": sp.height, "flat": sp.flat,
                    "outside": list(sp.ends()), "inside": 2 * min(sp.r0, sp.r1) - sp.wire}
        else:
            from incad.core import regions
            faces = regions.faces_of(sk, extrude_solid.profile_faces)
            point, d = axis_line(obj)
            tool = coil_solid.tool(faces, point, d, obj.Pitch.Value, obj.Height.Value, left,
                                   {"Closed": "closed", "Closed and ground": "ground"}.get(obj.SectionEnds, "open"),
                                   obj.ClosedTurns)
            made = {}
        obj.AddSubShape = tool  # (first: a thread it crosses is found by it, incad.core.thread_order)
        thread = thread_order.crossed_thread(obj) if base is not None else None
        if thread is not None:
            raise ValueError("the coil crosses %s's modeled thread: it goes before the thread in the tree" % thread.Label)
        # never refined: refining a helical solid can corrupt it
        fine = max(0.02 * (obj.WireDiameter.Value if made else 2 * math.sqrt(sum(x.Area for x in faces) / math.pi)), 0.01)
        shape, how = spring_solid.combine(base, tool, is_cut(obj), fine)
        setattr(obj, MARK, json.dumps(dict(made, how=how)))
        obj.Shape = shape

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _made(f):
    try:
        return json.loads(getattr(f, MARK, "") or "{}")
    except ValueError:
        return {}


# ----- by the circle -----
def circle_of(sk):
    """(centre, radius, the way to the start or None) of the sketch's one circle, in the Solid's coordinates. The
    start: a point, or a line's end, drawn on the circle."""
    rings = [(g, sk.getConstruction(i)) for i, g in enumerate(sk.Geometry) if g.TypeId == "Part::GeomCircle"]
    rings = [g for g, thin in rings if not thin] or [g for g, _thin in rings]
    if not rings:
        raise ValueError("%s has no circle: draw the circle that is the diameter of the spring" % sk.Label)
    if len(rings) > 1:
        raise ValueError("%s has %d circles: leave the one that is the diameter of the spring" % (sk.Label, len(rings)))
    c, r = rings[0].Center, rings[0].Radius
    points = [App.Vector(g.X, g.Y, g.Z) for g in sk.Geometry if g.TypeId == "Part::GeomPoint"]
    for g in sk.Geometry:
        if g.TypeId == "Part::GeomLineSegment":
            points += [g.StartPoint, g.EndPoint]
    on = next((p for p in points if abs((p - c).Length - r) < 1e-4 * max(r, 1.0)), None)
    pl = sk.Placement
    return pl.multVec(c), r, None if on is None else pl.multVec(on) - pl.multVec(c)


def _mine(obj, sub):
    """The element's name; on a binder of our own, which holds that one element, without the "?" FreeCAD puts before
    it when the Solid it comes from changes."""
    return sub.lstrip("?") if hasattr(obj, HELPER) else sub


def _start_way(f, c):
    """The way from the centre to the picked Start: to a point, or along a straight edge or an axis."""
    link = f.Start
    if not link or link[0] is None:
        return None
    obj, sub = link[0], next((s for s in (link[1] or []) if s), "")
    if obj.TypeId in ("PartDesign::Point", "App::Point"):
        return obj.Placement.Base - c
    if obj.TypeId in ("PartDesign::Line", "App::Line"):
        from incad.core import revolve_solid
        return revolve_solid.axis_of_object(obj)[1]
    try:
        el = obj.Shape.getElement(_mine(obj, sub))
    except Exception:
        raise ValueError("The Start (%s of %s) is no longer there: pick it again" % (sub, obj.Label))
    if el.ShapeType == "Vertex":
        return el.Point - c
    from incad.core import revolve_solid
    a, b = (v.Point for v in (el.Vertexes[0], el.Vertexes[-1]))
    d = revolve_solid.axis_of_edge(el)[1]
    return -d if ((a + b) * 0.5 - c).dot(d) < -1e-9 else d  # (to the side of the circle the edge is on)


def _along_to(face, c, way):
    """How far along `way` (behind: below 0) the line from c meets the face's whole surface; None: nowhere."""
    line = Part.Line(c, c + way)
    points, _segments = line.intersectCS(face.Surface)
    got = [(App.Vector(p.X, p.Y, p.Z) - c).dot(way) for p in points]
    ahead = [t for t in got if t > 1e-6]
    return min(ahead) if ahead else max(got) if got else None


def spring_of(f):
    """(its numbers: spring_solid.Spring, centre, the way it grows, the way to its start) of a Coil by its circle."""
    from incad.core import spring_solid
    sk = profile_of(f)
    c, r, x = circle_of(sk)
    turn = sk.Placement.Rotation
    n = turn.multVec(App.Vector(0, 0, 1))
    if x is None:
        x = turn.multVec(App.Vector(1, 0, 0))
    picked = _start_way(f, c)
    if picked is not None:
        x = picked - n * picked.dot(n)
        if x.Length < 1e-6:
            raise ValueError("Start: pick a point off the axis, or a line that is not along it")
    x = App.Vector(x).normalize()
    angle = math.radians(f.Angle.Value)
    x = x * math.cos(angle) + n.cross(x) * math.sin(angle)
    grow = -n if f.Reversed else n
    calc, height = f.Calculate.lower(), f.Height.Value
    if f.Extent == "To":
        shape = _link_shape(f.UpToFace)
        face = shape if shape.ShapeType == "Face" else shape.Faces[0]
        far = _along_to(face, c, grow)
        if far is None:
            raise ValueError("The axis of the spring does not meet the To face: pick another")
        if abs(far) < 1e-6:
            raise ValueError("The To face lies on the circle's own plane: pick another")
        grow, height = (grow, far) if far > 0 else (-grow, -far)
        calc = "turns" if calc == "height" else calc
    elif height < -1e-9 and calc != "height":
        raise ValueError("Height must be above zero (0: a flat spiral); Direction turns the coil round")
    sp = spring_solid.Spring(2 * r, f.WireDiameter.Value, f.Pitch.Value, f.Turns, height, calc, f.CircleIs == "Inside",
                             f.EndDiameter.Value if f.Cone else None, f.Spiral != "Inwards", f.FlatEnds == "Flat",
                             f.ClosedTurns)
    return sp, c, grow, x


def _into_the_part(f, base, sp, c, grow, x, left):
    """(the way it grows, turns it runs on before its start and past its end) of a Cut: into the part whichever way
    the sketch looks, and an end standing in the air runs on until the whole wire is out."""
    from incad.core import spring_solid
    box = App.BoundBox(base.BoundBox)
    box.enlarge(1e-6)

    def within(p):
        return box.isInside(p) and base.isInside(p, 1e-6, False)

    def meets(way):
        points = spring_solid.line(sp, c, way, x, left)[2]
        return any(within(p) for p in points[::max(len(points) // 60, 1)])
    if sp.flat:
        return grow, (0.0, 0.0)
    if f.Extent != "To" and not meets(grow) and meets(-grow):
        grow = -grow
    if sp.ground:
        return grow, (0.0, 0.0)
    run = 0.6 * sp.wire / sp.pitch
    points = spring_solid.line(sp, c, grow, x, left, (run, run))[2]
    k = max(int(run * spring_solid.PER_TURN), 1)
    return grow, tuple(0.0 if any(within(p) for p in some) else run for some in (points[:k], points[-k:]))


# ----- by the section -----
def axis_line(f):
    """(point, direction) of the axis: a line of a sketch, a straight edge, an origin or a work axis."""
    from incad.features import revolve
    try:
        return revolve.axis_line(f)
    except ValueError as e:
        raise ValueError(str(e).replace("to revolve about", "of the coil"))


def _z_axis(body):
    return next(o for o in body.Origin.OriginFeatures if o.Role == "Z_Axis")


# ----- picks of another Solid -----
def _link(doc, f, text, role):
    """(object, [element]) of a pick as f's Solid sees it: an element of another Solid through a hidden binder, an
    axis of another Solid's origin as this Solid's own."""
    picks = parse_picks(doc, text)
    if not picks:
        return None
    obj, sub = resolve(*picks[0])
    if obj.TypeId == "App::Line":
        body = f.getParentGeoFeatureGroup()
        obj, sub = next((o for o in body.Origin.OriginFeatures if o.Role == getattr(obj, "Role", "")), obj), ""
        return obj, [""], None
    target, element, binder = _bound(doc, f, obj, sub, role)
    return target, [element], binder


PICKED = {"start": ("Start", "coil_start", "InCadStart"), "axis": ("ReferenceAxis", "coil_axis", "InCadAxis")}


def _set_pick(doc, f, key, text):
    """The Start or Axis link; what was picked is kept when it goes through a binder."""
    prop, role, note = PICKED[key]
    got = _link(doc, f, text, role)
    if got is None:
        setattr(f, prop, (_z_axis(f.getParentGeoFeatureGroup()), [""]) if key == "axis" else None)
    else:
        setattr(f, prop, (got[0], got[1]))
    binder = got[2] if got is not None else None
    if binder is None:
        for o in list(f.getParentGeoFeatureGroup().Group):
            if getattr(o, HELPER, None) == f.Name and getattr(o, ROLE, "") == role:
                o.getParentGeoFeatureGroup().removeObject(o)
                doc.removeObject(o.Name)
    else:
        binder.Label = "Coil %s" % key
    if binder is not None and not hasattr(f, note):
        f.addProperty("App::PropertyString", note, "InCad", "What was picked")
        f.setPropertyStatus(note, "Hidden")
    if hasattr(f, note):
        setattr(f, note, text if binder is not None else "")


def _picked(f, prop, note):
    if getattr(f, note, ""):
        return getattr(f, note)
    link = getattr(f, prop)
    if not link or link[0] is None:
        return ""
    return format_picks([(link[0], next((s for s in (link[1] or []) if s), ""))])


# ----- create, read, update -----
def _sketch(doc, values):
    key, word = ("circle", "Pick the sketch with the circle of the spring") if by_circle(values) else \
        ("profile", "Pick the profile sketch")
    for obj, sub in parse_picks(doc, values.get(key)):
        obj = resolve(obj, sub)[0] if obj.TypeId != "Sketcher::SketchObject" else obj
        if obj is not None and obj.TypeId == "Sketcher::SketchObject" and not is_line3d(obj):
            return obj
    raise ValueError(word)


def _apply(doc, f, values):
    circle = by_circle(values)
    f.Profile = _sketch(doc, values)
    for name, (key, keys, words) in _CHOICES.items():
        value = values.get(key) or keys[0]
        setattr(f, name, words[keys.index(value)] if value in keys else words[0])
    f.MakeBy = "Circle" if circle else "Section"
    f.Reversed = values.get("direction") == "flip"
    f.LeftHanded = values.get("hand") == "left"
    f.Cone = bool(values.get("cone"))
    _set_pick(doc, f, "start", values.get("start") if circle else "")
    _set_pick(doc, f, "axis", values.get("axis") if not circle else "")
    if circle and f.Extent == "To":
        if not values.get("to_face"):
            raise ValueError("Pick the face, plane or point the spring goes to")
        f.UpToFace = _to_target(doc, f, values["to_face"])
        for o in f.getParentGeoFeatureGroup().Group:
            if getattr(o, HELPER, None) == f.Name and o.Label.startswith("Extrude To"):
                o.Label = o.Label.replace("Extrude To", "Coil To")
    else:
        _drop_helpers(doc, f)
        f.UpToFace = None
    from incad.features.common import shown
    grey = computed(values)
    for field in FIELDS:
        prop = PROPS.get(field.key)
        if prop is None or field.key in grey or not shown(field, values):
            continue  # (a value not used now: it keeps what it was)
        value_param(doc, f, prop, values.get(field.key) or field.default, _KIND.get(field.key, "length"))


def _new(body, operation):
    from incad.core import document
    tip = getattr(body, "Tip", None)
    tip = tip if getattr(tip, "TypeId", "").startswith("PartDesign::") else None  # a solid step's look, not a sketch's
    f = body.newObject(CUT if operation == "cut" else JOIN, "Coil")
    CoilFeature(f)
    document.show_like(f, tip)
    return f


def _is_own(f):
    return bool(getattr(f, "OwnSolid", False))


def _bring(sk, target):
    """The sketch into the Solid `target`, as Extrude's profile goes along into a New Solid."""
    from incad.core import document
    owner = sk.getParentGeoFeatureGroup()
    if owner is target:
        return
    if owner is not None:
        owner.removeObject(sk)
    target.addObject(sk)
    document.settle_support(sk, target)  # on a face of the part: not the whole part in the new Solid


def _own_solid(doc, sk, values):
    from incad.core import document
    target = document.new_solid(doc)
    _bring(sk, target)
    f = _new(target, "join")
    f.OwnSolid = True
    _apply(doc, f, values)
    return f


def create(doc, body, profile, values):
    from incad.core import document, log
    sk = _sketch(doc, values)  # nothing is made without it
    operation = values.get("operation")
    if operation == "new_solid":
        return _own_solid(doc, sk, values)
    before = _solids(body.Tip) if body.Tip is not None else 0
    f = _new(body, operation)
    _apply(doc, f, values)
    if operation != "cut" and before:
        doc.recompute([f, body])
        if _solids(f) > before and not _touches(f):  # a piece of its own, not a second lump in the part's body
            _drop_helpers(doc, f)
            for key in PICKED:
                _set_pick(doc, f, key, "")
            body.removeObject(f)
            doc.removeObject(f.Name)
            f = _own_solid(doc, sk, values)
            document.show_result(body)
            log.report("info", "%s does not touch the part: made as its own Solid (%s)"
                       % (f.Label, f.getParentGeoFeatureGroup().Label))
    return f


def read(doc, f):
    values = defaults(doc, None)
    name = profile_of(f).Name if profile_of(f) is not None else ""
    circle = f.MakeBy == "Circle"
    values["circle" if circle else "profile"] = name
    for prop, (key, keys, words) in _CHOICES.items():
        values[key] = keys[words.index(getattr(f, prop))]
    values.update(direction="flip" if f.Reversed else "default", hand="left" if f.LeftHanded else "right",
                  cone=bool(f.Cone), operation="cut" if is_cut(f) else "new_solid" if _is_own(f) else "join")
    values["start"] = _picked(f, *PICKED["start"][::2])
    axis = _picked(f, *PICKED["axis"][::2]) if not circle else ""
    body = f.getParentGeoFeatureGroup()
    values["axis"] = "" if body is not None and axis == _z_axis(body).Name else axis
    values["to_face"] = _picked(f, "UpToFace", UP_TO)
    for key, prop in PROPS.items():
        values[key] = value_text(doc, f, prop) or values[key]
    values.update(_shown_numbers(f, values))
    return values


def _shown_numbers(f, values):
    """The number worked out from the others, as the window shows it."""
    made = _made(f)
    out = {}
    for key in computed(values):
        if key in made:
            out[key] = "%.10g" % made[key] if key == "turns" else "%.10g mm" % made[key]
    return out


def adjusted(doc, f):
    return _shown_numbers(f, read(doc, f)) if "Invalid" not in f.State else {}


def made_info(f):
    """Under the fields: the spring's own diameters."""
    made = _made(f)
    if "outside" not in made or f.MakeBy != "Circle" or "Invalid" in f.State:
        return ""
    a, b = ("%.4g" % v for v in made["outside"])
    return "Outside Ø %s, inside Ø %.4g" % (a if a == b else "%s to %s" % (a, b), made["inside"])


def update(doc, f, values):
    sk = _sketch(doc, values)  # before the old feature goes: a bad value stays non-fatal
    operation = values.get("operation") or "join"
    if _is_own(f) != (operation == "new_solid"):
        if _is_own(f):
            raise ValueError("This coil is a Solid of its own: it can't turn into a %s of the part here. Join or cut "
                             "it with Boolean, or delete it and make the Coil again"
                             % ("Join" if operation == "join" else "Cut"))
        raise ValueError("This coil belongs to the part: it can't turn into a Solid of its own. Delete it and make "
                         "the Coil again with New Solid")
    if _is_own(f):
        _bring(sk, f.getParentGeoFeatureGroup())
    want = CUT if operation == "cut" else JOIN
    if f.TypeId != want:
        f = _switched(doc, f, want)
    _apply(doc, f, values)
    return f


def _switched(doc, old, type_id):
    """The Coil made again as the other kind (Join <-> Cut), in its place with its values and links; what is built on
    it stays on the same faces."""
    from incad.core import document
    from incad.features import own_pattern
    body = old.getParentGeoFeatureGroup()
    old_shape = old.Shape.copy()
    label, visible, was_tip = old.Label, old.Visibility, body.Tip is old
    f = doc.addObject(type_id, "Coil")
    CoilFeature(f)
    body.insertObject(f, old, True)  # right after it, then in its place
    f.BaseFeature = old.BaseFeature
    f.Profile = old.Profile
    for prop, text in ((n, getattr(old, n, "")) for n in (UP_TO, PICKED["start"][2], PICKED["axis"][2])):
        if text:
            f.addProperty("App::PropertyString", prop, "InCad", "What was picked")
            f.setPropertyStatus(prop, "Hidden")
            setattr(f, prop, text)
    for prop in list(_CHOICES) + list(PROPS.values()) + ["Reversed", "LeftHanded", "Cone"]:
        setattr(f, prop, getattr(old, prop))
    for path, expr in old.ExpressionEngine:
        f.setExpression(path.lstrip("."), expr)
    for h in [o for o in body.Group if getattr(o, HELPER, None) == old.Name]:
        setattr(h, HELPER, f.Name)
    users = [o for o in old.InList if o is not body and o is not f]
    for o in users:
        if getattr(o, "BaseFeature", None) is old:
            o.BaseFeature = f
    if was_tip:
        body.Tip = f
    doc.recompute([f])
    for o in users:
        own_pattern._relink(o, old, f, old_shape)
    document.show_like(f, old)
    body.removeObject(old)
    doc.removeObject(old.Name)
    f.Label = label
    f.Visibility = visible
    return f


def _pad_of(f):
    return f
