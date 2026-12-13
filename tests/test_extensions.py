"""Each shipped extension is valid and finds what its own example project holds."""

from __future__ import annotations

import json
import unittest

from support import EXTENSIONS

from stackscope.extensions import check
from stackscope.scan import scan_path


FOLDERS = sorted(path.parent for path in EXTENSIONS.glob("*/extension.json"))


class ShippedExtensions(unittest.TestCase):
    def test_manifest_is_valid(self) -> None:
        self.assertTrue(FOLDERS, "no extensions were found")
        for folder in FOLDERS:
            with self.subTest(extension=folder.name):
                self.assertEqual(check(folder), [])

    def test_example_gives_the_expected_result(self) -> None:
        for folder in FOLDERS:
            with self.subTest(extension=folder.name):
                expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
                blueprint = scan_path(folder / "example")
                found = {
                    "facts": sorted({f"{fact['fact']} {fact['value']}" for fact in blueprint.facts}),
                    "components": sorted(blueprint.components),
                    "relationships": sorted(f"{r.source} {r.type} {r.target}" for r in blueprint.relationships),
                }

                self.assertEqual({key: found[key] for key in expected}, expected)


if __name__ == "__main__":
    unittest.main()
