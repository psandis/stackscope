"""Find the source files and hand them to the parsers."""

from __future__ import annotations

import os
from pathlib import Path

from ..config import CONFIG
from ..model import Blueprint
from .parsers import PARSERS
from .enrich import enrich
from .projects import add_project, group_by_project
from .reconcile import reconcile_components


def scan_path(root: str | Path, declarations: str | Path | None = None) -> Blueprint:
    root_path = Path(root).resolve()
    blueprint = Blueprint(name=root_path.name, root_path=str(root_path))
    files = [path for path in _project_files(root_path) if _matching_source(path, root_path)]
    groups = group_by_project(root_path, files)

    if len(groups) <= 1:
        _scan_files(blueprint, root_path, files)
        reconcile_components(blueprint)
        directory = next(iter(groups), root_path)
        enrich(blueprint, Path(declarations) if declarations else directory / CONFIG["declarations_file"])
        return blueprint

    for directory, project_files in sorted(groups.items()):
        key = str(directory.relative_to(root_path)) if directory != root_path else root_path.name
        project = Blueprint(name=directory.name, root_path=str(directory))
        _scan_files(project, root_path, project_files)
        reconcile_components(project)
        enrich(project, directory / CONFIG["declarations_file"])
        add_project(blueprint, project, key)
    return blueprint


def _project_files(root_path: Path) -> list[Path]:
    ignored = set(CONFIG["ignored_directories"])
    files: list[Path] = []
    for directory, subdirectories, names in os.walk(root_path):
        subdirectories[:] = [name for name in subdirectories if name not in ignored]
        files.extend(Path(directory) / name for name in names)
    return sorted(path for path in files if path.is_file())


def _scan_files(blueprint: Blueprint, root_path: Path, files: list[Path]) -> None:
    # Source order in the config matters: later parsers attach to what earlier ones found.
    matched = [(path, _matching_source(path, root_path)) for path in files]
    for source in CONFIG["sources"]:
        for path, match in matched:
            if match is not source:
                continue
            text = _read_text(path)
            if text is None:
                continue
            PARSERS[source["parser"]](blueprint, str(path.relative_to(root_path)), text)


def _matching_source(path: Path, root_path: Path) -> dict | None:
    """The first source rule that fits the file, or None."""
    name = path.name.lower()
    relative = str(path.relative_to(root_path)).replace("\\", "/").lower()
    for source in CONFIG["sources"]:
        if "names" in source and name not in source["names"]:
            continue
        if "suffixes" in source and not name.endswith(tuple(source["suffixes"])):
            continue
        if "path_contains" in source and not any(part in relative for part in source["path_contains"]):
            continue
        if any(part in relative for part in source.get("path_excludes", [])):
            continue
        if "name_contains" in source and not any(part in name for part in source["name_contains"]):
            continue
        return source
    return None


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None
