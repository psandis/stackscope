"""System view: one system, its data stores, external services and cloud resources."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from html import escape
from pathlib import Path
from string import Template
from types import SimpleNamespace

from .. import __version__
from ..config import DIAGRAM, STYLE
from ..model import Blueprint, Component
from ..model.vocabulary import CONFIDENCE, COMPONENT, LINK, TAG
from .layout import place_grid
from .paint import paint
from .routing import keep_clear
from .style import component_display_name, icon_data_uri, is_message_broker
from ..model.summary import summarised


VIEW = DIAGRAM["system_view"]
SIZE = VIEW["layout"]
CARD_WIDTH, CARD_HEIGHT, MARGIN, TOP = SIZE["card_width"], SIZE["card_height"], SIZE["margin"], SIZE["top"]
SHAPES = Path(__file__).resolve().parents[1] / "templates" / "shapes"
INK, MUTED, FAINT, LINE = "§ink§", "§muted§", "§faint§", "§line§"
TEXT = VIEW["texts"]
BOX = VIEW["box"]
ROLE = SimpleNamespace(**VIEW["roles"])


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
    # One boundary per cloud provider: the cloud, what it hosts, and its box.
    clouds: list[tuple[Component, list[Component], tuple[float, float, float, float]]]
    width: float
    height: float


def build_system(blueprint: Blueprint) -> Drawing:
    blueprint = summarised(blueprint)
    projects = {component.metadata.get("project") for component in blueprint.components.values()} - {None}
    if len(projects) > 1:
        raise ValueError(f"The system view shows one system, but {len(projects)} projects were found. Scan one project.")

    cards, hosting = _cards(blueprint)
    links = _links(blueprint, cards)
    actor = _actor(blueprint, cards, links)
    inside = [card for card in cards.values() if card.category != ROLE.outside and card is not actor]
    external = [card for card in cards.values() if card.category == ROLE.outside]
    inner_ids = {card.id for card in inside}
    internal = [link for link in links if link.source in inner_ids and link.target in inner_ids]

    bus = _bus(blueprint, inner_ids, internal)
    placement = place_grid(
        [card.id for card in inside],
        [(link.source, link.target) for link in internal],
        last={card.id for card in inside if card.category == ROLE.stores},
        first={card.id for card in inside if card.row == 0},
        size=SIZE,
        bus=bus,
    )
    padding = SIZE["padding"]
    system_x = MARGIN
    system_y = TOP + (CARD_HEIGHT + SIZE["actor_gap"] if actor else 0)
    system_width = max(placement.width + 2 * padding, CARD_WIDTH + 2 * padding)
    system_height = SIZE["system_header"] + placement.height + padding + SIZE["system_footer"]
    offset_x = system_x + (system_width - placement.width) / 2
    offset_y = system_y + SIZE["system_header"]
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

    side_x = system_x + system_width + SIZE["side_gap"] if inside else system_x
    for index, card in enumerate(external):
        card.x, card.y = side_x, offset_y + index * (CARD_HEIGHT + SIZE["external_gap"])
    if actor:
        routes.append(_actor_route(cards, links, actor))
    routes += _routes_to_outside(links, cards, inside, inner_ids, system_x + system_width)
    clouds = _clouds(hosting, external, side_x, system_y)
    boxes = {card.id: {"x": card.x, "y": card.y, "width": card.width, "height": card.height} for card in cards.values()}
    boxes.update({cloud.id: dict(zip(("x", "y", "width", "height"), box)) for cloud, _, box in clouds})
    routes = [(link, keep_clear(points, boxes, STYLE["routing"])) for link, points in routes]
    labels = _labels(routes, cards, system_y)

    right = max([system_x + system_width] + [card.x + CARD_WIDTH for card in external] + ([side_x + CARD_WIDTH + SIZE["cloud_extra_width"]] if clouds else []))
    bottom = max(system_y + system_height, max((box[1] + box[3] for _, _, box in clouds), default=0))
    return Drawing(
        cards=cards,
        routes=routes,
        labels=labels,
        system=(system_x, system_y, system_width, system_height),
        clouds=clouds,
        width=max(right + MARGIN, SIZE["min_width"]),
        height=bottom + SIZE["bottom_space"],
    )


def _actor_route(cards: dict[str, Card], links: list[Link], actor: Card) -> tuple[Link, list[tuple[float, float]]]:
    """The line from the actor down to the entry it calls."""
    link = next(link for link in links if link.source == actor.id)
    entry = cards[link.target]
    actor.x, actor.y = entry.x, TOP
    x = entry.x + CARD_WIDTH / 2
    return link, [(x, actor.y + CARD_HEIGHT), (x, entry.y)]


def _routes_to_outside(links: list[Link], cards: dict[str, Card], inside: list[Card], inner_ids: set[str],
                       system_right: float) -> list[tuple[Link, list[tuple[float, float]]]]:
    """Lines from the system to what is outside it, each in a lane of its own at the system's right edge."""
    routes = []
    lane = 0
    for link in links:
        if cards[link.target].category != ROLE.outside or link.source not in inner_ids:
            continue
        source, target = cards[link.source], cards[link.target]
        turn = system_right + SIZE["turn_inset"] + lane * SIZE["turn_step"]
        lane += 1
        end = (target.x, target.y + CARD_HEIGHT / 2)
        rightmost = not any(other.y == source.y and other.x > source.x for other in inside)
        if rightmost:
            start = (source.x + CARD_WIDTH, source.y + CARD_HEIGHT / 2)
            points = [start, (turn, start[1]), (turn, end[1]), end]
        else:
            below = source.y + CARD_HEIGHT + SIZE["detour_drop"] + lane * SIZE["detour_step"]
            start = (source.x + CARD_WIDTH - SIZE["detour_inset"], source.y + CARD_HEIGHT)
            points = [start, (start[0], below), (turn, below), (turn, end[1]), end]
        routes.append((link, points))
    return routes


