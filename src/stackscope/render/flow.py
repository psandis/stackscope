"""Data flow view: how an event travels from the outside, through services and topics, into storage."""

from __future__ import annotations

from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from string import Template

from ..config import DIAGRAM
from ..icons import data_uri, find_icon
from ..model import Blueprint, Component


VIEW = DIAGRAM["flow_view"]
SIZE = VIEW["layout"]
COLOURS = VIEW["colours"]
SHAPES = Path(__file__).resolve().parents[1] / "templates" / "shapes"


@dataclass
class Node:
    id: str
    kind: str  # service, data, topic, failure, external
    name: str
    role: str = ""
    tech: str = ""
    icon: str | None = None
    x: float = 0
    y: float = 0
    width: float = 0
    height: float = 0

    @property
    def centre(self) -> float:
        return self.x + self.width / 2

    @property
    def middle(self) -> float:
        return self.y + self.height / 2


@dataclass
class Edge:
    source: str
    target: str
    style: str  # main, side, failure, write
    points: list[tuple[float, float]]
    step: str = ""
    label: str = ""
    note: str = ""


@dataclass
class Flow:
    cards: dict[str, Node] = field(default_factory=dict)
    routes: list[tuple[Edge, list[tuple[float, float]]]] = field(default_factory=list)
    zones: list[tuple[str, str, float, float]] = field(default_factory=list)
    width: float = 0
    height: float = 0


def build_flow(blueprint: Blueprint) -> Flow:
    components = blueprint.components
    if len({item.metadata.get("project") for item in components.values()} - {None}) > 1:
        raise ValueError("The flow view shows one system. Scan one project.")

    topics = {key for key, item in components.items() if item.type == "topic"}
    everything = {key for key in topics if components[key].name.startswith("matching ")}
    publishes = [(r.source, r.target, r) for r in blueprint.relationships if r.type == "publishes"]
    consumes = [(r.source, r.target, r) for r in blueprint.relationships if r.type == "consumes"]
    sinks = sorted({service for topic, service, _ in consumes if topic in everything})
    runtime = [item["details"] for item in blueprint.evidence if item["kind"] == "kafka_runtime_topic"]

    named = topics - everything
    movers = {s for s, t, _ in publishes if t in named} | {s for t, s, _ in consumes if t in named}
    movers |= {item["component_id"] for item in runtime if item["direction"] == "publishes"}
    movers -= set(sinks)
    if not movers:
        raise ValueError("No Kafka producers or consumers were found, so there is no event flow to draw.")

    nodes: dict[str, Node] = {key: _service(components[key]) for key in movers}
    links: list[tuple[str, str, str, str]] = []  # source, target, label, confidence
    failures: dict[str, str] = {}
    consumed = {topic for topic, _, _ in consumes}

    for service, topic, rel in publishes:
        if service not in movers or topic not in named:
            continue
        name = components[topic].name.lower()
        if topic not in consumed and any(word in name for word in VIEW["failure_words"]):
            nodes[topic] = _topic(components[topic], "failure", VIEW["texts"]["failure_role"])
            failures[topic] = service
        else:
            nodes[topic] = _topic(components[topic])
            links.append((service, topic, "publish", rel.metadata.get("confidence", "found")))
    for topic, service, rel in consumes:
        if service in movers and topic in named:
            nodes.setdefault(topic, _topic(components[topic]))
            links.append((topic, service, "consume", rel.metadata.get("confidence", "found")))
    for item in runtime:
        if item["direction"] != "publishes" or item["component_id"] not in movers:
            continue
        key = f"destination_{item['component_id']}"
        path = find_icon("kafka")
        nodes[key] = Node(key, "topic", "<destination>", VIEW["texts"]["runtime_role"], icon=data_uri(path) if path else None)
        links.append((item["component_id"], key, "publish", "found"))

    # Outside callers and readers.
    for item in blueprint.evidence:
        if item["kind"] == "declared_external" and item["details"].get("to"):
            details = item["details"]
            target = next((key for key in movers if components[key].name == details["to"]), None)
            if target:
                key = f"external_{details['name']}"
                nodes[key] = Node(key, "external", details["name"], VIEW["texts"]["any_system"], "Outside")
                links.append((key, target, details.get("label", ""), "declared"))
    for key in [k for k, node in nodes.items() if node.kind == "topic"]:
        if not any(source == key for source, _, _, _ in links) and any(target == key for _, target, _, _ in links):
            outside = f"reader_{key}"
            nodes[outside] = Node(outside, "external", "Consumer", VIEW["texts"]["your_system"], "Outside")
            links.append((key, outside, "read", "inferred"))

    flow = Flow()
    main_bottom = _place_main(flow, nodes, links, failures)
    _place_control(flow, blueprint, movers, set(sinks))
    storage_top = main_bottom + SIZE["zone_gap"]
    storage_bottom = _place_storage(flow, blueprint, sinks, links, failures, storage_top)

    flow.zones = [
        (VIEW["texts"]["control_zone"], COLOURS["control_zone"], SIZE["control_top"], SIZE["control_height"]),
        (VIEW["texts"]["flow_zone"], COLOURS["flow_zone"], SIZE["flow_top"], main_bottom - SIZE["flow_top"]),
    ]
    if sinks:
        flow.zones.append((VIEW["texts"]["storage_zone"], COLOURS["storage_zone"], storage_top, storage_bottom - storage_top))
    flow.width = max(node.x + node.width for node in flow.cards.values()) + 56
    flow.height = (storage_bottom if sinks else main_bottom) + 70
    return flow


