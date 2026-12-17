"""The project model in the blueprint: the scan writes it there, and every view reads it from there.

The scan builds a Graph (scan/graph.py) as its working structure, in the same way as it keeps raw
findings in Blueprint.facts. store_model writes what the Graph decided into the blueprint, as
components, relationships and evidence, in the shape docs/blueprint-model.md describes. graph_from
reads it back. Nothing outside the scan builds a Graph by scanning.
"""

from __future__ import annotations

import re

from ..model import Blueprint, Component, Relationship
from ..model.vocabulary import CONFIDENCE, EVIDENCE, ID, KEY, LINK, META, NODE
from ..utils import slugify
from .build import build_graph
from .graph import RULES, Graph, Node
from .links import link_relations


_STORED = {getattr(LINK, name) for name in RULES["stored_links"]["names"]}
_WHERE = re.compile(r"^(?P<path>.*?):(?P<line>\d+)")


def store_model(blueprint: Blueprint) -> None:
    """Scan the project into a Graph and write it into the blueprint."""
    graph = build_graph(blueprint)
    ident = _identities(graph)
    for node in graph.nodes.values():
        _write_node(blueprint, node, ident)
    for (source, target, kind), evidence in graph.links.items():
        if kind in _STORED:
            _write_link(blueprint, ident[source], ident[target], kind, evidence)
    for source, target, evidence, user in graph.uses:
        blueprint.add_evidence(EVIDENCE.use, source, {"node": ident.get(user, ""), "technology": ident[target], "evidence": evidence})
    seen = set()
    for source, target, evidence, folder in graph.references:
        blueprint.add_evidence(EVIDENCE.reference, source, {"target": target, "evidence": evidence, "folder": folder})
        # Who owns an end of a reference, for ends that are not in a node's file list.
        for path, is_folder in ((source, False), (target, folder)):
            owner = graph.owner(path, is_folder)
            if owner and (path, is_folder) not in seen:
                seen.add((path, is_folder))
                blueprint.add_evidence(EVIDENCE.owner, path, {"folder": is_folder, "node": ident[owner]})
    blueprint.add_evidence(EVIDENCE.notes, "", {
        "files": graph.files, "settings": graph.settings, "unnamed": graph.unnamed, "only_named": graph.only_named,
    })


def graph_from(blueprint: Blueprint) -> Graph:
    """The model as the scan stored it. A blueprint without a stored model gives an empty graph."""
    graph = Graph()
    for identity, component in blueprint.components.items():
        meta = component.metadata
        if META.node in meta:
            graph.nodes[identity] = Node(
                identity, meta[META.node], meta[META.name], path=meta[META.path], files=list(meta[META.files]),
                containers=list(meta[META.containers]), technology=component.technology or "",
                parent=meta[META.parent], external=meta[META.external],
            )
    for item in blueprint.relationships:
        if item.type in _STORED and item.source in graph.nodes and item.target in graph.nodes:
            graph.links[(item.source, item.target, item.type)] = list(item.metadata.get(META.sources) or [_where(item)])
    owners: dict[tuple[str, bool], str] = {}
    for item in blueprint.evidence:
        kind, details = item["kind"], item["details"]
        if kind == EVIDENCE.reference:
            graph.references.append((item["source_path"], details["target"], details["evidence"], details["folder"]))
        elif kind == EVIDENCE.use:
            graph.uses.append((item["source_path"], details["technology"], details["evidence"], details["node"]))
            graph.link(graph.nodes.get(details["node"]), graph.nodes.get(details["technology"]), LINK.uses, details["evidence"])
        elif kind == EVIDENCE.owner:
            owners[(item["source_path"], details["folder"])] = details["node"]
        elif kind == EVIDENCE.notes:
            graph.files, graph.settings = details["files"], list(details["settings"])
            graph.unnamed, graph.only_named = dict(details["unnamed"]), list(details["only_named"])
    link_relations(
        graph, [item for item in blueprint.relationships if item.source in graph.nodes and item.target in graph.nodes],
        graph.nodes.__getitem__,
    )
    by_file = {name: identity for identity, node in graph.nodes.items() for name in node.files}
    graph.owner = lambda path, folder=False: by_file.get(path) or owners.get((path, folder), "")
    return graph


def _identities(graph: Graph) -> dict[str, str]:
    """The component id of every node. Two nodes never share one."""
    ident: dict[str, str] = {}
    taken: set[str] = set()
    for node in graph.nodes.values():
        identity = _component_id(node)
        if identity in taken:
            identity = node.id
        taken.add(identity)
        ident[node.id] = identity
    return ident


def _component_id(node: Node) -> str:
    """The id of the component that already stands for this thing, or the node's own id."""
    for key in sorted(node.keys):
        if key.startswith(f"{KEY.part}:"):
            return key.removeprefix(f"{KEY.part}:")
        if key.startswith(f"{KEY.technology}:"):
            return f"{ID.technology_component}{key.removeprefix(f'{KEY.technology}:')}"
    if node.kind == NODE.topic and node.id.startswith(f"{KEY.topic}:"):
        return f"{ID.topic_component}{slugify(node.name)}"
    return node.id


def _write_node(blueprint: Blueprint, node: Node, ident: dict[str, str]) -> None:
    facts = {
        META.node: node.kind, META.name: node.name, META.path: node.path, META.files: list(node.files),
        META.containers: list(node.containers), META.parent: ident.get(node.parent, ""), META.external: node.external,
    }
    component = blueprint.components.get(ident[node.id])
    if component is None:
        # The readers did not find this thing: the model added it, and summary views do not show it.
        blueprint.add_component(Component(
            id=ident[node.id], name=node.name, type=node.kind, technology=node.technology or None,
            metadata={**facts, META.created: True},
        ))
    else:
        component.metadata.update(facts)


def _write_link(blueprint: Blueprint, source: str, target: str, kind: str, evidence: list[str]) -> None:
    """A relationship with its proof. One that the readers already made keeps its own details."""
    existing = next((item for item in blueprint.relationships if (item.source, item.target, item.type) == (source, target, kind)), None)
    if existing is not None:
        known = existing.metadata.get(META.sources) or [_where(existing)]
        existing.metadata[META.sources] = list(dict.fromkeys([*known, *evidence]))
        return
    where = _WHERE.match(evidence[0])
    metadata = {META.sources: list(evidence), "confidence": CONFIDENCE.found, META.created: True,
                META.source_path: where.group("path") if where else evidence[0]}
    if where:
        metadata[META.line] = int(where.group("line"))
    blueprint.add_relationship(Relationship(source, target, kind, kind, metadata))


def _where(relationship: Relationship) -> str:
    """The file and line a relationship was read from, as the text of one proof."""
    meta = relationship.metadata
    return ":".join(str(meta[key]) for key in (META.source_path, META.line) if meta.get(key))
