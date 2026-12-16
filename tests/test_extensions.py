"""Each shipped extension is valid and finds what its own example project holds.

An extension that only describes a language (its file types, comments, declarations) has no example:
what it says is tested through the projects of tests/languages."""

from __future__ import annotations

import json
import unittest

from support import EXTENSIONS

from stackscope.extensions import check
from stackscope.model.summary import summarised
from stackscope.scan import scan_path


FOLDERS = sorted(path.parent for path in EXTENSIONS.glob("*/extension.json"))


class ShippedExtensions(unittest.TestCase):
    def test_manifest_is_valid(self) -> None:
        self.assertTrue(FOLDERS, "no extensions were found")
        for folder in FOLDERS:
            with self.subTest(extension=folder.name):
                self.assertEqual(check(folder), [])

    def test_only_an_extension_of_rules_alone_has_no_example(self) -> None:
        for folder in FOLDERS:
            if not (folder / "example").is_dir():
                with self.subTest(extension=folder.name):
                    manifest = json.loads((folder / "extension.json").read_text(encoding="utf-8"))
                    self.assertTrue(set(manifest) & {"language", "messaging"})
                    self.assertFalse(set(manifest) & {"detect", "facts"})
                    self.assertFalse((folder / "parser.py").exists())

    def test_every_file_type_is_named_by_one_extension(self) -> None:
        owners: dict[str, list[str]] = {}
        for folder in FOLDERS:
            manifest = json.loads((folder / "extension.json").read_text(encoding="utf-8"))
            for suffix in manifest.get("language", {}).get("types", {}):
                owners.setdefault(suffix, []).append(folder.name)
        self.assertEqual({suffix: names for suffix, names in owners.items() if len(names) > 1}, {})

    def test_a_language_that_does_not_fit_the_contract_is_found(self) -> None:
        from stackscope.extensions import _language_problems

        self.assertEqual(_language_problems({"kind": "code", "types": {".py": "Python"}, "comments": {"line": ["#"]}}), [])
        found = _language_problems({"kind": "thing", "types": {"py": "Python"}, "oops": 1,
                                    "declarations": [{"scope": "world", "pattern": "("}]})
        self.assertEqual(len(found), 5, found)

    def test_messaging_rules_that_do_not_fit_the_contract_are_found(self) -> None:
        from stackscope.extensions import _messaging_problems

        good = {"uses_it": ["kafka"], "publishes": ["send\\("], "consumes": [], "declares": []}
        self.assertEqual(_messaging_problems(good), [])
        self.assertEqual(len(_messaging_problems({**good, "publishes": ["("], "oops": 1, "declares": "x"})), 3)

    def test_example_gives_the_expected_result(self) -> None:
        for folder in FOLDERS:
            if not (folder / "example").is_dir():
                continue
            with self.subTest(extension=folder.name):
                expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
                blueprint = scan_path(folder / "example")
                facts, blueprint = blueprint.facts, summarised(blueprint)
                found = {
                    "facts": sorted({f"{fact['fact']} {fact['value']}" for fact in facts}),
                    "components": sorted(blueprint.components),
                    "relationships": sorted(f"{r.source} {r.type} {r.target}" for r in blueprint.relationships),
                }

                self.assertEqual({key: found[key] for key in expected}, expected)


if __name__ == "__main__":
    unittest.main()
