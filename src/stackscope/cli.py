from __future__ import annotations

import argparse
import json
import sys
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import CONFIG, ICONS
from .icons import fetch_pack, user_icon_directory
from .model.persistence import build_default_view_state, load_blueprint, load_view_state, save_blueprint, save_view_state
from .model.summary import summarised
from .render import render_flow, render_html, render_json, render_map, render_markdown, render_mermaid, render_svg, render_system
from .scan import query_blueprint, scan_path
from .scan.inventory import take_inventory
from .scan.supported import supported_text
from .scan.inventory_report import Progress, summary as inventory_summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stackscope", description="Architecture discovery and blueprinting CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan_parser = subparsers.add_parser("scan", help="Scan a path and print a summary")
    scan_parser.add_argument("source", help="Directory to scan")
    scan_parser.add_argument("--json-out", help="Write JSON model to a file")
    scan_parser.add_argument("--view-out", help="Write editable view-state JSON to a file")
    scan_parser.add_argument("--bundle-out", help="Write a combined blueprint+view JSON bundle to a file")
    scan_parser.add_argument("--markdown-out", help="Write markdown summary to a file")
    scan_parser.add_argument("--mermaid-out", help="Write Mermaid diagram to a file")

    draw_parser = subparsers.add_parser("draw", help="Draw the inferred architecture")
    draw_parser.add_argument("source", help="Directory to scan or saved blueprint/bundle JSON to load")
    draw_parser.add_argument("--format", choices=["mermaid", "markdown", "html", "svg", "system", "flow", "map"], help="Default: mermaid, or map with --agent")
    draw_parser.add_argument("--view", help="Optional view-state JSON to load")
    draw_parser.add_argument("--out", help="Write the rendered output to a file")
    draw_parser.add_argument("--declare", help="Declarations file, instead of stackscope.json in the project")

    draw_parser.add_argument("--agent", "-agent", nargs="?", const="local", metavar="PROVIDER[:MODEL]",
                             help="Polish a map offline by default. Choose openai, claude, gemini, grok or ollama "
                                  "to send numbered graph topology to a model")
    draw_parser.add_argument("--agent-mode", choices=["polish", "discover", "full"],
                             help="Order the map (default), investigate connections, or do both")
    draw_parser.add_argument("--agent-report", help="Write the agent JSON report to a file")
    draw_parser.add_argument("--accept", action="append", default=[], metavar="ID",
                             help="Apply a reviewed discovery suggestion (repeat for more)")
    draw_parser.add_argument("--agent-share-code", action="store_true",
                             help="Send matching call and assignment lines to the selected model")
    draw_parser.add_argument("--bundle-out", help="Save the drawn blueprint and view as a replayable bundle")
    draw_parser.add_argument("--agent-model", "--model", help="Model identifier for the selected provider")
    draw_parser.add_argument("--agent-iterations", type=int, choices=range(1, 6), help="Maximum passes (local 3, model 1)")
    draw_parser.add_argument("--view-out", help="Save the reusable map view as JSON")

    export_parser = subparsers.add_parser("export", help="Export a rendered blueprint")
    export_parser.add_argument("source", help="Directory to scan or saved blueprint/bundle JSON to load")
    export_parser.add_argument("--format", choices=["json", "view", "bundle", "markdown", "mermaid", "html", "svg", "system", "flow", "map"], default="json")
    export_parser.add_argument("--view", help="Optional view-state JSON to load")
    export_parser.add_argument("--out", help="Write the exported output to a file")

    preview_parser = subparsers.add_parser("preview", help="Serve a browser preview of the inferred architecture")
    preview_parser.add_argument("source", help="Directory to scan or saved blueprint/bundle JSON to load")
    preview_parser.add_argument("--view", help="Optional view-state JSON to load")
    preview_parser.add_argument("--host", default="127.0.0.1", help="Host to bind the preview server to")
    preview_parser.add_argument("--port", type=int, default=CONFIG["preview_port"], help="Port to bind the preview server to")

    query_parser = subparsers.add_parser("query", help="Query the inferred model")
    query_parser.add_argument("source", help="Directory to scan or saved blueprint/bundle JSON to load")
    query_parser.add_argument("query", help="Query expression such as components, relationships, type:service")

    icons_parser = subparsers.add_parser("icons", help="Fetch vendor icon packs")
    icons_parser.add_argument("action", choices=["fetch"])
    icons_parser.add_argument("pack", choices=sorted(ICONS["packs"]))
    icons_parser.add_argument("--accept-terms", action="store_true", help="Accept the vendor's icon terms")

    inventory_parser = subparsers.add_parser("inventory", help="Count and read every file, and show what refers to what")
    inventory_parser.add_argument("source", help="Directory to read")
    inventory_parser.add_argument("--out", help="Write every file and reference as JSON")

    subparsers.add_parser("supported", help="List the supported file types, package files and technologies")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "draw":
        args.format = args.format or ("map" if args.agent else "mermaid")
        if (args.agent or args.view_out) and args.format != "map":
            parser.error("--agent and --view-out require --format map")
        if (args.agent_mode or args.agent_iterations or args.agent_model or args.agent_report) and not args.agent:
            parser.error("agent options require --agent")
        discovery = args.agent_mode in ("discover", "full")
        if (args.accept or args.agent_share_code) and not discovery:
            parser.error("--accept and --agent-share-code require discover or full mode")
        if discovery and not Path(args.source).is_dir():
            parser.error("discovery requires a project directory")
        if args.agent_mode == "discover" and args.agent_iterations:
            parser.error("--agent-iterations controls layout in polish or full mode")
        outputs = [Path(path).resolve() for path in (args.out, args.view_out, args.bundle_out, args.agent_report) if path]
        if len(set(outputs)) != len(outputs):
            parser.error("choose a different file for each output")
        if args.agent:
            from .agent import polish, select_model

            try:
                provider, model = select_model(args.agent, args.agent_model)
            except ValueError as error:
                parser.error(str(error))
            if args.agent_share_code and provider == "local":
                parser.error("--agent-share-code requires a model provider")
            iterations = args.agent_iterations or (3 if provider == "local" else 1)
    if args.command == "supported":
        print(supported_text())
        return 0
    if args.command == "inventory":
        try:
            found = take_inventory(args.source, Progress())
        except ValueError as error:
            raise SystemExit(f"stackscope: {error}") from error
        if args.out:
            _write_output(Path(args.out), json.dumps(found, indent=2))
        print(inventory_summary(found))
        return 0
    if args.command == "icons":
        count = fetch_pack(args.pack, args.accept_terms)
        print(f"Saved {count} icons to {user_icon_directory() / args.pack}")
        return 0
    try:
        blueprint = _load_source(args.source, getattr(args, "declare", None))
        view_state = _load_view_state_arg(args.source, getattr(args, "view", None), blueprint)
    except ValueError as error:
        raise SystemExit(f"stackscope: {error}") from error

    if args.command == "scan":
        if args.json_out:
            save_blueprint(args.json_out, blueprint)
        if args.view_out:
            save_view_state(args.view_out, view_state)
        if args.bundle_out:
            _write_output(Path(args.bundle_out), _render_bundle(blueprint, view_state))
        if args.markdown_out:
            _write_output(Path(args.markdown_out), render_markdown(blueprint))
        if args.mermaid_out:
            _write_output(Path(args.mermaid_out), render_mermaid(blueprint))

        parts = summarised(blueprint)
        summary = {
            "name": blueprint.name,
            "root_path": blueprint.root_path,
            "component_count": len(parts.components),
            "relationship_count": len(parts.relationships),
            "component_types": sorted({component.type for component in parts.components.values()}),
        }
        print(json.dumps(summary, indent=2))
        return 0

    if args.command == "draw":
        if args.agent:
            try:
                if discovery:
                    from .agent.discovery import discover

                    blueprint, report = discover(blueprint, provider, model, args.accept, args.agent_share_code)
                    if args.agent_mode == "full":
                        view_state, report["layout"] = polish(blueprint, view_state, provider, iterations, model)
                else:
                    view_state, report = polish(blueprint, view_state, provider, iterations, model)
            except ValueError as error:
                raise SystemExit(f"stackscope: {error}") from error
            if args.agent_report:
                _write_output(Path(args.agent_report), json.dumps(report, indent=2))
            else:
                print(json.dumps(report), file=sys.stderr)
        rendered = _render_output(blueprint, args.format, view_state)
        if args.view_out:
            save_view_state(args.view_out, view_state)
        if args.bundle_out:
            _write_output(Path(args.bundle_out), _render_bundle(blueprint, view_state))
        if args.out:
            _write_output(Path(args.out), rendered)
        else:
            print(rendered)
        return 0

    if args.command == "export":
        rendered = _render_output(blueprint, args.format, view_state)
        if args.out:
            _write_output(Path(args.out), rendered)
        else:
            print(rendered)
        return 0

    if args.command == "preview":
        return _serve_preview(blueprint, view_state, args.host, args.port)

    rows = query_blueprint(blueprint, args.query)
    print(json.dumps(rows, indent=2))
    return 0


