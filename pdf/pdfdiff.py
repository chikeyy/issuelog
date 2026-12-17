# -*- coding: utf-8 -*-
"""IssueLog PDF route: compare two drawing issues as PDFs, cloud what changed, write the change log.

Works on any CAD output (Revit, AutoCAD, Archicad, Vectorworks...).

Usage:
  python pdfdiff.py OLD NEW OUT_DIR [--method vector|raster|both] [--gap 12] [--dpi 100]
OLD / NEW are either two PDF files (pages paired by sheet number found on the page, else by order)
or two folders of PDFs (paired by file name).
Writes OUT_DIR/clouded/<sheet>.pdf, OUT_DIR/change_log.md, OUT_DIR/change_log.csv, OUT_DIR/regions.json
"""
from __future__ import print_function

import argparse
import csv
import io
import json
import math
import os
import re
import sys
from collections import Counter

import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "IssueLog.extension", "lib"))
from issuelog_core import rect_union  # noqa: E402

ROUND = 0.5  # pt grid for vector keys
SHEET_RX = re.compile(r"\b([A-Z]{1,3}[-.]?\d{1,4}(?:\.\d{1,3})?[A-Z]?)\b")


# ------------------------------------------------------------------ pairing

def _pages(path):
    """[(key, doc_path, page_index)]"""
    out = []
    if os.path.isdir(path):
        for fn in sorted(os.listdir(path)):
            if fn.lower().endswith(".pdf"):
                doc = pymupdf.open(os.path.join(path, fn))
                for i in range(doc.page_count):
                    key = os.path.splitext(fn)[0] + ("" if doc.page_count == 1 else "#%d" % (i + 1))
                    out.append((key, os.path.join(path, fn), i))
                doc.close()
    else:
        doc = pymupdf.open(path)
        for i in range(doc.page_count):
            out.append((_sheet_number(doc[i]) or "page %d" % (i + 1), path, i))
        doc.close()
    return out


def _sheet_number(page):
    """Sheet number = the sheet-number-looking word closest to the bottom-right corner."""
    w, h = page.rect.width, page.rect.height
    best = None
    for x0, y0, x1, y1, word, *_ in page.get_text("words"):
        if not SHEET_RX.fullmatch(word):
            continue
        d = math.hypot(w - x1, h - y1)
        if best is None or d < best[0]:
            best = (d, word)
    return best[1] if best else None


def pair(old, new):
    po, pn = _pages(old), _pages(new)
    mo = dict((k, (p, i)) for k, p, i in po)
    pairs, added, removed = [], [], []
    for k, p, i in pn:
        if k in mo:
            pairs.append((k, mo[k], (p, i)))
        else:
            added.append(k)
    keys_new = set(k for k, _, _ in pn)
    removed = [k for k, _, _ in po if k not in keys_new]
    if not pairs and len(po) == len(pn):  # fall back to page order
        pairs = [(pn[j][0], (po[j][1], po[j][2]), (pn[j][1], pn[j][2])) for j in range(len(pn))]
        added, removed = [], []
    return pairs, added, removed


# ------------------------------------------------------------------ vector diff

def _r(v):
    return round(v / ROUND) * ROUND


def _vector_items(page):
    """Counter of drawing primitives keyed by geometry; value list holds their rects."""
    keys = Counter()
    rects = {}
    for path in page.get_drawings():
        col = path.get("color")
        fill = path.get("fill")
        style = (tuple(round(c, 2) for c in col) if col else None, tuple(round(c, 2) for c in fill) if fill else None)
        for it in path["items"]:
            op = it[0]
            if op == "l":
                pts = [it[1], it[2]]
            elif op == "c":
                pts = [it[1], it[2], it[3], it[4]]
            elif op == "re":
                r = it[1]
                pts = [r.tl, r.br]
            elif op == "qu":
                q = it[1]
                pts = [q.ul, q.ur, q.ll, q.lr]
            else:
                continue
            coords = tuple((_r(p.x), _r(p.y)) for p in pts)
            if op == "l" and coords[0] > coords[1]:
                coords = (coords[1], coords[0])
            k = (op, coords, style)
            keys[k] += 1
            if k not in rects:
                xs = [p.x for p in pts]
                ys = [p.y for p in pts]
                rects[k] = [min(xs), min(ys), max(xs), max(ys)]
    return keys, rects


