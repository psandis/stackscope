"""What the map is made of: its settings (config/map.json) and the boxes and views it consists of."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..config.loader import _load

VIEW = _load("map.json")
BOX, FONT, WEIGHT, OFFSET = VIEW["boxes"], VIEW["fonts"], VIEW["weights"], VIEW["offsets"]
STYLE, VIEW_ID, SHAPE, FRAME = VIEW["styles"], VIEW["ids"], VIEW["shape"], VIEW["frame_kinds"]


@dataclass
class Box:
    title: str
    path: str
    detail: str
    kind: str
    x: float = 0
    y: float = 0
    external: bool = False
    hidden: bool = False  # the whole project: its frame stands for it
    opens: str = ""  # the view that shows what is inside


class Curve(list):
    """The four points of a curved line: its ends and the two points it bends towards. Any other line is straight
    pieces from point to point."""


@dataclass
class Map:
    boxes: dict[str, Box]
    routes: list[tuple[str, str, list[tuple[float, float]], list[str], str]]
    notes: list[str] = field(default_factory=list)
    files: int = 0
    width: float = 0
    height: float = 0
    frames: list[tuple[str, float, float, float, float]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    title: str = ""
    parent: str = ""  # the view this one was opened from
    views: dict = field(default_factory=dict)
