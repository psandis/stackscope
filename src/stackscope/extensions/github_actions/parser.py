from __future__ import annotations

import posixpath
import re

from stackscope.model import Blueprint, Component, Relationship
from stackscope.utils import slugify


def scan(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    workflow_name = rules["default_name"]
    for line in text.splitlines():
        match = re.match(rules["patterns"]["name"], line.strip())
        if match:
            workflow_name = match.group(1).strip("\"'")
            break

    workflow_id = f"github_actions_{slugify(workflow_name)}"
    blueprint.add_component(
        Component(
            id=workflow_id,
            name=workflow_name,
            type="pipeline",
            technology=rules["pipeline_technology"],
            source_path=source_path,
            tags=["ci-cd"],
        )
    )

    for uses in re.findall(rules["patterns"]["uses"], text):
        action_id = f"action_{slugify(uses)}"
        blueprint.add_component(
            Component(
                id=action_id,
                name=uses,
                type="automation",
                technology=rules["action_technology"],
                source_path=source_path,
                tags=["ci-cd"],
            )
        )
        blueprint.add_relationship(
            Relationship(
                source=workflow_id,
                target=action_id,
                type="uses_action",
                label="uses",
                metadata={"source_path": source_path, "confidence": "found"},
            )
        )

    # A workflow builds what it names: a folder, or the repository's own package when a command runs at its root.
    root = source_path.partition(rules["workflow_folder"])[0].rstrip("/")
    named = {posixpath.normpath(posixpath.join(root, found.rstrip("/"))) for pattern in rules["folder_patterns"]
             for found in re.findall(pattern, text, flags=re.MULTILINE)} - {".", root or "."}
    at_root = re.search(rules["root_command_pattern"], text, flags=re.MULTILINE)
    for component in list(blueprint.components.values()):
        folder = str(component.metadata.get("build") or posixpath.dirname(component.source_path or ""))
        own_root = folder.strip(".") == root and (component.type == "application" or bool(component.metadata.get("build")))
        if folder not in named and not (at_root and own_root):
            continue
        ready_made = component.metadata.get("image") and not component.metadata.get("build")
        if component.type in rules["builds_types"] and not ready_made:
            blueprint.add_relationship(
                Relationship(
                    source=workflow_id,
                    target=component.id,
                    type="builds",
                    label="builds",
                    metadata={"source_path": source_path, "confidence": "inferred"},
                )
            )
