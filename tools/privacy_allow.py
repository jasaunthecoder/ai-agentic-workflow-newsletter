"""Add terms Jasaun approved as harmless to config/private/privacy_allowlist.txt.

ONLY run this on Jasaun's explicit say, after he has reviewed the triage list.
Never on the Quality Checker's label alone.

Usage: python tools/privacy_allow.py "Power BI" "Austin" ...
"""
import sys
from datetime import date

from privacy_scan import PRIVATE, read_list


def main():
    terms = [t.strip() for t in sys.argv[1:] if t.strip()]
    if not terms:
        raise SystemExit(__doc__)
    deny = {t.lower() for t in read_list("privacy_terms.txt")}
    existing = {t.lower() for t in read_list("privacy_allowlist.txt")}
    path = PRIVATE / "privacy_allowlist.txt"
    added = []
    with open(path, "a", encoding="utf-8") as f:
        for t in terms:
            if t.lower() in deny:
                print(f"skip {t!r}: it is on the denylist (denylist wins)")
            elif t.lower() in existing:
                print(f"skip {t!r}: already allowlisted")
            else:
                f.write(f"{t}\n")
                existing.add(t.lower())
                added.append(t)
    if added:
        print(f"Allowlisted ({date.today()}): {', '.join(added)}")


if __name__ == "__main__":
    main()
