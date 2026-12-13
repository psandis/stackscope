from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import zipfile
from unittest import TestCase

from stackscope.icons import _extract_svg, fetch_pack
from stackscope.model.persistence import build_default_view_state, save_blueprint, save_view_state
from stackscope.render.flow import build_flow
from stackscope.render.system import build_system
from stackscope.render import render_html, render_json, render_markdown, render_mermaid, render_svg, render_system, render_flow
from stackscope.scan import query_blueprint, scan_path


ROOT = Path(__file__).resolve().parents[1]
SAMPLE_APP = ROOT / "examples" / "sample-app"
SAMPLE_BLUEPRINT = SAMPLE_APP / "blueprint.json"
SAMPLE_VIEW = SAMPLE_APP / "view.json"
SAMPLE_BUNDLE = SAMPLE_APP / "bundle.json"


def _covered(drawing) -> list[str]:
    """Lines or labels that run over a card, and labels that run over each other."""
    boxes = [(card.id, card.x + 1, card.y + 1, card.x + card.width - 1, card.y + card.height - 1) for card in drawing.cards.values()]
    title = ("system title", drawing.system[0] + 22, drawing.system[1] + 12, drawing.system[0] + 320, drawing.system[1] + 34)
    problems = []
    for link, points in drawing.routes:
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            for name, left, top, right, bottom in boxes:
                if min(x1, x2) < right and max(x1, x2) > left and min(y1, y2) < bottom and max(y1, y2) > top:
                    problems.append(f"line {link.source}->{link.target} crosses {name}")
    labels = [(f"label {index}", item.x, item.y, item.x + item.width, item.y + item.height) for index, item in enumerate(drawing.labels)]
    for index, (label, left, top, right, bottom) in enumerate(labels):
        for name, l2, t2, r2, b2 in boxes + [title] + labels[index + 1 :]:
            if left < r2 and right > l2 and top < b2 and bottom > t2:
                problems.append(f"{label} overlaps {name}")
    return problems


def _covered_flow(flow) -> list[str]:
    """Lines that run over a box."""
    problems = []
    for edge, points in flow.routes:
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            for node in flow.cards.values():
                if min(x1, x2) < node.x + node.width - 1 and max(x1, x2) > node.x + 1 \
                        and min(y1, y2) < node.y + node.height - 1 and max(y1, y2) > node.y + 1:
                    problems.append(f"line {edge.source}->{edge.target} crosses {node.id}")
    return problems


