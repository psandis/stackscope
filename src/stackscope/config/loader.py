"""Scan rules live in scan.json. Code reads them from here."""

from __future__ import annotations

import json
from pathlib import Path


def _load(name: str) -> dict:
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))


CONFIG = _load("scan.json")
DIAGRAM = _load("diagram.json")
ICONS = _load("icons.json")
