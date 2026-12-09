"""Renders the Landing Page Builder's content into a real HTML page, styled from
the brand file. The page works on its own (open the file) and, when served by the
dashboard, includes the AI sales chat."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .brand import load_brand
from .profile import ProductProfile
from .schemas import LandingPage
from .tracking import PLACEHOLDER

TEMPLATES = Path(__file__).parent / "templates"
_env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))


def render_landing(
    profile: ProductProfile,
    page: LandingPage,
    brand: dict | None = None,
    chat_endpoint: str = "",
    checkout_url: str = "",
    media_base: str = "",
) -> str:
    """media_base: URL prefix for product media, e.g. '/media/<slug>/' or '../../media/<slug>/'."""
    from .product_media import existing

    by_file = {m.file: m for m in profile.media}
    usable = [m for m in profile.media if existing(profile, m.file)]
    hero = by_file.get(page.hero_media) if existing(profile, page.hero_media) else None
    if hero is None:
        hero = next((m for m in usable if m.kind == "image"), None)
    chosen = [by_file[f] for f in page.gallery if f in by_file and existing(profile, f)]
    gallery = [m for m in (chosen or usable) if hero is None or m.file != hero.file][:6]
    return _env.get_template("landing.html").render(
        hero=hero,
        gallery=gallery,
        media_base=media_base or f"../../media/{profile.slug}/",
        page=page,
        brand=brand or load_brand(),
        product_name=profile.name,
        checkout_url=checkout_url or profile.sales_page or PLACEHOLDER,
        chat_endpoint=chat_endpoint,
    )
