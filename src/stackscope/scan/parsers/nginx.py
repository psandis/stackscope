from __future__ import annotations

import re

from ...model import Blueprint, Component, Relationship
from ...utils import line_of, located, slugify


def scan_nginx(blueprint: Blueprint, source_path: str, text: str) -> None:
    gateway_id = "nginx_gateway"
    listens = list(re.finditer(r"^\s*listen\s+(?:[\d.]+:)?(\d+)", text, flags=re.MULTILINE))
    first_line = line_of(text, listens[0].start(1)) if listens else 1
    upstream_ports = {
        slugify(name): int(port)
        for name, port in re.findall(r"upstream\s+([A-Za-z0-9_-]+)\s*\{[^}]*?server\s+[A-Za-z0-9_.-]+:(\d+)", text)
    }

    blueprint.add_component(
        Component(
            id=gateway_id,
            name="nginx",
            type="gateway",
            technology="nginx",
            source_path=source_path,
            tags=["nginx"],
            metadata={**located(source_path, first_line), "ports": [int(match.group(1)) for match in listens]},
        )
    )

    for match in re.finditer(r"upstream\s+([A-Za-z0-9_-]+)", text):
        upstream = match.group(1)
        upstream_id = slugify(upstream)
        number = line_of(text, match.start())
        port = upstream_ports.get(upstream_id)
        link = {"source_path": source_path, "line": number, "confidence": "found", "protocol": "HTTP"}
        if port:
            link["port"] = port
        blueprint.add_component(
            Component(
                id=upstream_id,
                name=upstream,
                type="service",
                technology="upstream",
                source_path=source_path,
                tags=["nginx"],
                metadata=located(source_path, number),
            )
        )
        blueprint.add_relationship(
            Relationship(
                source=gateway_id,
                target=upstream_id,
                type="routes_to",
                label="routes_to",
                metadata=link,
            )
        )

    for match in re.finditer(r"proxy_pass\s+http://([A-Za-z0-9_.:-]+)", text):
        host, _, explicit = match.group(1).partition(":")
        target_id = slugify(host)
        port = int(explicit) if explicit.isdigit() else upstream_ports.get(target_id)
        link = {"source_path": source_path, "line": line_of(text, match.start()), "confidence": "found", "protocol": "HTTP"}
        if port:
            link["port"] = port
        blueprint.add_relationship(
            Relationship(
                source=gateway_id,
                target=target_id,
                type="proxies_to",
                label="proxies_to",
                metadata=link,
            )
        )
