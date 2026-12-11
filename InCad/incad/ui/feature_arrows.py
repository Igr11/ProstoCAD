"""Drag handles on the model for feature dialogs (the user: an arrow for Extrude's distance, an arc for Revolve's
angle, previewed live, whole mm / 5° steps, ⌘ (Ctrl) for any value, a hint over them). Move Face's arrow does the
work (hit-testing, the drag through Navigator.handle_hook, the zoom watcher); these say where they sit."""
import FreeCAD as App

from incad.ui.move_face_arrow import FINE, FaceArrow


def _profile_frame(f):
    """(centre of the profile, its normal) in global coordinates, or None."""
    from incad.features.common import profile_of
    sk = profile_of(f)
    if sk is None or sk.Shape.isNull():
        return None
    try:
        sketch_global = sk.getGlobalPlacement()
    except Exception:
        sketch_global = sk.Placement
    to_global = sketch_global.multiply(sk.Placement.inverse())  # the body's own placement
    centre = to_global.multVec(sk.Shape.BoundBox.Center)
    return centre, sketch_global.Rotation.multVec(App.Vector(0, 0, 1))


class ExtrudeArrow(FaceArrow):
    """At the end of the extrusion, along it: Distance (with ⇆, half of it each way: the arrow drags both)."""
    LOWEST = FINE  # an extrusion needs some length; a drag back through the sketch does not flip it

    def _pad(self):
        from incad.features.extrude import _pad_of
        f = self.session.feature
        return _pad_of(f) if f is not None else None

    def _symmetric(self):
        return self._values().get("direction") == "symmetric"

    def _value(self, f):
        pad = self._pad() or f
        length = pad.Length.Value
        return length / 2 if pad.SideType == "Symmetric" else length

    def _field(self, t):
        return 2 * t if self._symmetric() else t

    def _coord(self, value):
        return value / 2 if self._symmetric() else value

    def _place(self, distance=None):
        pad = self._pad()
        if pad is None or not self._usable():
            return None  # To Next / Through All / To: no distance to drag
        frame = _profile_frame(pad)
        if frame is None:
            return None
        centre, n = frame
        d = -n if self._values().get("direction") == "flip" else n
        t = self._value(pad) if distance is None else distance
        return centre + d * t, d


def extrude_overlay(shell, session):
    return ExtrudeArrow(shell, session)


ANGLE_STEP, ANGLE_FINE = 5.0, 0.1  # a drag snaps to 5°; with ⌘ (Ctrl) held, to 0.1°


def snapped_angle(value, fine=None):
    if fine is None:
        from incad.qt import QtCore, QtWidgets
        fine = bool(QtWidgets.QApplication.keyboardModifiers() & QtCore.Qt.ControlModifier)
    step = ANGLE_FINE if fine else ANGLE_STEP
    return round(round(value / step) * step, 4) + 0.0


