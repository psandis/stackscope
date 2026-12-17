from __future__ import annotations

import re
from pathlib import Path


def slugify(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower())
    return normalized.strip("_") or "unknown"



def line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def located(source_path: str, line: int) -> dict:
    """Metadata saying where something was found."""
    return {"sources": [f"{source_path}:{line}"]}


def project_file(root: Path, name: str) -> bool:
    """Whether a project-relative path names a regular file without following links."""
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts:
        return False
    path = root / relative
    try:
        return path.resolve() == root.resolve() / relative and path.is_file()
    except (OSError, RuntimeError):
        return False
