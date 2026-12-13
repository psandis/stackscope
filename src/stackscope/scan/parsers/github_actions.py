from __future__ import annotations

import re

from ...model import Blueprint, Component, Relationship
from ...utils import slugify


def scan_github_actions(blueprint: Blueprint, source_path: str, text: str) -> None:
    workflow_name = "GitHub Actions Workflow"
    for line in text.splitlines():
        match = re.match(r"^name:\s*(.+?)\s*$", line.strip())
        if match:
            workflow_name = match.group(1).strip("\"'")
            break

    workflow_id = f"github_actions_{slugify(workflow_name)}"
    blueprint.add_component(
        Component(
            id=workflow_id,
            name=workflow_name,
            type="pipeline",
            technology="github-actions",
            source_path=source_path,
            tags=["ci-cd"],
        )
    )

    for uses in re.findall(r"uses:\s*([A-Za-z0-9_./@-]+)", text):
        action_id = f"action_{slugify(uses)}"
        blueprint.add_component(
            Component(
                id=action_id,
                name=uses,
                type="automation",
                technology="github-action",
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

    for component in list(blueprint.components.values()):
        if component.type in {"application", "service"}:
            blueprint.add_relationship(
                Relationship(
                    source=workflow_id,
                    target=component.id,
                    type="builds",
                    label="builds",
                    metadata={"source_path": source_path, "confidence": "inferred"},
                )
            )
