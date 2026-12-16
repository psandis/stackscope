"""The parts that build the project model, each on its own: the graph, the grouping of paths into folders,
where a path or part stands, programs and topics, and the links between parts."""

from __future__ import annotations

import atexit
import posixpath
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from support import cases, prepared

from stackscope.model.vocabulary import KEY, LINK, META, NODE
from stackscope.scan import scan_path
from stackscope.scan.build import _folder_nodes, _imports, _loose_files, _parts, build_graph
from stackscope.scan.graph import Graph, Node
from stackscope.scan.grouping import grouping, homes, open_folders, plain, same_name
from stackscope.scan.inventory import take_inventory
from stackscope.scan.links import belonging, link_relations
from stackscope.scan.placement import Placement
from stackscope.scan.relations import _STARTUP
from stackscope.scan.programs import brokers, definition, programs, topics
from stackscope.scan.messaging import find_messaging


def case(name: str) -> dict:
    return dict(cases())[name]


def graph_of(name: str):
    """The blueprint, the graph and the project folder of a case. The folder stays until the end of the process."""
    manager = prepared(case(name))
    project = manager.__enter__()
    atexit.register(manager.__exit__, None, None, None)
    blueprint = scan_path(project)
    return blueprint, build_graph(blueprint), project


def written(files: dict[str, str]) -> Path:
    folder = Path(tempfile.mkdtemp(prefix="stackscope-graph-")) / "app"
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    return folder


class TheGraph(unittest.TestCase):
    def test_a_key_has_one_node(self) -> None:
        graph = Graph()
        first = graph.node("part:a", NODE.service, "a")
        self.assertIs(graph.node("part:a", NODE.folder, "other name"), first)
        self.assertEqual((first.kind, first.name), (NODE.service, "a"))

    def test_a_node_can_have_several_keys_and_is_found_by_each(self) -> None:
        graph = Graph()
        node = graph.node("folder:x", NODE.folder, "x")
        graph.bind(node, "part:x")
        self.assertIs(graph.node("part:x", NODE.service, "y"), node)
        self.assertEqual(node.keys, {"folder:x", "part:x"})

    def test_a_key_in_two_nodes_is_a_problem(self) -> None:
        graph = Graph()
        graph.node("folder:x", NODE.folder, "x")
        other = graph.node("folder:y", NODE.folder, "y")
        graph.bind(other, "folder:x")
        self.assertTrue(any("belongs to both" in problem for problem in graph.check()))

    def test_a_link_keeps_each_evidence_once_and_ignores_loops_and_missing_ends(self) -> None:
        graph = Graph()
        a, b = graph.node("a", NODE.folder, "a"), graph.node("b", NODE.folder, "b")
        graph.link(a, b, LINK.imports, "a.py:1")
        graph.link(a, b, LINK.imports, "a.py:1")
        graph.link(a, b, LINK.imports, "a.py:2")
        graph.link(a, a, LINK.imports, "self")
        graph.link(None, b, LINK.imports, "none")
        graph.link(a, None, LINK.imports, "none")
        self.assertEqual(graph.links, {("a", "b", LINK.imports): ["a.py:1", "a.py:2"]})

    def test_a_clean_graph_has_no_problem(self) -> None:
        graph = Graph()
        a, b = graph.node("a", NODE.folder, "a", path="a"), graph.node("b", NODE.folder, "b", path="b")
        a.files.append("a/x.py")
        graph.link(a, b, LINK.imports, "a/x.py:1")
        self.assertEqual(graph.check(), [])

    def test_the_check_finds_a_file_in_two_nodes(self) -> None:
        graph = Graph()
        graph.node("a", NODE.folder, "a", path="a").files.append("x.py")
        graph.node("b", NODE.folder, "b", path="b").files.append("x.py")
        self.assertIn("file in two nodes: x.py", graph.check())

    def test_the_check_finds_the_same_thing_twice(self) -> None:
        graph = Graph()
        graph.node("a", NODE.folder, "same", path="p")
        graph.node("b", NODE.folder, "same", path="p")
        self.assertTrue(any(problem.startswith("the same thing twice") for problem in graph.check()))

    def test_the_check_finds_a_link_with_a_missing_end_or_no_evidence(self) -> None:
        graph = Graph()
        graph.node("a", NODE.folder, "a")
        graph.links[("a", "gone", LINK.uses)] = ["x:1"]
        graph.links[("a", "a", LINK.uses)] = []
        problems = graph.check()
        self.assertTrue(any("an end is missing" in problem for problem in problems))
        self.assertTrue(any("no evidence" in problem for problem in problems))


