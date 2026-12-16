"""A folder can be opened: every file of a large project is reachable and no link is left out."""

from __future__ import annotations

import tempfile
import unittest
import xml.dom.minidom
from pathlib import Path

from support import ROOT  # noqa: F401  puts src on the import path

from stackscope.render.map_svg import render_map
from stackscope.render.map_view import build_map
from stackscope.scan import scan_path
from stackscope.scan.graph import RULES
from stackscope.scan.model_store import graph_from


class OpenFolders(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "big"
            for area in range(3):
                for number in range(40):
                    folder = project / "internal" / f"area{area}" / f"group{number % 4}"
                    folder.mkdir(parents=True, exist_ok=True)
                    other = f"../group{(number + 1) % 4}/file{area}_{(number + 1) % 40}"
                    (folder / f"file{area}_{number}.js").write_text(f"const a = require('{other}');\n", encoding="utf-8")
            blueprint = scan_path(project)
            cls.graph = graph_from(blueprint)
            cls.drawing = build_map(blueprint)
            cls.svg = render_map(blueprint)

    def views(self):
        return [self.drawing, *self.drawing.views.values()]

    def test_the_overview_stays_readable_and_splits_the_largest_folder(self) -> None:
        self.assertLessEqual(len(self.drawing.boxes), RULES["overview_boxes"])
        self.assertGreater(len(self.drawing.boxes), 3)

    def test_every_file_is_reached_by_opening(self) -> None:
        shown = {box.title for view in self.views() for box in view.boxes.values()}
        missing = [name for name in (f"file{a}_{n}.js" for a in range(3) for n in range(40))
                   if name not in shown and name[:-3] not in shown]
        self.assertEqual(missing, [])

    def test_every_reference_is_drawn_in_some_view(self) -> None:
        drawn = {evidence for view in self.views() for _, _, _, found, _ in view.routes for evidence in found}
        self.assertEqual([item[2] for item in self.graph.references if item[2] not in drawn], [])

    def test_test_and_example_folders_are_not_part_of_the_project(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "app"
            for name, text in {"main.py": "x = 1\n", "tests/fixtures/docker-compose.yml": "services:\n  db:\n    image: postgres:18\n",
                               "example/docker-compose.yml": "services:\n  cache:\n    image: redis:8\n"}.items():
                (project / name).parent.mkdir(parents=True, exist_ok=True)
                (project / name).write_text(text, encoding="utf-8")
            names = {node.name for node in graph_from(scan_path(project)).nodes.values()}
        self.assertFalse({"db", "cache"} & names)

    def test_a_folder_that_holds_most_of_the_project_is_opened(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "app"
            for number in range(40):
                folder = project / "internal" / f"part{number}"
                folder.mkdir(parents=True)
                (folder / "a.js").write_text("x = 1\n", encoding="utf-8")
            (project / "tool").mkdir()
            (project / "tool" / "b.js").write_text("x = 1\n", encoding="utf-8")
            (project / ".env.example").write_text("DATABASE_URL=\n", encoding="utf-8")
            blueprint = scan_path(project)
            graph, drawing = graph_from(blueprint), build_map(blueprint)
        self.assertGreater(len(drawing.boxes), RULES["overview_boxes"])
        self.assertNotIn("database", {node.name for node in graph.nodes.values()})
        self.assertEqual(graph.only_named, ["database"])

    def test_a_line_runs_straight_past_the_rows_it_passes(self) -> None:
        for view in self.views():
            for source, target, points, *_ in view.routes:
                turns = sum(1 for a, b, c in zip(points, points[1:], points[2:])
                            if (abs(a[0] - b[0]) < 0.5) != (abs(b[0] - c[0]) < 0.5))
                self.assertLessEqual(turns, 5, f"{source} -> {target}")

    def test_the_drawing_is_valid(self) -> None:
        xml.dom.minidom.parseString(self.svg)
        self.assertEqual(self.svg.count('class="view"'), len(self.drawing.views) + 1)


if __name__ == "__main__":
    unittest.main()
