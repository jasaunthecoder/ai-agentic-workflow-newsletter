"""Render every chart visual in content.json as a branded PNG, from real data only.

Light theme (Run C): white background, navy and gray marks, one highlight (magenta) for the
series or bar named in the chart's `highlight` field. Values and labels use text inks, never
the series colour.

Usage: python tools/make_charts.py <slug | path/to/content.json>
Output: <issue dir>/img/<visual id>.png  (1200 x 720 px)
"""
import textwrap
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

from newsletter_schema import ChartVisual, Content, issue_dir, load_content  # noqa: E402
from style import chart_rcparams, headline_font, load_style  # noqa: E402


def fmt_value(v: float, chart: ChartVisual, compact: bool = True) -> str:
    if v is None:
        return ""
    if compact and abs(v) >= 1_000_000:
        num = f"{v / 1_000_000:.1f}M"
    elif compact and abs(v) >= 10_000:
        num = f"{v / 1000:.0f}K"
    else:
        num = f"{v:,.{chart.value_decimals}f}"
    return f"{chart.value_prefix}{num}{chart.unit}"


def source_line(chart: ChartVisual, content: Content) -> str:
    if chart.source_type == "primary":
        s = next(s for s in content.sources if s.id == chart.source_ref)
        return f"Source: {s.publisher}, {s.title}"
    m = next(m for m in content.methods if m.id == chart.method_ref)
    return f"Source: GOAT Mode analysis of {m.n_used} postings ({m.query}), posted {m.date_range}"


def frame(fig, chart: ChartVisual, content: Content):
    c = load_style()["charts"]
    fig.text(0.04, 0.94, chart.title, fontsize=16.5, color=c["text"], fontfamily=headline_font(), fontweight=700,
             ha="left", va="top")
    if chart.subtitle:
        fig.text(0.04, 0.85, chart.subtitle, fontsize=12, color=c["muted"], ha="left", va="top")
    fig.text(0.04, 0.025, footer_text(chart, content), fontsize=9, color=c["muted"], ha="left", va="bottom",
             linespacing=1.3)


FOOT_WRAP = 112  # characters per footer line at 9pt on a 1200px-wide chart


def footer_text(chart: ChartVisual, content: Content) -> str:
    """Source line + note, wrapped so nothing is clipped at the right edge."""
    foot = source_line(chart, content) + (f"  ·  {chart.note}" if chart.note else "")
    return "\n".join(textwrap.wrap(foot, FOOT_WRAP))


def thin_xticks(fig, ax, gap_px=10):
    """Hide every other x tick label (keeping the last) until none overlap."""
    labels = ax.get_xticklabels()
    for step in (1, 2, 3, 4):
        keep = {i for i in range(len(labels)) if (len(labels) - 1 - i) % step == 0}
        for i, t in enumerate(labels):
            t.set_visible(i in keep)
        fig.canvas.draw()
        r = fig.canvas.get_renderer()
        boxes = [labels[i].get_window_extent(r) for i in sorted(keep)]
        if all(b.x0 - a.x1 >= gap_px for a, b in zip(boxes, boxes[1:])):
            return


def fit_right(fig, ax, texts, margin=0.965):
    """Shrink the axes until every end label sits inside the figure (labels are in data coords)."""
    for _ in range(4):
        fig.canvas.draw()
        r = fig.canvas.get_renderer()
        right = max(t.get_window_extent(r).x1 for t in texts) / fig.bbox.width
        if right <= margin:
            return
        x0, y0, w, h = ax.get_position().bounds
        ax.set_position([x0, y0, max(0.4, w - (right - margin) - 0.01), h])


def series_colors(chart: ChartVisual) -> list[str]:
    """Highlight colour for the highlighted series; navy, then gray, for the rest (fixed order)."""
    hl, rest = load_style()["charts"]["series"][0], load_style()["charts"]["series"][1:]
    out, i = [], 0
    for s in chart.data.series:
        if chart.highlight and s.name == chart.highlight:
            out.append(hl)
        else:
            out.append(rest[min(i, len(rest) - 1)])
            i += 1
    return out


