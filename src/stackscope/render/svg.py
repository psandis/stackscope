"""Static SVG diagram. Measures come from config/style.json, the style block from templates/svg-head.svg."""

from __future__ import annotations

from html import escape
from pathlib import Path
from string import Template

from ..config import STYLE
from ..model import Blueprint
from ..model.persistence import ViewState
from ..model.persistence import build_default_view_state
from .style import component_display_name
from .style import component_provider
from .paint import paint
from .routing import route
from ..model.summary import summarised
from .style import icon_data_uri


SVG = STYLE["svg"]
HEAD = Path(__file__).resolve().parents[1] / "templates" / "svg-head.svg"


def render_svg(blueprint: Blueprint, view_state: ViewState | None = None) -> str:
    blueprint = summarised(blueprint)
    resolved_view = view_state or build_default_view_state(blueprint)
    visible_components = sorted(blueprint.components.values(), key=lambda item: item.id)
    positions, width, height, group_titles = _svg_layout(blueprint, resolved_view)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(blueprint.name)} architecture diagram">',
        _head(),
    ]

    band = SVG["band"]
    for group in group_titles:
        parts.append(f'<text class="group-title" x="{group["x"]}" y="{SVG["title_y"]}">{escape(group["title"])}</text>')
        parts.append(f'<rect class="group-band" x="{group["x"] - band["inset"]}" y="{band["top"]}" width="{band["width"]}" height="{height - band["trim"]}" rx="{band["radius"]}"></rect>')

    # One line per pair of boxes; every relationship of the pair is named on it.
    pairs: dict[tuple[str, str], list[str]] = {}
    for relationship in blueprint.relationships:
        if relationship.source in positions and relationship.target in positions:
            pairs.setdefault((relationship.source, relationship.target), []).append(relationship.label or relationship.type)
    routes = route(positions, list(pairs), {**STYLE["routing"], **SVG["routing"]})
    for points in routes.values():
        parts.append(f'<path class="edge-path" d="M {" L ".join(f"{x:.0f} {y:.0f}" for x, y in points)}"></path>')
    for pair, points in routes.items():
        x, y = points[-1][0] - SVG["label_inset"], points[-1][1] - SVG["label_rise"]
        for index, label in enumerate(reversed(list(dict.fromkeys(pairs[pair])))):
            parts.append(f'<text class="edge-label" x="{x:.0f}" y="{y - index * SVG["label_line"]:.0f}" text-anchor="end">{escape(label)}</text>')

    for component in visible_components:
        position = positions.get(component.id)
        if position is None:
            continue
        parts.append(_svg_node_markup(component, position))

    parts.append("</svg>")
    return paint("\n".join(parts), STYLE["colours"])


def _head() -> str:
    marker = SVG["marker"]
    return Template(HEAD.read_text(encoding="utf-8").rstrip("\n")).substitute(
        SVG["font_size"],
        font=SVG["font_family"],
        bold=SVG["bold"],
        tracking=SVG["title_tracking"],
        band_dash=SVG["band_dash"],
        edge_width=SVG["edge_width"],
        marker_size=marker["size"],
        marker_half=marker["size"] // 2,
        ref_x=marker["ref_x"],
        ref_y=marker["ref_y"],
    )


