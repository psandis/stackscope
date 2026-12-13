from __future__ import annotations

import re

from ...config import CONFIG
from ...model import Blueprint, Component
from ...utils import line_of, located, slugify


def scan_kubernetes(blueprint: Blueprint, source_path: str, text: str) -> None:
    documents = text.split("---")
    offset = 0
    for document in documents:
        start, offset = offset, offset + len(document) + 3
        kind_match = re.search(r"^\s*kind:\s*([A-Za-z]+)", document, flags=re.MULTILINE)
        name_match = re.search(r"^\s*name:\s*([A-Za-z0-9._-]+)", document, flags=re.MULTILINE)
        if not kind_match or not name_match:
            continue

        kind = kind_match.group(1)
        resource_name = name_match.group(1)
        component_type = CONFIG["kubernetes_kinds"].get(kind, "infrastructure")

        blueprint.add_component(
            Component(
                id=slugify(resource_name),
                name=resource_name,
                type=component_type,
                technology=f"kubernetes-{kind.lower()}",
                source_path=source_path,
                tags=["kubernetes"],
                metadata={
                    **_kubernetes_metadata(kind, document),
                    **located(source_path, line_of(text, start + name_match.start(1))),
                },
            )
        )


def _kubernetes_metadata(kind: str, document: str) -> dict[str, object]:
    metadata: dict[str, object] = {}
    if kind != "Service":
        return metadata

    selectors = dict(re.findall(r"^\s{2,}([A-Za-z0-9._/-]+):\s*([A-Za-z0-9._-]+)\s*$", _service_selector_block(document), flags=re.MULTILINE))
    if selectors:
        metadata["selectors"] = selectors
    return metadata


def _service_selector_block(document: str) -> str:
    match = re.search(r"selector:\s*\n((?:\s{4,}.+\n?)*)", document, flags=re.MULTILINE)
    if not match:
        return ""
    return match.group(1)
