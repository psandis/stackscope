"""Facts that need the whole project: connection details and env-only services."""

from __future__ import annotations

import posixpath
from pathlib import Path

from ..config import CONFIG
from ..extensions import extensions
from ..model import Blueprint, Component, Relationship
from ..utils import slugify
from .declared import apply_declarations
from .deployment import setting_reads
from .facts import detect_technologies, other_package_between
from ..model.vocabulary import COMPONENT, CONFIDENCE, LINK, META, TAG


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
    for gateway in [item for item in blueprint.components.values() if item.type == COMPONENT.gateway and TAG.docker_compose not in item.tags]:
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
        merged.type, merged.technology = COMPONENT.gateway, technology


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
                        type=LINK.depends_on,
                        label=LINK.connects,
                        metadata={"source_path": address["source"], "line": address["line"], "confidence": CONFIDENCE.found},
                    )
                ]
                blueprint.add_relationship(found[0])
            protocol = address["protocol"] or _connection(target)[0]
            for relationship in found:
                relationship.metadata[META.address] = True
                extra = {key: value for key, value in (("protocol", protocol), ("port", address["port"])) if value}
                relationship.metadata = {**relationship.metadata, **extra}


def _link_env_only_services(blueprint: Blueprint) -> None:
    """A service known from an env example is used by the application when its code reads that variable."""
    applications = [item for item in blueprint.components.values() if item.type == COMPONENT.application]
    if len(applications) != 1:
        return
    linked = {end for relationship in blueprint.relationships for end in (relationship.source, relationship.target)}
    variables: dict[str, set[str]] = {}
    for item in blueprint.evidence:
        if item["kind"] == "env_reference":
            variables.setdefault(item["details"]["component_id"], set()).add(item["details"].get("variable", ""))
    root = Path(blueprint.root_path)
    wanted = {name for names in variables.values() for name in names}
    reads = {setting: (path, line) for path, setting, line in _reads(root, applications[0], wanted)}
    for component in blueprint.components.values():
        if component.type == COMPONENT.integration and component.tags == [TAG.env] and component.id not in linked:
            read = next((reads[name] for name in sorted(variables.get(component.id, ())) if name in reads), None)
            if read is None:
                continue
            blueprint.add_relationship(
                Relationship(
                    source=applications[0].id,
                    target=component.id,
                    type=LINK.calls,
                    label=LINK.calls,
                    metadata={"source_path": read[0], "line": read[1], "confidence": CONFIDENCE.found},
                )
            )


def _reads(root: Path, application: Component, wanted: set[str]) -> list[tuple[str, str, int]]:
    """Where the application's own code reads one of these variables."""
    folder = posixpath.dirname(application.source_path or "")
    files = [path.relative_to(root).as_posix() for path in sorted((root / folder).rglob("*"))
             if path.is_file() and not set(path.relative_to(root).parts) & set(CONFIG["ignored_directories"])]
    return [found for found in setting_reads(root, files) if found[1] in wanted
            and not other_package_between(root, found[0], application)]


def _describe_connections(blueprint: Blueprint) -> None:
    for relationship in blueprint.relationships:
        target = blueprint.components.get(relationship.target)
        if relationship.type != LINK.depends_on or target is None:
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
