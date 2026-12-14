"""Render content.json + images into the branded newsletter.

Usage: python tools/render_newsletter.py <slug | path/to/content.json>
Writes to the issue dir:
  preview.html      images as relative file paths; open in a browser
  email.html        CSS inlined, images as cid:<id> (for the Gmail draft)
  email.txt         plain-text alternative
  attachments.json  inline images for the Gmail draft, in order: [{cid: attN, content_ref, filename, mimeType, inline}]
Run make_charts.py (and generate_image.py, if the issue has images) first.
"""
import hashlib
import html
import json
import re
import sys
import warnings
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from PIL import Image

from _common import ROOT
from newsletter_schema import ChartVisual, Content, ImageVisual, issue_dir, load_content
from publication import load_publication
from style import load_style

TEMPLATES = Path(__file__).parent / "templates"


def email_logo(src: Path, out: Path, width: int) -> Path:
    """Resize a brand PNG for email (2x the display width), keeping transparency."""
    im = Image.open(src).convert("RGBA")
    h = round(im.height * width / im.width)
    im = im.resize((width, h), Image.LANCZOS)
    bbox = im.getchannel("A").getbbox()  # trim transparent margins
    if bbox:
        im = im.crop(bbox)
    im.save(out, optimize=True)
    return out


def find_image(img_dir: Path, vid: str):
    for ext in (".jpg", ".png"):
        p = img_dir / f"{vid}{ext}"
        if p.exists():
            return p
    return None


def build_refs(c: Content):
    refs, num = [], {}
    for s in c.sources:
        num[("source", s.id)] = len(refs) + 1
        refs.append({"n": len(refs) + 1, "kind": "source", "item": s})
    for m in c.methods:
        num[("method", m.id)] = len(refs) + 1
        refs.append({"n": len(refs) + 1, "kind": "method", "item": m})
    return refs, num


def ref_no(item, num):
    if item.source_type == "primary":
        return num[("source", item.source_ref)]
    return num[("method", item.method_ref)]


def stat_rows(stats):
    per = 2 if len(stats) == 4 else 3
    return [stats[i:i + per] for i in range(0, len(stats), per)]


def to_text(c: Content, refs, num) -> str:
    def strip(h):
        h = re.sub(r"<li[^>]*>", "\n  - ", h)
        h = re.sub(r"</p>|</ul>|</ol>|<br\s*/?>", "\n", h)
        return html.unescape(re.sub(r"<[^>]+>", "", h)).strip()

    out = [c.title.upper(), c.subtitle, "", strip(c.intro)]
    if c.format == "lesson" and c.learned_html:
        out += ["", "WHAT I LEARNED", strip(c.learned_html)]
    out += ["", "TL;DR"]
    out += [f"  - {t}" for t in c.tldr]
    if c.stats:
        out += ["", "BY THE NUMBERS"]
        out += [f"  - {s.value}: {s.label}. {s.context} [{ref_no(s, num)}]" for s in c.stats]
    if c.format == "lesson":
        out += ["", "WHAT THE DATA SAYS"]
    for sec in c.sections:
        out += ["", sec.heading.upper(), strip(sec.body_html)]
        v = c.visual(sec.visual_id) if sec.visual_id else None
        if isinstance(v, ChartVisual):
            out.append(f"[Chart: {v.alt} [{ref_no(v, num)}]]")
        if sec.my_take:
            out.append(f"MY TAKE: {sec.my_take}")
    if c.format == "lesson" and c.action:
        out += ["", "YOUR ONE ACTION THIS WEEK", c.action]
    if c.takeaways:
        out += ["", "YOUR MOVES (MY TAKE)"] + [f"  {i}. {t}" for i, t in enumerate(c.takeaways, 1)]
    cta = c.cta or load_publication(c.publication).cta
    if cta:
        out += ["", f"{cta.text}: {cta.url}"]
    out += ["", "SOURCES AND METHODS"]
    for r in refs:
        it = r["item"]
        if r["kind"] == "source":
            out.append(f"[{r['n']}] {it.publisher}, {it.title}. {it.url} (accessed {it.accessed})")
        else:
            out.append(f"[{r['n']}] Our analysis: {it.description} Data: {it.data_source}; query \"{it.query}\"; "
                       f"{it.n_used} postings used, {it.n_excluded} excluded; posted {it.date_range}.")
    out += ["", 'Text marked "My take" is opinion; everything else is sourced.', load_style()["brand"]["tagline"]]
    return "\n".join(out).replace("\n\n\n", "\n\n")


