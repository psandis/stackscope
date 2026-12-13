"""Scan rules live in scan.json. Code reads them from here."""

from __future__ import annotations

import json
import os
from pathlib import Path


def _merge(defaults: dict, overrides: dict) -> dict:
    merged = dict(defaults)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load(name: str) -> dict:
    defaults = json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))
    directory = os.environ.get("STACKSCOPE_CONFIG_DIR")
    if not directory or name == "manifest.json":
        return defaults
    override = Path(directory).expanduser() / name
    if not override.is_file():
        return defaults
    values = json.loads(override.read_text(encoding="utf-8"))
    if not isinstance(values, dict):
        raise ValueError(f"{override}: configuration must contain an object")
    return _merge(defaults, values)


CONFIG = _load("scan.json")
DIAGRAM = _load("diagram.json")
ICONS = _load("icons.json")
STYLE = _load("style.json")
CLOUDS = _load("clouds.json")
MANIFEST = _load("manifest.json")
