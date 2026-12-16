"""Scanning each case gives exactly the expected components, relationships and topics."""

from __future__ import annotations

import unittest

from support import cases, prepared

from stackscope.model.summary import summarised
from stackscope.scan import query_blueprint, scan_path


class ScanResult(unittest.TestCase):
    def assert_properties(self, name: str, expected: dict, actual: dict) -> None:
        for key, value in expected.items():
            if key == "sources_include":
                self.assertIn(value, actual.get("sources", []), name)
            else:
                self.assertEqual(actual.get(key), value, f"{name}: {key}")

    def test_every_case(self) -> None:
        self.assertTrue(cases(), "no test cases were found")
        for case_name, case in cases():
            with self.subTest(case=case_name), prepared(case) as project:
                if "error" in case:
                    with self.assertRaisesRegex(ValueError, case["error"]):
                        scan_path(project)
                    continue
                blueprint = summarised(scan_path(project))

                # Exact sets: something missing and something invented both fail.
                self.assertEqual(sorted(blueprint.components), sorted(case["components"]))
                found = {f"{r.source} {r.type} {r.target}": r.metadata for r in blueprint.relationships}
                self.assertEqual(sorted(found), sorted(case["relationships"]))

                for name, expected in case["components"].items():
                    component = blueprint.components[name]
                    actual = {**component.metadata, "type": component.type, "technology": component.technology}
                    self.assert_properties(name, expected, actual)
                for name, expected in case["relationships"].items():
                    self.assert_properties(name, expected, found[name])

                if "topics" in case:
                    rows = query_blueprint(blueprint, "topics")
                    self.assertEqual(sorted([r["service"], r["action"], r["topic"]] for r in rows), sorted(case["topics"]))

    def test_a_missing_path_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "not a directory"):
            scan_path("tests/fixtures/no_such_folder")


if __name__ == "__main__":
    unittest.main()
