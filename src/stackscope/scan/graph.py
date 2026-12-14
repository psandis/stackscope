"""One model of the project: every thing once, and what passes between things.

Everything is decided here, while the findings are collected: which findings are the same thing,
what each thing is and what it is related to. A drawing only shows this model.

A thing is recognised by typed keys (part:, folder:, file:, topic:, technology:). Findings that
share a key are one node. Every code file belongs to exactly one node.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ..config.loader import _load
from ..extensions import extensions
from ..model import Blueprint
from .facts import _matches
from .file_types import is_left_out, kind_of, suffix_of, type_of
from .inventory import take_inventory
from .messaging import RULES as MESSAGING, find_messaging
from .relations import RULES as RELATIONS, _folders, is_startup_order


RULES = _load("graph.json")
_RUNS = [re.compile(pattern) for pattern in RULES["run_patterns"]]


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
    references: list = field(default_factory=list)  # (file, file or folder, file:line text)
    uses: list = field(default_factory=list)  # (file, node, evidence)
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


def build_graph(blueprint: Blueprint) -> Graph:
    root = Path(blueprint.root_path)
    inventory = take_inventory(root)
    every = [entry["path"] for entry in inventory["files"]]
    files = [name for name in every if kind_of(name) in ("code", "config") and not is_left_out(name)]
    graph = Graph(files=len(every))
    parts = {key: item for key, item in blueprint.components.items()
             if item.type in RELATIONS["part_types"] and not is_left_out(item.source_path or "")}
    only_named = [key for key, item in parts.items() if item.tags and set(item.tags) <= set(RULES["only_named_tags"])]
    graph.only_named = sorted(parts.pop(key).name for key in only_named)
    home = _homes(parts, every)
    group, settings = _grouping(blueprint, files, home)
    graph.settings = sorted({plain(key) or "." for key, above in settings.items() if not above})
    members: dict[str, list[str]] = {}
    for name in files:
        members.setdefault(group(name), []).append(name)
    members.pop("", None)
    opened = _open_folders(members, home, group)

    uses = find_messaging(root, every)
    servers = _brokers(blueprint, parts, root, uses)
    program_of = _programs(graph, blueprint, parts, home, group, members, uses, files)
    for names in _same_name([name for name in opened if name not in program_of]):
        stem = posixpath.splitext(posixpath.basename(names[0]))[0]
        pair = {suffix_of(name) for name in names}
        together = any(pair <= set(group) for group in RULES["one_thing_suffixes"])
        for unit in [names] if together else [[name] for name in names]:
            title = stem if len(names) == 1 or together else posixpath.basename(unit[0])
            node = graph.node(f"file:{unit[0]}", "program", title, path=posixpath.dirname(unit[0]) or ".")
            node.files += unit
            program_of.update({name: node.id for name in unit})

    # Folders hold the files that are not a program of their own.
    for key, names in members.items():
        rest = [name for name in names if name not in program_of]
        owner = graph.nodes.get(graph.index.get(f"folder:{key}", ""))
        if rest:
            title = posixpath.basename(key) if key != "." else blueprint.name
            owner = owner or graph.node(f"folder:{key}", "folder", title, path=key)
            owner.files += rest

    def part_node(key: str) -> Node:
        part = parts[key]
        if f"part:{key}" in graph.index:
            return graph.nodes[graph.index[f"part:{key}"]]
        if part.id.startswith("tech_"):
            node = graph.node(f"technology:{part.technology}", "technology", part.name)
        else:
            folder = home.get(key)
            node = graph.nodes.get(graph.index.get(f"folder:{group(folder, folder=True)}", "")) if folder else None
            if node is not None and any(item.startswith("part:") for item in node.keys):
                node = None
            if node is None:
                whole = folder == "" and part.type == "application"
                kind = "broker" if key in servers else "application" if whole else "service"
                node = graph.node(f"part:{key}", kind, part.name, technology="" if whole else part.technology or "",
                                  path="" if whole else posixpath.dirname(part.source_path or ""))
                return node
            node.kind, node.name = "service", part.name
        graph.bind(node, f"part:{key}")
        return node

    def node_of(path: str, folder: bool = False) -> Node | None:
        if path in program_of:
            return graph.nodes[program_of[path]]
        return graph.nodes.get(graph.index.get(f"folder:{group(path, folder)}", ""))

    def node_at(path: str) -> Node | None:
        """The node of a file; a settings file that has none belongs to the part that owns its folder."""
        found = node_of(path)
        if found:
            return found
        owners = [key for key, folder in home.items() if not folder or path.startswith(f"{folder}/")]
        return part_node(max(owners, key=lambda key: len(home[key]))) if owners else None

    known = set(files)
    for source, target, line, token in inventory["references"]:
        if source in known:
            graph.references.append((source, target, f"{source}:{line} {token}"))
            graph.link(node_of(source), node_of(target, folder=target not in known), "imports", f"{source}:{line} {token}")
    for extension in extensions():
        for fact in blueprint.facts:
            if fact["source"] in known and _matches(extension.detect.get(fact["fact"], []), fact):
                tech = graph.node(f"technology:{extension.name}", "technology", extension.title)
                graph.link(node_at(fact["source"]), tech, "uses", f"{fact['source']} {fact['value']}")
                graph.uses.append((fact["source"], tech.id, f"{fact['source']} {fact['value']}"))

    _topics(graph, root, parts, servers, uses, part_node, node_of)

    relations = [item for item in blueprint.relationships if item.type in RULES["link_types"]
                 and item.source in parts and item.target in parts and item.metadata.get("source_path")]
    messaging = {node for source, target, kind in graph.links if kind in ("writes", "reads", "creates")
                 for node in (source, target)}
    for item in relations:
        source, target = part_node(item.source), part_node(item.target)
        # A program that writes or reads a topic is already shown to use its broker.
        if target.kind == "broker" and source.id in messaging:
            continue
        where = f"{item.metadata['source_path']}:{item.metadata.get('line', '')}".rstrip(":")
        graph.link(source, target, "starts_after" if is_startup_order(item) else "uses", where)
    # A startup order says nothing more when the two are already related.
    related = {frozenset(key[:2]) for key in graph.links if key[2] != "starts_after"}
    for key in [key for key in graph.links if key[2] == "starts_after" and frozenset(key[:2]) in related]:
        del graph.links[key]
    _belonging(graph, parts, home, group)

    def owner(path: str, folder: bool = False) -> str:
        found = node_of(path, folder)
        return found.id if found else ""

    graph.owner = owner
    return graph


def _belonging(graph: Graph, parts: dict, home: dict, group) -> None:
    """What is the project's own, and what each thing is part of."""
    outside, whole_kind = RULES["outside_the_project"], RULES["whole_project_kind"]
    own_folders = {}
    for node in graph.nodes.values():
        here = node.files or any(home.get(key.removeprefix("part:")) for key in node.keys if key.startswith("part:"))
        node.external = node.kind in outside["always"] or (node.kind in outside["without_code"] and not here)
        for key in node.keys:
            folder = home.get(key.removeprefix("part:")) if key.startswith("part:") else None
            if folder and not node.external:
                own_folders[group(folder, folder=True)] = node.id
    whole = next((node.id for node in graph.nodes.values() if node.kind == whole_kind), "")
    for node in graph.nodes.values():
        if node.kind in RULES["never_belong_to_a_folder"] or node.external or node.id == whole:
            node.parent = node.parent or (node.path if node.kind == "topic" else "")
            continue
        above = [folder for folder, owner in own_folders.items() if owner != node.id and node.path.startswith(f"{folder}/")]
        node.parent = own_folders[max(above, key=len)] if above else whole


