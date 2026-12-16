"""The project map draws every link with evidence, and no line goes through a box."""

from __future__ import annotations

import unittest

from support import cases, prepared

from stackscope.render.map_data import VIEW
from stackscope.render.map_view import build_map
from stackscope.scan import scan_path


class ProjectMap(unittest.TestCase):
    def test_every_case(self) -> None:
        width, height = VIEW["layout"]["card_width"], VIEW["layout"]["card_height"]
        links = 0
        for name, case in cases():
            if "error" in case:
                continue
            with self.subTest(case=name), prepared(case) as project:
                whole = build_map(scan_path(project))
                for drawing in [whole, *whole.views.values()]:
                    for source, target, points, evidence, _ in drawing.routes:
                        if any(frame[0] == "broker" for frame in drawing.frames):
                            self.assertTrue(evidence, f"{source} -> {target} has no evidence")
                            continue
                        links += 1
                        self.assertTrue(evidence, f"{source} -> {target} has no evidence")
                        for (x1, y1), (x2, y2) in zip(points, points[1:]):
                            for key, box in drawing.boxes.items():
                                if box.hidden:
                                    continue
                                inside = (min(x1, x2) < box.x + width - 1 and max(x1, x2) > box.x + 1
                                          and min(y1, y2) < box.y + height - 1 and max(y1, y2) > box.y + 1)
                                self.assertFalse(inside, f"{source} -> {target} goes through {key}")
        self.assertGreater(links, 0)


if __name__ == "__main__":
    unittest.main()