class RevolveArc(FaceArrow):
    """An arc round the axis from the profile to where the revolve ends, with a knob there to drag the Angle (the
    first one with Two angles). The knob sits at the profile's outermost point's radius, at its centre's height."""
    FIELD = "angle"

    def __init__(self, shell, session):
        from incad.ui.move_face_arrow import FREE_KEY
        self.HINT = "Drag to change the angle (5° steps; hold %s for any value)" % FREE_KEY
        self._frame = None
        FaceArrow.__init__(self, shell, session)

    def _usable(self):
        return self._values().get("extent") in ("angle", "two_angles")

    def _value(self, f):
        return f.Angle.Value

    def _axis_frame(self, f):
        """(point on the axis, axis direction, zero direction, radius, sense) in global coordinates, or None."""
        from incad.features.common import profile_of
        sk = profile_of(f)
        if sk is None or sk.Shape.isNull() or not sk.Shape.Vertexes:
            return None
        try:
            to_global = sk.getGlobalPlacement().multiply(sk.Placement.inverse())  # the body's placement
        except Exception:
            to_global = App.Placement()
        a = to_global.Rotation.multVec(App.Vector(f.Axis))
        if a.Length < 1e-9:
            return None
        a.normalize()
        b = to_global.multVec(App.Vector(f.Base))
        centre = to_global.multVec(sk.Shape.BoundBox.Center)
        h = (centre - b).dot(a)
        radial = [(p - b) - a * (p - b).dot(a) for p in (to_global.multVec(v.Point) for v in sk.Shape.Vertexes)]
        radius = max(r.Length for r in radial)
        u = (centre - b) - a * h
        if u.Length < 1e-6 * max(radius, 1.0):
            u = max(radial, key=lambda r: r.Length)
        if radius < 1e-6 or u.Length < 1e-9:
            return None
        u.normalize()
        return b + a * h, a, u, radius, -1.0 if f.Reversed else 1.0

    def _at(self, degrees, frame=None):
        import math
        o, a, u, radius, sense = frame or self._frame
        t = math.radians(degrees) * sense
        return o + (u * math.cos(t) + a.cross(u) * math.sin(t)) * radius

    def refresh(self):
        from incad.ui.move_face_arrow import _screen_size, viewport_of
        self._remove_node()
        f, view = self.session.feature, self._active_view()
        if f is None or view is None or not self._usable():
            return
        frame = self._axis_frame(f)
        if frame is None:
            return
        self._frame = frame
        refused = "Invalid" in f.State and self._good is not None
        if not refused:
            self._good = f.Angle.Value
        angle = self._drag[3] if self._drag is not None else (self._good if refused else f.Angle.Value)
        self._built = angle
        if self._drag is None:
            self._label = "%g °" % round(angle, 4)
        knob = self._at(angle)
        try:
            vp = viewport_of(view)
            size = _screen_size(view, vp, knob) or frame[3]
            dpr = vp.devicePixelRatioF()
        except Exception:
            size, dpr = frame[3], 1.0
        self._watch_zoom(view)
        self._nodes = self._arc_node(angle, size, dpr)
        self.root = self._nodes["root"]
        view.getSceneGraph().addChild(self.root)
        self._geom, self._view = (knob, None, size), view

    def _arc_node(self, angle, size, dpr):
        from pivy import coin
        from incad.ui import theme as themes
        from incad.ui.move_face_arrow import NAME, _rgb
        palette = themes.PALETTES[self.shell.theme]
        root = coin.SoAnnotation()
        root.setName(NAME)
        pick = coin.SoPickStyle()
        pick.style = coin.SoPickStyle.UNPICKABLE
        root.addChild(pick)
        color = coin.SoBaseColor()
        style = coin.SoDrawStyle()
        root.addChild(color)
        root.addChild(style)
        n = max(2, int(abs(angle) / 3) + 2)
        pts = [self._at(angle * k / (n - 1)) for k in range(n)]
        coords = coin.SoCoordinate3()
        coords.point.setValues(0, n, [(p.x, p.y, p.z) for p in pts])
        root.addChild(coords)
        root.addChild(coin.SoLineSet())
        knob = pts[-1]
        sep = coin.SoSeparator()
        move = coin.SoTranslation()
        move.translation.setValue(knob.x, knob.y, knob.z)
        ball = coin.SoSphere()
        sep.addChild(move)
        sep.addChild(ball)
        root.addChild(sep)
        lab = coin.SoSeparator()
        c = coin.SoBaseColor()
        c.rgb.setValue(*_rgb(palette["text"]))
        out = knob - self._frame[0]
        at = knob + (out * (1.0 / out.Length)) * (size * 0.3) if out.Length > 1e-9 else knob
        t = coin.SoTranslation()
        t.translation.setValue(at.x, at.y, at.z)
        font = coin.SoFont()
        font.size = 14 * dpr
        label = coin.SoText2()
        label.string = self._label.replace(" °", "°")  # the view's font spaces "90 °" wide apart
        for node in (c, t, font, label):
            lab.addChild(node)
        root.addChild(lab)
        nodes = dict(root=root, color=color, style=style, ball=ball, label=label, size=size)
        self._paint(nodes)
        return nodes

    def _paint(self, nodes):
        from incad.ui import theme as themes
        from incad.ui.move_face_arrow import _rgb
        palette = themes.PALETTES[self.shell.theme]
        nodes["color"].rgb.setValue(*_rgb(palette["accent" if self.lit else "marker_end"]))
        nodes["style"].lineWidth = 5 if self.lit else 3
        nodes["ball"].radius = nodes["size"] * (0.11 if self.lit else 0.08)

    def _set_lit(self, lit):
        if lit != self.lit:
            self.lit = lit
            if self._nodes is not None:
                self._paint(self._nodes)

    def _hit(self, viewport, x, y):
        import math
        from incad.ui import dof_handles as dh
        from incad.ui.move_face_arrow import viewport_of
        session = self.session
        if self.root is None or self._frame is None or session.dialog is None or getattr(session, "_closed", False):
            return None
        if not self._usable():
            return None
        try:
            if viewport_of(self._view) != viewport:
                return None
        except Exception:
            return None
        kx, ky = dh.screen(self._view, viewport, self._geom[0])
        return (kx, ky) if math.hypot(kx - x, ky - y) <= dh.HANDLE_PX + 4 else None

    def press(self, view, viewport, x, y):
        if not self._own(viewport):
            return FaceArrow.press(self, view, viewport, x, y)  # another view: the DOF gizmo's
        if self._hit(viewport, x, y) is None:
            return False
        self._drag = [x, y, self._built, self._built, False]  # press, start angle, now, moved past DRAG_PX
        self._set_lit(True)
        self._set_cursor(viewport, closed=True)
        return True

    def _nearest(self, viewport, x, y, around):
        """The angle near `around` (±90°, so the knob never jumps across) whose point is nearest the pointer."""
        import math
        from incad.ui import dof_handles as dh
        best, best_d = around, None
        for k in range(-180, 181):
            a = around + k * 0.5
            sx, sy = dh.screen(self._view, viewport, self._at(a))
            d = math.hypot(sx - x, sy - y)
            if best_d is None or d < best_d:
                best, best_d = a, d
        return best

    def move(self, x, y):
        import math
        from incad.core import gestures
        from incad.ui.move_face_arrow import viewport_of
        if self._other is not None:
            self._other.move(x, y)
            return
        drag = self._drag
        if drag is None or self._frame is None:
            return
        if not drag[4]:
            if math.hypot(x - drag[0], y - drag[1]) <= gestures.DRAG_PX:
                return
            drag[4] = True
        try:
            raw = self._nearest(viewport_of(self._view), x, y, drag[5] if len(drag) > 5 else drag[3])
        except Exception:
            return
        if len(drag) > 5:
            drag[5] = raw
        else:
            drag.append(raw)  # the unsnapped angle: the next search starts there
        angle = min(360.0, max(ANGLE_FINE, snapped_angle(raw)))
        if angle == drag[3] and self._label:
            return
        drag[3] = angle
        self._label = "%g °" % angle
        self.refresh()  # the arc and knob at the new angle at once, ahead of the preview
        dialog = self.session.dialog
        if dialog is None:
            return
        dialog.set_values({self.FIELD: self._label})
        try:
            self.session._changed(dialog.values(), throttle=True)
        except Exception:
            log_drag()


def log_drag():
    from incad.core import log
    log.logger().exception("Revolve drag")


def revolve_overlay(shell, session):
    return RevolveArc(shell, session)
