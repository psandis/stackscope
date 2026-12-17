"""Builds the project model's map: every thing once. Nothing is decided here: the scan stored the model
in the blueprint (scan/model_store.py), and the map reads it from there.

Settings are in config/map.json. How a view is laid out is in map_layout.py, how it is drawn in map_svg.py.
"""

from __future__ import annotations

import posixpath
from collections import Counter

from ..model import Blueprint
from ..model.vocabulary import FILE, KEY, LINK, NODE
from ..scan.file_types import kind_of, type_of
from ..scan.graph import Graph
from ..scan.grouping import plain
from ..scan.model_store import graph_from
from .map_data import BOX, VIEW, VIEW_ID, Box, Map
from .map_layout import around_broker, layered


def build_map(blueprint: Blueprint, view_state=None, *, overview_only=False) -> Map:
    graph = graph_from(blueprint)
    texts = VIEW["texts"]
    boxes = {key: _box(graph, node) for key, node in graph.nodes.items()}
    links = dict(graph.links)
    if view_state and view_state.hidden_components:
        hidden = set(view_state.hidden_components)
        boxes = {key: box for key, box in boxes.items() if key not in hidden}
        links = {edge: evidence for edge, evidence in links.items() if edge[0] in boxes and edge[1] in boxes}
    # The frame stands for the whole project only when none of its own things is related to it.
    for source, target, _ in links:
        for end, other in ((source, target), (target, source)):
            if boxes[end].hidden and not boxes[other].external:
                boxes[end].hidden = False
    notes = []
    if graph.only_named:
        notes.append(texts["only_named"].format(count=len(graph.only_named), list=", ".join(graph.only_named)))
    if graph.settings:
        notes.append(texts["settings"].format(count=len(graph.settings), list=", ".join(graph.settings)))
    connected = {end for source, target, _ in links for end in (source, target)}
    topics = [key for key, node in graph.nodes.items() if key in boxes and node.kind == NODE.topic]
    brokers = [key for key, node in graph.nodes.items() if key in boxes and node.kind == NODE.broker]
    # What belongs to the project is drawn whether or not anything relates to it.
    boxes = {key: box for key, box in boxes.items()
             if key in connected or key in brokers or not (box.external or box.hidden)}
    if not boxes:
        notes.append(texts["nothing"])
    for broker, places in graph.unnamed.items():
        notes.append(texts["unnamed"].format(broker=broker, count=len(places), list=", ".join(places)))
    problems = graph.check()
    notes += [texts["problem"].format(problem=problem) for problem in problems]
    rank = None
    if view_state:
        order = view_state.metadata.get("map_order", [])
        if isinstance(order, list) and all(isinstance(key, str) for key in order):
            rank = {key: index for index, key in enumerate(order)}
    if len(brokers) == 1:
        drawing = around_broker(boxes, links, topics, brokers, rank)
    else:
        drawing = layered(blueprint.name, boxes, links, rank)
    drawing.notes, drawing.files, drawing.problems = notes, graph.files, problems
    drawing.height += VIEW["footer_line"] * (len(notes) + 1) + VIEW["margin"]
    drawing.title = blueprint.name
    if overview_only:
        return drawing
    for key, node in graph.nodes.items():
        if key in drawing.boxes and len(node.files) > 1:
            drawing.boxes[key].opens = _view(graph, drawing.views, node, node.files, plain(node.path), "")
    return drawing


