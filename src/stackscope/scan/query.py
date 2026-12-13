"""Answer simple questions about a blueprint."""

from __future__ import annotations

from ..model import Blueprint, Component


def query_blueprint(blueprint: Blueprint, query: str) -> list[dict[str, str]]:
    normalized = query.strip().lower()
    if normalized == "components":
        return [_component_row(component) for component in sorted(blueprint.components.values(), key=lambda item: item.id)]
    if normalized == "relationships":
        return [
            {"source": rel.source, "target": rel.target, "type": rel.type, "label": rel.label or ""}
            for rel in blueprint.relationships
        ]
    if normalized == "cloud":
        return [_component_row(component) for component in blueprint.components.values() if component.type == "cloud"]
    if normalized == "pipelines":
        return [_component_row(component) for component in blueprint.components.values() if component.type == "pipeline"]
    if normalized.startswith("find:"):
        term = normalized.split(":", 1)[1]
        return [
            _component_row(component)
            for component in blueprint.components.values()
            if term in component.name.lower() or term in component.id.lower()
        ]
    if normalized.startswith("type:"):
        target_type = normalized.split(":", 1)[1]
        return [_component_row(component) for component in blueprint.components.values() if component.type == target_type]
    return [{"error": f"Unsupported query: {query}"}]


def _component_row(component: Component) -> dict[str, str]:
    return {
        "id": component.id,
        "name": component.name,
        "type": component.type,
        "technology": component.technology or "",
        "source_path": component.source_path or "",
    }