class Names(unittest.TestCase):
    def test_a_folder_that_holds_its_parents_code_is_left_out_of_names(self) -> None:
        self.assertEqual(plain("shop/src/main/java"), "shop/main/java")
        self.assertEqual(plain("lib/app"), "app")
        self.assertEqual(plain("src"), "")
        self.assertEqual(plain("shop"), "shop")

    def test_files_of_one_name_go_together_in_name_order(self) -> None:
        self.assertEqual(same_name(["a/x.h", "a/y.c", "a/x.c"]), [["a/x.c", "a/x.h"], ["a/y.c"]])
        self.assertEqual(same_name([]), [])


class Grouping(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.blueprint, cls.graph, cls.project = graph_of("topics")
        cls.inventory = take_inventory(cls.project)
        cls.every = [entry["path"] for entry in cls.inventory["files"]]

    def test_a_part_lives_in_its_shallowest_folder(self) -> None:
        parts = {"a": SimpleNamespace(), "b": SimpleNamespace()}
        from stackscope.scan import grouping as module

        original = module._folders
        module._folders = lambda *_: {"x/y": "a", "x": "a", "z": "b"}
        try:
            self.assertEqual(homes(parts, []), {"a": "x", "b": "z"})
        finally:
            module._folders = original

    def test_every_code_file_has_a_group_and_a_settings_folder_has_none_of_its_own(self) -> None:
        home = {}
        files = [name for name in self.every if name.endswith((".py", ".js", ".java", ".yml"))]
        group, settings = grouping(self.blueprint, files, home)
        for name in files:
            if not name.endswith(".yml"):
                self.assertTrue(group(name), name)
        self.assertEqual(group("shop/src/main/java/example/shop/OrderSender.java"), group("shop/src/main/java/example/shop/Other.java"))
        self.assertIn(".", settings)

    def test_open_folders_opens_only_folders_that_have_room_and_several_code_files(self) -> None:
        home = {}
        members = {"a": ["a/1.py", "a/2.py", "a/3.py"], "b": ["b/1.py"], "c": ["c/1.py", "c/notes.md"]}
        opened = open_folders(members, home, lambda path, folder=False: path)
        self.assertEqual(opened, ["a/1.py", "a/2.py", "a/3.py"])

    def test_a_folder_that_is_a_part_is_not_opened(self) -> None:
        members = {"svc": ["svc/1.py", "svc/2.py"]}
        self.assertEqual(open_folders(members, {"svc": "svc"}, lambda path, folder=False: path), [])


class Where(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.blueprint, cls.graph, cls.project = graph_of("topics")

    def test_a_program_file_is_its_own_node_and_a_folder_file_is_the_folders(self) -> None:
        self.assertEqual(self.graph.owner("web/pay.js"), "file:web/pay.js")
        blueprint, graph, _ = graph_of("flat")
        folders = {posixpath.dirname(name) for node in graph.nodes.values() for name in node.files}
        for node in graph.nodes.values():
            for name in node.files:
                self.assertEqual(graph.owner(name), node.id)
        self.assertTrue(folders)

    def test_a_path_with_no_node_has_an_empty_owner(self) -> None:
        self.assertEqual(self.graph.owner("nothing/at/all.py"), "")

    def test_a_part_without_a_folder_gets_a_node_of_its_own(self) -> None:
        keys = {key for node in self.graph.nodes.values() for key in node.keys}
        self.assertIn("part:zookeeper", keys)
        self.assertEqual(self.graph.nodes["part:zookeeper"].kind, NODE.service)

    def test_the_part_of_a_broker_server_is_a_broker(self) -> None:
        self.assertEqual(self.graph.nodes["part:broker"].kind, NODE.broker)

    def test_a_part_asked_twice_is_one_node(self) -> None:
        graph = Graph()
        part = SimpleNamespace(id="x", type="service", technology="", name="x", source_path="x/compose.yml")
        placement = Placement(graph, {"x": part}, {}, lambda path, folder=False: path, {})
        self.assertIs(placement.part("x"), placement.part("x"))
        self.assertEqual(len(graph.nodes), 1)

    def test_a_technology_component_is_a_technology_node(self) -> None:
        graph = Graph()
        part = SimpleNamespace(id="tech_redis", type="service", technology="redis", name="Redis", source_path=None)
        placement = Placement(graph, {"tech_redis": part}, {}, lambda path, folder=False: path, {})
        node = placement.part("tech_redis")
        self.assertEqual((node.kind, node.id), (NODE.technology, f"{KEY.technology}:redis"))

    def test_a_settings_file_belongs_to_the_part_that_owns_its_folder(self) -> None:
        graph = Graph()
        folder = graph.node(f"{KEY.folder}:svc", NODE.folder, "svc", path="svc")
        part = SimpleNamespace(id="svc", type="service", technology="", name="svc", source_path="svc/pom.xml")
        placement = Placement(graph, {"svc": part}, {"svc": "svc"}, lambda path, folder=False: "svc" if path.startswith("svc") else "", {})
        self.assertIs(placement.at("svc/application.yml"), folder)


class Steps(unittest.TestCase):
    def test_a_part_named_only_in_an_example_settings_file_is_listed_apart(self) -> None:
        project = written({"docker-compose.yml": "services:\n  web:\n    image: nginx\n", "app.py": "x = 1\n",
                           "settings.env.example": "DATABASE_URL=postgres://db.example.com:5432/x\nREDIS_URL=redis://cache:6379\n"})
        blueprint = scan_path(project)
        graph = Graph()
        parts = _parts(blueprint, graph)
        self.assertEqual(sorted(parts), ["web"])
        self.assertEqual(graph.only_named, ["database", "redis"])

    def test_files_shown_one_by_one_become_programs_and_files_of_one_name_go_together(self) -> None:
        graph = Graph()
        placement = Placement(graph, {}, {}, lambda path, folder=False: path, {})
        _loose_files(graph, placement, ["a/main.c", "a/main.h", "a/util.py", "a/util.rb"])
        self.assertEqual(placement.program_of["a/main.c"], placement.program_of["a/main.h"])
        self.assertNotEqual(placement.program_of["a/util.py"], placement.program_of["a/util.rb"])
        self.assertEqual({node.kind for node in graph.nodes.values()}, {NODE.program})

    def test_a_folder_holds_the_files_that_are_not_programs_and_the_root_has_the_project_name(self) -> None:
        graph = Graph()
        blueprint = SimpleNamespace(name="shop")
        placement = Placement(graph, {}, {}, lambda path, folder=False: path, {})
        placement.program_of["a/run.py"] = "file:a/run.py"
        _folder_nodes(graph, blueprint, {"a": ["a/run.py", "a/lib.py"], ".": ["setup.py"]}, placement)
        self.assertEqual(graph.nodes["folder:a"].files, ["a/lib.py"])
        self.assertEqual(graph.nodes["folder:."].name, "shop")

    def test_a_reference_from_a_file_outside_the_code_is_not_a_link(self) -> None:
        project = written({"a/main.js": "require('../b/lib')\n", "b/lib.js": "module.exports = 1\n"})
        blueprint = scan_path(project)
        graph = build_graph(blueprint)
        self.assertEqual(list(graph.links.values()), [["a/main.js:1 ../b/lib"]])
        before = dict(graph.links)
        _imports(graph, {"references": [("docs/readme.md", "b/lib.js", 1, "x")]}, {"a/main.js", "b/lib.js"}, project,
                 Placement(graph, {}, {}, lambda path, folder=False: path, {}))
        self.assertEqual(graph.links, before)


class Programs(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.blueprint, cls.graph, cls.project = graph_of("topics")
        cls.root = Path(cls.blueprint.root_path)
        cls.uses = find_messaging(cls.root, [entry["path"] for entry in take_inventory(cls.root)["files"]])
        cls.parts = {key: item for key, item in cls.blueprint.components.items() if item.type in ("service", "datastore")}

    def test_the_lines_that_define_a_part_are_its_own_and_those_indented_under_it(self) -> None:
        block = definition(self.root, self.blueprint.components["setup"])
        self.assertTrue(block.startswith("  setup:"))
        self.assertIn("kafka-topics --create", block)
        self.assertNotIn("sender:", block)

    def test_a_part_that_is_not_from_a_yaml_file_has_no_definition(self) -> None:
        item = SimpleNamespace(metadata={"sources": ["pom.xml:3"]})
        self.assertEqual(definition(self.root, item), "")
        self.assertEqual(definition(self.root, SimpleNamespace(metadata={})), "")

    def test_the_server_is_the_broker_and_the_helper_that_creates_topics_is_not(self) -> None:
        found = brokers(self.blueprint, self.parts, self.root, self.uses)
        self.assertEqual(found, {"broker": "kafka"})

    def test_a_file_that_a_container_runs_is_a_program_that_names_the_container(self) -> None:
        graph = Graph()
        group = lambda path, folder=False: posixpath.dirname(path)  # noqa: E731
        files = [entry["path"] for entry in take_inventory(self.root)["files"]]
        found = programs(graph, self.blueprint, self.parts, {}, group, self.uses, files)
        sender = "shop/src/main/java/example/shop/OrderSender.java"
        self.assertIn(sender, found)
        self.assertEqual(graph.nodes[found[sender]].containers, ["sender"])
        self.assertIn("part:sender", graph.nodes[found[sender]].keys)

    def test_a_file_inside_a_service_folder_is_not_a_program(self) -> None:
        graph = Graph()
        group = lambda path, folder=False: posixpath.dirname(path)  # noqa: E731
        files = [entry["path"] for entry in take_inventory(self.root)["files"]]
        found = programs(graph, self.blueprint, self.parts, {"sender": "web"}, group, self.uses, files)
        self.assertNotIn("web/pay.js", found)

    def test_topics_have_their_writers_readers_and_creators(self) -> None:
        links = {key: evidence for key, evidence in self.graph.links.items() if key[2] in (LINK.writes, LINK.reads, LINK.creates)}
        self.assertEqual(links[("file:web/pay.js", "topic:kafka/payments", LINK.writes)], ["web/pay.js:2"])
        self.assertEqual(links[("topic:kafka/orders", "file:mail/reader.py", LINK.reads)], ["mail/reader.py:2"])
        self.assertEqual(links[("part:setup", "topic:kafka/audit-log", LINK.creates)], ["docker-compose.yml:10"])

    def test_a_topic_belongs_to_the_broker_that_has_it(self) -> None:
        self.assertEqual(self.graph.nodes["topic:kafka/orders"].path, "part:broker")

    def test_a_use_whose_topic_is_not_known_is_listed_with_its_line_and_has_no_node(self) -> None:
        self.assertEqual(self.graph.unnamed, {"Kafka": ["mail/reader.py:3"]})
        self.assertFalse([key for key in self.graph.nodes if key.endswith("/")])

    def test_with_several_servers_the_topics_belong_to_one_broker_node(self) -> None:
        blueprint, graph, _ = graph_of("busy_broker")
        self.assertTrue(any(node.kind == NODE.broker for node in graph.nodes.values()))

    def test_without_a_broker_or_a_use_there_are_no_topics(self) -> None:
        graph = Graph()
        topics(graph, Path("."), {}, {}, [], SimpleNamespace(part=None, of=None))
        self.assertEqual((graph.nodes, graph.links, graph.unnamed), ({}, {}, {}))


class Links(unittest.TestCase):
    def relationship(self, source, target, kind=_STARTUP["type"], label=_STARTUP["label"], metadata=None):
        return SimpleNamespace(source=source, target=target, type=kind, label=label, metadata=metadata or {})

    def graph(self):
        graph = Graph()
        for key, kind in (("a", NODE.service), ("b", NODE.service), ("k", NODE.broker)):
            graph.node(key, kind, key, path=key)
        return graph

    def test_a_relationship_from_a_file_is_a_link_with_its_line(self) -> None:
        graph = self.graph()
        item = self.relationship("a", "b", metadata={META.source_path: "a/x.yml", META.line: 4, META.address: "b:80"})
        link_relations(graph, [item], lambda key: graph.nodes[key])
        self.assertEqual(graph.links, {("a", "b", LINK.uses): ["a/x.yml:4"]})

    def test_a_relationship_that_is_only_a_start_order_is_kept_apart(self) -> None:
        graph = self.graph()
        item = self.relationship("a", "b", metadata={META.source_path: "c.yml", META.line: 2})
        link_relations(graph, [item], lambda key: graph.nodes[key])
        self.assertEqual(list(graph.links), [("a", "b", LINK.starts_after)])

    def test_a_start_order_is_dropped_when_the_two_are_related_otherwise(self) -> None:
        graph = self.graph()
        graph.link(graph.nodes["a"], graph.nodes["b"], LINK.imports, "a/x.py:1")
        item = self.relationship("a", "b", metadata={META.source_path: "c.yml", META.line: 2})
        link_relations(graph, [item], lambda key: graph.nodes[key])
        self.assertEqual(list(graph.links), [("a", "b", LINK.imports)])

    def test_a_relationship_that_names_no_file_is_not_a_link(self) -> None:
        graph = self.graph()
        link_relations(graph, [self.relationship("a", "b")], lambda key: graph.nodes[key])
        self.assertEqual(graph.links, {})

    def test_a_program_that_has_a_topic_does_not_also_use_its_broker(self) -> None:
        graph = self.graph()
        topic = graph.node("t", NODE.topic, "t")
        graph.link(graph.nodes["a"], topic, LINK.writes, "a/p.py:1")
        item = self.relationship("a", "k", kind="depends_on", metadata={META.source_path: "c.yml", META.line: 3, META.address: "k:9092"})
        link_relations(graph, [item], lambda key: graph.nodes[key])
        self.assertEqual({key[2] for key in graph.links}, {LINK.writes})


class Belonging(unittest.TestCase):
    def test_what_has_no_code_and_is_outside_is_external_and_the_rest_belongs_to_the_project(self) -> None:
        blueprint, graph, _ = graph_of("topics")
        external = {node.name for node in graph.nodes.values() if node.external}
        self.assertEqual(external, {"broker", "setup", "zookeeper"})
        inside = {node.name for node in graph.nodes.values() if not node.external}
        self.assertEqual(inside, {"reader", "OrderSender", "pay", "orders", "payments", "audit-log"})

    def test_a_topic_belongs_to_its_broker(self) -> None:
        _, graph, _ = graph_of("topics")
        self.assertEqual(graph.nodes["topic:kafka/orders"].parent, "part:broker")

    def test_a_node_inside_a_part_folder_belongs_to_that_part(self) -> None:
        graph = Graph()
        service = graph.node("part:svc", NODE.service, "svc", path="svc")
        service.files.append("svc/a.py")
        inner = graph.node("file:svc/deep/b.py", NODE.program, "b", path="svc/deep")
        inner.files.append("svc/deep/b.py")
        belonging(graph, {}, {"svc": "svc"}, lambda path, folder=False: path)
        self.assertEqual(inner.parent, "part:svc")
        self.assertEqual(service.parent, "")


if __name__ == "__main__":
    unittest.main()
