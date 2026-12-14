"""Compute our own salary stats from collected job postings.

Input:  .tmp/<slug>/postings.json  (list of postings collected in-session, e.g. via the
        Indeed connector). Each record:
          {"id", "query", "title", "company", "location", "posted_date": "YYYY-MM-DD",
           "salary_min", "salary_max", "salary_period": "year|month|week|day|hour",
           "salary_text": "$45 - $55 an hour", "url"}
        Give either numeric salary_min/max + salary_period, or salary_text (parsed here).
Output: .tmp/<slug>/own_stats.json

Usage:
  python tools/posting_stats.py <slug> --query "data analyst" [--query "data engineer"]
         [--exclude intern,director,trainer] [--since 2026-10-01]
         [--exclude-job-type part-time,internship,temporary] [--input path/to/postings.json]
         [--drop-ids JOBSEARCH_648,...]   # manual drops, e.g. a duplicate repost the dedupe missed

Rules (deterministic, so the numbers are reproducible):
  * keep postings whose `query` matches and whose title contains every word of the query
  * drop titles containing any --exclude term
  * drop postings older than --since, or whose job_type is in --exclude-job-type
  * dedupe on company + title (one job advertised in many cities counts once)
  * drop --drop-ids by hand (e.g. the same job reposted by two staffing firms); logged as
    "manual drop: duplicate repost" so n_excluded still adds up
  * annualize: hour x2080, day x260, week x52, month x12
  * one value per posting = midpoint of min/max (or the single bound given)
  * drop postings with no salary, or an annual value outside 15,000-1,000,000
"""
import argparse
import json
import re
import statistics
from datetime import date

from _common import TMP

ANNUALIZE = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}
PERIOD_WORDS = {
    "year": "year", "yr": "year", "annual": "year", "annually": "year",
    "month": "month", "mo": "month", "week": "week", "wk": "week",
    "day": "day", "daily": "day", "hour": "hour", "hr": "hour", "hourly": "hour",
}
MONEY = re.compile(r"\$\s?([\d,]+(?:\.\d+)?)\s*([kK])?")
PLAUSIBLE = (15_000, 1_000_000)


def parse_salary_text(text: str):
    """'$45 - $55 an hour' -> (45, 55, 'hour'). Returns (None, None, None) if unparseable."""
    if not text:
        return None, None, None
    amounts = [float(n.replace(",", "")) * (1000 if k else 1) for n, k in MONEY.findall(text)]
    if not amounts:
        return None, None, None
    period = None
    for word in re.findall(r"[a-zA-Z]+", text.lower()):
        if word in PERIOD_WORDS:
            period = PERIOD_WORDS[word]
            break
    low = text.lower()
    if len(amounts) == 1:
        if low.strip().startswith("up to"):
            return None, amounts[0], period
        return amounts[0], None, period
    return min(amounts[:2]), max(amounts[:2]), period


def annual_value(p: dict):
    lo, hi, period = p.get("salary_min"), p.get("salary_max"), p.get("salary_period")
    basis = "numeric"
    if lo is None and hi is None:
        lo, hi, parsed_period = parse_salary_text(p.get("salary_text", ""))
        period = period or parsed_period
        basis = "parsed text"
    if lo is None and hi is None:
        return None, "no salary"
    if period not in ANNUALIZE:
        return None, f"unknown salary period ({period!r})"
    if lo is not None and hi is not None:
        mid, how = (lo + hi) / 2, "midpoint"
    else:
        mid, how = (lo if lo is not None else hi), ("min only" if lo is not None else "max only")
    return round(mid * ANNUALIZE[period], 2), f"{basis}, {how}, per {period}"


def title_matches(title: str, query: str, phrase: bool = False) -> bool:
    """Word mode: every query word appears somewhere in the title.
    Phrase mode: the query appears as one contiguous phrase (e.g. 'data engineer' but not
    'Data Center Commissioning Engineer')."""
    t = title.lower()
    if phrase:
        words = r"\W+".join(re.escape(w) for w in query.lower().split())
        return re.search(rf"\b{words}\b", t) is not None
    return all(re.search(rf"\b{re.escape(w)}\b", t) for w in query.lower().split())


def query_pool(postings: list, query: str) -> list:
    return [p for p in postings if (p.get("query") or query).lower() == query.lower()]


def base_filter(p: dict, query: str, exclude: list[str], since, bad_types, seen: set,
                phrase: bool = False, drop_ids=()):
    """Shared selection rules (posting_stats + skill_counts). Returns an exclusion reason or None.
    Adds the posting's dedupe key to `seen` when it is kept."""
    title = p.get("title", "")
    key = (p.get("company", "").strip().lower(), title.strip().lower())
    jt = (p.get("job_type") or "").strip().lower()
    if p.get("id") in drop_ids:
        return "manual drop: duplicate repost"
    if since and p.get("posted_date") and p["posted_date"] < since:
        return f"posted before {since}"
    if jt and any(jt == b.lower() for b in bad_types):
        return f"job type {jt}"
    if not title_matches(title, query, phrase):
        return "title does not match query"
    if any(x and x.lower() in title.lower() for x in exclude):
        return "title has excluded term"
    if key in seen:
        return "duplicate (company+title)"
    seen.add(key)
    return None


