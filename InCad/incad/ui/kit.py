"""ProstoCAD 0.18: every window in the new style (the user, 2026-12-11). The hand-made windows of
prostocad.feature_window (Panel over the view, Dialog in the middle of the screen, the messages) in the colours of
the theme that is on, as Settings has them; and the system's message boxes replaced by the new one, same answers."""
from PySide6 import QtWidgets


def fw():
    from prostocad import feature_window
    return feature_window


def palette(theme=None):
    """The new program's palette for the theme now on (light or one of the dark ones)."""
    from prostocad import theme as nt
    if theme is None:
        from incad.ui import theme as themes
        theme = themes.current()
    return nt.LIGHT if theme == "light" else nt.DARK


def _hook():
    """Every window of the new program's kit (the feature windows, the sketch's) in the theme that is on."""
    from prostocad import theme as nt
    nt.HOST = palette


_hook()


def _parent(parent):
    if parent is not None:
        return parent
    w = QtWidgets.QApplication.activeModalWidget() or QtWidgets.QApplication.activeWindow()
    if w is None:
        try:
            import FreeCADGui as Gui
            w = Gui.getMainWindow()
        except Exception:
            w = None
    return w


def Panel(title, parent=None, width=None, head=True, close=None, theme=None):
    return fw().Panel(title, parent, width, palette(theme), head, close)


def Dialog(title, parent=None, width=None, theme=None):
    return fw().Dialog(title, _parent(parent), width, palette(theme))


def ask(parent, title, text, info="", buttons=(("OK", "ok"), ("Cancel", "cancel")), default=None, escape="cancel"):
    return fw().ask(_parent(parent), title, text, info, buttons, default, escape, palette())


def tell(parent, title, text, info=""):
    fw().tell(_parent(parent), title, text, info, palette())


def yes_no(parent, title, text, info="", yes="Yes", no="No", default_yes=True):
    return fw().yes_no(_parent(parent), title, text, info, yes, no, palette(), default_yes)


def get_text(parent, title, label, text=""):
    return fw().get_text(_parent(parent), title, label, text, palette())


def get_item(parent, title, label, items, current=0):
    return fw().get_item(_parent(parent), title, label, items, current, palette())
