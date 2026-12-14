"""Facts read from files, and technology extensions that match against them.

A fact is a dependency, an image or an env variable name. Which lines are facts, and which
facts point to which technology, is written in extension.json. No product is named here.
"""

from __future__ import annotations

import posixpath
import re

from ..config import MANIFEST
from ..extensions import extensions
from ..model import Blueprint, Component, Relationship
from ..utils import slugify
from .file_types import without_comments


def read_facts(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    """Apply an extension's "facts" rules to one file."""
    for rule in rules:
        scope = re.sub(rule["exclude"], "", text, flags=re.DOTALL) if "exclude" in rule else text
        if "within" in rule:
            scope = "\n".join(match.group(0) for match in re.finditer(rule["within"], scope, flags=re.DOTALL | re.MULTILINE))
        for match in re.finditer(rule["pattern"], scope, flags=re.MULTILINE):
            if "skip" in rule and re.search(rule["skip"], match.group(0)):
                continue
            found = match.groupdict()
            value = f"{found['group']}:{found['name']}" if found.get("group") else found["name"]
            if rule["fact"] == "dependency":
                value = f"{rule['ecosystem']}:{value}"
            blueprint.facts.append({"fact": rule["fact"], "value": value, "source": source_path})


def read_signals(blueprint: Blueprint, source_path: str, text: str) -> None:
    """Look for every text signal of every extension. This works for any language."""
    text = without_comments(source_path, text)
    for extension in extensions():
        for signal in extension.detect.get("text", []):
            if signal in text:
                blueprint.facts.append({"fact": "text", "value": signal, "source": source_path})


def detect_technologies(blueprint: Blueprint) -> None:
    for extension in extensions():
        if not extension.detect:
            continue
        for fact in blueprint.facts:
            if _matches(extension.detect.get(fact["fact"], []), fact):
                _record(blueprint, extension, fact)


def _matches(wanted: list[str], fact: dict) -> bool:
    value = fact["value"]
    if fact["fact"] == "text":
        return value in wanted
    if fact["fact"] == "env":
        return value.startswith(tuple(wanted)) if wanted else False
    if fact["fact"] == "image":
        repository = _image_repository(value)
        return any(repository == item or repository.endswith("/" + item) for item in wanted)
    return any(value == item or (item.endswith("*") and value.startswith(item[:-1])) for item in wanted)


def _image_repository(reference: str) -> str:
    repository = reference.split("@", 1)[0]
    if ":" in repository.rsplit("/", 1)[-1]:
        repository = repository.rsplit(":", 1)[0]
    return repository


def _record(blueprint: Blueprint, extension, fact: dict) -> None:
    kind = MANIFEST["component_types"].get(extension.type, "service")
    if fact["fact"] == "image":
        # The service that runs this image is the technology itself.
        repository = _image_repository(fact["value"])
        matches = [
            component for component in blueprint.components.values()
            if _image_repository(str(component.metadata.get("image", ""))) == repository
        ]
        if matches:
            for component in matches:
                if component.technology in ("container", None, extension.name):
                    _describe(component, extension)
                    component.type = kind
            return

    existing = [item for item in blueprint.components.values() if extension.name in (item.technology, slugify(item.name))]
    if existing:
        target = existing[0]
        if target.technology == extension.name:
            _describe(target, extension)
    else:
        target = blueprint.add_component(
            Component(
                id=f"tech_{extension.name}",
                name=extension.title,
                type=kind,
                technology=extension.name,
                source_path=fact["source"],
                tags=["detected"],
                metadata={"sources": [fact["source"]]},
            )
        )
        _describe(target, extension)

    owner = _owner(blueprint, fact["source"])
    if owner is None or owner.id == target.id:
        return
    if any({item.source, item.target} == {owner.id, target.id} for item in blueprint.relationships):
        return
    blueprint.add_relationship(
        Relationship(
            source=owner.id,
            target=target.id,
            type="uses",
            label="uses",
            # A declared dependency or variable shows intent, not a proven connection.
            metadata={"source_path": fact["source"], "confidence": "inferred"},
        )
    )


def _describe(component: Component, extension) -> None:
    component.technology = extension.name
    component.metadata["title"] = extension.title
    component.metadata.setdefault("extension_type", extension.type)
    for key, value in extension.connection.items():
        if key in ("protocol", "port"):
            component.metadata.setdefault(f"default_{key}", value)
    if extension.type in MANIFEST["kind_titles"]:
        component.metadata["kind_title"] = MANIFEST["kind_titles"][extension.type]


def _owner(blueprint: Blueprint, source: str) -> Component | None:
    """The application or service the file belongs to."""
    services = [item for item in blueprint.components.values() if item.type in ("application", "service")]
    directory = posixpath.dirname(source)
    while directory:
        name = slugify(posixpath.basename(directory))
        for item in services:
            if item.id == name or posixpath.dirname(item.source_path or "") == directory:
                return item
        directory = posixpath.dirname(directory)
    applications = [item for item in services if item.type == "application"]
    return applications[0] if len(applications) == 1 else None
