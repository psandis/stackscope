"""Project boundaries: components from different projects are never mixed."""

from __future__ import annotations

from pathlib import Path

from ..config import CONFIG
from ..model import Blueprint, Relationship
from ..utils import slugify


def group_by_project(root_path: Path, files: list[Path]) -> dict[Path, list[Path]]:
    cache: dict[Path, Path] = {}
    groups: dict[Path, list[Path]] = {}
    for path in files:
        if path.parent not in cache:
            cache[path.parent] = _project_root(root_path, path.parent)
        groups.setdefault(cache[path.parent], []).append(path)
    return groups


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


def add_project(blueprint: Blueprint, project: Blueprint, key: str) -> None:
    """Copy one project's findings into the combined blueprint under its own ids."""
    prefix = f"{slugify(key)}__"

    for component in project.components.values():
        component.id = prefix + component.id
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
