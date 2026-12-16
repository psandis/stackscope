"""One model of the project: every thing once, and what passes between things.

Everything is decided here, while the findings are collected: which findings are the same thing,
what each thing is and what it is related to. A drawing only shows this model.

A thing is recognised by typed keys (part:, folder:, file:, topic:, technology:). Findings that
share a key are one node. Every code file belongs to exactly one node.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from ..config.loader import _load

RULES = _load("graph.json")


@dataclass
class Node:
    id: str
    kind: str  # folder, program, service, application, broker, topic, technology
    name: str
    path: str = ""  # where it belongs
    keys: set = field(default_factory=set)
    files: list = field(default_factory=list)
    containers: list = field(default_factory=list)  # names it runs under
    technology: str = ""
    parent: str = ""  # the node it belongs to; "" is the project itself
    external: bool = False  # not part of this project's own code or settings


@dataclass
class Graph:
    nodes: dict = field(default_factory=dict)
    links: dict = field(default_factory=dict)  # (source, target, type) -> file:line
    index: dict = field(default_factory=dict)  # key -> node id
    settings: list = field(default_factory=list)  # folders with settings only
    unnamed: dict = field(default_factory=dict)  # broker -> places whose topic is not known
    files: int = 0
    problems: list = field(default_factory=list)
    references: list = field(default_factory=list)  # (file, file or folder, file:line text, is a folder)
    uses: list = field(default_factory=list)  # (file, technology node, evidence, node of the file)
    owner: object = None  # path -> node id, for files and folders
    only_named: list = field(default_factory=list)  # named in an example settings file only

    def node(self, key: str, kind: str, name: str, **values) -> Node:
        """The node that has this key; a new one only when there is none."""
        if key in self.index:
            return self.nodes[self.index[key]]
        node = self.nodes[key] = Node(key, kind, name, **values)
        self.bind(node, key)
        return node

    def bind(self, node: Node, key: str) -> None:
        other = self.index.setdefault(key, node.id)
        if other != node.id:
            self.problems.append(f"{key} belongs to both {other} and {node.id}")
        node.keys.add(key)

    def link(self, source: Node | None, target: Node | None, kind: str, evidence: str) -> None:
        if source is None or target is None or source.id == target.id:
            return
        found = self.links.setdefault((source.id, target.id, kind), [])
        if evidence not in found:
            found.append(evidence)

    def check(self) -> list[str]:
        """What must hold before anything is drawn."""
        problems = list(self.problems)
        owners = Counter(name for node in self.nodes.values() for name in node.files)
        problems += [f"file in two nodes: {name}" for name, count in owners.items() if count > 1]
        twins = Counter((node.kind, node.name, node.path) for node in self.nodes.values())
        problems += [f"the same thing twice: {name} {path}" for (_, name, path), count in twins.items() if count > 1]
        for (source, target, kind), evidence in self.links.items():
            if source not in self.nodes or target not in self.nodes:
                problems.append(f"{kind} {source} -> {target}: an end is missing")
            if not evidence:
                problems.append(f"{kind} {source} -> {target}: no evidence")
        return problems
