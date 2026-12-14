"""Share of job postings that mention each skill: our own skills-demand and AI-mention stats.

Usage:
  python tools/skill_counts.py <slug> --query "data analyst" [--query "data engineer"]
         [--exclude trainer,intern] [--since 2026-09-15]
         [--exclude-job-type part-time,internship,temporary] [--input postings.json]
         [--drop-ids JOBSEARCH_648,...]
Input:  .tmp/<slug>/postings.json with `description` filled (save get_job_details results as
        raw/indeed_detail__<JobId>.md, then run indeed_to_postings.py)
Skills: config/skills.json
Output: merged into .tmp/<slug>/own_stats.json under "skills": {query: {...}}

Selection uses the same filters/dedupe as posting_stats.py (base_filter). A posting
counts for a skill if its description matches any of the skill's patterns (once per posting).
Share = postings mentioning the skill / postings with a description.
"""
import argparse
import json
import re
from datetime import date

from _common import ROOT, TMP
from posting_stats import base_filter, query_pool

SKILLS_PATH = ROOT / "config" / "skills.json"


def compile_skills():
    spec = json.loads(SKILLS_PATH.read_text(encoding="utf-8"))["skills"]
    out = []
    for s in spec:
        flags = 0 if s.get("case_sensitive") else re.IGNORECASE
        pats = [rf"(?<![\w-]){p}(?![\w-])" for p in s["patterns"]]
        out.append((s["name"], re.compile("|".join(pats), flags)))
    return out


def count(postings, query, exclude, since, bad_types, phrase=False, drop_ids=()):
    skills = compile_skills()
    seen, kept, excluded = set(), [], {}
    for p in query_pool(postings, query):
        reason = base_filter(p, query, exclude, since, bad_types, seen, phrase, drop_ids)
        if reason is None and not (p.get("description") or "").strip():
            reason = "no description fetched"
        if reason:
            key = reason.split(" (")[0]
            excluded[key] = excluded.get(key, 0) + 1
        else:
            kept.append(p)
    n = len(kept)
    result = {"query": query, "n_with_description": n, "excluded_by_reason": excluded,
              "since": since, "title_rule": "exact phrase" if phrase else "all words", "exclude_terms": exclude, "excluded_job_types": list(bad_types),
              "dropped_ids": list(drop_ids)}
    if not n:
        result["warning"] = "no postings with descriptions; do not publish skill shares"
        return result
    rows = []
    for name, rx in skills:
        hits = [p["id"] for p in kept if rx.search(p["description"])]
        rows.append({"skill": name, "postings": len(hits), "share_pct": round(100 * len(hits) / n, 1),
                     "ids": hits})
    dates = sorted(p["posted_date"] for p in kept if p.get("posted_date"))
    result.update({
        "date_range": f"{dates[0]} to {dates[-1]}" if dates else "unknown",
        "small_sample_warning": n < 30,
        "skills": sorted(rows, key=lambda r: -r["share_pct"]),
    })
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slug")
    ap.add_argument("--query", action="append", required=True)
    ap.add_argument("--exclude", default="")
    ap.add_argument("--since")
    ap.add_argument("--phrase", action="store_true")
    ap.add_argument("--exclude-job-type", default="part-time,internship,temporary")
    ap.add_argument("--input")
    ap.add_argument("--drop-ids", default="")
    args = ap.parse_args()

    out_dir = TMP / args.slug
    out_dir.mkdir(parents=True, exist_ok=True)
    src = args.input or out_dir / "postings.json"
    postings = json.loads(open(src, encoding="utf-8").read())
    exclude = [x.strip() for x in args.exclude.split(",") if x.strip()]
    bad = [x.strip() for x in args.exclude_job_type.split(",") if x.strip()]
    drop_ids = [x.strip() for x in args.drop_ids.split(",") if x.strip()]

    out = out_dir / "own_stats.json"
    report = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    report["skills_collected_on"] = date.today().isoformat()
    report["skills"] = {q: count(postings, q, exclude, args.since, bad, args.phrase, drop_ids) for q in args.query}
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    for q, r in report["skills"].items():
        print(f"[{q}] {r['n_with_description']} postings with descriptions; excluded {r['excluded_by_reason']}")
        for row in r.get("skills", []):
            print(f"    {row['skill']:<24} {row['share_pct']:>5}%  ({row['postings']})")
        if r.get("small_sample_warning"):
            print("    WARNING: fewer than 30 postings; call it a small snapshot in the copy")
        if r.get("warning"):
            print(f"    {r['warning']}")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
