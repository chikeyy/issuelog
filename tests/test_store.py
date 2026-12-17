# -*- coding: utf-8 -*-
"""Where snapshots go, with stand-in documents (no Revit): workshared teams must share one folder."""
import os
import stat
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "IssueLog.extension", "lib"))

# stand-in for Autodesk.Revit.DB.ModelPathUtils
_db = types.ModuleType("Autodesk.Revit.DB")


class _MP(object):
    def __init__(self, path, server=False):
        self.path, self.ServerPath = path, server


class ModelPathUtils(object):
    @staticmethod
    def ConvertModelPathToUserVisiblePath(mp):
        return mp.path


_db.ModelPathUtils = ModelPathUtils
sys.modules.setdefault("Autodesk", types.ModuleType("Autodesk"))
sys.modules.setdefault("Autodesk.Revit", types.ModuleType("Autodesk.Revit"))
sys.modules["Autodesk.Revit.DB"] = _db
import issuelog_store as store  # noqa: E402


class Doc(object):
    def __init__(self, title, path, central=None, cloud=False):
        self.Title, self.PathName, self._central = title, path, central
        self.IsWorkshared = central is not None
        self.IsModelInCloud = cloud

    def GetWorksharingCentralModelPath(self):
        return _MP(self._central) if self._central else None


def touch(p):
    if not os.path.isdir(os.path.dirname(p)):
        os.makedirs(os.path.dirname(p))
    open(p, "w").close()
    return p


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        os.environ["APPDATA"] = os.path.join(self.t, "appdata")

    def test_team_shares_central_folder(self):
        central = touch(os.path.join(self.t, "server", "Tower.rvt"))
        a = Doc("Tower_userA", touch(os.path.join(self.t, "userA", "Tower_userA.rvt")), central)
        b = Doc("Tower_userB", touch(os.path.join(self.t, "userB", "Tower_userB.rvt")), central)
        pa = store.new_snapshot_path(a, "IFC A")
        touch(pa)
        self.assertEqual(os.path.dirname(pa), os.path.join(self.t, "server", "Tower_IssueLog"))
        self.assertIn(pa, store.list_snapshots(b))  # the teammate sees it

    def test_override_folder_wins(self):
        d = Doc("Tower", touch(os.path.join(self.t, "m", "Tower.rvt")))
        p = store.new_snapshot_path(d, "x", os.path.join(self.t, "shared"))
        self.assertTrue(p.startswith(os.path.join(self.t, "shared", "Tower_IssueLog")))

    def test_readonly_model_folder_falls_back(self):
        m = touch(os.path.join(self.t, "ro", "Tower.rvt"))
        d = Doc("Tower", m)
        orig = store._writable
        store._writable = lambda f: (not f.startswith(os.path.join(self.t, "ro"))) and orig(f)
        try:
            p = store.new_snapshot_path(d, "x")
        finally:
            store._writable = orig
        self.assertTrue(p.startswith(os.path.join(self.t, "appdata", "IssueLog", "issues")), p)

    def test_cloud_model_goes_to_appdata(self):
        d = Doc("Tower", "", central=None, cloud=True)
        p = store.new_snapshot_path(d, "x")
        self.assertTrue(p.startswith(os.path.join(self.t, "appdata")), p)

    def test_older_issues_still_listed_after_move(self):
        m = touch(os.path.join(self.t, "m", "Tower.rvt"))
        d = Doc("Tower", m)
        old = touch(os.path.join(self.t, "appdata", "IssueLog", "issues", "Tower", "20260101-000000_A.json"))
        new = touch(store.new_snapshot_path(d, "B"))
        self.assertEqual(sorted(store.list_snapshots(d)), sorted([old, new]))

    def test_label_with_path_characters(self):
        d = Doc("Tower", touch(os.path.join(self.t, "m", "Tower.rvt")))
        p = store.new_snapshot_path(d, u'..\\..\\evil:/"Rev*B?"')
        self.assertEqual(os.path.dirname(p), os.path.join(self.t, "m", "Tower_IssueLog"))
        self.assertNotIn("..", os.path.basename(p).replace("_", ""))


if __name__ == "__main__":
    unittest.main()
