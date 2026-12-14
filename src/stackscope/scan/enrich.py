"""Facts that need the whole project: connection details and env-only services."""

from __future__ import annotations

import posixpath
from pathlib import Path

from ..config import CONFIG
from ..extensions import extensions
from ..model import Blueprint, Component, Relationship
from ..utils import slugify
from .declared import apply_declarations
from .facts import detect_technologies


def enrich(blueprint: Blueprint, declarations: Path | None = None) -> None:
    _merge_built_in_gateways(blueprint)
    for extension in extensions():
        if extension.resolve:
            extension.resolve(blueprint, extension.rules)
    if declarations is not None:
        apply_declarations(blueprint, declarations)
    detect_technologies(blueprint)
    _link_env_only_services(blueprint)
    _describe_connections(blueprint)
    _apply_addresses(blueprint)


def _merge_built_in_gateways(blueprint: Blueprint) -> None:
    """A gateway configuration inside a service's build folder is that service, not a second one."""
    for gateway in [item for item in blueprint.components.values() if item.type == "gateway" and "docker-compose" not in item.tags]:
        folder = posixpath.dirname(gateway.source_path or "")
        owner = next(
            (item for item in blueprint.components.values() if folder and item.metadata.get("build") == folder),
            None,
        )
        if owner is None:
            continue
        owner_id, technology = owner.id, gateway.technology
        blueprint.merge_components(gateway.id, owner_id)
        merged = blueprint.components[owner_id]
        merged.type, merged.technology = "gateway", technology


def _apply_addresses(blueprint: Blueprint) -> None:
    """The address a service is configured with beats published ports and defaults."""
    for component in list(blueprint.components.values()):
        for address in component.metadata.get("connections", []):
            target = blueprint.components.get(slugify(address["host"]))
            if target is None or target.id == component.id:
                continue
            found = [
                rel for rel in blueprint.relationships if rel.source == component.id and rel.target == target.id
            ]
            if not found:
                found = [
                    Relationship(
                        source=component.id,
                        target=target.id,
                        type="depends_on",
                        label="connects",
                        metadata={"source_path": address["source"], "line": address["line"], "confidence": "found"},
                    )
                ]
                blueprint.add_relationship(found[0])
            protocol = address["protocol"] or _connection(target)[0]
            for relationship in found:
                relationship.metadata["address"] = True
                extra = {key: value for key, value in (("protocol", protocol), ("port", address["port"])) if value}
                relationship.metadata = {**relationship.metadata, **extra}


def _link_env_only_services(blueprint: Blueprint) -> None:
    """A service known only from an env example is probably used by the application."""
    applications = [item for item in blueprint.components.values() if item.type == "application"]
    if len(applications) != 1:
        return
    linked = {end for relationship in blueprint.relationships for end in (relationship.source, relationship.target)}
    for component in blueprint.components.values():
        if component.type == "integration" and component.tags == ["env"] and component.id not in linked:
            blueprint.add_relationship(
                Relationship(
                    source=applications[0].id,
                    target=component.id,
                    type="calls",
                    label="calls",
                    metadata={"source_path": component.source_path or "", "confidence": "inferred"},
                )
            )


def _describe_connections(blueprint: Blueprint) -> None:
    for relationship in blueprint.relationships:
        target = blueprint.components.get(relationship.target)
        if relationship.type != "depends_on" or target is None:
            continue
        protocol, port = _connection(target)
        if protocol:
            relationship.metadata = {**relationship.metadata, "protocol": protocol}
        if port:
            relationship.metadata = {**relationship.metadata, "port": port}


def _connection(target: Component) -> tuple[str | None, int | None]:
    technology = target.technology or ""
    protocol = target.metadata.get("protocol") or target.metadata.get("default_protocol") or CONFIG["protocols"].get(technology)
    ports = target.metadata.get("ports") or []
    return protocol, ports[0] if ports else target.metadata.get("default_port", CONFIG["default_ports"].get(technology))
