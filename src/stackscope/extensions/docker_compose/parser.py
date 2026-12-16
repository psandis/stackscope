from __future__ import annotations

import posixpath
import re

from stackscope.config import CONFIG
from stackscope.model import Blueprint, Component, Relationship
from stackscope.utils import located, slugify


def scan(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    keys, patterns = rules["keys"], rules["patterns"]
    in_services = False
    current_service: str | None = None
    in_depends_on = False
    in_ports = False
    in_build = False
    component: Component | None = None

    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.rstrip()
        stripped = line.strip()

        if stripped == keys["services"]:
            in_services = True
            current_service = None
            in_depends_on = False
            continue

        if in_services and line and not line[0].isspace() and not line.startswith("#"):
            in_services = False

        if not in_services:
            continue

        service_match = re.match(patterns["service"], line)
        if service_match:
            current_service = service_match.group(1)
            in_depends_on = False
            in_ports = False
            in_build = False
            technology = _technology_by_name(current_service, rules)
            service_type = "datastore" if technology in CONFIG["datastore_technologies"] else "service"
            component = blueprint.add_component(
                Component(
                    id=slugify(current_service),
                    name=current_service,
                    type=service_type,
                    technology=technology,
                    source_path=source_path,
                    tags=["docker-compose"],
                    metadata=located(source_path, number),
                )
            )
            continue

        if current_service is None:
            continue

        image_match = re.match(patterns["image"], stripped)
        if image_match and component is not None:
            image = image_match.group(1)
            component.metadata["image"] = image
            repository = image.split("@")[0].rsplit("/", 1)[-1].split(":")[0].lower()
            technology = rules["technologies_by_image"].get(repository)
            if technology:
                component.technology = technology
                if technology in CONFIG["datastore_technologies"]:
                    component.type = "datastore"
            tag_match = re.search(patterns["image_tag"], image)
            if tag_match:
                component.metadata["image_version"] = tag_match.group(1)

        build_match = re.match(patterns["build"], stripped)
        if build_match and component is not None:
            in_build = not build_match.group(1)
            if build_match.group(1):
                component.metadata["build"] = _folder(source_path, build_match.group(1))
            continue
        if in_build and component is not None and stripped.startswith(keys["build_context"]):
            component.metadata["build"] = _folder(source_path, stripped.split(":", 1)[1])
            in_build = False

        connection = _address(stripped, patterns)
        if connection and component is not None:
            component.metadata.setdefault("connections", []).append({**connection, "source": source_path, "line": number})

        if stripped == keys["ports"]:
            in_ports, in_depends_on = True, False
            continue

        if in_ports:
            port_match = re.match(patterns["port"], stripped)
            if port_match and component is not None:
                component.metadata.setdefault("ports", []).append(int(port_match.group(1)))
                continue
            in_ports = False

        indent = len(line) - len(line.lstrip())
        if stripped.startswith(keys["depends_on"]) or stripped == keys["links"]:
            in_depends_on = True
            depends_indent, child_indent = indent, None
            continue

        if in_depends_on:
            if not stripped or stripped.startswith("#"):
                continue
            if indent > depends_indent or stripped.startswith("- "):
                child_indent = indent if child_indent is None else child_indent
                if indent > child_indent:
                    continue  # settings of one dependency, such as condition
            else:
                in_depends_on = False
                continue
            dep_match = re.match(patterns["dependency"], stripped)
            if dep_match:
                dependency = slugify(dep_match.group(1) or dep_match.group(2))
                blueprint.add_relationship(
                    Relationship(
                        source=slugify(current_service),
                        target=dependency,
                        type="depends_on",
                        label="depends_on",
                        metadata={"source_path": source_path, "line": number, "confidence": "found"},
                    )
                )
                continue
            in_depends_on = False


def _folder(source_path: str, value: str) -> str:
    """A build folder relative to the scan root."""
    return posixpath.normpath(posixpath.join(posixpath.dirname(source_path), value.strip().strip("\"'")))


def _address(line: str, patterns: dict) -> dict | None:
    """Where an environment entry points to. The value itself, and any password in it, is not kept."""
    match = re.match(patterns["environment"], line)
    if not match:
        return None
    value = match.group(1)
    url = re.match(patterns["url"], value)
    if url:
        scheme, host, port = url.groups()
    else:
        plain = re.match(patterns["host_port"], value)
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
