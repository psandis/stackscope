"""Links between files are found in each language, and nothing is shown twice. Cases are in
tests/languages/cases.json: the files of a small project and the references it must give."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from support import ROOT

from stackscope.render.map_view import build_map
from stackscope.scan import scan_path
from stackscope.scan.inventory import take_inventory
from stackscope.scan.model_store import graph_from


CASES = json.loads((ROOT / "tests" / "languages" / "cases.json").read_text(encoding="utf-8"))


class Languages(unittest.TestCase):
    def test_every_case(self) -> None:
        for name, case in CASES.items():
            with self.subTest(language=name), tempfile.TemporaryDirectory() as temporary:
                project = Path(temporary) / "project"
                for path, text in case["files"].items():
                    (project / path).parent.mkdir(parents=True, exist_ok=True)
                    (project / path).write_text(text, encoding="utf-8")
                found = [[source, target] for source, target, *_ in take_inventory(project)["references"]
                         if source.rsplit(".", 1)[-1] not in ("mod", "toml", "json")]
                for link in case["links"]:
                    self.assertIn(link, found)
                self.assertEqual([link for link in found if link not in case["links"] and link[1] in case["files"]], [])
                blueprint = scan_path(project)
                self.assertEqual(graph_from(blueprint).check(), [])
                shown = [box for box in build_map(blueprint).boxes.values() if not box.hidden]
                self.assertEqual(len(shown), len({(box.title, box.path) for box in shown}))
                if "boxes" in case:
                    self.assertEqual(sorted(box.title for box in shown), case["boxes"])


if __name__ == "__main__":
    unittest.main()
