"""Negative tests for newsletter_schema: each broken fixture must fail with a clear message.

Run: python tools/tests/test_schema.py
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pydantic import ValidationError  # noqa: E402

from newsletter_schema import Content  # noqa: E402

BASE = json.loads((Path(__file__).parent / "sample_content.json").read_text(encoding="utf-8"))
LESSON = json.loads((Path(__file__).parent / "sample_lesson.json").read_text(encoding="utf-8"))


def mutate(fn, base=None):
    d = copy.deepcopy(base or BASE)
    fn(d)
    return d


def vis(d, vid):
    return next(v for v in d["visuals"] if v["id"] == vid)


CASES = {
    "image prompt asks for a chart with numbers":
        lambda d: vis(d, "art_pipeline").update(prompt="A bar chart showing 45% growth"),
    "chart has no source/method ref":
        lambda d: vis(d, "postings_trend").pop("source_ref"),
    "source_type news":
        lambda d: vis(d, "salary_compare").update(source_type="news"),
    "source not primary":
        lambda d: d["sources"][0].update(kind="news"),
    "source_ref does not resolve":
        lambda d: vis(d, "postings_trend").update(source_ref="s99"),
    "section visual_id does not resolve":
        lambda d: d["sections"][0].update(visual_id="nope"),
    "series length mismatch":
        lambda d: vis(d, "postings_trend")["data"]["series"][0]["values"].pop(),
    "header art (the header holds only the logo)":
        lambda d: vis(d, "art_pipeline").update(role="header"),
    "chart in two sections":
        lambda d: d["sections"][1].update(visual_id="postings_trend"),
    "chart in no section":
        lambda d: d["sections"][0].pop("visual_id"),
    "standard with stat cards":
        lambda d: d.update(stats=[{"label": "x", "value": "1", "source_type": "primary", "source_ref": "s1"}]),
    "standard with 2 in_this_issue items":
        lambda d: d["in_this_issue"].pop(),
    "highlight is not a series":
        lambda d: vis(d, "postings_trend").update(highlight="Nope"),
    "missing required field":
        lambda d: d.pop("title"),
    "unknown publication":
        lambda d: d.update(publication="nope"),
    "format does not match publication":
        lambda d: d.update(format="lesson", learned_html="<p>x</p>", action="x"),
}

LESSON_CASES = {
    "lesson missing action": lambda d: d.pop("action"),
    "lesson missing learned_html": lambda d: d.pop("learned_html"),
    "lesson with no sourced stat or chart": lambda d: (d.update(stats=[], sections=[{"heading": "h", "body_html": "<p>b</p>"}]),
                                                      d.update(visuals=[v for v in d["visuals"] if v["type"] == "image"])),
}


def main():
    Content.model_validate(BASE)
    print("PASS  valid fixture validates (incl. my_take)")
    Content.model_validate(LESSON)
    print("PASS  valid lesson fixture validates")
    failed = 0
    cases = [(n, f, BASE) for n, f in CASES.items()] + [(n, f, LESSON) for n, f in LESSON_CASES.items()]
    for name, fn, base in cases:
        try:
            Content.model_validate(mutate(fn, base))
            print(f"FAIL  {name}: was accepted")
            failed += 1
        except ValidationError as e:
            msg = e.errors()[0]["msg"]
            print(f"PASS  {name}\n        -> {msg[:150]}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
