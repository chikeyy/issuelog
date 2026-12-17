# -*- coding: utf-8 -*-
"""Offline test for the PDF route with two generated sheets."""
import os
import sys
import tempfile
import unittest

import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "pdf"))
import pdfdiff  # noqa: E402


def sheet(path, door_x, note, extra_wall=False):
    d = pymupdf.open()
    p = d.new_page(width=1190, height=842)  # A3
    s = p.new_shape()
    s.draw_rect(pymupdf.Rect(100, 100, 700, 500))       # walls
    s.draw_line((100, 300), (700, 300))
    if extra_wall:
        s.draw_line((400, 300), (400, 500))
    s.draw_line((door_x, 100), (door_x + 40, 140))      # door swing
    s.finish(color=(0, 0, 0), width=1)
    s.commit()
    p.insert_text((120, 560), note, fontsize=10)
    p.insert_text((900, 790), "PROJECT TITLE", fontsize=10)
    p.insert_text((1100, 820), "A-101", fontsize=12)
    d.save(path)


class PdfTests(unittest.TestCase):
    def test_three_edits(self):
        tmp = tempfile.mkdtemp()
        a, b = os.path.join(tmp, "a.pdf"), os.path.join(tmp, "b.pdf")
        sheet(a, 200, "PROVIDE FIRE STOPPING")
        sheet(b, 260, "PROVIDE 2HR FIRE STOPPING", extra_wall=True)
        for method in ("vector", "raster", "both"):
            rep = pdfdiff.run(a, b, os.path.join(tmp, method), method=method)
            regs = rep["sheets"][0]["regions"]
            self.assertEqual(rep["sheets"][0]["sheet"], "A-101")
            # every edit (door old + new position, new wall, note) is inside a cloud; title block is not
            for x, y in ((220, 120), (280, 120), (400, 400), (200, 556)):
                self.assertTrue(any(r["rect"][0] <= x <= r["rect"][2] and r["rect"][1] <= y <= r["rect"][3]
                                    for r in regs), (method, x, y, regs))
            self.assertFalse(any(r["rect"][1] > 700 for r in regs), regs)
            self.assertLessEqual(len(regs), 4)
            if method == "vector":
                txt = [r for r in regs if r["text_added"]]
                self.assertTrue(any("2HR" in r["text_added"] for r in txt))
            self.assertTrue(os.path.exists(os.path.join(tmp, method, "clouded", "A-101.pdf")))

    def test_identical(self):
        tmp = tempfile.mkdtemp()
        a, b = os.path.join(tmp, "a.pdf"), os.path.join(tmp, "b.pdf")
        sheet(a, 200, "X")
        sheet(b, 200, "X")
        rep = pdfdiff.run(a, b, os.path.join(tmp, "o"))
        self.assertEqual(rep["sheets"][0]["regions"], [])


if __name__ == "__main__":
    unittest.main()
