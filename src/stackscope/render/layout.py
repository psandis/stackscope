"""Place cards in rows by dependency and route lines through the spaces between them, never across a card."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Placement:
    positions: dict[str, tuple[float, float]] = field(default_factory=dict)
    routes: dict[tuple[str, str], list[tuple[float, float]]] = field(default_factory=dict)
    rows: int = 0
    width: float = 0
    height: float = 0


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


def place_grid(nodes: list[str], edges: list[tuple[str, str]], last: set[str], size: dict,
               below: set[str] = frozenset(), first: set[str] = frozenset(), bus: str | None = None,
               rank: dict[str, int] | None = None) -> Placement:
    """Rows on a common column grid. A line that passes rows runs straight down the space between
    two columns. Every space is made as wide or high as the lines in it need.

    last sinks to the bottom when unconnected, below stays under everything else, first leads its row.
    A bus is a bar under the last row, as wide as the drawing: each line into it has a track of its own
    and ends straight above the bus.
    """
    width, height = size["card_width"], size["card_height"]
    spacing, pad = size["track_spacing"], size["channel_inset"]
    nodes = [node for node in nodes if node != bus]
    forward = _acyclic(nodes, [edge for edge in edges if bus not in edge])
    layer = _layers(nodes, forward)
    connected = {end for edge in forward for end in edge}
    deepest = max((level for node, level in layer.items() if node not in below), default=0)
    for node in nodes:
        if node in last and node not in connected:
            layer[node] = max(deepest, 1)
    if below:
        floor = max((level for node, level in layer.items() if node not in below), default=-1) + 1
        for node in below & set(layer):
            layer[node] += floor

    rows: list[list[str]] = []
    for level in sorted(set(layer.values())):
        members = sorted((node for node in nodes if layer[node] == level), key=lambda node: (node not in first, nodes.index(node)))
        for start in range(0, len(members), size["max_columns"]):
            rows.append(members[start : start + size["max_columns"]])
    row_of = {node: index for index, row in enumerate(rows) for node in row}
    columns = max((len(row) for row in rows), default=1)
    if bus:
        row_of[bus] = len(rows)

    neighbours: dict[str, list[str]] = {}
    for source, target in edges:
        if bus in (source, target):
            continue
        neighbours.setdefault(source, []).append(target)
        neighbours.setdefault(target, []).append(source)
    column_of: dict[str, float] = {}

    def settle(row: list[str]) -> None:
        start = (columns - len(row)) // 2
        column_of.update({node: start + index for index, node in enumerate(row)})

    for row in rows:
        settle(row)
    for _ in range(size["order_sweeps"]):
        for row in rows:
            row.sort(key=lambda node: (node not in first, _average([column_of[n] for n in neighbours.get(node, [])], column_of[node])))
            settle(row)

    if rank:
        for row in rows:
            row.sort(key=lambda key: rank.get(key, len(rank)))
            settle(row)

    # The space number g is left of column g; the last one is right of the last column.
    # A line into the bus is named by where it starts: every client has a track of its own.
    plans = []
    corridors: dict[int, list[str]] = {}
    channels: list[list[str]] = [[] for _ in rows] + ([[]] if bus else [])
    for source, target in edges:
        top, bottom = sorted((source, target), key=lambda node: row_of[node])
        named = top if bottom == bus else bottom
        first_row, final = row_of[top], row_of[bottom]
        space = None
        if final - first_row > 1:
            middle = (column_of[top] + (column_of[top] if bottom == bus else column_of[bottom])) / 2 + 0.5
            space = min(range(columns + 1), key=lambda g: (abs(g - middle), len(corridors.get(g, [])), g))
            if named not in corridors.setdefault(space, []):
                corridors[space].append(named)
        for gap in {first_row, max(final - 1, first_row)}:
            if named not in channels[gap]:
                channels[gap].append(named)
        plans.append((source, target, top, bottom, named, space))

    def room(count: int, least: float) -> float:
        return max(least, (count + 1) * spacing + 2 * pad) if count else least

    spaces = [room(len(corridors.get(g, [])), size["column_gap"] if 0 < g < columns else 0) for g in range(columns + 1)]
    space_left = [sum(spaces[:g]) + g * width for g in range(columns + 1)]
    column_x = [space_left[c] + spaces[c] for c in range(columns)]
    top_of, y = [], 0
    for index in range(len(rows)):
        top_of.append(y)
        later = index < len(rows) - 1 or bus
        y += height + room(len(channels[index]), size["row_gap"] if later else 0)
    if bus:
        top_of.append(y)
        y += size["bus_height"]
    placement = Placement(rows=len(rows), width=space_left[columns] + spaces[columns])
    placement.height = y
    for index, row in enumerate(rows):
        for node in row:
            placement.positions[node] = (column_x[int(column_of[node])], top_of[index])
    if bus:
        placement.positions[bus] = (0, top_of[-1])
        placement.width = max(placement.width, width)
    for gap in channels:
        gap.sort(key=lambda node: column_of[node])

    exits: dict[str, list[str]] = {}
    for _, _, top, bottom, _, _ in plans:
        exits.setdefault(top, []).append(bottom)

    def track(gap: int, named: str) -> float:
        return top_of[gap] + height + pad + spacing * (channels[gap].index(named) + 1)

    for source, target, top, bottom, named, space in plans:
        first_row, final = row_of[top], row_of[bottom]
        # Two targets in one column are told apart by name, so the same input always draws the same picture.
        siblings = sorted(set(exits[top]), key=lambda node: (column_of.get(node, column_of[top]), node))
        start_x = placement.positions[top][0] + width * (siblings.index(bottom) + 1) / (len(siblings) + 1)
        points = [(start_x, top_of[first_row] + height), (start_x, track(first_row, named))]
        end_x = start_x if bottom == bus else placement.positions[bottom][0] + width / 2
        if space is not None:
            tracks = corridors[space]
            x = space_left[space] + spaces[space] * (tracks.index(named) + 1) / (len(tracks) + 1)
            points += [(x, track(first_row, named)), (x, track(final - 1, named))]
            if bottom == bus:
                end_x = x
        entry = track(max(final - 1, first_row), named)
        points += [(end_x, entry), (end_x, top_of[final] + (height if final == first_row else 0))]
        points = [point for index, point in enumerate(points) if index == 0 or point != points[index - 1]]
        placement.routes[(source, target)] = points if source == top else points[::-1]
    return placement
