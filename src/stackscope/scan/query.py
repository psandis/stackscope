"""Answer simple questions about a blueprint."""

from __future__ import annotations

from ..model import Blueprint, Component
from ..model.summary import summarised


def query_blueprint(blueprint: Blueprint, query: str) -> list[dict[str, str]]:
    normalized = query.strip().lower()
    if normalized == "components":
        return [_component_row(component) for component in sorted(summarised(blueprint).components.values(), key=lambda item: item.id)]
    if normalized == "topics":
        return _topic_rows(blueprint)
    if normalized == "relationships":
        return [
            {"source": rel.source, "target": rel.target, "type": rel.type, "label": rel.label or ""}
            for rel in summarised(blueprint).relationships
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


def _topic_rows(blueprint: Blueprint) -> list[dict[str, str]]:
    """Who writes and reads which topic. Topics only known at runtime are listed as such."""
    rows = []
    for rel in blueprint.relationships:
        if rel.type not in ("publishes", "consumes"):
            continue
        service, topic = (rel.source, rel.target) if rel.type == "publishes" else (rel.target, rel.source)
        rows.append({
            "service": blueprint.components[service].name,
            "action": rel.type,
            "topic": blueprint.components[topic].name,
            "source": ":".join(str(item) for item in (rel.metadata["source_path"], rel.metadata.get("line")) if item),
        })
    for item in blueprint.evidence:
        if item["kind"] == "runtime_topic":
            details = item["details"]
            rows.append({
                "service": blueprint.components[details["component_id"]].name,
                "action": details["direction"],
                "topic": f"set at runtime: {details['expression']}",
                "source": details["source"],
            })
    return sorted(rows, key=lambda row: (row["service"], row["action"], row["topic"]))


def _component_row(component: Component) -> dict[str, str]:
    return {
        "id": component.id,
        "name": component.name,
        "type": component.type,
        "technology": component.technology or "",
        "source_path": component.source_path or "",
    }
