"""Publication configs: config/publications/<id>.json (public) or
config/private/publications/<id>.json (private publications; gitignored).

Configs hold no personal values; fields ending in _env name a key in .env.
Usage: python tools/publication.py <id>      # validate + show resolved config
"""
import json
import os
import sys
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict

from _common import ROOT, require_env

PUB_DIRS = [ROOT / "config" / "publications", ROOT / "config" / "private" / "publications"]


class Delivery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gmail_draft: bool = True
    pdf: bool = True
    drive_folder_path: str
    drive_folder_env: str


class CTA(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    url: str


class Publication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    workflow: str
    format: Literal["standard", "lesson"]
    audience: str
    tone: str
    brand: str = "config/newsletter_style.json"
    privacy: Literal["basic", "strict"]
    auto_send: Literal[False] = False  # human review before anything sends; never true
    sender_env: str
    gmail_tool: str
    delivery: Delivery
    cta: Optional[CTA] = None
    topic_label: Optional[str] = None  # kicker: "<newsletter> · <topic_label> · <date>"
    sign_off: Optional[str] = None  # e.g. "— Jasaun"
    methods_url: str = "[METHODS_URL]"  # footer "How we got these numbers →" (placeholder until hosted)
    unsubscribe_url: str = "[UNSUBSCRIBE_URL]"  # placeholder; the sending platform fills it
    # True: stop after rendering, show the owner preview.html, and deliver only after they OK it
    # (approve_preview.py records the OK; review_gate.py blocks without it). False skips the stop;
    # the gate, slot check and privacy scan still have to pass.
    require_preview_approval: bool = True
    # Gmail strips cid background images (Run C read-back), so the header_bg image is PDF-only by default.
    email_header_background: bool = False

    @property
    def brand_path(self):
        return ROOT / self.brand

    def sender(self) -> str:
        return require_env(self.sender_env)

    def drive_folder_id(self) -> Optional[str]:
        """None until the folder is created on first delivery."""
        return os.getenv(self.delivery.drive_folder_env) or None


def publication_ids() -> list[str]:
    return sorted({p.stem for d in PUB_DIRS for p in d.glob("*.json")})


def load_publication(pub_id: str) -> Publication:
    path = next((d / f"{pub_id}.json" for d in PUB_DIRS if (d / f"{pub_id}.json").exists()), None)
    if path is None:
        raise SystemExit(f"Unknown publication '{pub_id}'. Known: {publication_ids()}")
    try:
        return Publication.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except Exception as e:  # pydantic or JSON error, shown plainly
        raise SystemExit(f"{path} is invalid:\n{e}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    p = load_publication(sys.argv[1])
    print(f"OK {p.id}: '{p.name}' format={p.format} privacy={p.privacy} auto_send={p.auto_send}")
    print(f"  sender: {p.sender()}  (from {p.sender_env})")
    print(f"  drive folder: {p.delivery.drive_folder_path} -> {p.drive_folder_id() or 'not created yet'}")
