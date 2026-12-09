"""The owner's product photos and videos.

Files live in media/<product-slug>/ (kept out of git by default; they can be large).
The product profile lists each file with a caption, and every agent reads that list:
the Creative Director uses real photos in ads, the Video Producer puts them in scenes,
and the landing page shows them.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from . import config
from .profile import MediaItem, ProductProfile, load_profile, save_profile

IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEO_TYPES = {".mp4", ".mov", ".webm", ".m4v"}
MAX_BYTES = 300 * 1024 * 1024


def media_root() -> Path:
    return config.ROOT / "media"


def media_dir(slug: str) -> Path:
    return media_root() / slug


def kind_for(name: str) -> str | None:
    ext = Path(name).suffix.lower()
    return "image" if ext in IMAGE_TYPES else "video" if ext in VIDEO_TYPES else None


def safe_name(name: str) -> str:
    stem, ext = Path(name).stem, Path(name).suffix.lower()
    stem = re.sub(r"[^a-zA-Z0-9-]+", "-", stem).strip("-").lower() or "file"
    return f"{stem[:60]}{ext}"


def existing(profile: ProductProfile, file: str) -> Path | None:
    """Path of a media file if it belongs to this product and exists."""
    if not file or file not in {m.file for m in profile.media}:
        return None
    path = media_dir(profile.slug) / file
    return path if path.is_file() else None


def add_media(profile_path: Path, data: bytes, filename: str, caption: str = "") -> MediaItem:
    kind = kind_for(filename)
    if kind is None:
        raise ValueError("Use a photo (jpg, png, webp, gif) or a video (mp4, mov, webm).")
    if len(data) > MAX_BYTES:
        raise ValueError("That file is over 300 MB.")
    profile = load_profile(profile_path)
    folder = media_dir(profile.slug)
    folder.mkdir(parents=True, exist_ok=True)
    name, n = safe_name(filename), 2
    while (folder / name).exists():
        name = f"{Path(safe_name(filename)).stem}-{n}{Path(filename).suffix.lower()}"
        n += 1
    (folder / name).write_bytes(data)
    item = MediaItem(file=name, kind=kind, caption=caption.strip())
    profile.media.append(item)
    save_profile(profile, profile_path)
    return item


def update_caption(profile_path: Path, file: str, caption: str) -> None:
    profile = load_profile(profile_path)
    for m in profile.media:
        if m.file == file:
            m.caption = caption.strip()
    save_profile(profile, profile_path)


def remove_media(profile_path: Path, file: str) -> None:
    profile = load_profile(profile_path)
    path = existing(profile, file)
    profile.media = [m for m in profile.media if m.file != file]
    save_profile(profile, profile_path)
    if path:
        path.unlink()


def copy_into(profile: ProductProfile, files: list[str], target: Path) -> list[str]:
    """Copy media files somewhere (e.g. the video studio). Returns those copied."""
    target.mkdir(parents=True, exist_ok=True)
    done = []
    for f in files:
        src = existing(profile, f)
        if src:
            shutil.copy2(src, target / f)
            done.append(f)
    return done
