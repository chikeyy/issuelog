# -*- coding: utf-8 -*-
"""IssueLog application layer: what the buttons do, without any dialog, so it can be tested headless.

save_issue(doc, label)                  -> (path, snapshot)
compare(doc, snapshot_path)             -> result dict (changes, logs written)
place_clouds(doc, result)               -> cloud result (replaces an earlier unissued IssueLog revision)
write_error(exc_text, where)            -> path of an error log
make_report(kind, text, last_error)     -> (report_path, mailto_url)
"""
from __future__ import print_function

import datetime
import io
import json
import os
import platform
import sys

import issuelog_core as core
import issuelog_store as store

VERSION = "1.0.0"
REV_PREFIX = u"IssueLog: "
MIN_SHARED = 0.3  # below this share of common elements, the issue is from another model


class UserError(Exception):
    """A problem the user can fix; shown as a plain message, never as a traceback."""


# ------------------------------------------------------------------ config

def ext_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def config():
    cfg = {"support_email": "", "issues_url": "", "snapshot_folder": "",
           "cloud_pad_paper_mm": 6.0, "cloud_min_paper_mm": 25.0}
    p = os.path.join(ext_root(), "config.json")
    try:
        with io.open(p, "r", encoding="utf-8") as f:
            user = json.load(f)
        for k in cfg:
            if k in user and user[k] not in (None, ""):
                cfg[k] = user[k]
    except Exception:
        pass
    return cfg


def app_dir(*parts):
    base = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "IssueLog", *parts)
    if not os.path.isdir(base):
        os.makedirs(base)
    return base


# ------------------------------------------------------------------ checks

def check_doc(doc):
    if doc is None:
        raise UserError(u"Open a Revit project first.")
    if doc.IsFamilyDocument:
        raise UserError(u"IssueLog works on project files (.rvt), not on families.")
    if doc.IsLinked:
        raise UserError(u"This is a linked model. Open it on its own to log its changes.")


def model_id(doc):
    """Stable across saves, copies and detaches of the same project; different for another project."""
    try:
        return doc.ProjectInformation.UniqueId
    except Exception:
        return None


# ------------------------------------------------------------------ the two buttons

def save_issue(doc, label):
    import issuelog_revit as rv
    check_doc(doc)
    label = (label or u"").strip() or (u"Issue " + datetime.date.today().strftime("%Y-%m-%d"))
    snap = rv.take_snapshot(doc, label=label)
    snap["model_id"] = model_id(doc)
    snap["issuelog_version"] = VERSION
    path = store.new_snapshot_path(doc, label, config().get("snapshot_folder"))
    core.save_json(snap, path)
    return path, snap


