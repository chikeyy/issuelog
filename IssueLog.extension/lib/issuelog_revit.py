# -*- coding: utf-8 -*-
"""IssueLog Revit side (IronPython 2.7 under pyRevit, Revit 2022+).

take_snapshot(doc)        -> snapshot dict (see issuelog_core docstring)
place_clouds(doc, ...)    -> creates a Revision and rectangular clouds around every change
export_sheets_pdf(...)    -> one PDF per sheet, named by sheet number
"""
from __future__ import print_function

import datetime
import os

import clr  # noqa: F401
from Autodesk.Revit.DB import (  # noqa: E402
    BuiltInCategory, BuiltInParameter, CategoryType, Curve, ElementId, FamilyInstance,
    FilteredElementCollector, Line, LocationCurve, LocationPoint, PDFExportOptions, Revision,
    RevisionCloud, StorageType, Transaction, View, ViewSheet, ViewType, XYZ, TextNote, Dimension,
    ScheduleSheetInstance, SectionType,
)
from System.Collections.Generic import List  # noqa: E402

import issuelog_core as core  # noqa: E402

FT = 304.8  # mm per foot

SKIP_CATS = set([
    int(BuiltInCategory.OST_RevisionClouds), int(BuiltInCategory.OST_RevisionCloudTags),
    int(BuiltInCategory.OST_Cameras), int(BuiltInCategory.OST_SketchLines),
    int(BuiltInCategory.OST_Viewers), int(BuiltInCategory.OST_SectionBox),
    int(BuiltInCategory.OST_Viewports), int(BuiltInCategory.OST_ScheduleGraphics),
    int(BuiltInCategory.OST_Elev), int(BuiltInCategory.OST_IOSSketchGrid),
])
ANNO_CATS = set([
    int(BuiltInCategory.OST_TextNotes), int(BuiltInCategory.OST_Dimensions),
    int(BuiltInCategory.OST_GenericAnnotation), int(BuiltInCategory.OST_DetailComponents),
    int(BuiltInCategory.OST_Lines), int(BuiltInCategory.OST_SpotElevations),
    int(BuiltInCategory.OST_KeynoteTags), int(BuiltInCategory.OST_Grids), int(BuiltInCategory.OST_Levels),
])
NO_CLOUD_VIEWS = set([ViewType.ThreeD, ViewType.Schedule, ViewType.Walkthrough, ViewType.Rendering,
                      ViewType.ProjectBrowser, ViewType.SystemBrowser, ViewType.Internal, ViewType.Undefined,
                      ViewType.PanelSchedule, ViewType.ColumnSchedule])


def _iid(eid):
    try:
        return int(eid.Value)  # Revit 2024+ (System.Int64)
    except AttributeError:
        return int(eid.IntegerValue)


def _name(el):
    if el is None:
        return None
    try:
        return el.Name
    except Exception:
        try:
            return el.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM).AsString()
        except Exception:
            return None


def _pt(p):
    return [round(p.X * FT, 1), round(p.Y * FT, 1), round(p.Z * FT, 1)]


def _bb(bb):
    if bb is None:
        return None
    return [round(bb.Min.X * FT, 1), round(bb.Min.Y * FT, 1), round(bb.Min.Z * FT, 1),
            round(bb.Max.X * FT, 1), round(bb.Max.Y * FT, 1), round(bb.Max.Z * FT, 1)]


def _param_value(p):
    st = p.StorageType
    try:
        if st == StorageType.String:
            return p.AsString()
        if st == StorageType.ElementId:
            v = p.AsValueString()
            return v if v else None
        if st in (StorageType.Double, StorageType.Integer):
            v = p.AsValueString()
            if v is None:
                v = str(p.AsDouble() if st == StorageType.Double else p.AsInteger())
            return v
    except Exception:
        return None
    return None


def _pkey(p, d):
    """Language-independent key: built-in enum name, shared-parameter GUID, or project parameter name."""
    try:
        bip = d.BuiltInParameter
        if bip != BuiltInParameter.INVALID:
            return u"b:%s" % bip
    except Exception:
        pass
    try:
        if p.IsShared:
            return u"s:%s" % p.GUID
    except Exception:
        pass
    return u"n:%s" % d.Name


