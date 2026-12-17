"""Draws the map as one SVG: a group for each view, and the browser script that opens and highlights them."""

from __future__ import annotations

import json
import math
import posixpath
from html import escape
from pathlib import Path

from ..model import Blueprint
from ..model.vocabulary import LINK
from .map_data import FONT, FRAME, OFFSET, SHAPE, STYLE, VIEW, VIEW_ID, WEIGHT, Curve, Map
from .map_view import build_map


def render_map(blueprint: Blueprint, view_state=None) -> str:
    drawing = build_map(blueprint, view_state)
    colours, arrow = VIEW["colours"], VIEW["arrow"]
    size = arrow["size"]
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{drawing.width:.0f}" height="{drawing.height:.0f}" '
        f'viewBox="0 0 {drawing.width:.0f} {drawing.height:.0f}" font-family="{escape(VIEW["font"])}">',
        "<defs>" + "".join(
            f'<marker id="arrow-{kind}" markerWidth="{size}" markerHeight="{size}" refX="{arrow["ref_x"]}" refY="{arrow["ref_y"]}" '
            f'orient="auto-start-reverse" markerUnits="userSpaceOnUse">'
            f'<path d="M0 0 L{size} {arrow["ref_y"]} L0 {size} z" fill="{colours[kind]}"/></marker>'
            for kind in VIEW["line_kinds"]) + "</defs>",
        f'<rect width="100%" height="100%" fill="{colours["background"]}"/>',
    ]
    for identity, view in [(VIEW_ID["top"], drawing), *drawing.views.items()]:
        hidden = "" if identity == VIEW_ID["top"] else ' display="none"'
        out.append(f'<g class="view" id="{identity}" data-width="{view.width:.0f}" data-height="{view.height:.0f}"{hidden}>')
        out += _draw(view, identity, blueprint.name)
        out.append("</g>")
    out.append(f"<script><![CDATA[{_script()}]]></script></svg>")
    return "".join(out)


def _script() -> str:
    """The browser script, with its settings written in front of it."""
    light = VIEW["highlight"]
    settings = {"dimLine": light["dim_line"], "dimBox": light["dim_box"], "extraWidth": light["extra_width"]}
    code = (Path(__file__).resolve().parents[1] / "static" / "js" / VIEW["script"]).read_text(encoding="utf-8")
    return f"const SETTINGS = {json.dumps(settings)};\n{code}"


def _toolbar(width: float) -> str:
    """Search, show only the selection, show all. Every view has one, at the right edge."""
    bar, colours, texts = VIEW["toolbar"], VIEW["colours"], VIEW["texts"]
    look = {"text": colours["toolbar_text"], "border": colours["toolbar_border"], "background": colours["toolbar_background"]}
    x, y = width - VIEW["margin"] - bar["width"], VIEW["margin"] + OFFSET["toolbar"]
    return (
        f'<foreignObject class="toolbar" x="{x:.0f}" y="{y:.0f}" width="{bar["width"]}" height="{bar["height"]}">'
        f'<div xmlns="http://www.w3.org/1999/xhtml" style="{escape(bar["bar_style"].format(**look))}">'
        f'<input class="search" type="search" placeholder="{escape(texts["search"])}" style="{escape(bar["search_style"].format(**look))}"/>'
        f'<label style="{escape(bar["label_style"])}"><input class="isolate" type="checkbox"/> {escape(texts["isolate"])}</label>'
        f'<button class="clear" type="button" style="{escape(bar["button_style"].format(**look))}">{escape(texts["clear"])}</button>'
        "</div></foreignObject>"
    )


