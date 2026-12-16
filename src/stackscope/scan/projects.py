"""Project boundaries: components from different projects are never mixed."""

from __future__ import annotations

import hashlib
import posixpath
from collections.abc import Iterable
from pathlib import Path

from ..config import CONFIG
from ..model import Blueprint, Relationship
from ..utils import slugify


def group_by_project(root_path: Path, files: Iterable[Path]) -> dict[Path, list[Path]]:
    cache: dict[Path, Path] = {}
    groups: dict[Path, list[Path]] = {}
    for path in files:
        if path.parent not in cache:
            cache[path.parent] = _project_root(root_path, path.parent)
        groups.setdefault(cache[path.parent], []).append(path)
    return groups


def project_lookup(root_path: Path):
    """A function that tells which project a path of the scan belongs to, by the same rule as grouping.

    The path is relative to the scan root. For a folder, the folder itself is looked up, for a file
    the folder it is in.
    """
    cache: dict[Path, Path] = {}

    def project_of(relative: str, folder: bool) -> Path:
        directory = root_path / (relative if folder else posixpath.dirname(relative))
        if directory not in cache:
            cache[directory] = _project_root(root_path, directory)
        return cache[directory]

    return project_of


def _project_root(root_path: Path, directory: Path) -> Path:
    """The nearest repository, else the outermost folder with a manifest, else the scan root."""
    chain = [root_path]
    for part in directory.relative_to(root_path).parts:
        chain.append(chain[-1] / part)

    markers = CONFIG["project_markers"]
    repositories = [item for item in chain if _has_any(item, markers["repository"])]
    if repositories:
        return repositories[-1]
    return next((item for item in chain if _has_any(item, markers["manifest"])), root_path)


def _has_any(directory: Path, names: list[str]) -> bool:
    return any((directory / name).exists() for name in names)


def _project_id(key: str) -> str:
    """The folder path as an id. If making it an id changes it, a hash of the path keeps it unique.

    The id depends only on the project's own path, so adding other projects never renames it.
    """
    path = key.replace("\\", "/")
    name = slugify(path)
    if name == path:
        return name
    return f"{name}_{hashlib.sha1(path.encode('utf-8')).hexdigest()[:CONFIG['project_id_hash_length']]}"


def add_project(blueprint: Blueprint, project: Blueprint, key: str) -> None:
    """Copy one project's findings into the combined blueprint under its own ids."""
    prefix = f"{_project_id(key)}__"

    for component in project.components.values():
        component.id = prefix + component.id
        if component.id in blueprint.components:
            raise ValueError(f"two projects give the same id {component.id}; rename the folder {key}")
        component.metadata = {**component.metadata, "project": key}
        blueprint.components[component.id] = component

    for relationship in project.relationships:
        blueprint.relationships.append(
            Relationship(
                source=prefix + relationship.source,
                target=prefix + relationship.target,
                type=relationship.type,
                label=relationship.label,
                metadata=relationship.metadata,
            )
        )

    for item in project.evidence:
        details = item.get("details", {})
        if "component_id" in details:
            item["details"] = {**details, "component_id": prefix + details["component_id"]}
        blueprint.evidence.append(item)
