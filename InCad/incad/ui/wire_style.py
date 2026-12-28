"""Wireframe on and off (drawn by wire_view), remembered for each file while it is open. Up to 0.18.16 Wireframe gave
the objects thick lines and kept their own ones on their views (a hidden property); a file saved in it still has that
property, so the normal lines are put back when it is opened."""
import json

import FreeCAD as App

KEEP = "InCadNormalLines"  # on a view provider: [color, width] before Wireframe

_active = {}  # document name shown in Wireframe -> [its views' WireView]


def _views(doc):
    for o in doc.Objects:
        vo = getattr(o, "ViewObject", None)
        if vo is not None and "LineColor" in vo.PropertiesList and "LineWidth" in vo.PropertiesList:
            yield o, vo


def _put_back(doc):
    views = [(o, vo) for o, vo in _views(doc) if KEEP in vo.PropertiesList]
    views.sort(key=lambda ov: ov[0].TypeId != "PartDesign::Body")  # Bodies first: they pass theirs on to features
    for o, vo in views:
        try:
            color, width = json.loads(getattr(vo, KEEP))
            vo.LineColor, vo.LineWidth = tuple(color), width
        except (ValueError, TypeError):
            pass
    for o, vo in views:
        vo.removeProperty(KEEP)


def _views3d(doc):
    import FreeCADGui as Gui
    gdoc = Gui.getDocument(doc.Name)
    return list(gdoc.mdiViewsOfType("Gui::View3DInventor")) if gdoc is not None else []


def _draw(doc, theme):
    """Every 3D view of the file has its Wireframe, as things are now."""
    from incad.ui import wire_view
    mine = _active[doc.Name]
    views = {wire_view._key(v.getSceneGraph()): v for v in _views3d(doc)}
    for w in [w for w in mine if w.key not in views]:  # a view that was closed
        mine.remove(w)
        w.close()
    for key, v in views.items():
        if not any(w.key == key for w in mine):
            mine.append(wire_view.WireView(v, theme))
    for w in mine:
        w.set_theme(theme)
        w.set_awake(True)
        w.sync()


def set_wireframe(doc, on, theme):
    """Called when the draw style changes in the view of `doc`."""
    if doc is None:
        return
    if on:
        _active.setdefault(doc.Name, [])
        _draw(doc, theme)
    else:
        for w in _active.pop(doc.Name, ()):
            w.close()


def refresh(doc, theme):
    """After every change: new Solids and the theme's colours in a file shown in Wireframe; the other files' pictures
    let be (an assembly shows the parts of files of their own). A file saved in the old Wireframe gets its lines back."""
    for name in [n for n in _active if n not in App.listDocuments()]:  # closed documents
        for w in _active.pop(name):
            w.close()
    for name, mine in _active.items():
        if doc is None or name != doc.Name:
            for w in mine:
                w.set_awake(False)
    if doc is None:
        return
    if doc.Name in _active:
        _draw(doc, theme)
    if any(KEEP in vo.PropertiesList for _, vo in _views(doc)):
        _put_back(doc)
