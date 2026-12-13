"""Brand style helpers shared by charts, HTML rendering and image prompts.

Every colour/font comes from config/newsletter_style.json. Nothing brand-specific
is hardcoded here.
"""
import json
from functools import lru_cache

from _common import ROOT

STYLE_PATH = ROOT / "config" / "newsletter_style.json"
_active = {"path": STYLE_PATH}


def use_brand(path) -> None:
    """Switch the brand file for this run (set from the issue's publication config)."""
    _active["path"] = ROOT / path if not str(path).startswith(str(ROOT)) else path


@lru_cache(maxsize=8)
def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_style(path=None) -> dict:
    return _load(str(path or _active["path"]))


def register_fonts() -> dict:
    """Register brand TTFs with matplotlib; return the family names to use."""
    import logging

    from matplotlib import font_manager

    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

    style = load_style()
    names = {}
    for key, spec in style["fonts"].items():
        if not isinstance(spec, dict) or "file" not in spec:
            continue
        path = ROOT / spec["file"]
        if not path.exists():
            raise SystemExit(f"Font file missing: {path} (see config/newsletter_style.json)")
        font_manager.fontManager.addfont(str(path))
        names[key] = font_manager.FontProperties(fname=str(path)).get_name()
    return names


def chart_rcparams() -> dict:
    """matplotlib rcParams for the brand chart look."""
    s = load_style()
    c = s["charts"]
    fonts = register_fonts()
    return {
        "figure.facecolor": c["bg"],
        "axes.facecolor": c["bg"],
        "savefig.facecolor": c["bg"],
        "axes.edgecolor": c["axis"],
        "axes.labelcolor": c["muted"],
        "axes.titlecolor": c["text"],
        "axes.grid": True,
        "axes.grid.axis": "y",
        "grid.color": c["grid"],
        "grid.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "xtick.color": c["muted"],
        "ytick.color": c["muted"],
        "xtick.labelsize": 11.5,
        "ytick.labelsize": 11.5,
        "text.color": c["text"],
        "font.family": fonts.get("body", "sans-serif"),
        "font.size": 12,
        "font.weight": 500,
        "legend.frameon": False,
        "legend.labelcolor": c["text"],
        "axes.prop_cycle": __import__("cycler").cycler(color=c["series"]),
    }


def headline_font() -> str:
    return register_fonts().get("headline", "sans-serif")


def build_image_prompt(prompt: str, use_mascot: bool) -> str:
    """Scene prompt + brand style (+ mascot description) + negative rules."""
    s = load_style()["image_style"]
    parts = [prompt.strip().rstrip(".") + ".", s["style_prompt"]]
    if use_mascot:
        parts.append(s["mascot_prompt"])
    parts.append(s["negative"])
    return " ".join(parts)
