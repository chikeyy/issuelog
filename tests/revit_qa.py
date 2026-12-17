# -*- coding: utf-8 -*-
"""IssueLog QA scenarios through the app layer (what the buttons call), headless:
    pyrevit run tests/revit_qa.py --revit=2023|2024
Model: C:/tmp/issuelog_qa/<year>/project.rvt (copy of rac_advanced_sample_project.rvt).
Writes C:/tmp/issuelog_qa/<year>/qa_result.json with PASS/FAIL per scenario.
"""
import io
import json
import os
import shutil
import sys
import time
import traceback

try:
    LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "IssueLog.extension", "lib")
except NameError:  # some pyRevit runners do not set __file__
    LIB = os.environ.get("ISSUELOG_LIB", "")
sys.path.insert(0, LIB)

from pyrevit import HOST_APP  # noqa: E402
from Autodesk.Revit.DB import (BuiltInParameter, ElementTransformUtils, FilteredElementCollector,  # noqa: E402
                               BuiltInCategory, FamilyInstance, ModelPathUtils, OpenOptions, Revision,
                               RevisionCloud, Transaction, TextNote, Wall, XYZ)

YEAR = HOST_APP.version
ROOT = os.path.join(r"C:\tmp\issuelog_qa", str(YEAR))
MODEL = os.path.join(ROOT, "project.rvt")
OTHER = os.path.join(ROOT, "other.rvt")
FAMILY = os.path.join(ROOT, "family.rfa")
RESULTS = []
LOG = io.open(os.path.join(ROOT, "qa_log.txt"), "w", encoding="utf-8")


def log(*a):
    LOG.write(u" ".join(u"%s" % x for x in a) + u"\n")
    LOG.flush()


def check(name, fn):
    t = time.time()
    try:
        detail = fn()
        RESULTS.append({"scenario": name, "result": "PASS", "detail": detail, "s": round(time.time() - t, 1)})
        log("PASS", name, detail)
    except Exception:
        tb = traceback.format_exc()
        RESULTS.append({"scenario": name, "result": "FAIL", "detail": tb[-1500:], "s": round(time.time() - t, 1)})
        log("FAIL", name, tb)


def opendoc(path):
    return HOST_APP.app.OpenDocumentFile(ModelPathUtils.ConvertUserVisiblePathToModelPath(path), OpenOptions())


