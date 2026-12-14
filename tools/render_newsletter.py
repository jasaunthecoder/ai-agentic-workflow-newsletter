"""Render content.json + images into the branded newsletter.

Usage: python tools/render_newsletter.py <slug | path/to/content.json>
Writes to the issue dir:
  preview.html      images as relative file paths; open in a browser
  email.html        CSS inlined, images as cid:attN (for the Gmail draft)
  email.txt         plain-text alternative
  sources.md        sources and methods (kept out of the email body; also in the PDF)
  attachments.json  inline images for the Gmail draft, in cid order: [{cid, visual, slot, filename, content_ref, ...}]
Run make_charts.py (and generate_image.py, if the issue has section images) first.

Image placement (Run C fix): the template puts each image in a named slot (data-slot="header" for the
logo, data-slot="visual:<id>" inside its section's data-section block). The renderer maps cid:<id> to
cid:attN by id and then check_slots() re-reads email.html and fails if the header slot isn't the logo,
an image sits outside its own section, or an attachment is missing, unused or used twice.
review_gate.py runs the same check before delivery.

Optional header background: an image visual with role "header_bg" is cropped to the band's shape and
covered with navy (layout.header_bg_overlay, ~75%) here, then used as the band's background
(background= attribute + CSS, bgcolor navy as the fallback). The logo, headline and kicker stay live
on top. Only when the publication sets email_header_background: true; Gmail strips it, so by default
the image is darkened here for the PDF only and the email band is plain navy. The slot check requires it to appear only as the header band's background.
"""
import hashlib
import html
import json
import re
import sys
import warnings
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from PIL import Image

from _common import ROOT
from newsletter_schema import ChartVisual, Content, issue_dir, load_content
from publication import load_publication
from style import load_style

TEMPLATES = Path(__file__).parent / "templates"
LOGO_KEY = "logo"
BG_SLOT = "header_bg"


