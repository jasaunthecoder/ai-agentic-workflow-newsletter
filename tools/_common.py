"""Shared helpers for tools: project paths and .env loading."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / ".tmp"
TMP.mkdir(exist_ok=True)

load_dotenv(ROOT / ".env")


def require_env(name: str) -> str:
    """Return an env var from .env, or fail with a clear message."""
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"Missing {name} in .env")
    return value