def _labels(routes: list[tuple[Link, list[tuple[float, float]]]], cards: dict[str, Card], system_y: float) -> list[Label]:
    """One label for each target, naming every verb and detail of the lines that arrive there."""
    incoming: dict[str, list[tuple[Link, list[tuple[float, float]]]]] = {}
    for link, points in routes:
        if cards[link.target].bus:
            continue  # the bus names the protocol and port once, on itself
        incoming.setdefault(link.target, []).append((link, points))
    labels: list[Label] = []
    for key, group in incoming.items():
        target = cards[key]
        verb = " / ".join(dict.fromkeys(link.verb for link, _ in group))
        detail = " / ".join(dict.fromkeys(link.detail for link, _ in group if link.detail))
        width = max(len(verb) * SIZE["verb_char"], len(detail) * SIZE["detail_char"]) + SIZE["label_padding"]
        if target.category == ROLE.outside:
            centre, middle = target.x - width / 2 - SIZE["label_padding"], target.y + CARD_HEIGHT / 2
        elif group[0][0].source == ROLE.actor:
            centre, middle = group[0][1][-1][0], system_y - SIZE["actor_label_rise"]
        else:
            centre, middle = group[0][1][-1][0], target.y - SIZE["target_label_rise"]
        labels.append(Label(centre - width / 2, middle - SIZE["label_height"] / 2, width, SIZE["label_height"], verb, detail))
    return labels


def _clouds(hosting: list, external: list[Card], side_x: float, system_y: float) -> list:
    """One box for each cloud provider, under the external services."""
    clouds = []
    cloud_y = max([system_y] + [card.y + CARD_HEIGHT + SIZE["external_gap"] for card in external])
    for cloud, resources in hosting:
        height = SIZE["cloud_base_height"] + SIZE["resource_step"] * len(resources)
        clouds.append((cloud, resources, (side_x, cloud_y, CARD_WIDTH + SIZE["cloud_extra_width"], height)))
        cloud_y += height + SIZE["external_gap"]
    return clouds



