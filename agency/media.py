"""Image generation for the Creative Director's concepts (creative tier).

Images cost money, so they are generated only for approved concepts, on request:
`agency images RUN_ID`. Without an image-capable key, a branded placeholder is
saved with the prompt, so layouts can still be reviewed and the prompt can be
used in any image tool by hand.
"""

from __future__ import annotations

import base64
import html
import logging
from pathlib import Path

import httpx

from .brand import load_brand
from .config import env_has
from .schemas import ImageConcept

log = logging.getLogger("agency.media")

SIZES = {"1:1": "1024x1024", "4:5": "1024x1536", "9:16": "1024x1536", "16:9": "1536x1024"}


def image_models(models_config: dict, env: dict[str, str]) -> list[str]:
    return [e["model"] for e in models_config.get("tiers", {}).get("image", []) if env_has(e.get("key", ""), env)]


def photo_ad_svg(concept: ImageConcept, photo: Path, brand: dict) -> str:
    """An ad image built from the owner's real photo with the overlay text on a brand band."""
    import mimetypes

    w, h = (int(x) for x in SIZES.get(concept.aspect, "1024x1024").split("x"))
    mime = mimetypes.guess_type(photo.name)[0] or "image/jpeg"
    data = base64.b64encode(photo.read_bytes()).decode("ascii")
    c = brand["colors"]
    text = html.escape(concept.overlay_text or "")
    band = (
        f'<rect x="0" y="{h - 200}" width="{w}" height="200" fill="{c["primary"]}" fill-opacity="0.92"/>'
        f'<text x="{w / 2}" y="{h - 88}" text-anchor="middle" font-family="sans-serif" font-size="58" '
        f'font-weight="700" fill="#FFFFFF">{text}</text>'
        if text else ""
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        f'<image href="data:{mime};base64,{data}" x="0" y="0" width="{w}" height="{h}" preserveAspectRatio="xMidYMid slice"/>'
        f"{band}</svg>"
    )


def placeholder_svg(concept: ImageConcept, brand: dict) -> str:
    w, h = (int(x) for x in SIZES.get(concept.aspect, "1024x1024").split("x"))
    c = brand["colors"]
    text = html.escape(concept.overlay_text or concept.angle)
    prompt = html.escape(concept.prompt[:180])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        f'<rect width="{w}" height="{h}" fill="{c["surface"]}"/>'
        f'<rect x="40" y="40" width="{w-80}" height="{h-80}" rx="24" fill="none" stroke="{c["primary"]}" stroke-width="6"/>'
        f'<text x="{w/2}" y="{h/2}" text-anchor="middle" font-family="sans-serif" font-size="56" font-weight="700" fill="{c["ink"]}">{text}</text>'
        f'<text x="{w/2}" y="{h/2+60}" text-anchor="middle" font-family="sans-serif" font-size="22" fill="{c["muted"]}">Placeholder · prompt: {prompt}</text>'
        "</svg>"
    )


async def generate_images(
    concepts: list[ImageConcept],
    out_dir: Path,
    models_config: dict,
    env: dict[str, str],
    mock: bool = False,
    budget=None,
    profile=None,
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    brand = load_brand()
    models = [] if mock else image_models(models_config, env)
    saved: list[Path] = []
    for i, concept in enumerate(concepts, 1):
        (out_dir / f"image-{i}.prompt.txt").write_text(concept.prompt, encoding="utf-8")
        path = None
        if profile is not None and concept.product_media:
            from .product_media import existing

            photo = existing(profile, concept.product_media)
            if photo and photo.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
                path = out_dir / f"image-{i}.svg"
                path.write_text(photo_ad_svg(concept, photo, brand), encoding="utf-8")
                saved.append(path)
                continue
        if models:
            path = await _generate_one(concept, out_dir / f"image-{i}.png", models, budget)
        if path is None:
            path = out_dir / f"image-{i}.svg"
            path.write_text(placeholder_svg(concept, brand), encoding="utf-8")
        saved.append(path)
    return saved


async def _generate_one(concept: ImageConcept, target: Path, models: list[str], budget) -> Path | None:
    import litellm

    for model in models:
        if budget:
            budget.check()
        try:
            resp = await litellm.aimage_generation(
                model=model, prompt=concept.prompt, size=SIZES.get(concept.aspect, "1024x1024")
            )
        except Exception as exc:
            log.warning("Image model %s failed: %s", model, exc)
            continue
        item = resp.data[0]
        b64 = getattr(item, "b64_json", None) or (item.get("b64_json") if isinstance(item, dict) else None)
        url = getattr(item, "url", None) or (item.get("url") if isinstance(item, dict) else None)
        if b64:
            target.write_bytes(base64.b64decode(b64))
        elif url:
            target.write_bytes(httpx.get(url, timeout=60).content)
        else:
            continue
        if budget:
            try:
                budget.record(float(litellm.completion_cost(completion_response=resp)))
            except Exception:
                pass
        return target
    return None