def _place_main(flow: Flow, nodes: dict[str, Node], links: list, failures: dict[str, str]) -> float:
    rank = {key: 0 for key, node in nodes.items() if node.kind != "failure"}
    for _ in rank:
        for source, target, _, _ in links:
            if source in rank and target in rank and rank[target] < len(rank):
                rank[target] = max(rank[target], rank[source] + 1)

    x = SIZE["margin"]
    row_y = SIZE["flow_top"] + 74
    lowest = row_y
    for column in sorted(set(rank.values())):
        members = sorted((key for key in rank if rank[key] == column), key=lambda key: nodes[key].name)
        width = max(SIZE["widths"][nodes[key].kind] for key in members)
        for index, key in enumerate(members):
            node = nodes[key]
            node.width, node.height = SIZE["widths"][node.kind], SIZE["heights"][node.kind]
            node.x = x
            node.y = row_y + index * 130 + (SIZE["heights"]["service"] - node.height) / 2
            flow.cards[key] = node
            lowest = max(lowest, node.y + node.height)
        x += width + SIZE["gap"]

    for number, (source, target, label, confidence) in enumerate(sorted(links, key=lambda item: rank[item[0]]), start=1):
        a, b = flow.cards[source], flow.cards[target]
        start, end = (a.x + a.width, a.middle), (b.x, b.middle)
        bend = end[0] - SIZE["gap"] / 2
        points = [start, end] if start[1] == end[1] else [start, (bend, start[1]), (bend, end[1]), end]
        note = "declared" if confidence == "declared" and not source.startswith("external_") else ""
        edge = Edge(source, target, "main", points, str(number), label, note)
        flow.routes.append((edge, points))

    for topic, service in failures.items():
        node, parent = nodes[topic], flow.cards[service]
        node.width, node.height = SIZE["widths"]["topic"], SIZE["heights"]["failure"]
        node.x, node.y = parent.centre - node.width / 2, parent.y + parent.height + 70
        flow.cards[topic] = node
        points = [(parent.centre, parent.y + parent.height), (parent.centre, node.y)]
        flow.routes.append((Edge(service, topic, "failure", points, label="on error"), points))
        lowest = max(lowest, node.y + node.height)
    return lowest + 46