def render_system(blueprint: Blueprint) -> str:
    blueprint = summarised(blueprint)
    drawing = build_system(blueprint)
    out: list[str] = []
    heading = BOX["heading"]
    group = BOX["group"]
    line = BOX["line"]
    label_box = BOX["link_label"]
    marker = BOX["marker"]
    _text(out, MARGIN, heading["title_y"], f"{blueprint.name}: {TEXT['title']}", heading["title_size"], BOX["bold"])
    _text(out, MARGIN, heading["subtitle_y"], TEXT["subtitle"], heading["subtitle_size"], fill=MUTED)
    x, y, width, height = drawing.system
    if any(card.category not in (ROLE.outside, ROLE.actor) for card in drawing.cards.values()):
        out.append(_shape("group", x=x, y=y, width=width, height=height, fill="§system_fill§", stroke="§system_stroke§",
                          label_x=x + group["label_x"], label_y=y + group["label_y"], label_colour=LINE,
                          label=escape(f"{blueprint.name}  [{TEXT['system']}]")))

    for link, points in drawing.routes:
        path = "M " + " L ".join(f"{px:.0f} {py:.0f}" for px, py in points)
        dash = f' stroke-dasharray="{line["dash"]}"' if link.inferred else ""
        out.append(f'<path d="{path}" fill="none" stroke="{LINE}" stroke-width="{line["width"]}" marker-end="url(#arrow)"{dash}/>')
    for card in drawing.cards.values():
        if card.bus:
            _draw_bus(out, card, [link for link, _ in drawing.routes if link.target == card.id])
        else:
            _draw_card(out, card)
    for label in drawing.labels:
        centre = label.x + label.width / 2
        out.append(_shape("link-label", x=label.x, y=label.y, width=label.width, height=label.height, centre=centre,
                          verb=escape(label.verb), detail=escape(label.detail),
                          verb_y=label.y + label_box["verb_y" if label.detail else "verb_only_y"],
                          detail_y=label.y + label_box["detail_y"]))
    for cloud, resources, box in drawing.clouds:
        users = sorted({blueprint.components[r.source].name for r in blueprint.relationships
                        if r.target == cloud.id and r.type != LINK.hosted_on and r.source in blueprint.components})
        _draw_cloud(out, cloud, resources, box, f"{TEXT['used_by']} {', '.join(users)}" if users else TEXT["unconnected"])
    _draw_key(out, drawing.cards, bool(drawing.clouds), drawing.height - BOX["key"]["rise"], drawing.width)

    return paint(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{drawing.width:.0f}" height="{drawing.height:.0f}" '
        f'viewBox="0 0 {drawing.width:.0f} {drawing.height:.0f}" font-family="{escape(BOX["font"])}">'
        f'<defs><marker id="arrow" markerWidth="{marker["size"]}" markerHeight="{marker["size"]}" '
        f'refX="{marker["ref_x"]}" refY="{marker["ref_y"]}" orient="auto" markerUnits="userSpaceOnUse">'
        f'<path d="M0 0 L10 5 L0 10 z" fill="{LINE}"/></marker></defs>'
        f'<rect width="100%" height="100%" fill="§surface§"/>' + "".join(out) + "</svg>",
        DIAGRAM["palette"],
    )


def _shape(shape: str, **values: object) -> str:
    template = Template((SHAPES / f"{shape}.svg").read_text(encoding="utf-8"))
    return template.substitute({key: f"{value:.0f}" if isinstance(value, float) else value for key, value in values.items()})


