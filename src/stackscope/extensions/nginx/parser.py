from __future__ import annotations

import re

from stackscope.model import Blueprint, Component, Relationship
from stackscope.utils import line_of, located, slugify


def scan(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    patterns = rules["patterns"]
    gateway_id = rules["id"]
    listens = list(re.finditer(patterns["listen"], text, flags=re.MULTILINE))
    first_line = line_of(text, listens[0].start(1)) if listens else 1
    upstream_ports = {slugify(name): int(port) for name, port in re.findall(patterns["upstream_port"], text)}

    blueprint.add_component(
        Component(
            id=gateway_id,
            name=rules["name"],
            type="gateway",
            technology=rules["technology"],
            source_path=source_path,
            tags=["nginx"],
            metadata={**located(source_path, first_line), "ports": [int(match.group(1)) for match in listens]},
        )
    )

    for match in re.finditer(patterns["upstream"], text):
        upstream = match.group(1)
        upstream_id = slugify(upstream)
        number = line_of(text, match.start())
        blueprint.add_component(
            Component(
                id=upstream_id,
                name=upstream,
                type="service",
                technology=rules["upstream_technology"],
                source_path=source_path,
                tags=["nginx"],
                metadata=located(source_path, number),
            )
        )
        link = _link(source_path, number, upstream_ports.get(upstream_id), rules)
        blueprint.add_relationship(
            Relationship(source=gateway_id, target=upstream_id, type="routes_to", label="routes_to", metadata=link)
        )

    for match in re.finditer(patterns["proxy_pass"], text):
        host, _, explicit = match.group(1).partition(":")
        target_id = slugify(host)
        port = int(explicit) if explicit.isdigit() else upstream_ports.get(target_id)
        link = _link(source_path, line_of(text, match.start()), port, rules)
        blueprint.add_relationship(
            Relationship(source=gateway_id, target=target_id, type="proxies_to", label="proxies_to", metadata=link)
        )


def _link(source_path: str, line: int, port: int | None, rules: dict) -> dict:
    link = {"source_path": source_path, "line": line, "confidence": "found", "protocol": rules["protocol"]}
    if port:
        link["port"] = port
    return link