def _place_control(flow: Flow, blueprint: Blueprint, movers: set[str], sinks: set[str]) -> None:
    """Services the flow asks for instructions, the services that configure them, and their databases."""
    components = blueprint.components
    calls = [r for r in blueprint.relationships if r.type in ("depends_on", "proxies_to", "routes_to")]
    y = SIZE["control_top"] + 48
    taken: list[float] = []
    for rel in calls:
        caller, callee = rel.source, rel.target
        if caller not in movers or callee not in components or components[callee].type in ("datastore", "topic"):
            continue
        if callee in movers or callee in sinks or callee in flow.cards:
            continue
        node = _service(components[callee])
        _size(node)
        node.x, node.y = flow.cards[caller].x, y
        flow.cards[callee] = node
        below = flow.cards[caller]
        points = [(node.centre, node.y + node.height), (node.centre, below.y)]
        protocol = rel.metadata.get("protocol", "")
        flow.routes.append((Edge(callee, caller, "side", points, label=f"configuration · {protocol}".strip(" ·")), points))

        left = node.x - SIZE["gap"]
        for other in calls:
            if other.target == callee and other.source not in movers | sinks and other.source not in flow.cards:
                user = _service(components[other.source])
                _size(user)
                user.x, user.y = left - user.width, y
                left = user.x - SIZE["gap"]
                flow.cards[user.id] = user
                points = [(user.x + user.width, user.middle), (node.x, node.middle)]
                flow.routes.append((Edge(user.id, callee, "side", points), points))
        right = node.x + node.width + SIZE["gap"]
        for other in calls:
            if other.source == callee and components.get(other.target) and components[other.target].type == "datastore":
                if components[other.target].technology in VIEW["brokers"] or other.target in flow.cards:
                    continue
                store = _service(components[other.target])
                _size(store)
                store.x, store.y = right, y
                right = store.x + store.width + SIZE["gap"]
                flow.cards[store.id] = store
                points = [(node.x + node.width, node.middle), (store.x, store.middle)]
                flow.routes.append((Edge(callee, store.id, "side", points), points))
        taken.append(node.x)


def _place_storage(flow: Flow, blueprint: Blueprint, sinks: list[str], links: list, failures: dict, top: float) -> float:
    """Consumers of every topic, their databases, and who reads those."""
    if not sinks:
        return top
    components = blueprint.components
    sink_id = sinks[0]
    movers = [node for node in flow.cards.values() if node.kind == "service" and node.y >= SIZE["flow_top"]]
    anchor = flow.cards[next(iter(failures.values()))] if failures else movers[-1]
    sink = _service(components[sink_id])
    _size(sink)
    sink.x, sink.y = anchor.x, top + 110
    flow.cards[sink_id] = sink

    feeding = [node for node in flow.cards.values() if node.kind in ("topic", "failure")]
    right_count = 0
    for node in sorted(feeding, key=lambda item: item.x):
        start = (node.centre, node.y + node.height)
        if node.centre < sink.x:
            points = [start, (node.centre, sink.middle), (sink.x, sink.middle)]
        elif node.centre <= sink.x + sink.width:
            points = [start, (node.centre, sink.y)]
        else:
            entry = sink.x + sink.width - 40 - right_count * 36
            turn = top + 52 - right_count * 12
            right_count += 1
            points = [start, (node.centre, turn), (entry, turn), (entry, sink.y)]
        step = "A" if not any(edge.step == "A" for edge, _ in flow.routes) else ""
        flow.routes.append((Edge(node.id, sink_id, "side", points, step, VIEW["texts"]["stored"] if step else ""), points))

    bottom = sink.y + sink.height
    stores = [
        r.target for r in blueprint.relationships
        if r.source == sink_id and r.type == "depends_on" and components[r.target].type == "datastore"
        and components[r.target].technology not in VIEW["brokers"] and r.target not in flow.cards
    ]
    if stores:
        store = _service(components[stores[0]])
        _size(store)
        store.x, store.y = sink.x + sink.width + SIZE["gap"], sink.y
        flow.cards[store.id] = store
        points = [(sink.x + sink.width, sink.middle), (store.x, store.middle)]
        flow.routes.append((Edge(sink_id, store.id, "side", points), points))
        readers = sorted({
            r.source for r in blueprint.relationships
            if r.target == store.id and r.type == "depends_on" and r.source not in flow.cards
        })
        for index, key in enumerate(readers):
            reader = _service(components[key])
            _size(reader)
            reader.x = store.x + store.width + SIZE["gap"]
            reader.y = top + 46 + index * (reader.height + 40)
            flow.cards[key] = reader
            turn = store.x + store.width + SIZE["gap"] / 2
            out = store.middle + (index - (len(readers) - 1) / 2) * 30
            points = [(store.x + store.width, out), (turn, out), (turn, reader.middle), (reader.x, reader.middle)]
            flow.routes.append((Edge(store.id, key, "side", points, "B" if index == 0 else ""), points))
            bottom = max(bottom, reader.y + reader.height)
    return bottom + 36


