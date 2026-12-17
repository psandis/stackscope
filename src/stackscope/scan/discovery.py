"""Find the source files and hand them to the parsers."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from ..config import CONFIG
from ..extensions import extensions, matches_file
from ..model import Blueprint
from .enrich import enrich
from .facts import read_facts, read_signals
from .file_types import is_left_out, is_secret, kind_of
from .inventory import RULES as INVENTORY
from .model_store import store_model
from .projects import add_project, group_by_project
from .reconcile import reconcile_components
from .relations import RULES as RELATIONS, add_applications, link_parts


def scan_path(root: str | Path, declarations: str | Path | None = None, model: bool = True) -> Blueprint:
    """Scan a folder into a blueprint. With model=False the project model is not written into it."""
    blueprint = _scan(root, declarations)
    if model:
        store_model(blueprint)
    return blueprint


def _scan(root: str | Path, declarations: str | Path | None) -> Blueprint:
    root_path = Path(root).resolve()
    if not root_path.is_dir():
        raise ValueError(f"not a directory: {root}")
    blueprint = Blueprint(name=root_path.name, root_path=str(root_path))
    files = {}
    for path in _project_files(root_path):
        # Test, documentation and example folders are not the project: no view shows what is in them.
        if is_left_out(path.relative_to(root_path).as_posix()) or is_secret(path.name):
            continue
        try:
            if path.stat().st_size > INVENTORY["max_text_bytes"]:
                continue
        except OSError:
            continue
        matches = _matching_extensions(path, root_path)
        if matches or _has_signals(path, root_path) or path.name in RELATIONS["build_files"]:
            files[path] = matches
    groups = group_by_project(root_path, files)

    if declarations is not None:
        if not Path(declarations).is_file():
            raise ValueError(f"{declarations}: declarations file does not exist")
        if len(groups) > 1:
            raise ValueError("--declare requires a single project")

    if len(groups) <= 1:
        _scan_files(blueprint, root_path, files)
        relative = _relative(root_path, files)
        add_applications(blueprint, relative)
        reconcile_components(blueprint)
        directory = next(iter(groups), root_path)
        enrich(blueprint, root_path, relative, Path(declarations) if declarations else _declarations(directory))
        link_parts(blueprint, root_path, relative)
        return blueprint

    for directory, project_files in sorted(groups.items()):
        key = str(directory.relative_to(root_path)) if directory != root_path else root_path.name
        project = Blueprint(name=directory.name, root_path=str(directory))
        _scan_files(project, root_path, {path: files[path] for path in project_files})
        relative = _relative(root_path, project_files)
        add_applications(project, relative)
        reconcile_components(project)
        enrich(project, root_path, relative, _declarations(directory))
        link_parts(project, root_path, relative)
        add_project(blueprint, project, key)
    return blueprint


def _declarations(directory: Path) -> Path | None:
    path = directory / CONFIG["declarations_file"]
    return None if path.is_symlink() else path


def _relative(root_path: Path, paths) -> list[str]:
    """Scan root relative names, without the test and documentation folders."""
    return [name for name in (path.relative_to(root_path).as_posix() for path in paths) if not is_left_out(name)]


def _project_files(root_path: Path) -> list[Path]:
    ignored = set(CONFIG["ignored_directories"])
    files: list[Path] = []
    for directory, subdirectories, names in os.walk(root_path):
        subdirectories[:] = [name for name in subdirectories if name not in ignored]
        files.extend(Path(directory) / name for name in names)
    return sorted(path for path in files if not path.is_symlink() and path.is_file())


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
    for path in files:
        if _has_signals(path, root_path):
            text = _read_text(path)
            if text is not None:
                read_signals(blueprint, str(path.relative_to(root_path)), text)


def _has_signals(path: Path, root_path: Path) -> bool:
    """Whether the file is source or configuration that text signals are looked for in."""
    rule = CONFIG["signal_files"]
    try:
        return (kind_of(path.name) in rule["kinds"] and not is_left_out(path.relative_to(root_path).as_posix())
                and path.stat().st_size <= rule["max_bytes"])
    except OSError:
        return False


def _matching_extensions(path: Path, root_path: Path) -> set[str]:
    """Return all extensions whose file rules match."""
    relative = path.relative_to(root_path).as_posix()
    return {extension.name for extension in extensions() if matches_file(extension.files, relative, root_path.name)}


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
