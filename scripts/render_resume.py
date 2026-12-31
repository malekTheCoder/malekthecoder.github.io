#!/usr/bin/env python3
"""Render assets/Malek_Swilam_Resume.pdf to one SVG per page, plus the link map.

The resume page shows these images rather than embedding the PDF itself. Mobile Safari and
Firefox render an embedded <object> PDF badly or not at all, and even where it works you get
the browser's viewer chrome instead of something that looks like a sheet of paper.

The catch is that rendering to SVG throws away the PDF's link annotations, so every URL on the
resume becomes dead pixels. Their rectangles are read from the PDF's link annotations and written
to links.json and into resume/index.html as percentages of the page; the page overlays a real
anchor on each.

Run this after replacing the PDF:
    python3 scripts/render_resume.py
"""
import html
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
PDF = ROOT / "assets" / "Malek_Swilam_Resume.pdf"
OUT = ROOT / "assets" / "resume"

if not PDF.exists():
    sys.exit(f"no PDF at {PDF}")
for tool in ("pdftocairo", "pdftohtml", "pdfinfo"):
    if not shutil.which(tool):
        sys.exit(f"{tool} not found (brew install poppler)")

pages = int(subprocess.run(["pdfinfo", str(PDF)], capture_output=True, text=True)
            .stdout.split("Pages:")[1].split()[0])

for old in OUT.glob("page-*.svg"):
    old.unlink()

sizes = []
for n in range(1, pages + 1):
    dest = OUT / f"page-{n}.svg"
    subprocess.run(["pdftocairo", "-svg", "-f", str(n), "-l", str(n), str(PDF), str(dest)], check=True)
    head = dest.read_text(errors="ignore")[:400]
    w = re.search(r'width="([\d.]+)', head)
    h = re.search(r'height="([\d.]+)', head)
    sizes.append({"page": n,
                  "w": round(float(w.group(1))) if w else 612,
                  "h": round(float(h.group(1))) if h else 792})
    print(f"  page {n}: {dest.relative_to(ROOT)}  {sizes[-1]['w']}x{sizes[-1]['h']}")

# Link rectangles, read straight from the PDF's own link annotations, so each box sits exactly
# on its text whatever font size the resume uses. (pdftohtml's text boxes drifted off the
# links once the contact line went to a smaller size.) Labels come from pdftohtml when it has
# one for that URL, since an annotation carries no text of its own.
from pypdf import PdfReader

labels = {}
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run(["pdftohtml", "-xml", "-i", "-q", str(PDF), f"{tmp}/out"], check=True)
    xml = pathlib.Path(f"{tmp}/out.xml").read_text(encoding="utf8", errors="ignore")
for a in re.finditer(r'<a href="([^"]+)"[^>]*>(.*?)</a>', xml, re.S):
    labels.setdefault(html.unescape(a.group(1)), html.unescape(re.sub(r"<[^>]+>", "", a.group(2))).strip())

links = {}
for pno, page in enumerate(PdfReader(str(PDF)).pages, 1):
    x0, y0, x1, y1 = (float(v) for v in page.mediabox)
    pw, ph = x1 - x0, y1 - y0
    found = []
    for ref in page.get("/Annots") or []:
        an = ref.get_object()
        uri = (an.get("/A") or {}).get("/URI")
        if an.get("/Subtype") != "/Link" or not uri:
            continue
        l, b, r, t = (float(v) for v in an["/Rect"])
        found.append({
            "href": str(uri),
            "label": labels.get(str(uri)) or str(uri).split(":", 1)[-1].lstrip("/"),
            "left": round((min(l, r) - x0) / pw * 100, 3),
            "top": round((y1 - max(b, t)) / ph * 100, 3),
            "width": round(abs(r - l) / pw * 100, 3),
            "height": round(abs(t - b) / ph * 100, 3),
        })
    if found:
        links[str(pno)] = found
        print(f"  page {pno}: {len(found)} link(s)")

# The resume page carries the anchors in its HTML (so they work before any script runs);
# rewrite that block to match.
PAGE = ROOT / "resume" / "index.html"
if PAGE.exists() and "1" in links:
    def anchor(k):
        ext = "" if k["href"].startswith(("mailto:", "tel:")) else ' target="_blank" rel="noopener"'
        return (f'          <a class="resume-link" href="{html.escape(k["href"])}"{ext} aria-label="{html.escape(k["label"])}" '
                f'style="left:{k["left"]}%;top:{k["top"]}%;width:{k["width"]}%;height:{k["height"]}%"></a>')
    src = PAGE.read_text()
    lines = src.split("\n")
    idx = [i for i, ln in enumerate(lines) if 'class="resume-link"' in ln]
    if idx:
        lines[idx[0]:idx[-1] + 1] = [anchor(k) for k in links["1"]]
        PAGE.write_text("\n".join(lines))
        print(f"  {PAGE.relative_to(ROOT)}: {len(links['1'])} anchor(s) written")

(OUT / "pages.json").write_text(json.dumps(sizes, indent=2) + "\n")
(OUT / "links.json").write_text(json.dumps(links, indent=2) + "\n")
print(f"  {pages} page(s), {sum(len(v) for v in links.values())} link(s) mapped")
