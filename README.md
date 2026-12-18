# GOAT Mode Newsletter Agent

## Why I built this
I built this to learn agentic workflows with Claude Code during Nate Herk's 7-Day AIS Challenge, then customized it well beyond the tutorial. It was also a chance to put skills from my Per Scholas bootcamp back to work, like Git, version control and the command line. The research, stats and charts in each issue sharpen the same skills I use as a data analyst.

AI tools moved so fast that some of what I learned early in bootcamp was already outdated, so I kept learning on my own and built custom Claude skills. Reusing one of them, a fact-checker that works as the workflow's checker agent (a step most agentic workflows need), caught 10 errors across 98 claims before anything was sent. *Noted mistake - this is a step in the .md not a skill. The only skill tested was a custom copywriter skill I made and it was used on run B and C.

## What I learned
AI is probabilistic, so it can give a slightly different answer each run. Scripts are deterministic, so they give the same answer every time. My workflow files (.md) tell the agent what to do and when, but anything that has to be exact runs as a Python script: job-posting stats, charts, the privacy scan and the review gate. The AI handles judgment, like writing and choosing what matters. The code handles the parts that must never drift.

I also learned to build safely. My API keys live in a .env file, and a .gitignore file tells Git never to upload it, along with my private folders. Before pushing, I checked what Git would upload. I also commit with GitHub's private noreply email, so my real address can't be scraped from the repo for spam or phishing.

This build also showed me I'd already been practicing context engineering: before this project, I set up several Claude projects that all read from one shared Google Drive folder, a "brain" that gives each agent the same background without me repeating it.

## Status
This is a work in progress. I'm still customizing it and pushing new commits as I improve it.

---

## What it does
Given a topic, a Claude Code agent researches it, writes a branded newsletter issue backed by primary sources, and delivers it **for review**: a Gmail draft plus a 1–2 page PDF in Google Drive. Nothing is sent automatically.

The first publication covers the data analyst and data engineer job market: hiring trends, in-demand skills, AI's impact and pay.

## How it's built: WAT
| Layer | What it is | Where |
|---|---|---|
| **Workflows** | Plain-language SOPs: steps, rules, edge cases | `workflows/` |
| **Agents** | Claude Code reads the workflow, makes the judgment calls and runs the tools in order | — |
| **Tools** | Python scripts for everything that must be exact | `tools/` |

Each publication has its own config in `config/publications/`. Brand colors and fonts live in `config/newsletter_style.json`.

## Pipeline
1. **Research**: primary sources only (BLS, Indeed Hiring Lab, official reports). News articles are leads, never sources.
2. **Own stats**: salary medians and ranges from live job postings (`posting_stats.py`, `skill_counts.py`), reported with the sample size and date range.
3. **Write + validate**: `content.json` is checked against a schema (`newsletter_schema.py`).
4. **Charts**: branded matplotlib charts from real data (`make_charts.py`).
5. **Images (optional)**: the email header uses only the logo. Illustrations from Nano Banana 3 via Kie.ai (`generate_image.py`) are added only when wanted, inside a section, and the cost is approved first. An optional darkened header background appears in the PDF only. Illustrations never contain numbers; data visuals are always charts.
6. **Fact-check**: an independent checker agent compares every claim to its source.
7. **Render**: email HTML and plain text (`render_newsletter.py`), plus a PDF (`make_pdf.py`).
8. **Privacy scan**: blocks emails, phone numbers and private terms (`privacy_scan.py`).
9. **Review gate**: every check must pass before delivery (`review_gate.py`).
10. **Deliver for review**: a Gmail draft and a private PDF in Google Drive.

## What I added beyond the tutorial
- **Privacy gate**: a scan, then a checker labels each flag "likely harmless" or "likely private". I make the final call.
- **My own job-posting stats**: computed from postings, not copied from articles.
- **"My take" labels**: opinion is visually separated from sourced facts.
- **Review gate**: a script that refuses delivery unless the schema, privacy scan, quality check and PDF all pass.
- **Preview approval**: after rendering, the agent stops and shows me the preview before creating any draft. My OK is tied to the exact email files (`approve_preview.py`), so any later change needs a new OK.
- **Image slot check**: every image is tagged with its slot. The render and the review gate fail if the header holds anything but the logo, a chart lands outside its own section, or an image is missing or used twice. After drafting, the agent reads the draft back to confirm each image is in place.
- **Human approval before sending**: the agent only creates drafts. I review and send them myself.
- **Sources linked inline** in every issue, with the full "Sources and methods" list in `sources.md` and the PDF (the email footer links to it).

## Setup
Requires Python 3.11+ (tested on 3.14) and [Claude Code](https://claude.com/claude-code) with the Gmail, Google Drive and Indeed connectors enabled.

```bash
pip install -r requirements.txt
cp .env.example .env      # then fill in your own values (Kie.ai key, Drive folder ids)
```

## Run it
The newsletter isn't tied to one subject. Open the project in Claude Code and ask:

> Create a newsletter about [your topic].

Claude researches the topic from primary sources, writes the issue, then runs the shared pipeline in `workflows/shared_pipeline.md`: validate, fact-check, charts, render, privacy scan, review gate, then a Gmail draft and a private PDF. It stops for your approval at the rendered preview, at any image cost and at the privacy triage. It never sends anything.

Every issue belongs to a **publication**, a small config in `config/publications/<id>.json`. It sets the format, audience, tone, privacy mode, kicker label and Drive folder. The schema rejects an issue whose publication has no config, so a brand-new topic needs one first (see below).

### Example topic workflow: data jobs
`workflows/newsletter_data_jobs.md` is the worked example. It covers the data analyst and data engineer job market, and adds topic-specific steps before handing off to the shared pipeline:
- collects real job postings with the Indeed connector (`indeed_to_postings.py`)
- computes pay medians and ranges from those postings in Python (`posting_stats.py`)
- counts which skills the postings ask for (`skill_counts.py`)

Its publication config is `config/publications/data_jobs.json`. To run it:

> Run `workflows/newsletter_data_jobs.md` for this month's issue.

### Add your own topic
1. Copy `workflows/_TEMPLATE.md` to `workflows/newsletter_<topic>.md`. Fill in the objective, the sources to use, any topic-specific tools and the issue structure, and end the steps with "continue with `workflows/shared_pipeline.md`" (as the data jobs workflow does).
2. Copy `config/publications/data_jobs.json` to `config/publications/<topic>.json`. Change `id`, `name`, `workflow`, `audience`, `topic_label`, the `cta` and the Drive folder settings.
3. Create the Drive folder and put its id in `.env` under the name you set in `drive_folder_env`. The review gate blocks delivery until it's set.
4. Ask Claude Code to run your new workflow, or to "create a newsletter about [your topic]".

Run the tests:

```bash
python tools/tests/test_schema.py
python tools/tests/test_privacy.py
```
