"""Paths and settings. Everything configurable lives in config/*.yaml and .env."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
SKILLS_DIR = ROOT / "skills"
DATA_DIR = ROOT / "data"
RUNS_DIR = ROOT / "runs"
PRODUCTS_DIR = ROOT / "products"
ENV_FILE = ROOT / ".env"


def load_env() -> None:
    """Load keys from .env into the environment (never overrides real env vars)."""
    load_dotenv(ENV_FILE, override=False)


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_settings(path: Path | None = None) -> dict[str, Any]:
    return _read_yaml(path or CONFIG_DIR / "settings.yaml")


def load_models(path: Path | None = None) -> dict[str, Any]:
    return _read_yaml(path or CONFIG_DIR / "models.yaml")


def ensure_dirs() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    RUNS_DIR.mkdir(exist_ok=True)


def env_has(key: str, env: dict[str, str] | None = None) -> bool:
    value = (env if env is not None else os.environ).get(key, "")
    return bool(value.strip())
