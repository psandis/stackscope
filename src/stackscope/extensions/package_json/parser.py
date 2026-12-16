from __future__ import annotations

import json
import re
from pathlib import Path

from stackscope.model import Blueprint, Component, Relationship
from stackscope.model.vocabulary import COMPONENT, CONFIDENCE, ID, LINK, TAG
from stackscope.utils import line_of, located, slugify


def scan(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return

    app_name = payload.get("name") or Path(source_path).parent.name or rules["default_name"]
    app_id = slugify(app_name)
    dependencies = payload.get("dependencies") or {}
    name_at = text.find('"name"')
    frameworks = [
        f"{label} {_major(dependencies[package], rules)}".strip()
        for package, label in rules["frameworks"].items()
        if package in dependencies
    ]
    proxied = re.match(rules["patterns"]["proxy_address"], str(payload.get("proxy") or ""))
    connections = [{"host": proxied.group("host"), "port": int(proxied.group("port") or 0) or None, "protocol": None,
                    "source": source_path, "line": line_of(text, max(text.find('"proxy"'), 0))}] if proxied else []
    blueprint.add_component(
        Component(
            id=app_id,
            name=app_name,
            type=COMPONENT.application,
            technology=rules["technology"],
            source_path=source_path,
            tags=[TAG.package_manifest],
            metadata={
                "version": payload.get("version"),
                "frameworks": frameworks,
                **({"connections": connections} if connections else {}),
                **located(source_path, line_of(text, max(name_at, 0))),
                # The root of a workspace only holds its packages together.
                **({"workspace_root": True} if "workspaces" in payload or (payload.get("private") and not dependencies) else {}),
            },
        )
    )

    for package_name in sorted(dependencies):
        dependency_id = f"{ID.library_component}{slugify(package_name)}"
        blueprint.add_component(
            Component(
                id=dependency_id,
                name=package_name,
                type=COMPONENT.library,
                technology=rules["library_technology"],
                source_path=source_path,
                tags=[TAG.package_manifest],
                # A requirement can be a URL with a token in it. The token is not kept.
                metadata={"requirement": re.sub(rules["patterns"]["url_credentials"], "", str(dependencies[package_name]))},
            )
        )
        blueprint.add_relationship(
            Relationship(
                source=app_id,
                target=dependency_id,
                type=LINK.uses_library,
                label=LINK.uses,
                metadata={"source_path": source_path, "confidence": CONFIDENCE.found},
            )
        )


def resolve(blueprint: Blueprint, rules: dict) -> None:
    """A dependency on a package of the same project is a link between two applications, not a library."""
    packages = {
        item.name: item for item in blueprint.components.values()
        if item.type == COMPONENT.application and TAG.package_manifest in item.tags
    }
    own = {
        item.id: packages[item.name].id for item in blueprint.components.values()
        if item.type == COMPONENT.library and item.name in packages
    }
    links = [item for item in blueprint.relationships if item.target in own]
    blueprint.relationships = [item for item in blueprint.relationships if item.target not in own]
    for key in own:
        del blueprint.components[key]
    for link in links:
        blueprint.add_relationship(
            Relationship(source=link.source, target=own[link.target], type=LINK.uses, label=LINK.uses, metadata=link.metadata)
        )

    for item in list(packages.values()):
        linked = any(item.id in (r.source, r.target) for r in blueprint.relationships if r.type in (LINK.uses, LINK.uses_library))
        if item.metadata.get("workspace_root") and len(packages) > 1 and not linked:
            del blueprint.components[item.id]
            blueprint.relationships = [r for r in blueprint.relationships if item.id not in (r.source, r.target)]


def _major(requirement: object, rules: dict) -> str:
    match = re.search(rules["patterns"]["major_version"], str(requirement))
    return match.group(0) if match else ""
