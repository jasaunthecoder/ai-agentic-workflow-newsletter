# Workflow: Data Jobs Newsletter (entry point 1)

## Objective

A GOAT Mode issue on the **whole data job market** for data analysts and data engineers: hiring trends, skills in demand, AI's impact, and pay. Sourced facts are kept apart from The owner's opinion, which appears only under **"My take"**. Delivered as a Gmail draft + PDF for the owner's review.

**Publication config:** `config/publications/data_jobs.json` (format `standard`, privacy `basic`, sender and Drive folder from `.env`).
After the topic steps below, continue with **`workflows/shared_pipeline.md`** (it holds the hard rules: sourcing, facts vs. "My take", image cost gate, privacy, human review).

## Required Inputs

- Optional: a specific angle or headline question for this issue (default: "the state of the data job market this month"), roles (default: data analyst + data engineer), time window for postings (default: last ~90 days), CTA.

## Issue structure

Header band (logo + kicker "GOAT Mode Dispatch · Data Jobs · <date>"), headline (no date), one-line subhead, 3–4 sentence intro in the owner's voice, "In this issue" (3 items), then the four sections. Each section opens with the owner's `my_take` (1–2 plain sentences), then 2–3 sourced facts with the source linked inline, then at most one chart. Then "Your moves", one button, "— Jasaun", footer. Layout and number rules: `shared_pipeline.md` rules 8–9.

1. **Hiring trends.** Primary sources: BLS (JOLTS openings, Employment Projections, OEWS employment) and Indeed Hiring Lab's published postings data. Own: posting counts by role from our collection.
2. **Skills in demand.** Own analysis: share of postings naming each skill (`skill_counts.py`, top 8–10 as an hbar chart).
3. **AI's impact.** Primary sources: e.g. WEF Future of Jobs survey, Stanford AI Index, BLS projections narrative. Own: share of postings mentioning AI/ML and GenAI/LLMs (`skill_counts.py` groups).
4. **Pay.** Primary: BLS OEWS medians for the matching occupations (e.g. Data Scientists 15-2051, Database Architects 15-1243, Operations Research Analysts, Management Analysts; **state which SOC code you used**, since BLS has no exact "data analyst" code). Own: median and range from postings (`posting_stats.py`).
5. **Your moves (My take).** 3 concrete actions in `takeaways`.

## Tools (topic-specific; the rest are in shared_pipeline.md)

| Step | Tool                                                   | Purpose                                                          |
| ---- | ------------------------------------------------------ | ---------------------------------------------------------------- |
| 2    | Indeed connector `search_jobs` / `get_job_details` | Collect postings and descriptions (save raw output verbatim)     |
| 2    | `tools/indeed_to_postings.py`                        | Parse raw files → `postings.json` (+ descriptions)            |
| 3    | `tools/posting_stats.py`                             | Salary median / p25 / p75 / range, counts, date range            |
| 3    | `tools/skill_counts.py`                              | Skill and AI-mention shares (patterns in `config/skills.json`) |

## Steps

1. **Set up.** Slug like `2026-12-data-jobs`, folder `.tmp/<slug>/`. Read `.tmp/issues_log.json` so angles and titles don't repeat.
2. **Collect postings** (Indeed connector):
   - `search_jobs` for each role × location. Each call returns ~10 postings, so cover `remote` + 10–15 large metros per role to reach 50–100 per role. Save each result **verbatim** to `raw/indeed__<query>__<location>.md` (spaces → `-`).
   - `get_job_details` for up to ~40 of the most recent postings per role (one call each). Save each verbatim to `raw/indeed_detail__<query-slug>__<JobId>.md`. Fetch details **after** all searches finish, in **one sequential helper** that waits ~20 s between calls and retries after the "Try again in N seconds" wait. The rate limit is account-wide, so parallel agents hit it fast. Before saving, check that the detail's title and company match the posting: job ids are only reliable within the session that searched them.
   - `python tools/indeed_to_postings.py <slug>`
3. **Own stats:**
   - `python tools/posting_stats.py <slug> --query "data analyst" --query "data engineer" --phrase --exclude trainer,intern,"special agent" --since <date ~90 days ago>`
   - `python tools/skill_counts.py <slug> --query "data analyst" --query "data engineer" --phrase --exclude trainer,intern,"special agent" --since <same date>`
   - Duplicate reposts the company+title dedupe can't see (the same job, same city, posted by two staffing firms): drop one by hand with `--drop-ids <id>` on **both** commands (keep the earlier posting). The tools log it as "manual drop: duplicate repost", so `n_excluded` still adds up. Say so in the method description.
   - Copy the numbers from `own_stats.json` into `content.json` without retyping by hand. Add one `methods[]` entry per analysis (`n_used`, `n_excluded`, `date_range`, `query`, `data_source: "Indeed postings via Claude's Indeed connector"`).
   - Under 30 postings: say "in the N postings we collected", never a national figure.
