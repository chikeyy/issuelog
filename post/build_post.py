# -*- coding: utf-8 -*-
"""Build the 4:5 LinkedIn post (1080 x 1350) from the real test sheets.
python post/build_post.py [after_pdf]
Writes post/out/post_A.png, post_B.png (two layouts) and phone-size previews.
"""
import os
import subprocess
import sys

import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
BEFORE = r"C:\tmp\issuelog_e2e\out\pdf_A_before\A104.pdf"
AFTER = sys.argv[1] if len(sys.argv) > 1 else r"C:\tmp\issuelog_post\after_red\A104.pdf"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def crop(pdf, rect, name, dpi=260):
    page = pymupdf.open(pdf)[0]
    pix = page.get_pixmap(dpi=dpi, clip=pymupdf.Rect(*rect), alpha=False)
    p = os.path.join(OUT, name)
    pix.save(p)
    return os.path.basename(p)


# same window on both sheets: stair core with the renamed room + moved door, and the deleted window
WIDE = (300, 575, 1180, 890)
TALL = (285, 560, 1165, 1150)
crop(BEFORE, WIDE, "before_wide.png")
crop(AFTER, WIDE, "after_wide.png")
crop(AFTER, TALL, "after_tall.png")
crop(BEFORE, TALL, "before_tall.png")

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:1080px;height:1350px;background:#f4f2ee;font-family:'Segoe UI',Arial,sans-serif;color:#1c1c1e;overflow:hidden}
.k{font-size:22px;letter-spacing:.22em;font-weight:600;color:#d1342f}
h1{font-size:76px;line-height:1.02;font-weight:800;letter-spacing:-.02em;margin-top:14px}
.sub{font-size:30px;line-height:1.35;color:#3a3a3c;margin-top:20px}
.lab{font-size:19px;letter-spacing:.16em;font-weight:700;color:#6b6b70;margin:0 0 8px 2px}
.lab b{color:#d1342f}
.img{background:#fff;border:1px solid #d8d5cf;border-radius:14px;overflow:hidden}
.img img{display:block;width:100%}
.card{background:#1c1c1e;color:#fff;border-radius:16px;padding:22px 26px}
.card .t{font-size:17px;letter-spacing:.18em;font-weight:700;color:#ff8a80;margin-bottom:12px}
.card .r{font-size:24px;line-height:1.38;display:flex;gap:14px}
.card .r span{color:#ff8a80;font-weight:700;min-width:70px}
.stats{display:flex;gap:18px}
.s{flex:1;background:#fff;border:1px solid #d8d5cf;border-radius:14px;padding:16px 18px}
.s b{display:block;font-size:40px;font-weight:800;color:#d1342f;line-height:1.05}
.s i{font-style:normal;font-size:20px;color:#3a3a3c;line-height:1.25;display:block;margin-top:4px}
.foot{display:flex;justify-content:space-between;align-items:center;font-size:22px;color:#6b6b70}
.foot .logo{font-weight:800;color:#1c1c1e;font-size:28px;letter-spacing:-.01em}
.foot .logo em{font-style:normal;color:#d1342f}
"""

LOG = [("A104", "Door S14 moved 600 mm north."),
       ("A104", "Window 87 removed."),
       ("A101", "Wall type changed to brick.")]
STATS = [("9 of 9", "test edits found"), ("80", "clouds placed for you"), ("0", "clouds drawn by hand")]


def logcard(title="CHANGE LOG, WRITTEN FOR YOU"):
    rows = "".join('<div class="r"><span>%s</span>%s</div>' % r for r in LOG)
    return '<div class="card"><div class="t">%s</div>%s</div>' % (title, rows)


def stats():
    return '<div class="stats">%s</div>' % "".join('<div class="s"><b>%s</b><i>%s</i></div>' % s for s in STATS)


def foot():
    return ('<div class="foot"><div class="logo">Issue<em>Log</em></div>'
            '<div>Revit add-in &middot; tested in Revit 2023 and 2024</div></div>')


HEAD = ('<div class="k">FOR ARCHITECTS IN REVIT</div>'
        '<h1>Your contractor<br>is not a detective.</h1>'
        '<div class="sub">IssueLog finds every change since your last issue. It clouds each one and writes '
        'the change log for you.</div>')

A = """<html><head><meta charset="utf-8"><style>%s
.wrap{padding:64px 60px 0 60px}
</style></head><body><div class="wrap">%s
<div style="margin-top:34px"><div class="lab">LAST ISSUE</div><div class="img"><img src="before_wide.png"></div></div>
<div style="margin-top:20px"><div class="lab">TODAY &middot; <b>CLOUDED BY ISSUELOG</b></div><div class="img"><img src="after_wide.png"></div></div>
<div style="margin-top:20px">%s</div>
<div style="margin-top:20px">%s</div>
</div></body></html>""" % (CSS, HEAD, logcard(), foot())

B = """<html><head><meta charset="utf-8"><style>%s
.wrap{padding:64px 60px 0 60px}
.stage{position:relative;margin-top:34px}
.stage .card{position:absolute;right:-14px;bottom:-30px;width:520px;box-shadow:0 18px 40px rgba(0,0,0,.25)}
</style></head><body><div class="wrap">%s
<div class="stage"><div class="lab">TODAY &middot; <b>CLOUDED BY ISSUELOG</b></div><div class="img"><img src="after_tall.png"></div>%s</div>
<div style="margin-top:58px">%s</div>
<div style="margin-top:24px">%s</div>
</div></body></html>""" % (CSS, HEAD, logcard(), stats(), foot())


def render(html, name):
    hp = os.path.join(OUT, name + ".html")
    with open(hp, "w", encoding="utf-8") as f:
        f.write(html)
    png = os.path.join(OUT, name + ".png")
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    "--window-size=1080,1350", "--screenshot=" + png, "file:///" + hp.replace("\\", "/")],
                   check=True, capture_output=True, timeout=120)
    # phone preview: a feed image is ~400 px wide
    pix = pymupdf.Pixmap(png)
    small = pymupdf.Pixmap(pix, 400, 500, None)
    small.save(os.path.join(OUT, name + "_phone.png"))
    return png


if __name__ == "__main__":
    for html, name in ((A, "post_A"), (B, "post_B")):
        print(render(html, name))