def _homes(parts: dict, every: list[str]) -> dict[str, str]:
    home: dict[str, str] = {}
    for folder, key in _folders(parts, every).items():
        if key not in home or len(folder) < len(home[key]):
            home[key] = folder
    return home


def plain(path: str) -> str:
    """A folder such as src holds its parent's code, so it is left out of names."""
    return "/".join(part for part in path.split("/") if part not in RULES["merged_folders"])


def _grouping(blueprint: Blueprint, files: list[str], home: dict):
    """Which folder node a path belongs to, and which folders hold settings only.

    The overview starts from the top folders. The largest is then split into its own folders and
    files, again and again, while the number of boxes stays readable. Nothing is left out: every
    node with several files can be opened in the drawing.
    """
    # A folder that is built into one image is one node, however deep its code lies.
    built = {plain(str(item.metadata["build"])) for item in blueprint.components.values() if item.metadata.get("build")}
    whole = built - {"", "."} | {plain(folder) for folder in home.values() if folder} - {""}
    code = [name for name in files if kind_of(name) == "code"] or files
    folder_part = {name: plain(posixpath.dirname(name)) for name in code}

    def inside(folder: str, key: str) -> bool:
        return folder == key or folder.startswith(f"{key}/")

    def top(folder: str) -> str:
        found = next((key for key in sorted(whole, key=len, reverse=True) if inside(folder, key)), None)
        return found or folder.split("/")[0] or "."

    members: dict[str, list[str]] = {}
    for name, folder in folder_part.items():
        members.setdefault(top(folder), []).append(name)
    done = set(whole) | {"."}
    while True:
        for key in sorted(members, key=lambda key: (-len(members[key]), key)):
            if key in done:
                continue
            split: dict[str, list[str]] = {}
            for name in members[key]:
                rest = folder_part[name][len(key):].strip("/")
                split.setdefault(f"{key}/{rest.split('/')[0]}" if rest else key, []).append(name)
            dominant = len(members[key]) > RULES["dominant_share"] * len(code)
            if dominant or len(members) - 1 + len(split) <= RULES["overview_boxes"]:
                done.add(key)
                if list(split) != [key]:
                    del members[key]
                    members.update(split)
                    break
        else:
            break
    keys = sorted(members, key=len, reverse=True)

    def folder_of(path: str, folder: bool = False) -> str:
        where = plain(path if folder else posixpath.dirname(path))
        if not where:
            return "."
        return next((key for key in keys if key != "." and inside(where, key)), where.split("/")[0])

    # A folder with settings and no code is not a node: inside a code folder it belongs to it,
    # elsewhere it is only listed. A project with no code at all keeps its folders.
    with_code = {folder_of(name) for name in files if kind_of(name) == "code"}
    settings: dict[str, str] = {}
    for name in files:
        key = folder_of(name)
        if with_code and key not in with_code:
            above = plain(posixpath.dirname(name))
            while "/" in above and above not in with_code:
                above = posixpath.dirname(above)
            settings[posixpath.dirname(name) or "."] = above if above in with_code else ""

    def group(path: str, folder: bool = False) -> str:
        where = (path if folder else posixpath.dirname(path)) or "."
        return settings[where] if where in settings else folder_of(path, folder)

    return group, {posixpath.dirname(name) or ".": above for name in files
                   for where, above in settings.items() if where == (posixpath.dirname(name) or ".")}


