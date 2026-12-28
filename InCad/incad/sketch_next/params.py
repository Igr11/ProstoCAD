"""The open sketch's dimensions in the Parameters panel and window. The sketch is written into the part on Finish only,
so until then the part knows nothing of them: read from, and changed in, the drawing itself (each change is one step of
the sketch's own Undo). Mixed into the Session."""
from incad.core import log


class Params:
    _told = None  # what the panel was last told (told again only when it differs: a cell being typed in stays)

    def _own_dims(self):
        self.layer._dim_prune()
        return {t["name"]: t for t in self.layer.dims() if t.get("name")}

    def dimension_names(self):
        return set(self._own_dims())

    def _angle(self, t):
        return self.layer._dim_kind(t) in ("dim_ang", "dim_angx")

    def _was_names(self):
        """The sketch's dimensions as the part still has them (one deleted in the drawing is among them)."""
        from incad.core import sketch
        return {n for n, sk, _ in sketch.dimensions(self.sk.Document) if sk is self.sk}

    def dimension_rows(self):
        """[(name, formula or '', value text)], as model.model_parameters gives a finished sketch's."""
        import FreeCAD as App
        from incad.core import document
        out = []
        for name, t in self._own_dims().items():
            unit = App.Units.Angle if self._angle(t) else App.Units.Length
            value = App.Units.Quantity(self.layer._dim_public(t), unit)
            out.append((name, self.layer._dim_public_expr(t) or "", document._format(value)))
        return out

    def model_rows(self, rows):
        """The part's model parameters with this sketch's own as drawn now."""
        was, own = self._was_names(), self.dimension_rows()
        mine = {r[0] for r in own}
        return own + [r for r in rows if r[0] not in was and r[0] not in mine]

    def _others(self, users):
        """What uses a dimension besides the sketch itself."""
        return [u for u in users if u != self.sk.Label and not u.startswith(self.sk.Label + " (")]

    def table_rows(self, rows):
        """The Parameters window's rows, the same way."""
        was = self._was_names()
        used = {r[1]: r[4] for r in rows if r[0] == "dimension" and r[1] in was}
        own = [("dimension", name, formula or value, value,
                [self.sk.Label] + self.layer._dim_uses(name) + self._others(used.get(name, [])))
               for name, formula, value in self.dimension_rows()]
        mine = {r[1] for r in own}
        rest = [r for r in rows if not (r[0] == "dimension" and r[1] in was) and r[1] not in mine]
        return own + [(*r[:4], list(r[4]) + [self.sk.Label]) if self.uses(r[1]) and self.sk.Label not in r[4] else r
                      for r in rest]

    def uses(self, name):
        """Does a formula drawn here use this value of the part?"""
        return bool(self.layer._dim_uses(name))

    def outside_renamed(self, old, new):
        """A value of the part used here has a new name."""
        from prostocad.sketch import NAME
        for q in (*self.layer.dims(), *self.layer.params):
            if q.get("expr"):
                q["expr"] = NAME.sub(lambda m: new if m.group(0) == old else m.group(0), q["expr"])

    def set_dimension(self, name, text):
        """What is wrong, or None."""
        import FreeCAD as App
        from incad.core import model
        t = self._own_dims()[name]
        text = (text or "").strip()
        if not text:
            return "%s needs a value" % name
        angle = self._angle(t)
        try:  # a plain value, its unit the file's when none is typed: the drawing takes mm and degrees
            q = App.Units.Quantity(model._with_unit(self.sk.Document, text, "angle" if angle else "length"))
        except Exception:
            q = None  # a formula
        if q is not None:
            if q.Unit != (App.Units.Angle if angle else App.Units.Length):
                return "%s needs %s" % (name, "an angle" if angle else "a length")
            text = "%.9f" % q.Value
        return self.layer.param_set(name, text)

    def rename_dimension(self, old, new):
        from incad.core import model
        if new in model.used_names(self.sk.Document) and new not in self._was_names():
            return new + " is taken"
        return self.layer.param_rename(old, new)

    def remove_dimension(self, name):
        from incad.core import param_table
        lay = self.layer
        used = list(lay._dim_uses(name))
        for row in param_table.rows(self.sk.Document):  # what the part has standing on it
            if row[0] == "dimension" and row[1] == name:
                used += self._others(row[4])
        if used:
            return "%s is used by %s" % (name, ", ".join(used))
        t = self._own_dims()[name]
        st = lay._state()
        lay.ties = [x for x in lay.ties if x is not t]
        lay.sel_dims = set()
        lay.over = None
        lay._param_done(st)
        return None

    def names_changed(self):
        """A value of the part outside this sketch changed: the formulas here follow it."""
        from incad.sketch_next import texts
        lay = self.layer
        try:
            lay.foreign = texts.names(self.sk)
            lay._dim_follow()
            lay.changed.emit()
            lay.update()
        except Exception:
            log.logger().exception("new sketch: the part's named values")

    def _tell_shell(self):
        """Its free count and its dimensions to the status bar and the Parameters."""
        try:
            now = (self.free, self.dimension_rows())
            if now == self._told:
                return
            self._told = now
            from incad.ui import shell
            sh = shell.instance()
            if sh is not None:
                sh.sketch_values_changed()
        except Exception:
            log.logger().exception("new sketch: Parameters")