def _bus(blueprint: Blueprint, inner: set[str], links: list[Link]) -> str | None:
    """The message broker with most clients, if it is busy enough to be drawn as a bus."""
    spec = VIEW["bus"]
    candidates = []
    for key in inner:
        if not is_message_broker(blueprint.components[key]) or any(link.source == key for link in links):
            continue
        clients = sum(link.target == key for link in links)
        if clients >= spec["min_clients"]:
            candidates.append((clients, key))
    return max(candidates)[1] if candidates else None


def _cards(blueprint: Blueprint) -> tuple[dict[str, Card], list[tuple[Component, list[Component]]]]:
    components = blueprint.components
    hosted = {rel.source for rel in blueprint.relationships if rel.type == LINK.hosted_on}
    hosting = [
        (cloud, sorted((components[rel.source] for rel in blueprint.relationships
                        if rel.type == LINK.hosted_on and rel.target == cloud.id and rel.source in components),
                       key=lambda item: item.id))
        for cloud in sorted(components.values(), key=lambda item: item.id) if cloud.type == COMPONENT.cloud
    ]
    annotations: dict[str, list[str]] = {}
    absorbed: set[str] = set()
    for rel in blueprint.relationships:
        if rel.type in VIEW["annotation_relationships"] and rel.source in components:
            annotations.setdefault(rel.target, []).append(f"{TEXT['behind']} {components[rel.source].name}")
            absorbed.add(rel.source)

    cards: dict[str, Card] = {}
    for component in sorted(components.values(), key=lambda item: item.id):
        kind = VIEW["kinds"].get(component.type)
        if kind is None or component.type in VIEW["hidden_types"] or component.id in hosted | absorbed:
            continue
        kind = {**kind, **VIEW["technology_kinds"].get(component.technology or "", {})}
        if component.metadata.get("kind_title") and component.technology not in VIEW["technology_kinds"]:
            kind["title"] = component.metadata["kind_title"]
        notes = annotations.get(component.id, [])
        if TAG.kubernetes in component.tags and component.technology in VIEW["workload_technologies"]:
            notes = [TEXT["kubernetes_note"], *notes]
        cards[component.id] = Card(
            id=component.id,
            category=kind["category"],
            title=kind["title"],
            name=component.name,
            technology=_technology(component),
            description=kind["description"],
            source=_source(component),
            notes=notes,
            inferred=kind["category"] == ROLE.outside,
            row=kind["row"],
            icon=icon_data_uri(component),
        )
    return cards, hosting


def _technology(component: Component) -> str:
    name = component.metadata.get("title") or VIEW["technology_names"].get(component.technology or "", component.technology or "")
    if component.metadata.get("image_version"):
        name = f"{name} {component.metadata['image_version']}".strip()
    return ", ".join([item for item in [name, *component.metadata.get("frameworks", [])] if item])


def _source(component: Component) -> str:
    sources = component.metadata.get("sources") or ([component.source_path] if component.source_path else [])
    limit = BOX["sources_shown"]
    shown = ", ".join(sources[:limit])
    return shown + (f"  +{len(sources) - limit}" if len(sources) > limit else "")


def _links(blueprint: Blueprint, cards: dict[str, Card]) -> list[Link]:
    links: dict[tuple[str, str], Link] = {}
    # A proxy rule says more than a plain dependency between the same two services.
    for rel in sorted(blueprint.relationships, key=lambda item: item.type not in (LINK.proxies_to, LINK.routes_to)):
        if rel.source not in cards or rel.target not in cards or rel.type not in VIEW["verbs"]:
            continue
        protocol = rel.metadata.get("protocol")
        port = rel.metadata.get("port")
        detail = f"{protocol or ''} {f':{port}' if port else ''}".strip()
        verb = VIEW["verbs"][rel.type]
        if rel.type == LINK.depends_on:
            verb = VIEW["protocol_verbs"].get(protocol or "", verb)
        link = Link(rel.source, rel.target, verb, detail, rel.metadata.get("confidence") == CONFIDENCE.inferred)
        # The same pair found twice (upstream and proxy_pass) is one connection.
        links.setdefault((rel.source, rel.target), link)
    return list(links.values())


