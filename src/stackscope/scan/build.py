"""Builds the graph of a scanned project, one step after the other."""

from __future__ import annotations

import posixpath
from pathlib import Path

from ..extensions import extensions
from ..model import Blueprint
from ..model.vocabulary import COMPONENT, FILE, KEY, LINK, NODE
from .facts import _matches, existing_technology, image_owners
from .file_types import is_left_out, kind_of, suffix_of
from .graph import RULES, Graph
from .grouping import grouping, homes, open_folders, plain, same_name
from .inventory import RULES as INVENTORY, take_inventory
from .links import belonging, link_relations
from .messaging import Use, brokers as message_brokers, find_messaging, parsed_messaging
from .placement import Placement
from .programs import brokers, programs, topic_key, topic_scope, topics
from .projects import project_lookup
from .relations import RULES as RELATIONS


def build_graph(blueprint: Blueprint) -> Graph:
    root = Path(blueprint.root_path)
    inventory = take_inventory(root)
    every = [entry["path"] for entry in inventory["files"]]
    files = [name for name in every if kind_of(name) in (FILE.code, FILE.config) and not is_left_out(name)]
    graph = Graph(files=len(every))
    parts = _parts(blueprint, graph)
    home = homes(parts, every)
    group, settings = grouping(blueprint, files, home)
    graph.settings = sorted({plain(key) or "." for key, above in settings.items() if not above})
    members: dict[str, list[str]] = {}
    for name in files:
        members.setdefault(group(name), []).append(name)
    members.pop("", None)
    opened = open_folders(members, home, group)

    readable = [entry["path"] for entry in inventory["files"] if entry["read"] == INVENTORY["read_labels"]["text"]]
    uses = _messaging(blueprint, root, readable)
    servers = brokers(blueprint, parts, root, uses)
    placement = Placement(graph, parts, home, group, servers)
    placement.program_of.update(programs(graph, blueprint, parts, home, group, uses, files))
    _loose_files(graph, placement, opened)
    _folder_nodes(graph, blueprint, members, placement)
    known = set(files)
    _imports(graph, inventory, known, root, placement, _build_paths(blueprint))
    _technologies(graph, blueprint, parts, known, placement)
    scope = topic_scope(root)
    topics(graph, root, parts, servers, uses, placement, scope)
    _same_topics(graph, blueprint, scope)
    link_relations(graph, [item for item in blueprint.relationships if item.source in parts and item.target in parts],
                   placement.part)
    _declared_services(blueprint, parts, placement)
    belonging(graph, parts, home, group)
    graph.owner = placement.owner
    return graph


def _messaging(blueprint: Blueprint, root: Path, every: list[str]) -> list[Use]:
    """Who writes and reads which topic: what the broker rules find in the files, and what the parsers found."""
    found = find_messaging(root, every)
    named = {(use.file, use.line) for use in found if use.topic}
    known = set(every)
    found += [use for use in parsed_messaging(blueprint)
              if use.file in known and not is_left_out(use.file) and (use.topic or (use.file, use.line) not in named)]
    return sorted(set(found), key=lambda use: (use.broker, use.topic, use.role, use.file, use.line))


def _same_topics(graph: Graph, blueprint: Blueprint, scope) -> None:
    """A topic that a parser added as a component is that component, not a second one beside it."""
    broker_of = {rules["topic_technology"]: name for name, rules in message_brokers().items() if "topic_technology" in rules}
    for key, item in blueprint.components.items():
        node = graph.index.get(topic_key(scope(item.source_path or ""), broker_of.get(item.technology, ""), item.name))
        if item.type == COMPONENT.topic and node:
            graph.bind(graph.nodes[node], f"{KEY.part}:{key}")


