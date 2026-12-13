"""Mermaid diagram."""

from __future__ import annotations

from ..model import Blueprint
from .style import component_display_name
from .style import component_provider


def render_mermaid(blueprint: Blueprint) -> str:
    lines = ["graph TD"]
    groups = {
        "Delivery": {"pipeline", "automation"},
        "Application": {"application", "service", "gateway"},
        "Data": {"datastore", "storage"},
        "Platform": {"cloud", "infrastructure", "configuration"},
        "Edge": {"integration", "library"},
    }

    grouped_ids: set[str] = set()
    for title, component_types in groups.items():
        members = [
            component
            for component in sorted(blueprint.components.values(), key=lambda item: item.id)
            if component.type in component_types
        ]
        if not members:
            continue
        lines.append(f"  subgraph {title}")
        for component in members:
            label = _mermaid_component_label(component)
            lines.append(f"    {_mermaid_node(component, label)}")
            grouped_ids.add(component.id)
        lines.append("  end")

    for component in sorted(blueprint.components.values(), key=lambda item: item.id):
        if component.id in grouped_ids:
            continue
        label = _mermaid_component_label(component)
        lines.append(f"  {_mermaid_node(component, label)}")

    for relationship in blueprint.relationships:
        label = relationship.label or relationship.type
        lines.append(f"  {relationship.source} -->|{label}| {relationship.target}")

    classes: dict[str, list[str]] = {}
    for component in sorted(blueprint.components.values(), key=lambda item: item.id):
        for class_name in _mermaid_component_classes(component):
            classes.setdefault(class_name, []).append(component.id)

    class_defs = {
        "cloud-aws": "fill:#fff7ed,stroke:#c2410c,color:#9a3412,stroke-width:1.5px",
        "cloud-azure": "fill:#eff6ff,stroke:#1d4ed8,color:#1e3a8a,stroke-width:1.5px",
        "cloud-gcp": "fill:#ecfeff,stroke:#0891b2,color:#155e75,stroke-width:1.5px",
        "cloud-generic": "fill:#f8fafc,stroke:#64748b,color:#334155,stroke-width:1.5px",
        "storage-node": "fill:#effdf5,stroke:#16a34a,color:#14532d,stroke-width:1.5px",
        "datastore-node": "fill:#f0fdf4,stroke:#22c55e,color:#166534,stroke-width:1.5px",
        "gateway-node": "fill:#eff6ff,stroke:#2563eb,color:#1d4ed8,stroke-width:1.5px",
    }
    for class_name, definition in class_defs.items():
        if class_name in classes:
            lines.append(f"  classDef {class_name} {definition}")
    for class_name, component_ids in classes.items():
        if component_ids:
            lines.append(f"  class {','.join(component_ids)} {class_name}")

    return "\n".join(lines)


def _mermaid_component_label(component) -> str:
    return f"{component_display_name(component)}\\n({component.type})"


def _mermaid_node(component, label: str) -> str:
    if component.type == "cloud":
        return f'{component.id}(["{label}"])'
    if component.type == "storage":
        return f'{component.id}[/"{label}"/]'
    if component.type == "datastore":
        return f'{component.id}[("{label}")]'
    if component.type == "gateway":
        return f'{component.id}{{"{label}"}}'
    return f'{component.id}["{label}"]'


def _mermaid_component_classes(component) -> list[str]:
    classes: list[str] = []
    if component.type == "gateway":
        classes.append("gateway-node")
    if component.type == "storage":
        classes.append("storage-node")
    if component.type == "datastore":
        classes.append("datastore-node")
    if component.type == "cloud":
        provider = component_provider(component)
        if provider == "aws":
            classes.append("cloud-aws")
        elif provider == "gcp":
            classes.append("cloud-gcp")
        elif provider == "azure":
            classes.append("cloud-azure")
        else:
            classes.append("cloud-generic")
    return classes
