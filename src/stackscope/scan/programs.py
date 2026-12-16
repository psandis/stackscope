"""The programs of a project and its message brokers: what runs, what writes and reads topics."""

from __future__ import annotations

import posixpath
import re
from pathlib import Path

from ..model import Blueprint
from ..model.vocabulary import FILE, KEY, LINK, NODE
from .file_types import kind_of, without_comments
from .graph import RULES, Graph
from .messaging import RULES as MESSAGING, brokers as message_brokers

_RUNS = [re.compile(pattern) for pattern in RULES["run_patterns"]]


def definition(root: Path, part) -> str:
    """The lines that define a part in a YAML file: its own line and everything indented under it."""
    where = (part.metadata.get("sources") or [""])[0]
    name, _, number = where.rpartition(":")
    if not name.endswith(tuple(RULES["definition_suffixes"])) or not number.isdigit():
        return ""
    try:
        text = without_comments(name, (root / name).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return ""
    lines = text.splitlines()[int(number) - 1:]
    indent = len(lines[0]) - len(lines[0].lstrip()) if lines else 0
    block = lines[:1]
    for line in lines[1:]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        block.append(line)
    return "\n".join(block)


def brokers(blueprint: Blueprint, parts: dict, root: Path, uses: list) -> dict[str, str]:
    """Part id -> broker technology.

    A helper that runs the broker's image is not a broker: it creates topics in one, or nothing
    connects to it.
    """
    targets = {item.target for item in blueprint.relationships if item.type in RULES["link_types"]}
    found: dict[str, str] = {}
    for broker in message_brokers():
        creating = {use.file for use in uses if use.role == MESSAGING["declaring_role"] and use.broker == broker}
        servers = [key for key, item in parts.items() if item.technology == broker
                   and not (creating and any(re.search(pattern, definition(root, item))
                                             for pattern in message_brokers()[broker]["declares"]))]
        found.update({key: broker for key in [key for key in servers if key in targets] or servers})
    return found


def programs(graph: Graph, blueprint: Blueprint, parts: dict, home: dict, group, uses: list,
             files: list[str]) -> dict[str, str]:
    """Code files that are a program of their own -> node id.

    A file is one when it writes or reads a topic, or when a container is told to run it. A file
    inside a service's folder is that service, not a second thing.
    """
    owned = [folder for folder in home.values() if folder]
    run: dict[str, list[str]] = {}
    for key, part in parts.items():
        block = definition(Path(blueprint.root_path), part)
        for pattern in _RUNS:
            for match in pattern.finditer(block):
                wanted = match.group(RULES["run_group"]).replace(".", "/") if match.groupdict().get(RULES["run_group"]) else ""
                hits = [name for name in files if kind_of(name) == FILE.code
                        and f"/{posixpath.splitext(name)[0]}".endswith(f"/{wanted}")]
                if len(hits) == 1:
                    run.setdefault(hits[0], []).append(key)

    program_of: dict[str, str] = {}
    wanted = sorted({use.file for use in uses if use.role in (MESSAGING["write_role"], MESSAGING["read_role"])} | set(run))
    for name in wanted:
        if name not in files or kind_of(name) != FILE.code or any(name.startswith(f"{folder}/") for folder in owned):
            continue
        node = graph.node(f"{KEY.file}:{name}", NODE.program, posixpath.splitext(posixpath.basename(name))[0], path=group(name))
        node.files.append(name)
        program_of[name] = node.id
        for key in run.get(name, []):
            graph.bind(node, f"{KEY.part}:{key}")
            node.containers.append(parts[key].name)
    return program_of


def topics(graph: Graph, root: Path, parts: dict, servers: dict, uses: list, placement) -> None:
    """The topics each broker has, and who writes, reads and creates them."""
    for broker, rules in message_brokers().items():
        own = [key for key, technology in servers.items() if technology == broker]
        found = [use for use in uses if use.broker == broker]
        if not own and not found:
            continue
        nodes = [placement.part(key) for key in own]
        # With one server the topics are its own; otherwise it is not known which server has which.
        hub = nodes[0] if len(nodes) == 1 else graph.node(f"{KEY.broker}:{broker}", NODE.broker, rules["title"], technology=broker)
        hub.kind = NODE.broker
        for use in found:
            if not use.topic:
                graph.unnamed.setdefault(rules["title"], []).append(f"{use.file}:{use.line}")
                continue
            topic = graph.node(f"{KEY.topic}:{broker}/{use.topic}", NODE.topic, use.topic, path=hub.id)
            where = f"{use.file}:{use.line}"
            if use.role == MESSAGING["write_role"]:
                graph.link(placement.of(use.file), topic, LINK.writes, where)
            elif use.role == MESSAGING["read_role"]:
                graph.link(topic, placement.of(use.file), LINK.reads, where)
            else:
                for key, part in parts.items():
                    name, _, number = (part.metadata.get("sources") or [""])[0].rpartition(":")
                    if name == use.file and int(number) <= use.line < int(number) + definition(root, part).count("\n") + 1:
                        graph.link(placement.part(key), topic, LINK.creates, where)
