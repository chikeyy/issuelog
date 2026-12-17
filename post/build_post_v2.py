# -*- coding: utf-8 -*-
"""Premium 4:5 post (1080 x 1350), v2, rebuilt after the graphics audit.
One hero drawing (full bleed), 1 typeface / 3 sizes (84 / 28 / 18), paper + ink + one accent,
numbered cloud tags that match a numbered change log. python post/build_post_v2.py
"""
import os
import subprocess

import numpy as np
import pymupdf
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
AFTER = r"C:\tmp\issuelog_post\after_red\A104.pdf"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

W, H, M = 1080, 1350, 80
PAPER = (255, 255, 255)      # plain white (user, 2026-12-17; house exception to K4)
INK = (30, 32, 35)           # charcoal, never #000
GREY = (107, 104, 98)
RULE = (226, 226, 228)
ACCENT = (200, 55, 45)       # the revision-cloud red, the only colour

CROP = (322, 612, 1168, 966)                     # sheet points: stair core + window, nothing else
CLOUDS = {1: (356, 658, 494, 906), 2: (1043, 632, 1133, 718)}   # measured from the PDF's red paths


def hexc(c):
    return "#%02x%02x%02x" % c


def drawing():
    """Render the crop and remap it to the page palette: white -> paper, black -> ink, red -> accent."""
    page = pymupdf.open(AFTER)[0]
    zoom = 2 * W / float(CROP[2] - CROP[0])              # 2x for a crisp downscale
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=pymupdf.Rect(*CROP), alpha=False)
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)
    # thicken every line by one render pixel so the plan still reads at feed size (D7)
    a = np.asarray(Image.fromarray(a).filter(ImageFilter.MinFilter(3))).astype(float)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    red = np.clip(((r - g) - 40) / 90.0, 0, 1)[..., None]      # how "cloud red" a pixel is
    lum = (0.299 * r + 0.587 * g + 0.114 * b)[..., None] / 255.0
    paper, ink, acc = (np.array(PAPER, float), np.array(INK, float), np.array(ACCENT, float))
    base = ink + lum * (paper - ink)
    cloud_t = np.clip(1 - (r[..., None] / 255.0 * 0 + lum) * 0.0, 0, 1)  # full accent where red
    out = base * (1 - red) + (acc * cloud_t + paper * (1 - cloud_t)) * red
    img = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
    img = img.resize((W, int(round(img.height * W / float(img.width)))), Image.LANCZOS)
    img.save(os.path.join(OUT, "hero_v2.png"))
    return img.height


def tag_xy(n, band_h):
    """Tag sits on the cloud's top-right corner (or top-left if that would leave the page)."""
    s = W / float(CROP[2] - CROP[0])
    x0, y0, x1, y1 = CLOUDS[n]
    x = (x1 - CROP[0]) * s
    y = (y0 - CROP[1]) * s
    if x > W - M:
        x = (x0 - CROP[0]) * s
    return int(x), int(y)


