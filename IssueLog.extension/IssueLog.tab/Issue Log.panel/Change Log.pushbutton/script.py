# -*- coding: utf-8 -*-
"""Compare the model with a saved issue: write the change log and (optionally) place revision clouds."""
__title__ = "Change\nLog"
__doc__ = ("Compare the model with a saved issue. Writes the change log sheet by sheet "
           "(HTML, CSV, Markdown) and can place revision clouds around every change.")

import os

from pyrevit import forms, revit, script

import issuelog_app as app
import issuelog_core as core
import issuelog_store as store
import issuelog_ui as ui

doc = revit.doc


def main():
    app.check_doc(doc)
    snaps = store.list_snapshots(doc, app.config().get("snapshot_folder"))
    if not snaps:
        raise app.UserError(u"No saved issue yet for this model.\n\nPress 'Save Issue' when you issue drawings. "
                            u"Next time, press 'Change Log' before you issue again.")
    names = [os.path.basename(p) for p in snaps]
    pick = forms.SelectFromList.show(names, title="Compare the model with which issue?", button_name="Compare")
    if not pick:
        return
    with forms.ProgressBar(title="IssueLog: comparing...", indeterminate=True):
        try:
            res = app.compare(doc, snaps[names.index(pick)])
        except app.UserError as ex:
            if u"different model" not in (u"%s" % ex):
                raise
            if not forms.alert(u"%s\n\nCompare anyway?" % ex, title="IssueLog", yes=True, no=True):
                return
            res = app.compare(doc, snaps[names.index(pick)], force_other_model=True)

    sm = res["summary"]
    out = script.get_output()
    out.print_md(u"## %s" % res["title"])
    out.print_md(u"**%d changes** (%d on sheets): %d added, %d removed, %d modified. %d follow-on value changes."
                 % (sm["primary"], sm["on_sheets"], sm["added"], sm["removed"], sm["modified"], sm["secondary"]))
    for num, name, lst in core.by_sheet(res["changes"], res["old"], res["new"]):
        out.print_md(u"### %s  %s" % (num, name))
        for c in lst:
            out.print_md(u"- [%d] %s" % (c["n"], c["sentence"]))
    out.print_md(u"Files: `%s` (+ .csv, .md)" % res["files"]["html"])
    os.startfile(res["files"]["html"])

    if not sm["primary"]:
        forms.alert(u"No changes since %s." % res["since"], title="IssueLog")
        return
    if forms.alert(u"Place revision clouds around the %d changes?\n\nThey go on one revision, '%s'. "
                   u"If you run this again before issuing, that revision's clouds are replaced, not doubled."
                   % (sm["primary"], app.REV_PREFIX + u"changes since " + res["since"]),
                   yes=True, no=True, title="IssueLog"):
        r = app.place_clouds(doc, res)
        out.print_md(u"**%d clouds placed** in %d views%s." % (
            r["clouds"], len(r["per_view"]),
            (u" (replaced %d from the last run)" % r["replaced"]) if r.get("replaced") else u""))


ui.run_safely(main, "Change Log", doc)
