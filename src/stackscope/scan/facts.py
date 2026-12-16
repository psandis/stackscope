"""Facts read from files, and technology extensions that match against them.

A fact is a dependency, an image or an env variable name. Which lines are facts, and which
facts point to which technology, is written in extension.json. No product is named here.
"""

from __future__ import annotations

import posixpath
import re
from pathlib import Path

from ..config import CONFIG, MANIFEST
from ..extensions import extensions
from ..model import Blueprint, Component, Relationship
from ..utils import slugify
from .file_types import without_comments
from ..model.vocabulary import COMPONENT, CONFIDENCE, ID, LINK, TAG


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
            if _signalled(signal, text):
                blueprint.facts.append({"fact": "text", "value": signal, "source": source_path})


def _signalled(signal: str, text: str) -> bool:
    """A scheme such as sqlite:// counts wherever it is; a host only as part of an address or as a whole string,
    not as a word of a sentence."""
    if "://" in signal:
        return signal in text
    return re.search(rf"(?:://|[\"'`]){re.escape(signal)}(?=[\"'`/:?]|$)", text, flags=re.MULTILINE) is not None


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


def image_owners(blueprint: Blueprint, fact: dict) -> list[Component]:
    """The components that run the image an image fact names. Each of them is that technology itself."""
    repository = _image_repository(fact["value"])
    return [
        component for component in blueprint.components.values()
        if _image_repository(str(component.metadata.get("image", ""))) == repository
    ]


def existing_technology(blueprint: Blueprint, extension) -> Component | None:
    """The component that already is this technology, by its technology or by its name."""
    return next((item for item in blueprint.components.values() if extension.name in (item.technology, slugify(item.name))), None)


def _record(blueprint: Blueprint, extension, fact: dict) -> None:
    kind = MANIFEST["component_types"].get(extension.type, COMPONENT.service)
    if fact["fact"] == "image":
        matches = image_owners(blueprint, fact)
        if matches:
            for component in matches:
                if component.technology in (ID.container_technology, None, extension.name):
                    _describe(component, extension)
                    component.type = kind
            return

    target = existing_technology(blueprint, extension)
    if target is not None:
        if target.technology == extension.name:
            _describe(target, extension)
    else:
        target = blueprint.add_component(
            Component(
                id=f"{ID.technology_component}{extension.name}",
                name=extension.title,
                type=kind,
                technology=extension.name,
                source_path=fact["source"],
                tags=[TAG.detected],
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
            type=LINK.uses,
            label=LINK.uses,
            # A declared dependency or variable shows intent, not a proven connection.
            metadata={"source_path": fact["source"], "confidence": CONFIDENCE.inferred},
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


def other_package_between(root: Path, source: str, application: Component) -> bool:
    """Whether the file lies in the folder of a package that is not the application's own."""
    own = posixpath.dirname(application.source_path or "")
    directory = posixpath.dirname(source)
    while directory and directory != own:
        folder = root / directory
        if folder.is_dir() and any(_is_package_file(path.name) for path in folder.iterdir() if path.is_file()):
            return True
        directory = posixpath.dirname(directory)
    return False


def _is_package_file(name: str) -> bool:
    """A file that marks a project, or one an extension reads dependencies from, by that extension's file rules."""
    if name in CONFIG["project_markers"]["manifest"]:
        return True
    lowered = name.lower()
    for extension in extensions():
        rule = extension.files
        if not any(item["fact"] == "dependency" for item in extension.facts) or not rule:
            continue
        if (("names" not in rule or lowered in [item.lower() for item in rule["names"]])
                and ("suffixes" not in rule or lowered.endswith(tuple(rule["suffixes"])))
                and ("name_contains" not in rule or any(part in lowered for part in rule["name_contains"]))):
            return True
    return False


def _owner(blueprint: Blueprint, source: str) -> Component | None:
    """The application or service the file belongs to."""
    services = [item for item in blueprint.components.values() if item.type in (COMPONENT.application, COMPONENT.service)]
    directory = posixpath.dirname(source)
    while directory:
        name = slugify(posixpath.basename(directory))
        for item in services:
            if item.id == name or posixpath.dirname(item.source_path or "") == directory:
                return item
        directory = posixpath.dirname(directory)
    applications = [item for item in services if item.type == COMPONENT.application]
    if len(applications) != 1 or other_package_between(Path(blueprint.root_path), source, applications[0]):
        return None
    return applications[0]
