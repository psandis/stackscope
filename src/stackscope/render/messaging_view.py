"""Where things go when a project has a message broker: topics in the middle, every other thing once
beside them, on the side where it mostly writes (left) or reads (right)."""

from __future__ import annotations

from ..model.vocabulary import LINK


def columns(nodes: list[str], topics: list[str], links: list[tuple[str, str, str]], sweeps: int):
    """(left, middle, right): node ids from top to bottom, ordered to shorten the lines."""
    side: dict[str, int] = {}
    for node in nodes:
        writes = sum(1 for source, _, kind in links if source == node and kind in (LINK.writes, LINK.creates))
        reads = sum(1 for _, target, kind in links if target == node and kind == LINK.reads)
        if writes or reads:
            side[node] = 0 if writes > reads else 1
    near = {node: [] for node in [*nodes, *topics]}
    for source, target, _ in links:
        if source in near and target in near:
            near[source].append(target)
            near[target].append(source)
    # Things without a topic join the side of what they are related to.
    for _ in range(len(nodes)):
        for node in nodes:
            sides = [side[other] for other in near[node] if other in side]
            if node not in side and sides:
                side[node] = round(sum(sides) / len(sides))
    order = [sorted(node for node in nodes if side.get(node, 0) == 0), sorted(topics),
             sorted(node for node in nodes if side.get(node) == 1)]
    for _ in range(sweeps):
        for number in (1, 0, 2):
            place = {node: (index + 0.5) / len(column) for column in order for index, node in enumerate(column)}
            order[number].sort(key=lambda node: (sum(place[o] for o in near[node]) / len(near[node])
                                                 if near[node] else 1.0 + place[node], node))
    return order
