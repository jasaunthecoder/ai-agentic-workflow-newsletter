"""Deterministic privacy scan of an issue before Jasaun's review.

Usage:  python tools/privacy_scan.py <slug | path/to/content.json> [--mode basic|strict]
        (mode defaults to the publication's `privacy` setting)
Output: <issue dir>/privacy_report.json  {status: pass|block, mode, hits[]}
Exit:   0 = pass, 2 = block

basic  : emails, phone numbers, denylisted terms (config/private/privacy_terms.txt)
strict : basic + $ amounts outside sourced stat cards/charts + private-context words
         (leads, clients, goals, job plans...) + name-like capitalised phrases
Terms in config/private/privacy_allowlist.txt are skipped (Jasaun approves those after a
triage review). The denylist always wins over the allowlist.
When this blocks: Quality Checker triages each hit -> privacy_triage.json -> Jasaun decides.
"""
import argparse
import html
import json
import re
import sys
from datetime import datetime, timezone

from _common import ROOT
from newsletter_schema import ChartVisual, Content, issue_dir, load_content
from publication import load_publication

PRIVATE = ROOT / "config" / "private"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)")
DOLLAR = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:[kKmMbB]\b|million|billion|thousand))?")
PRIVATE_WORDS = re.compile(
    r"\b(leads?|clients?|prospects?|customers? list|quota|deal(?:s| flow)?|close rate|revenue target|"
    r"(?:my|our) (?:goals?|targets?|boss|manager)|goals?|interview(?:s|ing|ed)?|job offers?|offer letter|"
    r"resign(?:ed|ing)?|quit(?:ting)?|applying|applied (?:to|for)|job hunt(?:ing)?|job search|"
    r"promotion|raise|notice period|side hustle income)\b",
    re.IGNORECASE,
)
NAME_LIKE = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b")
SENTENCE_STARTERS = {
    "the", "this", "that", "these", "those", "what", "when", "why", "how", "your", "my", "our",
    "in", "on", "at", "for", "and", "but", "if", "it", "we", "i", "a", "an", "every", "most",
    "more", "one", "two", "three", "sample", "pick", "start", "learn", "use", "see", "source",
}


def read_list(name: str) -> list[str]:
    p = PRIVATE / name
    if not p.exists():
        return []
    return [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")]


def plain(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", text or "")).strip()


PROSE = ("intro", "learned_html", "action", "tldr", "in_this_issue", "takeaways", "body_html", "pdf_body_html", "my_take")


def text_fields(c: Content):
    """Yield (field, text, sourced) for every reader-visible string."""
    yield "title", c.title, False
    if c.subject:
        yield "subject", c.subject, False
    yield "subtitle", c.subtitle, False
    yield "preheader", c.preheader, False
    yield "intro", c.intro, False
    if c.learned_html:
        yield "learned_html", c.learned_html, False
    if c.action:
        yield "action", c.action, False
    for i, t in enumerate(c.tldr):
        yield f"tldr[{i}]", t, False
    for i, t in enumerate(c.in_this_issue):
        yield f"in_this_issue[{i}]", t, False
    for i, t in enumerate(c.takeaways):
        yield f"takeaways[{i}]", t, False
    for i, s in enumerate(c.sections):
        yield f"sections[{i}].heading", s.heading, False
        yield f"sections[{i}].body_html", s.body_html, False
        if s.pdf_body_html:
            yield f"sections[{i}].pdf_body_html", s.pdf_body_html, False
        if s.my_take:
            yield f"sections[{i}].my_take", s.my_take, False
    for i, st in enumerate(c.stats):  # stat cards always carry a source/method ref
        for k in ("label", "value", "context"):
            yield f"stats[{i}].{k}", getattr(st, k), True
    for v in c.visuals:
        if isinstance(v, ChartVisual):
            for k in ("title", "subtitle", "alt", "note"):
                yield f"visual[{v.id}].{k}", getattr(v, k), True
            yield f"visual[{v.id}].labels", " ; ".join(v.data.labels), True
        else:
            yield f"visual[{v.id}].alt", v.alt, False
            yield f"visual[{v.id}].prompt", v.prompt, False


def snippet(text: str, start: int, end: int, pad: int = 50) -> str:
    a, b = max(0, start - pad), min(len(text), end + pad)
    return ("..." if a else "") + text[a:b].replace("\n", " ") + ("..." if b < len(text) else "")


def scan(c: Content, mode: str) -> list[dict]:
    deny = read_list("privacy_terms.txt")
    allow = {t.lower() for t in read_list("privacy_allowlist.txt")}
    allow |= {w.lower() for s in c.sources for w in (s.publisher, s.title)}  # cited sources are public
    deny_re = [(t, re.compile(rf"(?<!\w){re.escape(t)}(?!\w)", re.IGNORECASE)) for t in deny]
    hits = []

    def add(term, rule, field, text, m, allowable=True):
        if allowable and term.lower().strip() in allow:
            return
        hits.append({"id": f"h{len(hits) + 1}", "term": term, "rule": rule, "field": field,
                     "context": snippet(text, m.start(), m.end())})

    for field, raw, sourced in text_fields(c):
        text = plain(raw)
        if not text:
            continue
        for t, rx in deny_re:  # denylist always wins
            for m in rx.finditer(text):
                add(m.group(0), "denylist", field, text, m, allowable=False)
        for m in EMAIL.finditer(text):
            add(m.group(0), "email", field, text, m)
        for m in PHONE.finditer(text):
            add(m.group(0), "phone", field, text, m)
        if mode == "strict":
            if not sourced:
                for m in DOLLAR.finditer(text):
                    add(m.group(0), "dollar outside sourced stat/chart", field, text, m)
                prose = any(k in field for k in PROSE)  # headings/titles are Title Case by design
                for m in (NAME_LIKE.finditer(text) if prose else ()):
                    words = m.group(1).split()
                    if words[0].lower() in SENTENCE_STARTERS:
                        words = words[1:]
                    if len(words) >= 2:
                        add(" ".join(words), "name-like phrase", field, text, m)
            for m in PRIVATE_WORDS.finditer(text):
                add(m.group(0), "private-context word", field, text, m)
    return hits


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slug")
    ap.add_argument("--mode", choices=["basic", "strict"])
    args = ap.parse_args()
    c = load_content(args.slug)
    mode = args.mode or load_publication(c.publication).privacy
    hits = scan(c, mode)
    report = {"status": "block" if hits else "pass", "mode": mode, "publication": c.publication,
              "scanned_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "hits": hits}
    out = issue_dir(args.slug) / "privacy_report.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"privacy scan ({mode}): {report['status'].upper()}, {len(hits)} hit(s) -> {out}")
    for h in hits:
        print(f"  {h['id']:<4} [{h['rule']}] {h['term']!r} in {h['field']}: {h['context']}")
    if hits:
        print("BLOCKED: run the Quality Checker triage (each hit: likely harmless / likely private), "
              "show Jasaun the list, and wait for his decision.")
    sys.exit(2 if hits else 0)


if __name__ == "__main__":
    main()
