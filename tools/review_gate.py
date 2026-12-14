"""Last check before delivery. Delivery (Gmail draft + Drive PDF) runs ONLY if this passes.

Usage:  python tools/review_gate.py <slug | path/to/content.json>
Passes when ALL hold:
  * content.json validates and the publication has auto_send == false (drafts only, never send)
  * every visual has its image; email.html/.txt/sources.md/attachments.json are newer than content.json
  * slot check passes on email.html: the header holds the logo, every image sits in its own
    section, each attachment is used exactly once (render_newsletter.check_slots)
  * privacy_report.json: status pass, mode at least the publication's, newer than content.json
  * quality_check.json: status pass (Quality Checker final pass), newer than content.json
  * if the publication wants a PDF: PDF exists, <= 2 pages, newer than content.json
  * number_changes.md (number_changes.py) is newer than email.txt
  * if the publication has require_preview_approval: true, preview_approval.json (approve_preview.py,
    run only on the owner's OK) matches the current email.html and email.txt
Then writes delivery_args.json (exact Gmail create_draft + Drive create_file arguments)
and exits 0. Otherwise lists every problem and exits 1.
"""
import hashlib
import json
import sys
from pathlib import Path

from newsletter_schema import issue_dir, load_content
from publication import load_publication
from render_newsletter import check_slots

MODE_RANK = {"basic": 0, "strict": 1}


def newer(p: Path, than: Path) -> bool:
    return p.exists() and p.stat().st_mtime >= than.stat().st_mtime


def read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    c = load_content(sys.argv[1])
    idir = issue_dir(sys.argv[1])
    pub = load_publication(c.publication)
    content = idir / "content.json"
    problems = []

    if pub.auto_send is not False:
        problems.append("publication auto_send must be false (human review before anything sends)")

    img_dir = idir / "img"
    for v in c.visuals:
        if not any((img_dir / f"{v.id}{ext}").exists() for ext in (".png", ".jpg")):
            problems.append(f"visual '{v.id}' has no image file")
    for name in ("email.html", "email.txt", "sources.md", "attachments.json"):
        if not newer(idir / name, content):
            problems.append(f"{name} missing or older than content.json: re-run render_newsletter.py")
    if (idir / "email.html").exists() and (idir / "attachments.json").exists():
        for p in check_slots((idir / "email.html").read_text(encoding="utf-8"),
                             read_json(idir / "attachments.json"), c):
            problems.append(f"image slot: {p}")

    pr = read_json(idir / "privacy_report.json")
    if not pr:
        problems.append("no privacy_report.json: run privacy_scan.py")
    else:
        if not newer(idir / "privacy_report.json", content):
            problems.append("privacy_report.json is older than content.json: re-run privacy_scan.py")
        if MODE_RANK.get(pr.get("mode"), -1) < MODE_RANK[pub.privacy]:
            problems.append(f"privacy scan ran in '{pr.get('mode')}' mode; publication needs '{pub.privacy}'")
        if pr.get("status") != "pass":
            problems.append(f"privacy scan status is '{pr.get('status')}' ({len(pr.get('hits', []))} hits): "
                            "triage with the Quality Checker and let Jasaun decide")

    if not newer(idir / "number_changes.md", idir / "email.txt"):
        problems.append("number_changes.md missing or older than email.txt: run number_changes.py --old <previous email.txt | none> "
                        "and show the owner every changed number sentence")

    if pub.require_preview_approval:
        ap = read_json(idir / "preview_approval.json")
        sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
        if not ap:
            problems.append("preview not approved: show the owner preview.html and wait for their OK, "
                            "then run approve_preview.py <slug> --by-owner (require_preview_approval is true)")
        elif ap.get("email_html_sha256") != sha(idir / "email.html") or ap.get("email_txt_sha256") != sha(idir / "email.txt"):
            problems.append("email changed after the owner approved the preview: show the new preview.html and get a new OK")

    qc = read_json(idir / "quality_check.json")
    if not qc:
        problems.append("no quality_check.json: run the Quality Checker final pass")
    else:
        if not newer(idir / "quality_check.json", content):
            problems.append("quality_check.json is older than content.json: re-run the Quality Checker")
        if qc.get("status") != "pass":
            problems.append(f"Quality Checker status is '{qc.get('status')}'")

    pdf_args = None
    if pub.delivery.pdf:
        up = read_json(idir / "pdf_upload.json")
        pdf = idir / f"{idir.name}.pdf"
        if not up or not newer(pdf, content):
            problems.append("PDF missing or older than content.json: run make_pdf.py")
        elif up.get("pages", 99) > 2:
            problems.append(f"PDF has {up['pages']} pages (max 2)")
        else:
            folder = pub.drive_folder_id()
            pdf_args = {
                "tool": "mcp__claude_ai_Google_Drive__create_file",
                "title": up["title"],
                "parentId": folder or f"<create '{pub.delivery.drive_folder_path}' first; save id as "
                                      f"{pub.delivery.drive_folder_env} in .env>",
                "base64Content": up["content_ref"],
                "contentMimeType": "application/pdf",
                "disableConversionToGoogleType": True,
            }
            if not folder:
                problems.append(f"Drive folder not set: create '{pub.delivery.drive_folder_path}' and put its id "
                                f"in .env as {pub.delivery.drive_folder_env}")

    if problems:
        print(f"REVIEW GATE: BLOCKED ({len(problems)} problem(s)). Nothing may be delivered.")
        for p in problems:
            print(f"  - {p}")
        (idir / "delivery_args.json").unlink(missing_ok=True)
        sys.exit(1)

    attachments = read_json(idir / "attachments.json")
    sender = pub.sender()
    args = {
        "gmail": {
            "tool": pub.gmail_tool,
            "to": [sender],
            "subject": c.subject or c.title,
            "htmlBody_file": str(idir / "email.html"),
            "body_file": str(idir / "email.txt"),
            "attachments": [{"content": a["content_ref"], "filename": a["filename"],
                             "mimeType": a["mimeType"], "inline": True} for a in attachments],
            "expected_slots": {a["cid"]: {"slot": a["slot"], "filename": a["filename"]} for a in attachments},
            "verify_after_create": "Read the draft back (get_draft FULL_CONTENT) and confirm each img's cid "
                                   "still points at the filename in expected_slots; if not, delete the draft and redo.",
        },
        "drive_pdf": pdf_args,
        "note": "Draft only, to the sender's own address. Jasaun reviews and sends himself.",
    }
    (idir / "delivery_args.json").write_text(json.dumps(args, indent=2), encoding="utf-8")
    print(f"REVIEW GATE: PASS. Draft to {sender} via {pub.gmail_tool}; "
          f"{len(attachments)} inline image(s); PDF -> {pub.delivery.drive_folder_path if pdf_args else 'none'}")
    print(f"Delivery arguments: {idir / 'delivery_args.json'}")


if __name__ == "__main__":
    main()
