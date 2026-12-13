"""Static SVG diagram."""

from __future__ import annotations

from html import escape
from ..model import Blueprint
from ..model.persistence import ViewState
from ..model.persistence import build_default_view_state
from .style import component_display_name
from .style import component_provider
from .style import icon_data_uri


def render_svg(blueprint: Blueprint, view_state: ViewState | None = None) -> str:
    resolved_view = view_state or build_default_view_state(blueprint)
    visible_components = sorted(blueprint.components.values(), key=lambda item: item.id)
    positions, width, height, group_titles = _svg_layout(blueprint, resolved_view)
    relationship_items = [
        {
            "key": f"{relationship.source}|{relationship.type}|{relationship.target}",
            "source": relationship.source,
            "target": relationship.target,
            "label": relationship.label or relationship.type,
        }
        for relationship in blueprint.relationships
        if relationship.source in positions and relationship.target in positions
    ]

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(blueprint.name)} architecture diagram">',
        "<defs>",
        '<marker id="arrowhead" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#47667b"></path></marker>',
        "</defs>",
        "<style>",
        ".group-title { font: 700 12px ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; letter-spacing: 0.14em; text-transform: uppercase; fill: #4f6775; }",
        ".group-band { fill: rgba(255,255,255,0.38); stroke: rgba(148,163,184,0.24); stroke-dasharray: 6 8; }",
        ".edge-path { fill: none; stroke: #47667b; stroke-width: 1.8; marker-end: url(#arrowhead); }",
        ".edge-label { font: 11px ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; fill: #3f5563; }",
        ".node-label { font: 700 14px ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; fill: #10212b; }",
        ".node-subtitle { font: 11px ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; fill: #4f6775; }",
        ".provider-badge { font: 700 10px ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; fill: #355468; }",
        "</style>",
    ]

    for group in group_titles:
        parts.append(f'<text class="group-title" x="{group["x"]}" y="28">{escape(group["title"])}</text>')
        parts.append(f'<rect class="group-band" x="{group["x"] - 16}" y="40" width="224" height="{height - 88}" rx="24"></rect>')

    for relationship in relationship_items:
        source = positions[relationship["source"]]
        target = positions[relationship["target"]]
        start_x = source["x"] + source["width"]
        start_y = source["center_y"]
        end_x = target["x"]
        end_y = target["center_y"]
        curve = max(40, abs(end_x - start_x) * 0.35)
        path_d = f"M {start_x} {start_y} C {start_x + curve} {start_y}, {end_x - curve} {end_y}, {end_x} {end_y}"
        label_x = round((source["x"] + source["width"] + target["x"]) / 2)
        label_y = round((source["center_y"] + target["center_y"]) / 2) - 8
        parts.append(f'<path class="edge-path" d="{path_d}"></path>')
        parts.append(f'<text class="edge-label" x="{label_x}" y="{label_y}" text-anchor="middle">{escape(relationship["label"])}</text>')

    for component in visible_components:
        position = positions.get(component.id)
        if position is None:
            continue
        parts.append(_svg_node_markup(component, position))

    parts.append("</svg>")
    return "\n".join(parts)


def _svg_layout(blueprint: Blueprint, view_state: ViewState) -> tuple[dict[str, dict[str, int | str]], int, int, list[dict[str, int | str]]]:
    groups = [
        ("Delivery", {"pipeline", "automation"}),
        ("Application", {"application", "service", "gateway"}),
        ("Data", {"datastore", "storage"}),
        ("Platform", {"cloud", "infrastructure", "configuration"}),
        ("Edge", {"integration", "library"}),
    ]
    visible_components = list(blueprint.components.values())
    ordered_groups: list[tuple[str, list]] = []
    grouped_ids: set[str] = set()
    for title, types in groups:
        members = [component for component in sorted(visible_components, key=lambda item: item.id) if component.type in types]
        if members:
            ordered_groups.append((title, members))
            grouped_ids.update(component.id for component in members)
    ungrouped = [component for component in sorted(visible_components, key=lambda item: item.id) if component.id not in grouped_ids]
    if ungrouped:
        ordered_groups.append(("Other", ungrouped))

    seeded = view_state.nodes
    margins = {"left": 72, "top": 72, "right": 88, "bottom": 88}
    column_width = 272
    row_gap = 152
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
    width = max(960, (max(widths) if widths else 0) + margins["right"])
    height = max(560, (max(heights) if heights else 0) + margins["bottom"])
    group_titles = [{"title": title, "x": margins["left"] + index * column_width} for index, (title, _) in enumerate(ordered_groups)]
    return positions, width, height, group_titles


def _svg_node_size(component) -> dict[str, int]:
    if component.type == "cloud":
        return {"width": 188, "height": 92}
    if component.type == "gateway":
        return {"width": 188, "height": 88}
    if component.type == "storage":
        return {"width": 184, "height": 82}
    if component.type == "datastore":
        return {"width": 184, "height": 92}
    return {"width": 184, "height": 84}


