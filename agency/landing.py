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
) -> str:
    return _env.get_template("landing.html").render(
        page=page,
        brand=brand or load_brand(),
        product_name=profile.name,
        checkout_url=checkout_url or profile.sales_page or PLACEHOLDER,
        chat_endpoint=chat_endpoint,
    )
