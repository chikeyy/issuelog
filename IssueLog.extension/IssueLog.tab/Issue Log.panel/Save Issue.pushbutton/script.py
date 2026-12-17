# -*- coding: utf-8 -*-
"""Record this issue (sheets, views, elements, schedules). Press it each time you issue drawings."""
__title__ = "Save\nIssue"
__doc__ = "Record this issue (sheets, views, elements, schedules). Press it each time you issue drawings."

import datetime

from pyrevit import forms, revit, script

import issuelog_app as app
import issuelog_ui as ui

doc = revit.doc


def main():
    app.check_doc(doc)
    default = "Issue " + datetime.date.today().strftime("%Y-%m-%d")
    label = forms.ask_for_string(default=default, prompt="Name this issue (e.g. Bulletin 03, IFC Rev B):",
                                 title="IssueLog - Save issue")
    if not label:
        return
    with forms.ProgressBar(title="IssueLog: reading the model...", indeterminate=True):
        path, snap = app.save_issue(doc, label)
    script.get_output().print_md(u"**Saved issue '%s'**: %d elements, %d sheets.  \n`%s`" % (
        snap["label"], len(snap["elements"]), len(snap["sheets"]), path))


ui.run_safely(main, "Save Issue", doc)
