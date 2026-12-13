"""Place cards in rows by dependency and route lines through the gaps, never across a card."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Placement:
    positions: dict[str, tuple[float, float]] = field(default_factory=dict)
    routes: dict[tuple[str, str], list[tuple[float, float]]] = field(default_factory=dict)
    rows: int = 0
    width: float = 0
    height: float = 0


def place(nodes: list[str], edges: list[tuple[str, str]], last: set[str], first: set[str], size: dict, bus: str | None = None) -> Placement:
    """nodes in a stable order; 'last' sinks to the bottom when unconnected, 'first' leads its row."""
    width, height = size["card_width"], size["card_height"]
    column_gap, row_gap = size["column_gap"], size["row_gap"]
    nodes = [node for node in nodes if node != bus]
    forward = _acyclic(nodes, [edge for edge in edges if edge[1] != bus])
    layer = _layers(nodes, forward)
    deepest = max(layer.values(), default=0)
    connected = {end for edge in forward for end in edge}
    for node in nodes:
        if node in last and node not in connected:
            layer[node] = max(deepest, 1)

    # Wrap wide layers into several rows.
    rows: list[list] = []
    for level in sorted(set(layer.values())):
        members = sorted((n for n in nodes if layer[n] == level), key=lambda n: (n not in first, nodes.index(n)))
        for start in range(0, len(members), size["max_columns"]):
            rows.append(members[start : start + size["max_columns"]])
    row_of = {node: index for index, row in enumerate(rows) for node in row}
    if bus:
        row_of[bus] = len(rows)

    # A line that skips rows gets a narrow lane of its own in every row it passes.
    paths: dict[tuple[str, str], list] = {}
    for source, target in edges:
        top, bottom = sorted((source, target), key=lambda n: row_of[n])
        chain = [top]
        for index in range(row_of[top] + 1, row_of[bottom]):
            # Lines into the bus never share a lane, so each client can be followed on its own.
            lane = ("lane", bottom, index, top) if bottom == bus else ("lane", bottom, index)
            if lane not in rows[index]:
                rows[index].append(lane)
            chain.append(lane)
        chain.append(bottom)
        paths[(source, target)] = chain

    neighbours: dict = {}
    for chain in paths.values():
        for a, b in zip(chain, chain[1:]):
            if b == bus:
                continue
            neighbours.setdefault(a, []).append(b)
            neighbours.setdefault(b, []).append(a)

    def item_width(item) -> float:
        return size["lane_width"] if isinstance(item, tuple) else width

    def positions_x() -> dict:
        totals = [sum(map(item_width, row)) + column_gap * (len(row) - 1) for row in rows]
        widest = max(totals, default=0)
        result = {}
        for row, total in zip(rows, totals):
            x = (widest - total) / 2
            for item in row:
                result[item] = x + item_width(item) / 2
                x += item_width(item) + column_gap
        return result

    # Order each row by where its neighbours are, to reduce crossings.
    for _ in range(size["order_sweeps"]):
        for row in rows:
            centre = positions_x()
            row.sort(key=lambda item: (item not in first, _average([centre[n] for n in neighbours.get(item, [])], centre[item])))

    centre = positions_x()
    totals = [sum(map(item_width, row)) + column_gap * (len(row) - 1) for row in rows]
    placement = Placement(rows=len(rows), width=max(totals, default=0))
    placement.height = len(rows) * height + max(len(rows) - 1, 0) * row_gap
    # One extra position: the bus sits below the last row.
    top_of = [index * (height + row_gap) for index in range(len(rows) + 1)]
    for index, row in enumerate(rows):
        for item in row:
            if not isinstance(item, tuple):
                placement.positions[item] = (centre[item] - width / 2, top_of[index])

    # Every target gets its own horizontal channel in a gap, so lines do not run on top of each other.
    def channel(chain: list) -> tuple:
        return (chain[-1], chain[0]) if chain[-1] == bus else (chain[-1], None)

    channels: list[list] = [[] for _ in rows]
    for chain in paths.values():
        for index in range(len(chain) - 1):
            gap = row_of[chain[0]] + index
            if channel(chain) not in channels[gap]:
                channels[gap].append(channel(chain))
    for gap in channels:
        gap.sort(key=lambda key: centre[key[1] or key[0]])

    exits: dict = {}
    for chain in paths.values():
        exits.setdefault(chain[0], []).append(chain[1])
    for key, chain in paths.items():
        points: list[tuple[float, float]] = []
        first_row = row_of[chain[0]]
        for step, (a, b) in enumerate(zip(chain, chain[1:])):
            gap = first_row + step
            if step == 0:
                siblings = sorted(set(exits[a]), key=lambda n: centre.get(n, centre[a]))
                start_x = centre[a] - width / 2 + width * (siblings.index(b) + 1) / (len(siblings) + 1)
                if len(siblings) == 1 and abs(centre[a] - centre.get(b, centre[a])) < 1:
                    start_x = centre[a]
                points.append((start_x, top_of[gap] + height))
            # Into the bus the line goes straight down from wherever it is.
            end_x = points[-1][0] if b == bus else centre[b]
            gap_top = top_of[gap] + height
            room = row_gap - size["channel_reserve"]
            y = gap_top + size["channel_inset"] + room * (channels[gap].index(channel(chain)) + 1) / (len(channels[gap]) + 1)
            start_x = points[-1][0]
            if abs(start_x - end_x) >= 1:
                points += [(start_x, y), (end_x, y)]
            if step < len(chain) - 2:
                points += [(end_x, top_of[gap + 1]), (end_x, top_of[gap + 1] + height)]
            else:
                points.append((end_x, top_of[gap + 1]))
        source, target = key
        placement.routes[key] = points if source == chain[0] else points[::-1]
    if bus:
        top = len(rows) * (height + row_gap)
        placement.positions[bus] = (0, top)
        placement.width = max(placement.width, width)
        placement.height = top + size["bus_height"]
    return placement


def _average(values: list[float], fallback: float) -> float:
    return sum(values) / len(values) if values else fallback


def _acyclic(nodes: list[str], edges: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Drop edges that close a cycle, for layering only."""
    out: dict[str, list[str]] = {}
    for source, target in edges:
        out.setdefault(source, []).append(target)
    state: dict[str, int] = {}
    kept: list[tuple[str, str]] = []

    def visit(node: str) -> None:
        state[node] = 1
        for target in out.get(node, []):
            if state.get(target) == 1:
                continue
            kept.append((node, target))
            if target not in state:
                visit(target)
        state[node] = 2

    for node in nodes:
        if node not in state:
            visit(node)
    return kept


def _layers(nodes: list[str], edges: list[tuple[str, str]]) -> dict[str, int]:
    layer = {node: 0 for node in nodes}
    for _ in nodes:
        for source, target in edges:
            layer[target] = max(layer[target], layer[source] + 1)
    return layer