def _svg_layout(blueprint: Blueprint, view_state: ViewState) -> tuple[dict[str, dict[str, int | str]], int, int, list[dict[str, int | str]]]:
    groups = [(title, set(types)) for title, types in STYLE["lanes"]]
    hidden = set(view_state.hidden_components)
    visible_components = [item for item in blueprint.components.values() if item.id not in hidden]
    ordered_groups: list[tuple[str, list]] = []
    grouped_ids: set[str] = set()
    for title, types in groups:
        members = [component for component in sorted(visible_components, key=lambda item: item.id) if component.type in types]
        if members:
            ordered_groups.append((title, members))
            grouped_ids.update(component.id for component in members)
    ungrouped = [component for component in sorted(visible_components, key=lambda item: item.id) if component.id not in grouped_ids]
    if ungrouped:
        ordered_groups.append((STYLE["fallback_lane"], ungrouped))

    seeded = view_state.nodes
    layout = STYLE["layout"]
    margins, column_width, row_gap = layout["margins"], layout["column_width"], layout["row_gap"]
    positions: dict[str, dict[str, int | str]] = {}
    for column_index, (title, members) in enumerate(ordered_groups):
        base_x = margins["left"] + column_index * column_width
        for row_index, component in enumerate(members):
            size = _svg_node_size(component)
            seeded_node = seeded.get(component.id)
            center_x = seeded_node.x if seeded_node else base_x + size["width"] // 2
            center_y = seeded_node.y if seeded_node else margins["top"] + row_index * row_gap + size["height"] // 2
            x = round(center_x - size["width"] / 2)
            y = round(center_y - size["height"] / 2)
            positions[component.id] = {
                "x": x,
                "y": y,
                "width": size["width"],
                "height": size["height"],
                "center_x": round(x + size["width"] / 2),
                "center_y": round(y + size["height"] / 2),
                "group": title,
            }
    widths = [int(position["x"]) + int(position["width"]) for position in positions.values()]
    heights = [int(position["y"]) + int(position["height"]) for position in positions.values()]
    width = max(layout["min_width"], (max(widths) if widths else 0) + margins["right"])
    height = max(layout["min_height"], (max(heights) if heights else 0) + margins["bottom"])
    group_titles = [{"title": title, "x": margins["left"] + index * column_width} for index, (title, _) in enumerate(ordered_groups)]
    return positions, width, height, group_titles


def _svg_node_size(component) -> dict[str, int]:
    # A box with an icon holds more, so it is taller.
    shape = STYLE["shapes"].get(component.type, STYLE["shapes"]["default"])
    width, height = STYLE["icon_node_size"] if icon_data_uri(component) else shape["size"]
    return {"width": width, "height": height}


def _svg_node_colors(component) -> tuple[str, str]:
    if component.type == "cloud":
        fill, stroke = STYLE["cloud_colours"][component_provider(component) or "generic"]
        return fill, stroke
    shape = STYLE["shapes"].get(component.type, {})
    if "fill" not in shape:
        shape = STYLE["shapes"]["default"]
    return shape["fill"], shape["stroke"]


