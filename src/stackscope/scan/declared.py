"""Facts the author states in stackscope.json, for what files cannot show. Marked as declared."""

from __future__ import annotations

import json
from pathlib import Path

from ..config import CONFIG
from ..model import Blueprint, Component, Relationship
from ..model.vocabulary import ID
from ..utils import slugify


def apply_declarations(blueprint: Blueprint, path: Path) -> None:
    if not path.is_file():
        return
    try:
        _apply(blueprint, path, json.loads(path.read_text(encoding="utf-8")))
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from error


def _apply(blueprint: Blueprint, path: Path, declared: dict) -> None:
    if not isinstance(declared, dict):
        raise ValueError("declarations must be a JSON object")

    for direction in ("publishes", "consumes"):
        for item in declared.get(direction, []):
            service = blueprint.components.get(slugify(item["service"]))
            if service is None:
                raise ValueError(f"no service called {item['service']}")
            topic_id = f"{ID.topic_component}{slugify(item['topic'])}"
            existing = blueprint.components.get(topic_id)
            topic = blueprint.add_component(
                Component(
                    id=topic_id,
                    name=item["topic"],
                    type=CONFIG["declared_topic"]["type"],
                    technology=item.get("technology") or (existing.technology if existing else None)
                    or CONFIG["declared_topic"]["technology"],
                    source_path=path.name,
                    tags=["declared"],
                )
            )
            ends = (service.id, topic.id) if direction == "publishes" else (topic.id, service.id)
            blueprint.add_relationship(
                Relationship(*ends, type=direction, label=direction,
                             metadata={"source_path": path.name, "confidence": "declared"})
            )

    for name, description in declared.get("descriptions", {}).items():
        component = blueprint.components.get(slugify(name))
        if component is None:
            component = blueprint.components.get(f"{ID.topic_component}{slugify(name)}")
        if component is not None:
            component.metadata["description"] = description

    for item in declared.get("external", []):
        blueprint.add_evidence("declared_external", path.name, dict(item))
