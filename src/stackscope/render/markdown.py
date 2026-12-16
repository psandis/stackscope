"""Markdown summary."""

from __future__ import annotations

from ..model import Blueprint
from ..model.summary import summarised


def render_markdown(blueprint: Blueprint) -> str:
    blueprint = summarised(blueprint)
    lines = [
        f"# Architecture Summary: {blueprint.name}",
        "",
        f"Root path: `{blueprint.root_path}`",
        "",
        "## Components",
        "",
        "| ID | Name | Type | Technology | Source |",
        "| --- | --- | --- | --- | --- |",
    ]

    for component in sorted(blueprint.components.values(), key=lambda item: item.id):
        lines.append(
            f"| {component.id} | {component.name} | {component.type} | {component.technology or ''} | {component.source_path or ''} |"
        )

    lines.extend(["", "## Relationships", "", "| Source | Target | Type | Label |", "| --- | --- | --- | --- |"])
    for relationship in blueprint.relationships:
        lines.append(
            f"| {relationship.source} | {relationship.target} | {relationship.type} | {relationship.label or ''} |"
        )

    return "\n".join(lines)
