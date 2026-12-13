"""System view: one system, its data stores, external services and cloud resources."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from html import escape
from pathlib import Path
from string import Template

from .. import __version__
from ..config import DIAGRAM
from ..icons import data_uri, find_icon
from ..model import Blueprint, Component
from .layout import place
from .style import component_display_name, icon_data_uri


VIEW = DIAGRAM["system_view"]
SIZE = VIEW["layout"]
CARD_WIDTH, CARD_HEIGHT, MARGIN, TOP = SIZE["card_width"], SIZE["card_height"], SIZE["margin"], SIZE["top"]
SHAPES = Path(__file__).resolve().parents[1] / "templates" / "shapes"
INK, MUTED, FAINT, LINE = "#1f2933", "#52606d", "#7b8794", "#3e4c59"


@dataclass
class Card:
    id: str
    category: str
    title: str
    name: str
    technology: str
    description: str
    source: str
    notes: list[str] = field(default_factory=list)
    inferred: bool = False
    icon: str | None = None
    row: int = 1
    x: float = 0
    y: float = 0
    width: float = 0
    height: float = 0
    bus: bool = False


@dataclass
class Link:
    source: str
    target: str
    verb: str
    detail: str
    inferred: bool


@dataclass
class Label:
    x: float
    y: float
    width: float
    height: float
    verb: str
    detail: str


@dataclass
class Drawing:
    """Geometry of one system view, so that it can be checked as well as drawn."""

    cards: dict[str, Card]
    routes: list[tuple[Link, list[tuple[float, float]]]]
    labels: list[Label]
    system: tuple[float, float, float, float]
    cloud: Component | None
    resources: list[Component]
    cloud_box: tuple[float, float, float, float] | None
    width: float
    height: float


def build_system(blueprint: Blueprint) -> Drawing:
    projects = {component.metadata.get("project") for component in blueprint.components.values()} - {None}
    if len(projects) > 1:
        raise ValueError(f"The system view shows one system, but {len(projects)} projects were found. Scan one project.")

    cards, cloud, resources = _cards(blueprint)
    links = _links(blueprint, cards)
    actor = _actor(blueprint, cards, links)
    inside = [card for card in cards.values() if card.category != "external" and card is not actor]
    external = [card for card in cards.values() if card.category == "external"]
    inner_ids = {card.id for card in inside}
    internal = [link for link in links if link.source in inner_ids and link.target in inner_ids]

    bus = _bus(blueprint, inner_ids, internal)
    placement = place(
        [card.id for card in inside],
        [(link.source, link.target) for link in internal],
        last={card.id for card in inside if card.category == "data"},
        first={card.id for card in inside if card.row == 0},
        size=SIZE,
        bus=bus,
    )
    padding = SIZE["padding"]
    system_x = MARGIN
    system_y = TOP + (CARD_HEIGHT + 100 if actor else 0)
    system_width = max(placement.width + 2 * padding, CARD_WIDTH + 2 * padding)
    system_height = 56 + placement.height + padding + 40
    offset_x = system_x + (system_width - placement.width) / 2
    offset_y = system_y + 56
    for card in cards.values():
        card.width, card.height = CARD_WIDTH, CARD_HEIGHT
    for card in inside:
        x, y = placement.positions[card.id]
        card.x, card.y = x + offset_x, y + offset_y
        if card.id == bus:
            card.bus, card.width, card.height = True, placement.width, SIZE["bus_height"]
    routes = [
        (link, [(x + offset_x, y + offset_y) for x, y in placement.routes[(link.source, link.target)]])
        for link in internal
    ]

    side_x = system_x + system_width + SIZE["side_gap"]
    for index, card in enumerate(external):
        card.x, card.y = side_x, offset_y + index * (CARD_HEIGHT + 40)
    if actor:
        entry = cards[next(link.target for link in links if link.source == actor.id)]
        actor.x, actor.y = entry.x, TOP
        link = next(link for link in links if link.source == actor.id)
        x = entry.x + CARD_WIDTH / 2
        routes.append((link, [(x, actor.y + CARD_HEIGHT), (x, entry.y)]))

    lane = 0
    for link in links:
        if cards[link.target].category != "external" or link.source not in inner_ids:
            continue
        source, target = cards[link.source], cards[link.target]
        turn = system_x + system_width + 24 + lane * 14
        lane += 1
        end = (target.x, target.y + CARD_HEIGHT / 2)
        rightmost = not any(other.y == source.y and other.x > source.x for other in inside)
        if rightmost:
            start = (source.x + CARD_WIDTH, source.y + CARD_HEIGHT / 2)
            points = [start, (turn, start[1]), (turn, end[1]), end]
        else:
            below = source.y + CARD_HEIGHT + 20 + lane * 6
            start = (source.x + CARD_WIDTH - 30, source.y + CARD_HEIGHT)
            points = [start, (start[0], below), (turn, below), (turn, end[1]), end]
        routes.append((link, points))

    incoming: dict[str, list[tuple[Link, list[tuple[float, float]]]]] = {}
    for link, points in routes:
        if cards[link.target].bus:
            continue  # the bus names the protocol and port once, on itself
        incoming.setdefault(link.target, []).append((link, points))
    labels: list[Label] = []
    for key, group in incoming.items():
        target = cards[key]
        # One label per target. Different verbs are all named, none is dropped.
        verb = " / ".join(dict.fromkeys(link.verb for link, _ in group))
        detail = " / ".join(dict.fromkeys(link.detail for link, _ in group if link.detail))
        width = max(len(verb) * 7.4, len(detail) * 6.8) + 14
        if target.category == "external":
            centre, middle = target.x - width / 2 - 14, target.y + CARD_HEIGHT / 2
        elif group[0][0].source == "actor":
            centre, middle = group[0][1][-1][0], system_y - 30
        else:
            centre, middle = group[0][1][-1][0], target.y - 34
        labels.append(Label(centre - width / 2, middle - 18, width, 36, verb, detail))

    cloud_box = None
    if cloud:
        cloud_y = max([system_y] + [card.y + CARD_HEIGHT + 40 for card in external])
        cloud_box = (side_x, cloud_y, CARD_WIDTH + 70, 84 + 76 * len(resources))
    right = max([system_x + system_width] + [card.x + CARD_WIDTH for card in external] + ([side_x + CARD_WIDTH + 70] if cloud else []))
    bottom = max(system_y + system_height, cloud_box[1] + cloud_box[3] if cloud_box else 0)
    return Drawing(
        cards=cards,
        routes=routes,
        labels=labels,
        system=(system_x, system_y, system_width, system_height),
        cloud=cloud,
        resources=resources,
        cloud_box=cloud_box,
        width=max(right + MARGIN, 1100),
        height=bottom + 200,
    )


def render_system(blueprint: Blueprint) -> str:
    drawing = build_system(blueprint)
    out: list[str] = []
    _text(out, MARGIN, 54, f"{blueprint.name}: system view", 30, 700)
    _text(out, MARGIN, 80, "Services, data stores and external services of one system. Built from repository files.", 15, fill=MUTED)
    x, y, width, height = drawing.system
    out.append(_shape("group", x=x, y=y, width=width, height=height, fill="#f7f9fb", stroke="#8292a3",
                      label_x=x + 22, label_y=y + 28, label_colour=LINE, label=escape(f"{blueprint.name}  [System]")))

    for link, points in drawing.routes:
        path = "M " + " L ".join(f"{px:.0f} {py:.0f}" for px, py in points)
        dash = ' stroke-dasharray="6 5"' if link.inferred else ""
        out.append(f'<path d="{path}" fill="none" stroke="{LINE}" stroke-width="1.8" marker-end="url(#arrow)"{dash}/>')
    for card in drawing.cards.values():
        if card.bus:
            _draw_bus(out, card, [link for link, _ in drawing.routes if link.target == card.id])
        else:
            _draw_card(out, card)
    for label in drawing.labels:
        centre = label.x + label.width / 2
        out.append(_shape("link-label", x=label.x, y=label.y, width=label.width, height=label.height, centre=centre,
                          verb=escape(label.verb), detail=escape(label.detail),
                          verb_y=label.y + (15 if label.detail else 23), detail_y=label.y + 31))
    if drawing.cloud and drawing.cloud_box:
        _draw_cloud(out, drawing.cloud, drawing.resources, drawing.cloud_box)
    _draw_key(out, drawing.cards, bool(drawing.cloud), drawing.height - 160, drawing.width)

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{drawing.width:.0f}" height="{drawing.height:.0f}" '
        f'viewBox="0 0 {drawing.width:.0f} {drawing.height:.0f}" font-family="Helvetica, Arial, sans-serif">'
        '<defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto" markerUnits="userSpaceOnUse">'
        f'<path d="M0 0 L10 5 L0 10 z" fill="{LINE}"/></marker></defs>'
        f'<rect width="100%" height="100%" fill="#ffffff"/>' + "".join(out) + "</svg>"
    )


def _shape(shape: str, **values: object) -> str:
    template = Template((SHAPES / f"{shape}.svg").read_text(encoding="utf-8"))
    return template.substitute({key: f"{value:.0f}" if isinstance(value, float) else value for key, value in values.items()})


def _bus(blueprint: Blueprint, inner: set[str], links: list[Link]) -> str | None:
    """The message broker with most clients, if it is busy enough to be drawn as a bus."""
    spec = VIEW["bus"]
    candidates = []
    for key in inner:
        if blueprint.components[key].technology not in spec["technologies"] or any(link.source == key for link in links):
            continue
        clients = sum(link.target == key for link in links)
        if clients >= spec["min_clients"]:
            candidates.append((clients, key))
    return max(candidates)[1] if candidates else None


def _cards(blueprint: Blueprint) -> tuple[dict[str, Card], Component | None, list[Component]]:
    components = blueprint.components
    cloud = next((item for item in components.values() if item.type == "cloud"), None)
    hosted = {rel.source for rel in blueprint.relationships if rel.type == "hosted_on"}
    resources = sorted((components[key] for key in hosted if key in components), key=lambda item: item.id)
    annotations: dict[str, list[str]] = {}
    absorbed: set[str] = set()
    for rel in blueprint.relationships:
        if rel.type in VIEW["annotation_relationships"] and rel.source in components:
            annotations.setdefault(rel.target, []).append(f"behind Service {components[rel.source].name}")
            absorbed.add(rel.source)

    cards: dict[str, Card] = {}
    for component in sorted(components.values(), key=lambda item: item.id):
        kind = VIEW["kinds"].get(component.type)
        if kind is None or component.type in VIEW["hidden_types"] or component.id in hosted | absorbed:
            continue
        kind = {**kind, **VIEW["technology_kinds"].get(component.technology or "", {})}
        notes = annotations.get(component.id, [])
        if "kubernetes" in component.tags:
            notes = ["Runs as a Kubernetes workload", *notes]
        cards[component.id] = Card(
            id=component.id,
            category=kind["category"],
            title=kind["title"],
            name=VIEW["known_services"].get(component.name, {}).get("name", component.name),
            technology=VIEW["known_services"].get(component.name, {}).get("technology") or _technology(component),
            description=kind["description"],
            source=_source(component),
            notes=notes,
            inferred=kind["category"] == "external",
            row=kind["row"],
            icon=_icon(component),
        )
    return cards, cloud, resources


def _icon(component: Component) -> str | None:
    # Services known only by name, such as stripe, have the name as their technology.
    path = find_icon(component.technology or "")
    return data_uri(path) if path else icon_data_uri(component)


def _technology(component: Component) -> str:
    name = VIEW["technology_names"].get(component.technology or "", "")
    if component.metadata.get("image_version"):
        name = f"{name} {component.metadata['image_version']}".strip()
    return ", ".join([item for item in [name, *component.metadata.get("frameworks", [])] if item])


def _source(component: Component) -> str:
    sources = component.metadata.get("sources") or ([component.source_path] if component.source_path else [])
    shown = ", ".join(sources[:2])
    return shown + (f"  +{len(sources) - 2}" if len(sources) > 2 else "")


def _links(blueprint: Blueprint, cards: dict[str, Card]) -> list[Link]:
    links: dict[tuple[str, str], Link] = {}
    # A proxy rule says more than a plain dependency between the same two services.
    for rel in sorted(blueprint.relationships, key=lambda item: item.type not in ("proxies_to", "routes_to")):
        if rel.source not in cards or rel.target not in cards or rel.type not in VIEW["verbs"]:
            continue
        target = blueprint.components[rel.target].name
        protocol = rel.metadata.get("protocol") or VIEW["known_services"].get(target, {}).get("protocol")
        port = rel.metadata.get("port")
        detail = f"{protocol or ''} {f':{port}' if port else ''}".strip()
        verb = VIEW["verbs"][rel.type]
        if rel.type == "depends_on":
            verb = VIEW["protocol_verbs"].get(protocol or "", verb)
        link = Link(rel.source, rel.target, verb, detail, rel.metadata.get("confidence") == "inferred")
        # The same pair found twice (upstream and proxy_pass) is one connection.
        links.setdefault((rel.source, rel.target), link)
    return list(links.values())


def _actor(blueprint: Blueprint, cards: dict[str, Card], links: list[Link]) -> Card | None:
    targets = {link.target for link in links}
    for key, card in cards.items():
        ports = blueprint.components[key].metadata.get("ports") or []
        if blueprint.components[key].type != "gateway" or key in targets or not ports:
            continue
        spec = VIEW["actor"]
        actor = Card("actor", "actor", spec["title"], spec["name"], spec["technology"], spec["description"], "inferred from the gateway port", inferred=True)
        cards[actor.id] = actor
        protocol = "HTTPS" if ports[0] == 443 else "HTTP"
        links.append(Link(actor.id, key, spec["verb"], f"{protocol} :{ports[0]}", True))
        return actor
    return None


def _draw_card(out: list[str], card: Card) -> None:
    colour = VIEW["categories"][card.category]["colour"]
    x, y, left = card.x, card.y, card.x + 20
    icon = f'<image x="{x + CARD_WIDTH - 56:.0f}" y="{y + 16:.0f}" width="40" height="40" href="{card.icon}"/>' if card.icon else ""
    notes = "".join(
        f'<text x="{left:.0f}" y="{y + 112 + index * 17:.0f}" font-size="12" fill="{MUTED}">{escape(_clip(note, 46))}</text>'
        for index, note in enumerate(card.notes[:2])
    )
    out.append(_shape(
        "card", x=x, y=y, width=CARD_WIDTH, height=CARD_HEIGHT, border=FAINT if card.inferred else colour,
        dash="6 5" if card.inferred else "none", colour=colour, bar_y=y + 12, bar_height=CARD_HEIGHT - 24,
        icon=icon, left=left, title=escape(card.title.upper()), title_y=y + 24,
        name=escape(_clip(card.name, 26)), name_y=y + 48,
        technology=escape(_clip(card.technology, 42)), technology_y=y + 68,
        description=escape(_clip(card.description, 42)), description_y=y + 92,
        notes=notes, source=escape(_clip(card.source, 42)), source_y=y + CARD_HEIGHT - 12,
    ))


def _draw_bus(out: list[str], card: Card, links: list[Link]) -> None:
    colour = VIEW["categories"][card.category]["colour"]
    icon = f'<image x="{card.x + 18:.0f}" y="{card.y + 16:.0f}" width="40" height="40" href="{card.icon}"/>' if card.icon else ""
    details = " / ".join(dict.fromkeys(link.detail for link in links if link.detail))
    out.append(_shape(
        "bus", x=card.x, y=card.y, width=card.width, height=card.height, colour=colour, icon=icon,
        left=card.x + 72, right=card.x + card.width - 18, title=escape(card.title.upper()), title_y=card.y + 28,
        name=escape(f"{card.name}  ·  {card.technology}"), name_y=card.y + 52,
        summary=escape(f"{len(links)} services connect here: {details}"), source=escape(card.source),
    ))


def _draw_cloud(out: list[str], cloud: Component, resources: list[Component], box: tuple[float, float, float, float]) -> None:
    x, y, width, height = box
    colour = VIEW["categories"]["cloud"]["colour"]
    region = cloud.metadata.get("region")
    out.append(_shape("group", x=x, y=y, width=width, height=height, fill="#fffaf3", stroke=colour, label_x=x + 22,
                      label_y=y + 28, label_colour=colour, label=escape(f"{cloud.name}{f', {region}' if region else ''}  [Cloud]")))
    for index, resource in enumerate(resources):
        top = y + 46 + index * 76
        uri = _icon(resource)
        icon = f'<image x="{x + 34:.0f}" y="{top + 10:.0f}" width="44" height="44" href="{uri}"/>' if uri else ""
        out.append(_shape("resource", x=x + 22, y=top, width=width - 44, icon=icon, left=x + 92,
                          name=escape(_clip(resource.metadata.get("resource_name", resource.name), 30)), name_y=top + 24,
                          kind=escape(component_display_name(resource)), kind_y=top + 42,
                          source=escape(_source(resource)), source_y=top + 57))
    _text(out, x + 22, y + height - 14, "No connection from an application was found.", 12, fill=MUTED)


def _draw_key(out: list[str], cards: dict[str, Card], has_cloud: bool, y: float, width: float) -> None:
    used = {card.category for card in cards.values()} | ({"cloud"} if has_cloud else set())
    _rect(out, MARGIN, y, 900, 112)
    _text(out, MARGIN + 20, y + 28, "Key", 14, 700)
    x = MARGIN + 20
    for name, category in VIEW["categories"].items():
        if name in used:
            out.append(f'<rect x="{x}" y="{y + 42}" width="16" height="16" rx="3" fill="{category["colour"]}"/>')
            _text(out, x + 24, y + 55, category["label"], 13)
            x += 60 + len(category["label"]) * 7
    for offset, dash, label in ((20, "", "Found in configuration"), (250, ' stroke-dasharray="6 5"', "Inferred, please confirm")):
        start = MARGIN + offset
        out.append(f'<path d="M {start} {y + 80} L {start + 56} {y + 80}" stroke="{LINE}" stroke-width="1.8" marker-end="url(#arrow)"{dash}/>')
        _text(out, start + 68, y + 85, label, 13)
    _text(out, MARGIN + 510, y + 85, "Arrow: from caller to dependency.", 13)
    _text(out, MARGIN + 20, y + 104, "Grey text under an element: the file and line it came from.", 12, fill=MUTED)
    _text(out, width - MARGIN, y + 140, f"stackscope {__version__} · {date.today().isoformat()} · delivery pipeline and libraries not shown", 12, fill=FAINT, anchor="end")


def _rect(out: list[str], x: float, y: float, width: float, height: float, fill: str = "#ffffff", stroke: str = "#cbd2d9", dash: str = "", radius: int = 8) -> None:
    dashed = f' stroke-dasharray="{dash}"' if dash else ""
    out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{width:.0f}" height="{height:.0f}" rx="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="1.5"{dashed}/>')


def _text(out: list[str], x: float, y: float, value: str, size: int, weight: int = 400, fill: str = INK, anchor: str = "start", mono: bool = False) -> None:
    family = "Menlo, Consolas, monospace" if mono else "Helvetica, Arial, sans-serif"
    out.append(f'<text x="{x:.0f}" y="{y:.0f}" font-family="{family}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{escape(value)}</text>')


def _clip(value: str, length: int) -> str:
    return value if len(value) <= length else value[: length - 1] + "…"
