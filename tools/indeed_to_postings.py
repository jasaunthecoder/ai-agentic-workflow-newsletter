"""Convert saved Indeed connector search results into postings.json for posting_stats.py.

Claude saves each `search_jobs` result verbatim (the markdown text) to
  .tmp/<slug>/raw/indeed__<query>__<location>.md
(query and location with spaces as '-'), and each `get_job_details` result verbatim to
  .tmp/<slug>/raw/indeed_detail__<query>__<JobId>.md   (adds the full description, for skill_counts.py)
(Job ids are only unique within one search session, so descriptions match on query + id.)
then runs:
  python tools/indeed_to_postings.py <slug>
This parses every raw file deterministically, so no posting is retyped by hand.
Output: .tmp/<slug>/postings.json (merged with any existing records; same job id kept once)
"""
import json
import re
import sys
from datetime import datetime

from _common import TMP

FIELD = re.compile(r"\*\*(Job Title|Job Id|Company|Location|Posted on|Job Type|Compensation|View Job URL):\*\*\s*(.*)")


def parse_date(s: str):
    s = s.strip()
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def parse_file(path) -> list[dict]:
    m = re.match(r"indeed__(.+?)__(.+)\.md$", path.name)
    if not m:
        raise SystemExit(f"Bad raw file name {path.name}; expected indeed__<query>__<location>.md")
    query, searched_loc = m.group(1).replace("-", " "), m.group(2).replace("-", " ")
    text = unwrap(path.read_text(encoding="utf-8"))
    records, cur = [], {}
    for line in text.splitlines():
        f = FIELD.search(line)
        if not f:
            continue
        key, val = f.group(1), f.group(2).strip()
        if key == "Job Title" and cur:
            records.append(cur)
            cur = {}
        cur[key] = val
    if cur:
        records.append(cur)
    out = []
    for r in records:
        comp = r.get("Compensation", "")
        out.append({
            "id": r.get("Job Id"),
            "query": query,
            "searched_location": searched_loc,
            "title": r.get("Job Title", ""),
            "company": r.get("Company", ""),
            "location": r.get("Location", ""),
            "posted_date": parse_date(r.get("Posted on", "")),
            "job_type": r.get("Job Type", "N/A"),
            "salary_text": "" if comp in ("", "N/A") else comp,
            "url": r.get("View Job URL"),
            "source": "Indeed (via Claude Indeed connector)",
        })
    return out


def unwrap(text: str) -> str:
    try:  # the connector returns {"result": "..."}; accept either form
        return json.loads(text)["result"]
    except (ValueError, KeyError, TypeError):
        return text


def parse_detail(path) -> dict:
    """Job details: header fields, then the free-text description after the last field line."""
    lines = unwrap(path.read_text(encoding="utf-8")).splitlines()
    fields, last = {}, -1
    for i, line in enumerate(lines):
        f = FIELD.search(line)
        if f:
            fields[f.group(1)] = f.group(2).strip()
            last = i
    desc = "\n".join(ln.strip() for ln in lines[last + 1:]).strip()
    parts = path.stem.split("__")  # indeed_detail__<query>__<JobId>
    query = parts[1].replace("-", " ") if len(parts) == 3 else None
    return {"id": fields.get("Job Id") or parts[-1], "query": query, "description": desc,
            "posted_date": parse_date(fields.get("Posted on", "")), "job_type": fields.get("Job Type")}


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    idir = TMP / sys.argv[1]
    raw_files = sorted(f for f in (idir / "raw").glob("indeed__*.md"))
    if not raw_files:
        raise SystemExit(f"No raw Indeed files in {idir / 'raw'}")
    out_path = idir / "postings.json"
    existing = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else []
    by_id = {(p["id"], p["query"]): p for p in existing}
    for f in raw_files:
        recs = parse_file(f)
        for r in recs:
            by_id.setdefault((r["id"], r["query"]), r)
        print(f"{f.name}: {len(recs)} postings")
    postings = list(by_id.values())
    details = sorted((idir / "raw").glob("indeed_detail__*.md"))
    n_desc = 0
    for f in details:
        d = parse_detail(f)
        for p in postings:
            if p["id"] == d["id"] and (d["query"] is None or p["query"] == d["query"]):
                p["description"] = d["description"]
                n_desc += 1
    if details:
        print(f"{len(details)} detail file(s) -> descriptions added to {n_desc} posting record(s)")
    out_path.write_text(json.dumps(postings, indent=2), encoding="utf-8")
    with_sal = sum(1 for p in postings if p.get("salary_text"))
    print(f"Wrote {len(postings)} postings ({with_sal} with salary) -> {out_path}")


if __name__ == "__main__":
    main()
