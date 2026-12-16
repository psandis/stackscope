"""Data flow view: how an event travels from the outside, through services and topics, into storage."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from string import Template
from types import SimpleNamespace

from ..config import DIAGRAM, STYLE
from ..icons import data_uri, find_icon
from ..model import Blueprint, Component
from ..model.vocabulary import COMPONENT, CONFIDENCE, EVIDENCE, LINK, NAME
from .paint import paint
from .routing import keep_clear
from .style import icon_data_uri, is_message_broker
from ..model.summary import summarised


VIEW = DIAGRAM["flow_view"]
SIZE = VIEW["layout"]
COLOURS = VIEW["colours"]
BOX = VIEW["box"]
FLOW = SimpleNamespace(**VIEW["words"])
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
    blueprint = summarised(blueprint)
    if len({item.metadata.get("project") for item in blueprint.components.values()} - {None}) > 1:
        raise ValueError("The flow view shows one system. Scan one project.")

    movers, sinks, nodes, links, failures = _gather(blueprint)
    flow = Flow()
    main_bottom = _place_main(flow, nodes, links, failures)
    _place_control(flow, blueprint, movers, set(sinks))
    storage_top = main_bottom + SIZE["zone_gap"]
    storage_bottom = _place_storage(flow, blueprint, sinks, failures, storage_top)

    # Without anything to control the flow, the control zone is left out and the rest moves up.
    flow_top = SIZE["flow_top"]
    controlled = any(node.y < flow_top for node in flow.cards.values())
    if not controlled:
        rise = flow_top - SIZE["control_top"]
        for node in flow.cards.values():
            node.y -= rise
        for _, points in flow.routes:
            points[:] = [(x, y - rise) for x, y in points]
        flow_top, main_bottom = flow_top - rise, main_bottom - rise
        storage_top, storage_bottom = storage_top - rise, storage_bottom - rise

    boxes = {key: {"x": node.x, "y": node.y, "width": node.width, "height": node.height} for key, node in flow.cards.items()}
    for _, points in flow.routes:
        points[:] = keep_clear(points, boxes, STYLE["routing"])

    flow.zones = [(VIEW["texts"]["flow_zone"], COLOURS["flow_zone"], flow_top, main_bottom - flow_top)]
    if controlled:
        flow.zones.insert(0, (VIEW["texts"]["control_zone"], COLOURS["control_zone"], SIZE["control_top"], SIZE["control_height"]))
    if sinks:
        flow.zones.append((VIEW["texts"]["storage_zone"], COLOURS["storage_zone"], storage_top, storage_bottom - storage_top))
    flow.width = max(SIZE["min_width"], max(node.x + node.width for node in flow.cards.values()) + SIZE["margin_right"])
    flow.height = (storage_bottom if sinks else main_bottom) + SIZE["bottom_space"]
    return flow


def _gather(blueprint: Blueprint):
    """What takes part in the flow: the services that move events, the sinks that read everything, the boxes and
    the links between them (source, target, label, confidence), and the topics that only collect failures."""
    components = blueprint.components
    texts = VIEW["texts"]
    topics = {key for key, item in components.items() if item.type == COMPONENT.topic}
    everything = {key for key in topics if components[key].name.startswith(NAME.pattern_topic)}
    publishes = [(r.source, r.target, r) for r in blueprint.relationships if r.type == LINK.writes]
    consumes = [(r.source, r.target, r) for r in blueprint.relationships if r.type == LINK.reads]
    sinks = sorted({service for topic, service, _ in consumes if topic in everything})
    runtime = [item["details"] for item in blueprint.evidence if item["kind"] == EVIDENCE.runtime_topic]

    named = topics - everything
    movers = {s for s, t, _ in publishes if t in named} | {s for t, s, _ in consumes if t in named}
    movers |= {item["component_id"] for item in runtime if item["direction"] == LINK.writes}
    movers -= set(sinks)
    if not movers:
        raise ValueError(texts["no_flow"])

    nodes: dict[str, Node] = {key: _service(components[key]) for key in movers}
    links: list[tuple[str, str, str, str]] = []  # source, target, label, confidence
    failures: dict[str, str] = {}
    consumed = {topic for topic, _, _ in consumes}

    for service, topic, rel in publishes:
        if service not in movers or topic not in named:
            continue
        name = components[topic].name.lower()
        if topic not in consumed and any(word in name for word in VIEW["failure_words"]):
            nodes[topic] = _topic(components[topic], FLOW.failure, texts["failure_role"])
            failures[topic] = service
        else:
            nodes[topic] = _topic(components[topic])
            links.append((service, topic, texts["publish"], rel.metadata.get("confidence", CONFIDENCE.found)))
    for topic, service, rel in consumes:
        if service in movers and topic in named:
            nodes.setdefault(topic, _topic(components[topic]))
            links.append((topic, service, texts["consume"], rel.metadata.get("confidence", CONFIDENCE.found)))
    for item in runtime:
        if item["direction"] != LINK.writes or item["component_id"] not in movers:
            continue
        key = f"{FLOW.destination_id}{item['component_id']}"
        path = find_icon(item.get("technology", ""))
        nodes[key] = Node(key, FLOW.topic, texts["destination"], texts["runtime_role"], icon=data_uri(path) if path else None)
        links.append((item["component_id"], key, texts["publish"], CONFIDENCE.found))

    # Outside callers and readers.
    for item in blueprint.evidence:
        if item["kind"] == EVIDENCE.declared_external and item["details"].get("to"):
            details = item["details"]
            target = next((key for key in movers if components[key].name == details["to"]), None)
            if target:
                key = f"{FLOW.external_id}{details['name']}"
                nodes[key] = Node(key, FLOW.external, details["name"], texts["any_system"], texts["outside"])
                links.append((key, target, details.get("label", ""), CONFIDENCE.declared))
    for key in [k for k, node in nodes.items() if node.kind == FLOW.topic]:
        # A topic that an own service reads together with all others has no unknown reader to draw.
        if sinks and key in components:
            continue
        if not any(source == key for source, _, _, _ in links) and any(target == key for _, target, _, _ in links):
            outside = f"{FLOW.reader_id}{key}"
            nodes[outside] = Node(outside, FLOW.external, texts["consumer"], texts["your_system"], texts["outside"])
            links.append((key, outside, texts["read"], CONFIDENCE.inferred))
    return movers, sinks, nodes, links, failures




def _place_main(flow: Flow, nodes: dict[str, Node], links: list, failures: dict[str, str]) -> float:
    rank = {key: 0 for key, node in nodes.items() if node.kind != FLOW.failure}
    for _ in rank:
        for source, target, _, _ in links:
            if source in rank and target in rank and rank[target] < len(rank):
                rank[target] = max(rank[target], rank[source] + 1)

    x = SIZE["margin"]
    row_y = SIZE["flow_top"] + SIZE["head"]
    lowest = row_y
    for column in sorted(set(rank.values())):
        members = sorted((key for key in rank if rank[key] == column), key=lambda key: nodes[key].name)
        width = max(SIZE["widths"][nodes[key].kind] for key in members)
        for index, key in enumerate(members):
            node = nodes[key]
            node.width, node.height = SIZE["widths"][node.kind], SIZE["heights"][node.kind]
            node.x = x
            node.y = row_y + index * SIZE["row_step"] + (SIZE["heights"][FLOW.service] - node.height) / 2
            flow.cards[key] = node
            lowest = max(lowest, node.y + node.height)
        x += width + SIZE["gap"]

    for number, (source, target, label, confidence) in enumerate(sorted(links, key=lambda item: rank[item[0]]), start=1):
        a, b = flow.cards[source], flow.cards[target]
        start, end = (a.x + a.width, a.middle), (b.x, b.middle)
        bend = end[0] - SIZE["gap"] / 2
        points = [start, end] if start[1] == end[1] else [start, (bend, start[1]), (bend, end[1]), end]
        note = VIEW["texts"]["declared"] if confidence == CONFIDENCE.declared and not source.startswith(FLOW.external_id) else ""
        edge = Edge(source, target, FLOW.main, points, str(number), label, note)
        flow.routes.append((edge, points))

    for topic, service in failures.items():
        node, parent = nodes[topic], flow.cards[service]
        node.width, node.height = SIZE["widths"][FLOW.topic], SIZE["heights"][FLOW.failure]
        # Below everything already in the publisher's column, not just below the publisher.
        column = _column(flow, parent)
        lowest_in_column = max(item.y + item.height for item in column)
        node.x, node.y = parent.centre - node.width / 2, lowest_in_column + SIZE["failure_gap"]
        flow.cards[topic] = node
        bottom = parent.y + parent.height
        if lowest_in_column > bottom:
            lane = max(item.x + item.width for item in column) + SIZE["lane"]
            points = [(parent.centre, bottom), (parent.centre, bottom + SIZE["step_out"]), (lane, bottom + SIZE["step_out"]),
                      (lane, node.middle), (node.x + node.width, node.middle)]
        else:
            points = [(parent.centre, bottom), (parent.centre, node.y)]
        flow.routes.append((Edge(service, topic, FLOW.failure, points, label=VIEW["texts"]["on_error"]), points))
        lowest = max(lowest, node.y + node.height)
    return lowest + SIZE["after_main"]


def _place_control(flow: Flow, blueprint: Blueprint, movers: set[str], sinks: set[str]) -> None:
    """Services the flow asks for instructions, the services that configure them, and their databases."""
    components = blueprint.components
    calls = [r for r in blueprint.relationships if r.type in (LINK.depends_on, LINK.proxies_to, LINK.routes_to)]
    y = SIZE["control_top"] + SIZE["control_inset"]
    for rel in calls:
        caller, callee = rel.source, rel.target
        if caller not in movers or callee not in components or components[callee].type in (COMPONENT.datastore, COMPONENT.topic):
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
        flow.routes.append((Edge(callee, caller, FLOW.side, points, label=f"{VIEW['texts']['configuration']} · {protocol}".strip(" ·")), points))

        left = node.x - SIZE["gap"]
        for other in calls:
            if other.target == callee and other.source not in movers | sinks and other.source not in flow.cards:
                user = _service(components[other.source])
                _size(user)
                user.x, user.y = left - user.width, y
                left = user.x - SIZE["gap"]
                flow.cards[user.id] = user
                points = [(user.x + user.width, user.middle), (node.x, node.middle)]
                flow.routes.append((Edge(user.id, callee, FLOW.side, points), points))
        right = node.x + node.width + SIZE["gap"]
        for other in calls:
            if other.source == callee and components.get(other.target) and components[other.target].type == COMPONENT.datastore:
                if is_message_broker(components[other.target]) or other.target in flow.cards:
                    continue
                store = _service(components[other.target])
                _size(store)
                store.x, store.y = right, y
                right = store.x + store.width + SIZE["gap"]
                flow.cards[store.id] = store
                points = [(node.x + node.width, node.middle), (store.x, store.middle)]
                flow.routes.append((Edge(callee, store.id, FLOW.side, points), points))


def _place_storage(flow: Flow, blueprint: Blueprint, sinks: list[str], failures: dict, top: float) -> float:
    """Consumers of topic patterns, their databases, and who reads those."""
    if not sinks:
        return top
    components = blueprint.components
    sink_id = sinks[0]
    movers = [node for node in flow.cards.values() if node.kind == FLOW.service and node.y >= SIZE["flow_top"]]
    anchor = flow.cards[next(iter(failures.values()))] if failures else movers[-1]
    sink = _service(components[sink_id])
    _size(sink)
    sink.x, sink.y = anchor.x, top + SIZE["sink_drop"]
    flow.cards[sink_id] = sink

    patterns = [
        components[rel.source].name.removeprefix(NAME.pattern_topic)
        for rel in blueprint.relationships
        if rel.type == LINK.reads and rel.target == sink_id
        and components[rel.source].name.startswith(NAME.pattern_topic)
    ]
    feeding = [
        node for node in flow.cards.values()
        if node.id in components and node.kind in (FLOW.topic, FLOW.failure)
        and any(_matches_topic(pattern, components[node.id].name) for pattern in patterns)
    ]
    right_count = 0
    for node in sorted(feeding, key=lambda item: item.x):
        start = (node.centre, node.y + node.height)
        head, x = [start], node.centre
        column = [item for item in _column(flow, node) if item.id != sink_id]
        if any(item.y > node.y for item in column):
            # Something is below: step aside and go down beside the column.
            x = max(item.x + item.width for item in column) + SIZE["lane"]
            head = [start, (node.centre, start[1] + SIZE["step_out"]), (x, start[1] + SIZE["step_out"])]
        if x < sink.x:
            points = [*head, (x, sink.middle), (sink.x, sink.middle)]
        elif x <= sink.x + sink.width:
            points = [*head, (x, sink.y)]
        else:
            entry = sink.x + sink.width - SIZE["entry_inset"] - right_count * SIZE["entry_step"]
            turn = top + SIZE["turn_drop"] - right_count * SIZE["turn_step"]
            right_count += 1
            points = [*head, (x, turn), (entry, turn), (entry, sink.y)]
        step = FLOW.stored_step if not any(edge.step == FLOW.stored_step for edge, _ in flow.routes) else ""
        flow.routes.append((Edge(node.id, sink_id, FLOW.side, points, step, VIEW["texts"]["stored"] if step else ""), points))

    bottom = sink.y + sink.height
    stores = [
        r.target for r in blueprint.relationships
        if r.source == sink_id and r.type == LINK.depends_on and components[r.target].type == COMPONENT.datastore
        and not is_message_broker(components[r.target]) and r.target not in flow.cards
    ]
    if stores:
        store = _service(components[stores[0]])
        _size(store)
        store.x, store.y = sink.x + sink.width + SIZE["gap"], sink.y
        flow.cards[store.id] = store
        points = [(sink.x + sink.width, sink.middle), (store.x, store.middle)]
        flow.routes.append((Edge(sink_id, store.id, FLOW.side, points), points))
        readers = sorted({
            r.source for r in blueprint.relationships
            if r.target == store.id and r.type == LINK.depends_on and r.source not in flow.cards
        })
        for index, key in enumerate(readers):
            reader = _service(components[key])
            _size(reader)
            reader.x = store.x + store.width + SIZE["gap"]
            reader.y = top + SIZE["reader_drop"] + index * (reader.height + SIZE["reader_gap"])
            flow.cards[key] = reader
            turn = store.x + store.width + SIZE["gap"] / 2
            out = store.middle + (index - (len(readers) - 1) / 2) * SIZE["reader_fan"]
            points = [(store.x + store.width, out), (turn, out), (turn, reader.middle), (reader.x, reader.middle)]
            flow.routes.append((Edge(store.id, key, FLOW.side, points, FLOW.readers_step if index == 0 else ""), points))
            bottom = max(bottom, reader.y + reader.height)
    return bottom + SIZE["after_storage"]


def _column(flow: Flow, node: Node) -> list[Node]:
    """The boxes that share horizontal space with this one, itself included."""
    return [item for item in flow.cards.values() if item.x < node.x + node.width and item.x + item.width > node.x]


def _size(node: Node) -> None:
    node.width, node.height = SIZE["widths"][node.kind], SIZE["heights"][node.kind]


def _service(component: Component) -> Node:
    kind = FLOW.data if component.type == COMPONENT.datastore else FLOW.service
    frameworks = component.metadata.get("frameworks", [])
    technology = component.metadata.get("title") or VIEW["technology_names"].get(component.technology or "", component.technology or "")
    if component.metadata.get("image_version"):
        technology = f"{technology} {component.metadata['image_version']}".strip()
    tech = " · ".join(dict.fromkeys(item for item in [technology, *frameworks] if item))
    apis = component.metadata.get("apis", [])
    role = component.metadata.get("description") or (apis[0] if apis else "")
    return Node(component.id, kind, component.name, role, tech, icon_data_uri(component))


def _topic(component: Component, kind: str = FLOW.topic, role: str = "") -> Node:
    return Node(component.id, kind, component.name, component.metadata.get("description", role), icon=icon_data_uri(component))


def _matches_topic(pattern: str, name: str) -> bool:
    try:
        return re.fullmatch(pattern, name) is not None
    except re.error:
        return False


def render_flow(blueprint: Blueprint) -> str:
    flow = build_flow(blueprint)
    out: list[str] = []
    out.append(_shape("heading", title=escape(blueprint.name), subtitle=escape(VIEW["texts"]["subtitle"])))
    for label, fill, y, height in flow.zones:
        out.append(_shape("zone", y=y, width=flow.width - BOX["zone"]["inset"], height=height, fill=fill, label_y=y + BOX["zone"]["label_y"], label=escape(label.upper())))
    for edge, points in flow.routes:
        out.append(_path(edge, points))
    for node in flow.cards.values():
        out.append(_node(node))
    for edge, points in flow.routes:
        out.append(_annotation(edge, points))
    out.append(_key(flow))
    markers = "".join(_shape("marker", name=name, colour=COLOURS[name]) for name in (FLOW.main, FLOW.side, FLOW.failure, FLOW.write))
    return paint(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{flow.width:.0f}" height="{flow.height:.0f}" '
        f'viewBox="0 0 {flow.width:.0f} {flow.height:.0f}" font-family="{BOX["font"]}">'
        f'{_shape("flow-defs", markers=markers)}<rect width="100%" height="100%" fill="§surface§"/>' + "".join(out) + "</svg>",
        DIAGRAM["palette"],
    )


def _shape(shape: str, **values: object) -> str:
    template = Template((SHAPES / f"{shape}.svg").read_text(encoding="utf-8"))
    return template.substitute({key: f"{value:.0f}" if isinstance(value, float) else value for key, value in values.items()})


def _node(node: Node) -> str:
    image = ""
    if node.kind in (FLOW.topic, FLOW.failure):
        at = BOX["topic"]
        if node.icon:
            image = f'<image x="{node.x + at["icon_x"]:.0f}" y="{node.y + at["icon_y"]:.0f}" width="{at["icon"]}" height="{at["icon"]}" href="{node.icon}"/>'
        colour = COLOURS[FLOW.failure if node.kind == FLOW.failure else FLOW.topic]
        return _shape("flow-topic", x=node.x, y=node.y, width=node.width, colour=colour,
                      fill=BOX["topic"]["failure_fill"] if node.kind == FLOW.failure else BOX["topic"]["fill"], cap_x=node.x + node.width - at["cap_right"], cap_y=node.y + at["cap_y"],
                      icon=image, name=escape(node.name), role=escape(node.role), left=node.x + at["text_x"],
                      name_y=node.y + at["name_y"], role_y=node.y + at["role_y"])
    if node.kind == FLOW.external:
        at = BOX[FLOW.external]
        return _shape("flow-external", x=node.x, y=node.y, width=node.width, left=node.x + at["text_x"], glyph_x=node.x + at["glyph_x"],
                      glyph_y=node.y + at["glyph_y"], name=escape(node.name), role=escape(node.role), name_y=node.y + at["name_y"],
                      role_y=node.y + at["role_y"], tech_y=node.y + at["tech_y"])
    at = BOX["card"]
    colour = COLOURS[FLOW.data if node.kind == FLOW.data else FLOW.service]
    if node.icon:
        image = f'<image x="{node.x + at["icon_x"]:.0f}" y="{node.y + at["icon_y"]:.0f}" width="{at["icon"]}" height="{at["icon"]}" href="{node.icon}"/>'
    return _shape("flow-card", x=node.x, y=node.y, width=node.width, colour=colour, icon=image, tile_x=node.x + at["tile_x"],
                  tile_y=node.y + at["tile_y"], left=node.x + at["text_x"], name=escape(node.name), role=escape(node.role[:at["role_chars"]]),
                  tech=escape(node.tech[:at["tech_chars"]]), name_y=node.y + at["name_y"], role_y=node.y + at["role_y"], tech_y=node.y + at["tech_y"])


def _path(edge: Edge, points: list[tuple[float, float]]) -> str:
    """An orthogonal line with rounded corners."""
    radius = BOX["line"]["radius"]
    d = f"M {points[0][0]:.0f} {points[0][1]:.0f}"
    for (ax, ay), (bx, by), (cx, cy) in zip(points, points[1:], points[2:]):
        before = min(radius, abs(bx - ax) + abs(by - ay))
        after = min(radius, abs(cx - bx) + abs(cy - by))
        px, py = bx - before * ((bx > ax) - (bx < ax)), by - before * ((by > ay) - (by < ay))
        qx, qy = bx + after * ((cx > bx) - (cx < bx)), by + after * ((cy > by) - (cy < by))
        d += f" L {px:.0f} {py:.0f} Q {bx:.0f} {by:.0f} {qx:.0f} {qy:.0f}"
    d += f" L {points[-1][0]:.0f} {points[-1][1]:.0f}"
    width = BOX["line"].get(edge.style, BOX["line"]["other"])
    return _shape("flow-line", d=d, colour=COLOURS[edge.style], width=width, marker=edge.style)


def _annotation(edge: Edge, points: list[tuple[float, float]]) -> str:
    """Step badge and label. They are drawn last so no line covers them."""
    step = BOX["step"]
    if edge.style == FLOW.main:
        x, y = (points[-2][0] + points[-1][0]) / 2 - step["nudge"], points[-1][1]
        return _shape("flow-step", x=x, y=y, step_y=y + step["baseline"], step=edge.step, fill=COLOURS[FLOW.main], label=escape(edge.label),
                      label_x=x, label_y=y + step["label_drop"], anchor="middle", note=escape(edge.note), note_y=y + step["note_drop"])
    vertical = max(
        (pair for pair in zip(points, points[1:]) if pair[0][0] == pair[1][0]),
        key=lambda pair: abs(pair[1][1] - pair[0][1]), default=(points[0], points[-1]))
    if edge.step == FLOW.stored_step:
        # Near the end of the line, below the title of the zone it runs into.
        down = [pair for pair in zip(points, points[1:]) if pair[0][0] == pair[1][0]][-1]
        x, y = down[1][0], max(down[0][1], down[1][1]) - SIZE["stored_badge_rise"]
        return _shape("flow-step", x=x, y=y, step_y=y + step["baseline"], step=edge.step, fill=COLOURS[FLOW.write], label=escape(edge.label),
                      label_x=x + step["label_gap"], label_y=y + step["baseline"], anchor="start", note="", note_y=y)
    if edge.step:
        (x1, y1), (x2, y2) = points[1], points[2]
        x, y = (x1 + x2) / 2, (y1 + y2) / 2
        return _shape("flow-step", x=x, y=y, step_y=y + step["baseline"], step=edge.step, fill=COLOURS[FLOW.write], label=escape(edge.label),
                      label_x=x - step["label_gap"], label_y=y + step["baseline"], anchor="end", note="", note_y=y)
    if not edge.label:
        return ""
    # Beside the lower end of the longest vertical part, clear of the step labels higher up.
    (x, top), (_, bottom) = vertical
    colour = COLOURS[FLOW.failure if edge.style == FLOW.failure else FLOW.main]
    return _shape("flow-note", x=x + step["note_x"], y=max(top, bottom) - SIZE["note_rise"], colour=colour, label=escape(edge.label))


def _key(flow: Flow) -> str:
    y = flow.height - SIZE["key_rise"]
    return _shape("flow-key", y=y, line_y=y - BOX["key"]["line_rise"], box_y=y - BOX["key"]["box_rise"], note_y=y + SIZE["key_line"], main=COLOURS["main"], side=COLOURS["side"],
                  failure=COLOURS["failure"])