def bar(ax, chart, colors, horizontal=False, big_labels=False):
    labels, series = chart.data.labels, chart.data.series
    n = len(series)
    hl = load_style()["charts"]["series"][0]
    width = 0.7 / n
    bg = load_style()["charts"]["bg"]
    text = load_style()["charts"]["text"]
    if horizontal and n == 1:  # sort largest on top
        order = sorted(range(len(labels)), key=lambda i: series[0].values[i] or 0)
        labels = [labels[i] for i in order]
        series = [type(series[0])(name=series[0].name, values=[series[0].values[i] for i in order])]
    pos = range(len(labels))
    ax.set_axisbelow(True)
    for si, s in enumerate(series):
        offs = [p - 0.35 + width * (si + 0.5) for p in pos]
        vals = [v or 0 for v in s.values]
        col = colors[si]
        if n == 1 and chart.highlight in labels:  # one series: highlight a single bar
            col = [hl if lab == chart.highlight else colors[0] for lab in labels]
        kw = dict(color=col, edgecolor=bg, linewidth=1.2, label=s.name)
        bars = ax.barh(offs, vals, height=width, **kw) if horizontal else ax.bar(offs, vals, width=width, **kw)
        for b, v in zip(bars, s.values):
            if v is None:
                continue
            fs = 15 if big_labels else 12
            if horizontal:
                ax.text(b.get_width(), b.get_y() + b.get_height() / 2, "  " + fmt_value(v, chart),
                        va="center", ha="left", fontsize=fs, color=text)
            else:
                ax.text(b.get_x() + b.get_width() / 2, b.get_height(), fmt_value(v, chart),
                        va="bottom", ha="center", fontsize=fs, color=text)
    if horizontal:
        ax.set_yticks(list(pos), labels, fontsize=13 if big_labels else 12)
        ax.tick_params(axis="y", colors=text, length=0)
        ax.grid(False)
        ax.spines["bottom"].set_visible(False)
        ax.set_xticks([])
        ax.set_xlim(0, max(v or 0 for s in series for v in s.values) * 1.22)
    else:
        ax.set_xticks(list(pos), labels)
        ax.tick_params(axis="x", colors=text, length=0)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt_value(v, chart)))
        ax.set_ylim(0, max(v or 0 for s in series for v in s.values) * 1.15)
        ax.tick_params(axis="y", length=0)
    if n >= 2:
        ax.legend(loc="lower left", bbox_to_anchor=(-0.01, 1.01), ncol=n, fontsize=11.5, handlelength=1.2,
                  borderaxespad=0)


def line(ax, chart, colors):
    labels, series = chart.data.labels, chart.data.series
    x = list(range(len(labels)))
    ends = []
    for si, s in enumerate(series):
        lw = 2.6 if s.name == chart.highlight else 1.8
        ax.plot(x, s.values, color=colors[si], linewidth=lw, label=s.name, solid_capstyle="round",
                zorder=3 if s.name == chart.highlight else 2)
        last = max(i for i, v in enumerate(s.values) if v is not None)
        ax.plot([last], [s.values[last]], "o", color=colors[si], markersize=5.5,
                markeredgecolor=load_style()["charts"]["bg"], markeredgewidth=1.2)
        ends.append((s.values[last], si, last))
    ax.set_xticks(x, labels)
    ax.tick_params(axis="both", length=0)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt_value(v, chart)))
    lo = min(v for s in series for v in s.values if v is not None)
    hi = max(v for s in series for v in s.values if v is not None)
    span = (hi - lo) or 1
    ax.set_ylim(lo - span * 0.15, hi + span * 0.2)
    ax.set_xlim(-0.3, len(labels) - 1 + 2.1)
    # direct end labels if they sit well apart, otherwise a legend
    vals = sorted(e[0] for e in ends)
    apart = all(b - a > span * 0.08 for a, b in zip(vals, vals[1:]))
    texts = []
    if len(series) == 1 or apart:
        ax.set_xlim(-0.3, len(labels) - 1 + 0.25)
        for v, si, last in ends:
            label = f"{series[si].name} {fmt_value(v, chart)}" if len(series) > 1 else fmt_value(v, chart)
            texts.append(ax.text(last + 0.15, v, label, va="center", ha="left", fontsize=12,
                                 color=load_style()["charts"]["text"], clip_on=False))
    else:
        ax.legend(loc="upper left", ncol=len(series), fontsize=11.5, handlelength=1.5)
    return texts