def _lum(rgb) -> float:
    def ch(v):
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(x) for x in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _hex(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def darken_header_bg(src: Path, out: Path, ov: dict, text_colors: list[str]) -> dict:
    """Crop the generated image to the band's shape (keep the lower part, where the scene is),
    cover it with navy at ov['opacity'] and save a JPEG. Returns the worst-case text contrast."""
    w, h = ov["width_px"], ov["height_px"]
    im = Image.open(src).convert("RGB")
    scale = max(w / im.width, h / im.height)
    im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    left = (im.width - w) // 2
    top = round((im.height - h) * 0.7)
    im = im.crop((left, top, left + w, top + h))
    im = Image.blend(im, Image.new("RGB", im.size, _hex(ov["color"])), ov["opacity"])
    im.save(out, "JPEG", quality=80, optimize=True, progressive=True)
    raw = im.resize((w // 4, h // 4)).tobytes()
    lums = [_lum(raw[i:i + 3]) for i in range(0, len(raw), 3)]
    worst_bg = max(lums)
    contrast = {c: round((_lum(_hex(c)) + 0.05) / (worst_bg + 0.05), 2) for c in text_colors}
    return {"path": out, "min_contrast": contrast}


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


def section_slot(i: int) -> str:
    return f"sec{i + 1}"


def date_display(c: Content) -> str:
    try:
        return date.fromisoformat(c.date).strftime("%B %d, %Y").replace(" 0", " ")
    except ValueError:
        return c.date


def kicker(c: Content, style: dict, pub) -> str:
    return style["layout"]["kicker"].format(newsletter=style["brand"]["newsletter_name"],
                                            topic_label=pub.topic_label or pub.name, date=date_display(c))


def chart_source(v: ChartVisual, c: Content, pub) -> dict:
    """Caption under a chart: the source, linked."""
    if v.source_type == "primary":
        s = next(s for s in c.sources if s.id == v.source_ref)
        return {"prefix": "Source:", "text": s.publisher, "url": s.url}
    m = next(m for m in c.methods if m.id == v.method_ref)
    return {"prefix": "Source:", "text": f"our analysis of {m.n_used} postings", "url": pub.methods_url}


# ---------------------------------------------------------------- plain text + sources.md

def html_to_text(h: str) -> str:
    h = re.sub(r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>', lambda m: f"{m.group(2)} ({m.group(1)})", h, flags=re.S)
    h = re.sub(r"<li[^>]*>", "\n  - ", h)
    h = re.sub(r"</p>|</ul>|</ol>|<br\s*/?>", "\n", h)
    return html.unescape(re.sub(r"<[^>]+>", "", h)).strip()


def to_text(c: Content, pub, style) -> str:
    out = [kicker(c, style, pub), "", c.title.upper()]
    if c.subtitle:
        out.append(c.subtitle)
    out += ["", html_to_text(c.intro)]
    if c.format == "lesson" and c.learned_html:
        out += ["", "WHAT I LEARNED", html_to_text(c.learned_html)]
    if c.format == "lesson" and c.tldr:
        out += ["", "TL;DR"] + [f"  - {t}" for t in c.tldr]
    if c.in_this_issue:
        out += ["", "IN THIS ISSUE"] + [f"  {i}. {t}" for i, t in enumerate(c.in_this_issue, 1)]
    if c.format == "lesson":
        out += ["", "WHAT THE DATA SAYS"] + [f"  - {s.value}: {s.label}. {s.context}" for s in c.stats]
    for sec in c.sections:
        out += ["", sec.heading.upper()]
        if sec.my_take:
            out.append(f"MY TAKE: {sec.my_take}")
        out.append(html_to_text(sec.body_html))
        v = c.visual(sec.visual_id) if sec.visual_id else None
        if isinstance(v, ChartVisual):
            src = chart_source(v, c, pub)
            out.append(f"[Chart: {v.alt} {src['prefix']} {src['text']} ({src['url']})]")
    if c.format == "lesson" and c.action:
        out += ["", "YOUR ONE ACTION THIS WEEK", c.action]
    if c.takeaways:
        out += ["", "YOUR MOVES (MY TAKE)"] + [f"  {i}. {t}" for i, t in enumerate(c.takeaways, 1)]
    cta = c.cta or pub.cta
    if cta:
        out += ["", f"{cta.text}: {cta.url}"]
    if pub.sign_off:
        out += ["", pub.sign_off]
    out += ["", "---", f"How we got these numbers: {pub.methods_url}",
            'Text marked "My take" is opinion; everything else is sourced.',
            f"{style['brand']['newsletter_name']} · {style['brand']['tagline']}",
            f"Unsubscribe: {pub.unsubscribe_url}"]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


def to_sources_md(c: Content, refs) -> str:
    out = [f"# Sources and methods: {c.title}", "", f"Issue date: {c.date}", ""]
    for r in refs:
        it = r["item"]
        if r["kind"] == "source":
            out.append(f"{r['n']}. {it.publisher}, [{it.title}]({it.url}) (accessed {it.accessed}).")
        else:
            out.append(f"{r['n']}. **Our analysis:** {it.description} Data: {it.data_source}; query \"{it.query}\"; "
                       f"{it.n_used} postings used, {it.n_excluded} excluded; posted {it.date_range}. "
                       "A snapshot of collected postings, not a national estimate.")
    out += ["", 'Every statistic comes from a primary source or from our own count described above. '
            'Text marked "My take" is opinion; everything else is sourced.']
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- render

def render(c: Content, img_files: dict, preview: bool, template: str = "newsletter.html.j2") -> str:
    style = load_style()
    pub = load_publication(c.publication)

    def src(key):
        p = img_files.get(key)
        if not p:
            return None
        return f"img/{p.name}" if preview else f"cid:{key}"

    img = {LOGO_KEY: {"src": src(LOGO_KEY)}} if LOGO_KEY in img_files else {}
    bg = c.header_bg()
    if bg and bg.id in img_files and pub.email_header_background:
        img[BG_SLOT] = {"src": src(bg.id)}
    sections = []
    for i, sec in enumerate(c.sections):
        v = c.visual(sec.visual_id) if sec.visual_id else None
        vctx = None
        if v:
            vctx = {"id": v.id, "alt": v.alt, "src": src(v.id),
                    "source": chart_source(v, c, pub) if isinstance(v, ChartVisual) else None}
        sections.append({"slot": section_slot(i), "heading": sec.heading, "body_html": sec.body_html,
                         "visual": vctx, "my_take": sec.my_take})
    stats = [{"value": s.value, "label": s.label, "context": s.context} for s in c.stats]
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True, undefined=StrictUndefined)
    cdict = c.model_dump()
    cdict["cta"] = c.cta
    return env.get_template(template).render(
        c=cdict, style=style, pub=pub, img=img, sections=sections, stats=stats,
        kicker=kicker(c, style, pub), preview=preview,
    )


# ---------------------------------------------------------------- slot check

class _SlotParser(HTMLParser):
    """Records each <img> with its data-slot, src, and the data-section / data-band it sits in,
    plus every element that uses a cid image as its background."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.imgs, self.bgs = [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "img":
            where = [x for x in self.stack if x]
            self.imgs.append({"slot": a.get("data-slot"), "src": a.get("src", ""), "in": where[-1] if where else None})
            return
        bg_cids = set(re.findall(r"cid:(att\d+)", a.get("background") or ""))
        bg_cids |= set(re.findall(r"url\(\s*['\"]?cid:(att\d+)", a.get("style") or ""))
        if bg_cids:
            self.bgs.append({"tag": tag, "band": a.get("data-band"), "cids": bg_cids,
                             "bgcolor": a.get("bgcolor")})
        if tag in ("td", "table", "tr", "div"):
            mark = None
            if a.get("data-section"):
                mark = f"section:{a['data-section']}"
            elif a.get("data-band"):
                mark = f"band:{a['data-band']}"
            self.stack.append(mark)

    def handle_endtag(self, tag):
        if tag in ("td", "table", "tr", "div") and self.stack:
            self.stack.pop()


def check_slots(email_html: str, attachments: list, c: Content) -> list[str]:
    """Problems with image placement in email.html (empty list = OK)."""
    problems = []
    by_cid = {a["cid"]: a for a in attachments}
    expected_section = {sec.visual_id: section_slot(i) for i, sec in enumerate(c.sections) if sec.visual_id}
    p = _SlotParser()
    p.feed(email_html)
    used = []
    for im in p.imgs:
        m = re.fullmatch(r"cid:(att\d+)", im["src"] or "")
        if not m:
            problems.append(f"image with src '{im['src'][:40]}' is not an inline cid:attN (Gmail strips it)")
            continue
        att = by_cid.get(m.group(1))
        if not att:
            problems.append(f"{m.group(1)} has no entry in attachments.json")
            continue
        used.append(att["cid"])
        if im["slot"] == "header":
            if att["visual"] != LOGO_KEY:
                problems.append(f"header slot holds '{att['visual']}', not the logo")
            if im["in"] != "band:header":
                problems.append("logo is not inside the header band")
        elif im["slot"] and im["slot"].startswith("visual:"):
            vid = im["slot"].split(":", 1)[1]
            if att["visual"] != vid:
                problems.append(f"slot for '{vid}' holds '{att['visual']}'")
            want = expected_section.get(vid)
            if im["in"] != f"section:{want}":
                problems.append(f"'{vid}' sits in {im['in'] or 'no section'}, not in its own section ({want})")
        else:
            problems.append(f"image '{att['visual']}' has no data-slot")
    if email_html.count("<h1") != 1:
        problems.append(f"headline must appear once (in the header band); found {email_html.count('<h1')} <h1> tags")
    for b in p.bgs:
        for cid in b["cids"]:
            att = by_cid.get(cid)
            if not att:
                problems.append(f"background {cid} has no entry in attachments.json")
                continue
            used.append(cid)
            if att["slot"] != BG_SLOT:
                problems.append(f"'{att['visual']}' is used as a background; only the header_bg image may be")
            if b["band"] != "header":
                problems.append(f"header background sits on <{b['tag']}> outside the header band")
            if not b["bgcolor"]:
                problems.append("header background has no bgcolor fallback")
        if len(b["cids"]) > 1:
            problems.append(f"header band background points at different images: {sorted(b['cids'])}")
    for a in attachments:
        if a["slot"] == BG_SLOT and any(im["src"] == f"cid:{a['cid']}" for im in p.imgs):
            problems.append("header_bg image is used as an <img>; it may only be the band background")
    headers = [im for im in p.imgs if im["slot"] == "header"]
    if len(headers) != 1:
        problems.append(f"header band must hold exactly one image (the logo); found {len(headers)}")
    for a in attachments:
        n = used.count(a["cid"])
        if n != 1:
            problems.append(f"attachment {a['cid']} ({a['visual']}) is used {n} times in email.html (must be 1)")
    if [a["cid"] for a in attachments] != [f"att{i}" for i in range(len(attachments))]:
        problems.append("attachments.json is not in att0..attN order")
    return problems


# ---------------------------------------------------------------- main

def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    c = load_content(sys.argv[1])
    idir = issue_dir(sys.argv[1])
    img_dir = idir / "img"
    img_dir.mkdir(parents=True, exist_ok=True)
    style = load_style()
    pub = load_publication(c.publication)

    logo_px = style["layout"]["logo_width_px"] * 2
    img_files = {LOGO_KEY: email_logo(ROOT / style["logos"]["full"], img_dir / f"{LOGO_KEY}.png", logo_px)}
    problems = []
    bg = c.header_bg()
    for v in c.visuals:
        p = find_image(img_dir, v.id)
        if p and bg and v.id == bg.id:
            C = style["colors"]
            res = darken_header_bg(p, img_dir / f"{v.id}_dark.jpg", style["layout"]["header_bg_overlay"],
                                   [C["header_text"], C["highlight"]])
            img_files[v.id] = res["path"]
            print(f"header_bg     darkened -> {res['path'].name}; worst-case contrast "
                  + ", ".join(f"{k} {r}:1" for k, r in res["min_contrast"].items()))
            low = {k: r for k, r in res["min_contrast"].items() if r < 4.5}
            if low:
                problems.append(f"header text contrast below 4.5:1 on the darkened background: {low}; raise the overlay")
        elif p:
            img_files[v.id] = p
        else:
            hint = "run make_charts.py" if isinstance(v, ChartVisual) else "run generate_image.py"
            problems.append(f"missing image for visual '{v.id}' ({hint}); left out of email.html")

    refs, _ = build_refs(c)
    (idir / "preview.html").write_text(render(c, img_files, True), encoding="utf-8")

    raw = render(c, img_files, False)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import logging

        logging.getLogger("CSSUTILS").setLevel(logging.CRITICAL)
        from premailer import Premailer

        inlined = Premailer(raw, keep_style_tags=True, strip_important=False, disable_validation=True,
                            cssutils_logging_level=logging.CRITICAL).transform()
    # Gmail connector rule: inline images are cid:attN, N = zero-based index in attachments[].
    # Map by id: each cid:<visual id> becomes one attN, and the attachment records which id it is.
    # The header background is referenced from background="..." and CSS url(...), not just src="...".
    cid_ref = re.compile(r"cid:([A-Za-z_][\w-]*)(?=[\"')])")
    keys = []
    for k in cid_ref.findall(inlined):
        if k not in keys and not re.fullmatch(r"att\d+", k):
            keys.append(k)
    inlined = cid_ref.sub(lambda m: f"cid:att{keys.index(m.group(1))}" if m.group(1) in keys else m.group(0), inlined)
    attachments = []
    for n, key in enumerate(keys):
        p = img_files[key]
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        if key == LOGO_KEY:
            slot = "header"
        elif bg and key == bg.id:
            slot = BG_SLOT
        else:
            slot = f"visual:{key}"
        attachments.append({
            "cid": f"att{n}", "visual": key, "slot": slot, "path": str(p), "filename": p.name,
            "mimeType": "image/jpeg" if p.suffix == ".jpg" else "image/png", "inline": True,
            "content_ref": f"sha256:{digest}:{p.resolve().as_posix()}",
        })
    slot_problems = check_slots(inlined, attachments, c)

    (idir / "email.html").write_text(inlined, encoding="utf-8")
    (idir / "email.txt").write_text(to_text(c, pub, style), encoding="utf-8")
    (idir / "sources.md").write_text(to_sources_md(c, refs), encoding="utf-8")
    (idir / "attachments.json").write_text(json.dumps(attachments, indent=2), encoding="utf-8")

    html_kb = len(inlined.encode("utf-8")) / 1024
    img_mb = sum(Path(a["path"]).stat().st_size for a in attachments) / 1024 / 1024
    print(f"preview.html  {idir / 'preview.html'}")
    print(f"email.html    {html_kb:.1f} KB  ({len(attachments)} inline images, {img_mb:.2f} MB)")
    for a in attachments:
        print(f"  {a['cid']} -> {a['slot']:<28} {a['filename']}")
    if html_kb > style["email"]["max_html_kb"]:
        problems.append(f"email.html is {html_kb:.0f} KB; Gmail clips messages over ~102 KB")
    if img_mb > style["email"]["max_images_mb"]:
        problems.append(f"inline images total {img_mb:.1f} MB (> {style['email']['max_images_mb']} MB)")
    for p in problems:
        print(f"WARNING: {p}")
    if slot_problems:
        print("SLOT CHECK: FAILED")
        for p in slot_problems:
            print(f"  - {p}")
        sys.exit(1)
    print("SLOT CHECK: OK (logo in header band" + ("; background only behind the header band" if any(a["slot"] == BG_SLOT for a in attachments) else "")
          + "; every image in its own section)")


if __name__ == "__main__":
    main()