try:
    import issuelog_app as app
    import issuelog_core as core
    import issuelog_store as store
    import issuelog_revit as rv
    log("IssueLog", app.VERSION, "Revit", YEAR)
    doc = opendoc(MODEL)
    issues_dir = os.path.join(ROOT, "project_IssueLog")
    if os.path.isdir(issues_dir):
        shutil.rmtree(issues_dir)
    S = {}

    def q1():
        assert store.list_snapshots(doc) == [], store.list_snapshots(doc)
        return "no issues listed on day one"
    check("Q1 day one: no saved issues", q1)

    def q2():
        fam = HOST_APP.app.OpenDocumentFile(FAMILY)
        try:
            app.save_issue(fam, "x")
        except app.UserError as ex:
            return u"refused: %s" % ex
        finally:
            fam.Close(False)
        raise AssertionError("family document was accepted")
    check("Q2 family file refused politely", q2)

    def q3():
        t = time.time()
        p1, s1 = app.save_issue(doc, "IFC Rev A")
        S["p1"] = p1
        # same label in the same second: the path must not collide with the file just written
        p2 = store.new_snapshot_path(doc, "IFC Rev A")
        with open(p2, "w") as f:
            f.write("{}")
        p3 = store.new_snapshot_path(doc, "IFC Rev A")
        os.remove(p2)
        assert p1 != p2 != p3 and os.path.isfile(p1), (p1, p2, p3)
        assert os.path.dirname(p1) == issues_dir, p1
        return "%s; same-second paths %s / %s; %d elements, %d sheets, %.0fs" % (
            os.path.basename(p1), os.path.basename(p2), os.path.basename(p3), len(s1["elements"]),
            len(s1["sheets"]), time.time() - t)
    check("Q3 save twice in the same second -> two files", q3)

    def q4():
        res = app.compare(doc, S["p1"])
        revs_before = FilteredElementCollector(doc).OfClass(Revision).GetElementCount()
        r = app.place_clouds(doc, res)
        revs_after = FilteredElementCollector(doc).OfClass(Revision).GetElementCount()
        assert res["summary"]["primary"] == 0, [c["sentence"] for c in res["changes"] if c["level"] == "primary"][:5]
        assert r["clouds"] == 0 and revs_after == revs_before, (r, revs_before, revs_after)
        return "0 changes, no revision created; follow-on=%d" % res["summary"]["secondary"]
    check("Q4 no edits -> 0 changes, no empty revision", q4)

    def q5():
        t = Transaction(doc, "qa edits")
        S["t"] = t
        t.Start()
        doors = [d for d in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Doors)
                 .WhereElementIsNotElementType() if isinstance(d, FamilyInstance) and isinstance(d.Host, Wall)]
        d = doors[0]
        c = d.Host.Location.Curve
        ElementTransformUtils.MoveElement(doc, d.Id, (c.GetEndPoint(1) - c.GetEndPoint(0)).Normalize() * (500 / 304.8))
        mk = doors[1].get_Parameter(BuiltInParameter.ALL_MODEL_MARK)
        mk.Set((mk.AsString() or "") + "-QA")
        wins = list(FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Windows).WhereElementIsNotElementType())
        truth = [d.UniqueId, doors[1].UniqueId, wins[0].UniqueId]
        doc.Delete(wins[0].Id)
        t.Commit()
        res = app.compare(doc, S["p1"])
        ev = core.evaluate(res["changes"], truth)
        r1 = app.place_clouds(doc, res)
        n1 = sum(1 for _ in FilteredElementCollector(doc).OfClass(RevisionCloud))
        r2 = app.place_clouds(doc, res)  # user runs it again before issuing
        n2 = sum(1 for _ in FilteredElementCollector(doc).OfClass(RevisionCloud))
        il = [x for x in FilteredElementCollector(doc).OfClass(Revision) if (x.Description or "").startswith(app.REV_PREFIX)]
        assert ev["recall"] == 1.0, ev
        assert r1["clouds"] > 0 and n2 == n1 and r2["replaced"] == r1["clouds"] and len(il) == 1, (r1["clouds"], n1, n2, r2.get("replaced"), len(il))
        S["res"] = res
        return "recall %.2f, %d listed; clouds %d, re-run replaced %d, total stays %d, 1 IssueLog revision; files %s" % (
            ev["recall"], ev["found"], r1["clouds"], r2["replaced"], n2, sorted(res["files"]))
    check("Q5 edits found, clouds placed, re-run does not double them", q5)

    def q6():
        other = opendoc(OTHER)
        try:
            app.compare(other, S["p1"])
        except app.UserError as ex:
            return u"refused: %s" % ex
        finally:
            other.Close(False)
        raise AssertionError("compared against a different model's issue")
    check("Q6 issue from another model refused", q6)

    def q7():
        bad = os.path.join(issues_dir, "20000101-000000_broken.json")
        with open(bad, "w") as f:
            f.write('{"schema":1,"elements":{"a":')
        try:
            app.compare(doc, bad)
        except app.UserError as ex:
            os.remove(bad)
            return u"refused: %s" % (u"%s" % ex)[:80]
        raise AssertionError("damaged file accepted")
    check("Q7 damaged issue file -> plain message", q7)

    def q8():
        tpl = HOST_APP.app.DefaultProjectTemplate
        nd = HOST_APP.app.NewProjectDocument(tpl) if tpl and os.path.isfile(tpl) else None
        if nd is None:
            return "skipped: no default template on this machine"
        try:
            p, s = app.save_issue(nd, "unsaved")
            assert os.path.isfile(p) and "IssueLog" in p, p
            folder = os.path.dirname(p)
        finally:
            nd.Close(False)
        shutil.rmtree(folder)
        return "unsaved model -> %s (cleaned up)" % folder
    check("Q8 unsaved new project -> fallback folder", q8)

    def q9():
        err = app.write_error("Traceback (most recent call last):\n  test\nValueError: qa", "QA", doc)
        rp, url = app.make_report("bug", u"Clouds missing on A-101 \u00b0 \u0645", err, doc)
        with io.open(rp, encoding="utf-8") as fh:
            txt = fh.read()
        assert app.VERSION in txt and "ValueError: qa" in txt and str(YEAR) in txt, txt[:400]
        fp, _ = app.make_report("feature", u"Cloud only the changed schedule row", None, doc)
        for f in (err, rp, fp):
            os.remove(f)
        return "bug + feature reports written (url=%s)" % url
    check("Q9 bug report and feature request files", q9)

    def q10():
        p, s = app.save_issue(doc, u"\u0625\u0635\u062f\u0627\u0631 \u0661 / Rev\u00b0B")
        names = [os.path.basename(x) for x in store.list_snapshots(doc)]
        back = core.load_snapshot(p)
        assert os.path.basename(p) in names and back["label"] == s["label"], (p, back.get("label"))
        return u"saved as %s, label round-trips" % os.path.basename(p)
    check("Q10 Arabic / symbol issue name", q10)

    if S.get("t") is not None and S["t"].HasStarted() and not S["t"].HasEnded():
        S["t"].RollBack()
    doc.Close(False)
except Exception:
    log("FATAL\n" + traceback.format_exc())
finally:
    try:
        import issuelog_core as _c
        _c.save_json({"results": RESULTS}, os.path.join(ROOT, "qa_result.json"))
    except Exception:
        log("could not write qa_result.json\n" + traceback.format_exc())
    log("DONE %d/%d PASS" % (sum(1 for r in RESULTS if r["result"] == "PASS"), len(RESULTS)))
    LOG.close()
