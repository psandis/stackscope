"""The model that the scan stores in the blueprint holds everything that the scan built, and every
view reads it from there."""

from __future__ import annotations

import json
import unittest

from support import cases, prepared

from stackscope.model.persistence import load_blueprint, save_blueprint
from stackscope.render import render_flow, render_markdown, render_mermaid, render_svg, render_system
from stackscope.render.map_view import build_map
from stackscope.scan import scan_path
from stackscope.scan.build import build_graph
from stackscope.scan.model_store import graph_from, store_model


def sign(graph, identity: str):
    """What a node is, without the id the scan or the blueprint gave it."""
    node = graph.nodes.get(identity)
    return None if node is None else (node.kind, node.name, node.path)


def nodes_of(graph) -> set:
    return {
        (*sign(graph, key), tuple(sorted(node.files)), tuple(node.containers), node.external, sign(graph, node.parent))
        for key, node in graph.nodes.items()
    }


class StoredModel(unittest.TestCase):
    def test_what_is_read_back_holds_what_was_built(self) -> None:
        for name, case in cases():
            if "error" in case:
                continue
            with self.subTest(case=name), prepared(case) as project:
                blueprint = scan_path(project, model=False)
                built = build_graph(blueprint)
                store_model(blueprint)
                read = graph_from(blueprint)

                self.assertEqual(nodes_of(read), nodes_of(built))
                for (source, target, kind), evidence in built.links.items():
                    key = next((found for found in read.links
                                if (sign(read, found[0]), sign(read, found[1]), found[2]) == (sign(built, source), sign(built, target), kind)), None)
                    self.assertIsNotNone(key, f"{kind} {sign(built, source)} -> {sign(built, target)} was not stored")
                    self.assertLessEqual(set(evidence), set(read.links[key]))
                self.assertEqual(sorted(read.references), sorted(built.references))
                self.assertEqual({(file, sign(read, tech), text, sign(read, user)) for file, tech, text, user in read.uses},
                                 {(file, sign(built, tech), text, sign(built, user)) for file, tech, text, user in built.uses})
                self.assertEqual((read.files, read.settings, read.unnamed, read.only_named),
                                 (built.files, built.settings, built.unnamed, built.only_named))
                for source, target, _, folder in built.references:
                    for path, is_folder in ((source, False), (target, folder)):
                        self.assertEqual(sign(read, read.owner(path, is_folder)), sign(built, built.owner(path, is_folder)), path)

    def test_the_stored_model_survives_a_save_and_load(self) -> None:
        import tempfile
        from pathlib import Path

        with prepared(dict(cases())["topics"]) as project, tempfile.TemporaryDirectory() as temporary:
            blueprint = scan_path(project)
            target = Path(temporary) / "blueprint.json"
            save_blueprint(target, blueprint)
            json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(nodes_of(graph_from(load_blueprint(target))), nodes_of(graph_from(blueprint)))
            self.assertEqual(len(build_map(load_blueprint(target)).boxes), len(build_map(blueprint).boxes))

    def test_a_stored_blueprint_draws_the_same_map_without_the_project(self) -> None:
        import tempfile
        from pathlib import Path

        def drawing(blueprint) -> list:
            whole = build_map(blueprint)

            def title(view, key: str) -> str:
                # A broker is drawn as a frame, so a line to it names it by its id.
                return view.boxes[key].title if key in view.boxes else key

            return sorted(
                (sorted((box.title, box.path, box.detail, box.kind, box.external) for box in view.boxes.values()),
                 sorted((title(view, s), title(view, t), tuple(e), style) for s, t, _, e, style in view.routes))
                for view in [whole, *whole.views.values()]
            )

        with tempfile.TemporaryDirectory() as temporary:
            for name, case in cases():
                if "error" in case:
                    continue
                target = Path(temporary) / f"{name}.json"
                with prepared(case) as project:
                    blueprint = scan_path(project)
                    save_blueprint(target, blueprint)
                    direct = drawing(blueprint)
                # The project folder is gone here, so only the stored blueprint can be read.
                with self.subTest(case=name):
                    self.assertEqual(drawing(load_blueprint(target)), direct)

    def test_the_summary_views_are_the_same_with_and_without_the_model(self) -> None:
        views = (render_markdown, render_mermaid, render_svg, render_system, render_flow)
        for name, case in cases():
            if "error" in case:
                continue
            with prepared(case) as project:
                plain, modelled = scan_path(project, model=False), scan_path(project)
            for view in views:
                with self.subTest(case=name, view=view.__name__):
                    try:
                        expected = view(plain)
                    except ValueError:
                        with self.assertRaises(ValueError):
                            view(modelled)
                        continue
                    self.assertEqual(view(modelled), expected)

    def test_without_a_model_there_is_nothing_to_draw(self) -> None:
        with prepared(dict(cases())["topics"]) as project:
            self.assertEqual(graph_from(scan_path(project, model=False)).nodes, {})


if __name__ == "__main__":
    unittest.main()
