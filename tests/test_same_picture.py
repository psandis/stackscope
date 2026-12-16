"""The same project always gives the same pictures, and the map shows every topic the blueprint has."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import unittest

from support import ROOT, SOURCE, cases, prepared

from stackscope.model.vocabulary import COMPONENT, NODE
from stackscope.scan import scan_path
from stackscope.scan.model_store import graph_from

# Run in a process of its own: Python orders its sets differently from one process to the next, by the seed.
DRAW = """
import hashlib, re, sys
from stackscope import render
from stackscope.scan import scan_path
blueprint = scan_path(sys.argv[1])
digest = hashlib.sha1()
for name in ("render_map", "render_system", "render_flow", "render_svg", "render_markdown", "render_mermaid"):
    try:
        digest.update(getattr(render, name)(blueprint).encode())
    except ValueError as error:
        digest.update(str(error).encode())
print(digest.hexdigest())
"""
PROJECTS = ("examples/sample-app", "examples/event-flow", "tests/fixtures/busy_broker", "tests/fixtures/flat")
SEEDS = ("1", "2", "3", "4")


class SamePicture(unittest.TestCase):
    def test_every_seed_draws_the_same(self) -> None:
        for project in PROJECTS:
            with self.subTest(project=project):
                found = set()
                for seed in SEEDS:
                    environment = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(SOURCE), "PYTHONDONTWRITEBYTECODE": "1"}
                    done = subprocess.run([sys.executable, "-c", DRAW, str(ROOT / project)], env=environment,
                                          capture_output=True, text=True, timeout=60)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    found.add(done.stdout)
                self.assertEqual(len(found), 1)


class TopicsOnTheMap(unittest.TestCase):
    def test_every_topic_of_the_blueprint_is_on_the_map_once(self) -> None:
        for name, case in cases():
            if "error" in case:
                continue
            with prepared(case) as project:
                blueprint = scan_path(project)
            with self.subTest(case=name):
                topics = sorted(item.name for item in blueprint.components.values() if item.type == COMPONENT.topic)
                drawn = sorted(node.name for node in graph_from(blueprint).nodes.values() if node.kind == NODE.topic)
                self.assertEqual(drawn, topics)

    def test_a_topic_a_parser_found_has_its_writer_and_reader(self) -> None:
        graph = graph_from(scan_path(ROOT / "examples" / "event-flow"))
        links = {(graph.nodes[source].name, graph.nodes[target].name) for source, target, _ in graph.links}
        for pair in (("event-ingest", "events.raw"), ("event-engine", "events.failed"), ("matching .*", "event-store")):
            with self.subTest(pair=pair):
                self.assertIn(pair, links)

    def test_a_topic_named_only_when_it_runs_is_listed_with_its_line(self) -> None:
        graph = graph_from(scan_path(ROOT / "examples" / "event-flow"))
        places = [place for found in graph.unnamed.values() for place in found]
        self.assertIn("event-engine/src/main/java/TransformTopology.java:8", places)


if __name__ == "__main__":
    unittest.main()
