"""Java code: scan records what is written, resolve turns it into topics and who uses them."""

from __future__ import annotations

import hashlib
import posixpath
import re

from stackscope.config import CONFIG
from stackscope.model import Blueprint, Component, Relationship
from stackscope.model.vocabulary import CONFIDENCE, ID, NAME
from stackscope.utils import line_of, slugify


def scan(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    kafka = rules["kafka"]
    code = _without_comments(text, rules)
    for pattern in kafka["constants"]:
        for match in re.finditer(pattern, code):
            found = match.groupdict()
            blueprint.add_evidence("java_constant", source_path, {key: value for key, value in found.items() if value})

    for framework, pattern in rules["frameworks"].items():
        if re.search(pattern, code):
            blueprint.add_evidence("java_stack", source_path, {"framework": framework})
    for match in re.finditer(rules["api"], code):
        blueprint.add_evidence("java_stack", source_path, {"api": match.group(1)})

    if not any(re.search(pattern, code) for pattern in kafka["only_files_with"]):
        return
    for direction in ("publishes", "consumes"):
        for rule in kafka[direction]:
            if rule.get("only_with", "") not in code:
                continue
            for match in re.finditer(rule["pattern"], code, flags=re.DOTALL):
                blueprint.add_evidence(
                    "java_kafka",
                    source_path,
                    {
                        "direction": direction,
                        "expression": match.group(1).strip(),
                        "is_pattern": rule.get("is_pattern", False),
                        "line": line_of(code, match.start()),
                    },
                )


def resolve(blueprint: Blueprint, rules: dict) -> None:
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
    _describe(blueprint, stacks, rules)

    kafka = rules["kafka"]
    for source, details in usages:
        owner = _owner(blueprint, source, rules)
        if owner is None:
            continue
        where = f"{source}:{details['line']}"
        direction, expression = details["direction"], details["expression"]
        topic = _value(expression, source, constants, aliases, rules)
        if topic is None:
            blueprint.add_evidence(
                "runtime_topic", source,
                {"component_id": owner.id, "direction": direction, "expression": expression,
                 "source": where, "technology": kafka["topic_technology"]},
            )
            continue
        name = f"{NAME.pattern_topic}{topic}" if details["is_pattern"] else topic
        topic_component = blueprint.add_component(
            Component(
                id=_topic_id(topic, details["is_pattern"]),
                name=name,
                type=kafka["topic_type"],
                technology=kafka["topic_technology"],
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
                metadata={"source_path": source, "line": details["line"], "confidence": CONFIDENCE.found},
            )
        )


def _topic_id(topic: str, is_pattern: bool) -> str:
    """Patterns differ only in punctuation, so their id is made from a hash of the pattern."""
    if not is_pattern:
        return f"{ID.topic_component}{slugify(topic)}"
    return f"{ID.topic_pattern_component}{hashlib.sha1(topic.encode('utf-8')).hexdigest()[:CONFIG['project_id_hash_length']]}"


def _without_comments(text: str, rules: dict) -> str:
    """Blank out comments but keep line numbers."""
    return re.sub(rules["comments"], lambda m: m.group(1) or "\n" * m.group(0).count("\n"), text, flags=re.DOTALL)


def _describe(blueprint: Blueprint, stacks: list, rules: dict) -> None:
    for source, details in sorted(stacks, key=lambda item: item[0]):
        owner = _owner(blueprint, source, rules)
        if owner is None or owner.type == "datastore":
            continue
        if owner.technology == rules["replaces_technology"]:
            owner.technology = rules["technology"]
        for key, field in (("framework", "frameworks"), ("api", "apis")):
            if key in details:
                owner.metadata[field] = list(dict.fromkeys([*owner.metadata.get(field, []), details[key]]))


def _owner(blueprint: Blueprint, source: str, rules: dict) -> Component | None:
    """The service named like the module folder, else the only application."""
    for part in reversed(source.split(rules["module_separator"])[0].split("/")):
        found = blueprint.components.get(slugify(part))
        if found is not None and found.type != rules["kafka"]["topic_type"]:
            return found
    applications = [item for item in blueprint.components.values() if item.type == "application"]
    return applications[0] if len(applications) == 1 else None


def _value(expression: str, source: str, constants: dict, aliases: dict, rules: dict) -> str | None:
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
        if key == name and (owner is None or posixpath.basename(file) == f"{owner}{rules['file_suffix']}")
    }
    return values.pop() if len(values) == 1 else None
