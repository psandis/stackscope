"""The documents that describe the blueprint are true: the code cannot change without them.

docs/blueprint-model.md must name every kind and key of the model, and every kind that scanning the
sample projects produces. A saved blueprint must fit docs/blueprint.schema.json.
"""

from __future__ import annotations

import json
import unittest

from support import ROOT, cases, prepared
from jsonschema_lite import problems

from stackscope.config import MANIFEST
from stackscope.model.vocabulary import CONFIDENCE, EVIDENCE, ID, LINK, META, NODE
from stackscope.scan import scan_path


MODEL = (ROOT / "docs" / "blueprint-model.md").read_text(encoding="utf-8")
SCHEMA = json.loads((ROOT / "docs" / "blueprint.schema.json").read_text(encoding="utf-8"))


def scanned():
    for name, case in cases():
        if "error" not in case:
            with prepared(case) as project:
                yield name, scan_path(project)


class ModelDocument(unittest.TestCase):
    def test_every_name_of_the_vocabulary_is_described(self) -> None:
        for group, names in (("node", NODE), ("link", LINK), ("evidence", EVIDENCE), ("metadata", META), ("confidence", CONFIDENCE),
                             ("id", ID)):
            for name in vars(names).values():
                if group == "id" and not name.endswith("_"):
                    continue
                with self.subTest(group=group, name=name):
                    self.assertIn(name, MODEL)

    def test_every_kind_that_scanning_produces_is_described(self) -> None:
        components, relationships, evidence = set(), set(), set()
        for _, blueprint in scanned():
            components |= {item.type for item in blueprint.components.values()}
            relationships |= {item.type for item in blueprint.relationships}
            evidence |= {item["kind"] for item in blueprint.evidence}
        for group, names in (("component", components), ("relationship", relationships), ("evidence", evidence)):
            for name in sorted(names):
                with self.subTest(group=group, name=name):
                    self.assertIn(f"`{name}`", MODEL)


class ExtensionDocument(unittest.TestCase):
    def test_every_field_of_the_manifest_is_described(self) -> None:
        text = (ROOT / "docs" / "extensions.md").read_text(encoding="utf-8")
        fields = [*MANIFEST["required"], *MANIFEST["optional"], *MANIFEST["language_fields"], *MANIFEST["messaging_fields"], *MANIFEST["messaging_text_fields"]]
        for name in fields:
            with self.subTest(field=name):
                self.assertIn(f"`{name}`", text)


class BlueprintSchema(unittest.TestCase):
    def test_every_scanned_blueprint_fits_the_schema(self) -> None:
        for name, blueprint in scanned():
            with self.subTest(case=name):
                self.assertEqual(problems(blueprint.to_dict(), SCHEMA), [])

    def test_the_check_finds_what_does_not_fit(self) -> None:
        payload = {"name": "x", "root_path": "/", "components": [{"id": "a"}], "relationships": [], "evidence": [], "extra": 1}
        found = problems(payload, SCHEMA)
        self.assertIn("$: unknown extra", found)
        self.assertTrue(any("missing name" in line for line in found))
        self.assertEqual(problems({**payload, "extra": None, "components": [3]}, SCHEMA)[-1], "$.components[0]: is not object")


if __name__ == "__main__":
    unittest.main()