def _actor(blueprint: Blueprint, cards: dict[str, Card], links: list[Link]) -> Card | None:
    targets = {link.target for link in links}
    for key, card in cards.items():
        ports = blueprint.components[key].metadata.get("ports") or []
        if blueprint.components[key].type != COMPONENT.gateway or key in targets or not ports:
            continue
        spec = VIEW["actor"]
        actor = Card(ROLE.actor, ROLE.actor, spec["title"], spec["name"], spec["technology"], spec["description"], TEXT["inferred_source"], inferred=True)
        cards[actor.id] = actor
        protocol = blueprint.components[key].metadata.get("protocol", "")
        links.append(Link(actor.id, key, spec["verb"], f"{protocol} :{ports[0]}".strip(), True))
        return actor
    return None


def _draw_card(out: list[str], card: Card) -> None:
    at = BOX["card"]
    colour = VIEW["categories"][card.category]["colour"]
    x, y, left = card.x, card.y, card.x + at["text_x"]
    icon = f'<image x="{x + CARD_WIDTH - at["icon_right"]:.0f}" y="{y + at["icon_y"]:.0f}" width="{at["icon"]}" height="{at["icon"]}" href="{card.icon}"/>' if card.icon else ""
    notes = "".join(
        f'<text x="{left:.0f}" y="{y + at["notes_y"] + index * at["note_line"]:.0f}" font-size="{at["note_size"]}" fill="{MUTED}">{escape(_clip(note, at["note_chars"]))}</text>'
        for index, note in enumerate(card.notes[:at["max_notes"]])
    )
    out.append(_shape(
        "card", x=x, y=y, width=CARD_WIDTH, height=CARD_HEIGHT, border=FAINT if card.inferred else colour,
        dash=BOX["line"]["dash"] if card.inferred else "none", colour=colour, bar_y=y + at["bar_y"], bar_height=CARD_HEIGHT - at["bar_trim"],
        icon=icon, left=left, title=escape(card.title.upper()), title_y=y + at["title_y"],
        name=escape(_clip(card.name, at["name_chars"])), name_y=y + at["name_y"],
        technology=escape(_clip(card.technology, at["text_chars"])), technology_y=y + at["technology_y"],
        description=escape(_clip(card.description, at["text_chars"])), description_y=y + at["description_y"],
        notes=notes, source=escape(_clip(card.source, at["text_chars"])), source_y=y + CARD_HEIGHT - at["source_rise"],
    ))


def _draw_bus(out: list[str], card: Card, links: list[Link]) -> None:
    at = BOX["bus"]
    colour = VIEW["categories"][card.category]["colour"]
    icon = f'<image x="{card.x + at["icon_x"]:.0f}" y="{card.y + at["icon_y"]:.0f}" width="{at["icon"]}" height="{at["icon"]}" href="{card.icon}"/>' if card.icon else ""
    details = " / ".join(dict.fromkeys(link.detail for link in links if link.detail))
    out.append(_shape(
        "bus", x=card.x, y=card.y, width=card.width, height=card.height, colour=colour, icon=icon,
        left=card.x + at["text_x"], right=card.x + card.width - at["right"], title=escape(card.title.upper()), title_y=card.y + at["title_y"],
        name=escape(f"{card.name}  ·  {card.technology}"), name_y=card.y + at["name_y"],
        summary=escape(f"{len(links)} {TEXT['bus']}: {details}"), source=escape(card.source),
    ))


