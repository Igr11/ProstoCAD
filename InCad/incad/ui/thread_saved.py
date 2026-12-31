"""Thread ▸ Saved thread (the user, 2026-12-30): threads kept by name, chosen again in any part; not looked up from
nothing. The list is the program's own setting (prefs.saved_threads). A thread keeps its form, never its faces, length
or size; one saved as Grow onto goes into a hole as Cut into, for teeth against teeth do not screw together. Save for
the next part works the same way.
One SavedThreads per open Thread window; the session (incad.ui.feature_session) tells it of changes and previews."""
from incad.core import log, prefs
from incad.features import thread
from incad.qt import QtCore

NAME_MOST = 60
HOLE_NOTE = "Cut into, for the hole: the thread was saved as Grow onto"


def same(a, b):
    """Two forms alike: numbers to a millionth."""
    if set(a) != set(b):
        return False
    return all(abs(a[k] - b[k]) < 1e-6 if isinstance(a[k], (int, float)) and isinstance(b[k], (int, float)) else a[k] == b[k]
               for k in a)


class SavedThreads:
    def __init__(self, session, start_build=None):
        """start_build: Save for the next part's (or Apply +'s) Thread choice; None for a thread edited."""
        self.session, self.dialog = session, session.dialog
        self.saved_build = start_build
        self.build_was = self.dialog.values.get("build")
        self.was = str(self.dialog.values.get("saved") or "")
        self.auto = False  # Cut into was put for a hole, not by the user
        self.own = False   # the user clicked Cut into / Grow onto: it stays

    # ----- the window's form -----
    def form(self):
        """The window's form as it is kept, sizes as numbers (mm, degrees): Cut into put for a hole stays the Grow onto
        it came from."""
        kinds = {f.key: f.kind for f in thread.FIELDS}
        out = {}
        for key in thread.SAVED_FORM:
            v = self.dialog.values.get(key)
            out[key] = float(v or 0.0) if kinds[key].startswith("value") else v
        if self.auto:
            out["build"] = "grow"
        return out

    def keep(self, values):
        """The values Save for the next part keeps: Grow onto, when the program made it Cut into."""
        return dict(values, build="grow") if self.auto else values

    def carry(self, values):
        """What Apply + takes to the next window: Grow onto again, the next face decides."""
        return dict(self.keep(values), _start_build=None if self.own else self.saved_build)

    # ----- what the session tells -----
    def edited(self):
        """A value of the window changed: a saved thread chosen is put in; a changed one is no longer it. True: it was
        Save as, Rename or Delete, nothing of the thread changed."""
        d = self.dialog
        stepping = d._stepping
        now = str(d.values.get("saved") or "")
        if now.startswith("do:"):
            if d._history and str(d._history[-1].get("saved") or "").startswith("do:"):
                d._history.pop()  # no change of the window's: Undo and Redo never open the question again
            self._show(self.was)
            QtCore.QTimer.singleShot(0, lambda: self._do(now))  # the list closes first
            return True
        items = dict(prefs.saved_threads())
        got = items.get(now[2:]) if now else None
        if stepping:  # Undo / Redo: the values came whole
            if now and got is None:
                self._show("")
            self.was = str(d.values.get("saved") or "")
            if got:
                self.saved_build = got.get("build")
            build = self.build_was = d.values.get("build")
            hole = self.saved_build == "grow" and bool(self._inside())
            self.auto, self.own = hole and build == "cut", hole and build == "grow"
            return False
        if now != self.was:
            self.was = now
            if got:
                self._put(got)
            elif now:
                self._show("")
        else:
            if d.values.get("build") != self.build_was:  # by hand: it stays as clicked
                self.build_was, self.own, self.auto = d.values.get("build"), True, False
            if now and not (got and same(self.form(), dict(self.form(), **got))):
                self._show("")
        self._hole()
        if d._history:
            d._history[-1] = d.values()  # one step of Undo: the choice with all it brought
        return False

    def previewed(self):
        """After a preview that worked: why the window says Cut into."""
        if self.auto and not self.dialog.error_text():
            self.dialog.note(HOLE_NOTE)

    # ----- its work -----
    def _show(self, value):
        """The list shows this one (nothing told)."""
        d = self.dialog
        d.values["saved"] = value
        d.set_options("saved", thread.options("saved", {"saved": value}))
        self.was = str(d.values.get("saved") or "")

    def _put(self, got):
        """A saved thread's form into the window, as one change; its own print clearance stays."""
        d = self.dialog
        kinds = {f.key: f.kind for f in thread.FIELDS}
        texts = {}
        for key, v in got.items():
            unit = {"value_length": " mm", "value_angle": " °"}.get(kinds[key])
            texts[key] = "%.10g%s" % (v, unit) if unit else v
        d.set_values(texts)
        self.session._seen = d.values()  # (thread.follow: a new standard brings no clearance of its own over it)
        self.saved_build, self.build_was = got.get("build"), d.values.get("build")
        self.auto = self.own = False

    def _hole(self):
        """Saved as Grow onto, the face picked a hole's: Cut into; on a shaft Grow onto again. Clicked by hand, it
        stays as clicked."""
        if self.saved_build != "grow" or self.own:
            return
        inside = self._inside()
        if inside is None:
            return
        want = "cut" if inside else "grow"
        self.auto = inside
        if self.dialog.values.get("build") != want:
            self.dialog.show_choice("build", want)
            self.build_was = want

    def _inside(self):
        """The first face picked is a hole's; False for a shaft's or none; None: it cannot be told (a lost face)."""
        values = self.dialog.values()
        if not (values.get("face") or "").strip():
            return False
        try:
            return thread.is_hole(self.session.doc, values)
        except Exception:
            return None

    # ----- Save as, Rename, Delete -----
    def _alive(self):
        return not self.session._closed and self.session.dialog is self.dialog

    def _name(self, title, text, but=None):
        """A name typed for a thread, one already there asked about; None: given up."""
        from incad.ui import kit
        name, ok = kit.get_text(self.session._parent, title, "Name:", text)
        name = " ".join(str(name).split())[:NAME_MOST]
        if not ok or not name:
            return None
        there = next((n for n, _v in prefs.saved_threads() if n.lower() == name.lower() and n != but), None)
        if there is not None and not kit.yes_no(self.session._parent, title,
                                                "%s is already in the list. Replace it?" % there,
                                                yes="Replace", no="Cancel", default_yes=False):
            return None
        return name

    def _do(self, what):
        from incad.ui import kit
        if not self._alive():
            return
        name = self.was[2:]
        items = dict(prefs.saved_threads())
        if what == thread.SAVE_AS:
            new = self._name("Save thread", name)
            if new is None or not self._alive():
                return
            items = {n: v for n, v in items.items() if n.lower() != new.lower()}
            items[new] = self.form()
            self.saved_build = items[new].get("build")  # it is this one now: a hole takes it as when chosen
            said = "Thread saved: %s" % new
        elif name not in items:
            return
        elif what == thread.RENAME:
            new = self._name("Rename thread", name, but=name)
            if new is None or new == name or not self._alive():
                return
            kept = items.pop(name)
            items = {n: v for n, v in items.items() if n.lower() != new.lower()}
            items[new] = kept
            said = "Thread renamed: %s" % new
        else:
            if not kit.yes_no(self.session._parent, "Delete thread", "Delete %s from the list?" % name,
                              "Threads already made stay as they are.", yes="Delete", no="Cancel",
                              default_yes=False) or not self._alive():
                return
            items.pop(name)
            new, said = "", "Thread deleted from the list: %s" % name
        prefs.set_saved_threads(items)
        self._show("t:" + new if new else "")
        log.report("info", said)
