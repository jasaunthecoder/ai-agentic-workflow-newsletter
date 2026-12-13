"""Schema for .tmp/<slug>/content.json, the contract between Claude and the tools.

Hard rules enforced here:
  * Every stat and chart is `primary` (source_ref -> a primary source) or
    `own_analysis` (method_ref -> a methods[] entry). News is never a source.
  * Image prompts must not ask for numbers, text or data visuals: those are
    matplotlib-only.

Usage:  python tools/newsletter_schema.py <slug | path/to/content.json>
"""
import json
import re
import sys
from pathlib import Path
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from _common import TMP
from publication import load_publication, publication_ids
from style import load_style, use_brand

FORBIDDEN_IN_PROMPT = re.compile(
    r"\d|%|\$|\b(charts?|graphs?|plots?|statistics?|stats?|infographics?|percent(age)?s?|"
    r"salar(y|ies)|figures?|numbers?|digits?|data ?viz|dashboards?|diagrams?|tables?|"
    r"text|words?|letters?|captions?|labels?|titles?)\b",
    re.IGNORECASE,
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Strict):
    id: str
    title: str
    publisher: str
    url: str
    accessed: str
    kind: Literal["primary"] = Field(
        description="Only primary sources (government data, official reports, original surveys) "
        "may be cited. News/blogs are leads only and stay in research.md."
    )


class Method(Strict):
    id: str
    description: str
    data_source: str
    query: str
    n_used: int = Field(ge=1)
    n_excluded: int = Field(ge=0)
    date_range: str
    computed_by: str = "tools/posting_stats.py"
    output_file: Optional[str] = None


class Sourced(Strict):
    source_type: Literal["primary", "own_analysis"]
    source_ref: Optional[str] = None
    method_ref: Optional[str] = None

    @model_validator(mode="after")
    def _ref_matches_type(self):
        if self.source_type == "primary" and not self.source_ref:
            raise ValueError("source_type 'primary' needs a source_ref")
        if self.source_type == "own_analysis" and not self.method_ref:
            raise ValueError("source_type 'own_analysis' needs a method_ref")
        return self


class Stat(Sourced):
    label: str
    value: str
    context: str = ""


class Series(Strict):
    name: str
    values: list[Optional[float]]


class ChartData(Strict):
    labels: list[str] = Field(min_length=1)
    series: list[Series] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def _lengths(self):
        for s in self.series:
            if len(s.values) != len(self.labels):
                raise ValueError(
                    f"series '{s.name}' has {len(s.values)} values but there are {len(self.labels)} labels"
                )
        return self


class ChartVisual(Sourced):
    id: str
    type: Literal["chart"]
    chart_kind: Literal["bar", "hbar", "line", "donut", "comparison"]
    title: str
    subtitle: str = ""
    data: ChartData
    unit: str = ""
    value_prefix: str = ""
    value_decimals: int = Field(default=0, ge=0, le=3)
    alt: str
    note: str = ""


class ImageVisual(Strict):
    id: str
    type: Literal["image"]
    role: Literal["header", "section"]
    prompt: str = Field(min_length=10)
    use_mascot: bool = True
    alt: str

    @field_validator("prompt")
    @classmethod
    def _no_data_in_prompt(cls, v: str) -> str:
        hits = sorted({m.group(0) for m in FORBIDDEN_IN_PROMPT.finditer(v)})
        if hits:
            raise ValueError(
                f"image prompts may not ask for numbers, text or data visuals (found: {hits}). "
                "Use a chart visual for any data; describe only a scene/mood here."
            )
        return v


Visual = Annotated[Union[ChartVisual, ImageVisual], Field(discriminator="type")]


class Section(Strict):
    heading: str
    body_html: str = Field(description="Sourced facts only. Opinion goes in my_take.")
    visual_id: Optional[str] = None
    my_take: Optional[str] = Field(default=None, description="Jasaun's opinion, rendered under a 'My take' label")
    pdf_body_html: Optional[str] = Field(
        default=None,
        description="Optional shorter version of body_html for the 1-2 page PDF. Same rules: sourced facts "
        "only, every number also in body_html. Falls back to body_html when absent.")


class CTA(Strict):
    text: str
    url: str


