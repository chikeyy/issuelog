# -*- coding: utf-8 -*-
"""Offline tests for issuelog_core (CPython). Run: python -m unittest discover -s tests"""
import copy
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "IssueLog.extension", "lib"))
import issuelog_core as core  # noqa: E402


def base():
    return {
        "schema": 1, "model": "Test", "taken": "2026-12-01T09:00:00", "label": "Issue 01",
        "ro_params": ["Area", "Value"],
        "elements": {
            "door1": {"id": 1, "cat": "Doors", "fam": "Single-Flush", "type": "900 x 2100", "tid": "t1",
                      "level": "L1", "loc": [1000.0, 0.0, 0.0], "bb": [550, -100, 0, 1450, 100, 2100],
                      "p": {"Mark": "D-101", "Comments": ""}},
            "door2": {"id": 2, "cat": "Doors", "fam": "Single-Flush", "type": "900 x 2100", "tid": "t1",
                      "level": "L1", "loc": [5000.0, 0.0, 0.0], "bb": [4550, -100, 0, 5450, 100, 2100],
                      "p": {"Mark": "D-102"}},
            "wall1": {"id": 3, "cat": "Walls", "type": "Generic 200", "level": "L1",
                      "loc": [[0, 0, 0], [8000, 0, 0]], "bb": [0, -100, 0, 8000, 100, 3000], "p": {}},
            "room1": {"id": 4, "cat": "Rooms", "level": "L1", "loc": [2000, 2000, 0],
                      "bb": [0, 0, 0, 4000, 4000, 3000], "p": {"Name": "Office", "Number": "101", "Area": "16.00 m²"}},
            "win1": {"id": 5, "cat": "Windows", "fam": "Fixed", "type": "1200", "level": "L1",
                     "loc": [7000, 0, 900], "bb": [6400, -100, 900, 7600, 100, 2100], "p": {"Mark": "W-1"}},
            "txt1": {"id": 6, "cat": "Text Notes", "type": "2.5mm", "view": "vplan", "loc": [0, 0, 0],
                     "bb": [0, 0, 0, 500, 100, 0], "p": {"Text": "PROVIDE FIRE STOPPING"}},
            "hidden": {"id": 7, "cat": "Furniture", "fam": "Desk", "type": "1600", "loc": [0, 0, 0],
                       "bb": [0, 0, 0, 1, 1, 1], "p": {}},
        },
        "types": {"t1": {"cat": "Doors", "fam": "Single-Flush", "name": "900 x 2100", "p": {"Width": "900"}}},
        "views": {"vplan": {"name": "Level 1", "kind": "FloorPlan",
                            "els": ["door1", "door2", "wall1", "room1", "win1", "txt1"]},
                  "sheetA": {"name": "A-101", "kind": "DrawingSheet", "els": []}},
        "sheets": {"sheetA": {"num": "A-101", "name": "Level 1 Plan", "views": ["sheetA", "vplan"]}},
    }


