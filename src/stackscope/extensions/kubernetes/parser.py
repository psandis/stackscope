from __future__ import annotations

import re

from stackscope.model import Blueprint, Component
from stackscope.utils import line_of, located, slugify


def scan(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    patterns, separator = rules["patterns"], rules["document_separator"]
    offset = 0
    for document in text.split(separator):
        start, offset = offset, offset + len(document) + len(separator)
        kind_match = re.search(patterns["kind"], document, flags=re.MULTILINE)
        name_match = re.search(patterns["name"], document, flags=re.MULTILINE)
        if not kind_match or not name_match:
            continue

        kind = kind_match.group(1)
        resource_name = name_match.group(1)
        blueprint.add_component(
            Component(
                id=slugify(resource_name),
                name=resource_name,
                type=rules["kinds"].get(kind, rules["default_type"]),
                technology=f"kubernetes-{kind.lower()}",
                source_path=source_path,
                tags=["kubernetes"],
                metadata={
                    **_selectors(kind, document, rules),
                    **located(source_path, line_of(text, start + name_match.start(1))),
                },
            )
        )


def _selectors(kind: str, document: str, rules: dict) -> dict[str, object]:
    if kind != rules["selector_kind"]:
        return {}
    block = re.search(rules["patterns"]["selector_block"], document, flags=re.MULTILINE)
    if not block:
        return {}
    selectors = dict(re.findall(rules["patterns"]["selector_entry"], block.group(1), flags=re.MULTILINE))
    return {"selectors": selectors} if selectors else {}
