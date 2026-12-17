# -*- coding: utf-8 -*-
"""Export A104 from the tested model (clouds placed by IssueLog) with revision clouds shown in red.
    pyrevit run tests/showcase_export.py --revit=2024
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "IssueLog.extension", "lib"))
from pyrevit import HOST_APP  # noqa: E402
from Autodesk.Revit.DB import (BuiltInCategory, Color, ModelPathUtils, OpenOptions, Transaction)  # noqa: E402
import issuelog_revit as rv  # noqa: E402

OUT = r"C:\tmp\issuelog_post"
if not os.path.isdir(OUT):
    os.makedirs(OUT)
log = open(os.path.join(OUT, "export_log.txt"), "w")
try:
    doc = HOST_APP.app.OpenDocumentFile(ModelPathUtils.ConvertUserVisiblePathToModelPath(
        r"C:\tmp\issuelog_e2e\out2\model_after.rvt"), OpenOptions())
    t = Transaction(doc, "red clouds")
    t.Start()
    cat = doc.Settings.Categories.get_Item(BuiltInCategory.OST_RevisionClouds)
    cat.LineColor = Color(209, 52, 47)
    t.Commit()
    done = rv.export_sheets_pdf(doc, ["A104", "A105"], os.path.join(OUT, "after_red"))
    log.write("exported %s\n" % done)
    doc.Close(False)
except Exception as ex:
    import traceback
    log.write(traceback.format_exc())
log.close()
