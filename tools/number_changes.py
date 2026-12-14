"""List every sentence with a number that changed between two versions of an issue (old -> new).

Usage:  python tools/number_changes.py <slug> --old <path/to/old/email.txt | none>
Compares the old plain-text email with <issue dir>/email.txt. Only sentences that contain a digit
count. Each new sentence is matched to its closest old one (difflib); identical ones are skipped.
Writes <issue dir>/number_changes.md and prints it:
  * changed: old -> new
  * added:   new sentence with a number that has no close old match
  * removed: old sentence with a number that is gone
Use --old none for a first issue (writes "no previous version"). Typical old versions:
the previous run's email.txt, or approved_email.txt from the last preview approval.
URLs and [PLACEHOLDER] links are ignored, so a link change alone doesn't count. An old in-email
"SOURCES AND METHODS" block is summarised in one line (sources now live in sources.md + the PDF).
"""
import argparse
import difflib
import re
import sys
from pathlib import Path

from newsletter_schema import issue_dir

SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9“\"'(\[$—-])")
MATCH_MIN = 0.5


ABBREV = {"U.S.": "U\u2024S\u2024"}  # protect abbreviations from the sentence split


def split_sources(text: str):
    """Return (body, sources_block or '')."""
    m = re.search(r"^SOURCES AND METHODS\s*$", text, flags=re.M)
    if not m:
        return text, ""
    rest = text[m.end():]
    end = re.search(r"^Text marked", rest, flags=re.M)
    return text[:m.start()] + (rest[end.start():] if end else ""), rest[:end.start()] if end else rest


def number_sentences(text: str) -> list[str]:
    for a, b in ABBREV.items():
        text = text.replace(a, b)
    text = re.sub(r"\s*\((?:https?://[^)]*|\[[A-Z_]+\])\)", "", text)
    out = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:-|\d+\.)\s+", "", line).strip()
        for s in SPLIT.split(line):
            s = s.strip()
            for a, b in ABBREV.items():
                s = s.replace(b, a)
            if re.fullmatch(r"[\[\]\d\s.,]+", s):  # bare footnote marks like "[5]]"
                continue
            if s and re.search(r"\d", s) and s not in out:
                out.append(s)
    return out


def compare(old: list[str], new: list[str]):
    changed, added = [], []
    pool = [s for s in old if s not in new]
    for s in new:
        if s in old:
            continue
        best = max(pool, key=lambda o: difflib.SequenceMatcher(None, o, s).ratio(), default=None)
        if best and difflib.SequenceMatcher(None, best, s).ratio() >= MATCH_MIN:
            changed.append((best, s))
            pool.remove(best)
        else:
            added.append(s)
    return changed, added, pool


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slug")
    ap.add_argument("--old", required=True, help="old email.txt, or 'none' for a first issue")
    a = ap.parse_args()
    idir = issue_dir(a.slug)
    new_body, new_src = split_sources((idir / "email.txt").read_text(encoding="utf-8"))
    new = number_sentences(new_body)
    lines = [f"# Sentences with numbers that changed: {idir.name}", ""]
    if a.old.lower() == "none":
        lines += ["No previous version (first issue)."]
    else:
        old_path = Path(a.old)
        old_body, old_src = split_sources(old_path.read_text(encoding="utf-8"))
        old = number_sentences(old_body)
        changed, added, removed = compare(old, new)
        lines += [f"Compared with: `{old_path}`", "",
                  f"{len(changed)} changed, {len(added)} added, {len(removed)} removed.", ""]
        if old_src and not new_src:
            n = len(re.findall(r"^\[\d+\]", old_src, flags=re.M))
            lines += [f"Note: the old email's SOURCES AND METHODS block ({n} entries) is no longer in the email body; "
                      "the full list is in sources.md and the PDF. Its method counts are compared there.", ""]
        if changed:
            lines += ["## Changed (old → new)", ""]
            for i, (o, n) in enumerate(changed, 1):
                lines += [f"{i}. OLD: {o}", f"   NEW: {n}", ""]
        if added:
            lines += ["## Added", ""] + [f"- {s}" for s in added] + [""]
        if removed:
            lines += ["## Removed", ""] + [f"- {s}" for s in removed] + [""]
    out = "\n".join(lines).rstrip() + "\n"
    (idir / "number_changes.md").write_text(out, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
