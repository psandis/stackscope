from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import STYLE
from .blueprint import Blueprint, Component, Relationship
from .summary import summarised
from .vocabulary import EVIDENCE


@dataclass(slots=True)
class ViewNode:
    id: str
    x: int
    y: int
    group: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"id": self.id, "x": self.x, "y": self.y}
        if self.group:
            payload["group"] = self.group
        return payload


@dataclass(slots=True)
class ViewState:
    blueprint_name: str
    root_path: str
    nodes: dict[str, ViewNode] = field(default_factory=dict)
    hidden_components: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "blueprint_name": self.blueprint_name,
            "root_path": self.root_path,
            "nodes": [self.nodes[node_id].to_dict() for node_id in sorted(self.nodes)],
            "hidden_components": sorted(set(self.hidden_components)),
            "metadata": self.metadata,
        }


_EVIDENCE_FIELDS = {
    EVIDENCE.reference: {"target": str, "evidence": str, "folder": bool},
    EVIDENCE.use: {"technology": str, "evidence": str, "node": str},
    EVIDENCE.owner: {"folder": bool, "node": str},
    EVIDENCE.notes: {"files": int, "settings": list, "unnamed": dict, "only_named": list},
}


def _validate_evidence(index: int, item: dict) -> None:
    location = f"evidence[{index}]"
    if not isinstance(item, dict):
        raise ValueError(f"{location}: expected an object")
    for field_name, expected in (("kind", str), ("source_path", str), ("details", dict)):
        if not isinstance(item.get(field_name), expected):
            raise ValueError(f"{location}.{field_name}: missing or invalid field")
    for field_name, expected in _EVIDENCE_FIELDS.get(item["kind"], {}).items():
        if not isinstance(item["details"].get(field_name), expected):
            raise ValueError(f"{location}.details.{field_name}: missing or invalid field")


def blueprint_from_dict(payload: dict[str, Any]) -> Blueprint:
    if "blueprint" in payload and isinstance(payload["blueprint"], dict):
        payload = payload["blueprint"]
    blueprint = Blueprint(name=str(payload.get("name", "blueprint")), root_path=str(payload.get("root_path", "")))
    for item in payload.get("components", []):
        blueprint.add_component(
            Component(
                id=str(item["id"]),
                name=str(item.get("name", item["id"])),
                type=str(item.get("type", "application")),
                technology=item.get("technology"),
                source_path=item.get("source_path"),
                tags=[str(tag) for tag in item.get("tags", [])],
                metadata=dict(item.get("metadata", {})),
            )
        )
    for item in payload.get("relationships", []):
        blueprint.add_relationship(
            Relationship(
                source=str(item["source"]),
                target=str(item["target"]),
                type=str(item.get("type", "connects_to")),
                label=item.get("label"),
                metadata=dict(item.get("metadata", {})),
            )
        )
    evidence = payload.get("evidence", [])
    if not isinstance(evidence, list):
        raise ValueError("evidence: expected a list")
    for index, item in enumerate(evidence):
        _validate_evidence(index, item)
        blueprint.evidence.append(dict(item))
    return blueprint


def load_blueprint(path: str | Path) -> Blueprint:
    return _load_json(path, blueprint_from_dict, "blueprint")


def save_blueprint(path: str | Path, blueprint: Blueprint) -> None:
    Path(path).write_text(json.dumps(blueprint.to_dict(), indent=2), encoding="utf-8")


def view_state_from_dict(payload: dict[str, Any]) -> ViewState:
    if "view_state" in payload and isinstance(payload["view_state"], dict):
        payload = payload["view_state"]
    nodes = {
        str(item["id"]): ViewNode(
            id=str(item["id"]),
            x=int(item.get("x", 0)),
            y=int(item.get("y", 0)),
            group=str(item["group"]) if item.get("group") else None,
        )
        for item in payload.get("nodes", [])
    }
    return ViewState(
        blueprint_name=str(payload.get("blueprint_name", "")),
        root_path=str(payload.get("root_path", "")),
        nodes=nodes,
        hidden_components=[str(item) for item in payload.get("hidden_components", [])],
        metadata=dict(payload.get("metadata", {})),
    )


def load_view_state(path: str | Path) -> ViewState:
    return _load_json(path, view_state_from_dict, "view state")


def _load_json(path: str | Path, parse, label: str):
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("expected a JSON object")
        if (key := label.replace(" ", "_")) in payload and not isinstance(payload[key], dict):
            raise ValueError(f"expected a JSON object in {key}")
        return parse(payload)
    except (AttributeError, KeyError, OSError, OverflowError, TypeError, ValueError) as error:
        raise ValueError(f"{path}: invalid {label}: {error}") from error


def save_view_state(path: str | Path, view_state: ViewState) -> None:
    Path(path).write_text(json.dumps(view_state.to_dict(), indent=2), encoding="utf-8")


def build_default_view_state(blueprint: Blueprint) -> ViewState:
    blueprint = summarised(blueprint)
    nodes: dict[str, ViewNode] = {}
    layout = STYLE["layout"]
    margins, column_width, row_gap = layout["margins"], layout["column_width"], layout["row_gap"]
    grouped: set[str] = set()

    ordered_groups: list[tuple[str, list[Component]]] = []
    for title, component_types in STYLE["lanes"]:
        members = [
            component
            for component in sorted(blueprint.components.values(), key=lambda item: item.id)
            if component.type in component_types
        ]
        if members:
            ordered_groups.append((title, members))
            grouped.update(component.id for component in members)

    ungrouped = [
        component
        for component in sorted(blueprint.components.values(), key=lambda item: item.id)
        if component.id not in grouped
    ]
    if ungrouped:
        ordered_groups.append((STYLE["fallback_lane"], ungrouped))

    for column_index, (title, members) in enumerate(ordered_groups):
        base_x = margins["left"] + column_index * column_width
        for row_index, component in enumerate(members):
            width, height = STYLE["shapes"].get(component.type, STYLE["shapes"]["default"])["size"]
            nodes[component.id] = ViewNode(
                id=component.id,
                x=base_x + width // 2,
                y=margins["top"] + row_index * row_gap + height // 2,
                group=title,
            )

    return ViewState(
        blueprint_name=blueprint.name,
        root_path=blueprint.root_path,
        nodes=nodes,
        metadata={"generated_by": "stackscope"},
    )

