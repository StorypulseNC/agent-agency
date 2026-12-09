"""The product profile: the one form every agent reads.

Adding a new product means filling in one YAML file, not building new agents.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class MediaItem(BaseModel):
    file: str = Field(description="File name in media/<product-slug>/")
    kind: Literal["image", "video"] = "image"
    caption: str = Field("", description="What it shows, in plain words. Agents read this.")


class ProductProfile(BaseModel):
    name: str
    description: str
    type: Literal["digital", "physical", "service", "client"] = "digital"
    price: float | None = None
    currency: str = "USD"
    audience: str = ""
    promise: str = ""
    proof: list[str] = Field(
        default_factory=list,
        description="Real results and real testimonials only.",
    )
    brand_voice: str = ""
    channels: list[str] = Field(default_factory=list)
    sales_page: str = ""
    competitors: list[str] = Field(
        default_factory=list, description="Competitor names or URLs you already know."
    )
    regions: list[str] = Field(default_factory=lambda: ["US"])
    notes: str = ""
    media: list[MediaItem] = Field(
        default_factory=list, description="The owner's real product photos and videos."
    )

    key: str = Field("", description="Fixed ID; set once so renaming keeps photos and history together.")

    @property
    def slug(self) -> str:
        return self.key or re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-") or "product"

    def missing_fields(self) -> list[str]:
        """Fields the Strategist should ask about before the research starts."""
        missing = []
        if self.price is None:
            missing.append("price")
        if not self.audience.strip():
            missing.append("audience")
        if not self.promise.strip():
            missing.append("promise")
        if not self.brand_voice.strip():
            missing.append("brand_voice")
        return missing

    def to_prompt(self) -> str:
        return yaml.safe_dump(self.model_dump(), sort_keys=False, allow_unicode=True)


def load_profile(path: str | Path) -> ProductProfile:
    with Path(path).open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return ProductProfile.model_validate(data)


def save_profile(profile: ProductProfile, path: str | Path) -> None:
    with Path(path).open("w", encoding="utf-8") as f:
        yaml.safe_dump(profile.model_dump(), f, sort_keys=False, allow_unicode=True)
