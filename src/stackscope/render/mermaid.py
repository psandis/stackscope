"""Mermaid diagram."""

from __future__ import annotations

from ..config import STYLE
from ..model import Blueprint
from .style import component_display_name
from .style import component_provider
from ..model.summary import summarised


def render_mermaid(blueprint: Blueprint) -> str:
    blueprint = summarised(blueprint)
    lines = ["graph TD"]
    grouped_ids: set[str] = set()
    for title, component_types in STYLE["lanes"]:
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

    class_defs = STYLE["mermaid_classes"]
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
    opening, closing = _shape(component)["mermaid"]
    return f"{component.id}{opening}{label}{closing}"


def _mermaid_component_classes(component) -> list[str]:
    if component.type == "cloud":
        return [f"cloud-{component_provider(component) or 'generic'}"]
    name = _shape(component).get("mermaid_class")
    return [name] if name else []


def _shape(component) -> dict:
    return STYLE["shapes"].get(component.type, STYLE["shapes"]["default"])