class Content(Strict):
    publication: str
    format: Literal["standard", "lesson"] = "standard"
    title: str
    subtitle: str = ""
    preheader: str = ""
    date: str
    topic: str
    intro: str
    tldr: list[str] = Field(min_length=1, max_length=5)
    sections: list[Section] = Field(min_length=1)
    stats: list[Stat] = Field(default_factory=list, max_length=6)
    visuals: list[Visual] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    methods: list[Method] = Field(default_factory=list)
    takeaways: list[str] = Field(default_factory=list, description="Rendered as 'Your moves · My take'")
    learned_html: Optional[str] = Field(default=None, description="lesson format: What I learned")
    action: Optional[str] = Field(default=None, description="lesson format: one action for the reader")
    cta: Optional[CTA] = None

    @model_validator(mode="after")
    def _cross_refs(self):
        problems = []
        if self.publication not in publication_ids():
            problems.append(f"publication '{self.publication}' has no config in config/publications/ or config/private/publications/ "
                            f"(known: {publication_ids()})")
        else:
            pub_format = load_publication(self.publication).format
            if pub_format != self.format:
                problems.append(f"format '{self.format}' does not match publication format '{pub_format}'")
        if self.format == "lesson":
            if not self.learned_html:
                problems.append("lesson format needs learned_html (What I learned)")
            if not self.action:
                problems.append("lesson format needs action (one action for the reader)")
            if not self.stats and not self.charts():
                problems.append("lesson format needs at least one sourced stat or chart (What the data says)")
        source_ids = [s.id for s in self.sources]
        method_ids = [m.id for m in self.methods]
        visual_ids = [v.id for v in self.visuals]
        for name, ids in (("sources", source_ids), ("methods", method_ids), ("visuals", visual_ids)):
            dupes = {i for i in ids if ids.count(i) > 1}
            if dupes:
                problems.append(f"duplicate {name} ids: {sorted(dupes)}")

        def check(item, where):
            if item.source_ref and item.source_ref not in source_ids:
                problems.append(f"{where}: source_ref '{item.source_ref}' is not in sources[]")
            if item.method_ref and item.method_ref not in method_ids:
                problems.append(f"{where}: method_ref '{item.method_ref}' is not in methods[]")

        for i, st in enumerate(self.stats):
            check(st, f"stats[{i}] '{st.label}'")
        for v in self.visuals:
            if isinstance(v, ChartVisual):
                check(v, f"visual '{v.id}'")
        for i, sec in enumerate(self.sections):
            if sec.visual_id and sec.visual_id not in visual_ids:
                problems.append(f"sections[{i}]: visual_id '{sec.visual_id}' is not in visuals[]")

        images = [v for v in self.visuals if isinstance(v, ImageVisual)]
        headers = [v for v in images if v.role == "header"]
        if len(headers) > 1:
            problems.append(f"only one header image allowed, found {len(headers)}")
        for h in headers:
            if any(sec.visual_id == h.id for sec in self.sections):
                problems.append(f"header image '{h.id}' is placed automatically; don't attach it to a section")
        cap = load_style()["kie"]["max_images_per_issue"]
        if len(images) > cap:
            problems.append(f"{len(images)} images exceeds max_images_per_issue ({cap})")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    # helpers
    def charts(self) -> list[ChartVisual]:
        return [v for v in self.visuals if isinstance(v, ChartVisual)]

    def images(self) -> list[ImageVisual]:
        return [v for v in self.visuals if isinstance(v, ImageVisual)]

    def visual(self, vid: str):
        return next((v for v in self.visuals if v.id == vid), None)


def issue_dir(slug_or_path: str) -> Path:
    p = Path(slug_or_path)
    if p.suffix == ".json":
        return p.resolve().parent
    return TMP / slug_or_path


def load_content(slug_or_path: str) -> Content:
    p = Path(slug_or_path)
    path = p if p.suffix == ".json" else TMP / slug_or_path / "content.json"
    if not path.exists():
        raise SystemExit(f"content.json not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise SystemExit(f"{path} is not valid JSON: {e}")
    try:
        content = Content.model_validate(raw)
        use_brand(load_publication(content.publication).brand)
        return content
    except ValidationError as e:
        lines = [f"content.json failed validation ({e.error_count()} problem(s)): {path}"]
        for err in e.errors():
            loc = ".".join(str(x) for x in err["loc"])
            lines.append(f"  - {loc or '(root)'}: {err['msg']}")
        raise SystemExit("\n".join(lines))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    c = load_content(sys.argv[1])
    print(f"OK: '{c.title}': {len(c.sections)} sections, {len(c.stats)} stats, "
          f"{len(c.charts())} charts, {len(c.images())} images, {len(c.sources)} sources, {len(c.methods)} methods")
