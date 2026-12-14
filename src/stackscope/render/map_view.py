"""Draws the project model: every thing once. Nothing is decided here, see scan/graph.py.

Without a message broker the things are laid out in layers. With one, the broker and its topics are
in the middle. Settings are in config/map.json.
"""

from __future__ import annotations

import math
import posixpath
from collections import Counter
from dataclasses import dataclass, field
from html import escape

from ..config.loader import _load
from ..model import Blueprint
from ..scan.file_types import type_of
from ..scan.graph import Graph, build_graph, plain
from .layout import place_grid
from .messaging_view import columns


VIEW = _load("map.json")


@dataclass
class Box:
    title: str
    path: str
    detail: str
    kind: str
    x: float = 0
    y: float = 0
    external: bool = False
    hidden: bool = False  # the whole project: its frame stands for it
    opens: str = ""  # the view that shows what is inside


@dataclass
class Map:
    boxes: dict[str, Box]
    routes: list[tuple[str, str, list[tuple[float, float]], list[str], str]]
    notes: list[str] = field(default_factory=list)
    files: int = 0
    width: float = 0
    height: float = 0
    frames: list[tuple[str, float, float, float, float]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    title: str = ""
    parent: str = ""  # the view this one was opened from
    views: dict = field(default_factory=dict)


def build_map(blueprint: Blueprint) -> Map:
    graph = build_graph(blueprint)
    texts = VIEW["texts"]
    boxes = {key: _box(graph, node) for key, node in graph.nodes.items()}
    links = dict(graph.links)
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
    topics = [key for key, node in graph.nodes.items() if node.kind == "topic"]
    brokers = [key for key, node in graph.nodes.items() if node.kind == "broker"]
    # What belongs to the project is drawn whether or not anything relates to it.
    boxes = {key: box for key, box in boxes.items()
             if key in connected or key in brokers or not (box.external or box.hidden)}
    if not boxes:
        notes.append(texts["nothing"])
    for broker, places in graph.unnamed.items():
        notes.append(texts["unnamed"].format(broker=broker, count=len(places), list=", ".join(places)))
    problems = graph.check()
    notes += [texts["problem"].format(problem=problem) for problem in problems]
    drawing = _around_broker(graph, boxes, links, topics, brokers) if brokers else _layered(blueprint.name, boxes, links)
    drawing.notes, drawing.files, drawing.problems = notes, graph.files, problems
    drawing.height += VIEW["footer_line"] * (len(notes) + 1) + VIEW["margin"]
    drawing.title = blueprint.name
    for key, node in graph.nodes.items():
        if key in drawing.boxes and len(node.files) > 1:
            drawing.boxes[key].opens = _view(graph, drawing.views, node, node.files, plain(node.path), "")
    return drawing


def _view(graph: Graph, views: dict, node, files: list[str], base: str, parent: str) -> str:
    """What is inside one folder: its folders and files, and what they are related to outside it."""
    identity = f"view{len(views)}"
    views[identity] = None  # takes the number before the folders inside are built
    inside: dict[str, list[str]] = {}
    for name in files:
        rest = plain(name)[len(base):].strip("/") if base and base != "." else plain(name)
        head = rest.split("/")[0]
        key = f"dir:{head}" if "/" in rest else f"file:{name}"
        inside.setdefault(key, []).append(name)
    where = {name: key for key, names in inside.items() for name in names}
    texts = VIEW["texts"]
    boxes: dict[str, Box] = {}
    for key, names in inside.items():
        language = Counter(type_of(name) for name in names).most_common(1)[0][0]
        if key.startswith("dir:"):
            title = key[4:]
            boxes[key] = Box(title, f"{base}/{title}".lstrip("./"), texts["files"].format(count=len(names), language=language), "folder")
        else:
            boxes[key] = Box(posixpath.basename(names[0]), "", language, "program")

    def outside(path: str, folder: bool = False) -> str:
        """The box for something that is not in this folder."""
        other = graph.owner(path, folder)
        if not other:
            return ""
        if other == node.id:
            key, title, detail = f"near:{plain(posixpath.dirname(path))}", posixpath.basename(plain(posixpath.dirname(path))) or ".", plain(posixpath.dirname(path))
        else:
            found = graph.nodes[other]
            key, title, detail = f"node:{other}", found.name, found.path
        boxes.setdefault(key, Box(title, detail, texts["elsewhere"], "service", external=True))
        return key

    links: dict[tuple[str, str, str], list[str]] = {}

    def link(source: str, target: str, kind: str, evidence: str) -> None:
        if source and target and source != target:
            links.setdefault((source, target, kind), []).append(evidence)

    for source, target, evidence in graph.references:
        folder = target not in where and "." not in posixpath.basename(target)
        # Naming the folder one is in, or one above it, leads nowhere else.
        if folder and (f"{base}/".startswith(f"{plain(target)}/")):
            continue
        if folder:
            held = next((key for name, key in where.items() if name.startswith(f"{target}/")), "")
        if source in where:
            link(where[source], where.get(target) or (held if folder and held else outside(target, folder)), "imports", evidence)
        elif target in where:
            link(outside(source), where[target], "imports", evidence)
    for source, used, evidence in graph.uses:
        if source in where:
            tech = graph.nodes[used]
            boxes.setdefault(f"node:{used}", Box(tech.name, "", texts["technology"], "technology", external=True))
            link(where[source], f"node:{used}", "uses", evidence)
    title = base if base and base != "." else node.name
    drawing = _layered(title, boxes, links)
    drawing.title, drawing.parent, drawing.views = title, parent, {}
    drawing.height += VIEW["margin"]
    views[identity] = drawing
    for key, names in inside.items():
        if key.startswith("dir:") and len(names) > 1:
            drawing.boxes[key].opens = _view(graph, views, node, names, boxes[key].path, identity)
    return identity


def _box(graph: Graph, node) -> Box:
    texts = VIEW["texts"]
    path = "" if node.kind == "topic" else node.path
    if node.containers:
        detail = texts["runs_in"].format(list=", ".join(node.containers))
    elif node.files:
        language = Counter(type_of(name) for name in node.files).most_common(1)[0][0]
        detail = language if node.kind == "program" else texts["files"].format(count=len(node.files), language=language)
    elif node.kind == "topic":
        # What is missing is said on the thing itself.
        written = any(target == node.id and kind == "writes" for _, target, kind in graph.links)
        read = any(source == node.id and kind == "reads" for source, _, kind in graph.links)
        detail = texts["topic" if written and read else "no_reader" if written else "no_writer" if read else "no_use"]
    else:
        detail = texts.get(node.kind, node.technology)
    kind = {"application": "folder", "folder": "folder", "program": "program"}.get(node.kind, node.kind)
    if node.files and node.kind == "service":
        kind = "folder"
    owner = graph.nodes.get(node.parent)
    if owner and owner.kind not in ("broker", "application"):
        detail = texts["part_of"].format(detail=detail, owner=owner.name)
    return Box(node.name, path, detail, kind, external=node.external, hidden=node.kind == "application" and not node.files)


def _layered(name: str, boxes: dict, links: dict) -> Map:
    """The project's own things inside its frame, things outside it below."""
    size, margin, frame = VIEW["layout"], VIEW["margin"], VIEW["frame"]
    # One line per pair; a link in both directions gets an arrow at both ends.
    pairs: dict[tuple[str, str], list[str]] = {}
    kinds: dict[tuple[str, str], set] = {}
    both: set[tuple[str, str]] = set()
    for (source, target, kind), evidence in sorted(links.items()):
        pair = (source, target)
        if (target, source) in pairs:
            pair = (target, source)
            both.add(pair)
        pairs.setdefault(pair, []).extend(evidence)
        kinds.setdefault(pair, set()).add(kind)
    outside = {key for key, box in boxes.items() if box.external}
    alone = set(boxes) - {end for pair in pairs for end in pair}
    placement = place_grid(sorted(boxes), list(pairs), last=alone, size=size, below=outside)
    top = margin + VIEW["heading"] + frame["heading"]
    left = margin + frame["side"]
    for key, box in boxes.items():
        x, y = placement.positions[key]
        box.x, box.y = x + left, y + top
    own = [box for key, box in boxes.items() if key not in outside]
    bottom = max((box.y + size["card_height"] for box in own), default=top) + frame["bottom"]
    routes = []
    for (source, target), evidence in pairs.items():
        points = [(x + left, y + top) for x, y in placement.routes[(source, target)]]
        # A line of the whole project starts at the edge of its frame.
        for hidden, order in ((boxes[source].hidden, 1), (boxes[target].hidden, -1)):
            if hidden:
                inside = points[::order]
                while len(inside) > 2 and inside[1][1] <= bottom:
                    inside = inside[1:]
                inside[0] = (inside[0][0], bottom)
                points = inside[::order]
        style = "starts_after" if kinds[(source, target)] == {"starts_after"} else "both" if (source, target) in both else "line"
        routes.append((source, target, points, evidence, style))
    width = max([placement.width + 2 * left, *(x + margin for _, _, points, _, _ in routes for x, _ in points)])
    width = max(width, size["card_width"] * 4)
    height = max([bottom, *(box.y + size["card_height"] for box in boxes.values())])
    # With nothing of its own there is no project to frame.
    frames = [("project", name, margin, margin + VIEW["heading"], width - 2 * margin, bottom - margin - VIEW["heading"])] if own else []
    return Map(boxes, routes, width=width, height=height, frames=frames)


def _around_broker(graph: Graph, boxes: dict, links: dict, topics: list, brokers: list) -> Map:
    size, margin, hub = VIEW["layout"], VIEW["margin"], VIEW["topics"]
    width, height, gap = size["card_width"], size["card_height"], hub["column_gap"]
    others = [key for key in boxes if key not in topics and key not in brokers]
    left, middle, right = columns(others, topics, list(links), size["order_sweeps"])
    # Things outside the project are at the bottom of their column.
    left, right = (sorted(column, key=lambda key: boxes[key].external) for column in (left, right))
    step = height + hub["item_gap"]
    tallest = max(len(left), len(middle) + 1, len(right), 1) * step
    top = margin + VIEW["heading"]
    xs = (margin + hub["bulge"], margin + hub["bulge"] + width + gap, margin + hub["bulge"] + 2 * (width + gap))
    for x, column in zip(xs, (left, middle, right)):
        spread = tallest / max(len(column), 1) if column is middle else step
        for number, key in enumerate(column):
            boxes[key].x = x
            boxes[key].y = top + hub["frame_heading"] + number * spread
    pad = hub["frame_padding"]
    frame_x, frame_width = xs[1] - pad, width + 2 * pad
    frames = []
    for number, key in enumerate(brokers):
        frames.append(("broker", boxes[key].title, frame_x, top, frame_width, hub["frame_heading"] + tallest + pad))
        boxes.pop(key)
    frame_bottom = top + hub["frame_heading"] + tallest + pad

    def end(key: str, other_x: float, other_y: float) -> tuple[float, float, float]:
        """Where a line meets a thing, and which way it leaves."""
        if key in brokers:
            right_side = other_x > frame_x
            return (frame_x + frame_width if right_side else frame_x, min(max(other_y, top + pad), frame_bottom - pad), 1 if right_side else -1)
        box = boxes[key]
        toward = 1 if other_x > box.x or (other_x == box.x and box.x != xs[0]) else -1
        return (box.x + (width if toward > 0 else 0), box.y + height / 2, toward)

    routes = []
    for (source, target, kind), evidence in sorted(links.items()):
        if source not in boxes and source not in brokers or target not in boxes and target not in brokers:
            continue
        a = boxes[source] if source in boxes else None
        b = boxes[target] if target in boxes else None
        ax, ay = (a.x, a.y + height / 2) if a else (frame_x, (b.y + height / 2) if b else top)
        bx, by = (b.x, b.y + height / 2) if b else (frame_x, ay)
        x1, y1, d1 = end(source, bx, by)
        x2, y2, d2 = end(target, ax, ay)
        if a and b and a.x == b.x:
            # Two things in one column are joined on its outer side.
            d1 = d2 = -1 if a.x == xs[0] else 1
            x1 = x2 = a.x + (width if d1 > 0 else 0)
            bend = min(hub["bulge"], 20 + abs(y2 - y1) / 6)
        else:
            bend = gap / 2
        points = [(x1, y1), (x1 + d1 * bend, y1), (x2 + d2 * bend, y2), (x2, y2)]
        routes.append((source, target, points, evidence, kind))
    used = max([frame_bottom, *(box.y + height for box in boxes.values())])
    return Map(boxes, routes, width=xs[2] + width + hub["bulge"] + margin, height=used, frames=frames)


def render_map(blueprint: Blueprint) -> str:
    drawing = build_map(blueprint)
    colours = VIEW["colours"]
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{drawing.width:.0f}" height="{drawing.height:.0f}" '
        f'viewBox="0 0 {drawing.width:.0f} {drawing.height:.0f}" font-family="{escape(VIEW["font"])}">',
        "<defs>" + "".join(
            f'<marker id="arrow-{kind}" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto-start-reverse" '
            f'markerUnits="userSpaceOnUse"><path d="M0 0 L10 5 L0 10 z" fill="{colours[kind]}"/></marker>'
            for kind in VIEW["line_kinds"]) + "</defs>",
        f'<rect width="100%" height="100%" fill="{colours["background"]}"/>',
    ]
    for identity, view in [("top", drawing), *drawing.views.items()]:
        hidden = "" if identity == "top" else ' display="none"'
        out.append(f'<g class="view" id="{identity}" data-width="{view.width:.0f}" data-height="{view.height:.0f}"{hidden}>')
        out += _draw(view, identity, blueprint.name)
        out.append("</g>")
    out.append(f"<script><![CDATA[{_SCRIPT}]]></script></svg>")
    return "".join(out)


