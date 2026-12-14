# Workflow: Shared Newsletter Pipeline (called by every entry workflow)

## Objective
Turn a researched topic into a GOAT Mode-branded issue (email + 1–2 page PDF) and put it in front of the owner for review. Entry workflows (such as `newsletter_data_jobs.md`) handle the topic-specific part, then hand off here. **Multiple entry workflows share these same research, render and delivery tools.**

## Required Inputs
- `.tmp/<slug>/` with research notes (and own-stat files, if any) from the entry workflow.
- The publication id. Its config (`config/publications/<id>.json`, or `config/private/publications/<id>.json` for private publications) sets format, audience, tone, privacy mode, sender and Drive folder. Personal values (sender address, Drive folder ids) live in `.env`; the config names the key.

## Hard rules (all publications)
1. **No statistics, numbers or charts from the image generator, ever.** Data visuals are matplotlib charts from sourced data. Image prompts describe a scene only; the schema rejects digits, `%`, `$`, and chart/graph/stat/text words.
2. **Sourcing rule.**
   - **For any statistic, use a primary source**: government data, official reports, original surveys (e.g. data analyst salaries → bls.gov).
   - **Where possible, gather our own stats too** (e.g. median salary and skill shares from collected postings). Record how many postings were used and their date range.
   - **News articles are leads only.** Trace each number to its original source; **if you can't, leave it out.**
   - **Sources go inline, not in a block at the end of the email.** Each fact links its source inside the sentence. The email footer carries one line, "How we got these numbers →" (the publication's `methods_url`, a `[METHODS_URL]` placeholder until it's hosted). The full "Sources and methods" list is written to `sources.md` and printed in the PDF (both built automatically from `sources[]` and `methods[]`).
3. **Facts vs. opinion.** `body_html`, stats and charts hold **sourced facts only**. The owner's opinion goes **only** in a section's `my_take` field (rendered under a "MY TAKE" label) or in `takeaways` ("Your moves · My take"). Phrases like "I think", "should", "best", "the smart move" in `body_html` don't belong there: move them to `my_take`.
4. **Cost gate for images.** Images are optional: the email header's only `<img>` is the logo; illustrations may only sit inside a section. One optional `header_bg` image (role `header_bg`, no mascot, never in a section) may sit behind the header band; Run C used one ($0.02). Show the owner the prompts and total cost first. Run `generate_image.py --confirmed` only after they say yes. Confirmed setup (2026-12-13): `nano-banana-3`, 1K, $0.02/image, max 4/issue.
5. **Privacy.** `privacy_scan.py` runs in the publication's mode before review. When it blocks, the Quality Checker triages each hit and **the owner makes the final call** (below).
6. **Human review before anything sends.** Claude creates only a Gmail **draft** addressed to the sender's own address, and a **private** PDF in Drive. Claude never sends, shares or publishes. `auto_send` is always false, and `review_gate.py` refuses otherwise.
7. Brand values come only from the publication's brand file (default `config/newsletter_style.json`).
8. **Layout and colour (Run C, 2026-12-14).** Light gray page, white 600px card, navy header band with the logo (~56px) in the upper left, optionally over a `header_bg` image that the renderer crops and covers with navy at 75% (`layout.header_bg_overlay`; it prints the worst-case contrast and warns below 4.5:1), with `bgcolor` navy as the fallback where background images don't load (e.g. Outlook desktop), the headline under it in large bold white, and the kicker line (publication · topic · date) in small text under the headline. The headline appears only there (the white card starts with the subhead). Body text #222222 at 16px / 1.6. Gold only as a button fill or a highlight behind text, never as text on white. Magenta only for small labels ("MY TAKE"). Cyan only inside the header band. No glitch effects. Charts: white background, navy/gray, one magenta highlight series (`highlight` in the chart), max one chart per section.
9. **Plain-language numbers.** Say what a number means to the reader: "about 38% fewer data job ads than before the pandemic (weakest of 47 categories)", never "index (Feb 1, 2020 = 100) stood at 62.3". Say "last year" / "last December" instead of stacking years. Use an older report only if it is the latest edition (say so) or as a comparison.
10. **Preview stop (permanent).** After rendering, always stop and show the owner `preview.html` (open it and give screenshots) **before creating any draft**. Deliver only after the owner says OK, then record it with `approve_preview.py <slug> --by-owner`. This is on while the publication has `require_preview_approval: true` (the default). When the owner sets it to `false`, skip the stop, but the run still fails if the review gate, the slot check or the privacy scan fails.
11. **Number changes (permanent).** Every run, list every sentence with a number that changed, old → new (`number_changes.py`), and show the list to the owner with the preview.