4. **Research primary sources** (shared sourcing rule): 5–10 searches, 6–12 pages. Write `research.md` with a **Primary** list (publisher, title, URL, accessed date, exact figures, reference period) and a **Leads** list (claim → traced source, or "untraced, dropped").
5. **Write `content.json`** with `"publication": "data_jobs"`, `"format": "standard"`, following the structure above (shape in `shared_pipeline.md` S0). No header art; section illustrations only if the owner asks (cost gate). Before writing, read the copywriter skill and apply it to the subject line, preview text, opening hook, each section's "My take" and the CTA. Note in research.md which copywriter rules you used.
6. **Continue with `workflows/shared_pipeline.md` from S1** (validate → fact-check → charts → image cost gate → render → PDF → privacy (basic) → Quality Checker → gate → draft + PDF → the owner reviews and sends).

## Edge Cases

- **Indeed returns stale or duplicate gigs** (e.g. "AI Trainer" posts in many cities): `--since`, `--exclude trainer` and the company+title dedupe handle them. Check `excluded_by_reason` in `own_stats.json`.
- **Few descriptions fetched:** skill shares need ≥ 30 postings with descriptions to be worth a chart. Otherwise, mention them in text as a small snapshot, or skip.
- **"AI" in descriptions** is matched case-sensitively as a whole word, so it doesn't count "said" or "fair". Spot-check a few matched ids (`own_stats.json` → `skills[].ids`).

## Lessons Learned

- (2026-12-13) Indeed Hiring Lab sector series ARE seasonally adjusted (per the job_postings_tracker README); don't label them otherwise. In alt text, say "near their highs in January 2022", not "peaked": the true peaks fall on other dates.
- (2026-12-13) Always use `--phrase`. Word matching let "Data Center Commissioning Engineer", network jobs and "Analyst IV Data" into the samples; requiring the exact phrase ("data engineer" / "data analyst") removed them without a long exclude list. Say "titles containing the phrase ..." in the method.
- (2026-12-13) The first run hit the Indeed rate limit ("Rate limit exceeded for account ... on toolset claude") after ~38 calls from 3 parallel agents: 28 searches + 10 details. Budget searches first, then details slowly.
- (2026-12-13) Indeed `search_jobs` gives ~10 postings per call, including months-old posts and the same gig repeated across cities. `get_job_details` returns the header fields followed by the full description.
- (2026-12-13) BLS has no single "data analyst" occupation code. Name the SOC code used next to any BLS pay figure.
- (2026-12-14) The Indeed rate limit can block a run that has made no Indeed calls: it is account-wide, so other sessions or tabs on the same account use it up. The connector then fails to load at all (error -32429, "Try again in N seconds"), and N keeps resetting, so don't trust it. Every reconnect attempt may count against the limit too. Don't retry in a tight loop: run 1 retry after 3 minutes, then 1 after 10 minutes, then pause and ask the owner (close other sessions, wait longer, or build from primary sources only). Primary-source research (step 4) doesn't need Indeed, so do it while waiting.
- (2026-12-15) The limit also hits sequential calls: 46 calls one at a time (34 searches + 12 details, a few seconds apart) triggered it, and it had not cleared 15 minutes later. Budget about 40 calls per session. Spend fewer on searches (about 10–12 per role; extra metros past ~12 mostly return off-phrase titles) and save the rest for details on the most recent matching postings.
- (2026-12-15) `skill_counts.py` matches anywhere in the description, including the "about the company" text ("Partnerships with Microsoft and Databricks", "Unlike traditional LLM companies"). Before using counts, check each match is about the job; correct by hand and say so in the method. The independent fact-check caught this (Databricks 9 → 8 of 11).
- (2026-12-14, Run C) Run B left two "Senior Snowflake Data Engineer (GenAI & Cortex AI)" postings in the pay sample: same title and city (Boston), two staffing firms (JOBSEARCH_648 posted Dec 7, $40–60/hr; JOBSEARCH_649 posted Dec 3, $50–60/hr). Company+title dedupe can't catch this. Dropping 648 changed the data engineer pay sample from n=33 to 32, the median from $155,450 to $155,725, p25 from $126,650 to $129,162 and p75 from $189,500 to $191,019. Dropping either one gives the same median and quartiles. Skill counts were unchanged (neither posting was among the 11 descriptions). Before using the pay numbers, scan the sample for the same title in the same city.
- (2026-12-14, Run C) The rank "weakest of 47 categories" comes from the saved sector CSV (`total postings` on the latest date). Recompute it each issue; don't carry it over.