def _size(node: Node) -> None:
    node.width, node.height = SIZE["widths"][node.kind], SIZE["heights"][node.kind]


def _service(component: Component) -> Node:
    kind = "data" if component.type == "datastore" else "service"
    frameworks = component.metadata.get("frameworks", [])
    technology = VIEW["technology_names"].get(component.technology or "", "")
    if component.metadata.get("image_version"):
        technology = f"{technology} {component.metadata['image_version']}".strip()
    tech = " · ".join(dict.fromkeys(item for item in [technology, *frameworks] if item))
    apis = component.metadata.get("apis", [])
    role = component.metadata.get("description") or (apis[0] if apis else "")
    icon_key = "spring" if "Spring" in frameworks else component.technology or ""
    path = find_icon(icon_key)
    return Node(component.id, kind, component.name, role, tech, data_uri(path) if path else None)


def _topic(component: Component, kind: str = "topic", role: str = "") -> Node:
    path = find_icon("kafka")
    return Node(component.id, kind, component.name, component.metadata.get("description", role), icon=data_uri(path) if path else None)


def render_flow(blueprint: Blueprint) -> str:
    flow = build_flow(blueprint)
    out: list[str] = []
    out.append(_shape("heading", title=escape(blueprint.name), subtitle=escape(VIEW["texts"]["subtitle"])))
    for label, fill, y, height in flow.zones:
        out.append(_shape("zone", y=y, width=flow.width - 64, height=height, fill=fill, label_y=y + 30, label=escape(label.upper())))
    for edge, points in flow.routes:
        out.append(_path(edge, points))
    for node in flow.cards.values():
        out.append(_node(node))
    for edge, points in flow.routes:
        out.append(_annotation(edge, points))
    out.append(_key(flow))
    markers = "".join(_shape("marker", name=name, colour=COLOURS[name]) for name in ("main", "side", "failure", "write"))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{flow.width:.0f}" height="{flow.height:.0f}" '
        f'viewBox="0 0 {flow.width:.0f} {flow.height:.0f}" font-family="Inter, -apple-system, Helvetica, sans-serif">'
        f'{_shape("flow-defs", markers=markers)}<rect width="100%" height="100%" fill="#ffffff"/>' + "".join(out) + "</svg>"
    )


def _shape(shape: str, **values: object) -> str:
    template = Template((SHAPES / f"{shape}.svg").read_text(encoding="utf-8"))
    return template.substitute({key: f"{value:.0f}" if isinstance(value, float) else value for key, value in values.items()})