def _params(el, ro, pnames):
    out = {}
    try:
        cid = _iid(el.Category.Id) if el.Category is not None else ""
    except Exception:
        cid = ""
    for p in el.Parameters:
        try:
            d = p.Definition
            if d is None:
                continue
            k = _pkey(p, d)
            n = d.Name
        except Exception:
            continue
        if k in out:
            continue
        v = _param_value(p)
        if v is None or v == "":
            continue
        if len(v) > 200:
            v = v[:200]
        out[k] = v
        if k not in pnames:
            pnames[k] = n
        if p.IsReadOnly:
            ro.add(u"%s|%s" % (cid, k))
    return out


def _keep(el):
    cat = el.Category
    if cat is None:
        return False
    cid = _iid(cat.Id)
    if cid in SKIP_CATS:
        return False
    if isinstance(el, View):
        return False
    ct = cat.CategoryType
    if ct == CategoryType.Model:
        return True
    if ct == CategoryType.Annotation and cid in ANNO_CATS:
        return True
    return False


def take_snapshot(doc, label=None, log=None):
    ro = set()
    pnames = {u"x:Text": u"Text", u"x:Value": u"Value"}
    elements = {}
    id2uid = {}
    types = {}
    coll = FilteredElementCollector(doc).WhereElementIsNotElementType()
    for el in coll:
        try:
            if not _keep(el):
                continue
        except Exception:
            continue
        uid = el.UniqueId
        rec = {"id": _iid(el.Id), "cat": el.Category.Name, "bic": _iid(el.Category.Id)}
        t = doc.GetElement(el.GetTypeId()) if el.GetTypeId() != ElementId.InvalidElementId else None
        if t is not None:
            rec["type"] = _name(t)
            rec["tid"] = t.UniqueId
            try:
                rec["fam"] = t.FamilyName
            except Exception:
                pass
            if t.UniqueId not in types:
                types[t.UniqueId] = {"cat": el.Category.Name, "bic": rec["bic"], "fam": rec.get("fam"),
                                     "name": rec["type"], "p": _params(t, set(), pnames)}
        try:
            if el.LevelId != ElementId.InvalidElementId:
                rec["level"] = _name(doc.GetElement(el.LevelId))
        except Exception:
            pass
        loc = el.Location
        try:
            if isinstance(loc, LocationPoint):
                rec["loc"] = _pt(loc.Point)
            elif isinstance(loc, LocationCurve):
                c = loc.Curve
                rec["loc"] = [_pt(c.GetEndPoint(0)), _pt(c.GetEndPoint(1))]
        except Exception:
            pass
        if isinstance(el, FamilyInstance):
            try:
                h = el.SuperComponent or el.Host
                rec["host"] = h.UniqueId if h is not None else None
            except Exception:
                rec["host"] = None
        owner = None
        if el.ViewSpecific and el.OwnerViewId != ElementId.InvalidElementId:
            owner = doc.GetElement(el.OwnerViewId)
            if owner is not None:
                rec["view"] = owner.UniqueId
        try:
            rec["bb"] = _bb(el.get_BoundingBox(owner))
        except Exception:
            rec["bb"] = None
        p = _params(el, ro, pnames)
        if isinstance(el, TextNote):
            p[u"x:Text"] = el.Text
        elif isinstance(el, Dimension):
            try:
                if el.NumberOfSegments == 0:
                    p[u"x:Value"] = el.ValueString
                else:
                    p[u"x:Value"] = u";".join([s.ValueString for s in el.Segments])
                ro.add(u"%s|x:Value" % rec["bic"])
            except Exception:
                pass
        rec["p"] = p
        elements[uid] = rec
        id2uid[_iid(el.Id)] = uid

    views = {}
    sheets = {}
    schedules = {}
    for sh in FilteredElementCollector(doc).OfClass(ViewSheet):
        if sh.IsPlaceholder or sh.IsTemplate:
            continue
        vids = [sh.UniqueId]
        _view_rec(doc, sh, views, id2uid)
        sched_on_sheet = {}
        for ssi in FilteredElementCollector(doc, sh.Id).OfClass(ScheduleSheetInstance):
            try:
                if ssi.IsTitleblockRevisionSchedule:
                    continue  # changes whenever a revision is added: not a drawing change
                vs = doc.GetElement(ssi.ScheduleId)
                if vs is None:
                    continue
                if vs.UniqueId not in schedules:
                    schedules[vs.UniqueId] = {"name": vs.Name, "rows": _schedule_rows(vs)}
                sched_on_sheet[vs.UniqueId] = _bb(ssi.get_BoundingBox(sh))
            except Exception:
                pass
        for vid in sh.GetAllPlacedViews():
            v = doc.GetElement(vid)
            if v is None:
                continue
            vids.append(v.UniqueId)
            if v.UniqueId not in views:
                _view_rec(doc, v, views, id2uid)
        sheets[sh.UniqueId] = {"num": sh.SheetNumber, "name": sh.Name, "views": vids, "schedules": sched_on_sheet}

    return {"schema": core.SCHEMA, "model": doc.Title, "path": doc.PathName,
            "taken": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "label": label or "", "ro_params": sorted(ro), "pnames": pnames, "elements": elements, "types": types,
            "views": views, "sheets": sheets, "schedules": schedules}


