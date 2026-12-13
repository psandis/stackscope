from __future__ import annotations

import json
import re
from pathlib import Path

from ...model import Blueprint, Component, Relationship
from ...config import CONFIG
from ...utils import line_of, located, slugify


def scan_package_json(blueprint: Blueprint, source_path: str, text: str) -> None:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return

    app_name = payload.get("name") or Path(source_path).parent.name or "application"
    app_id = slugify(app_name)
    dependencies = payload.get("dependencies") or {}
    name_at = text.find('"name"')
    frameworks = [
        f"{label} {_major(dependencies[package])}".strip()
        for package, label in CONFIG["frameworks"].items()
        if package in dependencies
    ]
    blueprint.add_component(
        Component(
            id=app_id,
            name=app_name,
            type="application",
            technology="node",
            source_path=source_path,
            tags=["package-manifest"],
            metadata={
                "version": payload.get("version"),
                "frameworks": frameworks,
                **located(source_path, line_of(text, max(name_at, 0))),
            },
        )
    )

    for package_name in sorted(dependencies):
        dependency_id = f"pkg_{slugify(package_name)}"
        blueprint.add_component(
            Component(
                id=dependency_id,
                name=package_name,
                type="library",
                technology="npm",
                source_path=source_path,
                tags=["package-manifest"],
                metadata={"requirement": str(dependencies[package_name])},
            )
        )
        blueprint.add_relationship(
            Relationship(
                source=app_id,
                target=dependency_id,
                type="uses_library",
                label="uses",
                metadata={"source_path": source_path, "confidence": "found"},
            )
        )


def _major(requirement: object) -> str:
    match = re.search(r"\d+", str(requirement))
    return match.group(0) if match else ""