def _draw_cloud(out: list[str], cloud: Component, resources: list[Component], box: tuple[float, float, float, float], note: str) -> None:
    x, y, width, height = box
    colour = VIEW["categories"]["cloud"]["colour"]
    region = cloud.metadata.get("region")
    out.append(_shape("group", x=x, y=y, width=width, height=height, fill="§cloud_fill§", stroke=colour,
                      label_x=x + BOX["group"]["label_x"], label_y=y + BOX["group"]["label_y"], label_colour=colour,
                      label=escape(f"{cloud.name}{f', {region}' if region else ''}  [{TEXT['cloud']}]")))
    at = BOX["resource"]
    for index, resource in enumerate(resources):
        top = y + at["top"] + index * SIZE["resource_step"]
        uri = icon_data_uri(resource)
        icon = f'<image x="{x + at["icon_x"]:.0f}" y="{top + at["icon_y"]:.0f}" width="{at["icon"]}" height="{at["icon"]}" href="{uri}"/>' if uri else ""
        out.append(_shape("resource", x=x + at["inset"], y=top, width=width - 2 * at["inset"], icon=icon, left=x + at["text_x"],
                          name=escape(_clip(resource.metadata.get("resource_name", resource.name), at["name_chars"])), name_y=top + at["name_y"],
                          kind=escape(component_display_name(resource)), kind_y=top + at["kind_y"],
                          source=escape(_source(resource)), source_y=top + at["source_y"]))
    _text(out, x + at["inset"], y + height - at["note_rise"], _clip(note, at["note_chars"]), at["note_size"], fill=MUTED)


def _draw_key(out: list[str], cards: dict[str, Card], has_cloud: bool, y: float, width: float) -> None:
    at = BOX["key"]
    line = BOX["line"]
    used = {card.category for card in cards.values()} | ({ROLE.cloud} if has_cloud else set())
    _rect(out, MARGIN, y, at["width"], at["height"])
    _text(out, MARGIN + at["pad"], y + at["title_y"], TEXT["key"], at["title_size"], BOX["bold"])
    x = MARGIN + at["pad"]
    for name, category in VIEW["categories"].items():
        if name in used:
            out.append(f'<rect x="{x}" y="{y + at["swatch_y"]}" width="{at["swatch"]}" height="{at["swatch"]}" rx="{at["swatch_radius"]}" fill="{category["colour"]}"/>')
            _text(out, x + at["swatch_text"], y + at["text_y"], category["label"], at["text_size"])
            x += at["item_base"] + len(category["label"]) * at["item_char"]
    for offset, dash, label in ((at["found_x"], "", TEXT["found"]), (at["inferred_x"], f' stroke-dasharray="{line["dash"]}"', TEXT["inferred"])):
        start = MARGIN + offset
        out.append(f'<path d="M {start} {y + at["line_y"]} L {start + at["line_length"]} {y + at["line_y"]}" stroke="{LINE}" stroke-width="{line["width"]}" marker-end="url(#arrow)"{dash}/>')
        _text(out, start + at["line_text"], y + at["line_text_y"], label, at["text_size"])
    _text(out, MARGIN + at["arrow_x"], y + at["line_text_y"], TEXT["arrow"], at["text_size"])
    _text(out, MARGIN + at["pad"], y + at["grey_y"], TEXT["grey"], at["small_size"], fill=MUTED)
    _text(out, width - MARGIN, y + at["footer_drop"], f"stackscope {__version__} · {date.today().isoformat()} · {TEXT['footer']}", at["small_size"], fill=FAINT, anchor="end")


def _rect(out: list[str], x: float, y: float, width: float, height: float) -> None:
    at = BOX["rect"]
    out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{width:.0f}" height="{height:.0f}" rx="{at["radius"]}" fill="§surface§" stroke="§border§" stroke-width="{at["width"]}"/>')


def _text(out: list[str], x: float, y: float, value: str, size: int, weight: int = BOX["normal"], fill: str = INK, anchor: str = "start", mono: bool = False) -> None:
    family = escape(BOX["mono_font" if mono else "font"])
    out.append(f'<text x="{x:.0f}" y="{y:.0f}" font-family="{family}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{escape(value)}</text>')


def _clip(value: str, length: int) -> str:
    return value if len(value) <= length else value[: length - 1] + BOX["ellipsis"]
