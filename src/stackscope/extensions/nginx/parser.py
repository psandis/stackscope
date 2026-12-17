from __future__ import annotations

import posixpath
import re

from stackscope.model import Blueprint, Component, Relationship
from stackscope.scan.file_types import kind_of
from stackscope.utils import line_of, located, slugify


def scan(blueprint: Blueprint, source_path: str, text: str, rules: dict) -> None:
    patterns = rules["patterns"]
    # A configuration may be called anything, so it is recognised by what it says.
    if posixpath.basename(source_path) not in rules["always"] and not _is_nginx(source_path, text, rules):
        return
    # A second configuration in another folder is another gateway.
    gateway_id, folder = rules["id"], posixpath.dirname(source_path)
    first = blueprint.components.get(gateway_id)
    if first is not None and posixpath.dirname(first.source_path or "") != folder:
        gateway_id = f"{gateway_id}_{slugify(folder or 'root')}"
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
            metadata={**located(source_path, first_line), "ports": [int(match.group(1)) for match in listens],
                      "aliases": _server_names(text, patterns)},
        )
    )

    # A group of several servers is a name inside this file, not a thing of its own: the gateway reaches each one.
    groups = set()
    for block in re.finditer(patterns["upstream_block"], text):
        members = list(re.finditer(patterns["upstream_member"], block.group(2), flags=re.MULTILINE))
        if len({member.group(1) for member in members}) < 2:
            continue
        groups.add(slugify(block.group(1)))
        for member in members:
            number = line_of(text, block.start(2) + member.start(1))
            port = int(member.group(2)) if member.group(2) else None
            blueprint.add_relationship(Relationship(source=gateway_id, target=slugify(member.group(1)), type="routes_to",
                                                    label="routes_to", metadata=_link(source_path, number, port, rules)))

    for match in re.finditer(patterns["upstream"], text):
        upstream = match.group(1)
        if slugify(upstream) in groups:
            continue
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

    variables = dict(re.findall(patterns["variable"], text))
    for match in re.finditer(patterns["proxy_pass"], text):
        host, _, explicit = match.group(1).partition(":")
        if host.startswith("$"):
            host = variables.get(host[1:], "")
            if not host:
                continue  # given while the gateway runs
        target_id = slugify(host)
        if target_id in groups:
            continue
        port = int(explicit) if explicit.isdigit() else upstream_ports.get(target_id)
        link = _link(source_path, line_of(text, match.start()), port, rules)
        blueprint.add_relationship(
            Relationship(source=gateway_id, target=target_id, type="proxies_to", label="proxies_to", metadata=link)
        )


def _is_nginx(source_path: str, text: str, rules: dict) -> bool:
    """A server or upstream block that listens or passes requests on. Code and documents only talk about one."""
    if kind_of(source_path) in rules["not_kinds"] or len(text) > rules["max_bytes"]:
        return False
    return bool(re.search(rules["patterns"]["is_nginx"], text))


def _server_names(text: str, patterns: dict) -> list[str]:
    """Full names the gateway answers to. A plain word is left out: it is usually another service's name."""
    found = re.findall(patterns["server_name"], text)
    return sorted({name for line in found for name in line.split() if "." in name and name[0].isalnum()})


def _link(source_path: str, line: int, port: int | None, rules: dict) -> dict:
    link = {"source_path": source_path, "line": line, "confidence": "found", "protocol": rules["protocol"]}
    if port:
        link["port"] = port
    return link
