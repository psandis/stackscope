"""Turn the Java findings into Kafka topics and who writes and reads them."""

from __future__ import annotations

import posixpath
import re

from ..model import Blueprint, Component, Relationship
from ..utils import slugify


def resolve_topics(blueprint: Blueprint) -> None:
    constants: dict[tuple[str, str], str] = {}
    aliases: dict[tuple[str, str], str] = {}
    usages = []
    stacks = []
    other = []
    for item in blueprint.evidence:
        details, source = item["details"], item["source_path"]
        if item["kind"] == "java_constant":
            key = (source, details["name"])
            if "value" in details:
                constants[key] = details["value"]
            else:
                aliases[key] = details["alias"]
        elif item["kind"] == "java_kafka":
            usages.append((source, details))
        elif item["kind"] == "java_stack":
            stacks.append((source, details))
        else:
            other.append(item)
    blueprint.evidence[:] = other
    _describe_java(blueprint, stacks)

    for source, details in usages:
        owner = _owner(blueprint, source)
        if owner is None:
            continue
        where = f"{source}:{details['line']}"
        direction, expression = details["direction"], details["expression"]
        topic = _value(expression, source, constants, aliases)
        if topic is None:
            blueprint.add_evidence(
                "kafka_runtime_topic", source,
                {"component_id": owner.id, "direction": direction, "expression": expression, "source": where},
            )
            continue
        name = f"matching {topic}" if details["is_pattern"] else topic
        topic_component = blueprint.add_component(
            Component(
                id=f"topic_{slugify(name) if not details['is_pattern'] else 'pattern'}",
                name=name,
                type="topic",
                technology="kafka-topic",
                source_path=source,
                tags=["java"],
                metadata={"sources": [where]},
            )
        )
        ends = (owner.id, topic_component.id) if direction == "publishes" else (topic_component.id, owner.id)
        blueprint.add_relationship(
            Relationship(
                source=ends[0],
                target=ends[1],
                type=direction,
                label=direction,
                metadata={"source_path": source, "line": details["line"], "confidence": "found"},
            )
        )


def _describe_java(blueprint: Blueprint, stacks: list) -> None:
    for source, details in sorted(stacks, key=lambda item: item[0]):
        owner = _owner(blueprint, source)
        if owner is None or owner.type == "datastore":
            continue
        if owner.technology == "container":
            owner.technology = "java"
        for key, field in (("framework", "frameworks"), ("api", "apis")):
            if key in details:
                owner.metadata[field] = list(dict.fromkeys([*owner.metadata.get(field, []), details[key]]))


def _owner(blueprint: Blueprint, source: str) -> Component | None:
    """The service named like the module folder, else the only application."""
    for part in reversed(source.split("/src/")[0].split("/")):
        found = blueprint.components.get(slugify(part))
        if found is not None and found.type != "topic":
            return found
    applications = [item for item in blueprint.components.values() if item.type == "application"]
    return applications[0] if len(applications) == 1 else None


def _value(expression: str, source: str, constants: dict, aliases: dict) -> str | None:
    """A literal, or a constant from the same file, else one with a single value in the project."""
    literal = re.fullmatch(r'"([^"]*)"', expression)
    if literal:
        return literal.group(1)
    if not re.fullmatch(r"[A-Za-z_][\w.]*", expression):
        return None
    name = expression.rsplit(".", 1)[-1]
    name = aliases.get((source, name), name)
    if (source, name) in constants:
        return constants[(source, name)]
    # A qualified or upper case name points to a constant in another file.
    if "." not in expression and not name.isupper():
        return None
    owner = expression.rsplit(".", 1)[0] if "." in expression else None
    values = {
        value for (file, key), value in constants.items()
        if key == name and (owner is None or posixpath.basename(file) == f"{owner}.java")
    }
    return values.pop() if len(values) == 1 else None