def _draw(drawing: Map, identity: str, name: str) -> list[str]:
    colours, texts, size = VIEW["colours"], VIEW["texts"], VIEW["layout"]
    margin, inset = VIEW["margin"], VIEW["text_inset"]

    def text(x: float, y: float, value: str, font: int, fill: str, weight: int = 400) -> str:
        return f'<text x="{x:.0f}" y="{y:.0f}" font-size="{font}" font-weight="{weight}" fill="{fill}">{escape(value)}</text>'

    def opener(x: float, y: float, value: str, target: str, font: int) -> str:
        return (f'<g class="open" data-view="{target}" style="cursor:pointer">'
                f'{text(x, y, value, font, colours["folder_stroke"], 700)}</g>')

    broker = any(kind == "broker" for kind, *_ in drawing.frames)
    if identity == "top":
        out = [text(margin, margin + 8, texts["title"].format(name=name), 26, colours["heading"], 700),
               text(margin, margin + 34, texts["subtitle_broker" if broker else "subtitle"].format(files=drawing.files),
                    13, colours["muted"])]
    else:
        back = drawing.parent or "top"
        out = [text(margin, margin + 8, drawing.title, 22, colours["heading"], 700),
               opener(margin, margin + 34, texts["back"], back, 14)]
    for kind, title, x, y, frame_width, frame_height in drawing.frames:
        out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{frame_width:.0f}" height="{frame_height:.0f}" rx="14" '
                   f'fill="{colours[kind]}" stroke="{colours[kind + "_stroke"]}" stroke-width="2"/>')
        out.append(text(x + inset, y + 26, title, 18, colours["heading"], 700))
    look = VIEW["lines"]
    opacity = look["dense_opacity"] if len(drawing.routes) > look["dense_count"] else 1
    for source, target, points, evidence, kind in drawing.routes:
        width = min(look["width"] + look["width_step"] * math.log2(max(len(evidence), 1)), look["max_width"])
        line = kind if kind in VIEW["line_kinds"] else "line"
        if broker:
            (x1, y1), (c1, d1), (c2, d2), (x2, y2) = points
            path = f"M {x1:.0f} {y1:.0f} C {c1:.0f} {d1:.0f} {c2:.0f} {d2:.0f} {x2:.0f} {y2:.0f}"
        else:
            path = "M " + " L ".join(f"{x:.0f} {y:.0f}" for x, y in points)
        start = f' marker-start="url(#arrow-{line})"' if kind == "both" else ""
        dash = ' stroke-dasharray="6 5"' if kind == "starts_after" else ""
        shown = "\n".join(evidence[: VIEW["evidence_shown"]])
        out.append(f'<path class="link" data-from="{escape(source)}" data-to="{escape(target)}" d="{path}" fill="none" '
                   f'stroke="{colours[line]}" stroke-width="{width:.1f}" stroke-opacity="{opacity}" data-width="{width:.1f}" '
                   f'data-opacity="{opacity}" marker-end="url(#arrow-{line})"{start}{dash}>'
                   f"<title>{escape(shown)}</title></path>")
    for key, box in drawing.boxes.items():
        if box.hidden:
            continue
        out.append(f'<g class="node" data-id="{escape(key)}" style="cursor:pointer">')
        out.append(f'<rect x="{box.x:.0f}" y="{box.y:.0f}" width="{size["card_width"]}" height="{size["card_height"]}" rx="10" '
                   f'fill="{colours[box.kind]}" stroke="{colours[box.kind + "_stroke"]}" stroke-width="1.5"><title>{escape(box.path)}</title></rect>')
        out.append(text(box.x + inset, box.y + VIEW["title_baseline"], _clip(box.title, VIEW["title_chars"]), 15, colours["heading"], 700))
        out.append(text(box.x + inset, box.y + VIEW["path_baseline"], _clip(box.path, VIEW["path_chars"]), 11, colours["muted"]))
        out.append(text(box.x + inset, box.y + VIEW["detail_baseline"], box.detail, 11, colours["muted"]))
        out.append("</g>")
        if box.opens:
            out.append(opener(box.x + size["card_width"] - VIEW["open_width"], box.y + VIEW["detail_baseline"],
                              texts["open"], box.opens, 12))
    for number, note in enumerate(reversed(drawing.notes)):
        shown = note if len(note) <= VIEW["footer_chars"] else note[: VIEW["footer_chars"] - 1] + "…"
        out.append(text(margin, drawing.height - margin - number * VIEW["footer_line"], shown, 12, colours["muted"]))
    return out


