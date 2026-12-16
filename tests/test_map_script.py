"""The browser side of the project map: what the page holds, and what the script does with it."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
import xml.dom.minidom
from pathlib import Path

from support import ROOT, cases, prepared

from stackscope.render.map_data import VIEW
from stackscope.render.map_svg import render_map
from stackscope.scan import scan_path


SCRIPT = ROOT / "src" / "stackscope" / "static" / "js" / VIEW["script"]
NODE = shutil.which("node")


class MapPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with prepared(dict(cases())["topics"]) as project:
            cls.svg = render_map(scan_path(project))
        cls.document = xml.dom.minidom.parseString(cls.svg)

    def test_every_view_has_a_toolbar_and_every_box_a_label_to_search(self) -> None:
        views = self.svg.count('class="view"')
        self.assertGreater(views, 0)
        self.assertEqual(self.svg.count('class="toolbar"'), views)
        for item in re.findall(r'<g class="node"[^>]*>', self.svg):
            self.assertRegex(item, r'data-label="[^"]+"')

    def test_an_open_link_names_the_box_it_belongs_to(self) -> None:
        for view in self.document.getElementsByTagName("g"):
            if view.getAttribute("class") != "view":
                continue
            boxes = {item.getAttribute("data-id") for item in view.getElementsByTagName("g") if item.getAttribute("class") == "node"}
            for link in view.getElementsByTagName("g"):
                if link.getAttribute("class") == "open" and link.getAttribute("data-for"):
                    self.assertIn(link.getAttribute("data-for"), boxes)

    @unittest.skipUnless(NODE, "node is not installed")
    def test_the_page_script_is_valid_javascript(self) -> None:
        script = re.search(r"<script><!\[CDATA\[(.*)\]\]></script>", self.svg, re.DOTALL).group(1)
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "page.js"
            target.write_text(script, encoding="utf-8")
            result = subprocess.run([NODE, "--check", str(target)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(NODE, "node is not installed")
    def test_the_script_shows_what_is_asked(self) -> None:
        result = subprocess.run([NODE, str(ROOT / "tests" / "js" / "map_behaviour.js"), str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)


if __name__ == "__main__":
    unittest.main()