def donut(ax, chart, colors):
    s = chart.data.series[0]
    vals = [v or 0 for v in s.values]
    bg = load_style()["charts"]["bg"]
    ax.pie(vals, colors=colors[: len(vals)], startangle=90, counterclock=False,
           wedgeprops=dict(width=0.34, edgecolor=bg, linewidth=1.2))
    ax.set_aspect("equal")
    ax.legend([f"{lab}  {fmt_value(v, chart)}" for lab, v in zip(chart.data.labels, s.values)],
              loc="center left", bbox_to_anchor=(1.05, 0.5), fontsize=12.5, handlelength=1.0)


def render(chart: ChartVisual, content: Content, out_path):
    st = load_style()["charts"]
    colors = series_colors(chart)
    if len(chart.data.series) == 1 and not chart.highlight:
        colors = [st["series"][1]]  # navy by default; magenta only when asked for
    with plt.rc_context(chart_rcparams()):
        fig = plt.figure(figsize=(st["width_px"] / st["dpi"], st["height_px"] / st["dpi"]), dpi=st["dpi"])
        top = 0.78 if chart.subtitle else 0.83
        lift = 0.035 * (footer_text(chart, content).count("\n"))  # extra room for a wrapped footer
        kind = chart.chart_kind
        if kind == "donut" and (len(chart.data.labels) > 4 or len(chart.data.series) > 1):
            kind = "hbar"  # more slices than distinct brand hues: bars read better
        if kind == "donut":
            ax = fig.add_axes([0.05, 0.12 + lift, 0.42, top - 0.14 - lift])
            donut(ax, chart, st["series"])  # slices need distinct hues
        elif kind in ("hbar", "comparison"):
            longest = max(len(lab) for lab in chart.data.labels)
            left = min(0.45, 0.06 + longest * 0.016)
            ax = fig.add_axes([left, 0.12 + lift, 0.92 - left, top - 0.15 - lift])
            bar(ax, chart, colors, horizontal=True, big_labels=(kind == "comparison"))
        elif kind == "bar":
            legend_room = 0.07 if len(chart.data.series) > 1 else 0
            ax = fig.add_axes([0.1, 0.17 + lift, 0.86, top - 0.23 - legend_room - lift])
            bar(ax, chart, colors)
        else:
            ax = fig.add_axes([0.1, 0.17 + lift, 0.86, top - 0.23 - lift])
            end_labels = line(ax, chart, colors)
            if end_labels:
                fit_right(fig, ax, end_labels)
            thin_xticks(fig, ax)
        frame(fig, chart, content)
        fig.savefig(out_path, dpi=st["dpi"], facecolor=st["bg"])
        plt.close(fig)


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    content = load_content(sys.argv[1])
    out_dir = issue_dir(sys.argv[1]) / "img"
    out_dir.mkdir(parents=True, exist_ok=True)
    charts = content.charts()
    if not charts:
        print("No chart visuals in content.json")
    for ch in charts:
        path = out_dir / f"{ch.id}.png"
        render(ch, content, path)
        print(f"chart  {ch.id:<20} {ch.chart_kind:<10} -> {path}")


if __name__ == "__main__":
    main()
