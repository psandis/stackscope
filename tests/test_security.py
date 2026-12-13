"""A scanned project cannot inject markup into the preview, and its tokens are not written out."""

from __future__ import annotations

import json
import unittest

from support import ROOT

from stackscope.render import render_html, render_json
from stackscope.scan import scan_path


PROJECT = ROOT / "tests" / "fixtures" / "hostile_project"


class HostileProject(unittest.TestCase):
    def test_outputs_hold_nothing_forbidden(self) -> None:
        forbidden = json.loads((PROJECT / "forbidden.json").read_text(encoding="utf-8"))
        blueprint = scan_path(PROJECT)
        self.assertTrue(blueprint.components, "the fixture was not read, so nothing was checked")
        outputs = {"html": render_html(blueprint), "json": render_json(blueprint)}
        for kind, texts in forbidden.items():
            for text in texts:
                with self.subTest(output=kind, text=text):
                    self.assertNotIn(text, outputs[kind])


if __name__ == "__main__":
    unittest.main()
