"""Orthogonal lines that stay out of boxes.

Boxes stand in columns. A line runs sideways only inside a box's own port stub or in a free band
between rows, and runs up or down only in a gutter between columns.
"""

from __future__ import annotations

import heapq


def route(boxes: dict[str, dict], edges: list[tuple[str, str]], settings: dict) -> dict[tuple[str, str], list[tuple[float, float]]]:
    """boxes: id -> x, y, width, height. Returns the points of each edge."""
    columns = _columns(boxes)
    column_of = {key: index for index, column in enumerate(columns) for key in column}
    left = [min(boxes[key]["x"] for key in column) for column in columns]
    right = [max(boxes[key]["x"] + boxes[key]["width"] for key in column) for column in columns]
    bands = _bands(boxes)

    out_port = _ports(boxes, edges, end=0, other=1)
    in_port = _ports(boxes, edges, end=1, other=0)

    gutters: dict[int, list] = {}
    channels: dict[int, list] = {}
    plans = {}
    for edge in edges:
        source, target = edge
        leave, enter = column_of[source] + 1, column_of[target]
        gutters.setdefault(leave, []).append((edge, "leave"))
        channel = None
        if leave != enter:
            gutters.setdefault(enter, []).append((edge, "enter"))
            upper = min((source, target), key=lambda key: boxes[key]["y"])
            channel = next(i for i, (low, high) in enumerate(bands) if low <= boxes[upper]["y"] <= high)
            channels.setdefault(channel, []).append(edge)
        plans[edge] = (leave, enter, channel)

    track = {}
    for index, users in gutters.items():
        start = right[index - 1] if index else 0
        end = left[index] if index < len(columns) else start + settings["end_gutter"]
        width = max(end - settings["label_zone"] - start, settings["min_track_zone"])
        ordered = sorted(users, key=lambda user: (in_port[user[0]], out_port[user[0]]))
        for position, user in enumerate(ordered):
            track[user] = start + width * (position + 1) / (len(ordered) + 1)

    lane = {}
    for index, users in channels.items():
        top = bands[index][1]
        bottom = bands[index + 1][0] if index + 1 < len(bands) else top + settings["last_channel"]
        for position, edge in enumerate(users):
            lane[edge] = top + (bottom - top) * (position + 1) / (len(users) + 1)

    routes = {}
    for edge, (leave, enter, channel) in plans.items():
        source, target = boxes[edge[0]], boxes[edge[1]]
        start = (source["x"] + source["width"], out_port[edge])
        end = (target["x"], in_port[edge])
        out_x = track[(edge, "leave")]
        if channel is None:
            points = [start, (out_x, start[1]), (out_x, end[1]), end]
        else:
            in_x = track[(edge, "enter")]
            points = [start, (out_x, start[1]), (out_x, lane[edge]), (in_x, lane[edge]), (in_x, end[1]), end]
        # A box moved by hand can be in the way of the column route. Then search around it.
        routes[edge] = keep_clear(points, boxes, settings)
    return routes


def keep_clear(points: list[tuple[float, float]], boxes: dict[str, dict], settings: dict) -> list[tuple[float, float]]:
    """The line as it is when it goes through no box, otherwise a way around the boxes between the same ends.
    Every view passes each of its lines through here. boxes: id -> x, y, width, height."""
    return detour(points, boxes, settings) if _crosses(points, boxes, settings["touch"]) else points


def detour(points: list[tuple[float, float]], boxes: dict[str, dict], settings: dict) -> list[tuple[float, float]]:
    """A right-angled way around the boxes between the ends of a line. The line itself when there is none."""
    out = _outward(points[0], points[1], boxes, settings["touch"])
    back = _outward(points[-1], points[-2], boxes, settings["touch"])
    return _around(points[0], points[-1], out, back, boxes, settings) or points


def _outward(point: tuple[float, float], neighbour: tuple[float, float], boxes: dict[str, dict],
             touch: float) -> tuple[int, int]:
    """Which way a line leaves from this end: away from the side of the box it stands on. An end that is on no
    box, such as one on a frame, goes towards its next point. touch: how close still counts as on the side."""
    x, y = point
    for box in boxes.values():
        left, top = box["x"], box["y"]
        right, bottom = left + box["width"], top + box["height"]
        if left - touch <= x <= right + touch and top - touch <= y <= bottom + touch:
            for on_side, way in ((abs(x - right) <= touch, (1, 0)), (abs(x - left) <= touch, (-1, 0)),
                                 (abs(y - bottom) <= touch, (0, 1)), (abs(y - top) <= touch, (0, -1))):
                if on_side:
                    return way
    dx, dy = neighbour[0] - x, neighbour[1] - y
    if abs(dx) >= abs(dy):
        return (1 if dx >= 0 else -1, 0)
    return (0, 1 if dy >= 0 else -1)


