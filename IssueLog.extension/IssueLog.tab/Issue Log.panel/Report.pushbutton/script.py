# -*- coding: utf-8 -*-
"""Report a bug or ask for a feature. Your Revit and IssueLog versions (and the last error, if any) are added."""
__title__ = "Report /\nRequest"
__doc__ = "Report a bug or ask for a feature. Your setup and the last error log are added for you."

from pyrevit import forms, revit

import issuelog_app as app
import issuelog_ui as ui

doc = revit.doc


def main():
    kind = forms.CommandSwitchWindow.show(["Report a bug", "Request a feature"], message="What would you like to send?")
    if not kind:
        return
    text = forms.ask_for_string(
        prompt=("What happened, and what did you expect?" if kind.startswith("Report")
                else "What should IssueLog do for you?"),
        title="IssueLog - " + kind)
    if text is None:
        return
    err = app.last_error() if kind.startswith("Report") else None
    if err and not forms.alert(u"Add the last error log (%s)?" % err.split("\\")[-1], yes=True, no=True,
                               title="IssueLog"):
        err = None
    ui.open_report("bug" if kind.startswith("Report") else "feature", text, err, doc)


ui.run_safely(main, "Report / Request", doc)
