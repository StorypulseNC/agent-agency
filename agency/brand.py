"""Brand file (brand/DESIGN.md): colors, fonts and notes every output follows."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .config import ROOT

DEFAULT: dict[str, Any] = {
    "name": "Your Brand",
    "colors": {
        "primary": "#1F4FD8",
        "ink": "#16181D",
        "muted": "#5B6170",
        "background": "#FFFFFF",
        "surface": "#F4F6FB",
    },
    "fonts": {"heading": "Georgia, serif", "body": "system-ui, sans-serif"},
    "radius": "12px",
    "notes": "",
}


def load_brand(path: Path | None = None) -> dict[str, Any]:
    path = path or ROOT / "brand" / "DESIGN.md"
    brand = {k: (v.copy() if isinstance(v, dict) else v) for k, v in DEFAULT.items()}
    if not path.exists():
        return brand
    text = path.read_text(encoding="utf-8")
    if text.startswith("---"):
        _, front, body = text.split("---", 2)
        data = yaml.safe_load(front) or {}
        for key, value in data.items():
            if isinstance(value, dict) and isinstance(brand.get(key), dict):
                brand[key].update(value)
            else:
                brand[key] = value
        brand["notes"] = body.strip()
    return brand