# A click on a thing leaves only its own lines; a click elsewhere shows all again.
_SCRIPT = """
const root = document.documentElement;
function show(view, id) {
  const links = [...view.querySelectorAll('.link')], near = new Set([id]);
  links.forEach(line => {
    const own = !id || line.dataset.from === id || line.dataset.to === id;
    line.style.opacity = own ? 1 : 0.04;
    line.style.strokeOpacity = id && own ? 1 : line.dataset.opacity;
    line.style.strokeWidth = id && own ? Number(line.dataset.width) + 1.5 : line.dataset.width;
    if (id && own) { near.add(line.dataset.from); near.add(line.dataset.to); }
  });
  view.querySelectorAll('.node').forEach(node => node.style.opacity = !id || near.has(node.dataset.id) ? 1 : 0.2);
}
function open(name) {
  document.querySelectorAll('.view').forEach(view => view.setAttribute('display', view.id === name ? 'inline' : 'none'));
  const view = document.getElementById(name);
  root.setAttribute('width', view.dataset.width);
  root.setAttribute('height', view.dataset.height);
  root.setAttribute('viewBox', '0 0 ' + view.dataset.width + ' ' + view.dataset.height);
  show(view, null);
  window.scrollTo(0, 0);
}
root.addEventListener('click', event => {
  const link = event.target.closest('.open');
  if (link) { open(link.dataset.view); return; }
  const view = event.target.closest('.view'), node = event.target.closest('.node');
  if (view) show(view, node ? node.dataset.id : null);
  else document.querySelectorAll('.view').forEach(item => show(item, null));
});
"""


def _clip(value: str, length: int) -> str:
    return value if len(value) <= length else "…" + value[-(length - 1):] if "/" in value else value[: length - 1] + "…"
