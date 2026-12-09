"""Loads skills in the open Agent Skills format: a folder holding a SKILL.md file.

SKILL.md starts with YAML front matter (name, description), then the instructions.
Skills are the agents' know-how. The Performance Coach (Phase 4) will improve these
files over time, so keep instructions in skills, not in Python code.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from .config import SKILLS_DIR


@dataclass
class Skill:
    name: str
    description: str
    instructions: str
    path: Path


def parse_skill(text: str, path: Path) -> Skill:
    meta: dict = {}
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            meta = yaml.safe_load(parts[1]) or {}
            body = parts[2]
    name = meta.get("name") or path.parent.name
    return Skill(
        name=name,
        description=meta.get("description", ""),
        instructions=body.strip(),
        path=path,
    )


def load_skill(name: str, skills_dir: Path = SKILLS_DIR) -> Skill:
    path = skills_dir / name / "SKILL.md"
    if not path.exists():
        raise FileNotFoundError(f"Skill '{name}' not found at {path}")
    return parse_skill(path.read_text(encoding="utf-8"), path)


def list_skills(skills_dir: Path = SKILLS_DIR) -> list[Skill]:
    return [
        parse_skill(p.read_text(encoding="utf-8"), p)
        for p in sorted(skills_dir.glob("*/SKILL.md"))
    ]