def _draw(drawing: Map, identity: str, name: str) -> list[str]:
    colours, texts, size = VIEW["colours"], VIEW["texts"], VIEW["layout"]
    margin, inset = VIEW["margin"], VIEW["text_inset"]

    def text(x: float, y: float, value: str, font: int, fill: str, weight: int = WEIGHT["normal"]) -> str:
        return f'<text x="{x:.0f}" y="{y:.0f}" font-size="{font}" font-weight="{weight}" fill="{fill}">{escape(value)}</text>'

    def opener(x: float, y: float, value: str, target: str, font: int, owner: str = "") -> str:
        """A link that opens another view. owner is the box it belongs to; the link hides with it."""
        belongs = f' data-for="{escape(owner)}"' if owner else ""
        return (f'<g class="open" data-view="{target}"{belongs} style="cursor:pointer">'
                f'{text(x, y, value, font, colours["folder_stroke"], WEIGHT["bold"])}</g>')

    broker = any(kind == FRAME["broker"] for kind, *_ in drawing.frames)
    if identity == VIEW_ID["top"]:
        out = [text(margin, margin + OFFSET["title"], texts["title"].format(name=name), FONT["title"], colours["heading"], WEIGHT["bold"]),
               text(margin, margin + OFFSET["subtitle"], texts["subtitle_broker" if broker else "subtitle"].format(files=drawing.files),
                    FONT["subtitle"], colours["muted"])]
    else:
        back = drawing.parent or VIEW_ID["top"]
        out = [text(margin, margin + OFFSET["view_title"], drawing.title, FONT["view_title"], colours["heading"], WEIGHT["bold"]),
               opener(margin, margin + OFFSET["back"], texts["back"], back, FONT["back"])]
    for kind, title, x, y, frame_width, frame_height in drawing.frames:
        out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{frame_width:.0f}" height="{frame_height:.0f}" rx="{SHAPE["frame_radius"]}" '
                   f'fill="{colours[kind]}" stroke="{colours[kind + VIEW["stroke_suffix"]]}" stroke-width="{SHAPE["frame_stroke"]}"/>')
        out.append(text(x + inset, y + OFFSET["frame_title"], title, FONT["frame"], colours["heading"], WEIGHT["bold"]))
    look = VIEW["lines"]
    opacity = look["dense_opacity"] if len(drawing.routes) > look["dense_count"] else 1
    for source, target, points, evidence, kind in drawing.routes:
        width = min(look["width"] + look["width_step"] * math.log2(max(len(evidence), 1)), look["max_width"])
        line = kind if kind in VIEW["line_kinds"] else STYLE["plain"]
        if isinstance(points, Curve):
            (x1, y1), (c1, d1), (c2, d2), (x2, y2) = points
            path = f"M {x1:.0f} {y1:.0f} C {c1:.0f} {d1:.0f} {c2:.0f} {d2:.0f} {x2:.0f} {y2:.0f}"
        else:
            path = "M " + " L ".join(f"{x:.0f} {y:.0f}" for x, y in points)
        start = f' marker-start="url(#arrow-{line})"' if kind == STYLE["both"] else ""
        dash = f' stroke-dasharray="{VIEW["dash"]}"' if kind == LINK.starts_after else ""
        shown = "\n".join(evidence[: VIEW["evidence_shown"]])
        out.append(f'<path class="link" data-from="{escape(source)}" data-to="{escape(target)}" d="{path}" fill="none" '
                   f'stroke="{colours[line]}" stroke-width="{width:.1f}" stroke-opacity="{opacity}" data-width="{width:.1f}" '
                   f'data-opacity="{opacity}" marker-end="url(#arrow-{line})"{start}{dash}>'
                   f"<title>{escape(shown)}</title></path>")
    for key, box in drawing.boxes.items():
        if box.hidden:
            continue
        label = escape(f"{box.title} {box.path}".lower())
        out.append(f'<g class="node" data-id="{escape(key)}" data-label="{label}" style="cursor:pointer">')
        out.append(f'<rect x="{box.x:.0f}" y="{box.y:.0f}" width="{size["card_width"]}" height="{size["card_height"]}" rx="{SHAPE["box_radius"]}" '
                   f'fill="{colours[box.kind]}" stroke="{colours[box.kind + VIEW["stroke_suffix"]]}" stroke-width="{SHAPE["box_stroke"]}"><title>{escape(box.path)}</title></rect>')
        out.append(text(box.x + inset, box.y + VIEW["title_baseline"], _clip(box.title, VIEW["title_chars"]), FONT["box_title"], colours["heading"], WEIGHT["bold"]))
        out.append(text(box.x + inset, box.y + VIEW["path_baseline"], _clip(box.path, VIEW["path_chars"]), FONT["box_path"], colours["muted"]))
        out.append(text(box.x + inset, box.y + VIEW["detail_baseline"], box.detail, FONT["box_detail"], colours["muted"]))
        out.append("</g>")
        if box.opens:
            out.append(opener(box.x + size["card_width"] - VIEW["open_width"], box.y + VIEW["detail_baseline"],
                              texts["open"], box.opens, FONT["opener"], owner=key))
    out.append(_toolbar(drawing.width))
    for number, note in enumerate(reversed(drawing.notes)):
        shown = note if len(note) <= VIEW["footer_chars"] else note[: VIEW["footer_chars"] - 1] + VIEW["ellipsis"]
        out.append(text(margin, drawing.height - margin - number * VIEW["footer_line"], shown, FONT["note"], colours["muted"]))
    return out


def _clip(value: str, length: int) -> str:
    if len(value) <= length:
        return value
    mark = VIEW["ellipsis"]
    # A path keeps its end, which tells more; other text keeps its start.
    return mark + value[-(length - 1):] if posixpath.sep in value else value[: length - 1] + mark