def _words(page):
    keys = Counter()
    rects = {}
    for x0, y0, x1, y1, word, *_ in page.get_text("words"):
        k = (word, _r(x0), _r(y0))
        keys[k] += 1
        rects[k] = [x0, y0, x1, y1]
    return keys, rects


def vector_regions(po, pn, gap):
    ko, ro = _vector_items(po)
    kn, rn = _vector_items(pn)
    rects = []
    for k, n in (kn - ko).items():
        rects.append(rn[k])
    for k, n in (ko - kn).items():
        rects.append(ro[k])
    wo, wro = _words(po)
    wn, wrn = _words(pn)
    added_words = [(k, wrn[k]) for k in (wn - wo)]
    removed_words = [(k, wro[k]) for k in (wo - wn)]
    for _, r in added_words + removed_words:
        rects.append(r)
    return _cluster(rects, gap, pn.rect), added_words, removed_words


def _cluster(rects, gap, page_rect):
    # drop zero-size and page-size artefacts
    clean = []
    for r in rects:
        w, h = r[2] - r[0], r[3] - r[1]
        if w > page_rect.width * 0.9 and h > page_rect.height * 0.9:
            continue
        clean.append([r[0] - 1, r[1] - 1, r[2] + 1, r[3] + 1])
    return sorted(rect_union(clean, gap), key=lambda r: (round(r[1] / 50), r[0]))


# ------------------------------------------------------------------ raster diff

def raster_regions(po, pn, gap, dpi=100):
    import numpy as np
    from scipy import ndimage
    z = dpi / 72.0
    m = pymupdf.Matrix(z, z)
    a = po.get_pixmap(matrix=m, colorspace=pymupdf.csGRAY, alpha=False)
    b = pn.get_pixmap(matrix=m, colorspace=pymupdf.csGRAY, alpha=False)
    if (a.width, a.height) != (b.width, b.height):
        return [_full(pn)]
    A = np.frombuffer(a.samples, dtype=np.uint8).reshape(a.height, a.width)
    B = np.frombuffer(b.samples, dtype=np.uint8).reshape(b.height, b.width)
    d = np.abs(A.astype(np.int16) - B.astype(np.int16)) > 40
    if not d.any():
        return []
    d = ndimage.binary_dilation(d, iterations=max(1, int(gap * z / 2)))
    lab, n = ndimage.label(d)
    rects = []
    for sl in ndimage.find_objects(lab):
        ys, xs = sl
        rects.append([xs.start / z, ys.start / z, xs.stop / z, ys.stop / z])
    return _cluster(rects, gap, pn.rect)


def _full(page):
    r = page.rect
    return [r.x0, r.y0, r.x1, r.y1]


# ------------------------------------------------------------------ clouds on the PDF

def draw_cloud(page, r, n, color=(0.85, 0.1, 0.1), pad=6, arc=7):
    x0, y0, x1, y1 = r[0] - pad, r[1] - pad, r[2] + pad, r[3] + pad
    pr = page.rect
    x0, y0, x1, y1 = max(x0, pr.x0 + 2), max(y0, pr.y0 + 2), min(x1, pr.x1 - 2), min(y1, pr.y1 - 2)
    sh = page.new_shape()
    pts = []
    edges = [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
    for (ax, ay), (bx, by) in edges:
        L = math.hypot(bx - ax, by - ay)
        k = max(1, int(L / (2 * arc)))
        for i in range(k):
            pts.append(((ax + (bx - ax) * i / k, ay + (by - ay) * i / k),
                        (ax + (bx - ax) * (i + 1) / k, ay + (by - ay) * (i + 1) / k)))
    for (ax, ay), (bx, by) in pts:
        mx, my = (ax + bx) / 2, (ay + by) / 2
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy) or 1
        nx, ny = dy / L, -dx / L  # outward normal for clockwise rectangle in PDF coords
        c1 = pymupdf.Point(ax + dx * 0.15 + nx * L * 0.55, ay + dy * 0.15 + ny * L * 0.55)
        c2 = pymupdf.Point(bx - dx * 0.15 + nx * L * 0.55, by - dy * 0.15 + ny * L * 0.55)
        sh.draw_bezier(pymupdf.Point(ax, ay), c1, c2, pymupdf.Point(bx, by))
        del mx, my
    sh.finish(color=color, width=1.2, closePath=False)
    tx, ty = x1 + 2, y0 - 2
    if tx > pr.x1 - 18:
        tx = x0 - 16
    if ty < pr.y0 + 12:
        ty = y1 + 12
    sh.draw_circle(pymupdf.Point(tx + 6, ty - 4), 7)
    sh.finish(color=color, fill=(1, 1, 1), width=1)
    sh.insert_text(pymupdf.Point(tx + (2.5 if n < 10 else 0.5), ty - 1), str(n), fontsize=8, color=color)
    sh.commit()


