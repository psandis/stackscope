from __future__ import annotations

import re

from ...config import CONFIG
from ...model import Blueprint, Component, Relationship
from ...utils import line_of, located, slugify


def scan_terraform(blueprint: Blueprint, source_path: str, text: str) -> None:
    providers = {match.group(1): match for match in re.finditer(r'provider\s+"([a-z0-9_]+)"', text)}
    for provider, match in sorted(providers.items()):
        provider_id = f"cloud_{slugify(provider)}"
        blueprint.add_component(
            Component(
                id=provider_id,
                name=provider.upper(),
                type="cloud",
                technology=provider,
                source_path=source_path,
                tags=["terraform"],
                metadata={**located(source_path, line_of(text, match.start())), **_attributes(text, match.end(), ["region"])},
            )
        )

    for match in re.finditer(r'resource\s+"([a-z0-9_]+)"\s+"([A-Za-z0-9_-]+)"', text):
        resource_type, resource_name = match.groups()
        component_name = f"{resource_type}.{resource_name}"
        component_id = slugify(component_name)
        technology = resource_type
        component_type = _terraform_component_type(resource_type)
        blueprint.add_component(
            Component(
                id=component_id,
                name=component_name,
                type=component_type,
                technology=technology,
                source_path=source_path,
                tags=["terraform"],
                metadata={
                    **located(source_path, line_of(text, match.start())),
                    **_attributes(text, match.end(), CONFIG["terraform_name_attributes"], "resource_name"),
                },
            )
        )
        cloud_name = resource_type.split("_", 1)[0]
        cloud_id = f"cloud_{slugify(cloud_name)}"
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


def _attributes(text: str, start: int, names: list[str], key: str | None = None) -> dict[str, str]:
    """The first of the named string attributes in the block that begins after start."""
    end = text.find("\n}", start)
    block = text[start : end if end >= 0 else len(text)]
    for name in names:
        match = re.search(rf'^\s*{name}\s*=\s*"([^"$]+)"', block, flags=re.MULTILINE)
        if match:
            return {key or name: match.group(1)}
    return {}


def _terraform_component_type(resource_type: str) -> str:
    lowered = resource_type.lower()
    for rule in CONFIG["terraform_types"]:
        if any(keyword in lowered for keyword in rule["contains"]):
            return rule["type"]
    return "infrastructure"
