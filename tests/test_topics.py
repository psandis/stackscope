"""The model of a project with a message broker: who writes and reads each topic, everything once."""

from __future__ import annotations

import unittest

from support import cases, prepared

from stackscope.render.map_svg import render_map
from stackscope.render.map_view import build_map
from stackscope.scan import scan_path
from stackscope.model.vocabulary import LINK, NODE
from stackscope.scan.model_store import graph_from


class Topics(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with prepared(dict(cases())["topics"]) as project:
            blueprint = scan_path(project)
            cls.graph = graph_from(blueprint)
            cls.svg = render_map(blueprint)

    def names(self, kind: str) -> list[tuple[str, str]]:
        nodes = self.graph.nodes
        return sorted((nodes[source].name, nodes[target].name) for source, target, found in self.graph.links if found == kind)

    def test_writers_readers_and_creators_of_each_topic(self) -> None:
        self.assertEqual(self.names(LINK.writes), [("OrderSender", "orders"), ("pay", "payments")])
        self.assertEqual(self.names(LINK.reads), [("orders", "pay"), ("orders", "reader")])
        self.assertEqual(self.names(LINK.creates), [("setup", "audit-log")])

    def test_a_container_that_runs_a_class_is_that_program(self) -> None:
        sender = self.graph.nodes["sender"]
        self.assertEqual((sender.name, sender.containers), ("OrderSender", ["sender"]))

    def test_a_name_that_cannot_be_worked_out_is_reported(self) -> None:
        self.assertEqual(self.graph.unnamed, {"Kafka": ["mail/reader.py:3"]})

    def test_the_broker_is_one_node_and_what_it_uses_is_linked(self) -> None:
        self.assertEqual([node.name for node in self.graph.nodes.values() if node.kind == NODE.broker], ["broker"])
        self.assertIn(("broker", "zookeeper"), self.names(LINK.uses))
        self.assertEqual(self.svg.count(">orders<"), 1)


class Model(unittest.TestCase):
    def test_every_case_passes_the_check_and_draws_each_thing_once(self) -> None:
        for name, case in cases():
            if "error" in case:
                continue
            with self.subTest(case=name), prepared(case) as project:
                blueprint = scan_path(project)
                self.assertEqual(graph_from(blueprint).check(), [])
                boxes = build_map(blueprint).boxes.values()
                self.assertEqual(len(boxes), len({(box.title, box.path, box.kind) for box in boxes}))
                placed = [(box.x, box.y) for box in boxes]
                self.assertEqual(len(placed), len(set(placed)))


if __name__ == "__main__":
    unittest.main()
