"""Where a part, a file or a folder is in the graph: the node that stands for it."""

from __future__ import annotations

import posixpath

from ..model.vocabulary import COMPONENT, ID, KEY, NODE
from .graph import Graph, Node


class Placement:
    """Looks things up in a graph, and makes the node of a part when it has none yet."""

    def __init__(self, graph: Graph, parts: dict, home: dict, group, servers: dict[str, str]) -> None:
        self.graph, self.parts, self.home, self.group, self.servers = graph, parts, home, group, servers
        self.program_of: dict[str, str] = {}  # code file -> node id of the program it is

    def part(self, key: str) -> Node:
        """The node of a part (a component id)."""
        graph, part = self.graph, self.parts[key]
        if f"{KEY.part}:{key}" in graph.index:
            return graph.nodes[graph.index[f"{KEY.part}:{key}"]]
        if part.id.startswith(ID.technology_component):
            node = graph.node(f"{KEY.technology}:{part.technology}", NODE.technology, part.name)
        else:
            folder = self.home.get(key)
            node = graph.nodes.get(graph.index.get(f"{KEY.folder}:{self.group(folder, folder=True)}", "")) if folder else None
            if node is not None and any(item.startswith(f"{KEY.part}:") for item in node.keys):
                node = None
            if node is None:
                whole = folder == "" and part.type == COMPONENT.application
                kind = NODE.broker if key in self.servers else NODE.application if whole else NODE.service
                return graph.node(f"{KEY.part}:{key}", kind, part.name, technology="" if whole else part.technology or "",
                                  path="" if whole else posixpath.dirname(part.source_path or ""))
            node.kind, node.name = NODE.service, part.name
        graph.bind(node, f"{KEY.part}:{key}")
        return node

    def of(self, path: str, folder: bool = False) -> Node | None:
        """The node of a file, or of a folder when folder is true."""
        if path in self.program_of:
            return self.graph.nodes[self.program_of[path]]
        return self.graph.nodes.get(self.graph.index.get(f"{KEY.folder}:{self.group(path, folder)}", ""))

    def at(self, path: str) -> Node | None:
        """The node of a file; a settings file that has none belongs to the part that owns its folder."""
        found = self.of(path)
        if found:
            return found
        owners = [key for key, folder in self.home.items() if not folder or path.startswith(f"{folder}/")]
        return self.part(max(owners, key=lambda key: len(self.home[key]))) if owners else None

    def owner(self, path: str, folder: bool = False) -> str:
        """The node id of a file or folder, "" when it has none."""
        found = self.of(path, folder)
        return found.id if found else ""