def render(c: Content, idir: Path, img_files: dict, preview: bool, refs, num,
           template: str = "newsletter.html.j2", extra: dict = None) -> str:
    style = load_style()

    def src(key):
        p = img_files.get(key)
        if not p:
            return None
        return f"img/{p.name}" if preview else f"cid:{key}"

    img = {k: {"src": src(k)} for k in ("logo_full", "wordmark") if k in img_files}
    header = next((v for v in c.images() if v.role == "header"), None)
    header_ctx = {"id": header.id, "alt": header.alt, "src": src(header.id)} if header else None
    sections = []
    for sec in c.sections:
        v = c.visual(sec.visual_id) if sec.visual_id else None
        vctx = None
        if v:
            vctx = {"id": v.id, "alt": v.alt, "src": src(v.id),
                    "ref": ref_no(v, num) if isinstance(v, ChartVisual) else None}
        sections.append({"heading": sec.heading, "body_html": sec.body_html, "visual": vctx, "my_take": sec.my_take})
    stats = [{"value": s.value, "label": s.label, "context": s.context, "ref": ref_no(s, num)} for s in c.stats]

    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True, undefined=StrictUndefined)
    cdict = c.model_dump()
    try:
        cdict["date_display"] = date.fromisoformat(c.date).strftime("%B %d, %Y").replace(" 0", " ")
    except ValueError:
        cdict["date_display"] = c.date
    cdict["cta"] = c.cta
    pub = load_publication(c.publication)
    return env.get_template(template).render(
        c=cdict, style=style, pub=pub, img=img, header=header_ctx, sections=sections,
        stat_rows=stat_rows(stats), refs=refs, preview=preview, **(extra or {}),
    )


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    c = load_content(sys.argv[1])
    idir = issue_dir(sys.argv[1])
    img_dir = idir / "img"
    img_dir.mkdir(parents=True, exist_ok=True)
    style = load_style()

    img_files = {
        "logo_full": email_logo(ROOT / style["logos"]["full"], img_dir / "logo_full.png", 400),
        "wordmark": email_logo(ROOT / style["logos"]["wordmark"], img_dir / "wordmark.png", 300),
    }
    problems = []
    for v in c.visuals:
        p = find_image(img_dir, v.id)
        if p:
            img_files[v.id] = p
        else:
            hint = "run make_charts.py" if isinstance(v, ChartVisual) else "run generate_image.py"
            problems.append(f"missing image for visual '{v.id}' ({hint}); left out of email.html")

    refs, num = build_refs(c)
    (idir / "preview.html").write_text(render(c, idir, img_files, True, refs, num), encoding="utf-8")

    raw = render(c, idir, img_files, False, refs, num)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import logging

        logging.getLogger("CSSUTILS").setLevel(logging.CRITICAL)
        from premailer import Premailer

        inlined = Premailer(raw, keep_style_tags=True, strip_important=False, disable_validation=True,
                            cssutils_logging_level=logging.CRITICAL).transform()
    # Gmail connector rule: inline images are cid:attN, N = zero-based index in attachments[].
    keys = []
    for k in re.findall(r'src="cid:([^"]+)"', inlined):
        if k not in keys:
            keys.append(k)
    attachments = []
    for n, key in enumerate(keys):
        inlined = inlined.replace(f'src="cid:{key}"', f'src="cid:att{n}"')
        p = img_files[key]
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        attachments.append({
            "cid": f"att{n}", "visual": key, "path": str(p), "filename": p.name,
            "mimeType": "image/jpeg" if p.suffix == ".jpg" else "image/png", "inline": True,
            "content_ref": f"sha256:{digest}:{p.resolve().as_posix()}",
        })
    (idir / "email.html").write_text(inlined, encoding="utf-8")
    (idir / "email.txt").write_text(to_text(c, refs, num), encoding="utf-8")
    (idir / "attachments.json").write_text(json.dumps(attachments, indent=2), encoding="utf-8")

    html_kb = len(inlined.encode("utf-8")) / 1024
    img_mb = sum(Path(a["path"]).stat().st_size for a in attachments) / 1024 / 1024
    print(f"preview.html  {idir / 'preview.html'}")
    print(f"email.html    {html_kb:.1f} KB  ({len(attachments)} inline images, {img_mb:.2f} MB)")
    if html_kb > style["email"]["max_html_kb"]:
        problems.append(f"email.html is {html_kb:.0f} KB; Gmail clips messages over ~102 KB")
    if img_mb > style["email"]["max_images_mb"]:
        problems.append(f"inline images total {img_mb:.1f} MB (> {style['email']['max_images_mb']} MB)")
    for p in problems:
        print(f"WARNING: {p}")


if __name__ == "__main__":
    main()
