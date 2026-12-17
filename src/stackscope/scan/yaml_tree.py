"""Walking a YAML document that keeps the line of every key. Used by everything that reads deployment files."""

from __future__ import annotations

import re

import yaml


def documents(text: str) -> list:
    """The top level mappings of a YAML text. Raises yaml.YAMLError when the text is not YAML."""
    return [node for node in yaml.compose_all(text, Loader=yaml.SafeLoader) if isinstance(node, yaml.MappingNode)]


TEMPLATED = "__templated__"


def written_documents(text: str) -> list:
    """documents(), also for a file that a template tool fills in, such as a Helm chart.

    Lines that only steer the template are left out and each filled-in value is marked TEMPLATED. A
    template that still is not YAML has nothing to read: it is a template, not a broken file.
    """
    try:
        return documents(text)
    except yaml.YAMLError:
        if "{{" not in text:
            raise
    kept = "\n".join("" if re.match(r"\s*\{\{.*\}\}\s*$", line) else re.sub(r"\{\{.*?\}\}", TEMPLATED, line)
                     for line in text.split("\n"))
    try:
        return documents(kept)
    except yaml.YAMLError:
        return []


def mapping(node, ancestors: frozenset[int] = frozenset()) -> dict:
    """Key -> (line of the key, value node). Merge keys bring in the mapping they name."""
    found: dict = {}
    if not isinstance(node, yaml.MappingNode) or id(node) in ancestors:
        return found
    ancestors = ancestors | {id(node)}
    for key, value in node.value:
        if isinstance(key, yaml.ScalarNode) and key.value == "<<":
            for merged in value.value if isinstance(value, yaml.SequenceNode) else [value]:
                for inner, item in mapping(merged, ancestors).items():
                    found.setdefault(inner, item)
        elif isinstance(key, yaml.ScalarNode):
            found[key.value] = (key.start_mark.line + 1, value)
    return found


def items(node) -> list:
    return node.value if isinstance(node, yaml.SequenceNode) else []


def text(node) -> str:
    return node.value if isinstance(node, yaml.ScalarNode) else ""


def line(node) -> int:
    return node.start_mark.line + 1
