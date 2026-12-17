from __future__ import annotations

import posixpath
import re

from stackscope.config import CONFIG
from stackscope.model import Blueprint, Component, Relationship
from stackscope.scan.yaml_tree import documents, items, line, mapping, text as value_of
from stackscope.utils import located, slugify


def scan(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    """Every service of a Compose file. The file is read as YAML, so its layout does not matter."""
    for document in documents(text):
        services = mapping(document).get(rules["keys"]["services"])
        if services is None:
            continue
        for name, (number, node) in mapping(services[1]).items():
            _service(blueprint, source_path, name, number, mapping(node), node, rules)


def _service(blueprint: Blueprint, source_path: str, name: str, number: int, settings: dict, node, rules: dict) -> None:
    keys, patterns = rules["keys"], rules["patterns"]
    technology = _technology_by_name(name, rules)
    component = blueprint.add_component(
        Component(
            id=slugify(name),
            name=name,
            type="datastore" if technology in CONFIG["datastore_technologies"] else "service",
            technology=technology,
            source_path=source_path,
            tags=["docker-compose"],
            metadata=located(source_path, number),
        )
    )

    image = value_of(settings[keys["image"]][1]) if keys["image"] in settings else ""
    if image:
        component.metadata["image"] = image
        repository = image.split("@")[0].rsplit("/", 1)[-1].split(":")[0].lower()
        known = rules["technologies_by_image"].get(repository)
        if known:
            component.technology = known
            if known in CONFIG["datastore_technologies"]:
                component.type = "datastore"
        tag = re.search(patterns["image_tag"], image)
        if tag:
            component.metadata["image_version"] = tag.group(1)

    if keys["build"] in settings:
        build = settings[keys["build"]][1]
        context = mapping(build).get(keys["build_context"])
        folder = value_of(context[1]) if context else value_of(build)
        if folder:
            component.metadata["build"] = _folder(source_path, folder)

    for number, value in _named_values(node, patterns, set()):
        connection = _address(value, patterns)
        if connection:
            component.metadata.setdefault("connections", []).append({**connection, "source": source_path, "line": number})

    if keys["ports"] in settings:
        for item in items(settings[keys["ports"]][1]):
            port = re.match(patterns["port"], value_of(item))
            if port:
                component.metadata.setdefault("ports", []).append(int(port.group(1)))

    for key in (keys["depends_on"], keys["links"]):
        if key in settings:
            _depends(blueprint, source_path, name, settings[key][1], patterns)


def _depends(blueprint: Blueprint, source_path: str, name: str, node, patterns: dict) -> None:
    """A list of names, or a mapping of name to conditions. A link may give a second name after a colon."""
    named = [(value_of(item), line(item)) for item in items(node)]
    named += [(key, number) for key, (number, _) in mapping(node).items()]
    for value, number in named:
        match = re.match(patterns["dependency"], value)
        if match:
            blueprint.add_relationship(
                Relationship(
                    source=slugify(name),
                    target=slugify(match.group(1)),
                    type="depends_on",
                    label="depends_on",
                    metadata={"source_path": source_path, "line": number, "confidence": "found"},
                )
            )


def _named_values(node, patterns: dict, seen: set):
    """(line, value) of every setting written as NAME: value or NAME=value, at any depth of a service."""
    if id(node) in seen:
        return
    seen.add(id(node))
    for key, (number, value) in mapping(node).items():
        if value_of(value) and re.fullmatch(patterns["setting_name"], key):
            yield number, value_of(value)
        else:
            yield from _named_values(value, patterns, seen)
    for item in items(node):
        setting = re.match(patterns["setting_item"], value_of(item))
        if setting:
            yield line(item), setting.group(1)
        else:
            yield from _named_values(item, patterns, seen)


def _folder(source_path: str, value: str) -> str:
    """A build folder relative to the scan root."""
    return posixpath.normpath(posixpath.join(posixpath.dirname(source_path), value.strip()))


def _address(value: str, patterns: dict) -> dict | None:
    """Where a setting points to. The value itself, and any password in it, is not kept."""
    words = value.split()
    if not words:
        return None
    url = re.match(patterns["url"], words[0])
    if url:
        scheme, host, port = url.groups()
    else:
        plain = re.match(patterns["host_port"], words[0])
        if not plain:
            return None
        scheme, host, port = None, plain.group(1), plain.group(2)
    return {"host": host, "protocol": CONFIG["protocols"].get(scheme or ""), "port": int(port) if port else None}


def _technology_by_name(service_name: str, rules: dict) -> str:
    """Only the whole name, with a usual ending, says what a service is. mongo-express is not MongoDB."""
    lowered = service_name.lower()
    for ending in rules["name_endings"]:
        lowered = lowered.removesuffix(ending)
    return rules["technologies_by_name"].get(lowered, rules["default_technology"])