def _write_output(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")


def _render_output(blueprint, output_format: str, view_state=None) -> str:
    if output_format == "json":
        return render_json(blueprint)
    if output_format == "view":
        return json.dumps(view_state.to_dict(), indent=2)
    if output_format == "bundle":
        return _render_bundle(blueprint, view_state)
    if output_format == "markdown":
        return render_markdown(blueprint)
    if output_format == "html":
        return render_html(blueprint, view_state)
    if output_format == "map":
        return render_map(blueprint, view_state)
    if output_format in ("system", "flow"):
        try:
            return render_flow(blueprint) if output_format == "flow" else render_system(blueprint)
        except ValueError as error:
            raise SystemExit(str(error)) from error
    if output_format == "svg":
        return render_svg(blueprint, view_state)
    return render_mermaid(blueprint)


def _serve_preview(blueprint, view_state, host: str, port: int) -> int:
    with tempfile.TemporaryDirectory(prefix="stackscope-preview-") as temp_dir:
        output_path = Path(temp_dir) / "index.html"
        output_path.write_text(render_html(blueprint, view_state), encoding="utf-8")
        handler = partial(SimpleHTTPRequestHandler, directory=temp_dir)
        with ThreadingHTTPServer((host, port), handler) as server:
            print(f"Preview available at http://{host}:{port}")
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    return 0


def _load_source(source: str, declarations: str | None = None):
    source_path = Path(source)
    if source_path.is_file() and source_path.suffix.lower() == ".json":
        if declarations is not None:
            raise ValueError("--declare requires a project directory")
        return load_blueprint(source_path)
    return scan_path(source, declarations)


def _load_view_state_arg(source: str, view_path: str | None, blueprint):
    if view_path:
        return load_view_state(view_path)
    source_path = Path(source)
    if source_path.is_file() and source_path.suffix.lower() == ".json":
        loaded = load_view_state(source_path)
        if loaded.nodes or loaded.hidden_components or loaded.metadata.get("map_order"):
            return loaded
    return build_default_view_state(blueprint)


def _render_bundle(blueprint, view_state) -> str:
    return json.dumps(
        {
            "blueprint": blueprint.to_dict(),
            "view_state": view_state.to_dict(),
        },
        indent=2,
    )


if __name__ == "__main__":
    raise SystemExit(main())