def _svg_node_colors(component) -> tuple[str, str]:
    provider = component_provider(component)
    if component.type == "gateway":
        return "#edf4ff", "#2563eb"
    if component.type == "storage":
        return "#eefcf4", "#16a34a"
    if component.type == "datastore":
        return "#effcf2", "#22c55e"
    if component.type == "cloud":
        if provider == "aws":
            return "#fff7ed", "#c2410c"
        if provider == "gcp":
            return "#ecfeff", "#0891b2"
        if provider == "azure":
            return "#eff6ff", "#1d4ed8"
        return "#f8fafc", "#64748b"
    return "#ffffff", "#7aa4bd"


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
        badge_x = x + width - 52
        badge_y = y + 10
        provider_markup = (
            f'<rect x="{badge_x}" y="{badge_y}" width="40" height="18" rx="9" fill="#ffffff" fill-opacity="0.86" stroke="rgba(15,35,45,0.14)"></rect>'
            f'<text class="provider-badge" x="{badge_x + 20}" y="{badge_y + 13}" text-anchor="middle">{escape(provider)}</text>'
        )

    title = f"<title>{escape(component.id)}</title>"
    label_y = y + 34
    icon_markup = ""
    if icon_uri:
        icon_size = min(width - 72, 60)
        icon_x = center_x - icon_size / 2
        icon_y = y + 8
        halo_cx = center_x
        halo_cy = y + 38
        icon_markup = (
            f'<circle cx="{halo_cx}" cy="{halo_cy}" r="34" fill="#ffffff" fill-opacity="0.94" stroke="{stroke}" stroke-opacity="0.18" stroke-width="1.5"></circle>'
            f'<image href="{icon_uri}" x="{icon_x}" y="{icon_y}" width="{icon_size}" height="{icon_size}" preserveAspectRatio="xMidYMid meet"></image>'
        )
        label_y = y + 84
    subtitle_y = y + height - (10 if icon_uri else 16)
    label_markup = (
        f'<text class="node-label" x="{center_x}" y="{label_y}" text-anchor="middle"'
        + (f' style="font-size:13px;"' if icon_uri else "")
        + f">{label}</text>"
    )
    subtitle_markup = (
        f'<text class="node-subtitle" x="{center_x}" y="{subtitle_y}" text-anchor="middle"'
        + (f' style="font-size:10px;"' if icon_uri else "")
        + f">{subtitle}</text>"
    )

    if icon_uri:
        hitbox = f'<rect x="{x + 18}" y="{y + 4}" width="{width - 36}" height="{height - 8}" rx="28" fill="transparent" stroke="none"></rect>'
        return f"<g>{title}{hitbox}{icon_markup}{provider_markup}{label_markup}{subtitle_markup}</g>"

    if component.type == "cloud":
        d = (
            f"M {x + 30} {y + 62} C {x + 18} {y + 62}, {x + 12} {y + 50}, {x + 22} {y + 42} "
            f"C {x + 22} {y + 26}, {x + 38} {y + 18}, {x + 54} {y + 22} "
            f"C {x + 62} {y + 10}, {x + 90} {y + 8}, {x + 108} {y + 24} "
            f"C {x + 126} {y + 18}, {x + 148} {y + 28}, {x + 150} {y + 46} "
            f"C {x + 162} {y + 50}, {x + 168} {y + 62}, {x + 156} {y + 70} "
            f"L {x + 32} {y + 70} C {x + 24} {y + 70}, {x + 20} {y + 66}, {x + 30} {y + 62} Z"
        )
        shape = f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="2"></path>'
    elif component.type == "gateway":
        points = f"{x + 26},{y} {x + width - 26},{y} {x + width},{y + height // 2} {x + width - 26},{y + height} {x + 26},{y + height} {x},{y + height // 2}"
        shape = f'<polygon points="{points}" fill="{fill}" stroke="{stroke}" stroke-width="2"></polygon>'
    elif component.type == "storage":
        d = (
            f"M {x + 14} {y + 20} L {x + 58} {y + 20} L {x + 70} {y + 10} "
            f"L {x + width - 14} {y + 10} L {x + width - 24} {y + height - 12} "
            f"L {x + 24} {y + height - 12} Z"
        )
        shape = f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="2"></path>'
    elif component.type == "datastore":
        rx = (width - 28) / 2
        shape = (
            f'<ellipse cx="{center_x}" cy="{y + 18}" rx="{rx}" ry="12" fill="{fill}" stroke="{stroke}" stroke-width="2"></ellipse>'
            f'<rect x="{x + 14}" y="{y + 18}" width="{width - 28}" height="{height - 34}" fill="{fill}" stroke="{stroke}" stroke-width="2"></rect>'
            f'<ellipse cx="{center_x}" cy="{y + height - 16}" rx="{rx}" ry="12" fill="{fill}" stroke="{stroke}" stroke-width="2"></ellipse>'
        )
    else:
        shape = f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="20" fill="{fill}" stroke="{stroke}" stroke-width="2"></rect>'
    return f"<g>{title}{shape}{provider_markup}{label_markup}{subtitle_markup}</g>"
