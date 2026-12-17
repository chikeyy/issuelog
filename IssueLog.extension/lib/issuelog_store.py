# -*- coding: utf-8 -*-
"""Where issue snapshots live.

Order: the folder set in config.json > next to the CENTRAL model for workshared files (so the whole team
sees the same issues) > next to the model file > %APPDATA%/IssueLog/issues/<title> (cloud, unsaved
or read-only locations).
"""
import datetime
import os
import re


def _title(doc):
    """The central model's name for workshared files (local copies carry the user name), else the title."""
    cp = _central_path(doc) if getattr(doc, "IsWorkshared", False) else None
    t = os.path.basename(cp) if cp else (doc.Title or u"model")
    if t.lower().endswith(u".rvt"):
        t = t[:-4]
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', u"_", t).strip() or u"model"


def _central_path(doc):
    try:
        from Autodesk.Revit.DB import ModelPathUtils
        mp = doc.GetWorksharingCentralModelPath()
        if mp is None or mp.ServerPath:
            return None
        return ModelPathUtils.ConvertModelPathToUserVisiblePath(mp)
    except Exception:
        return None


def _writable(folder):
    try:
        if not os.path.isdir(folder):
            os.makedirs(folder)
        probe = os.path.join(folder, u".issuelog_write_test")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


def candidates(doc, override=None):
    title = _title(doc)
    out = []
    if override:
        out.append(os.path.join(os.path.expandvars(override), title + u"_IssueLog"))
    cp = _central_path(doc) if getattr(doc, "IsWorkshared", False) else None
    if cp and os.path.isfile(cp):
        out.append(os.path.join(os.path.dirname(cp), title + u"_IssueLog"))
    path = doc.PathName
    if path and os.path.isfile(path):
        out.append(os.path.join(os.path.dirname(path), title + u"_IssueLog"))
    out.append(os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), u"IssueLog", u"issues", title))
    return out


def folder_for(doc, override=None):
    for c in candidates(doc, override):
        if _writable(c):
            return c
    raise IOError("No writable folder for IssueLog snapshots (tried: %s)" % "; ".join(candidates(doc, override)))


def new_snapshot_path(doc, label, override=None):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f\s]+', u"_", label or u"issue").strip(u"_.")[:40] or u"issue"
    folder = folder_for(doc, override)
    path = os.path.join(folder, u"%s_%s.json" % (stamp, safe))
    n = 2
    while os.path.exists(path):  # two saves in the same second
        path = os.path.join(folder, u"%s_%s_%d.json" % (stamp, safe, n))
        n += 1
    return path


def list_snapshots(doc, override=None):
    """Snapshots from every candidate folder (newest first), so issues saved before a move are not lost."""
    seen = set()
    out = []
    for c in candidates(doc, override):
        if not os.path.isdir(c):
            continue
        for f in os.listdir(c):
            if f.endswith(u".json") and not f.startswith(u"log_"):
                p = os.path.join(c, f)
                k = os.path.normcase(p)
                if k not in seen:
                    seen.add(k)
                    out.append(p)
    out.sort(key=lambda p: os.path.basename(p), reverse=True)
    return out
