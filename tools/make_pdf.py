"""Turn content.json into a branded 1-2 page PDF (Letter) for Google Drive.

Usage:  python tools/make_pdf.py <slug | path/to/content.json>
Needs:  charts from make_charts.py (and images from generate_image.py, if any).
Output: <issue dir>/<slug>.pdf  and  <issue dir>/pdf_upload.json (args for the Drive upload)
Renders tools/templates/newsletter_pdf.html.j2 and prints it with headless Microsoft Edge.
If the result is over 2 pages it retries in compact mode (no header or section illustrations,
smaller type); if still over 2 it fails: cut copy.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pypdf import PdfReader

from _common import ROOT
from newsletter_schema import ChartVisual, issue_dir, load_content
from publication import load_publication
from render_newsletter import build_refs, email_logo, find_image, ref_no
from style import load_style

TEMPLATES = Path(__file__).parent / "templates"
EDGE_CANDIDATES = [
    os.getenv("EDGE_PATH", ""),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    shutil.which("msedge") or "", shutil.which("chrome") or "", shutil.which("google-chrome") or "",
]
MAX_PAGES = 2


def find_browser() -> str:
    for p in EDGE_CANDIDATES:
        if p and Path(p).exists():
            return p
    raise SystemExit("No Edge/Chrome found for PDF printing. Set EDGE_PATH in .env.")


def uri(p: Path) -> str:
    return p.resolve().as_uri()


def build_html(c, idir: Path, compact: bool) -> str:
    style = load_style()
    pub = load_publication(c.publication)
    img_dir = idir / "img"
    img_dir.mkdir(parents=True, exist_ok=True)
    logo = email_logo(ROOT / style["logos"]["full"], img_dir / "logo_full.png", 400)
    word = email_logo(ROOT / style["logos"]["wordmark"], img_dir / "wordmark.png", 300)
    refs, num = build_refs(c)
    header = next((v for v in c.images() if v.role == "header"), None)
    header_file = find_image(img_dir, header.id) if header else None
    sections = []
    for sec in c.sections:
        v = c.visual(sec.visual_id) if sec.visual_id else None
        f = find_image(img_dir, v.id) if v else None
        if v and not isinstance(v, ChartVisual) and compact:
            f = None  # compact: drop section illustrations, keep charts
        sections.append({"heading": sec.heading, "body_html": sec.pdf_body_html or sec.body_html, "my_take": sec.my_take,
                         "img": uri(f) if f else None,
                         "ref": ref_no(v, num) if isinstance(v, ChartVisual) else None})
    stats = [{"value": s.value, "label": s.label, "context": s.context, "ref": ref_no(s, num)} for s in c.stats]
    cdict = c.model_dump()
    try:
        cdict["date_display"] = date.fromisoformat(c.date).strftime("%B %d, %Y").replace(" 0", " ")
    except ValueError:
        cdict["date_display"] = c.date
    fonts = {k: uri(ROOT / style["fonts"][k]["file"]) for k in ("headline", "body", "body_bold")}
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True, undefined=StrictUndefined)
    return env.get_template("newsletter_pdf.html.j2").render(
        c=cdict, style=style, pub=pub, compact=compact, fonts=fonts, refs=refs, stats=stats,
        sections=sections, header_src=uri(header_file) if header_file else None,
        img={"logo_full": uri(logo), "wordmark": uri(word)},
    )


def print_pdf(browser: str, html_path: Path, pdf_path: Path):
    if pdf_path.exists():
        pdf_path.unlink()
    cmd = [browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
           "--run-all-compositor-stages-before-draw", "--virtual-time-budget=8000",
           "--allow-file-access-from-files", f"--print-to-pdf={pdf_path}", html_path.resolve().as_uri()]
    subprocess.run(cmd, capture_output=True, timeout=120)
    if not pdf_path.exists():
        raise SystemExit(f"PDF printing failed (no output). Command: {' '.join(cmd)}")


def trim_blank_tail(pdf: Path):
    """Edge sometimes emits an empty trailing page (background only) when content ends
    right at a page edge. Drop trailing pages with no text and no images."""
    from pypdf import PdfWriter
    reader = PdfReader(str(pdf))
    keep = len(reader.pages)
    while keep > 1:
        pg = reader.pages[keep - 1]
        if (pg.extract_text() or "").strip() or len(pg.images):
            break
        keep -= 1
    if keep < len(reader.pages):
        w = PdfWriter()
        for pg in reader.pages[:keep]:
            w.add_page(pg)
        with open(pdf, "wb") as f:
            w.write(f)
        print(f"  dropped {len(reader.pages) - keep} blank trailing page(s)")


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    c = load_content(sys.argv[1])
    idir = issue_dir(sys.argv[1])
    slug = idir.name
    pub = load_publication(c.publication)
    browser = find_browser()
    missing = [ch.id for ch in c.charts() if not (idir / "img" / f"{ch.id}.png").exists()]
    if missing:
        raise SystemExit(f"Charts missing ({missing}); run make_charts.py first.")

    pdf = idir / f"{slug}.pdf"
    html_path = idir / "pdf_source.html"
    def attempt(compact: bool):
        html_path.write_text(build_html(c, idir, compact), encoding="utf-8")
        print_pdf(browser, html_path, pdf)
        trim_blank_tail(pdf)
        reader = PdfReader(str(pdf))
        n = len(reader.pages)
        tail = len((reader.pages[-1].extract_text() or "").strip())
        print(f"{'compact' if compact else 'standard'} layout: {n} page(s), last page {tail} chars")
        return n, tail

    pages, tail = attempt(False)
    # Over the limit, or a near-empty last page (only a footer spilled): try compact.
    if pages > MAX_PAGES or (pages > 1 and tail < 250):
        std_pages = pages
        pages, _ = attempt(True)
        if pages >= std_pages and std_pages <= MAX_PAGES:  # compact didn't help: keep standard
            pages, _ = attempt(False)
    if pages > MAX_PAGES:
        raise SystemExit(f"PDF is {pages} pages even in compact mode (max {MAX_PAGES}). Cut copy and re-run.")

    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    upload = {
        "title": f"{pub.name} - {c.title} ({c.date}).pdf",
        "content_ref": f"sha256:{digest}:{pdf.resolve().as_posix()}",
        "contentMimeType": "application/pdf",
        "disableConversionToGoogleType": True,
        "drive_folder_path": pub.delivery.drive_folder_path,
        "drive_folder_env": pub.delivery.drive_folder_env,
        "pages": pages,
        "size_kb": round(pdf.stat().st_size / 1024, 1),
    }
    (idir / "pdf_upload.json").write_text(json.dumps(upload, indent=2), encoding="utf-8")
    print(f"PDF {pdf} ({pages} page(s), {upload['size_kb']} KB)")


if __name__ == "__main__":
    main()
