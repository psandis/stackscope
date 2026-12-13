"""Find the source files and hand them to the parsers."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from ..config import CONFIG
from ..extensions import extensions
from ..model import Blueprint
from .enrich import enrich
from .facts import read_facts
from .projects import add_project, group_by_project
from .reconcile import reconcile_components


def scan_path(root: str | Path, declarations: str | Path | None = None) -> Blueprint:
    root_path = Path(root).resolve()
    if not root_path.is_dir():
        raise ValueError(f"not a directory: {root}")
    blueprint = Blueprint(name=root_path.name, root_path=str(root_path))
    files = {}
    for path in _project_files(root_path):
        matches = _matching_extensions(path, root_path)
        if matches:
            files[path] = matches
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
        _scan_files(project, root_path, {path: files[path] for path in project_files})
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


def _scan_files(blueprint: Blueprint, root_path: Path, files: dict) -> None:
    # Extension order matters: later parsers attach to what earlier ones found.
    for extension in extensions():
        for path, matches in files.items():
            if extension.name not in matches:
                continue
            text = _read_text(path)
            if text is None:
                continue
            relative = str(path.relative_to(root_path))
            try:
                if extension.scan:
                    extension.scan(blueprint, relative, text, extension.rules)
                read_facts(blueprint, relative, text, extension.facts)
            except Exception as error:
                print(f"stackscope: extension {extension.name} failed on {relative}: {error}", file=sys.stderr)


def _matching_extensions(path: Path, root_path: Path) -> set[str]:
    """Return all extensions whose file rules match."""
    name = path.name.lower()
    relative = str(path.relative_to(root_path)).replace("\\", "/").lower()
    matches = set()
    # The scanned folder itself counts, so that scanning k8s/ directly works.
    own_folder = root_path.name.lower()
    for extension in extensions():
        rule = extension.files
        if not rule:
            continue
        if "names" in rule and name not in rule["names"]:
            continue
        if "suffixes" in rule and not name.endswith(tuple(rule["suffixes"])):
            continue
        if "path_contains" in rule and not any(part in relative or part == own_folder for part in rule["path_contains"]):
            continue
        if any(part in relative for part in rule.get("path_excludes", [])):
            continue
        if "name_contains" in rule and not any(part in name for part in rule["name_contains"]):
            continue
        matches.add(extension.name)
    return matches


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None
