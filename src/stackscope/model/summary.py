"""A blueprint as the summary views show it: what the readers found, without the detail that the
scan's project model added for the project map.

The model marks what it adds (components and relationships, in metadata) and its evidence has kinds
of its own, named in config/graph.json under detail_only. The map and the JSON export show the
whole blueprint and do not use this.
"""

from __future__ import annotations

from dataclasses import replace

from ..config.loader import _load
from .blueprint import Blueprint
from .vocabulary import EVIDENCE, META


_EVIDENCE = {getattr(EVIDENCE, name) for name in _load("graph.json")["detail_only"]["evidence"]}


def summarised(blueprint: Blueprint) -> Blueprint:
    """The blueprint without what the model added. Safe to call more than once: a summary has
    nothing left to hide, and then it is returned as it is."""
    hidden = {key for key, item in blueprint.components.items() if item.metadata.get(META.created)}
    added = [item for item in blueprint.relationships if item.metadata.get(META.created)]
    detail = [item for item in blueprint.evidence if item["kind"] in _EVIDENCE]
    if not (hidden or added or detail):
        return blueprint
    return replace(
        blueprint,
        components={key: item for key, item in blueprint.components.items() if key not in hidden},
        relationships=[item for item in blueprint.relationships
                       if not item.metadata.get(META.created) and item.source not in hidden and item.target not in hidden],
        evidence=[item for item in blueprint.evidence if item["kind"] not in _EVIDENCE],
    )