def html(band_h):
    t1x, t1y = tag_xy(1, band_h)
    t2x, t2y = tag_xy(2, band_h)
    return u"""<!DOCTYPE html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;700&display=block" rel="stylesheet">
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{width:{W}px;height:{H}px;background:{paper};color:{ink};font-family:Inter,'Segoe UI',sans-serif;
  overflow:hidden;position:relative;-webkit-font-smoothing:antialiased}}
.cap{{font-size:18px;font-weight:700;letter-spacing:.16em;text-transform:uppercase}}
.m{{position:absolute;left:{M}px;right:{M}px}}
h1{{font-size:84px;line-height:.98;font-weight:700;letter-spacing:-.035em}}
.body{{font-size:28px;line-height:1.42;font-weight:400}}
.grey{{color:{grey}}} .acc{{color:{acc}}}
.band{{position:absolute;left:0;width:{W}px;top:{band_top}px;height:{band_h}px;
  border-top:1px solid {rule};border-bottom:1px solid {rule}}}
.band img{{display:block;width:{W}px;height:{band_h}px}}
.tag{{position:absolute;width:40px;height:40px;border-radius:50%;background:{acc};color:{paper};
  font-size:18px;font-weight:700;display:flex;align-items:center;justify-content:center;
  transform:translate(-50%,-50%);box-shadow:0 0 0 5px {paper}}}
.row{{display:flex;align-items:center;gap:22px}}
.num{{width:40px;height:40px;border-radius:50%;border:2px solid {acc};color:{acc};font-size:18px;font-weight:700;
  display:flex;align-items:center;justify-content:center;flex:none}}
.rule{{height:1px;background:{rule}}}
</style></head><body>
<div class="m cap acc" style="top:{M}px">For Revit teams</div>
<div class="m" style="top:{h1_top}px"><h1>Your contractor<br>isn&rsquo;t a detective.</h1></div>
<div class="m body grey" style="top:{sub_top}px;right:150px">IssueLog finds every change since your last issue. It clouds each one and writes the change log for you.</div>
<div class="m cap grey" style="top:{lab_top}px;display:flex;justify-content:space-between">
  <span>Sheet A104 &middot; today</span><span class="acc">Clouded by IssueLog</span></div>
<div class="band"><img src="hero_v2.png"></div>
<div class="tag" style="left:{t1x}px;top:{t1y_abs}px">1</div>
<div class="tag" style="left:{t2x}px;top:{t2y_abs}px">2</div>
<div class="m" style="top:{log_top}px">
  <div class="row body"><div class="num">1</div><div>Door S14 moved 600 mm north. Room S1 renamed.</div></div>
  <div class="row body" style="margin-top:14px"><div class="num">2</div><div>Window 87 removed.</div></div>
</div>
<div class="m rule" style="top:{rule_top}px"></div>
<div class="m body" style="top:{proof_top}px">Tested on Autodesk&rsquo;s Snowdon Towers: <b class="acc">9 of 9</b> edits found,
<b class="acc">80</b> clouds placed, <b class="acc">0</b> drawn by hand.</div>
<div class="m" style="bottom:{M}px;display:flex;justify-content:space-between;align-items:baseline">
  <div class="body" style="font-weight:700;letter-spacing:-.01em">Issue<span class="acc">Log</span></div>
  <div class="cap grey">Revit add-in &middot; 2023 &amp; 2024</div></div>
</body></html>""".format(
        W=W, H=H, M=M, paper=hexc(PAPER), ink=hexc(INK), grey=hexc(GREY), rule=hexc(RULE), acc=hexc(ACCENT),
        h1_top=M + 40, sub_top=M + 40 + 180, lab_top=M + 40 + 180 + 112, band_top=BAND_TOP, band_h=band_h,
        t1x=t1x, t1y_abs=BAND_TOP + t1y, t2x=t2x, t2y_abs=BAND_TOP + t2y,
        log_top=BAND_TOP + band_h + 44, rule_top=BAND_TOP + band_h + 44 + 128,
        proof_top=BAND_TOP + band_h + 44 + 128 + 26)


BAND_TOP = M + 40 + 180 + 112 + 44

if __name__ == "__main__":
    bh = drawing()
    hp = os.path.join(OUT, "post_v2.html")
    with open(hp, "w", encoding="utf-8") as f:
        f.write(html(bh))
    png = os.path.join(OUT, "post_v2.png")
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    "--virtual-time-budget=8000", "--window-size=%d,%d" % (W, H), "--screenshot=" + png,
                    "file:///" + hp.replace("\\", "/")], check=True, capture_output=True, timeout=120)
    pix = pymupdf.Pixmap(png)
    pymupdf.Pixmap(pix, 400, 500, None).save(os.path.join(OUT, "post_v2_phone.png"))
    print(png, "band", bh)
