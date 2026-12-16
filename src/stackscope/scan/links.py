"""The links between parts that the scan found in files, and what each node is part of."""

from __future__ import annotations

from ..model.vocabulary import KEY, LINK, META, NODE
from .graph import RULES, Graph
from .relations import is_startup_order


def link_relations(graph: Graph, relationships: list, node_for) -> None:
    """The links between parts that the scan found in files, and which of them only say a start order.

    Both ends of every relationship given are in the model. node_for gives the node of a component id.
    """
    messaging = {node for source, target, kind in graph.links if kind in (LINK.writes, LINK.reads, LINK.creates)
                 for node in (source, target)}
    for item in relationships:
        if item.type not in RULES["link_types"] or not item.metadata.get(META.source_path):
            continue
        source, target = node_for(item.source), node_for(item.target)
        # A program that writes or reads a topic is already shown to use its broker.
        if target.kind == NODE.broker and source.id in messaging:
            continue
        where = f"{item.metadata[META.source_path]}:{item.metadata.get(META.line, '')}".rstrip(":")
        graph.link(source, target, LINK.starts_after if is_startup_order(item) else LINK.uses, where)
    # A startup order says nothing more when the two are already related.
    related = {frozenset(key[:2]) for key in graph.links if key[2] != LINK.starts_after}
    for key in [key for key in graph.links if key[2] == LINK.starts_after and frozenset(key[:2]) in related]:
        del graph.links[key]


def belonging(graph: Graph, parts: dict, home: dict, group) -> None:
    """What is the project's own, and what each thing is part of."""
    outside, whole_kind = RULES["outside_the_project"], RULES["whole_project_kind"]
    own_folders = {}
    for node in graph.nodes.values():
        here = node.files or any(home.get(key.removeprefix(f"{KEY.part}:")) for key in node.keys if key.startswith(f"{KEY.part}:"))
        node.external = node.kind in outside["always"] or (node.kind in outside["without_code"] and not here)
        for key in node.keys:
            folder = home.get(key.removeprefix(f"{KEY.part}:")) if key.startswith(f"{KEY.part}:") else None
            if folder and not node.external:
                own_folders[group(folder, folder=True)] = node.id
    whole = next((node.id for node in graph.nodes.values() if node.kind == whole_kind), "")
    for node in graph.nodes.values():
        if node.kind in RULES["never_belong_to_a_folder"] or node.external or node.id == whole:
            node.parent = node.parent or (node.path if node.kind == NODE.topic else "")
            continue
        above = [folder for folder, owner in own_folders.items() if owner != node.id and node.path.startswith(f"{folder}/")]
        node.parent = own_folders[max(above, key=len)] if above else whole
