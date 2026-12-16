"""Read variable names from an example env file. Values are never stored."""

from __future__ import annotations

from urllib.parse import urlparse

from stackscope.config import CONFIG
from stackscope.model import Blueprint, Component
from stackscope.utils import located, slugify


def scan(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith(rules["comment"]) or "=" not in line:
            continue

        key, value = line.split("=", 1)
        reference = _match_rule(key.upper(), rules)
        if reference is not None:
            name, component_type = reference
            component = _attach(blueprint, name, value, source_path, component_type, key.strip())
            _record_facts(component, value, source_path, number)


def _match_rule(key_upper: str, rules: dict) -> tuple[str, str] | None:
    for rule in rules["variables"]:
        component_type = rule.get("type", rules["default_type"])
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


def _attach(blueprint: Blueprint, name: str, value: str, source_path: str, component_type: str, variable: str) -> Component:
    target = _resolve(blueprint, name, value, component_type)
    if target is None:
        target = blueprint.add_component(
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
        target.tags = sorted(set(target.tags) | {"env"})

    blueprint.add_evidence("env_reference", source_path, {"name": name, "component_id": target.id, "variable": variable})
    return target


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


def _resolve(blueprint: Blueprint, name: str, value: str, component_type: str) -> Component | None:
    host = urlparse(value).hostname
    if host and slugify(host) in blueprint.components:
        return blueprint.components[slugify(host)]

    if slugify(name) in blueprint.components:
        return blueprint.components[slugify(name)]

    if component_type == "cloud":
        for component in blueprint.components.values():
            if component.type == "cloud" and component.technology == name:
                return component
    return None
