"""Ad export: approved ads, images and videos as one CSV per run, with tracking
links, ready to upload or copy into any ad platform. Live posting to ad platforms
is a later step that needs the owner's ad accounts; export keeps a human in control."""

from __future__ import annotations

import csv
from pathlib import Path

from .store import Store

COLUMNS = ["tracking_id", "kind", "platform", "title", "headline", "primary_text", "cta", "hook", "image_prompt", "tracking_link"]


def export_ads(store: Store, run_id: str, out_path: Path) -> int:
    rows = []
    for item in store.list_approvals("approved"):
        if item["run_id"] != run_id or item["kind"] not in ("ad", "image", "video"):
            continue
        c = item["content"] if isinstance(item["content"], dict) else {}
        rows.append({
            "tracking_id": c.get("tracking_id", ""),
            "kind": item["kind"],
            "platform": c.get("platform", ""),
            "title": item["title"],
            "headline": c.get("headline", ""),
            "primary_text": c.get("primary_text", ""),
            "cta": c.get("cta", ""),
            "hook": c.get("hook", ""),
            "image_prompt": c.get("prompt", ""),
            "tracking_link": c.get("tracking_link", ""),
        })
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)
