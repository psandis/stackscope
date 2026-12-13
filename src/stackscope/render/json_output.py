"""JSON output."""

from __future__ import annotations

import json
from ..model import Blueprint


def render_json(blueprint: Blueprint) -> str:
    return json.dumps(blueprint.to_dict(), indent=2)
