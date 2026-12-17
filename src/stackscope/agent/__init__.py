"""Optional map layout and connection discovery. Layout preserves architecture and evidence."""

from dataclasses import replace
from itertools import combinations, islice, pairwise
from math import dist

from ..render.map_data import Curve, FRAME
from ..render.map_layout import LINES, _along, _rectangles
from ..render.map_view import build_map
from ..render.routing import _crosses
from .providers import propose, select_model


def _side(a, b, point):
    return (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])


def _quality(drawing):
    """Count routes through cards, proper segment crossings and total sampled length."""
    rectangles = _rectangles(drawing.boxes)
    blocked = crossings = 0
    length = 0.0
    segments = []
    for index, (_, _, points, _, _) in enumerate(drawing.routes):
        path = _along(points) if isinstance(points, Curve) else points
        blocked += _crosses(path, rectangles, LINES["touch"])
        for a, b in pairwise(path):
            length += dist(a, b)
            segments.append((min(a[0], b[0]), max(a[0], b[0]), index, a, b))
    active = []
    for left, right, index, a, b in sorted(segments):
        active = [segment for segment in active if segment[0] >= left]
        for _, other, c, d in active:
            if other != index and _side(a, b, c) * _side(a, b, d) < 0 and _side(c, d, a) * _side(c, d, b) < 0:
                crossings += 1
        active.append((right, index, a, b))
    return blocked, crossings, round(length)


def _lanes(drawing):
    vertical = any(frame[0] == FRAME["broker"] for frame in drawing.frames)
    lanes = {}
    for key, box in drawing.boxes.items():
        fixed, position = (box.x, box.y) if vertical else (box.y, box.x)
        lanes.setdefault((fixed, box.external), []).append((position, key))
    return [[key for _, key in sorted(items)] for _, items in sorted(lanes.items())]


def _local_orders(lanes):
    for lane in lanes:
        for first, second in combinations(range(len(lane)), 2):
            changed = lane.copy()
            changed[first], changed[second] = changed[second], changed[first]
            yield [changed if row is lane else row for row in lanes]


def _remote_order(drawing, lanes, provider, model, score):
    # The provider sees only anonymous indices and connectivity.
    keys = [key for lane in lanes for key in lane]
    ids = {key: i for i, key in enumerate(keys)}
    rows = [[ids[key] for key in lane] for lane in lanes]
    edges = [[ids[s], ids[t]] for s, t, *_ in drawing.routes if s in ids and t in ids]
    result = propose(provider, {"lanes": rows, "edges": edges, "crossings": score[1]}, model)
    if not isinstance(result, list) or len(result) != len(rows):
        raise ValueError("agent returned an invalid number of lanes")
    for row, original in zip(result, rows):
        if not isinstance(row, list) or any(type(i) is not int for i in row) or sorted(row) != original:
            raise ValueError("agent must preserve every card in its lane")
    return [[keys[i] for i in row] for row in result]


def polish(blueprint, view, provider, iterations, model=None):
    drawing = build_map(blueprint, view, overview_only=True)
    before = best = _quality(drawing)
    accepted = attempted = 0
    for _ in range(iterations):
        lanes = _lanes(drawing)
        if all(len(lane) < 2 for lane in lanes):
            break
        if provider == "local":
            orders = islice(_local_orders(lanes), 100)
        else:
            orders = [_remote_order(drawing, lanes, provider, model, best)]
        winner = None
        for order in orders:
            attempted += 1
            metadata = {**view.metadata, "map_order": [key for lane in order for key in lane]}
            candidate = replace(view, metadata=metadata)
            trial = build_map(blueprint, candidate, overview_only=True)
            score = _quality(trial)
            if score < best and score[0] <= best[0] and score[1] <= best[1]:
                winner = candidate, trial
                best = score
        if winner is None:
            break
        view, drawing = winner
        accepted += 1
    return view, {"provider": provider, "model": model, "attempted": attempted, "accepted": accepted,
                  "metrics": ["blocked_routes", "crossings", "length_px"], "before": before, "after": best}
