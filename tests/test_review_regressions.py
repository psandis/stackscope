"""Regression cases for project boundaries, deployment evidence and input handling."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support import SOURCE
from test_compose import drawn

from stackscope.model.persistence import load_blueprint
from stackscope.model.summary import summarised
from stackscope.scan import scan_path
from stackscope.scan.inventory import RULES, take_inventory
from stackscope.scan.model_store import graph_from


COMPOSE = """services:
  web:
    build: ./web
  db:
    image: postgres
"""


def write_files(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class DeploymentEvidence(unittest.TestCase):
    def test_dotted_compose_dependency(self):
        for depends in ("[db.core]", "{db.core: {condition: service_started}}"):
            with self.subTest(depends=depends), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                write_files(root, {"compose.yml": (
                    f"services:\n  web:\n    image: nginx\n    depends_on: {depends}\n"
                    "  db.core:\n    image: postgres\n"
                )})
                self.assertIn(("web", "db_core", "starts_after"), graph_from(scan_path(root)).links)

    def test_configmap_subpath_selects_projected_paths(self):
        manifest = """apiVersion: apps/v1
kind: Deployment
metadata: {name: web}
spec:
  template:
    spec:
      containers:
        - name: web
          image: web
          volumeMounts:
            - {name: cfg, mountPath: /config, %s}
      volumes:
        - name: cfg
          configMap: {name: conf%s}
---
apiVersion: v1
kind: ConfigMap
metadata: {name: conf}
data:
  active: postgres://db:5432/shop
  unused: redis://cache:6379
---
apiVersion: apps/v1
kind: StatefulSet
metadata: {name: db}
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: cache}
"""
        paths = ", items: [{key: active, path: app/main}, {key: unused, path: app-old/main}]"
        for mount, items, expected in (
            ("subPath: active", "", {("web", "db")}),
            ("subPath: app/main", paths, {("web", "db")}),
            ("subPath: app", paths, {("web", "db")}),
            ("subPathExpr: $(CONFIG)", "", set()),
        ):
            with self.subTest(mount=mount):
                self.assertEqual(drawn({"k8s/app.yaml": manifest % (mount, items)})[1], expected)

    def test_inline_dependencies_with_four_space_indentation(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            write_files(root, {"compose.yml": (
                "services:\n    web:\n        image: nginx\n        depends_on: [db]\n"
                "    db:\n        image: postgres\n"
            )})
            graph = graph_from(scan_path(root))
        self.assertIn(("web", "db", "starts_after"), graph.links)

    def test_unknown_database_host_is_not_a_local_database(self):
        boxes, links = drawn({"compose.yml": COMPOSE, "web/app.py": 'DB = "postgres://otherdb:5432/shop"\n'})
        self.assertEqual(boxes, {"web", "db"})
        self.assertEqual(links, set())

    def test_compose_environment_takes_precedence_over_example(self):
        base = "services:\n  web:\n    build: ./web\n    env_file: .env\n"
        services = "  old:\n    image: postgres\n  db:\n    image: postgres\n"
        files = {".env.example": "DB_HOST=old\n", "web/app.js": "const host = process.env.DB_HOST\n"}
        for environment in ("{DB_HOST: db}", "[DB_HOST=db]"):
            with self.subTest(environment=environment):
                _, links = drawn({**files, "compose.yml": base + f"    environment: {environment}\n" + services})
                self.assertEqual(links, {("web", "db")})

    def test_excluded_compose_file_cannot_supply_settings(self):
        _, links = drawn({
            "compose.yml": COMPOSE,
            "compose.test.yml": "services:\n  web:\n    environment:\n      DB_HOST: db\n",
        })
        self.assertEqual(links, set())

    def test_configmap_requires_a_container_mount(self):
        manifest = """apiVersion: apps/v1
kind: Deployment
metadata:
  name: web
spec:
  template:
    spec:
      containers:
        - name: web
          image: web
      volumes:
        - name: cfg
          configMap: {name: conf}
---
apiVersion: v1
kind: ConfigMap
metadata:
  name: conf
data:
  app.yaml: |
    database: postgres://db:5432/shop
---
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: db
"""
        self.assertEqual(drawn({"k8s/app.yaml": manifest})[1], set())
        mount = "          volumeMounts: [{name: cfg, mountPath: /config}]"
        mounted = manifest.replace("          image: web", f"          image: web\n{mount}")
        self.assertEqual(drawn({"k8s/app.yaml": mounted})[1], {("web", "db")})

    def test_kubernetes_workloads_and_settings_stay_in_their_namespace(self):
        workload = """apiVersion: apps/v1
kind: Deployment
metadata: {name: web, namespace: %s}
spec:
  template:
    spec:
      containers:
        - name: web
          image: web
          env:
            - name: DB_URL
              valueFrom:
                configMapKeyRef: {name: cfg, key: url}
"""
        config = """apiVersion: v1
kind: ConfigMap
metadata: {name: cfg, namespace: %s}
data:
  url: postgres://db:5432/shop
