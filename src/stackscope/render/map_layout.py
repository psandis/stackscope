"""Where things go in one view of the map. Without a message broker the things are laid out in layers;
with one, the broker and its topics are in the middle."""

from __future__ import annotations

from ..config import STYLE as SHARED
from ..model.vocabulary import LINK
from .layout import place_grid
from .map_data import FRAME, STYLE, VIEW, Curve, Map
from .messaging_view import columns
from .routing import detour, keep_clear


LINES = SHARED["routing"]


def _rectangles(boxes: dict) -> dict[str, dict]:
    """The boxes that are drawn, as the router takes them."""
    size = VIEW["layout"]
    return {key: {"x": box.x, "y": box.y, "width": size["card_width"], "height": size["card_height"]}
            for key, box in boxes.items() if not box.hidden}


def _along(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Places along a curve, close enough together to tell whether it passes over a box."""
    count = LINES["curve_samples"]
    found = []
    for step in range(count + 1):
        t = step / count
        u = 1 - t
        found.append(tuple(u ** 3 * points[0][k] + 3 * u * u * t * points[1][k] + 3 * u * t * t * points[2][k] + t ** 3 * points[3][k]
                           for k in (0, 1)))
    return found


def layered(name: str, boxes: dict, links: dict, rank=None) -> Map:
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
    placement = place_grid(sorted(boxes), list(pairs), last=alone, size=size, below=outside, rank=rank)
    top = margin + VIEW["heading"] + frame["heading"]
    left = margin + frame["side"]
    for key, box in boxes.items():
        x, y = placement.positions[key]
        box.x, box.y = x + left, y + top
    own = [box for key, box in boxes.items() if key not in outside]
    bottom = max((box.y + size["card_height"] for box in own), default=top) + frame["bottom"]
    routes = []
    for (source, target), evidence in pairs.items():
        points = keep_clear([(x + left, y + top) for x, y in placement.routes[(source, target)]], _rectangles(boxes), LINES)
        # A line of the whole project starts at the edge of its frame.
        for hidden, order in ((boxes[source].hidden, 1), (boxes[target].hidden, -1)):
            if hidden:
                inside = points[::order]
                while len(inside) > 2 and inside[1][1] <= bottom:
                    inside = inside[1:]
                inside[0] = (inside[0][0], bottom)
                points = inside[::order]
        style = LINK.starts_after if kinds[(source, target)] == {LINK.starts_after} else STYLE["both"] if (source, target) in both else STYLE["plain"]
        routes.append((source, target, points, evidence, style))
    width = max([placement.width + 2 * left, *(x + margin for _, _, points, _, _ in routes for x, _ in points)])
    width = max(width, size["card_width"] * 4)
    height = max([bottom, *(box.y + size["card_height"] for box in boxes.values())])
    # With nothing of its own there is no project to frame.
    frames = [(FRAME["project"], name, margin, margin + VIEW["heading"], width - 2 * margin, bottom - margin - VIEW["heading"])] if own else []
    return Map(boxes, routes, width=width, height=height, frames=frames)


def around_broker(boxes: dict, links: dict, topics: list, brokers: list, rank=None) -> Map:
    size, margin, hub = VIEW["layout"], VIEW["margin"], VIEW["topics"]
    width, height, gap = size["card_width"], size["card_height"], hub["column_gap"]
    others = [key for key in boxes if key not in topics and key not in brokers]
    left, middle, right = columns(others, topics, list(links), size["order_sweeps"])
    # Things outside the project are at the bottom of their column.
    left, right = (sorted(column, key=lambda key: boxes[key].external) for column in (left, right))
    if rank:
        for column in (left, middle, right):
            column.sort(key=lambda key: (boxes[key].external, rank.get(key, len(rank))))
    step = height + hub["item_gap"]
    tallest = max(len(left), len(middle) + hub["spare_rows"], len(right), 1) * step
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
        frames.append((FRAME["broker"], boxes[key].title, frame_x, top, frame_width, hub["frame_heading"] + tallest + pad))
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
            bend = min(hub["bulge"], hub["bend_base"] + abs(y2 - y1) / hub["bend_slope"])
        else:
            bend = gap / 2
        points = Curve([(x1, y1), (x1 + d1 * bend, y1), (x2 + d2 * bend, y2), (x2, y2)])
        # A curve that would pass over a box is drawn as straight pieces around the boxes.
        rectangles = _rectangles(boxes)
        along = _along(points)
        if keep_clear(along, rectangles, LINES) is not along:
            points = detour([(x1, y1), (x1 + d1 * bend, y1), (x2 + d2 * bend, y2), (x2, y2)], rectangles, LINES)
        routes.append((source, target, points, evidence, kind))
    used = max([frame_bottom, *(box.y + height for box in boxes.values())])
    return Map(boxes, routes, width=xs[2] + width + hub["bulge"] + margin, height=used, frames=frames)