def _brokers(blueprint: Blueprint, parts: dict, root: Path, uses: list) -> dict[str, str]:
    """Part id -> broker technology.

    A helper that runs the broker's image is not a broker: it creates topics in one, or nothing
    connects to it.
    """
    targets = {item.target for item in blueprint.relationships if item.type in RULES["link_types"]}
    found: dict[str, str] = {}
    for broker in MESSAGING["brokers"]:
        creating = {use.file for use in uses if use.role == "declares" and use.broker == broker}
        servers = [key for key, item in parts.items() if item.technology == broker
                   and not (creating and any(re.search(pattern, _definition(root, item))
                                             for pattern in MESSAGING["brokers"][broker]["declares"]))]
        found.update({key: broker for key in [key for key in servers if key in targets] or servers})
    return found


def _programs(graph: Graph, blueprint: Blueprint, parts: dict, home: dict, group, members: dict,
              uses: list, files: list[str]) -> dict[str, str]:
    """Code files that are a program of their own -> node id.

    A file is one when it writes or reads a topic, or when a container is told to run it. A file
    inside a service's folder is that service, not a second thing.
    """
    owned = [folder for folder in home.values() if folder]
    run: dict[str, list[str]] = {}
    for key, part in parts.items():
        block = _definition(Path(blueprint.root_path), part)
        for pattern in _RUNS:
            for match in pattern.finditer(block):
                wanted = match.group("program").replace(".", "/") if match.groupdict().get("program") else ""
                hits = [name for name in files if kind_of(name) == "code"
                        and f"/{posixpath.splitext(name)[0]}".endswith(f"/{wanted}")]
                if len(hits) == 1:
                    run.setdefault(hits[0], []).append(key)

    program_of: dict[str, str] = {}
    wanted = sorted({use.file for use in uses if use.role in ("writes", "reads")} | set(run))
    for name in wanted:
        if name not in files or kind_of(name) != "code" or any(name.startswith(f"{folder}/") for folder in owned):
            continue
        node = graph.node(f"file:{name}", "program", posixpath.splitext(posixpath.basename(name))[0], path=group(name))
        node.files.append(name)
        program_of[name] = node.id
        for key in run.get(name, []):
            graph.bind(node, f"part:{key}")
            node.containers.append(parts[key].name)
    return program_of