"""
        database = "apiVersion: apps/v1\nkind: StatefulSet\nmetadata: {name: db, namespace: %s}\n"
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for namespace in ("dev", "prod"):
                write_files(root, {f"k8s/{namespace}.yaml": "---\n".join(
                    template % namespace for template in (workload, config, database)
                )})
            graph = graph_from(scan_path(root))
        self.assertEqual(
            {(s, t) for s, t, kind in graph.links if kind == "uses"},
            {("dev__web", "dev__db"), ("prod__web", "prod__db")},
        )

    def test_kubernetes_service_fqdn_names_its_own_namespace(self):
        manifest = """apiVersion: apps/v1
kind: Deployment
metadata: {name: web, namespace: dev}
spec:
  template:
    spec:
      containers:
        - name: web
          image: web
          env:
            - {name: DB_URL, value: postgres://db.prod.svc.cluster.local:5432/shop}
---
apiVersion: apps/v1
kind: StatefulSet
metadata: {name: db, namespace: dev}
---
apiVersion: apps/v1
kind: StatefulSet
metadata: {name: db, namespace: prod}
"""
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            write_files(root, {"k8s/app.yaml": manifest})
            graph = graph_from(scan_path(root))
        self.assertEqual({(s, t) for s, t, kind in graph.links if kind == "uses"}, {("dev__web", "prod__db")})


class ProjectBoundaries(unittest.TestCase):
    def test_kafka_topics_with_the_same_name_belong_to_distinct_projects(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            compose = "services:\n  kafka:\n    image: kafka:1\n"
            for project in ("writer", "reader"):
                (root / project / ".git").mkdir(parents=True)
                write_files(root, {f"{project}/compose.yml": compose})
            write_files(root, {
                "writer/main.js": 'const { Kafka } = require("kafkajs")\n'
                                  'await producer.send({ topic: "orders", messages })\n',
                "reader/main.py": 'from kafka import KafkaConsumer\nconsumer = KafkaConsumer("orders")\n',
            })
            graph = graph_from(scan_path(root))
        published = {t for _, t, kind in graph.links if kind == "publishes"}
        consumed = {s for s, _, kind in graph.links if kind == "consumes"}
        self.assertEqual(len(published), 1)
        self.assertEqual(len(consumed), 1)
        self.assertTrue(published.isdisjoint(consumed))

    def test_env_read_uses_the_same_scan_root_as_its_evidence(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            write_files(root, {
                "one/package.json": '{"name":"one"}',
                "one/main.js": "const url = process.env.PAYMENT_URL;\n",
                "one/.env.example": "PAYMENT_URL=https://billing.example.com\n",
                "two/package.json": '{"name":"two"}',
            })
            summary = summarised(scan_path(root))
        self.assertIn(("one__one", "one__payment", "one/main.js"), {
            (r.source, r.target, r.metadata.get("source_path")) for r in summary.relationships if r.type == "calls"
        })

    def test_scan_and_inventory_skip_linked_files(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            write_files(root, {"source.json": '{"name":"linked-package"}'})
            (root / "package.json").symlink_to("source.json")
            summary = summarised(scan_path(root))
            inventory = take_inventory(root)
        self.assertNotIn("linked_package", summary.components)
        self.assertEqual([entry["path"] for entry in inventory["files"]], ["source.json"])

    def test_scan_does_not_open_secret_files(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            write_files(root, {".env": "APP_MODE=dev\n", "main.py": "x = 1\n"})
            original_open = Path.open

            def check_open(path: Path, *args, **kwargs):
                self.assertNotEqual(path, root / ".env")
                return original_open(path, *args, **kwargs)

            with patch.object(Path, "open", check_open):
                scan_path(root)
                inventory = take_inventory(root)
        self.assertEqual(inventory["files"][0]["read"], RULES["read_labels"]["secret"])

    def test_inventory_size_bound_applies_to_manifest_index(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            write_files(root, {
                "modules/demo/package.json": '{"name":"large-package","text":"' + "x" * 250 + '"}',
                "use.js": 'import "large-package";\n',
            })
            with patch.dict(RULES, max_text_bytes=100):
                inventory = take_inventory(root)
        self.assertFalse(any(row[0] == "use.js" for row in inventory["references"]))


class InputErrors(unittest.TestCase):
    def test_invalid_map_evidence_reports_the_entry(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "broken.json"
            for entry in ({}, {"kind": "reference", "source_path": "app.py", "details": {}}):
                with self.subTest(entry=entry):
                    path.write_text(json.dumps({"components": [{"id": "a"}], "evidence": [entry]}))
                    result = self.run_cli("draw", str(path), "--format", "map")
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertIn("evidence[0]", result.stderr)
                    self.assertIn(str(path), result.stderr)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-m", "stackscope", *args], capture_output=True, text=True,
                              env={"PYTHONPATH": str(SOURCE)}, timeout=10)

    def test_invalid_inputs_report_the_file_without_tracebacks(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            write_files(root, {"invalid.json": json.dumps([]), "view.json": "{"})
            for args, name in (
                (("draw", str(root / "invalid.json")), "invalid.json"),
                (("draw", work, "--view", str(root / "view.json")), "view.json"),
                (("draw", work, "--declare", str(root / "missing.json")), "missing.json"),
            ):
                with self.subTest(name=name):
                    result = self.run_cli(*args)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f"{root / name}", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
            with self.assertRaisesRegex(ValueError, "expected a JSON object"):
                load_blueprint(root / "invalid.json")