class CoreTests(unittest.TestCase):
    def test_no_change(self):
        a = base()
        self.assertEqual(core.diff_snapshots(a, copy.deepcopy(a)), [])

    def test_known_edits(self):
        a = base()
        b = copy.deepcopy(a)
        e = b["elements"]
        e["door1"]["loc"] = [1600.0, 0.0, 0.0]
        e["door1"]["bb"] = [1150, -100, 0, 2050, 100, 2100]
        e["wall1"]["type"] = "Generic 300"
        del e["win1"]
        e["room1"]["p"]["Name"] = "Meeting"
        e["txt1"]["p"]["Text"] = "PROVIDE 2HR FIRE STOPPING"
        e["new1"] = {"id": 8, "cat": "Walls", "type": "Generic 200", "level": "L1",
                     "loc": [[0, 3000, 0], [4000, 3000, 0]], "bb": [0, 2900, 0, 4000, 3100, 3000], "p": {}}
        b["views"]["vplan"]["els"].append("new1")
        e["room1"]["p"]["Area"] = "15.00 m²"  # derived only -> part of the room change, not extra
        e["hidden"]["p"]["Comments"] = "moved desk"  # real but not on any sheet
        ch = core.diff_snapshots(a, b)
        truth = ["door1", "wall1", "win1", "room1", "txt1", "new1", "hidden"]
        ev = core.evaluate(ch, truth)
        self.assertEqual(ev["recall"], 1.0, ev)
        self.assertEqual(ev["precision"], 1.0, ev)
        d1 = [c for c in ch if c["uid"] == "door1"][0]
        self.assertIn("moved 600 mm east", d1["sentence"])
        self.assertEqual(d1["sheets"], ["sheetA"])
        self.assertTrue(d1.get("bb_old"))
        w = [c for c in ch if c["uid"] == "win1"][0]
        self.assertEqual(w["kind"], "removed")
        self.assertEqual(w["sheets"], ["sheetA"])
        t = [c for c in ch if c["uid"] == "txt1"][0]
        self.assertIn('text changed from "PROVIDE FIRE STOPPING"', t["sentence"])
        h = [c for c in ch if c["uid"] == "hidden"][0]
        self.assertEqual(h["sheets"], [])

    def test_secondary_only(self):
        a = base()
        b = copy.deepcopy(a)
        b["elements"]["room1"]["p"]["Area"] = "15.00 m²"
        ch = core.diff_snapshots(a, b)
        self.assertEqual(len(ch), 1)
        self.assertEqual(ch[0]["level"], "secondary")
        self.assertEqual(core.evaluate(ch, [])["found"], 0)

    def test_noise_ignored(self):
        a = base()
        b = copy.deepcopy(a)
        b["elements"]["door1"]["p"]["Edited by"] = "someone"
        b["elements"]["door1"]["loc"] = [1000.4, 0.0, 0.0]  # under 1 mm
        self.assertEqual(core.diff_snapshots(a, b), [])

    def test_type_edit(self):
        a = base()
        b = copy.deepcopy(a)
        b["types"]["t1"]["p"]["Width"] = "1000"
        ch = core.diff_snapshots(a, b)
        self.assertEqual(len(ch), 1)
        self.assertIn("Width 900 -> 1000 (2 placed)", ch[0]["sentence"])
        self.assertEqual(len(ch[0]["view_bbs"]["vplan"]), 2)

    def test_sheet_changes(self):
        a = base()
        b = copy.deepcopy(a)
        b["sheets"]["sheetA"]["name"] = "Level 1 Plan - Rev"
        ch = core.diff_snapshots(a, b)
        self.assertIn('name "Level 1 Plan" -> "Level 1 Plan - Rev"', ch[0]["sentence"])

    def test_reports(self):
        a = base()
        b = copy.deepcopy(a)
        b["elements"]["door1"]["p"]["Mark"] = "D-101A"
        ch = core.diff_snapshots(a, b)
        d = tempfile.mkdtemp()
        for fn in (core.write_markdown, core.write_html):
            p = fn(ch, a, b, os.path.join(d, "log." + ("md" if fn is core.write_markdown else "html")))
            txt = open(p, encoding="utf-8").read()
            self.assertIn("D-101A", txt)
            self.assertIn("A-101", txt)
        p = core.write_csv(ch, a, b, os.path.join(d, "log.csv"))
        self.assertIn("D-101A", open(p, encoding="utf-8-sig").read())

    def test_schedule_on_sheet(self):
        a = base()
        a["schedules"] = {"sch1": {"name": "Sheet List", "rows": ["A-101 | Level 1 Plan", "A-102 | Level 2 Plan"]}}
        a["sheets"]["sheetA"]["schedules"] = {"sch1": [0, 0, 0, 100, 50, 0]}
        b = copy.deepcopy(a)
        b["schedules"]["sch1"]["rows"][0] = "A-101 | Level 1 Plan (REV)"
        ch = core.diff_snapshots(a, b)
        self.assertEqual(len(ch), 1)
        self.assertIn('"A-101 | Level 1 Plan" -> "A-101 | Level 1 Plan (REV)"', ch[0]["sentence"])
        self.assertEqual(ch[0]["sheets"], ["sheetA"])
        self.assertEqual(ch[0]["view_bbs"]["sheetA"], [[0, 0, 0, 100, 50, 0]])

    def test_nested_removed_with_host(self):
        a = base()
        a["elements"]["muntin"] = {"id": 9, "cat": "Generic Models", "fam": "Muntin", "type": "2x1", "host": "win1",
                                   "bb": [6500, -50, 1000, 7500, 50, 2000], "p": {}}
        b = copy.deepcopy(a)
        del b["elements"]["win1"]
        del b["elements"]["muntin"]
        ch = core.diff_snapshots(a, b)
        prim = [c for c in ch if c["level"] == "primary"]
        self.assertEqual([c["uid"] for c in prim], ["win1"])
        self.assertIn("removed with Window W-1", [c for c in ch if c["uid"] == "muntin"][0]["sentence"])

    def test_minor_shift_is_follow_on(self):
        a = base()
        b = copy.deepcopy(a)
        b["elements"]["wall1"]["loc"] = [[0, 0, 0], [7997, 0, 0]]
        ch = core.diff_snapshots(a, b)
        self.assertEqual(ch[0]["level"], "secondary")

    def keyed(self, lang):
        """A schema-2 snapshot: parameters keyed by built-in id, display names in the UI language."""
        names = {"en": {"b:ALL_MODEL_MARK": "Mark", "b:ROOM_NAME": "Name", "b:ROOM_NUMBER": "Number",
                        "b:ROOM_AREA": "Area", "x:Text": "Text", "b:ALL_MODEL_INSTANCE_COMMENTS": "Comments"},
                 "de": {"b:ALL_MODEL_MARK": "Markierung", "b:ROOM_NAME": "Name", "b:ROOM_NUMBER": "Nummer",
                        "b:ROOM_AREA": "Fl\u00e4che", "x:Text": "Text", "b:ALL_MODEL_INSTANCE_COMMENTS": "Kommentare"}}[lang]
        to_key = {"Mark": "b:ALL_MODEL_MARK", "Name": "b:ROOM_NAME", "Number": "b:ROOM_NUMBER", "Area": "b:ROOM_AREA",
                  "Text": "x:Text", "Comments": "b:ALL_MODEL_INSTANCE_COMMENTS"}
        s = base()
        for el in s["elements"].values():
            el["p"] = dict((to_key[k], v) for k, v in el["p"].items())
            el["bic"] = core.BIC.get(el["cat"], -1)
        s["pnames"] = names
        s["ro_params"] = ["%d|b:ROOM_AREA" % core.BIC["Rooms"]]
        return s

    def test_two_languages_no_false_changes(self):
        en, de = self.keyed("en"), self.keyed("de")
        self.assertEqual([c for c in core.diff_snapshots(en, de) if c["level"] == "primary"], [])
        de["elements"]["door1"]["p"]["b:ALL_MODEL_MARK"] = "D-101A"
        ch = core.diff_snapshots(en, de)
        self.assertEqual(len(ch), 1)
        self.assertIn("Markierung D-101 -> D-101A", ch[0]["sentence"])  # shown in the newer snapshot's language

    def test_old_snapshot_against_new_refused(self):
        old = base()               # name-keyed (pre-1.0 test build)
        new = self.keyed("en")     # id-keyed
        with self.assertRaises(core.FormatMismatch):
            core.diff_snapshots(old, new)

    def test_rect_union(self):
        r = core.rect_union([[0, 0, 1, 1], [1.5, 0, 2, 1], [10, 10, 11, 11]], gap=1)
        self.assertEqual(len(r), 2)


if __name__ == "__main__":
    unittest.main()