def _parts(blueprint: Blueprint, graph: Graph) -> dict:
    """The components that are things of the project; those only named in an example settings file are listed apart."""
    parts = {key: item for key, item in blueprint.components.items()
             if item.type in RELATIONS["part_types"] and not is_left_out(item.source_path or "")}
    only_named = [key for key, item in parts.items() if item.tags and set(item.tags) <= set(RULES["only_named_tags"])]
    graph.only_named = sorted(parts.pop(key).name for key in only_named)
    return parts


def _declared_services(blueprint: Blueprint, parts: dict, placement: Placement) -> None:
    """A service that a deployment file declares is a thing of the project also when nothing names it."""
    for key, part in parts.items():
        if part.type in RULES["declared_types"] and set(part.tags) & set(RULES["declaring_tags"]):
            placement.part(key)


def _loose_files(graph: Graph, placement: Placement, opened: list[str]) -> None:
    """Files shown one by one in the overview become programs of their own; files of one name go together."""
    for names in same_name([name for name in opened if name not in placement.program_of]):
        stem = posixpath.splitext(posixpath.basename(names[0]))[0]
        pair = {suffix_of(name) for name in names}
        together = any(pair <= set(suffixes) for suffixes in RULES["one_thing_suffixes"])
        for unit in [names] if together else [[name] for name in names]:
            title = stem if len(names) == 1 or together else posixpath.basename(unit[0])
            node = graph.node(f"{KEY.file}:{unit[0]}", NODE.program, title, path=posixpath.dirname(unit[0]) or ".")
            node.files += unit
            placement.program_of.update({name: node.id for name in unit})


def _folder_nodes(graph: Graph, blueprint: Blueprint, members: dict, placement: Placement) -> None:
    """Folders hold the files that are not a program of their own."""
    for key, names in members.items():
        rest = [name for name in names if name not in placement.program_of]
        owner = graph.nodes.get(graph.index.get(f"{KEY.folder}:{key}", ""))
        if rest:
            title = posixpath.basename(key) if key != "." else blueprint.name
            owner = owner or graph.node(f"{KEY.folder}:{key}", NODE.folder, title, path=key)
            owner.files += rest


def _build_paths(blueprint: Blueprint) -> set[tuple[str, str]]:
    """(deployment file, folder) where the file only says what an image is built from."""
    found = set()
    for part in blueprint.components.values():
        folder = part.metadata.get("build")
        if folder:
            found |= {(source.rpartition(":")[0], folder) for source in part.metadata.get("sources", [])}
    return found


def _imports(graph: Graph, inventory: dict, known: set, root: Path, placement: Placement, builds: set = frozenset()) -> None:
    """A file that names another file uses it, unless the two belong to different projects."""
    project_of = project_lookup(root)
    for source, target, line, token in inventory["references"]:
        # What one repository names in another is not a link: projects stay apart.
        if source in known and project_of(source, False) == project_of(target, target not in known):
            graph.references.append((source, target, f"{source}:{line} {token}", target not in known))
            # Saying where an image is built from is not one service using another.
            if (source, target) not in builds:
                graph.link(placement.of(source), placement.of(target, folder=target not in known), LINK.imports,
                           f"{source}:{line} {token}")


def _technologies(graph: Graph, blueprint: Blueprint, parts: dict, known: set, placement: Placement) -> None:
    """A file that shows a technology in use is linked to the technology."""
    for extension in extensions():
        for fact in blueprint.facts:
            if fact["source"] not in known or not _matches(extension.detect.get(fact["fact"], []), fact):
                continue
            # The component that runs the image, or already is the technology, is the technology itself.
            if fact["fact"] == "image" and image_owners(blueprint, fact):
                continue
            existing = existing_technology(blueprint, extension)
            if existing is None or existing.id not in parts:
                continue
            tech = placement.part(existing.id)
            user, evidence = placement.at(fact["source"]), f"{fact['source']} {fact['value']}"
            if user is not None and user.id == tech.id:
                continue
            graph.link(user, tech, LINK.uses, evidence)
            graph.uses.append((fact["source"], tech.id, evidence, user.id if user else ""))
