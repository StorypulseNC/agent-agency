"""Tracking links: every ad, post and email gets its own link, so each sale traces
back to exactly what caused it. The Campaign Reviewer matches results on the
`utm_content` value (the draft's tracking id)."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

PLACEHOLDER = "https://example.com/your-sales-page"

MEDIUM = {"ad": "paid", "video": "paid", "image": "paid", "social": "social", "email": "email", "outreach": "outreach"}


def utm(base_url: str, source: str, medium: str, campaign: str, content: str) -> str:
    parts = urlparse(base_url or PLACEHOLDER)
    query = dict(parse_qsl(parts.query))
    query.update(
        utm_source=source.lower().replace(" ", "-") or "direct",
        utm_medium=medium,
        utm_campaign=campaign,
        utm_content=content,
    )
    return urlunparse(parts._replace(query=urlencode(query)))


def tracking_id(kind: str, index: int, run_id: str = "") -> str:
    """Short, unique per run: e.g. ad1-3f9c2. Matches utm_content in results files."""
    import hashlib

    suffix = hashlib.sha1(run_id.encode("utf-8")).hexdigest()[:5] if run_id else "0"
    return f"{kind}{index}-{suffix}"


def kind_of(tid: str) -> str:
    """'ad1-3f9c2' -> 'ad'"""
    head = tid.split("-", 1)[0]
    return head.rstrip("0123456789") or head
