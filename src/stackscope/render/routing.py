"""Orthogonal lines that stay out of boxes.

Boxes stand in columns. A line runs sideways only inside a box's own port stub or in a free band
between rows, and runs up or down only in a gutter between columns.
"""

from __future__ import annotations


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
        routes[edge] = points
    return routes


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
