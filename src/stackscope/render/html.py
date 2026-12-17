"""Interactive browser preview."""

from __future__ import annotations

from html import escape
from pathlib import PurePath
from ..model import Blueprint
from ..model.persistence import ViewState
from ..model.persistence import build_default_view_state
from ..config import STYLE
from .style import component_display_name
from .style import component_provider
from .style import icon_data_uri
from ..model.summary import summarised
from .template import fill_fragment, fill_preview, script_json


def render_html(blueprint: Blueprint, view_state: ViewState | None = None) -> str:
    full_blueprint = script_json(blueprint.to_dict())
    blueprint = summarised(blueprint)
    title = escape(f"Stackscope Architecture: {blueprint.name}")
    summary = escape(
        f"{len(blueprint.components)} components, {len(blueprint.relationships)} relationships"
    )
    blueprint_name_json = script_json(blueprint.name)
    blueprint_root_json = script_json(blueprint.root_path)
    blueprint_root_display = escape(_display_root_path(blueprint.root_path))
    resolved_view = view_state or build_default_view_state(blueprint)
    initial_view_payload = script_json(resolved_view.to_dict())
    component_payload = script_json(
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
    relationship_payload = script_json(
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
    evidence_payload = script_json(blueprint.evidence)
    component_type_counts: dict[str, int] = {}
    source_tag_counts: dict[str, int] = {}
    for component in blueprint.components.values():
        component_type_counts[component.type] = component_type_counts.get(component.type, 0) + 1
        for tag in component.tags:
            source_tag_counts[tag] = source_tag_counts.get(tag, 0) + 1
    type_pills = "".join(
        fill_fragment("type-pill.html", label=component_type, count=count)
        for component_type, count in sorted(component_type_counts.items())
    )
    source_pills = "".join(
        fill_fragment("source-pill.html", label=source_tag, count=count)
        for source_tag, count in sorted(source_tag_counts.items())
    )
    component_items = "".join(
        fill_fragment(
            "component-item.html",
            id=component.id,
            name=component.name,
            subtitle=" · ".join(filter(None, (component.type, component.technology))),
        )
        for component in sorted(blueprint.components.values(), key=lambda item: (item.type, item.name))
    )
    relationship_items = "".join(
        fill_fragment(
            "relationship-item.html",
            key=f"{relationship.source}|{relationship.type}|{relationship.target}",
            source=relationship.source,
            label=relationship.label or relationship.type,
            target=relationship.target,
        )
        for relationship in blueprint.relationships[:STYLE["preview"]["relationship_limit"]]
    )
    return fill_preview(
        {
            "blueprint_name_json": blueprint_name_json,
            "blueprint_root_display": blueprint_root_display,
            "blueprint_root_json": blueprint_root_json,
            "component_items": component_items,
            "full_blueprint": full_blueprint,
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
