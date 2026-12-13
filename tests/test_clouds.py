"""Every cloud has its own boundary, and only its own resources are drawn inside it."""

from __future__ import annotations

import unittest

from support import ROOT

from stackscope.render.system import build_system
from stackscope.scan import scan_path


class CloudBoundaries(unittest.TestCase):
    def test_each_resource_is_inside_its_own_cloud(self) -> None:
        blueprint = scan_path(ROOT / "tests" / "fixtures" / "three_clouds")
        clouds = build_system(blueprint).clouds
        hosted = {(r.source, r.target) for r in blueprint.relationships if r.type == "hosted_on"}

        self.assertGreater(len(clouds), 1, "the fixture has several clouds")
        drawn = {(resource.id, cloud.id) for cloud, resources, _ in clouds for resource in resources}
        self.assertEqual(drawn, hosted)
        for (_, _, first), (_, _, second) in zip(clouds, clouds[1:]):
            self.assertLessEqual(first[1] + first[3], second[1])


if __name__ == "__main__":
    unittest.main()