def _view(graph: Graph, views: dict, node, files: list[str], base: str, parent: str) -> str:
    """What is inside one folder: its folders and files, and what they are related to outside it."""
    identity = f"{VIEW_ID['view']}{len(views)}"
    views[identity] = None  # takes the number before the folders inside are built
    inside: dict[str, list[str]] = {}
    for name in files:
        rest = plain(name)[len(base):].strip("/") if base and base != "." else plain(name)
        head = rest.split("/")[0]
        key = f"{KEY.dir}:{head}" if "/" in rest else f"{KEY.file}:{name}"
        inside.setdefault(key, []).append(name)
    where = {name: key for key, names in inside.items() for name in names}
    texts = VIEW["texts"]
    boxes: dict[str, Box] = {}
    for key, names in inside.items():
        language = _language(names)
        if key.startswith(f"{KEY.dir}:"):
            title = key.removeprefix(f"{KEY.dir}:")
            boxes[key] = Box(title, f"{base}/{title}".lstrip("./"), texts["files"].format(count=len(names), language=language), BOX["folder"])
        else:
            boxes[key] = Box(posixpath.basename(names[0]), "", language, BOX["program"])

    def outside(path: str, folder: bool = False) -> str:
        """The box for something that is not in this folder."""
        other = graph.owner(path, folder)
        if not other:
            return ""
        if other == node.id:
            key, title, detail = f"{KEY.near}:{plain(posixpath.dirname(path))}", posixpath.basename(plain(posixpath.dirname(path))) or ".", plain(posixpath.dirname(path))
        else:
            found = graph.nodes[other]
            key, title, detail = f"{KEY.node}:{other}", found.name, found.path
        boxes.setdefault(key, Box(title, detail, texts["elsewhere"], BOX["ghost"], external=True))
        return key

    links: dict[tuple[str, str, str], list[str]] = {}

    def link(source: str, target: str, kind: str, evidence: str) -> None:
        if source and target and source != target:
            links.setdefault((source, target, kind), []).append(evidence)

    for source, target, evidence, folder in graph.references:
        # Naming the folder one is in, or one above it, leads nowhere else.
        if folder and f"{base}/".startswith(f"{plain(target)}/"):
            continue
        held = next((key for name, key in where.items() if name.startswith(f"{target}/")), "") if folder else ""
        if source in where:
            link(where[source], where.get(target) or held or outside(target, folder), LINK.imports, evidence)
        elif target in where:
            link(outside(source), where[target], LINK.imports, evidence)
    for source, used, evidence, _ in graph.uses:
        if source in where:
            tech = graph.nodes[used]
            boxes.setdefault(f"{KEY.node}:{used}", Box(tech.name, "", texts["technology"], BOX["ghost_technology"], external=True))
            link(where[source], f"{KEY.node}:{used}", LINK.uses, evidence)
    title = base if base and base != "." else node.name
    drawing = layered(title, boxes, links)
    drawing.title, drawing.parent, drawing.views = title, parent, {}
    drawing.height += VIEW["margin"]
    views[identity] = drawing
    for key, names in inside.items():
        if key.startswith(f"{KEY.dir}:") and len(names) > 1:
            drawing.boxes[key].opens = _view(graph, views, node, names, boxes[key].path, identity)
    return identity


def _language(files: list[str]) -> str:
    """What a thing is written in: the most common language of its code; of all its files when it has no code."""
    code = [name for name in files if kind_of(name) == FILE.code]
    return Counter(type_of(name) for name in code or files).most_common(1)[0][0]


def _box(graph: Graph, node) -> Box:
    texts = VIEW["texts"]
    path = "" if node.kind == NODE.topic else node.path
    if node.containers:
        detail = texts["runs_in"].format(list=", ".join(node.containers))
    elif node.files:
        language = _language(node.files)
        detail = language if node.kind == NODE.program else texts["files"].format(count=len(node.files), language=language)
    elif node.kind == NODE.topic:
        # What is missing is said on the thing itself.
        written = any(target == node.id and kind == LINK.writes for _, target, kind in graph.links)
        read = any(source == node.id and kind == LINK.reads for source, _, kind in graph.links)
        detail = texts["topic" if written and read else "no_reader" if written else "no_writer" if read else "no_use"]
    else:
        detail = texts.get(node.kind, node.technology)
    kind = BOX.get(node.kind, node.kind)
    if node.files and node.kind == NODE.service:
        kind = BOX["folder"]
    owner = graph.nodes.get(node.parent)
    if owner and owner.kind not in (NODE.broker, NODE.application):
        detail = texts["part_of"].format(detail=detail, owner=owner.name)
    return Box(node.name, path, detail, kind, external=node.external, hidden=node.kind == NODE.application and not node.files)
