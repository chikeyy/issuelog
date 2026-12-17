# -*- coding: utf-8 -*-
"""End-to-end test inside Revit, run headless with:
    pyrevit run tests/revit_e2e.py "C:/tmp/issuelog_e2e/model.rvt" --revit=2024
Writes everything to C:/tmp/issuelog_e2e/out.
"""
import io
import json
import os
import sys
import time
import traceback

try:
    LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "IssueLog.extension", "lib")
except NameError:  # some pyRevit runners do not set __file__
    LIB = os.environ.get("ISSUELOG_LIB", "")
OUT = os.environ.get("ISSUELOG_OUT", r"C:\tmp\issuelog_e2e\out2")
# LIGHT: skip the before/after PDF sets (the PDF route was scored on run 1); export only a few clouded sheets.
LIGHT = True
LIGHT_SHEETS = ["A101", "A104", "A105", "C101", "G000", "A201"]
sys.path.insert(0, LIB)
if not os.path.isdir(OUT):
    os.makedirs(OUT)
LOG = io.open(os.path.join(OUT, "e2e_log.txt"), "w", encoding="utf-8")


def log(*a):
    s = u" ".join(u"%s" % x for x in a)
    LOG.write(s + u"\n")
    LOG.flush()


try:
    from pyrevit import HOST_APP
    from Autodesk.Revit.DB import (BasicFileInfo, DetachFromCentralOption, ElementId, ElementTransformUtils,
                                   FilteredElementCollector, BuiltInCategory, FamilyInstance, ModelPathUtils,
                                   OpenOptions, SaveAsOptions, TextNote, Transaction, ViewSheet, ViewType,
                                   Wall, WallType, WallKind, XYZ, BuiltInParameter)
    from System.Collections.Generic import List
    import issuelog_core as core
    import issuelog_revit as rv

    FT = 304.8
    try:
        model = __models__[0]  # noqa: F821
    except Exception:
        model = r"C:\tmp\issuelog_e2e\model.rvt"
    t0 = time.time()
    info = BasicFileInfo.Extract(model)
    mp = ModelPathUtils.ConvertUserVisiblePathToModelPath(model)
    opts = OpenOptions()
    if info.IsWorkshared:
        opts.DetachFromCentralOption = DetachFromCentralOption.DetachAndDiscardWorksets
    doc = HOST_APP.app.OpenDocumentFile(mp, opts)
    log("opened", doc.Title, "workshared:", info.IsWorkshared, "%.0fs" % (time.time() - t0))

    t = time.time()
    snapA = rv.take_snapshot(doc, label="Issue A")
    core.save_json(snapA, os.path.join(OUT, "snapA.json"))
    log("snapshot A: %d elements, %d types, %d views, %d sheets, %.0fs" % (
        len(snapA["elements"]), len(snapA["types"]), len(snapA["views"]), len(snapA["sheets"]), time.time() - t))

    # ---- pick targets that show on plan views placed on sheets
    vis = core._visibility(snapA)
    vsheets = core._view_sheets(snapA)
    plan_views = [vu for vu, v in snapA["views"].items()
                  if v["kind"] == "FloorPlan" and vu in vsheets and len(v["els"]) > 50]
    plan_views.sort(key=lambda vu: -len(snapA["views"][vu]["els"]))
    log("plan views on sheets:", len(plan_views))

    def on_plan(cat, n=1, extra=None):
        got = []
        for vu in plan_views:
            for uid in snapA["views"][vu]["els"]:
                el = snapA["elements"].get(uid)
                if el and el["cat"] == cat and uid not in got and (extra is None or extra(uid, el)):
                    got.append(uid)
                    if len(got) >= n:
                        return got
        return got

    doors = on_plan("Doors", 2, lambda u, e: isinstance(doc.GetElement(u), FamilyInstance)
                    and doc.GetElement(u).Host is not None and isinstance(doc.GetElement(u).Host, Wall))
    walls = on_plan("Walls", 1, lambda u, e: isinstance(doc.GetElement(u), Wall)
                    and doc.GetElement(u).WallType.Kind == WallKind.Basic)
    wins = on_plan("Windows", 1)
    rooms = on_plan("Rooms", 1)
    furn = on_plan("Furniture", 1) or on_plan("Plumbing Fixtures", 1) or on_plan("Casework", 1)
    texts = []
    for vu in plan_views + list(vsheets.keys()):
        for uid in snapA["views"].get(vu, {}).get("els", []):
            el = snapA["elements"].get(uid)
            if el and el["cat"] == "Text Notes" and ("x:Text" in el["p"] or "Text" in el["p"]):
                texts = [uid]
                break
        if texts:
            break
    log("targets doors=%s walls=%s wins=%s rooms=%s furn=%s texts=%s" % (doors, walls, wins, rooms, furn, texts))

    truth = []
    edits = []
    tr = Transaction(doc, "IssueLog test edits")
    tr.Start()
    # E1 move door 600 mm along its wall
    d = doc.GetElement(doors[0])
    c = d.Host.Location.Curve
    dirv = (c.GetEndPoint(1) - c.GetEndPoint(0)).Normalize()
    ElementTransformUtils.MoveElement(doc, d.Id, dirv * (600 / FT))
    truth.append(doors[0]); edits.append("E1 move door 600 mm along wall")
    # E2 change door Mark
    d2 = doc.GetElement(doors[1])
    mk = d2.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)
    mk.Set((mk.AsString() or "") + "-R1")
    truth.append(doors[1]); edits.append("E2 door mark changed")
    # E3 wall type change
    w = doc.GetElement(walls[0])
    other = [wt for wt in FilteredElementCollector(doc).OfClass(WallType)
             if wt.Kind == WallKind.Basic and wt.Id != w.WallType.Id]
    w.WallType = other[0]
    truth.append(walls[0]); edits.append("E3 wall type -> %s" % rv._name(other[0]))
    # E4 delete window
    if wins:
        doc.Delete(doc.GetElement(wins[0]).Id)
        truth.append(wins[0]); edits.append("E4 window deleted")
    # E5 room name
    if rooms:
        r = doc.GetElement(rooms[0])
        r.get_Parameter(BuiltInParameter.ROOM_NAME).Set("CHANGED ROOM")
        truth.append(rooms[0]); edits.append("E5 room renamed")
    # E6 text note
    if texts:
        tn = doc.GetElement(texts[0])
        tn.Text = tn.Text + " (REVISED)"
        truth.append(texts[0]); edits.append("E6 text note edited")
    # E7 copy a wall 3000 mm (new element)
    w2 = doc.GetElement(walls[0])
    wc = w2.Location.Curve
    perp = XYZ(-(wc.GetEndPoint(1) - wc.GetEndPoint(0)).Normalize().Y,
               (wc.GetEndPoint(1) - wc.GetEndPoint(0)).Normalize().X, 0)
    new_ids = ElementTransformUtils.CopyElement(doc, w2.Id, perp * (3000 / FT))
    new_wall_uids = [doc.GetElement(i).UniqueId for i in new_ids]
    edits.append("E7 wall copied (new): %d element(s)" % len(new_wall_uids))
    # E8 comments on furniture
    if furn:
        f = doc.GetElement(furn[0])
        f.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS).Set("relocated by client")
        truth.append(furn[0]); edits.append("E8 furniture comment")
    # E9 sheet rename
    sh_uid = vsheets[plan_views[0]][0]
    sh = doc.GetElement(sh_uid)
    sh.Name = sh.Name + " (REV)"
    truth.append(sh_uid); edits.append("E9 sheet renamed %s" % sh.SheetNumber)
    tr.Commit()
    log("edits:", edits)

    # sheets touched by the edits (from A visibility) + 3 controls
    touched = set()
    for u in truth:
        for v in vis.get(u, []):
            for s in vsheets.get(v, []):
                touched.add(snapA["sheets"][s]["num"])
    touched.add(snapA["sheets"][sh_uid]["num"])
    controls = [s["num"] for s in snapA["sheets"].values() if s["num"] not in touched][:3]
    log("touched sheets:", sorted(touched), "controls:", controls)

    snapB = rv.take_snapshot(doc, label="Issue B")
    core.save_json(snapB, os.path.join(OUT, "snapB.json"))

    t = time.time()
    changes = core.diff_snapshots(snapA, snapB)
    truth_all = truth + new_wall_uids
    ev = core.evaluate(changes, truth_all)
    log("diff %.1fs" % (time.time() - t), json.dumps(ev))
    extra = [c for c in changes if c["level"] == "primary" and c["uid"] not in set(truth_all)]
    for c in extra[:40]:
        log("  EXTRA:", c["sentence"])
    for c in changes:
        if c["uid"] in set(truth_all):
            log("  HIT:", c["sentence"], "| sheets:", [snapB["sheets"].get(s, snapA["sheets"].get(s, {})).get("num") for s in c["sheets"]])
    core.write_markdown(changes, snapA, snapB, os.path.join(OUT, "change_log.md"), "Change log - Issue A to Issue B")
    core.write_html(changes, snapA, snapB, os.path.join(OUT, "change_log.html"), "Change log - Issue A to Issue B")
    core.write_csv(changes, snapA, snapB, os.path.join(OUT, "change_log.csv"))

    # experiment: clouds per element vs merged (run 1 settled it: merged, 207 -> 76 clouds, same coverage)
    res = {}
    for merge in ((True,) if LIGHT else (False, True)):
        tr = Transaction(doc, "IssueLog clouds")
        tr.Start()
        r = rv.place_clouds(doc, changes, "IssueLog test merge=%s" % merge, merge=merge)
        per_sheet = rv.clouds_per_sheet(doc, r["revision_id"])
        if merge:
            tr.Commit()
        else:
            tr.RollBack()
        res["merge" if merge else "per_element"] = {"clouds": r["clouds"], "per_sheet": per_sheet,
                                                     "skipped": r["skipped_views"][:10]}
        log("clouds merge=%s:" % merge, r["clouds"], json.dumps(per_sheet), "skipped:", len(r["skipped_views"]))

    # PDFs after edits+clouds (C) and an untouched copy is exported by reopening? export B before clouds not possible now,
    # so export C (with clouds); A was exported below from the saved original by the PDF step.
    allsheets = LIGHT_SHEETS if LIGHT else sorted(touched) + controls
    pdfC = rv.export_sheets_pdf(doc, allsheets, os.path.join(OUT, "pdf_C_clouded"))
    log("pdf C:", pdfC)

    sa = SaveAsOptions()
    sa.OverwriteExistingFile = True
    doc.SaveAs(os.path.join(OUT, "model_after.rvt"), sa)
    doc.Close(False)

    if LIGHT:
        result = {"edits": edits, "truth": truth_all, "eval": ev, "clouds": res, "n_changes": len(changes),
                  "summary": core.summary(changes), "seconds": round(time.time() - t0),
                  "schedule_changes": [c["sentence"] for c in changes if c["cat"] == "Schedules"]}
        core.save_json(result, os.path.join(OUT, "result.json"))
        log("DONE", json.dumps(result["eval"]), "%ds" % result["seconds"])
        raise SystemExit
    # reopen the original for clean A pdfs, then apply nothing: A = before
    docA = HOST_APP.app.OpenDocumentFile(mp, opts)
    pdfA = rv.export_sheets_pdf(docA, allsheets, os.path.join(OUT, "pdf_A_before"))
    docA.Close(False)
    # B = after edits, no clouds: reopen the saved after-model, hide nothing; delete the test revision's clouds
    docB = HOST_APP.app.OpenDocumentFile(ModelPathUtils.ConvertUserVisiblePathToModelPath(
        os.path.join(OUT, "model_after.rvt")), OpenOptions())
    from Autodesk.Revit.DB import RevisionCloud
    trb = Transaction(docB, "drop clouds")
    trb.Start()
    ids = List[ElementId]([cl.Id for cl in FilteredElementCollector(docB).OfClass(RevisionCloud)
                           if "IssueLog" in (cl.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS).AsString() or "")])
    docB.Delete(ids)
    trb.Commit()
    pdfB = rv.export_sheets_pdf(docB, allsheets, os.path.join(OUT, "pdf_B_after"))
    docB.Close(False)
    log("pdf A:", pdfA, "pdf B:", pdfB)

    result = {"edits": edits, "truth": truth_all, "touched_sheets": sorted(touched), "control_sheets": controls,
              "eval": ev, "clouds": res, "n_changes": len(changes), "summary": core.summary(changes),
              "seconds": round(time.time() - t0)}
    core.save_json(result, os.path.join(OUT, "result.json"))
    log("DONE", json.dumps(result["eval"]), "%ds" % result["seconds"])
except SystemExit:
    pass
except Exception:
    log("FAILED\n" + traceback.format_exc())
finally:
    LOG.close()