class StackscopeTests(TestCase):
    def test_blueprint_json_export_has_expected_top_level_shape(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "stackscope", "export", str(SAMPLE_APP), "--format", "json"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )

        payload = json.loads(result.stdout)
        self.assertEqual(
            sorted(payload.keys()),
            ["components", "evidence", "name", "relationships", "root_path"],
        )
        self.assertIsInstance(payload["components"], list)
        self.assertIsInstance(payload["relationships"], list)

    def test_scan_discovers_expected_components_and_relationships(self) -> None:
        blueprint = scan_path(SAMPLE_APP)

        self.assertIn("postgres", blueprint.components)
        self.assertIn("redis", blueprint.components)
        self.assertIn("github_actions_ci", blueprint.components)
        self.assertIn("sample_app", blueprint.components)
        self.assertNotIn("app", blueprint.components)
        self.assertNotIn("app_upstream", blueprint.components)
        self.assertEqual(blueprint.components["redis"].type, "datastore")
        self.assertEqual(blueprint.components["redis"].technology, "redis")
        self.assertIn("app", blueprint.components["sample_app"].metadata.get("aliases", []))
        self.assertIn("app_upstream", blueprint.components["sample_app"].metadata.get("aliases", []))
        self.assertTrue(any(rel.type == "depends_on" for rel in blueprint.relationships))
        self.assertTrue(any(component.type == "cloud" for component in blueprint.components.values()))
        self.assertNotIn("aws", blueprint.components)
        self.assertIn("cloud_aws", blueprint.components)

    def test_installed_and_built_folders_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for folder, name in ((".", "mine"), ("node_modules/dep", "theirs"), ("dist", "built")):
                (root / folder).mkdir(parents=True, exist_ok=True)
                (root / folder / "package.json").write_text(json.dumps({"name": name}), encoding="utf-8")
            names = {component.name for component in scan_path(root).components.values()}

        self.assertEqual(names, {"mine"})

    def test_projects_are_never_connected_or_merged_by_name(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for project in ("shop", "game"):
                folder = root / project
                (folder / ".git").mkdir(parents=True)
                (folder / ".github" / "workflows").mkdir(parents=True)
                (folder / "package.json").write_text(json.dumps({"name": project}), encoding="utf-8")
                (folder / "docker-compose.yml").write_text("services:\n  db:\n    image: postgres\n", encoding="utf-8")
                (folder / ".github" / "workflows" / "ci.yml").write_text("name: CI\n", encoding="utf-8")
            blueprint = scan_path(root)

        self.assertIn("shop__db", blueprint.components)
        self.assertIn("game__db", blueprint.components)
        for relationship in blueprint.relationships:
            self.assertEqual(relationship.source.split("__")[0], relationship.target.split("__")[0])
        built = {(rel.source, rel.target) for rel in blueprint.relationships if rel.type == "builds"}
        self.assertIn(("shop__github_actions_ci", "shop__shop"), built)
        self.assertNotIn(("shop__github_actions_ci", "game__game"), built)

    def test_renderers_include_expected_content(self) -> None:
        blueprint = scan_path(SAMPLE_APP)

        mermaid = render_mermaid(blueprint)
        markdown = render_markdown(blueprint)
        html = render_html(blueprint)
        svg = render_svg(blueprint)

        self.assertIn("graph TD", mermaid)
        self.assertIn("Architecture Summary", markdown)
        self.assertIn("postgres", markdown)
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("<svg", svg)
        self.assertIn("AWS Cloud", svg)
        self.assertIn("data:image/svg+xml;base64", svg)
        self.assertIn("mermaid.min.js", html)
        self.assertIn('id="diagram-root"', html)
        self.assertIn("sample-app", html)
        self.assertIn("Component Types", html)
        self.assertIn("Sources", html)
        self.assertIn("View", html)
        self.assertIn("Relationships", html)
        self.assertIn('id="sidebar-toggle"', html)
        self.assertIn('id="preview-sidebar"', html)
        self.assertIn("Hide Tools", html)
        self.assertIn('id="copy-link"', html)
        self.assertIn('id="reset-view"', html)
        self.assertIn('id="share-status"', html)
        self.assertIn('id="export-view"', html)
        self.assertIn('id="zoom-in"', html)
        self.assertIn('id="zoom-out"', html)
        self.assertIn('id="zoom-reset"', html)
        self.assertIn('id="coordinate-hud"', html)
        self.assertIn('id="component-search"', html)
        self.assertIn('id="inspector-panel"', html)
        self.assertIn('id="toggle-hide-libraries"', html)
        self.assertIn('id="toggle-hide-delivery"', html)
        self.assertIn("docker-compose", html)
        self.assertIn("window.history.replaceState", html)
        self.assertIn("URLSearchParams", html)
        self.assertIn("explicit SVG layout", html)
        self.assertIn("Select a component to inspect its metadata and relationships.", html)
        self.assertIn("Outgoing", html)
        self.assertIn("Incoming", html)
        self.assertIn("Evidence", html)
        self.assertIn("relationship-item", html)
        self.assertIn('sample_app["sample-app\\n(application)"]', mermaid)
        self.assertNotIn('app["app\\n(service)"]', mermaid)

    def test_env_files_never_leak_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / ".env").write_text("STRIPE_API_KEY=real-secret\n", encoding="utf-8")
            (root / ".env.local").write_text("REDIS_URL=redis://:real-secret@cache\n", encoding="utf-8")
            (root / ".env.example").write_text(
                "DATABASE_URL=postgres://user:example-secret@db/app\n", encoding="utf-8"
            )
            payload = render_json(scan_path(root))

        self.assertNotIn("secret", payload)
        self.assertNotIn("stripe", payload)
        self.assertIn("database", payload)

    def test_scan_records_where_and_how_things_connect(self) -> None:
        blueprint = scan_path(SAMPLE_APP)
        components = blueprint.components
        links = {(rel.source, rel.type, rel.target): rel.metadata for rel in blueprint.relationships}

        self.assertIn("docker-compose.yml:10", components["postgres"].metadata["sources"])
        self.assertEqual(components["postgres"].metadata["image_version"], "18")
        self.assertEqual(components["redis"].metadata["image_version"], "8")
        self.assertIn("Express 5", components["sample_app"].metadata["frameworks"])
        self.assertIn("package.json:2", components["sample_app"].metadata["sources"])
        self.assertIn(80, components["nginx_gateway"].metadata["ports"])
        self.assertEqual(components["aws_s3_bucket_artifacts"].metadata["resource_name"], "sample-app-artifacts")
        self.assertEqual(components["aws_db_instance_primary"].metadata["resource_name"], "sample-app-db")
        self.assertEqual(components["cloud_aws"].metadata["region"], "eu-west-1")

        database = links[("sample_app", "depends_on", "postgres")]
        self.assertEqual((database["protocol"], database["port"], database["confidence"]), ("PostgreSQL", 5432, "found"))
        self.assertEqual(links[("nginx_gateway", "proxies_to", "sample_app")]["port"], 5123)
        self.assertEqual(links[("sample_app", "calls", "stripe")]["confidence"], "inferred")
        self.assertEqual(links[("github_actions_ci", "builds", "sample_app")]["confidence"], "inferred")

    def test_compose_long_depends_on_and_top_level_keys(self) -> None:
        compose = (
            "services:\n  web:\n    image: nginx\n    depends_on:\n      db:\n        condition: service_healthy\n"
            "      cache:\n        condition: service_started\n  db:\n    image: postgres:18\n  cache:\n    image: redis:8\n"
            "volumes:\n  pgdata:\nnetworks:\n  backend:\n"
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            (Path(temp_dir) / "docker-compose.yml").write_text(compose, encoding="utf-8")
            blueprint = scan_path(temp_dir)

        self.assertEqual(sorted(blueprint.components), ["cache", "db", "web"])
        depends = sorted((rel.source, rel.target) for rel in blueprint.relationships if rel.type == "depends_on")
        self.assertEqual(depends, [("web", "cache"), ("web", "db")])

    def test_system_view_shows_the_system_without_delivery_and_libraries(self) -> None:
        svg = render_system(scan_path(SAMPLE_APP))

        for expected in ("sample-app: system view", "PostgreSQL 18", "PostgreSQL :5432", "proxies requests to",
                         "sample-app-artifacts", "Stripe", "Inferred, please confirm"):
            self.assertIn(expected, svg)
        for hidden in ("actions/checkout", ">express<", "demo-key"):
            self.assertNotIn(hidden, svg)

    def test_icon_pack_extraction_keeps_only_safe_svg_files(self) -> None:
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as bundle:
            for name in ("pack/good.svg", "../escape.svg", "pack/readme.txt", "__MACOSX/x.svg"):
                bundle.writestr(name, "<svg/>")
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "icons"
            saved = _extract_svg(archive.getvalue(), target)
            files = sorted(path.relative_to(temp_dir).as_posix() for path in Path(temp_dir).rglob("*.svg"))

        self.assertEqual((saved, files), (1, ["icons/pack/good.svg"]))

    def test_icon_fetch_needs_accepted_terms(self) -> None:
        with self.assertRaises(SystemExit):
            fetch_pack("azure", accept_terms=False)

    def test_system_view_lines_and_labels_never_cover_a_card(self) -> None:
        services = [f"service{index}" for index in range(9)]
        compose = "services:\n"
        for name in services:
            compose += f"  {name}:\n    image: app\n    depends_on:\n      - bus\n      - db\n"
        compose += "      - service8\n" if False else ""
        compose += "  bus:\n    image: confluentinc/cp-kafka:7.7.1\n  db:\n    image: postgres:17\n    depends_on:\n      - bus\n"
        compose += "  front:\n    image: nginx:1\n    depends_on:\n      - service0\n      - db\n"
        with tempfile.TemporaryDirectory() as temp_dir:
            (Path(temp_dir) / "docker-compose.yml").write_text(compose, encoding="utf-8")
            blueprint = scan_path(temp_dir)

        self.assertEqual((blueprint.components["db"].technology, blueprint.components["db"].type), ("postgres", "datastore"))
        self.assertEqual(blueprint.components["bus"].technology, "kafka")
        for drawing in (build_system(blueprint), build_system(scan_path(SAMPLE_APP))):
            self.assertEqual(_covered(drawing), [])

    def test_system_view_states_the_configured_facts(self) -> None:
        compose = """services:
  kafka:
    image: confluentinc/cp-kafka:7.7.1
    ports:
      - "9492:9492"
  db:
    image: postgres:17
  admin:
    build:
      context: .
    environment:
      SPRING_KAFKA_BOOTSTRAP_SERVERS: kafka:29092
      SPRING_DATASOURCE_URL: jdbc:postgresql://user:topsecret@db:5432/app
      API_TOKEN: topsecret
    depends_on:
      - kafka
      - db
  engine:
    build: .
    environment:
      - ADMIN_URL=http://admin:8091
    depends_on:
      - admin
  ui:
    build: ./ui
    ports:
      - "3070:3070"
    depends_on:
      - admin
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "docker-compose.yml").write_text(compose, encoding="utf-8")
            (root / "ui").mkdir()
            (root / "ui" / "nginx.conf").write_text(
                "server {\n  listen 3070;\n  location /api { proxy_pass http://admin:8091; }\n}\n", encoding="utf-8"
            )
            (root / "ui" / "package.json").write_text('{"name": "ui", "version": "0.0.0"}', encoding="utf-8")
            blueprint = scan_path(root)
        drawing = build_system(blueprint)
        links = {(link.source, link.target): (link.verb, link.detail) for link, _ in drawing.routes}

        self.assertNotIn("topsecret", render_json(blueprint))
        self.assertNotIn("nginx_gateway", blueprint.components)
        self.assertEqual(blueprint.components["ui"].type, "gateway")
        self.assertEqual(drawing.cards["ui"].technology, "nginx reverse proxy")
        self.assertEqual(links[("admin", "kafka")], ("connects to", "Kafka :29092"))
        self.assertEqual(links[("admin", "db")], ("connects to", "PostgreSQL :5432"))
        self.assertEqual(links[("engine", "admin")], ("calls", "HTTP :8091"))
        self.assertEqual(links[("ui", "admin")], ("proxies requests to", "HTTP :8091"))
        self.assertIn("calls", " ".join(label.verb for label in drawing.labels))
        self.assertIn("proxies requests to", " ".join(label.verb for label in drawing.labels))
        self.assertEqual(_covered(drawing), [])

    def test_a_busy_broker_is_a_bus_with_one_line_per_client(self) -> None:
        compose = "services:\n  bus:\n    image: confluentinc/cp-kafka:7.7.1\n  db:\n    image: postgres:17\n"
        clients = ["one", "two", "three", "four", "five"]
        for name in clients:
            compose += f"  {name}:\n    image: app\n    depends_on:\n      - bus\n      - db\n"
        compose += "  front:\n    image: app\n    depends_on:\n      - one\n      - bus\n"
        with tempfile.TemporaryDirectory() as temp_dir:
            (Path(temp_dir) / "docker-compose.yml").write_text(compose, encoding="utf-8")
            drawing = build_system(scan_path(temp_dir))
        bus = drawing.cards["bus"]
        ends = [points[-1] for link, points in drawing.routes if link.target == "bus"]

        self.assertTrue(bus.bus)
        self.assertEqual(len(ends), 6)
        self.assertEqual(len({round(x) for x, _ in ends}), 6, "every client has its own line into the bus")
        self.assertTrue(all(bus.x <= x <= bus.x + bus.width and y == bus.y for x, y in ends))
        self.assertEqual(_covered(drawing), [])

    def test_java_kafka_usage_is_read_and_runtime_topics_are_not_guessed(self) -> None:
        files = {
            "docker-compose.yml": "services:\n  ingest:\n    build: .\n  engine:\n    build: .\n  store:\n    build: .\n",
            "common/src/main/java/Topics.java": 'class Topics { static final String RAW = "events.raw"; }',
            "ingest/src/main/java/Producer.java": (
                "import org.springframework.kafka.core.KafkaTemplate;\n"
                "class Producer { void a() { kafkaTemplate.send(Topics.RAW, id, json); }\n"
                '  // kafkaTemplate.send("commented.out", x);\n}'
            ),
            "engine/src/main/java/Topology.java": (
                'class Topology { private static final String DEAD = "events.failed";\n'
                "  void build(StreamsBuilder builder) { String dead = on ? custom() : DEAD;\n"
                "    KStream<String, String> s = builder.stream(\n        pipeline.getSourceTopic(), with);\n"
                "    s.to(dead, p); s.to(pipeline.getDestinationTopic(), p); } }"
            ),
            "store/src/main/java/Consumer.java": 'class Consumer { @KafkaListener(topicPattern = ".*", groupId = "g") void on() {} }',
            "store/src/test/java/ConsumerTest.java": 'class T { void a() { kafkaTemplate.send("test.only", x); } }',
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            for name, content in files.items():
                path = Path(temp_dir) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            rows = query_blueprint(scan_path(temp_dir), "topics")

        self.assertEqual(
            [(row["service"], row["action"], row["topic"]) for row in rows],
            [
                ("engine", "consumes", "set at runtime: pipeline.getSourceTopic()"),
                ("engine", "publishes", "events.failed"),
                ("engine", "publishes", "set at runtime: pipeline.getDestinationTopic()"),
                ("ingest", "publishes", "events.raw"),
                ("store", "consumes", "matching .*"),
            ],
        )

    def test_flow_view_draws_the_path_of_an_event(self) -> None:
        blueprint = scan_path(ROOT / "examples" / "event-flow")
        flow = build_flow(blueprint)
        steps = sorted((edge.step, edge.source, edge.target) for edge, _ in flow.routes if edge.style == "main")

        self.assertEqual(
            steps,
            [
                ("1", "external_Producer", "event_ingest"),
                ("2", "event_ingest", "topic_events_raw"),
                ("3", "topic_events_raw", "event_engine"),
                ("4", "event_engine", "destination_event_engine"),
                ("5", "destination_event_engine", "reader_destination_event_engine"),
            ],
        )
        self.assertEqual(flow.cards["topic_events_failed"].kind, "failure")
        self.assertIn("Spring", flow.cards["event_engine"].tech)
        self.assertEqual(flow.cards["event_search"].role, "/api/events")
        self.assertEqual(_covered_flow(flow), [])
        svg = render_flow(blueprint)
        self.assertIn(">declared<", svg)
        self.assertNotIn("$", svg)

    def test_flow_view_needs_kafka(self) -> None:
        with self.assertRaises(ValueError):
            render_flow(scan_path(SAMPLE_APP))

    def test_query_supports_type_filter(self) -> None:
        blueprint = scan_path(SAMPLE_APP)
        rows = query_blueprint(blueprint, "type:datastore")

        self.assertTrue(any(row["name"] == "postgres" for row in rows))

    def test_cli_scan_outputs_summary(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "stackscope", "scan", str(SAMPLE_APP)],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )

        payload = json.loads(result.stdout)
        self.assertGreaterEqual(payload["component_count"], 5)

    def test_cli_draw_outputs_mermaid(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "stackscope", "draw", str(SAMPLE_APP)],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )

        self.assertIn("graph TD", result.stdout)
        self.assertIn("depends_on", result.stdout)

    def test_cli_draw_outputs_html(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "stackscope", "draw", str(SAMPLE_APP), "--format", "html"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )

        self.assertIn("<!DOCTYPE html>", result.stdout)
        self.assertIn("Architecture view generated from the Stackscope blueprint model.", result.stdout)

    def test_cli_draw_writes_html_output_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "architecture.html"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "stackscope",
                    "draw",
                    str(SAMPLE_APP),
                    "--format",
                    "html",
                    "--out",
                    str(output_path),
                ],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )

            self.assertTrue(output_path.exists())
            self.assertIn("<!DOCTYPE html>", output_path.read_text(encoding="utf-8"))

    def test_cli_draw_outputs_svg(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "stackscope", "draw", str(SAMPLE_APP), "--format", "svg"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )

        self.assertIn("<svg", result.stdout)
        self.assertIn("AWS Cloud", result.stdout)

    def test_cli_scan_writes_view_state_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            view_path = Path(temp_dir) / "view.json"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "stackscope",
                    "scan",
                    str(SAMPLE_APP),
                    "--view-out",
                    str(view_path),
                ],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )

            payload = json.loads(view_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["blueprint_name"], "sample-app")
            self.assertTrue(any(node["id"] == "sample_app" for node in payload["nodes"]))

    def test_cli_scan_writes_bundle_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            bundle_path = Path(temp_dir) / "bundle.json"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "stackscope",
                    "scan",
                    str(SAMPLE_APP),
                    "--bundle-out",
                    str(bundle_path),
                ],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )

            payload = json.loads(bundle_path.read_text(encoding="utf-8"))
            self.assertIn("blueprint", payload)
            self.assertIn("view_state", payload)
            self.assertEqual(payload["blueprint"]["name"], "sample-app")
            self.assertTrue(any(node["id"] == "sample_app" for node in payload["view_state"]["nodes"]))

    def test_cli_draw_accepts_saved_blueprint_and_view(self) -> None:
        blueprint = scan_path(SAMPLE_APP)
        view_state = build_default_view_state(blueprint)

        with tempfile.TemporaryDirectory() as temp_dir:
            blueprint_path = Path(temp_dir) / "blueprint.json"
            view_path = Path(temp_dir) / "view.json"
            save_blueprint(blueprint_path, blueprint)
            save_view_state(view_path, view_state)

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "stackscope",
                    "draw",
                    str(blueprint_path),
                    "--format",
                    "html",
                    "--view",
                    str(view_path),
                ],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )

            self.assertIn("<!DOCTYPE html>", result.stdout)
            self.assertIn('"blueprint_name": "sample-app"', result.stdout)

    def test_cli_preview_artifacts_round_trip_from_checked_in_sample_files(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "stackscope",
                "export",
                str(SAMPLE_BLUEPRINT),
                "--format",
                "html",
                "--view",
                str(SAMPLE_VIEW),
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )

        self.assertIn("<!DOCTYPE html>", result.stdout)
        self.assertIn("AWS Cloud", result.stdout)
        self.assertIn('"root_path": "examples/sample-app"', result.stdout)

    def test_cli_export_view_and_bundle_formats(self) -> None:
        view_result = subprocess.run(
            [
                sys.executable,
                "-m",
                "stackscope",
                "export",
                str(SAMPLE_BLUEPRINT),
                "--format",
                "view",
                "--view",
                str(SAMPLE_VIEW),
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        bundle_result = subprocess.run(
            [
                sys.executable,
                "-m",
                "stackscope",
                "export",
                str(SAMPLE_BLUEPRINT),
                "--format",
                "bundle",
                "--view",
                str(SAMPLE_VIEW),
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )

        view_payload = json.loads(view_result.stdout)
        bundle_payload = json.loads(bundle_result.stdout)
        self.assertEqual(view_payload["blueprint_name"], "sample-app")
        self.assertIn("blueprint", bundle_payload)
        self.assertIn("view_state", bundle_payload)

    def test_checked_in_bundle_file_renders_html(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "stackscope",
                "draw",
                str(SAMPLE_BUNDLE),
                "--format",
                "html",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )

        self.assertIn("<!DOCTYPE html>", result.stdout)
        self.assertIn("AWS Cloud", result.stdout)
