"""⚙ ▸ Report a Bug: what happened, the steps, a contact if the reporter wants an answer, the end of the log; Send
puts it on GitHub (incad.core.bugreport). The dialog says the report is public. No FreeCAD here: `send(what, steps,
contact, attach_log)` is the shell's, returning (ok, text, link)."""
from incad.qt import QtCore, QtWidgets
from incad.ui import kit


class BugReportDialog(kit.fw().Dialog):
    """ProstoCAD 0.18: in the new windows' style — the note that it is public grey, the fields in a card, what went
    wrong in red and what was done grey above Send and Cancel."""

    def __init__(self, product, send, theme="light", parent=None, direct=True):
        super().__init__("Report a Bug", parent, 520, kit.palette(theme))
        self._send = send
        self.sent_link = None
        lay = self.card("Report a Bug — %s" % product, stretch=1)
        lay.addWidget(self.words(
            "Your report goes to the public issue list of ProstoCAD on GitHub%s. Your name is taken out of the "
            "file paths; don't write anything private." % ("" if direct else " (GitHub opens in your browser to "
                                                            "send it)"), dim=True))
        lay.addWidget(self.name_label("What happened? What did you expect?"))
        self.what = self.text_box(placeholder="Split with a gap left the pieces touching…", height=90)
        lay.addWidget(self.what, 2)
        lay.addWidget(self.name_label("Steps to make it happen again (optional)"))
        self.steps = self.text_box(placeholder="1. New part, a box\n2. …", height=70)
        lay.addWidget(self.steps, 1)
        lay.addWidget(self.name_label("Contact for an answer (optional, shown publicly)"))
        self.contact = self.line_edit(placeholder="E-mail or GitHub name")
        lay.addWidget(self.contact)
        self.attach = self.check("Attach the end of the log (what the program did before)", True)
        lay.addWidget(self.attach)
        self.message = self.warn
        self.message.setTextInteractionFlags(QtCore.Qt.TextBrowserInteraction)
        self.send_button = self.button("Send" if direct else "Open on GitHub", self._on_send, main=True)
        self.cancel_button = self.button("Cancel", self.reject)
        self.resize(520, 520)

    def set_message(self, text, ok=False):
        self.note(text) if ok else self.say(text)

    def _on_send(self):
        if self.sent_link:
            self.accept()
            return
        what = self.what.toPlainText().strip()
        if not what:
            self.set_message("Say what happened first")
            self.what.setFocus()
            return
        self.send_button.setEnabled(False)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            ok, text, link = self._send(what, self.steps.toPlainText(), self.contact.text(), self.attach.isChecked())
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.send_button.setEnabled(True)
        if not ok:
            self.set_message(text)
            return
        self.sent_link = link
        self.set_message('%s: <a href="%s">%s</a>' % (text, link, link) if link else text, ok=True)
        for w in (self.what, self.steps, self.contact, self.attach):
            w.setEnabled(False)
        self.cancel_button.hide()
        self.send_button.setText("Close")