def _svg_node_markup(component, position: dict[str, int | str]) -> str:
    x = int(position["x"])
    y = int(position["y"])
    width = int(position["width"])
    height = int(position["height"])
    center_x = int(position["center_x"])
    fill, stroke = _svg_node_colors(component)
    label = escape(component_display_name(component))
    subtitle = escape(component.type)
    provider = component_provider(component).upper()
    icon_uri = icon_data_uri(component)
    provider_markup = ""
    if provider and not icon_uri:
        badge = SVG["badge"]
        badge_x = x + width - badge["right"]
        badge_y = y + badge["top"]
        provider_markup = (
            f'<rect x="{badge_x}" y="{badge_y}" width="{badge["width"]}" height="{badge["height"]}" rx="{badge["radius"]}" fill="§surface§" fill-opacity="{badge["opacity"]}" stroke="§badge_stroke§"></rect>'
            f'<text class="provider-badge" x="{badge_x + badge["width"] // 2}" y="{badge_y + badge["text_y"]}" text-anchor="middle">{escape(provider)}</text>'
        )

    title = f"<title>{escape(component.id)}</title>"
    label_y = y + SVG["label_y"]
    subtitle_y = y + height - SVG["subtitle_rise"]
    label_size = subtitle_size = icon_markup = ""
    if icon_uri:
        icon = SVG["icon"]
        icon_size = min(width - icon["margin"], icon["size"])
        icon_x = center_x - icon_size / 2
        icon_markup = (
            f'<circle cx="{center_x}" cy="{y + icon["halo_y"]}" r="{icon["halo_radius"]}" fill="§surface§" fill-opacity="{icon["halo_fill_opacity"]}" stroke="{stroke}" stroke-opacity="{icon["halo_stroke_opacity"]}" stroke-width="{icon["halo_width"]}"></circle>'
            f'<image href="{icon_uri}" x="{icon_x}" y="{y + icon["top"]}" width="{icon_size}" height="{icon_size}" preserveAspectRatio="xMidYMid meet"></image>'
        )
        label_y = y + SVG["icon_label_y"]
        subtitle_y = y + height - SVG["icon_subtitle_rise"]
        label_size = f' style="font-size:{SVG["font_size"]["icon_label"]}px;"'
        subtitle_size = f' style="font-size:{SVG["font_size"]["icon_subtitle"]}px;"'
    label_markup = f'<text class="node-label" x="{center_x}" y="{label_y}" text-anchor="middle"{label_size}>{label}</text>'
    subtitle_markup = f'<text class="node-subtitle" x="{center_x}" y="{subtitle_y}" text-anchor="middle"{subtitle_size}>{subtitle}</text>'

    if icon_uri:
        hit = SVG["hit"]
        hitbox = f'<rect x="{x + hit["x"]}" y="{y + hit["y"]}" width="{width - 2 * hit["x"]}" height="{height - 2 * hit["y"]}" rx="{hit["radius"]}" fill="§surface§" stroke="{stroke}" stroke-width="{SVG["node_stroke"]}"></rect>'
        return f"<g>{title}{hitbox}{icon_markup}{provider_markup}{label_markup}{subtitle_markup}</g>"

    shape = _svg_shape(component, x, y, width, height, center_x, f'fill="{fill}" stroke="{stroke}" stroke-width="{SVG["node_stroke"]}"')
    return f"<g>{title}{shape}{provider_markup}{label_markup}{subtitle_markup}</g>"


def _svg_shape(component, x: int, y: int, width: int, height: int, center_x: int, paint_attributes: str) -> str:
    if component.type == "cloud":
        return f'<path d="{_cloud_path(x, y)}" {paint_attributes}></path>'
    if component.type == "gateway":
        point = SVG["gateway_point"]
        points = f"{x + point},{y} {x + width - point},{y} {x + width},{y + height // 2} {x + width - point},{y + height} {x + point},{y + height} {x},{y + height // 2}"
        return f'<polygon points="{points}" {paint_attributes}></polygon>'
    if component.type == "storage":
        box = SVG["storage"]
        d = (
            f"M {x + box['left']} {y + box['top']} L {x + box['tab_start']} {y + box['top']} L {x + box['tab_end']} {y + box['tab_top']} "
            f"L {x + width - box['right']} {y + box['tab_top']} L {x + width - box['bottom_right']} {y + height - box['bottom']} "
            f"L {x + box['bottom_left']} {y + height - box['bottom']} Z"
        )
        return f'<path d="{d}" {paint_attributes}></path>'
    if component.type == "datastore":
        can = SVG["datastore"]
        inset, ry = can["inset"], can["cap_ry"]
        rx = (width - 2 * inset) / 2
        return (
            f'<ellipse cx="{center_x}" cy="{y + can["cap_top"]}" rx="{rx}" ry="{ry}" {paint_attributes}></ellipse>'
            f'<rect x="{x + inset}" y="{y + can["cap_top"]}" width="{width - 2 * inset}" height="{height - can["cap_top"] - can["cap_bottom"]}" {paint_attributes}></rect>'
            f'<ellipse cx="{center_x}" cy="{y + height - can["cap_bottom"]}" rx="{rx}" ry="{ry}" {paint_attributes}></ellipse>'
        )
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{SVG["radius"]}" {paint_attributes}></rect>'


def _cloud_path(x: int, y: int) -> str:
    """The cloud outline of the settings, moved to (x, y)."""
    steps = []
    for command, *numbers in SVG["cloud"]:
        pairs = ", ".join(f"{x + px} {y + py}" for px, py in zip(numbers[::2], numbers[1::2]))
        steps.append(f"{command} {pairs}")
    return " ".join(steps) + " Z"
