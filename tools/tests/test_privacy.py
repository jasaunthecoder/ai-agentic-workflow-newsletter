"""Tests for privacy_scan (uses a temporary private folder, never the real lists).

Run: python tools/tests/test_privacy.py
"""
import copy
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import privacy_scan  # noqa: E402
from newsletter_schema import Content  # noqa: E402

HERE = Path(__file__).parent
BASE = json.loads((HERE / "sample_content.json").read_text(encoding="utf-8"))
LESSON = json.loads((HERE / "sample_lesson.json").read_text(encoding="utf-8"))
failed = 0


def run(name, data, mode, expect_block, deny=(), allow=(), expect_rule=None):
    global failed
    with tempfile.TemporaryDirectory() as tmp:
        privacy_scan.PRIVATE = Path(tmp)
        (Path(tmp) / "privacy_terms.txt").write_text("\n".join(["# test"] + list(deny)), encoding="utf-8")
        (Path(tmp) / "privacy_allowlist.txt").write_text("\n".join(["# test"] + list(allow)), encoding="utf-8")
        hits = privacy_scan.scan(Content.model_validate(data), mode)
    blocked = bool(hits)
    ok = blocked == expect_block and (expect_rule is None or any(h["rule"] == expect_rule for h in hits))
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {'block' if blocked else 'pass'} "
          f"{[(h['rule'], h['term']) for h in hits][:4]}")


def edit(base, fn):
    d = copy.deepcopy(base)
    fn(d)
    return d


# ---- basic (data jobs) ----
run("basic: clean fixture passes", BASE, "basic", False)
run("basic: sourced-style $ in body text passes",
    edit(BASE, lambda d: d["sections"][0].update(body_html="<p>BLS reports a median of $85,000.</p>")), "basic", False)
run("basic: email blocks",
    edit(BASE, lambda d: d["sections"][0].update(body_html="<p>Write to someone@example.com</p>")), "basic", True, expect_rule="email")
run("basic: phone blocks",
    edit(BASE, lambda d: d.update(intro="<p>Call 555-123-4567 today.</p>")), "basic", True, expect_rule="phone")
run("basic: denylisted name blocks",
    edit(BASE, lambda d: d["sections"][1].update(my_take="Jane Doe agrees with this.")), "basic", True,
    deny=["Jane Doe"], expect_rule="denylist")
run("basic: term on deny AND allow list is still flagged",
    edit(BASE, lambda d: d["sections"][1].update(my_take="Jane Doe agrees.")), "basic", True,
    deny=["Jane Doe"], allow=["Jane Doe"], expect_rule="denylist")

# ---- strict (lesson format) ----
run("strict: clean lesson passes", LESSON, "strict", False)
run("strict: $85,000 in body text blocks",
    edit(LESSON, lambda d: d.update(learned_html="<p>I spent $85,000 on this.</p>")), "strict", True,
    expect_rule="dollar outside sourced stat/chart")
run("strict: $85K in a sourced stat card passes",
    edit(LESSON, lambda d: d["stats"][0].update(value="$85K")), "strict", False)
run("strict: private-context word blocks",
    edit(LESSON, lambda d: d.update(action="Follow up with your leads this week.")), "strict", True,
    expect_rule="private-context word")
run("strict: name-like phrase blocks",
    edit(LESSON, lambda d: d.update(learned_html="<p>A call with Maria Lopez changed my view.</p>")), "strict", True,
    expect_rule="name-like phrase")
run("strict: allowlisted place is not flagged",
    edit(LESSON, lambda d: d.update(learned_html="<p>Teams in Salt Lake moved faster.</p>")), "strict", False,
    allow=["Salt Lake"])

sys.exit(1 if failed else 0)
