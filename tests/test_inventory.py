"""The inventory reads every file and finds references in any language, and nothing more."""

from __future__ import annotations

import json
import unittest

from support import ROOT

from stackscope.scan.inventory import take_inventory


EXPECTED = ROOT / "tests" / "inventory" / "expected.json"


class Inventory(unittest.TestCase):
    def test_mixed_project(self) -> None:
        expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
        project = ROOT / expected["project"]
        found = take_inventory(project)

        self.assertEqual(sorted(e["path"] for e in found["files"]),
                         sorted(p.relative_to(project).as_posix() for p in project.rglob("*") if p.is_file()))
        self.assertEqual([e["path"] for e in found["files"] if e["read"] != "text"], expected["not_opened"])
        self.assertEqual([r[:3] for r in found["references"]], expected["references"])


if __name__ == "__main__":
    unittest.main()
