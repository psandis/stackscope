from __future__ import annotations

import re


def slugify(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower())
    return normalized.strip("_") or "unknown"



def line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def located(source_path: str, line: int) -> dict:
    """Metadata saying where something was found."""
    return {"sources": [f"{source_path}:{line}"]}