def compare(doc, snapshot_path, force_other_model=False):
    import issuelog_revit as rv
    check_doc(doc)
    if not snapshot_path or not os.path.isfile(snapshot_path):
        raise UserError(u"The saved issue file is missing:\n%s" % snapshot_path)
    try:
        old = core.load_snapshot(snapshot_path)
    except Exception as ex:
        raise UserError(u"The saved issue file can't be read (it may be damaged or still being written):\n%s\n\n%s"
                        % (snapshot_path, ex))
    if not isinstance(old, dict) or "elements" not in old:
        raise UserError(u"That file is not an IssueLog issue:\n%s" % snapshot_path)
    mid = model_id(doc)
    if old.get("model_id") and mid and old.get("model_id") != mid and not force_other_model:
        raise UserError(u"That issue was saved from a different model (%s).\nPick an issue saved from this model."
                        % (old.get("model") or u"unknown"))
    new = rv.take_snapshot(doc, label=u"Model on " + datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    new["model_id"] = mid
    # Projects made from the same template share their project-information id, so also check that the
    # issue's elements are mostly still here. A real issue-to-issue change never replaces most of a model.
    share = core.shared_share(old, new)
    if share < MIN_SHARED and not force_other_model:
        raise UserError(u"That issue was saved from a different model (%s): only %d%% of its elements are in "
                        u"this one.\nPick an issue saved from this model." % (old.get("model") or u"unknown",
                                                                               int(share * 100)))
    try:
        changes = core.diff_snapshots(old, new)
    except core.FormatMismatch:
        raise UserError(u"That issue was saved by an older IssueLog version (%s) and can't be compared reliably.\n"
                        u"Press 'Save Issue' now to start a fresh record." % (old.get("issuelog_version") or u"before 1.0"))
    base = os.path.join(os.path.dirname(snapshot_path),
                        "log_" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    since = old.get("label") or old.get("taken")
    title = u"Change log since %s" % since
    files = {"html": core.write_html(changes, old, new, base + ".html", title),
             "csv": core.write_csv(changes, old, new, base + ".csv"),
             "md": core.write_markdown(changes, old, new, base + ".md", title)}
    return {"changes": changes, "old": old, "new": new, "title": title, "since": since,
            "summary": core.summary(changes), "files": files, "snapshot": snapshot_path}


def place_clouds(doc, result, replace=True):
    """One revision named after the base issue. Running it again replaces that revision's clouds
    as long as the revision has not been issued."""
    import issuelog_revit as rv
    from Autodesk.Revit.DB import Transaction
    sm = result["summary"]
    if not sm["primary"]:
        return {"clouds": 0, "per_view": {}, "skipped_views": [], "replaced": 0, "revision_id": None}
    desc = REV_PREFIX + u"changes since %s" % result["since"]
    cfg = config()
    t = Transaction(doc, "IssueLog: revision clouds")
    t.Start()
    try:
        replaced = rv.remove_issuelog_revision(doc, desc) if replace else 0
        res = rv.place_clouds(doc, result["changes"], desc, pad_paper_mm=float(cfg["cloud_pad_paper_mm"]),
                              min_paper_mm=float(cfg["cloud_min_paper_mm"]))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    res["replaced"] = replaced
    return res


# ------------------------------------------------------------------ errors and reports

def env_info(doc=None):
    info = {"issuelog": VERSION, "python": sys.version.split()[0], "platform": platform.platform()}
    try:
        from pyrevit import HOST_APP, versionmgr
        info["revit"] = "%s (build %s, %s)" % (HOST_APP.version, HOST_APP.build, HOST_APP.language)
        try:
            info["pyrevit"] = versionmgr.get_pyrevit_version().get_formatted()
        except Exception:
            pass
    except Exception:
        try:
            app = doc.Application
            info["revit"] = "%s (build %s)" % (app.VersionNumber, app.VersionBuild)
        except Exception:
            pass
    if doc is not None:
        try:
            info["workshared"] = bool(doc.IsWorkshared)
            info["cloud_model"] = bool(doc.IsModelInCloud)
        except Exception:
            pass
    return info


def write_error(exc_text, where, doc=None):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(app_dir("logs"), "error_%s.txt" % stamp)
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(u"IssueLog error in: %s\n" % where)
        for k, v in sorted(env_info(doc).items()):
            f.write(u"%s: %s\n" % (k, v))
        f.write(u"\n%s\n" % _u(exc_text))
    return path


def last_error():
    d = app_dir("logs")
    files = sorted(f for f in os.listdir(d) if f.startswith("error_"))
    return os.path.join(d, files[-1]) if files else None


def make_report(kind, text, attach_error=None, doc=None):
    """Write a report the user can send, and a mailto link pre-filled with it (if an address is set)."""
    kind = u"Feature request" if (kind or u"").lower().startswith(u"feat") else u"Bug report"
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    lines = [u"# IssueLog %s" % kind, u"", u"%s" % _u(text or u"(no description)").strip(), u"", u"## Setup"]
    for k, v in sorted(env_info(doc).items()):
        lines.append(u"- %s: %s" % (k, _u(v)))
    if attach_error and os.path.isfile(attach_error):
        with io.open(attach_error, "r", encoding="utf-8") as f:
            err = f.read()
        lines += [u"", u"## Last error (%s)" % os.path.basename(attach_error), u"```", err[-6000:], u"```"]
    body = u"\n".join(lines) + u"\n"
    path = os.path.join(app_dir("reports"), "%s_%s.md" % ("feature" if kind.startswith(u"Feat") else "bug", stamp))
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(body)
    cfg = config()
    url = None
    if cfg.get("issues_url"):
        url = cfg["issues_url"]
    elif cfg.get("support_email"):
        url = u"mailto:%s?subject=%s&body=%s" % (cfg["support_email"], _q(u"IssueLog " + kind),
                                                 _q(body[:1500] + (u"\n...(full report attached: %s)" % path
                                                                   if len(body) > 1500 else u"")))
    return path, url


def _u(v):
    try:
        return v if isinstance(v, type(u"")) else (u"%s" % v)
    except Exception:
        return repr(v)


def _q(s):
    try:
        from urllib import quote  # py2 / IronPython
    except ImportError:
        from urllib.parse import quote
    return quote(s.encode("utf-8"), safe="")