def analyse(postings: list, query: str, exclude: list[str], since: str = None,
            bad_types: list[str] = (), phrase: bool = False, drop_ids=()) -> dict:
    pool = query_pool(postings, query)
    excluded, used, seen = [], [], set()
    for p in pool:
        title = p.get("title", "")
        reason = base_filter(p, query, exclude, since, bad_types, seen, phrase, drop_ids)
        if reason is None:
            value, basis = annual_value(p)
            if value is None:
                reason = basis
            elif not PLAUSIBLE[0] <= value <= PLAUSIBLE[1]:
                reason = f"implausible annual salary ({value:,.0f})"
        if reason:
            excluded.append({"id": p.get("id"), "title": title, "reason": reason})
        else:
            used.append({**{k: p.get(k) for k in ("id", "title", "company", "location", "posted_date", "url")},
                         "annual_salary": value, "basis": basis})

    reasons = {}
    for e in excluded:
        key = e["reason"].split(" (")[0]
        reasons[key] = reasons.get(key, 0) + 1
    result = {
        "query": query,
        "title_rule": "exact phrase" if phrase else "all words",
        "exclude_terms": exclude,
        "since": since,
        "excluded_job_types": list(bad_types),
        "dropped_ids": list(drop_ids),
        "n_collected": len(pool),
        "n_used": len(used),
        "n_excluded": len(excluded),
        "excluded_by_reason": reasons,
    }
    if not used:
        result["warning"] = "no usable postings with salary; do not publish a number"
        return result
    vals = sorted(u["annual_salary"] for u in used)
    dates = sorted(u["posted_date"] for u in used if u.get("posted_date"))
    q = statistics.quantiles(vals, n=4, method="inclusive") if len(vals) >= 2 else [vals[0]] * 3
    result.update({
        "median": round(statistics.median(vals), 0),
        "p25": round(q[0], 0),
        "p75": round(q[2], 0),
        "min": round(vals[0], 0),
        "max": round(vals[-1], 0),
        "mean": round(statistics.fmean(vals), 0),
        "date_range": f"{dates[0]} to {dates[-1]}" if dates else "unknown",
        "n_missing_date": len(used) - len(dates),
        "small_sample_warning": len(used) < 30,
        "used": used,
        "excluded": excluded,
    })
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slug")
    ap.add_argument("--query", action="append", required=True)
    ap.add_argument("--exclude", default="", help="comma-separated title terms to drop, e.g. intern,director")
    ap.add_argument("--since", help="drop postings posted before this date (YYYY-MM-DD)")
    ap.add_argument("--phrase", action="store_true",
                    help="title must contain the query as one contiguous phrase (recommended)")
    ap.add_argument("--exclude-job-type", default="part-time,internship,temporary",
                    help="comma-separated job types to drop (default: part-time,internship,temporary)")
    ap.add_argument("--input", help="postings.json path (default .tmp/<slug>/postings.json)")
    ap.add_argument("--drop-ids", default="", help="comma-separated posting ids to drop by hand (duplicate reposts)")
    args = ap.parse_args()

    out_dir = TMP / args.slug
    out_dir.mkdir(parents=True, exist_ok=True)
    src = args.input or out_dir / "postings.json"
    with open(src, encoding="utf-8") as f:
        postings = json.load(f)
    exclude = [x.strip() for x in args.exclude.split(",") if x.strip()]
    bad_types = [x.strip() for x in args.exclude_job_type.split(",") if x.strip()]
    drop_ids = [x.strip() for x in args.drop_ids.split(",") if x.strip()]

    out = out_dir / "own_stats.json"
    report = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    report.update({"collected_on": date.today().isoformat(), "input_file": str(src),
                   "results": {q: analyse(postings, q, exclude, args.since, bad_types, args.phrase, drop_ids) for q in args.query}})
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    for q, r in report["results"].items():
        print(f"[{q}] collected {r['n_collected']}, used {r['n_used']}, excluded {r['n_excluded']} {r['excluded_by_reason']}")
        if "median" in r:
            print(f"    median ${r['median']:,.0f} | p25 ${r['p25']:,.0f} | p75 ${r['p75']:,.0f} | "
                  f"range ${r['min']:,.0f}-${r['max']:,.0f} | posted {r['date_range']}")
            if r["small_sample_warning"]:
                print("    WARNING: fewer than 30 postings; call it a small snapshot in the copy")
        else:
            print(f"    {r['warning']}")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