## Tools
| Step | Tool | Purpose |
|------|------|---------|
| S1 | `tools/newsletter_schema.py` | Validate `content.json` (sourcing, prompt, format and publication rules) |
| S3 | `tools/make_charts.py` | Branded charts → `img/<id>.png` |
| S4 | `tools/generate_image.py` | Nano Banana 3 illustrations via Kie.ai → `img/<id>.jpg` |
| S5 | `tools/render_newsletter.py` | `preview.html`, `email.html`, `email.txt`, `sources.md`, `attachments.json`; slot check |
| S5a | `tools/number_changes.py` | Every changed sentence with a number, old → new → `number_changes.md` |
| S5b | `tools/approve_preview.py` | Records the owner's OK on `preview.html` (only on their say) → `preview_approval.json` |
| S6 | `tools/make_pdf.py` | 1–2 page PDF + `pdf_upload.json` |
| S7 | `tools/privacy_scan.py`, `tools/privacy_allow.py` | Privacy scan; allowlist only on the owner's say |
| S8 | quality-checker skill | Triage blocked hits; final pass → `quality_check.json` |
| S9 | `tools/review_gate.py` | Every check must pass → `delivery_args.json` |
| S10 | Gmail `create_draft` + Drive `create_file` | Draft + private PDF for review |
Shared helpers: `tools/style.py`, `tools/publication.py`, `tools/_common.py`.

## Steps
**S0. Write `content.json`** (shape: `tools/newsletter_schema.py`; examples: `tools/tests/sample_content.json` for standard, `sample_lesson.json` for lesson). Set `publication` and `format` to match the config. Write all copy with the copywriter skill.
- **Standard format:** `subject` (3 options scored on the copywriter scorecard, pick one), `preheader`, `title` = headline with no date, one-line `subtitle`, a 3–4 sentence `intro` in the owner's voice, `in_this_issue` (exactly 3 items), then the sections. Each section opens with `my_take` (1–2 plain sentences), then 2–3 facts in `body_html`, each with its source linked inline. No stat cards. Keep "Your moves" (`takeaways`) and one button. Aim for about half the length of Run A (~520 visible words).
- Charts: 0–1 per section (each chart in exactly one section), `alt` stating the main values, `highlight` naming the series the text is about. No header image; section images only if the owner wants them (cost gate).
- Opinions go only in `my_take` / `takeaways` (rule 3). The sign-off and footer links come from the publication config (`sign_off`, `methods_url`, `unsubscribe_url`).

**S1. Validate:** `python tools/newsletter_schema.py <slug>`. Fix every listed problem; never loosen the schema to get past a rule.

**S2. Fact-check:** re-check every number against its primary source page or `own_stats.json` (quality-checker skill). Also check that no opinion sits outside `my_take`/`takeaways`. Fix, then re-validate.

**S3. Charts:** `python tools/make_charts.py <slug>`. Look at each PNG for collisions and wrong numbers.

**S4. Images (cost gate, optional; skip when the issue has no section images):** `python tools/generate_image.py <slug>` prints the scenes and total without calling the API. Show the owner; **only after they approve**: `--confirmed`. Inspect every image: same mascot, on-brand, **no text or numbers**. Redo one with `--only <id> --force` (+$0.02, tell them first).

