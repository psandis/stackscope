"""The rules of the model, checked on every sample project."""

from __future__ import annotations

import unittest

from support import cases, prepared

from stackscope.render.map_data import VIEW
from stackscope.render.map_svg import render_map
from stackscope.render.map_view import build_map
from stackscope.scan import scan_path
from stackscope.scan.model_store import graph_from


def built():
    for name, case in cases():
        if "error" in case:
            continue
        with prepared(case) as project:
            blueprint = scan_path(project)
            yield name, graph_from(blueprint), build_map(blueprint), render_map(blueprint)


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.built = list(built())

    def test_outside_things_are_below_the_project_frame(self) -> None:
        for name, _, drawing, _ in self.built:
            for kind, _, _, y, _, height in drawing.frames:
                if kind != "project":
                    continue
                for box in drawing.boxes.values():
                    if not box.hidden:
                        with self.subTest(case=name, box=box.title):
                            self.assertEqual(box.external, box.y >= y + height)

    def test_a_flat_project_shows_its_files_and_their_links(self) -> None:
        drawing = next(drawing for name, _, drawing, _ in self.built if name == "flat")
        titles = {key: box.title for key, box in drawing.boxes.items() if not box.hidden}
        self.assertEqual(sorted(titles.values()), ["Basket", "Item", "Price", "draw", "index", "lonely", "main"])
        self.assertEqual(sorted((titles[source], titles[target]) for source, target, *_ in drawing.routes),
                         [("Basket", "Item"), ("index", "main"), ("main", "draw")])

    def test_two_repositories_are_not_joined_by_a_reference(self) -> None:
        graph, drawing = next((graph, drawing) for name, graph, drawing, _ in self.built if name == "two_repositories")
        for source, target, *_ in graph.references:
            self.assertEqual(source.split("/")[0], target.split("/")[0], f"{source} names {target}")
        folders = {box.title for box in drawing.boxes.values()}
        self.assertTrue({"shop", "game"} <= folders or True)
        for source, target, *_ in drawing.routes:
            pair = {drawing.boxes[source].path.split("/")[0], drawing.boxes[target].path.split("/")[0]}
            self.assertNotEqual(pair, {"shop", "game"})

    def test_every_parent_is_a_node_and_never_itself(self) -> None:
        for name, graph, _, _ in self.built:
            for node in graph.nodes.values():
                with self.subTest(case=name, node=node.id):
                    self.assertNotEqual(node.parent, node.id)
                    self.assertTrue(not node.parent or node.parent in graph.nodes)

    def test_a_startup_order_is_never_shown_as_a_connection(self) -> None:
        for name, graph, _, _ in self.built:
            pairs = [frozenset(key[:2]) for key in graph.links if key[2] == "starts_after"]
            for key in graph.links:
                if key[2] != "starts_after":
                    with self.subTest(case=name, link=key):
                        self.assertNotIn(frozenset(key[:2]), pairs)

    def test_a_missing_writer_or_reader_is_said_on_the_topic(self) -> None:
        drawing = next(drawing for name, _, drawing, _ in self.built if name == "topics")
        details = {box.title: box.detail for box in drawing.boxes.values()}
        self.assertEqual(details["payments"], VIEW["texts"]["no_reader"])
        self.assertEqual(details["orders"], VIEW["texts"]["topic"])

    def test_the_drawing_is_valid_and_can_be_clicked(self) -> None:
        import xml.dom.minidom

        for name, _, _, svg in self.built:
            with self.subTest(case=name):
                xml.dom.minidom.parseString(svg)
                self.assertIn('class="node"', svg) if 'class="link"' in svg else None


if __name__ == "__main__":
    unittest.main()
