"""A Compose file is read by what it says, not by how it is laid out or exactly how it is named."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from stackscope.scan import scan_path
from stackscope.scan.model_store import graph_from


def compose(indent: str) -> str:
    lines = [(0, "services:"), (1, "web:"), (2, "build: ./web"), (2, "environment:"),
             (3, "DB_URL: postgres://db:5432/shop"), (1, "db:"), (2, "image: postgres")]
    return "".join(f"{indent * depth}{text}\n" for depth, text in lines)


def drawn(files: dict) -> tuple[set, set]:
    with tempfile.TemporaryDirectory() as folder:
        for name, text in {"web/app.py": "x = 1\n", **files}.items():
            path = Path(folder) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        graph = graph_from(scan_path(folder))
    boxes = {node.name for node in graph.nodes.values() if node.kind == "service"}
    lines = {(graph.nodes[s].name, graph.nodes[t].name) for s, t, kind in graph.links if kind == "uses"}
    return boxes, lines


class ComposeTest(unittest.TestCase):
    def test_indentation_does_not_matter(self):
        for indent in ("  ", "    ", "   "):
            with self.subTest(width=len(indent)):
                self.assertEqual(drawn({"docker-compose.yml": compose(indent)}), ({"web", "db"}, {("web", "db")}))

    def test_variant_file_names_are_read(self):
        for name in ("docker-compose.dev.yml", "compose.prod.yaml", "docker-compose-local.yml"):
            with self.subTest(name=name):
                self.assertEqual(drawn({name: compose("  ")})[0], {"web", "db"})

    def test_test_and_development_container_files_are_not_the_project(self):
        for name in ("docker-compose.test.yml", "compose.ci.yaml", "docker-compose.e2e.yml",
                     ".devcontainer/docker-compose.yml", "composer.yml", "decompose.yml"):
            with self.subTest(name=name):
                self.assertEqual(drawn({name: compose("  ")}), (set(), set()))

    def test_service_that_nothing_names_is_still_shown(self):
        text = "services:\n  web:\n    build: ./web\n  cache:\n    image: redis\n"
        self.assertEqual(drawn({"docker-compose.yml": text}), ({"web", "cache"}, set()))

    def test_services_built_from_one_folder_stay_apart(self):
        text = "services:\n  api:\n    build: .\n  worker:\n    build: .\n"
        self.assertEqual(drawn({"docker-compose.yml": text})[0], {"api", "worker"})


if __name__ == "__main__":
    unittest.main()