# ------------------------------------------------------------------ main

def text_in(r, words):
    out = []
    for k, wr in words:
        cx, cy = (wr[0] + wr[2]) / 2, (wr[1] + wr[3]) / 2
        if r[0] - 2 <= cx <= r[2] + 2 and r[1] - 2 <= cy <= r[3] + 2:
            out.append((wr[1], wr[0], k[0]))
    out.sort()
    return " ".join(w for _, _, w in out)


def run(old, new, out_dir, method="vector", gap=12.0, dpi=100):
    os.makedirs(os.path.join(out_dir, "clouded"), exist_ok=True)
    pairs, added, removed = pair(old, new)
    report = {"sheets": [], "added": added, "removed": removed, "method": method}
    n = 0
    for key, (op_, oi), (np_, ni) in pairs:
        do, dn = pymupdf.open(op_), pymupdf.open(np_)
        po, pn = do[oi], dn[ni]
        vr, aw, rw = vector_regions(po, pn, gap)
        if method == "vector":
            regions = vr
        elif method == "raster":
            regions = raster_regions(po, pn, gap, dpi)
        else:
            regions = rect_union(vr + raster_regions(po, pn, gap, dpi), gap)
        items = []
        for r in regions:
            n += 1
            items.append({"n": n, "rect": [round(v, 1) for v in r],
                          "text_added": text_in(r, aw), "text_removed": text_in(r, rw)})
        if items:
            out = pymupdf.open()
            out.insert_pdf(dn, from_page=ni, to_page=ni)
            for it in items:
                draw_cloud(out[0], it["rect"], it["n"])
            out.save(os.path.join(out_dir, "clouded", _safe(key) + ".pdf"))
            out.close()
        report["sheets"].append({"sheet": key, "regions": items})
        do.close()
        dn.close()
    with io.open(os.path.join(out_dir, "regions.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, ensure_ascii=False)
    _write_logs(report, out_dir)
    return report


def _sentence(it):
    bits = []
    if it["text_removed"] and it["text_added"]:
        bits.append(u'text "%s" -> "%s"' % (it["text_removed"][:80], it["text_added"][:80]))
    elif it["text_added"]:
        bits.append(u'text added "%s"' % it["text_added"][:80])
    elif it["text_removed"]:
        bits.append(u'text removed "%s"' % it["text_removed"][:80])
    else:
        bits.append(u"drawing changed")
    return u"; ".join(bits)


def _write_logs(report, out_dir):
    lines = [u"# Change log (PDF compare)", u""]
    tot = sum(len(s["regions"]) for s in report["sheets"])
    changed = [s for s in report["sheets"] if s["regions"]]
    lines.append(u"%d changed areas on %d of %d sheets." % (tot, len(changed), len(report["sheets"])))
    for k in report["added"]:
        lines.append(u"- Sheet %s added." % k)
    for k in report["removed"]:
        lines.append(u"- Sheet %s removed." % k)
    for s in changed:
        lines.append(u"")
        lines.append(u"## %s" % s["sheet"])
        for it in s["regions"]:
            lines.append(u"- [%d] %s" % (it["n"], _sentence(it)))
    with io.open(os.path.join(out_dir, "change_log.md"), "w", encoding="utf-8") as f:
        f.write(u"\n".join(lines) + u"\n")
    with io.open(os.path.join(out_dir, "change_log.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["No", "Sheet", "Description", "x0", "y0", "x1", "y1"])
        for s in report["sheets"]:
            for it in s["regions"]:
                w.writerow([it["n"], s["sheet"], _sentence(it)] + it["rect"])


def _safe(s):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in s)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("out")
    ap.add_argument("--method", default="vector", choices=["vector", "raster", "both"])
    ap.add_argument("--gap", type=float, default=12.0, help="merge changes closer than this (pt)")
    ap.add_argument("--dpi", type=int, default=100)
    a = ap.parse_args(argv)
    rep = run(a.old, a.new, a.out, a.method, a.gap, a.dpi)
    tot = sum(len(s["regions"]) for s in rep["sheets"])
    print("%d changed areas on %d sheets -> %s" % (tot, len([s for s in rep["sheets"] if s["regions"]]), a.out))


if __name__ == "__main__":
    main()
