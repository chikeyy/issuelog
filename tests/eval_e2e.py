# -*- coding: utf-8 -*-
"""Score both routes on the Snowdon end-to-end output (C:/tmp/issuelog_e2e/out), offline in CPython.

Model route: recall / precision of the change list against the 9 edits made on purpose.
PDF route:   sheet level - sheets the edits really show on (from the model) vs sheets the PDF compare flags;
             area level  - do the PDF clouds (A vs B) cover the clouds Revit placed (B vs C)?
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "IssueLog.extension", "lib"))
sys.path.insert(0, os.path.join(HERE, "..", "pdf"))
import issuelog_core as core  # noqa: E402
import pdfdiff  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else r"C:\tmp\issuelog_e2e\out"


def main():
    a = core.load_snapshot(os.path.join(OUT, "snapA.json"))
    b = core.load_snapshot(os.path.join(OUT, "snapB.json"))
    res = json.load(io.open(os.path.join(OUT, "result.json"), encoding="utf-8"))
    truth = res["truth"]
    ch = core.diff_snapshots(a, b)
    ev = core.evaluate(ch, truth)
    report = {"model_route": ev, "summary": core.summary(ch)}
    print("MODEL ROUTE  recall %.2f  precision %.2f  (%d edits, %d listed as changes, %d follow-on)" % (
        ev["recall"], ev["precision"], ev["truth"], ev["found"], report["summary"]["secondary"]))
    extra = [c for c in ch if c["level"] == "primary" and c["uid"] not in set(truth)]
    for c in extra:
        print("   extra:", c["sentence"][:160])
    for c in ch:
        if c["uid"] in set(truth):
            print("   hit:  ", c["sentence"][:160])
    core.write_markdown(ch, a, b, os.path.join(OUT, "change_log_v2.md"), "Change log - Issue A to Issue B")
    core.write_html(ch, a, b, os.path.join(OUT, "change_log_v2.html"), "Change log - Issue A to Issue B")

    # sheets that really carry an edit (primary changes only)
    num = dict((u, s["num"]) for u, s in list(a["sheets"].items()) + list(b["sheets"].items()))
    true_sheets = set()
    for c in ch:
        if c["level"] == "primary":
            true_sheets.update(num[s] for s in c["sheets"] if s in num)
    pa, pb, pc = (os.path.join(OUT, d) for d in ("pdf_A_before", "pdf_B_after", "pdf_C_clouded"))
    if os.path.isdir(pa) and os.path.isdir(pb):
        common = sorted(set(os.listdir(pa)) & set(os.listdir(pb)))
        for method in ("vector", "raster"):
            rep = pdfdiff.run(pa, pb, os.path.join(OUT, "pdfroute_" + method), method=method)
            flagged = set(s["sheet"] for s in rep["sheets"] if s["regions"])
            exported = set(os.path.splitext(f)[0] for f in common)
            t = true_sheets & exported
            hit = flagged & t
            r = {"exported": len(exported), "true_sheets": len(t), "flagged": len(flagged), "hit": len(hit),
                 "recall": len(hit) / float(len(t) or 1), "precision": len(hit) / float(len(flagged) or 1),
                 "missed": sorted(t - flagged), "false": sorted(flagged - t),
                 "areas": sum(len(s["regions"]) for s in rep["sheets"])}
            # area check against Revit's own clouds (B vs C differ only by the clouds)
            if os.path.isdir(pc):
                cl = pdfdiff.run(pb, pc, os.path.join(OUT, "cloudsonly_" + method), method="vector")
                cov_hit = cov_tot = 0
                regs = dict((s["sheet"], s["regions"]) for s in rep["sheets"])
                for s in cl["sheets"]:
                    for cr in s["regions"]:
                        cov_tot += 1
                        if any(_overlap(cr["rect"], x["rect"]) for x in regs.get(s["sheet"], [])):
                            cov_hit += 1
                r["revit_clouds"] = cov_tot
                r["revit_clouds_covered"] = cov_hit
            report["pdf_" + method] = r
            print("PDF %-6s sheets: recall %.2f precision %.2f (%d true, %d flagged; missed %s; false %s); "
                  "%d areas; Revit clouds covered %s/%s" % (
                      method, r["recall"], r["precision"], r["true_sheets"], r["flagged"], r["missed"],
                      r["false"], r["areas"], r.get("revit_clouds_covered"), r.get("revit_clouds")))
    with io.open(os.path.join(OUT, "eval.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)


def _overlap(p, q):
    return p[0] <= q[2] and q[0] <= p[2] and p[1] <= q[3] and q[1] <= p[3]


if __name__ == "__main__":
    main()