def _open_folders(members: dict, home: dict, group) -> list[str]:
    """Code files shown one by one in the overview, while there is room for them."""
    parts = {group(folder, folder=True) for folder in home.values() if folder}
    room = RULES["overview_boxes"] - len(members)
    opened: list[str] = []
    for key, names in sorted(members.items(), key=lambda item: (-len(item[1]), item[0])):
        code = [name for name in names if kind_of(name) == "code"]
        if key not in parts and len(code) > 1 and len(code) - 1 <= room:
            room -= len(code) - 1
            opened += code
    return opened


def _same_name(names: list[str]) -> list[list[str]]:
    """Files of one folder that have one name, together."""
    found: dict[str, list[str]] = {}
    for name in sorted(names):
        found.setdefault(posixpath.splitext(name)[0], []).append(name)
    return list(found.values())


def _definition(root: Path, part) -> str:
    """The lines that define a part in a YAML file: its own line and everything indented under it."""
    where = (part.metadata.get("sources") or [""])[0]
    name, _, number = where.rpartition(":")
    if not name.endswith(tuple(RULES["definition_suffixes"])) or not number.isdigit():
        return ""
    try:
        lines = (root / name).read_text(encoding="utf-8").splitlines()[int(number) - 1:]
    except (OSError, UnicodeDecodeError):
        return ""
    indent = len(lines[0]) - len(lines[0].lstrip()) if lines else 0
    block = lines[:1]
    for line in lines[1:]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        if not line.lstrip().startswith("#"):
            block.append(line)
    return "\n".join(block)


def _topics(graph: Graph, root: Path, parts: dict, servers: dict, uses: list, part_node, node_of) -> None:
    for broker, rules in MESSAGING["brokers"].items():
        own = [key for key, technology in servers.items() if technology == broker]
        found = [use for use in uses if use.broker == broker]
        if not own and not found:
            continue
        nodes = [part_node(key) for key in own]
        # With one server the topics are its own; otherwise it is not known which server has which.
        hub = nodes[0] if len(nodes) == 1 else graph.node(f"broker:{broker}", "broker", rules["title"], technology=broker)
        hub.kind = "broker"
        for use in found:
            if not use.topic:
                graph.unnamed.setdefault(rules["title"], []).append(f"{use.file}:{use.line}")
                continue
            topic = graph.node(f"topic:{broker}/{use.topic}", "topic", use.topic, path=hub.id)
            where = f"{use.file}:{use.line}"
            if use.role == "writes":
                graph.link(node_of(use.file), topic, "writes", where)
            elif use.role == "reads":
                graph.link(topic, node_of(use.file), "reads", where)
            else:
                for key, part in parts.items():
                    name, _, number = (part.metadata.get("sources") or [""])[0].rpartition(":")
                    if name == use.file and int(number) <= use.line < int(number) + _definition(root, part).count("\n") + 1:
                        graph.link(part_node(key), topic, "creates", where)