def _schedule_rows(vs, limit=5000):
    rows = []
    try:
        body = vs.GetTableData().GetSectionData(SectionType.Body)
        nr, nc = body.NumberOfRows, body.NumberOfColumns
        for r in range(min(nr, limit)):
            cells = []
            for c in range(nc):
                try:
                    cells.append(vs.GetCellText(SectionType.Body, r, c) or "")
                except Exception:
                    cells.append("")
            line = u" | ".join(cells).strip(u" |")
            if line:
                rows.append(line)
    except Exception:
        pass
    return rows


def _view_rec(doc, v, views, id2uid):
    els = []
    try:
        for eid in FilteredElementCollector(doc, v.Id).WhereElementIsNotElementType().ToElementIds():
            u = id2uid.get(_iid(eid))
            if u:
                els.append(u)
    except Exception:
        pass
    views[v.UniqueId] = {"name": v.Name, "kind": str(v.ViewType), "els": els}


# ------------------------------------------------------------------ clouds

def _project(view, p):
    o, r, u = view.Origin, view.RightDirection, view.UpDirection
    d = p - o
    return d.DotProduct(r), d.DotProduct(u)


def _bb_rect(view, bb_mm):
    if not bb_mm:
        return None
    x0, y0, z0, x1, y1, z1 = [c / FT for c in bb_mm]
    us, vs = [], []
    for x in (x0, x1):
        for y in (y0, y1):
            for z in (z0, z1):
                a, b = _project(view, XYZ(x, y, z))
                us.append(a)
                vs.append(b)
    return [min(us), min(vs), max(us), max(vs)]


def _crop_rect(view):
    try:
        if not view.CropBoxActive:
            return None
        cb = view.CropBox
        tr = cb.Transform
        us, vs = [], []
        for x in (cb.Min.X, cb.Max.X):
            for y in (cb.Min.Y, cb.Max.Y):
                a, b = _project(view, tr.OfPoint(XYZ(x, y, cb.Min.Z)))
                us.append(a)
                vs.append(b)
        return [min(us), min(vs), max(us), max(vs)]
    except Exception:
        return None


def _clip(r, c):
    if c is None:
        return r
    x0, y0, x1, y1 = max(r[0], c[0]), max(r[1], c[1]), min(r[2], c[2]), min(r[3], c[3])
    if x1 <= x0 or y1 <= y0:
        return None
    return [x0, y0, x1, y1]