def _blocked(a: tuple[float, float], b: tuple[float, float], boxes: dict[str, dict], touch: float) -> bool:
    """Whether the straight piece from a to b goes through the inside of a box."""
    return any(
        min(a[0], b[0]) < box["x"] + box["width"] - touch and max(a[0], b[0]) > box["x"] + touch
        and min(a[1], b[1]) < box["y"] + box["height"] - touch and max(a[1], b[1]) > box["y"] + touch
        for box in boxes.values())


def _crosses(points: list[tuple[float, float]], boxes: dict[str, dict], touch: float) -> bool:
    return any(_blocked(a, b, boxes, touch) for a, b in zip(points, points[1:]))


def _around(start: tuple[float, float], end: tuple[float, float], out: tuple[int, int], back: tuple[int, int],
            boxes: dict[str, dict], settings: dict) -> list[tuple[float, float]] | None:
    """The shortest right-angled way with few bends, on the grid made of the box edges. None if there is none.
    out and back are the ways the line leaves its two ends."""
    gap = settings["clearance"]
    first = (start[0] + out[0] * gap, start[1] + out[1] * gap)
    last = (end[0] + back[0] * gap, end[1] + back[1] * gap)
    touch = settings["touch"]
    if _blocked(start, first, boxes, touch) or _blocked(last, end, boxes, touch):
        return None
    xs = sorted({first[0], last[0]} | {x for box in boxes.values() for x in (box["x"] - gap, box["x"] + box["width"] + gap)})
    ys = sorted({first[1], last[1]} | {y for box in boxes.values() for y in (box["y"] - gap, box["y"] + box["height"] + gap)})
    origin = (xs.index(first[0]), ys.index(first[1]))
    goal = (xs.index(last[0]), ys.index(last[1]))
    queue = [(0.0, origin, out, [origin])]
    seen: set = set()
    while queue:
        cost, node, heading, path = heapq.heappop(queue)
        # Arriving while moving away from the end would turn the line back on itself.
        if node == goal and heading != back:
            return _straightened([start, *[(xs[i], ys[j]) for i, j in path], end])
        if (node, heading) in seen:
            continue
        seen.add((node, heading))
        for step in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            i, j = node[0] + step[0], node[1] + step[1]
            if step == (-heading[0], -heading[1]) or not (0 <= i < len(xs) and 0 <= j < len(ys)):
                continue
            here, there = (xs[node[0]], ys[node[1]]), (xs[i], ys[j])
            if _blocked(here, there, boxes, touch):
                continue
            price = abs(there[0] - here[0]) + abs(there[1] - here[1]) + (settings["bend_cost"] if step != heading else 0)
            heapq.heappush(queue, (cost + price, (i, j), step, [*path, (i, j)]))
    return None


def _straightened(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Without the points in the middle of a straight run."""
    middle = [
        here for before, here, after in zip(points, points[1:], points[2:])
        if not (before[0] == here[0] == after[0] or before[1] == here[1] == after[1])
    ]
    return [points[0], *middle, points[-1]]


def _columns(boxes: dict[str, dict]) -> list[list[str]]:
    """Boxes whose sideways ranges touch form a column. Between two columns nothing stands."""
    columns: list[list[str]] = []
    edge = None
    for key in sorted(boxes, key=lambda item: boxes[item]["x"]):
        box = boxes[key]
        if edge is None or box["x"] > edge:
            columns.append([])
        columns[-1].append(key)
        edge = box["x"] + box["width"] if edge is None or box["x"] > edge else max(edge, box["x"] + box["width"])
    return columns


def _bands(boxes: dict[str, dict]) -> list[tuple[float, float]]:
    """The vertical ranges that hold boxes. Between two of them nothing stands."""
    bands: list[tuple[float, float]] = []
    for low, high in sorted((box["y"], box["y"] + box["height"]) for box in boxes.values()):
        if bands and low <= bands[-1][1]:
            bands[-1] = (bands[-1][0], max(bands[-1][1], high))
        else:
            bands.append((low, high))
    return bands


def _ports(boxes: dict[str, dict], edges: list[tuple[str, str]], end: int, other: int) -> dict[tuple[str, str], float]:
    """Where each edge leaves or enters: spread over the side, in the order of the far ends."""
    sides: dict[str, list] = {}
    for edge in edges:
        sides.setdefault(edge[end], []).append(edge)
    ports = {}
    for key, users in sides.items():
        box = boxes[key]
        for position, edge in enumerate(sorted(users, key=lambda item: (boxes[item[other]]["y"], item))):
            ports[edge] = round(box["y"] + box["height"] * (position + 1) / (len(users) + 1))
    return ports
