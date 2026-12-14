"""Record the owner's OK on the rendered preview. Run ONLY after the owner says OK in chat.

Usage:  python tools/approve_preview.py <slug> --by-owner
Writes <issue dir>/preview_approval.json with the sha256 of email.html and email.txt as they were
approved. review_gate.py (when the publication has require_preview_approval: true) blocks delivery
unless this file exists and the hashes still match, so any re-render after the OK needs a new OK.
Also copies email.txt to approved_email.txt, the baseline for the next number_changes.py run.
"""
import hashlib
import json
import shutil
import sys
from datetime import datetime

from newsletter_schema import issue_dir, load_content


def sha(p) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    if len(sys.argv) != 3 or sys.argv[2] != "--by-owner":
        raise SystemExit(__doc__)
    load_content(sys.argv[1])  # validates
    idir = issue_dir(sys.argv[1])
    html, txt = idir / "email.html", idir / "email.txt"
    if not html.exists() or not txt.exists():
        raise SystemExit("email.html / email.txt missing: run render_newsletter.py and show the owner preview.html first")
    rec = {"approved_by": "owner", "approved_at": datetime.now().isoformat(timespec="seconds"),
           "email_html_sha256": sha(html), "email_txt_sha256": sha(txt)}
    (idir / "preview_approval.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    shutil.copyfile(txt, idir / "approved_email.txt")
    print(f"Preview approval recorded for {idir.name} at {rec['approved_at']}")


if __name__ == "__main__":
    main()
