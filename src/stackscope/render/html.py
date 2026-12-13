"""Interactive browser preview."""

from __future__ import annotations

from html import escape
from pathlib import PurePath
import json
from ..model import Blueprint
from ..model.persistence import ViewState
from ..model.persistence import build_default_view_state
from .mermaid import render_mermaid
from .style import component_display_name
from .style import component_provider
from .style import icon_data_uri
from .template import fill_preview


def render_html(blueprint: Blueprint, view_state: ViewState | None = None) -> str:
    mermaid = render_mermaid(blueprint)
    title = escape(f"Stackscope Architecture: {blueprint.name}")
    summary = escape(
        f"{len(blueprint.components)} components, {len(blueprint.relationships)} relationships"
    )
    blueprint_name_json = json.dumps(blueprint.name)
    blueprint_root_json = json.dumps(blueprint.root_path)
    blueprint_root_display = escape(_display_root_path(blueprint.root_path))
    resolved_view = view_state or build_default_view_state(blueprint)
    initial_view_payload = json.dumps(resolved_view.to_dict())
    component_payload = json.dumps(
        [
            {
                "id": component.id,
                "name": component.name,
                "display_name": component_display_name(component),
                "type": component.type,
                "technology": component.technology or "",
                "provider": component_provider(component),
                "icon_uri": icon_data_uri(component),
                "source_path": component.source_path or "",
                "tags": component.tags,
                "metadata": component.metadata,
            }
            for component in sorted(blueprint.components.values(), key=lambda item: (item.type, item.name))
        ]
    )
    relationship_payload = json.dumps(
        [
            {
                "key": f"{relationship.source}|{relationship.type}|{relationship.target}",
                "source": relationship.source,
                "target": relationship.target,
                "type": relationship.type,
                "label": relationship.label or relationship.type,
                "metadata": relationship.metadata,
            }
            for relationship in blueprint.relationships
        ]
    )
    evidence_payload = json.dumps(blueprint.evidence)
    component_type_counts: dict[str, int] = {}
    source_tag_counts: dict[str, int] = {}
    for component in blueprint.components.values():
        component_type_counts[component.type] = component_type_counts.get(component.type, 0) + 1
        for tag in component.tags:
            source_tag_counts[tag] = source_tag_counts.get(tag, 0) + 1
    type_pills = "".join(
        f'<li><button class="type-filter" type="button" data-component-type="{escape(component_type)}"><span>{escape(component_type)}</span><strong>{count}</strong></button></li>'
        for component_type, count in sorted(component_type_counts.items())
    )
    source_pills = "".join(
        f'<li><button class="source-filter" type="button" data-source-tag="{escape(source_tag)}"><span>{escape(source_tag)}</span><strong>{count}</strong></button></li>'
        for source_tag, count in sorted(source_tag_counts.items())
    )
    component_items = "".join(
        (
            f'<li><button class="component-item" type="button" data-component-id="{escape(component.id)}">'
            f"<strong>{escape(component.name)}</strong>"
            f"<span>{escape(component.type)}"
            + (f" · {escape(component.technology)}" if component.technology else "")
            + "</span>"
            "</button></li>"
        )
        for component in sorted(blueprint.components.values(), key=lambda item: (item.type, item.name))
    )
    relationship_items = "".join(
        (
            f'<li><button class="relationship-item" type="button" data-relationship-key="{escape(f"{relationship.source}|{relationship.type}|{relationship.target}")}">'
            f"<strong>{escape(relationship.source)}</strong>"
            f"<span>{escape(relationship.label or relationship.type)}</span>"
            f"<strong>{escape(relationship.target)}</strong>"
            "</button></li>"
        )
        for relationship in blueprint.relationships[:12]
    )
    return fill_preview(
        {
            "blueprint_name_json": blueprint_name_json,
            "blueprint_root_display": blueprint_root_display,
            "blueprint_root_json": blueprint_root_json,
            "component_items": component_items,
            "component_payload": component_payload,
            "evidence_payload": evidence_payload,
            "heading": escape(blueprint.name),
            "initial_view_payload": initial_view_payload,
            "relationship_items": relationship_items,
            "relationship_payload": relationship_payload,
            "source_pills": source_pills,
            "summary": summary,
            "title": title,
            "type_pills": type_pills,
        }
    )


def _display_root_path(root_path: str) -> str:
    path = PurePath(root_path)
    parts = list(path.parts)
    if len(parts) <= 3:
        return str(path)
    return "/".join(parts[-3:])
