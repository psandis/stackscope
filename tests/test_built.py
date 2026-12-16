from __future__ import annotations

import unittest

from support import cases, prepared

from stackscope.render.map_view import build_map
from stackscope.scan import scan_path
from stackscope.scan.inventory import take_inventory


class BuiltFolderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with prepared(dict(cases())["built"]) as project:
            cls.blueprint = scan_path(project)
            cls.drawing = build_map(cls.blueprint)
            cls.references = take_inventory(project)["references"]

    def test_package_and_deployed_service_are_one_part(self) -> None:
        parts = self.blueprint.components
        self.assertNotIn("grpc_currency_service", parts)
        self.assertNotIn("storefront", parts)
        self.assertEqual(parts["currencyservice"].metadata["build"], "src/currencyservice")
        self.assertIn("grpc-currency-service", parts["currencyservice"].metadata["aliases"])

    def test_nothing_is_joined_when_the_owner_is_not_clear(self) -> None:
        parts = self.blueprint.components
        self.assertIn("shared_code", parts)
        self.assertIn("one_code", parts)
        self.assertNotIn("build", parts["unclear"].metadata)

    def titles(self) -> list[str]:
        return [box.title for box in self.drawing.boxes.values()]

    def links(self) -> list[tuple[str, str]]:
        boxes = self.drawing.boxes
        return [(boxes[source].title, boxes[target].title) for source, target, *_ in self.drawing.routes]

    def test_map_has_one_box_for_each_built_folder(self) -> None:
        self.assertEqual(self.titles().count("currencyservice"), 1)
        self.assertNotIn("server", self.titles())
        self.assertIn(("front", "currencyservice"), self.links())

    def test_comments_and_own_names_make_no_reference(self) -> None:
        self.assertNotIn(("front", "shared"), self.links())
        self.assertNotIn(("front", "one"), self.links())
        self.assertEqual([item for item in self.references if item[0].startswith(("options/", "kubernetes/kustomization", "src/front/"))
                          and item[1] != "kubernetes/front.yaml"], [])

    def test_settings_folders_are_not_boxes(self) -> None:
        self.assertNotIn("kubernetes", self.titles())
        self.assertNotIn("extra", self.titles())
        self.assertTrue(any("options/extra" in note for note in self.drawing.notes))


if __name__ == "__main__":
    unittest.main()