def _node(node: Node) -> str:
    image = ""
    if node.kind in ("topic", "failure"):
        if node.icon:
            image = f'<image x="{node.x + 20:.0f}" y="{node.y + 24:.0f}" width="22" height="22" href="{node.icon}"/>'
        colour = COLOURS["failure" if node.kind == "failure" else "topic"]
        return _shape("flow-topic", x=node.x, y=node.y, width=node.width, colour=colour,
                      fill="bad" if node.kind == "failure" else "pipe", cap_x=node.x + node.width - 24, cap_y=node.y + 36,
                      icon=image, name=escape(node.name), role=escape(node.role), left=node.x + 52,
                      name_y=node.y + 32, role_y=node.y + 51)
    if node.kind == "external":
        return _shape("flow-external", x=node.x, y=node.y, width=node.width, left=node.x + 74, glyph_x=node.x + 25, glyph_y=node.y + 35,
                      name=escape(node.name), role=escape(node.role), name_y=node.y + 36, role_y=node.y + 56, tech_y=node.y + 76)
    colour = COLOURS["data" if node.kind == "data" else "service"]
    if node.icon:
        image = f'<image x="{node.x + 24:.0f}" y="{node.y + 34:.0f}" width="28" height="28" href="{node.icon}"/>'
    return _shape("flow-card", x=node.x, y=node.y, width=node.width, colour=colour, icon=image, tile_x=node.x + 14, tile_y=node.y + 24,
                  left=node.x + 74, name=escape(node.name), role=escape(node.role[:26]), tech=escape(node.tech[:30]),
                  name_y=node.y + 36, role_y=node.y + 56, tech_y=node.y + 76)


def _path(edge: Edge, points: list[tuple[float, float]], radius: float = 14) -> str:
    """An orthogonal line with rounded corners."""
    d = f"M {points[0][0]:.0f} {points[0][1]:.0f}"
    for (ax, ay), (bx, by), (cx, cy) in zip(points, points[1:], points[2:]):
        before = min(radius, abs(bx - ax) + abs(by - ay))
        after = min(radius, abs(cx - bx) + abs(cy - by))
        px, py = bx - before * ((bx > ax) - (bx < ax)), by - before * ((by > ay) - (by < ay))
        qx, qy = bx + after * ((cx > bx) - (cx < bx)), by + after * ((cy > by) - (cy < by))
        d += f" L {px:.0f} {py:.0f} Q {bx:.0f} {by:.0f} {qx:.0f} {qy:.0f}"
    d += f" L {points[-1][0]:.0f} {points[-1][1]:.0f}"
    width = 3.5 if edge.style == "main" else 2.5 if edge.style == "failure" else 2
    return _shape("flow-line", d=d, colour=COLOURS[edge.style], width=width, marker=edge.style)


def _annotation(edge: Edge, points: list[tuple[float, float]]) -> str:
    """Step badge and label. They are drawn last so no line covers them."""
    if edge.style == "main":
        x, y = (points[-2][0] + points[-1][0]) / 2 - 3, points[-1][1]
        return _shape("flow-step", x=x, y=y, step_y=y + 4, step=edge.step, fill=COLOURS["main"], label=escape(edge.label),
                      label_x=x, label_y=y + 34, anchor="middle", note=escape(edge.note), note_y=y + 48)
    if edge.step:
        (x1, y1), (x2, y2) = (points[0], points[1]) if edge.step == "A" else (points[1], points[2])
        x, y = (x1 + x2) / 2, (y1 + y2) / 2
        return _shape("flow-step", x=x, y=y, step_y=y + 4, step=edge.step, fill=COLOURS["write"], label=escape(edge.label),
                      label_x=x - 24, label_y=y + 4, anchor="end", note="", note_y=y)
    if not edge.label:
        return ""
    x, y = points[0][0] + 12, (points[0][1] + points[-1][1]) / 2
    colour = COLOURS["failure" if edge.style == "failure" else "main"]
    return _shape("flow-note", x=x, y=y, colour=colour, label=escape(edge.label))


def _key(flow: Flow) -> str:
    y = flow.height - 28
    return _shape("flow-key", y=y, line_y=y - 5, box_y=y - 17, main=COLOURS["main"], side=COLOURS["side"],
                  failure=COLOURS["failure"], right=flow.width - 32)