**S5. Render:** `python tools/render_newsletter.py <slug>`. Fix any WARNING. It must end with `SLOT CHECK: OK` (the header band's only `<img>` is the logo, a `header_bg` image is used only as that band's background and has a navy `bgcolor` fallback, every other image sits in its own section, each attachment is used once); a failed slot check exits 1. Check `preview.html` (phone layout: screenshot it inside a 375px iframe; headless Edge won't size the window below ~500px).

**S5a. Number changes (always):** `python tools/number_changes.py <slug> --old <previous email.txt>` (the previous run's or issue's `email.txt`, or `approved_email.txt` after a re-render; `--old none` for a first issue). It writes `number_changes.md`: every sentence with a number that changed (old → new), was added or was removed. Check that each change is intended, and show the full list to the owner.

**S5b. Preview stop (always, while `require_preview_approval` is true):** STOP here. Show the owner `preview.html` (path + desktop and phone screenshots) and the S5a list, and wait for their OK. Then run `python tools/approve_preview.py <slug> --by-owner`. Never run it on your own judgment. Any re-render after the OK changes the hashes, so the gate blocks until the owner sees the new preview. If the owner has set `require_preview_approval: false`, go straight on; the gate still requires the slot check, privacy scan and quality check to pass.

**S6. PDF:** `python tools/make_pdf.py <slug>` (if the publication has `pdf: true`). It retries in compact mode if over 2 pages or if only a footer spills onto page 2. If it still fails, cut copy and re-run S5–S6. Look at the pages.

**S7. Privacy scan:** `python tools/privacy_scan.py <slug>` (mode from the publication: `basic` or `strict`).
- **basic:** emails, phone numbers, denylisted terms (`config/private/privacy_terms.txt`). Sourced `$` is allowed anywhere.
- **strict:** basic + `$` outside sourced stat cards/charts + private-context words (leads, clients, goals, job plans…) + name-like phrases in prose.
- Allowlisted terms (`config/private/privacy_allowlist.txt`) are skipped; the denylist always wins.

**S8. Quality Checker.**
- **If S7 blocked, triage:** run the quality-checker skill on each hit in `privacy_report.json`. Label each one **"likely harmless"** (e.g. a tool, place, public company or source) or **"likely private"**, with a one-line reason, and save `privacy_triage.json` `[{id, term, field, context, label, reason}]`. **Show the owner the list and STOP.** They make the final call:
  - Terms they approve as harmless: `python tools/privacy_allow.py "<term>" …`, **only on their explicit say, never on the label alone**.
  - Private items: fix them in `content.json`, then redo S1, S5, S6 and S7 until the scan passes.
- **Final pass (always):** the quality-checker skill reviews `email.txt` for names, dollar amounts (strict only), leads, goals, job plans, and opinion outside "My take". New findings go to the owner the same way. When clean, write `quality_check.json` `{"status": "pass", "checked_at": "<iso time>", "notes": "<what was checked>"}`.

**S9. Gate:** `python tools/review_gate.py <slug>`. Besides the checks above, it re-runs the slot check, requires a fresh `number_changes.md`, and (while `require_preview_approval` is true) requires `preview_approval.json` matching the current email. It must print PASS, which writes `delivery_args.json`. If BLOCKED, fix every listed problem. **Never deliver without a PASS.**

**S10. Deliver for review** (arguments from `delivery_args.json`):
1. First run per publication: if the gate says the Drive folder isn't set, create `My Claude projects/Newsletters` (parent `DRIVE_PROJECTS_FOLDER_ID`) and the publication's subfolder with Drive `create_file` (`contentMimeType: application/vnd.google-apps.folder`). Write the id into `.env` under the publication's `drive_folder_env`, then re-run S9.
2. Gmail: call the publication's `gmail_tool` (`mcp__claude_ai_Gmail__create_draft`, the sender account set in .env) with `to`, `subject`, `htmlBody` = the contents of `email.html`, `body` = the contents of `email.txt`, and `attachments` **copied in the exact order of `delivery_args.json`** (they match `cid:att0…N`; never reorder or retype them).
   Then **verify the draft**: read it back (`get_draft`, `FULL_CONTENT`) and check that each image slot still shows the file named in `expected_slots` (logo in the header, each chart under its own section). If anything moved, delete the draft and create it again; if it moves twice, stop and tell the owner.
3. Drive: `mcp__claude_ai_Google_Drive__create_file` with the `drive_pdf` arguments (private; never share it).
4. Give the owner the draft link and PDF link. **They review and send it themselves.**

**S11. Log:** append `{slug, publication, title, date, draft_url, pdf_url}` to `.tmp/issues_log.json`. Add new lessons below.

## Expected Output
- **Deliverables:** a Gmail draft (the sender account set in .env) with inline images, plus a private PDF in Drive › My Claude projects › Newsletters › <publication>.
- **Intermediates** in `.tmp/<slug>/`: `content.json`, `img/`, `preview.html`, `email.*`, `attachments.json`, `<slug>.pdf`, `pdf_upload.json`, `privacy_report.json`, `privacy_triage.json`, `quality_check.json`, `delivery_args.json`.

## Edge Cases & Failure Handling
- **A number can't be traced to a primary source:** drop it.
- **Kie.ai:** 401 = bad key; 402 = no credits (tell the owner, don't retry); 429 = wait and retry once. Failed tasks aren't charged. On a timeout, check `recordInfo` with the task id from `image_log.json` before paying again.
- **Image has text, numbers or an off-model mascot:** regenerate after telling the owner the cost; simplify the scene if it repeats.
- **Gmail clips** messages over ~102 KB: cut copy (the renderer warns at 100 KB).
- **Images missing or swapped in the draft:** the attachments order must match `cid:attN`, with `inline: true`. Other `<img>` tags are stripped. Gmail renames the cids when it stores the message (`cid:att2_<hash>`), so check by reading the draft back, not by trusting the order you sent.
- **The Drive connector can only change files it created.** Create new folders and files rather than editing ones the owner made.
- **The gate blocks for a stale file:** re-run the step it names. The gate compares file times with `content.json`.

## Kie.ai reference
- Create: `POST https://api.kie.ai/api/v1/jobs/createTask` (Bearer `KIE_API_KEY`), body `{model, input:{prompt, image_input:[urls], aspect_ratio, resolution, output_format}}`. Docs: https://docs.kie.ai/market/google/nano-banana-3
- Poll: `GET https://api.kie.ai/api/v1/jobs/recordInfo?taskId=` → `data.state`, `data.resultJson.resultUrls`. Results expire after 14 days. https://docs.kie.ai/market/common/get-task-detail
- Upload (free): `POST https://kieai.redpandaai.co/api/file-stream-upload` → `data.downloadUrl`. Deleted after 24 h, so the tool re-uploads the mascot when its cached link is over 20 h old. https://docs.kie.ai/file-upload-api/quickstart
- Pricing: https://kie.ai/pricing (1K $0.02 · 2K $0.03 · 4K $0.045 · 8K $0.09).

## Lessons Learned
- (2026-12-13) The Kie.ai upload host (`kieai.redpandaai.co`) differs from the API host (`api.kie.ai`). Kie returns errors as HTTP 200 with a non-200 `code`, so always check `code`.
- (2026-12-13) The Gmail connector shows inline images only as `cid:attN` (attachment index). The renderer handles this, and `attachments.json` carries `sha256:` file references.
- (2026-12-13) Don't put hex colour codes in image prompts: digits can get drawn as text.
- (2026-12-13) Node isn't installed, so the palette was validated in Python (CVD ΔE ≥ 9, contrast ≥ 4.5 on navy). Keep series order gold → magenta → cyan → cream.
- (2026-12-13) Gmail ignores web fonts, so email text falls back to Arial there. Charts and the PDF embed the brand fonts.
- (2026-12-13) PDF: headless Edge `--print-to-pdf` with local `@font-face` works. `box-decoration-break: clone` keeps the gold frame on page 2. pypdf counts pages; PyMuPDF is only for viewing pages during checks (not a dependency).
- (2026-12-13) The name-like privacy check runs on prose only. Title Case headings would otherwise flag on every issue; the denylist and the Quality Checker cover headings.
- (2026-12-13) Charts: long source footers are wrapped (`FOOT_WRAP`), line end labels shrink the plot until they fit (`fit_right`), and crowded x labels are thinned automatically (`thin_xticks`). Still look at every chart: keep series names short (e.g. "Software dev").
- (2026-12-13) PDF: a 4-section issue ran to 3-4 pages. Fixes: an optional `pdf_body_html` per section (a shorter fact-only version; every number must also be in `body_html`, which the Quality Checker verifies); compact mode drops header art and flows sources inline; `trim_blank_tail` drops the empty trailing page Edge sometimes adds.
- (2026-12-15) email.txt: text after a `<ul>` ran into the last list item ("dbt: 1 of 11Indeed's…"). `render_newsletter.py` now treats `</ul>`/`</ol>` as a line break. Read email.txt, not only the HTML.
- (2026-12-15) PDF: every method prints its own "Data: … A snapshot…" footer, so 3 salary methods cost ~1,000 chars of page space. Use one method for samples that share a source and filters (n per sample in the description). Trim the tallest section in each two-column row first; that's where height is lost.
- (2026-12-14, Run C) Run B's draft showed a small pay chart in the 200px header logo slot and the full logo in the pay section. Our `email.html` and `attachments.json` were correct (att0 = logo); the stored message had the parts in a different order and the cid references rewritten, so the position-only `cid:attN` mapping broke between our files and Gmail, and nothing checked it. Fixes: images carry `data-slot` ids and sit inside `data-section` blocks; `render_newsletter.check_slots()` fails the render and the gate on any mismatch; fewer inline images (3: logo + 2 charts; no header art, no footer wordmark); read the draft back after creating it.
- (2026-12-14, Run C) The email body no longer carries "Sources and methods"; sources are linked inline, the full list is `sources.md` + the PDF, and the footer links "How we got these numbers →". The headline no longer holds the date (it's in the kicker), and `subject` is separate from `title`.
- (2026-12-14, Run C) Light chart palette checked in Python (Node isn't installed): a mid-gray (#8C8CA3) next to magenta collapses for deuteranopes (ΔE 0.5). Use light gray #B4B4C4 for context series (worst CVD ΔE 12.9); it's below 3:1 on white, so it always carries a direct label.
- (2026-12-14, Run C) Header background: Gmail's connector maps `cid:attN` by position; the background is referenced from the band's `background=` attribute and CSS `url()`, so read the draft back and check it too. If a client drops it, the navy `bgcolor` shows instead, by design.
- (2026-12-14, Run C) **Confirmed: Gmail strips cid background images.** Read-back of the Run C draft showed `background=` and CSS `background-image` removed (only `background-position` kept), so the header showed the navy fallback. The `header_bg` image then rides along as an unreferenced inline attachment. So the publication setting `email_header_background` defaults to false: the image is darkened for the PDF header only, and the email band is plain navy with no stray attachment. Turn it on only after a read-back proves a method Gmail keeps.
