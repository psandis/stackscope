from __future__ import annotations

import re

from stackscope.model import Blueprint, Component, Relationship
from stackscope.utils import line_of, located, slugify


def scan(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    patterns = rules["patterns"]
    providers = {match.group(1): match for match in re.finditer(patterns["provider"], text)}
    for provider, match in sorted(providers.items()):
        provider_id = f"cloud_{slugify(provider)}"
        blueprint.add_component(
            Component(
                id=provider_id,
                name=rules["provider_names"].get(provider, provider.upper()),
                type="cloud",
                technology=provider,
                source_path=source_path,
                tags=["terraform"],
                metadata={
                    **located(source_path, line_of(text, match.start())),
                    **_attributes(text, match.end(), rules["region_attributes"], rules),
                },
            )
        )

    for match in re.finditer(patterns["resource"], text):
        resource_type, resource_name = match.groups()
        component_name = f"{resource_type}.{resource_name}"
        component_id = slugify(component_name)
        blueprint.add_component(
            Component(
                id=component_id,
                name=component_name,
                type=_component_type(resource_type, rules),
                technology=resource_type,
                source_path=source_path,
                tags=["terraform"],
                metadata={
                    **located(source_path, line_of(text, match.start())),
                    **_attributes(text, match.end(), rules["name_attributes"], rules, "resource_name"),
                },
            )
        )
        cloud_id = f"cloud_{slugify(resource_type.split('_', 1)[0])}"
        if cloud_id in blueprint.components:
            blueprint.add_relationship(
                Relationship(
                    source=component_id,
                    target=cloud_id,
                    type="hosted_on",
                    label="hosted_on",
                    metadata={"source_path": source_path, "confidence": "found"},
                )
            )


def _attributes(text: str, start: int, names: list[str], rules: dict, key: str | None = None) -> dict[str, str]:
    """The first of the named string attributes in the block that begins after start."""
    end = text.find("\n}", start)
    block = text[start : end if end >= 0 else len(text)]
    for name in names:
        match = re.search(rules["patterns"]["attribute"].replace("{name}", name), block, flags=re.MULTILINE)
        if match:
            return {key or name: match.group(1)}
    return {}


def _component_type(resource_type: str, rules: dict) -> str:
    lowered = resource_type.lower()
    for rule in rules["types"]:
        if any(keyword in lowered for keyword in rule["contains"]):
            return rule["type"]
    return rules["default_type"]