def place_clouds(doc, changes, description, pad_paper_mm=6.0, min_paper_mm=25.0, merge=True,
                 include_secondary=False, date_text=None):
    """Create one Revision and rectangular clouds. Call inside an open Transaction.

    Returns {"revision_id": int, "clouds": n, "per_view": {view_uid: n}, "skipped_views": [...]}.
    """
    rev = Revision.Create(doc)
    rev.Description = description
    rev.RevisionDate = date_text or datetime.date.today().strftime("%Y-%m-%d")
    by_view = {}
    for ch in changes:
        if ch["level"] != "primary" and not include_secondary:
            continue
        for vu in ch["views"]:
            by_view.setdefault(vu, []).append(ch)
    made = 0
    per_view = {}
    skipped = []
    for vu, lst in by_view.items():
        view = doc.GetElement(vu)
        if view is None or view.ViewType in NO_CLOUD_VIEWS or view.IsTemplate:
            skipped.append(vu)
            continue
        crop = _crop_rect(view)
        # size clouds on paper, not in the model: 6 mm clear around the change, at least 25 mm across
        try:
            scale = max(1, int(view.Scale))
        except Exception:
            scale = 1
        if view.ViewType == ViewType.DrawingSheet:
            scale = 1
        pad = pad_paper_mm * scale / FT
        min_side = min_paper_mm * scale / FT
        rects = []
        tags = []
        for ch in lst:
            bbs = ch["view_bbs"].get(vu, []) if ch.get("view_bbs") else [ch.get("bb"), ch.get("bb_old")]
            for bb in bbs:
                r = _bb_rect(view, bb)
                if r is None:
                    continue
                r = [r[0] - pad, r[1] - pad, r[2] + pad, r[3] + pad]
                for lo, hi in ((0, 2), (1, 3)):
                    if r[hi] - r[lo] < min_side:
                        c = (r[lo] + r[hi]) / 2.0
                        r[lo], r[hi] = c - min_side / 2.0, c + min_side / 2.0
                r = _clip(r, crop)
                if r is None:
                    continue
                rects.append(r)
                tags.append(ch["n"])
        if not rects:
            continue
        if merge:
            rects = core.rect_union(rects, pad)
        o, rd, ud = view.Origin, view.RightDirection, view.UpDirection
        n_here = 0
        for r in rects:
            # clockwise on paper: Revit then bulges the scallops outward (counter-clockwise points them in)
            pts = [o + rd * r[0] + ud * r[1], o + rd * r[0] + ud * r[3],
                   o + rd * r[2] + ud * r[3], o + rd * r[2] + ud * r[1]]
            curves = List[Curve]()
            ok = True
            for i in range(4):
                a, b = pts[i], pts[(i + 1) % 4]
                if a.DistanceTo(b) < 0.01:
                    ok = False
                    break
                curves.Add(Line.CreateBound(a, b))
            if not ok:
                continue
            try:
                cl = RevisionCloud.Create(doc, view, rev.Id, curves)
                cp = cl.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
                if cp is not None and not cp.IsReadOnly:
                    cp.Set("IssueLog " + ",".join(str(t) for t in sorted(set(tags))))
                made += 1
                n_here += 1
            except Exception as ex:  # view type may refuse clouds
                skipped.append("%s: %s" % (view.Name, ex))
                break
        if n_here:
            per_view[vu] = n_here
    return {"revision_id": _iid(rev.Id), "clouds": made, "per_view": per_view, "skipped_views": skipped}


def remove_issuelog_revision(doc, description):
    """Delete the clouds of an earlier, NOT issued IssueLog revision with this description, then the
    revision itself. Issued revisions are never touched. Call inside a Transaction. Returns clouds removed."""
    removed = 0
    for rev in FilteredElementCollector(doc).OfClass(Revision):
        try:
            if rev.Description != description or rev.Issued:
                continue
        except Exception:
            continue
        ids = List[ElementId]([cl.Id for cl in FilteredElementCollector(doc).OfClass(RevisionCloud)
                               if cl.RevisionId == rev.Id])
        if ids.Count:
            doc.Delete(ids)
            removed += ids.Count
        try:
            doc.Delete(rev.Id)
        except Exception:
            pass  # Revit keeps at least one revision; an empty one is harmless
    return removed


def clouds_per_sheet(doc, revision_id=None):
    """Read back: sheet number -> number of clouds visible on it (in its views or on the sheet)."""
    view_to_sheet = {}
    for sh in FilteredElementCollector(doc).OfClass(ViewSheet):
        view_to_sheet[_iid(sh.Id)] = sh.SheetNumber
        for vid in sh.GetAllPlacedViews():
            view_to_sheet[_iid(vid)] = sh.SheetNumber
    out = {}
    for cl in FilteredElementCollector(doc).OfClass(RevisionCloud):
        if revision_id is not None and _iid(cl.RevisionId) != revision_id:
            continue
        s = view_to_sheet.get(_iid(cl.OwnerViewId))
        if s:
            out[s] = out.get(s, 0) + 1
    return out


# ------------------------------------------------------------------ pdf export

def export_sheets_pdf(doc, sheet_numbers, folder):
    if not os.path.isdir(folder):
        os.makedirs(folder)
    wanted = set(sheet_numbers)
    done = []
    for sh in FilteredElementCollector(doc).OfClass(ViewSheet):
        if sh.SheetNumber not in wanted:
            continue
        opts = PDFExportOptions()
        opts.Combine = True
        opts.FileName = _safe(sh.SheetNumber)
        ids = List[ElementId]()
        ids.Add(sh.Id)
        try:
            if doc.Export(folder, ids, opts):
                done.append(sh.SheetNumber)
        except Exception as ex:
            print("PDF export failed for %s: %s" % (sh.SheetNumber, ex))
    return done


def _safe(s):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in s)
