"""Video ads: turns the Video Producer's scripts into branded videos with the
Remotion template in studio/.

Rendering needs Node.js and a one-time `npm install` inside studio/. Without them,
the props files are still written so you can render later or preview in Remotion
Studio (`npm run studio` in studio/).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from .brand import load_brand
from .config import ROOT
from .profile import ProductProfile
from .schemas import VideoPlan

STUDIO = ROOT / "studio"


def video_props(profile: ProductProfile, plan: VideoPlan, brand: dict | None = None) -> list[dict]:
    brand = brand or load_brand()
    c, f = brand["colors"], brand["fonts"]
    return [
        {
            "product": profile.name,
            "hook": v.hook,
            "scenes": [
                {"seconds": max(1.0, s.seconds), "on_screen_text": s.on_screen_text, **_scene_media(profile, s.media)}
                for s in v.scenes
            ],
            "cta": v.cta or "Learn more",
            "brand": {
                "primary": c["primary"],
                "ink": c["ink"],
                "background": c["background"],
                "surface": c["surface"],
                "heading": f["heading"],
            },
        }
        for v in plan.videos
    ]


def _scene_media(profile: ProductProfile, file: str) -> dict:
    """Copies an owner photo/video into the studio and points the scene at it."""
    from .product_media import copy_into, existing

    path = existing(profile, file)
    if not path:
        return {}
    copy_into(profile, [file], STUDIO / "public" / "products" / profile.slug)
    kind = "video" if path.suffix.lower() in {".mp4", ".mov", ".webm", ".m4v"} else "image"
    return {"media": f"products/{profile.slug}/{file}", "media_kind": kind}


def write_props(run_dir: Path, props: list[dict]) -> list[Path]:
    out = run_dir / "videos"
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, p in enumerate(props, 1):
        path = out / f"video-{i}.props.json"
        path.write_text(json.dumps(p, indent=2, ensure_ascii=False), encoding="utf-8")
        paths.append(path)
    return paths


def can_render() -> tuple[bool, str]:
    if not shutil.which("npx"):
        return False, "Node.js is not installed (winget install OpenJS.NodeJS.LTS)."
    if not (STUDIO / "node_modules").exists():
        return False, "Run `npm install` once inside the studio folder."
    return True, ""


def render(props_path: Path, browser: str | None = None) -> Path:
    ok, why = can_render()
    if not ok:
        raise RuntimeError(why)
    target = props_path.with_name(props_path.name.replace(".props.json", ".mp4"))
    cmd = [
        shutil.which("npx") or "npx", "remotion", "render", "src/index.ts", "AdVideo",
        str(target.resolve()), f"--props={props_path.resolve()}",
    ]
    browser = browser or os.environ.get("AGENCY_BROWSER")
    if browser:
        cmd.append(f"--browser-executable={browser}")
    subprocess.run(cmd, cwd=STUDIO, check=True)
    return target
