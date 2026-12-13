from __future__ import annotations

from urllib.parse import urlparse

from ...config import CONFIG
from ...model import Blueprint, Component
from ...utils import located, slugify


def scan_env_example(blueprint: Blueprint, source_path: str, text: str) -> None:
    """Read variable names from an example env file. Values are never stored."""
    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        reference = _match_rule(key.upper())
        if reference is not None:
            name, component_type = reference
            component = _attach_env_reference(blueprint, name, value, source_path, component_type)
            _record_facts(component, value, source_path, number)


def _match_rule(key_upper: str) -> tuple[str, str] | None:
    for rule in CONFIG["env_rules"]:
        component_type = rule.get("type", "integration")
        if "contains" in rule and rule["contains"] in key_upper:
            return rule["name"], component_type
        if "prefix" in rule and key_upper.startswith(rule["prefix"]):
            return rule["name"], component_type
        if "suffixes" in rule and key_upper.endswith(tuple(rule["suffixes"])):
            name = key_upper.lower()
            for suffix in rule["suffixes"]:
                name = name.removesuffix(suffix.lower())
            return name.replace("_", "-"), component_type
    return None


def _attach_env_reference(
    blueprint: Blueprint,
    name: str,
    value: str,
    source_path: str,
    component_type: str,
) -> Component:
    target_component = _resolve_env_component(blueprint, name, value, component_type)
    if target_component is None:
        target_component = blueprint.add_component(
            Component(
                id=slugify(name),
                name=name,
                type=component_type,
                technology=name,
                source_path=source_path,
                tags=["env"],
            )
        )
    else:
        target_component.tags = sorted(set(target_component.tags) | {"env"})

    blueprint.add_evidence(
        "env_reference",
        source_path,
        {"name": name, "component_id": target_component.id},
    )
    return target_component


def _record_facts(component: Component, value: str, source_path: str, number: int) -> None:
    where = located(source_path, number)["sources"]
    component.metadata["sources"] = list(dict.fromkeys([*component.metadata.get("sources", []), *where]))
    parsed = urlparse(value)
    protocol = CONFIG["protocols"].get(parsed.scheme)
    if protocol:
        component.metadata["protocol"] = protocol
    try:
        port = parsed.port
    except ValueError:
        port = None
    if port:
        component.metadata["ports"] = list(dict.fromkeys([*component.metadata.get("ports", []), port]))


def _resolve_env_component(
    blueprint: Blueprint,
    name: str,
    value: str,
    component_type: str,
) -> Component | None:
    host = urlparse(value).hostname
    if host:
        host_id = slugify(host)
        if host_id in blueprint.components:
            return blueprint.components[host_id]

    normalized_name = slugify(name)
    if normalized_name in blueprint.components:
        return blueprint.components[normalized_name]

    if component_type == "cloud":
        for component in blueprint.components.values():
            if component.type == "cloud" and component.technology == name:
                return component

    return None
